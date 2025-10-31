# scripts/make_meta_acn_min.py
from pathlib import Path
import pandas as pd
import numpy as np

LABEL_DIR = Path("data_proc/labels_kwhh/acn")
OUT = Path("data_proc/meta"); OUT.mkdir(parents=True, exist_ok=True)

files = list(LABEL_DIR.glob("acn_*.parquet"))  # site별 라벨
dfs = [pd.read_parquet(p)[["site_id","station_id"]].drop_duplicates() for p in files]
meta = pd.concat(dfs, ignore_index=True).drop_duplicates()

# 최소 메타(초기값)
meta["domain"]  = "acn"
meta["ports"]   = np.nan       # 모르면 NaN → 나중에 보강
meta["level"]   = "L2"
meta["network"] = "ACN"
meta["lat"]     = np.nan
meta["lon"]     = np.nan

# station_id를 키로 사용
out = meta[["domain","site_id","station_id","ports","level","network","lat","lon"]]
out.to_parquet(OUT / "acn_stations.parquet", index=False)
print(f"[ok] acn meta -> {OUT/'acn_stations.parquet'}  rows={len(out)}")
