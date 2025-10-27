# scripts/eda/eda_hourly_acn_all_station.py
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
    #ax.set_title(f"{site} – Hourly mean (band: P10–P90)")
    plt.tight_layout()
    fig.savefig(FIG_DIR / f"acn_{site}_hourly_mean.png", dpi=600)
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
    #ax.set_title(f"{site} – DOW×Hour mean kWh")
    fig.colorbar(im)
    plt.tight_layout()
    fig.savefig(FIG_DIR / f"acn_{site}_dow_hour.png", dpi=600)
    plt.close(fig)

# --- 스테이션 평균(mean-by-station) 곡선 도출/저장 ---

def station_mean_curve_from_st_hour(st_hour: pd.DataFrame) -> pd.Series:
    """
    st_hour: index=station_id, columns=hour(0..23), values=해당 스테이션의 시간대 평균 kWh
    return: 시간대별 '평균적 스테이션' kWh (equal-weight)
    """
    # 필요 시, 활동일수/커버리지로 가중 평균을 넣을 수도 있음.
    return st_hour.mean(axis=0)

def save_station_mean_csv(site: str, curve: pd.Series):
    base = f"acn_{site}"
    curve.to_csv(QC_DIR / f"{base}_by_hour_station_mean.csv")

def plot_station_mean_curve(site: str, curve: pd.Series):
    fig = plt.figure()
    ax = plt.gca()
    ax.plot(curve.index, curve.values, marker="o")
    ax.set_xlabel("Hour"); ax.set_ylabel("kWh")
    #ax.set_title(f"{site} – Station-mean hourly kWh")
    ax.set_xticks(range(0,24,1)); ax.set_xlim(0,23)
    plt.tight_layout()
    fig.savefig(FIG_DIR / f"acn_{site}_hourly_station_mean.png", dpi=600)
    plt.close(fig)

# --- ACN 전체(세 사이트 합계) 전용 헬퍼들 ---

def load_acn_all() -> pd.DataFrame:
    """acn_caltech/jpl/office001 parquet을 읽어 하나로 concat"""
    paths = [
        LABEL_DIR / "acn_caltech.parquet",
        LABEL_DIR / "acn_jpl.parquet",
        LABEL_DIR / "acn_office001.parquet",
    ]
    dfs = []
    for p in paths:
        if p.exists():
            df = pd.read_parquet(p)
            dfs.append(df)
    if not dfs:
        raise FileNotFoundError("acn_* parquet 파일을 찾지 못했습니다.")
    df = pd.concat(dfs, ignore_index=True)

    # ts를 UTC-aware로 정규화 후 PT로 조회
    if not pd.api.types.is_datetime64_any_dtype(df["ts"]):
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
    elif df["ts"].dt.tz is None:
        df["ts"] = df["ts"].dt.tz_localize("UTC")
    df["local"] = df["ts"].dt.tz_convert("America/Los_Angeles")
    df["hour"]  = df["local"].dt.hour
    df["dow"]   = df["local"].dt.dayofweek
    df["is_wknd"] = df["dow"].isin([5,6])
    return df

def compute_acn_all_weekday_weekend_dow(df_all: pd.DataFrame):
    """ACN 전체 합계: 평일/주말 시간대 곡선 + 요일별 총량"""
    by_hour_weekday = (df_all.loc[~df_all["is_wknd"]]
                       .groupby("hour")["kwh"].sum()
                       .reindex(range(24), fill_value=0))
    by_hour_weekend = (df_all.loc[df_all["is_wknd"]]
                       .groupby("hour")["kwh"].sum()
                       .reindex(range(24), fill_value=0))
    by_dow_sum = (df_all.groupby("dow")["kwh"].sum()
                  .reindex(range(7), fill_value=0))
    return by_hour_weekday, by_hour_weekend, by_dow_sum

def plot_line_hour_sum(name: str, ser: pd.Series, title: str, out_png: str):
    fig = plt.figure()
    ax = plt.gca()
    ax.plot(ser.index, ser.values, marker="o")
    #ax.set_title(title); 
    ax.set_xlabel("Hour (local, PT)");
    ax.set_ylabel("Total kWh")
    ax.set_xticks(range(0,24,1)); ax.set_xlim(0,23)
    plt.tight_layout()
    fig.savefig(FIG_DIR / out_png, dpi=600)
    plt.close(fig)

