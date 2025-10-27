# scripts/make_labels_hourly.py
import pandas as pd
import numpy as np
from pathlib import Path

IN = Path("data_proc/staging/boulder_staging_202209_202308.parquet")
OUT_ROOT = Path("data_proc/labels_kwhh/boulder")
OUT_ROOT.mkdir(parents=True, exist_ok=True)

SLOT = "1H"  # 60분 라벨

def split_session_to_hours(start, end):
    """
    [start, end) 구간을 시간 슬롯 경계(정시)로 분할했을 때,
    각 슬롯의 시작시각(ts)와 '해당 슬롯에 겹친 초(second)'를 반환.
    """
    if pd.isna(start) or pd.isna(end) or end <= start:
        return pd.DataFrame({"ts": [], "overlap_s": []})

    # 각 세션의 '시간 단위 경계'를 생성: 세션 시작~끝 사이의 '정시' 경계들
    # 시작 슬롯 경계(바닥), 끝 슬롯 경계(천장)
    start_floor = start.floor("H")
    end_ceil = (end.ceil("H") if end != end.floor("H") else end)

    # 경계 시각들 만들고, 인접 경계쌍으로 슬롯 구간 구성
    # 예: 10:23~12:05 → 경계: [10:00, 11:00, 12:00, 12:05] (끝은 실제 end로 사용)
    boundaries = pd.date_range(start_floor, end_ceil, freq="1H", tz="UTC").to_list()
    if boundaries and boundaries[-1] < end:
        boundaries.append(end)

    rows = []
    for i in range(len(boundaries)-1):
        slot_start = max(boundaries[i], start)
        slot_end   = min(boundaries[i+1], end)
        overlap = (slot_end - slot_start).total_seconds()
        if overlap > 0:
            rows.append({"ts": slot_start.floor("H"), "overlap_s": overlap})
    return pd.DataFrame(rows)

def main():
    df = pd.read_parquet(IN)

    # 필수 QC
    df = df.dropna(subset=["station_id","start_time","end_time","energy_kwh"])
    df = df[(df["end_time"] > df["start_time"]) & (df["energy_kwh"] > 0)]
    # tz-aware 보장(UTC)
    if not getattr(df["start_time"].dt, "tz", None):
        df["start_time"] = pd.to_datetime(df["start_time"], utc=True)
    if not getattr(df["end_time"].dt, "tz", None):
        df["end_time"] = pd.to_datetime(df["end_time"], utc=True)

    # 세션 길이(초)
    duration_s = (df["end_time"] - df["start_time"]).dt.total_seconds().clip(lower=1)
    df = df.assign(duration_s=duration_s)

    # 세션별로 시간 슬롯 분해 → 겹친 초 계산
    parts = []
    for idx, row in df.iterrows():
        seg = split_session_to_hours(row["start_time"], row["end_time"])
        if not seg.empty:
            # 비례 배분: kWh * (슬롯 겹친 초 / 세션 총초)
            seg["kwh"] = row["energy_kwh"] * (seg["overlap_s"] / row["duration_s"])
            seg["station_id"] = row["station_id"]
            seg["domain"] = row.get("domain", "boulder")
            parts.append(seg[["domain","station_id","ts","kwh"]])

    if not parts:
        print("no rows after splitting; check input")
        return

    hourly = pd.concat(parts, ignore_index=True)

    # 슬롯 기준 집계 (같은 station_id, 같은 ts에 겹치는 세션들 합산)
    hourly = hourly.groupby(["domain","station_id","ts"], as_index=False, sort=True)["kwh"].sum()

    # (옵션) 0 값은 저장 공간 위해 드랍 가능. 여기서는 보존.
    # 파티션 칼럼 생성
    hourly["year"] = hourly["ts"].dt.year
    hourly["month"] = hourly["ts"].dt.month.apply(lambda m: f"{m:02d}")

    # 파티션별로 저장
    for (y, m), grp in hourly.groupby(["year","month"]):
        out_dir = OUT_ROOT / f"year={y}" / f"month={m}"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / "part-000.parquet"
        grp[["domain","station_id","ts","kwh"]].to_parquet(out_path, index=False)

    print(f"[ok] wrote {len(hourly):,} hourly rows into {OUT_ROOT}/year=*/month=*")

if __name__ == "__main__":
    main()
