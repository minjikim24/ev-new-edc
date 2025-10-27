# scripts/standardize_cary.py
import pandas as pd
import numpy as np
from pathlib import Path
import hashlib

# zoneinfo가 없을 때 backports.zoneinfo로 폴백
try:
    from zoneinfo import ZoneInfo
except Exception:
    from backports.zoneinfo import ZoneInfo

RAW = Path("data_raw/cary/electric-vehicle-charging-stations.parquet")
OUT_DIR = Path("data_proc/staging")
OUT_DIR.mkdir(parents=True, exist_ok=True)

LOCAL_TZ = ZoneInfo("America/New_York")  # Cary 현지 시간대

def parse_duration(hhmmss: str) -> pd.Timedelta:
    """'HH:MM:SS' → pandas Timedelta. NaN/빈값은 0초로."""
    if pd.isna(hhmmss) or not isinstance(hhmmss, str):
        return pd.Timedelta(seconds=0)
    # 일부 데이터에 'H:MM:SS' 형태가 섞여있어도 to_timedelta가 처리함
    return pd.to_timedelta(hhmmss)

def make_station_id(row: pd.Series) -> str:
    """
    안정적인 파생 station_id 생성(문자/공백/대소문자 차이, 일부 누락 대비).
    필요시 규칙은 나중에 바꿔도 됨(항상 같은 방식으로만 생성).
    """
    # 핵심 식별자 후보를 최대한 포함
    key_parts = [
        str(row.get("station_name") or "").strip().upper(),
        str(row.get("address_1") or "").strip().upper(),
        str(row.get("zip_postal_code") or "").strip(),
        str(row.get("model_number") or "").strip().upper(),
        f"{row.get('latitude') or '':.6f}",
        f"{row.get('longitude') or '':.6f}",
    ]
    key = "|".join(key_parts)
    digest = hashlib.md5(key.encode("utf-8")).hexdigest()[:12]  # 12자리로 축약
    return f"cary_{digest}"

def to_utc_from_epoch_ms(ms: pd.Series) -> pd.Series:
    """
    epoch ms(현지 기준이 아니라 '절대 UTC epoch'임에 주의).
    대부분 오픈데이터는 'UTC epoch'로 저장 → 먼저 UTC로 만들고,
    이후 현지 캘린더 피처가 필요할 땐 나중에 로컬로 변환해서 피처 생성.
    """
    # 1) UTC 기준으로 만들기
    dt_utc = pd.to_datetime(ms, unit="ms", utc=True, errors="coerce")
    # 2) (선택) 만약 원본이 '현지시간을 epoch처럼 숫자로 저장'한 케이스라면,
    #    아래 주석을 해제해서 로컬로 간주 후 UTC로 변환.
    # dt_local = pd.to_datetime(ms, unit="ms", utc=False, errors="coerce").dt.tz_localize(LOCAL_TZ)
    # dt_utc = dt_local.dt.tz_convert("UTC")
    return dt_utc

def main():
    df = pd.read_parquet(RAW)

    # ---- 컬럼 명/타입 확인 & 누락 채우기 ----
    # expected columns present in your snippet:
    # start_date (epoch ms), station_name, charging_time_hh_mm_ss, energy_kwh,
    # address_1, address_2, city, state_province, zip_postal_code,
    # fee, model_number, latitude, longitude, geopoint
    for col in ["start_date","station_name","charging_time_hh_mm_ss","energy_kwh","latitude","longitude"]:
        if col not in df.columns:
            raise ValueError(f"필수 컬럼 누락: {col}")

    # ---- 시간 처리 ----
    start_utc = to_utc_from_epoch_ms(df["start_date"])
    dur = df["charging_time_hh_mm_ss"].map(parse_duration)
    end_utc = start_utc + dur

    # ---- 2021년도 레코드 제외 ----
   # start_utc 기준으로 연도가 2021인 행을 제거하여 staging에 저장하지 않음
    n_before = len(df)
    mask_not2021 = start_utc.dt.year != 2021
    if mask_not2021.all() is False:
        df = df.loc[mask_not2021].reset_index(drop=True)
        start_utc = start_utc.loc[mask_not2021].reset_index(drop=True)
        end_utc = end_utc.loc[mask_not2021].reset_index(drop=True)
        removed_2021 = n_before - len(df)
        print(f"[info] removed {removed_2021} rows with start_time in 2021")


    # 만약 일부 duration이 0이면서 실제로는 세션 단위가 아니라고 판단되면,
    # 임의로 1슬롯(예: 15분)으로 대체할 수 있음. 여기선 그대로 둠.
    end_utc = start_utc + dur

    # ---- station_id 생성 ----
    df["station_id"] = df.apply(make_station_id, axis=1)

    # ---- 표준 스키마 구성 ----
    out = pd.DataFrame({
        "domain": "cary",
        "station_id": df["station_id"].astype(str),
        "site_id": pd.Series([np.nan] * len(df)),         # 옵션 필드
        "timezone": "America/New_York",                   # 원본 로컬 TZ 기록
        "start_time": start_utc,                          # UTC aware
        "end_time": end_utc,                              # UTC aware
        "energy_kwh": pd.to_numeric(df["energy_kwh"], errors="coerce"),
        "lat": pd.to_numeric(df.get("latitude"), errors="coerce"),
        "lon": pd.to_numeric(df.get("longitude"), errors="coerce"),
        "raw_station_name": df.get("station_name").astype(str),
        # 필요하면 추가 보존 컬럼:
        # "address_1": df.get("address_1"),
        # "zip": df.get("zip_postal_code"),
        # "fee": df.get("fee"),
        # "model_number": df.get("model_number"),
    })

    # ---- 품질관리(QC) ----
    before = len(out)
    out = out.dropna(subset=["station_id","start_time","end_time","energy_kwh"])
    out = out[out["energy_kwh"] > 0]
    out = out[out["end_time"] >= out["start_time"]]
    removed = before - len(out)

    # 정렬
    out = out.sort_values(["station_id","start_time"]).reset_index(drop=True)

    # 저장
    out_path = OUT_DIR / "cary_sessions_2022.parquet"
    out.to_parquet(out_path, index=False)

    print(f"[ok] saved {len(out):,} rows to {out_path} (removed {removed} bad rows)")

if __name__ == "__main__":
    main()
