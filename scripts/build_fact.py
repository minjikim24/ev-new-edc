#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse, sys
from pathlib import Path
import pandas as pd
import numpy as np

BASE = Path(".")
LABEL_ROOT = BASE / "data_proc" / "labels_kwhh"
META_ROOT  = BASE / "data_proc" / "meta"
FACT_ROOT  = BASE / "data_proc" / "fact"
QC_ROOT    = BASE / "data_proc" / "qc"
FACT_ROOT.mkdir(parents=True, exist_ok=True)
QC_ROOT.mkdir(parents=True, exist_ok=True)

META_PATHS = {
    "acn":     META_ROOT / "acn_stations.parquet",
    "boulder": META_ROOT / "boulder_stations.parquet",
    "cary":    META_ROOT / "cary_stations.parquet",
}

def _read_many(parquet_paths):
    dfs = []
    for p in parquet_paths:
        try:
            df = pd.read_parquet(p)
            dfs.append(df)
        except Exception as e:
            print(f"[warn] skip {p}: {e}")
    return pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()

def load_labels(domain: str, years=None, start=None, end=None) -> pd.DataFrame:
    """
    domain 경로에서 라벨 파케이(들)를 모아 로드하고, 필요 시 연도/기간 필터를 적용.
    ts 컬럼은 tz-aware UTC로 보정.
    """
    ddir = LABEL_ROOT / domain
    if not ddir.exists():
        raise FileNotFoundError(f"labels dir not found: {ddir}")

    # 가능한 파일 패턴을 모두 탐색(연도별/루트/재귀)
    candidates = []
    # 연도 지정 시: year=* 구조를 우선
    if years:
        for y in years:
            candidates += list((ddir / f"year={y}").rglob("*.parquet"))
    # 일반적으로 도메인 폴더 전체에서 *.parquet 재귀 탐색 (중복 제거를 위해 set 활용)
    candidates = list({*candidates, *ddir.rglob("*.parquet")})

    labels = _read_many(candidates)
    if labels.empty:
        return labels

    # ts 정규화(UTC)
    if "ts" not in labels.columns:
        # 프로젝트 라벨 포맷 가정: 'ts'가 표준. 없으면 시각 컬럼 이름을 추정할 수도 있지만,
        # 여기서는 명시적 오류를 내서 데이터 파이프라인을 바로잡도록 한다.
        raise ValueError(f"[{domain}] labels: 'ts' column not found")
    labels["ts"] = pd.to_datetime(labels["ts"], utc=True)

    # station_id 표준화
    if "station_id" not in labels.columns:
        # ACN의 경우 site_id/station_id 형태가 파일마다 다를 수 있어 대비
        if "Station_Name" in labels.columns:
            labels = labels.rename(columns={"Station_Name": "station_id"})
        else:
            raise ValueError(f"[{domain}] labels: 'station_id' (or Station_Name) column not found")

    # kwhh 보정(정수/실수)
    if "kwh" not in labels.columns:
        # kwh 같은 이름으로 있을 수 있음 → 사용자가 필요하면 여기서 맵핑하도록 수정
        raise ValueError(f"[{domain}] labels: 'kwh' column not found")

    # 기간 필터
    if start:
        labels = labels[labels["ts"] >= pd.Timestamp(start, tz="UTC")]
    if end:
        labels = labels[labels["ts"] <  pd.Timestamp(end,  tz="UTC")]

    # 연도 필터(연도 인자만 주면 ts의 연도로 필터)
    if years and not (start or end):
        labels = labels[labels["ts"].dt.year.isin(set(int(y) for y in years))]

    labels = labels.copy()
    labels["domain"] = domain
    return labels

def load_meta(domain: str) -> pd.DataFrame:
    mp = META_PATHS[domain]
    if not mp.exists():
        raise FileNotFoundError(f"meta parquet not found: {mp}")
    meta = pd.read_parquet(mp)
    # 필요한 열만(없으면 만들어 채움)
    needed = ["station_id","ports","level","network","access","lat","lon"]
    for c in needed:
        if c not in meta.columns:
            meta[c] = np.nan if c in ("lat","lon") else "Unknown"
    return meta[needed].copy()

def add_calendar(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["year"]  = df["ts"].dt.year.astype(int)
    df["month"] = df["ts"].dt.month.astype(int)
    df["dow"]   = df["ts"].dt.dayofweek.astype(int)  # Mon=0
    df["hour"]  = df["ts"].dt.hour.astype(int)
    return df

def build_one(domain: str, years=None, start=None, end=None) -> Path:
    labels = load_labels(domain, years=years, start=start, end=end)
    if labels.empty:
        raise SystemExit(f"[{domain}] no labels loaded after filtering")

    # 조인
    meta = load_meta(domain)
    fact = labels.merge(meta, on="station_id", how="left")

    # 메타 결측 채움
    fact["ports"]   = pd.to_numeric(fact["ports"], errors="coerce").fillna(0).astype(int)
    for c in ["level","network","access"]:
        if c in fact.columns:
            fact[c] = fact[c].fillna("Unknown")
    # lat/lon은 NaN 그대로 두기

    # 캘린더 파생
    fact = add_calendar(fact)

    # 컬럼 순서 정리
    keep = ["domain","station_id","ts","kwh",
            "year","month","dow","hour",
            "ports","level","network","access","lat","lon"]
    keep = [c for c in keep if c in fact.columns]
    fact = fact[keep].sort_values(["station_id","ts"]).reset_index(drop=True)

    out_path = FACT_ROOT / f"{domain}_fact.parquet"
    fact.to_parquet(out_path, index=False)
    # QC
    fact.head(200).to_csv(QC_ROOT / f"{domain}_fact_head.csv", index=False)
    print(f"[ok] {domain} → {out_path} (rows={len(fact)})")
    return out_path

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", required=True, choices=["acn","boulder","cary","all"])
    ap.add_argument("--years", nargs="*", help="예: --years 2022 2023")
    ap.add_argument("--start", type=str, help="YYYY-MM-DD (UTC 경계 포함)")
    ap.add_argument("--end",   type=str, help="YYYY-MM-DD (UTC 경계 미포함)")
    args = ap.parse_args()

    # 기본 프리셋
    plan = []
    if args.domain == "all":
        plan = ["acn","boulder","cary"]
    else:
        plan = [args.domain]

    for d in plan:
        years = args.years
        start = args.start
        end   = args.end

        # 도메인별 기본값
        if d == "boulder" and not (years or start or end):
            years = ["2022","2023"]                  # 2022 + 2023
        if d == "cary" and not (years or start or end):
            start, end = "2021-12-01", "2023-01-01"  # 2021-12 포함 ~ 2022-12 말까지
        # acn 기본은 전체(필터 없음)

        build_one(d, years=years, start=start, end=end)

    # all이면 합쳐서 하나 더 저장(선택)
    if args.domain == "all":
        parts = []
        for d in ["acn","boulder","cary"]:
            p = FACT_ROOT / f"{d}_fact.parquet"
            if p.exists():
                parts.append(pd.read_parquet(p))
        if parts:
            all_df = pd.concat(parts, ignore_index=True)
            out_all = FACT_ROOT / "all_domains_fact.parquet"
            all_df.to_parquet(out_all, index=False)
            print(f"[ok] all → {out_all} (rows={len(all_df)})")

if __name__ == "__main__":
    main()
