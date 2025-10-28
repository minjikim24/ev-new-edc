import argparse
from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt

# zoneinfo가 없으면 backports.zoneinfo로 폴백 (Python < 3.9용)
try:
    from zoneinfo import ZoneInfo
except ImportError:
    from backports.zoneinfo import ZoneInfo

def load_labels(root: Path) -> pd.DataFrame:
    # part-*만 말고 *.parquet 모두 허용
    files = list(root.rglob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"No parquet under {root}")
    df = pd.concat([pd.read_parquet(p) for p in files], ignore_index=True)
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    return df

def add_calendar(df: pd.DataFrame, local_tz: str) -> pd.DataFrame:
    # pandas는 tz 문자열을 직접 받는 것이 가장 호환성 높음.
    try:
        local = df["ts"].dt.tz_convert(local_tz)
    except Exception:
        # 폴백: ZoneInfo 객체로 시도 (환경에 따라 필요할 수 있음)
        local = df["ts"].dt.tz_convert(ZoneInfo(local_tz))

    df = df.assign(
        year = local.dt.year,
        month = local.dt.month,           # 1~12
        dow = local.dt.dayofweek,         # 0=Mon, 6=Sun
        hour = local.dt.hour,             # 0~23
    )
    df["day_type"] = df["dow"].map(lambda d: "Weekday" if d < 5 else "Weekend")
    return df

def plot_bar(x, y, xlabel, ylabel, title, out_png):
    import pandas as _pd
    fig, ax = plt.subplots()
    ax.bar(x, y)
    ax.set_xlabel(xlabel); ax.set_ylabel(ylabel); ax.set_title(title)

    # x가 정수 시퀀스(월/시간 등)라면 모든 정수 위치에 tick 표시
    try:
        xs = _pd.to_numeric(_pd.Series(x), errors="coerce")
        if xs.notna().all() and (xs == xs.round()).all() and (xs.max() - xs.min() <= 36):
            idx = xs.astype(int).to_numpy()
            ax.set_xticks(idx)
            ax.set_xticklabels([str(i) for i in idx])
    except Exception:
        pass

    fig.tight_layout()
    fig.savefig(out_png, dpi=180)
    plt.close()

def plot_line(x, y, xlabel, ylabel, title, out_png):
    import pandas as _pd
    fig, ax = plt.subplots()
    ax.plot(x, y, marker="o")
    ax.set_xlabel(xlabel); ax.set_ylabel(ylabel); ax.set_title(title)

    # x가 정수 시퀀스(시간 0-23 등)라면 모든 정수 위치에 tick 표시
    try:
        xs = _pd.to_numeric(_pd.Series(x), errors="coerce")
        if xs.notna().all() and (xs == xs.round()).all() and (xs.max() - xs.min() <= 36):
            idx = xs.astype(int).to_numpy()
            ax.set_xticks(idx)
            ax.set_xticklabels([str(i) for i in idx])
    except Exception:
        pass

    fig.tight_layout()
    fig.savefig(out_png, dpi=180)
    plt.close()

# (추가) 시간대(0~23) 누락 채우기 유틸
def pad_hours(df_hour: pd.DataFrame, hour_col="hour", value_col="kwh") -> pd.DataFrame:
    full = pd.DataFrame({hour_col: range(24)})
    out = full.merge(df_hour, how="left", on=hour_col)
    out[value_col] = out[value_col].fillna(0)
    return out

    
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", default="cary")          # cary / acn / boulder
    ap.add_argument("--root", default="data_proc/labels_kwhh")
    ap.add_argument("--out", default="reports/figs")
    ap.add_argument("--tz", default="America/New_York")  # 현지 타임존(도메인별로 바꿔도 됨)
    args = ap.parse_args()

    root = Path(args.root) / args.domain
    out_dir = Path(args.out); out_dir.mkdir(parents=True, exist_ok=True)

    df = load_labels(root)
    df = add_calendar(df, args.tz)

    # (a) Month
    mon = (df.groupby("month", as_index=False)["kwh"].sum()
             .sort_values("month"))
    plot_bar(
        mon["month"], mon["kwh"],
        xlabel="Month", ylabel="Total Charging Demand (kWh)",
        title="Charging Demand by Month",
        out_png=out_dir / f"{args.domain}_charging_demand_by_month.png"
    )

    # (b) Day of Week (0=Mon … 6=Sun)
    dow = (df.groupby("dow", as_index=False)["kwh"].sum()
             .sort_values("dow"))
    plot_bar(
        dow["dow"], dow["kwh"],
        xlabel="Day of Week (0=Mon, 6=Sun)", ylabel="Total Charging Demand (kWh)",
        title="Charging Demand by Day of Week",
        out_png=out_dir / f"{args.domain}_charging_demand_by_dow.png"
    )

    # (c) Day Type (Weekday/Weekend)
    dtype = (df.groupby("day_type", as_index=False)["kwh"].sum()
               .sort_values("day_type"))
    plot_bar(
        dtype["day_type"], dtype["kwh"],
        xlabel="Day Type", ylabel="Total Charging Demand (kWh)",
        title="Charging Demand by Day Type",
        out_png=out_dir / f"{args.domain}_charging_demand_by_daytype.png"
    )

    # (d) Hour of Day (라인)
    hod = (df.groupby("hour", as_index=False)["kwh"].sum()
             .sort_values("hour"))
    plot_line(
        hod["hour"], hod["kwh"],
        xlabel="Hour of Day (local)", ylabel="Total Charging Demand (kWh)",
        title="Charging Demand by Hour of Day",
        out_png=out_dir / f"{args.domain}_charging_demand_by_hour.png"
    )

    # (d1) Hour of Day — Weekday
    hod_wd = (df[df["day_type"] == "Weekday"]
                .groupby("hour", as_index=False)["kwh"].sum())
    hod_wd = pad_hours(hod_wd, hour_col="hour", value_col="kwh").sort_values("hour")

    plot_line(
        hod_wd["hour"], hod_wd["kwh"],
        xlabel="Hour of Day (local)", ylabel="Total Charging Demand (kWh)",
        title="Charging Demand by Hour of Day — Weekday",
        out_png=out_dir / f"{args.domain}_charging_demand_by_hour_weekday.png"
    )

    # (d2) Hour of Day — Weekend
    hod_we = (df[df["day_type"] == "Weekend"]
                .groupby("hour", as_index=False)["kwh"].sum())
    hod_we = pad_hours(hod_we, hour_col="hour", value_col="kwh").sort_values("hour")

    plot_line(
        hod_we["hour"], hod_we["kwh"],
        xlabel="Hour of Day (local)", ylabel="Total Charging Demand (kWh)",
        title="Charging Demand by Hour of Day — Weekend",
        out_png=out_dir / f"{args.domain}_charging_demand_by_hour_weekend.png"
    )

    print(f"[ok] saved figures to {out_dir}")

if __name__ == "__main__":
    main()