def plot_bar_dow_total(name: str, ser: pd.Series, title: str, out_png: str):
    fig = plt.figure()
    ax = plt.gca()
    ax.bar(np.arange(7), ser.values)
    ax.set_xticks(np.arange(7))
    ax.set_xticklabels(["Mon","Tue","Wed","Thu","Fri","Sat","Sun"])
    #ax.set_title(title); 
    ax.set_xlabel("Day of Week (local, PT)"); 
    ax.set_ylabel("Total kWh")
    plt.tight_layout()
    fig.savefig(FIG_DIR / out_png, dpi=600)
    plt.close(fig)

def run_acn_all():
    """ACN 전체(세 사이트 합계) 그림/표 생성"""
    print("[info] domain=acn_all ...")
    df_all = load_acn_all()
    by_hour_weekday, by_hour_weekend, by_dow_sum = compute_acn_all_weekday_weekend_dow(df_all)

    # CSV 저장
    (QC_DIR / "acn_all_by_hour_weekday_sum.csv").write_text(by_hour_weekday.to_csv())
    (QC_DIR / "acn_all_by_hour_weekend_sum.csv").write_text(by_hour_weekend.to_csv())
    (QC_DIR / "acn_all_total_by_dow_sum.csv").write_text(by_dow_sum.to_csv())

    # 그림 저장
    plot_line_hour_sum("acn_all", by_hour_weekday, "ACN(all) Weekday Hourly Total kWh",
                       "acn_all_hourly_weekday.png")
    plot_line_hour_sum("acn_all", by_hour_weekend, "ACN(all) Weekend Hourly Total kWh",
                       "acn_all_hourly_weekend.png")
    plot_bar_dow_total("acn_all", by_dow_sum, "ACN(all) Total kWh by Day-of-Week",
                       "acn_all_total_by_dow.png")
    print(f"[ok] acn_all CSVs -> {QC_DIR}, figs -> {FIG_DIR}")

def run_acn_all_station_mean():
    """ACN 전체(세 사이트 합계)의 '평균적 스테이션' 시간대 곡선"""
    df_all = load_acn_all()
    st_hour_all = (df_all.groupby(["station_id","hour"])["kwh"]
                          .mean().unstack(fill_value=0))
    curve_all = st_hour_all.mean(axis=0)  # equal-weight
    # CSV/그림 저장
    curve_all.to_csv(QC_DIR / "acn_all_by_hour_station_mean.csv")
    fig = plt.figure()
    ax = plt.gca()
    ax.plot(curve_all.index, curve_all.values, marker="o")
    ax.set_xlabel("Hour (local, PT)"); ax.set_ylabel("kWh")
    #ax.set_title("ACN(all) – Station-mean hourly kWh")
    ax.set_xticks(range(0,24,1)); ax.set_xlim(0,23)
    plt.tight_layout()
    fig.savefig(FIG_DIR / "acn_all_hourly_station_mean.png", dpi=600)
    plt.close(fig)
    print(f"[ok] acn_all station-mean: CSV-> {QC_DIR}, fig-> {FIG_DIR}")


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
    
    # --- 스테이션 평균(mean-by-station) 시간대 곡선 추가 ---
    curve = station_mean_curve_from_st_hour(st_hour)
    save_station_mean_csv(site, curve)
    plot_station_mean_curve(site, curve)

    print(f"[ok] saved CSVs to {QC_DIR} and figures to {FIG_DIR}")

def main():
    parser = argparse.ArgumentParser(
        description="ACN hourly EDA: save CSVs and plots per site"
    )
    parser.add_argument("--site", type=str, default="all",
                        help="caltech | jpl | office001 | all (default)")
    args = parser.parse_args()

    sites = ["caltech","jpl","office001"] if args.site == "all" else [args.site]

    # 1) 사이트별 산출물 생성
    for s in sites:
        run_one(s)

    # 2) ACN 전체 합계 + (선택) 스테이션 평균 곡선
    if args.site == "all":
        run_acn_all()
        run_acn_all_station_mean()   # ★ ACN 전체의 스테이션 평균 곡선 생성


if __name__ == "__main__":
    main()