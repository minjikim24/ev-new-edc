import json
import argparse
from pathlib import Path
import re
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

# zoneinfo 백업
try:
    from zoneinfo import ZoneInfo
except ImportError:
    from backports.zoneinfo import ZoneInfo

# ---------- 유틸: 라벨 로딩 (ACN: site_id 파티션 포함) ----------
def load_acn_labels(root: Path) -> pd.DataFrame:
    """
    root: 디렉터리(파케이 다수) 또는 단일 파일(예: acn_caltech.parquet)
    반환: [domain, site_id, station_id, ts(UTC tz-aware), kwh]
    """
    root = Path(root)
    if root.is_file():
        paths = [root]
    elif root.is_dir():
        paths = list(root.rglob("*.parquet"))
    else:
        raise FileNotFoundError(root)

    if not paths:
        raise FileNotFoundError(f"No parquet under {root}")

    dfs = []
    for p in paths:
        df = pd.read_parquet(p)

        # 필드 표준화
        if "ts" in df.columns:
            df["ts"] = pd.to_datetime(df["ts"], utc=True)
        elif "timestamp" in df.columns:
            df["ts"] = pd.to_datetime(df["timestamp"], utc=True)
        else:
            raise ValueError(f"missing ts/timestamp column in {p}")

        if "kwh" not in df.columns:
            raise ValueError(f"missing kwh column in {p}")

        # site_id는 파일 '내용'에 이미 있다고 했으니 그대로 사용
        if "site_id" not in df.columns:
            # 최후의 보강(경로에서 추출) — 파일에 없을 때만 시도
            m = re.search(r"site_id=([^/\\]+)", str(p))
            if m:
                df["site_id"] = m.group(1)
            else:
                s = str(p).lower()
                if   "caltech"   in s: df["site_id"] = "caltech"
                elif "jpl"       in s: df["site_id"] = "jpl"
                elif "office001" in s or "office1" in s: df["site_id"] = "office001"
                else:
                    raise ValueError(f"site_id not found in data or path: {p}")

        if "domain" not in df.columns:
            df["domain"] = "acn"

        dfs.append(df[["domain","site_id","station_id","ts","kwh"]])

    return pd.concat(dfs, ignore_index=True)

# ---------- 유틸: 달/요일/시간 피처(현지시간 변환 포함) ----------
def add_local_calendar_by_group(df: pd.DataFrame, tz_map_or_str):
    """
    tz_map_or_str: "America/Los_Angeles" 같은 문자열
                   또는 {"caltech":"America/Los_Angeles", ...} dict
    site_id별로 tz_convert해서 로컬 캘린더 파생열 생성
    """
    if isinstance(tz_map_or_str, str):
        parts = [df.assign(_local=df["ts"].dt.tz_convert(tz_map_or_str))]
    else:
        parts = []
        for site, g in df.groupby("site_id"):
            tz = tz_map_or_str.get(site, "America/Los_Angeles")
            parts.append(g.assign(_local=g["ts"].dt.tz_convert(tz)))
    gdf = pd.concat(parts, ignore_index=True)

    gdf["year"]  = gdf["_local"].dt.year
    gdf["month"] = gdf["_local"].dt.month
    gdf["dow"]   = gdf["_local"].dt.dayofweek
    gdf["hour"]  = gdf["_local"].dt.hour
    gdf["day_type"] = gdf["dow"].map(lambda d: "Weekday" if d < 5 else "Weekend")
    return gdf.drop(columns=["_local"])

# ---------- 플롯 유틸 (색 미지정: Matplotlib 기본 팔레트 사용) ----------
def plot_bar(x, y, xlabel, ylabel, title, out_png):
    import pandas as _pd
    fig, ax = plt.subplots()
    ax.bar(x, y)
    ax.set_xlabel(xlabel); ax.set_ylabel(ylabel); ax.set_title(title)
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
    plt.close(fig)

def plot_line(x, y, xlabel, ylabel, title, out_png):
    import pandas as _pd
    fig, ax = plt.subplots()
    ax.plot(x, y, marker="o")
    ax.set_xlabel(xlabel); ax.set_ylabel(ylabel); ax.set_title(title)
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
    plt.close(fig)

def pad_hours(df_hour: pd.DataFrame, hour_col="hour", value_col="kwh") -> pd.DataFrame:
    full = pd.DataFrame({hour_col: range(24)})
    out = full.merge(df_hour, how="left", on=hour_col)
    out[value_col] = out[value_col].fillna(0)
    return out

