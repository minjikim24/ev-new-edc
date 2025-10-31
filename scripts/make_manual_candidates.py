# scripts/make_manual_candidates.py
import os, argparse
from pathlib import Path
import sys
import pandas as pd
import numpy as np
from math import radians, sin, cos, asin, sqrt

# ★ 현재 스크립트가 있는 폴더를 import 경로에 추가
THIS_DIR = Path(__file__).resolve().parent
if str(THIS_DIR) not in sys.path:
    sys.path.insert(0, str(THIS_DIR))

from join_meta_afdc import fetch_afdc, CITY_CONF, normalize_name, norm_addr_token

OUT_DIR = Path("data_proc/meta"); OUT_DIR.mkdir(parents=True, exist_ok=True)

def haversine_m(lat1, lon1, lat2, lon2):
    # meters
    R = 6371000.0
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat/2)**2 + cos(radians(lat1))*cos(radians(lat2))*sin(dlon/2)**2
    return 2*R*asin(sqrt(a))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", required=True, choices=["cary","boulder"])
    ap.add_argument("--csv", required=True, help="표준 원시 CSV (…raw.std.csv)")
    ap.add_argument("--unmatched", required=True, help="join_meta_afdc가 만든 …_stations_unmatched.csv")
    ap.add_argument("--api-key")
    ap.add_argument("--near_m", type=float, default=600.0, help="최근접 자동확정 거리(m)")
    ap.add_argument("--topk", type=int, default=5)
    args = ap.parse_args()

    api_key = args.api_key or os.getenv("NREL_API_KEY","")
    if not api_key:
        raise SystemExit("ERROR: NREL_API_KEY 필요")

    conf = CITY_CONF[args.domain]

    # 1) AFDC 목록
    afdc = fetch_afdc(conf["city"], conf["state"], api_key)
    if afdc.empty:
        raise SystemExit("AFDC 결과가 비었습니다.")
    afdc["lat"] = pd.to_numeric(afdc["lat"], errors="coerce")
    afdc["lon"] = pd.to_numeric(afdc["lon"], errors="coerce")
    afdc = afdc.dropna(subset=["lat","lon"])  # 위경도 없는 행 제거

    # 2) 원시 표준 CSV에서 스테이션별 위경도/주소 대표값
    raw = pd.read_csv(args.csv, dtype=str, engine="python")
    raw.columns = raw.columns.str.strip()
    raw.rename(columns={"Station_Name":"station_id"}, inplace=True)
    raw["Latitude"]  = pd.to_numeric(raw.get("Latitude"),  errors="coerce")
    raw["Longitude"] = pd.to_numeric(raw.get("Longitude"), errors="coerce")

    def mode_or_empty(s: pd.Series) -> str:
        s = s.dropna().astype(str).str.strip()
        return s.value_counts().idxmax() if not s.empty else ""

    rep = (raw.groupby("station_id")
              .agg(lat=("Latitude","median"),
                   lon=("Longitude","median"),
                   address=("Address", mode_or_empty))
              .reset_index())

    # 3) unmatched 불러와서 rep와 조인
    um = pd.read_csv(args.unmatched, dtype=str)
    um = um[["station_id"]].drop_duplicates()
    um = um.merge(rep, on="station_id", how="left")

    # 4) 각 스테이션별 최근접 AFDC topK 계산
    rows = []
    for _, r in um.iterrows():
        sid, slat, slon, saddr = r["station_id"], r["lat"], r["lon"], r["address"]
        try:
            slat = float(slat); slon = float(slon)
        except Exception:
            slat = slon = np.nan

        cand = afdc.copy()
        if np.isfinite(slat) and np.isfinite(slon):
            cand["dist_m"] = cand.apply(
                lambda c: haversine_m(slat, slon, float(c["lat"]), float(c["lon"])), axis=1
            )
        else:
            cand["dist_m"] = np.nan

        # 가볍게 이름/주소 토큰 필터(있으면 가중치↑)
        # 가볍게 이름/주소 토큰 필터(있으면 가중치↑)
        name_tok = normalize_name(pd.Series([sid])).iloc[0]
        addr_tok = norm_addr_token(pd.Series([saddr])).iloc[0] if isinstance(saddr,str) else ""
        last_tok = (addr_tok.split(" ")[-1] if addr_tok else "")
        cand_name_hit = cand["afdc_station_name"].str.lower().str.contains(name_tok[:6], na=False).astype(int)
        cand_addr_hit = cand["address"].str.lower().str.contains(last_tok, na=False).astype(int) if last_tok else 0
        cand["rank_score"] = -cand["dist_m"].fillna(1e12) + (cand_name_hit*0.5 + cand_addr_hit*0.3)*1e6

        # ★ 리스트/복잡 타입 제거: 필요한 컬럼만 보존
        keep_cols = ["afdc_station_name","address","network","ports_l2","ports_dcfc","lat","lon","dist_m","rank_score"]
        cand_small = cand[keep_cols].copy()

        # 후보 뽑기
        top  = cand_small.nsmallest(args.topk, ["dist_m"]) if len(cand_small) else cand_small
        top2 = cand_small.nlargest(args.topk, ["rank_score"]) if len(cand_small) else cand_small
        out  = (pd.concat([top, top2])
                  .drop_duplicates(subset=["afdc_station_name","address","lat","lon"])
                  .nsmallest(args.topk, ["dist_m"]) if len(cand_small) else pd.DataFrame())

        for __, c in out.iterrows():
            rows.append({
                "station_id": sid,
                "candidate_afdc_name": c["afdc_station_name"],
                "candidate_address": c["address"],
                "network": c["network"],
                "ports_l2": c["ports_l2"],
                "ports_dcfc": c["ports_dcfc"],
                "afdc_lat": c["lat"],
                "afdc_lon": c["lon"],
                "dist_m": round(c["dist_m"],1) if pd.notna(c["dist_m"]) else None
            })

    # 5) 파일 저장
    cand_df = pd.DataFrame(rows)
    cand_path = OUT_DIR / f"{args.domain}_manual_candidates.csv"
    cand_df.to_csv(cand_path, index=False)
    print(f"[ok] 후보 저장 → {cand_path}")

    # 매핑 템플릿: 최근접 자동 제안
    if not cand_df.empty:
        best = (cand_df.sort_values(["station_id","dist_m"])
                .dropna(subset=["dist_m"])
                .groupby("station_id").first().reset_index())
        best["auto_pick"] = best["dist_m"] <= args.near_m
        map_df = um[["station_id"]].copy()
        map_df = map_df.merge(best[["station_id","candidate_afdc_name","dist_m","auto_pick"]],
                              on="station_id", how="left")
        map_df.rename(columns={"candidate_afdc_name":"afdc_station_name"}, inplace=True)
    else:
        map_df = um[["station_id"]].copy()
        map_df["afdc_station_name"] = ""

    map_path = OUT_DIR / f"{args.domain}_manual_map.csv"
    map_df[["station_id","afdc_station_name"]].to_csv(map_path, index=False)
    print(f"[ok] 매핑 템플릿 저장 → {map_path}")
    print("[hint] auto_pick<=True 행은 거리기준으로 자동 제안된 것(검토 후 유지/수정).")

if __name__ == "__main__":
    main()
