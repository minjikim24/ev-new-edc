# scripts/concat_acn_labels.py
from pathlib import Path
import pandas as pd
LABEL_DIR = Path("data_proc/labels_kwhh/acn")
dfs = [pd.read_parquet(p) for p in LABEL_DIR.glob("acn_*.parquet")]
pd.concat(dfs, ignore_index=True).to_parquet("data_proc/labels_kwhh/acn_all.parquet", index=False)
