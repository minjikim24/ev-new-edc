#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os, sys, argparse, time, json
from pathlib import Path
import pandas as pd
import numpy as np

# --- optional: fast fuzzy matcher ---
try:
    from rapidfuzz import fuzz, process
except ImportError:
    print("[info] rapidfuzz가 없으면 설치하세요: pip install rapidfuzz")
    raise

AFDC_URL = "https://developer.nrel.gov/api/alt-fuel-stations/v1.json"

# 도시별 기본 파라미터
CITY_CONF = {
    "boulder": {"city": "Boulder", "state": "CO"},
    "cary":    {"city": "Cary",    "state": "NC"},
}

OUT_DIR = Path("data_proc/meta")
OUT_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------
# AFDC fetch (state-level → code-side city filter)
# ---------------------------
def fetch_afdc(city: str, state: str, api_key: str) -> pd.DataFrame:
    import requests

    params = {
        "api_key": api_key,
        "fuel_type": "ELEC",
        "access": "public",     # public / private / all
        "status": "E",          # E=Available
        "state": state,         # city는 서버에 주지 않음
        "limit": "all",         # 20000 금지, 'all' 사용
    }

    # 간단 재시도(429/5xx)
    for i in range(3):
        r = requests.get(AFDC_URL, params=params, timeout=60)
        if r.status_code == 200:
            break
        if r.status_code in (429, 500, 502, 503):
            time.sleep(2 * (i + 1))
            continue
        r.raise_for_status()
    r.raise_for_status()

    data = r.json().get("fuel_stations", [])
    if not data:
        return pd.DataFrame()

    df = pd.json_normalize(data)

    # code-side city filter
    if "city" in df.columns and city:
        df = df[df["city"].fillna("").str.lower().eq(city.lower())]

    # column mapping
    cols = {
        "id": "afdc_id",
        "station_name": "afdc_station_name",
        "street_address": "address",
        "city": "city",
        "state": "state",
        "zip": "zip",
        "access_code": "access",
        "ev_network": "network",
        "ev_level1_evse_num": "ports_l1",
        "ev_level2_evse_num": "ports_l2",
        "ev_dc_fast_num": "ports_dcfc",
        "ev_connector_types": "connector_types",
        "latitude": "lat",
        "longitude": "lon",
    }
    df = df.rename(columns=cols)[list(cols.values())]

    for c in ["ports_l1", "ports_l2", "ports_dcfc"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype(int)

    return df


# ---------------------------
# Normalizers / tokenizers
# ---------------------------
def normalize_name(s: pd.Series) -> pd.Series:
    return s.fillna("").astype(str).str.lower().str.strip()

def norm_addr_token(s: pd.Series) -> pd.Series:
    # 예: "1100 Walnut St" → "1100 walnut"
    import re
    s = s.fillna("").astype(str).str.lower()
    def tok(x: str):
        m_num = re.search(r"\b\d{3,6}\b", x)      # 번지수
        m_str = re.search(r"\b([a-z]+)\b", x)     # 첫 알파벳 단어
        a = m_num.group(0) if m_num else ""
        b = m_str.group(1) if m_str else ""
        return (a + " " + b).strip()
    return s.map(tok)


# ---------------------------
# Fuzzy match: name (70%) + address (30%)
# ---------------------------
def fuzzy_match_name_addr(left_df, right_df, name_l, name_r, addr_l, addr_r,
                          score_cutoff=75, w_name=0.7, w_addr=0.3):
    choices_name = right_df[name_r].tolist()
    choices_addr = right_df[addr_r].tolist()

    best_name, best_score, best_idx = [], [], []
    for nm, ad in zip(left_df[name_l].tolist(), left_df[addr_l].tolist()):
        # 이름 점수
        m1 = process.extractOne(nm, choices_name, scorer=fuzz.token_sort_ratio)
        # 주소 점수
        m2 = process.extractOne(ad, choices_addr, scorer=fuzz.partial_ratio)

        s1 = m1[1] if m1 else 0
        i1 = m1[2] if m1 else -1
        s2 = m2[1] if m2 else 0
        i2 = m2[2] if m2 else -1

        idx = i1 if (i1 is not None and i1 >= 0) else i2
        score = w_name * s1 + w_addr * s2

        if score >= score_cutoff and idx is not None and idx >= 0:
            best_name.append(choices_name[idx])
            best_score.append(int(round(score)))
            best_idx.append(idx)
        else:
            best_name.append("")
            best_score.append(int(round(score)))
            best_idx.append(-1)

    out = left_df.copy()
    out["match_name"] = best_name
    out["match_score"] = best_score
    out["match_index"] = best_idx

    joined = out.merge(
        right_df.reset_index().rename(columns={name_r: "afdc_match_name", "index": "match_index"}),
        on="match_index", how="left"
    )
    return joined


# ---------------------------
# Main
# ---------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", required=True, choices=["boulder", "cary"])
    ap.add_argument("--csv", required=True, help="원본 세션 CSV 경로(Station_Name, Address 보유)")
    ap.add_argument("--score_cutoff", type=int, default=70)   # 복합 매칭 기본컷 75
    ap.add_argument("--api-key", help="NREL API key (없으면 NREL_API_KEY 환경변수 사용)")
    args = ap.parse_args()

    api_key = args.api_key or os.getenv("NREL_API_KEY", "")
    if not api_key:
        print("ERROR: --api-key 또는 NREL_API_KEY 가 필요합니다.")
        sys.exit(1)

    conf = CITY_CONF[args.domain]

    # 1) AFDC 메타 수집
    afdc = fetch_afdc(conf["city"], conf["state"], api_key)
    if afdc.empty:
        print("AFDC 결과가 비었습니다. state/API key 확인.")
        sys.exit(1)

    # 2) 원본 CSV에서 고유 스테이션 목록 준비
    df_raw = pd.read_csv(args.csv, dtype=str, encoding="utf-8", engine="python", on_bad_lines="skip")
    df_raw.columns = df_raw.columns.str.strip()
    if "Station_Name" not in df_raw.columns:
        raise ValueError("원본에 Station_Name 컬럼이 없습니다.")
    addr_col = "Address" if "Address" in df_raw.columns else None

    stations = df_raw[["Station_Name"] + ([addr_col] if addr_col else [])].copy().drop_duplicates()
    stations["Station_Name_norm"] = normalize_name(stations["Station_Name"])
    stations["addr_tok"] = norm_addr_token(stations[addr_col]) if addr_col else ""

    # 3) AFDC 정규화
    afdc_city = afdc.copy()
    afdc_city["afdc_station_name_norm"] = normalize_name(afdc_city["afdc_station_name"])
    afdc_city["address_norm"] = normalize_name(afdc_city["address"])
    afdc_city["addr_tok"] = norm_addr_token(afdc_city["address"])

    # 4) 복합 매칭 실행
    leftX  = stations.rename(columns={"Station_Name_norm": "name_l", "addr_tok": "addr_l"})
    rightX = afdc_city.rename(columns={"afdc_station_name_norm": "name_r", "addr_tok": "addr_r"})
    match1 = fuzzy_match_name_addr(
        left_df=leftX[["Station_Name", "name_l", "addr_l"]],
        right_df=rightX[["name_r", "addr_r", "afdc_station_name", "address",
                         "network", "access", "ports_l1", "ports_l2", "ports_dcfc", "lat", "lon"]],
        name_l="name_l", name_r="name_r",
        addr_l="addr_l", addr_r="addr_r",
        score_cutoff=max(70, args.score_cutoff)
    )

    # 5) 매칭 결과 정리
    meta = match1[[
        "Station_Name", "match_name", "match_score",
        "afdc_station_name", "address", "network", "access",
        "ports_l1", "ports_l2", "ports_dcfc", "lat", "lon"
    ]].copy()

    # 6) 조인 스키마 변환
    meta["domain"] = args.domain
    meta["station_id"] = meta["Station_Name"].astype(str).str.strip()
    for c in ["ports_l1", "ports_l2", "ports_dcfc"]:
        meta[c] = pd.to_numeric(meta[c], errors="coerce").fillna(0).astype(int)
    meta["ports"] = meta["ports_l1"] + meta["ports_l2"] + meta["ports_dcfc"]
    meta["level"] = np.select(
        [meta["ports_dcfc"] > 0, meta["ports_l2"] > 0, meta["ports_l1"] > 0],
        ["DCFC", "L2", "L1"], default="Unknown"
    )

    out = meta[[
        "domain", "station_id", "ports", "level", "network", "access",
        "lat", "lon", "match_score", "afdc_station_name", "address"
    ]].copy()

    # --- manual map 적용 (있으면만) ---
    manual_path = OUT_DIR / f"{args.domain}_manual_map.csv"
    if manual_path.exists():
        man = pd.read_csv(manual_path, dtype=str)
        # 접미사로 _man을 사용해 중복 방지
        out = out.merge(man, on="station_id", how="left", suffixes=("", "_man"))
        mask = out["afdc_station_name_man"].notna()
        out.loc[mask, "afdc_station_name"] = out.loc[mask, "afdc_station_name_man"]
        out.loc[mask, "match_score"] = 100
        out.drop(columns=["afdc_station_name_man"], inplace=True)
    # --- 여기까지가 수동매핑 블록 ---


    # 7) 저장
    out_path = OUT_DIR / f"{args.domain}_stations.parquet"
    out.to_parquet(out_path, index=False)
    print(f"[ok] saved meta → {out_path} (rows={len(out)})")

    # 8) 리포트 + 낮은 점수 저장
    ok = (out["match_score"] >= max(70, args.score_cutoff)).sum()
    print(f"[report] match >= {max(70, args.score_cutoff)}: {ok}/{len(out)}")
    bad = out[out["match_score"] < max(70, args.score_cutoff)].copy()
    if not bad.empty:
        bad_path = OUT_DIR / f"{args.domain}_stations_unmatched.csv"
        bad.to_csv(bad_path, index=False)
        print(f"[warn] low-score/unmatched saved → {bad_path}")

if __name__ == "__main__":
    main()