# ---------- 사이트별/전체 6개 Figure 생성 ----------
def make_six_figs(df_local: pd.DataFrame, name_key: str, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)

    # (1) Month
    mon = df_local.groupby("month", as_index=False)["kwh"].sum().sort_values("month")
    plot_bar(
        mon["month"], mon["kwh"],
        xlabel="Month", ylabel="Total Charging Demand (kWh)",
        title=f"Charging Demand by Month — {name_key}",
        out_png=out_dir / f"{name_key}_charging_demand_by_month.png"
    )
    # (2) Day of Week
    dow = df_local.groupby("dow", as_index=False)["kwh"].sum().sort_values("dow")
    plot_bar(
        dow["dow"], dow["kwh"],
        xlabel="Day of Week (0=Mon, 6=Sun)", ylabel="Total Charging Demand (kWh)",
        title=f"Charging Demand by Day of Week — {name_key}",
        out_png=out_dir / f"{name_key}_charging_demand_by_dow.png"
    )
    # (3) Day Type
    dtype = df_local.groupby("day_type", as_index=False)["kwh"].sum().sort_values("day_type")
    plot_bar(
        dtype["day_type"], dtype["kwh"],
        xlabel="Day Type", ylabel="Total Charging Demand (kWh)",
        title=f"Charging Demand by Day Type — {name_key}",
        out_png=out_dir / f"{name_key}_charging_demand_by_daytype.png"
    )
    # (4) Hour (전체)
    hod = df_local.groupby("hour", as_index=False)["kwh"].sum().sort_values("hour")
    hod = pad_hours(hod, hour_col="hour", value_col="kwh")
    plot_line(
        hod["hour"], hod["kwh"],
        xlabel="Hour of Day (local)", ylabel="Total Charging Demand (kWh)",
        title=f"Charging Demand by Hour of Day — {name_key}",
        out_png=out_dir / f"{name_key}_charging_demand_by_hour.png"
    )
    # (5) Hour — Weekday
    hod_wd = (df_local[df_local["day_type"]=="Weekday"]
              .groupby("hour", as_index=False)["kwh"].sum())
    hod_wd = pad_hours(hod_wd, hour_col="hour", value_col="kwh").sort_values("hour")
    plot_line(
        hod_wd["hour"], hod_wd["kwh"],
        xlabel="Hour of Day (local)", ylabel="Total Charging Demand (kWh)",
        title=f"Charging Demand by Hour of Day — {name_key} (Weekday)",
        out_png=out_dir / f"{name_key}_charging_demand_by_hour_weekday.png"
    )
    # (6) Hour — Weekend
    hod_we = (df_local[df_local["day_type"]=="Weekend"]
              .groupby("hour", as_index=False)["kwh"].sum())
    hod_we = pad_hours(hod_we, hour_col="hour", value_col="kwh").sort_values("hour")
    plot_line(
        hod_we["hour"], hod_we["kwh"],
        xlabel="Hour of Day (local)", ylabel="Total Charging Demand (kWh)",
        title=f"Charging Demand by Hour of Day — {name_key} (Weekend)",
        out_png=out_dir / f"{name_key}_charging_demand_by_hour_weekend.png"
    )

# ---------- 메인 ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="data_proc/labels_kwhh/acn")
    ap.add_argument("--out",  default="reports/figs/acn")
    ap.add_argument("--tz-default", default="America/Los_Angeles")
    ap.add_argument("--tz-map", default="", help='JSON path of {"caltech":"America/Los_Angeles",...}')
    args = ap.parse_args()

    root = Path(args.root)
    out_dir = Path(args.out); out_dir.mkdir(parents=True, exist_ok=True)

    df = load_acn_labels(root)  # domain, site_id, station_id, ts(UTC), kwh

    # TZ 매핑 준비(없으면 기본값)
    tz_map = {}
    if args.tz_map:
        tz_map = json.loads(Path(args.tz_map).read_text(encoding="utf-8"))
    if not tz_map:
        tz_map = {}  # 모두 tz-default 사용

    # ★ acn_all만: 각 행을 site별 로컬타임으로 변환 후 하나의 집계로 6개 그림 생성
    tz_map_or_str = tz_map if tz_map else args.tz_default
    df_all_local = add_local_calendar_by_group(df, tz_map_or_str)
    make_six_figs(df_all_local, "acn_all", out_dir)

    print(f"[ok] saved ACN (acn_all only) figures to {out_dir}")

if __name__ == "__main__":
    main()
