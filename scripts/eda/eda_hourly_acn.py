# scripts/eda/eda_hourly_acn.py
import argparse
from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

# 입력/출력 경로
LABEL_DIR = Path("data_proc/labels_kwhh")
QC_DIR    = Path("data_proc/qc");     QC_DIR.mkdir(parents=True, exist_ok=True)
FIG_DIR   = Path("reports/figs");     FIG_DIR.mkdir(parents=True, exist_ok=True)

# 사이트별 로컬 타임존 (ACN 세 사이트는 PT로 동일)
SITE_TZ = {
    "caltech":   "America/Los_Angeles",
    "jpl":       "America/Los_Angeles",
    "office001": "America/Los_Angeles",
}

def load_parquet(site: str) -> pd.DataFrame:
    path = LABEL_DIR / f"acn_{site}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"파일이 없습니다: {path}")
    df = pd.read_parquet(path)
    # ts가 tz-aware가 아니면 UTC로 맞춤
    if not pd.api.types.is_datetime64_any_dtype(df["ts"]):
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
    elif df["ts"].dt.tz is None:
        df["ts"] = df["ts"].dt.tz_localize("UTC")
    return df

def compute_hourly_tables(df: pd.DataFrame, site: str):
    # 로컬시간 파생
    tz = SITE_TZ.get(site, "UTC")
    df = df.copy()
    df["local"] = df["ts"].dt.tz_convert(tz)
    df["date"]  = df["local"].dt.date
    df["hour"]  = df["local"].dt.hour
    df["dow"]   = df["local"].dt.dayofweek
    df["is_wknd"]= df["dow"].isin([5,6])

    # 1) 시간대 통계
    by_hour = (df.groupby("hour")["kwh"]
                 .agg(mean="mean", median="median", std="std"))
    p10 = df.groupby("hour")["kwh"].quantile(0.10)
    p90 = df.groupby("hour")["kwh"].quantile(0.90)

    # 2) 요일×시간 히트맵용
    dow_hour = df.pivot_table(index="dow", columns="hour", values="kwh",
                              aggfunc="mean").fillna(0)

    # 3) 스테이션×시간 프로파일
    st_hour = (df.groupby(["station_id","hour"])["kwh"]
                 .mean().unstack(fill_value=0))

    return by_hour, p10, p90, dow_hour, st_hour

def save_tables(site: str, by_hour, p10, p90, dow_hour, st_hour):
    base = f"acn_{site}"
    by_hour.to_csv(QC_DIR / f"{base}_by_hour.csv")
    pd.DataFrame({"p10": p10, "p90": p90}).to_csv(QC_DIR / f"{base}_hour_p1090.csv")
    dow_hour.to_csv(QC_DIR / f"{base}_dow_hour.csv")
    st_hour.to_csv(QC_DIR / f"{base}_station_hour.csv")

def plot_hourly_mean(site: str, by_hour, p10, p90):
    fig = plt.figure()
    ax = plt.gca()
    ax.plot(by_hour.index, by_hour["mean"], marker="o")
    ax.fill_between(by_hour.index, p10.values, p90.values, alpha=0.2)
    ax.set_xlabel("Hour")
    ax.set_ylabel("kWh")
    ax.set_title(f"{site} – Hourly mean (band: P10–P90)")
    plt.tight_layout()
    fig.savefig(FIG_DIR / f"acn_{site}_hourly_mean.png", dpi=200)
    plt.close(fig)

def plot_dow_hour_heatmap(site: str, dow_hour):
    fig = plt.figure()
    ax = plt.gca()
    im = ax.imshow(dow_hour.values, aspect="auto")
    ax.set_yticks(range(7))
    ax.set_yticklabels(["Mon","Tue","Wed","Thu","Fri","Sat","Sun"])
    ax.set_xticks(range(24))
    ax.set_xticklabels(range(24))
    ax.set_xlabel("Hour")
    ax.set_ylabel("DOW")
    ax.set_title(f"{site} – DOW×Hour mean kWh")
    fig.colorbar(im)
    plt.tight_layout()
    fig.savefig(FIG_DIR / f"acn_{site}_dow_hour.png", dpi=200)
    plt.close(fig)

def run_one(site: str):
    print(f"[info] site={site} ...")
    df = load_parquet(site)
    if df.empty:
        print(f"[warn] empty parquet for {site}, skip.")
        return
    by_hour, p10, p90, dow_hour, st_hour = compute_hourly_tables(df, site)
    save_tables(site, by_hour, p10, p90, dow_hour, st_hour)
    plot_hourly_mean(site, by_hour, p10, p90)
    plot_dow_hour_heatmap(site, dow_hour)
    print(f"[ok] saved CSVs to {QC_DIR} and figures to {FIG_DIR}")

def main():
    parser = argparse.ArgumentParser(
        description="ACN hourly EDA: save CSVs and plots per site"
    )
    parser.add_argument("--site", type=str, default="all",
                        help="caltech | jpl | office001 | all (default)")
    args = parser.parse_args()

    sites = ["caltech","jpl","office001"] if args.site=="all" else [args.site]
    for s in sites:
        run_one(s)

if __name__ == "__main__":
    main()
