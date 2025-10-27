# scripts/sessions_to_kwhh.py
import os, sys, json
from pathlib import Path
import pandas as pd
import numpy as np
from datetime import timezone
from dateutil import parser as dp

RAW_DIR = Path("data_raw/acn")
OUT_DIR = Path("data_proc/labels_kwhh"); OUT_DIR.mkdir(parents=True, exist_ok=True)

REQ = ["sessionID","stationID","siteID","connectionTime","disconnectTime","kWhDelivered","timezone"]

def parse_to_utc(ts, tz_str):
    dt = dp.parse(ts)  # tz-aware면 그대로, 아니면 tz_str 사용
    if dt.tzinfo is None:
        try:
            from zoneinfo import ZoneInfo
            dt = dt.replace(tzinfo=ZoneInfo(tz_str))
        except Exception:
            # tz정보 없으면 UTC 가정(드물지만 방어)
            dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)

def slice_into_hours(t0, t1):
    """
    [t0, t1) 구간을 1시간 버킷으로 나눠
    (hour_start_aligned, frac) 반환.
    hour_start_aligned는 항상 정시(:00:00)로 정렬됨.
    """
    # 첫 버킷 경계(다음 정시) 계산
    first_hour = t0.replace(minute=0, second=0, microsecond=0)
    if first_hour > t0:
        # t0가 이미 정시보다 앞이라면 한 시간 뒤가 첫 경계
        next_cut = first_hour
    else:
        next_cut = first_hour + pd.Timedelta(hours=1)

    pieces = []
    prev = t0
    cur = next_cut
    while cur < t1:
        pieces.append((prev, cur))
        prev, cur = cur, cur + pd.Timedelta(hours=1)
    if prev < t1:
        pieces.append((prev, t1))

    total = sum((b - a).total_seconds() for a, b in pieces) or 1.0

    out = []
    for a, b in pieces:
        # 이 조각이 속한 시간 버킷의 "정시" 키 (floor-to-hour)
        hour_key = a.replace(minute=0, second=0, microsecond=0)
        frac = (b - a).total_seconds() / total
        out.append((hour_key, frac))
    return out

def convert_jsonl(file: Path):
    rows = []
    with file.open("r", encoding="utf-8") as f:
        for line in f:
            obj = json.loads(line)

            # 필수 키 검사
            need = ["sessionID","stationID","siteID",
                    "connectionTime","disconnectTime","kWhDelivered","timezone"]
            if not all(k in obj for k in need):
                continue
            
            # kWhDelivered 안전 파싱(문자열/쉼표 방어)
            val = obj.get("kWhDelivered", None)
            if val is None:
                continue
            try:
                kwh = float(val.replace(",", "")) if isinstance(val, str) else float(val)
            except Exception:
                continue
            if kwh < 0:
                continue

            # 시간 파싱
            t0 = parse_to_utc(obj["connectionTime"],  obj["timezone"])
            t1 = parse_to_utc(obj["disconnectTime"], obj["timezone"])
            if t1 <= t0:
                continue

            # ⚠️ 중요: doneChargingTime이 있으면 에너지 분배 구간은 거기까지만
            t_done = obj.get("doneChargingTime")
            if t_done:
                try:
                    td = parse_to_utc(t_done, obj["timezone"])
                    te = min(td, t1)  # 에너지 분배 종료시각
                except Exception:
                    te = t1
            else:
                te = t1

            sid  = str(obj["stationID"]).strip().lower()
            site = str(obj["siteID"]).strip().lower()
            dom  = f"acn::{site}"

            # --- 에너지(kWh) 분배: [t0, te)
            if te > t0 and float(kwh) > 0:
                for b0, frac in slice_into_hours(t0, te):
                    rows.append((dom, sid, pd.Timestamp(b0), float(kwh)*frac,
                                 0, 1))  # (kwh, plugged_cnt, charging_cnt)

            # --- 점유 세션(플러그 꽂힘) 카운트: [t0, t1)
            for b0, _ in slice_into_hours(t0, t1):
                rows.append((dom, sid, pd.Timestamp(b0), 0.0,
                             1, 0))  # 점유만 +1

    if not rows:
        cols = ["domain","station_id","ts","kwh","sessions_plugged","sessions_charging"]
        return pd.DataFrame(columns=cols)

    df = pd.DataFrame(rows, columns=[
        "domain","station_id","ts","kwh","sessions_plugged","sessions_charging"
    ])
    return df

def main(site: str):
    files = sorted(RAW_DIR.glob(f"sessions_{site}_*.jsonl"))
    assert files, f"{RAW_DIR}/sessions_{site}_*.jsonl 가 없습니다. 먼저 fetch 스크립트로 수집하세요."
    parts = [convert_jsonl(p) for p in files]
    df = pd.concat(parts, ignore_index=True)
    
    # 시간별 집계
    out = (df.groupby(["domain","station_id","ts"], as_index=False)
            .agg(kwh=("kwh","sum"),
                sessions_plugged=("sessions_plugged","sum"),
                sessions_charging=("sessions_charging","sum")))
    
    out["site_id"] = out["domain"].astype(str).str.split("::").str[-1]

    # QC: 세션합 vs 버킷합
    rel_err = abs(df["kwh"].sum() - out["kwh"].sum()) / (df["kwh"].sum() + 1e-9)
    print(f"[qc] energy conservation rel_err={rel_err:.6f}")
    out_path = OUT_DIR / f"acn_{site}.parquet"
    out.to_parquet(out_path, index=False)
    print(f"[ok] wrote {out_path} with {len(out):,} rows")

if __name__ == "__main__":
    # 사용법: python scripts/sessions_to_kwhh.py caltech
    site = sys.argv[1]
    main(site)
