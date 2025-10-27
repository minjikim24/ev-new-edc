# scripts/boulder_filter_to_parquet.py
import pandas as pd
from pathlib import Path
import re

ROOT = Path(".")  # 현재 C:\dev\ev-new 가 루트라면 .
CSV  = ROOT / "data_raw" / "boulder" / "Electric_Vehicle_Charging_Station_Data_Boulder.csv"
OUT  = ROOT / "out"; OUT.mkdir(parents=True, exist_ok=True)

START_UTC = pd.Timestamp("2022-09-01T00:00:00Z")
END_UTC   = pd.Timestamp("2023-09-01T00:00:00Z")

def read_table_safely(path: Path) -> pd.DataFrame:
    """
    1) sep=None 로 자동 스니핑 시도
    2) 실패/단일컬럼이면 sep='\t' 로 재시도 (TSV)
    3) BOM/공백 스트립
    """
    for enc in ["utf-8-sig", "utf-8"]:
        try:
            df = pd.read_csv(path, dtype=str, sep=None, engine="python", encoding=enc)
        except Exception:
            df = pd.read_csv(path, dtype=str, sep="\t", engine="python", encoding=enc)
        # 헤더 전체가 한 칼럼이면(탭 미인식) 강제로 TSV 재시도
        if len(df.columns) == 1 and "\t" in df.columns[0]:
            df = pd.read_csv(path, dtype=str, sep="\t", engine="python", encoding=enc)
        df.columns = df.columns.str.strip()
        # 정상적으로 여러 컬럼이면 리턴
        if len(df.columns) > 1:
            return df
    raise ValueError("Failed to parse table with CSV/TSV heuristics")

def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """
    ArcGIS/Excel이 붙인 언더스코어/특수문자 정리:
    - 공백 제거, 연속 언더스코어 -> 단일 '_'
    - 괄호/단위 등 특수문자 제거
    - 흔한 변형명 매핑(예: Energy__kWh_ -> Energy_kWh)
    """
    def norm(c):
        c = c.strip()
        c = re.sub(r"[^\w]+", "_", c)       # 비문자→언더스코어
        c = re.sub(r"_+", "_", c).strip("_")
        return c

    newcols = {c: norm(c) for c in df.columns}
    df = df.rename(columns=newcols)

    # 흔한 변형 보정
    fixes = {
        "Energy__kWh_": "Energy_kWh",
        "Energy_kWh_": "Energy_kWh",
        "Start_Date___Time": "Start_Date___Time",
        "End_Date___Time": "End_Date___Time",
        "Total_Duration__hh_mm_ss_": "Total_Duration_hh_mm_ss",
        "Charging_Time__hh_mm_ss_": "Charging_Time_hh_mm_ss",
    }
    for k, v in fixes.items():
        if k in df.columns and v not in df.columns:
            df.rename(columns={k: v}, inplace=True)

    return df

def to_utc(dt_col: pd.Series, tz_col: pd.Series) -> pd.Series:
    naive = pd.to_datetime(dt_col, errors="coerce", infer_datetime_format=True)
    ambiguous = tz_col.str.upper().map({"MDT": True, "MST": False})
    localized = naive.dt.tz_localize(
        "America/Denver",
        ambiguous=ambiguous,
        nonexistent="shift_forward"
    )
    return localized.dt.tz_convert("UTC")

def main():
    # 1) 읽기 + 컬럼 정규화
    df = read_table_safely(CSV)
    df = normalize_columns(df)

    # 2) 필수 컬럼 점검(정규화 후 이름 기준)
    need = ["Station_Name","Start_Date_Time","Start_Time_Zone",
            "End_Date_Time","End_Time_Zone","Energy_kWh"]
    missing = [c for c in need if c not in df.columns]
    if missing:
        raise ValueError(f"필수 컬럼 누락/이름 불일치: {missing}\n현재 컬럼: {list(df.columns)}")

    # 3) 숫자 변환
    df["Energy_kWh"] = pd.to_numeric(df["Energy_kWh"], errors="coerce")

    # 4) MST/MDT -> UTC
    df["start_utc"] = to_utc(df["Start_Date_Time"], df["Start_Time_Zone"])
    df["end_utc"]   = to_utc(df["End_Date_Time"],   df["End_Time_Zone"])
    # 5) QC
    before = len(df)
    df = df[(df["start_utc"].notna()) & (df["end_utc"].notna())]
    df = df[df["end_utc"] >= df["start_utc"]]
    df = df[df["Energy_kWh"] > 0]
    after_qc = len(df)

    # 6) 기간 필터
    dfp = df[(df["start_utc"] >= START_UTC) & (df["start_utc"] < END_UTC)].copy()
    after_period = len(dfp)

    # 7) 저장
    RAW_OUT_DIR = ROOT / "data_raw" / "boulder"
    RAW_OUT_DIR.mkdir(parents=True, exist_ok=True)

    raw_out = RAW_OUT_DIR / "boulder_202209_202308_raw.csv"
    dfp.to_csv(raw_out, index=False)
    
    std = pd.DataFrame({
        "domain":     "boulder",
        "station_id": dfp["Station_Name"].astype(str).str.strip(),
        "start_time": dfp["start_utc"],
        "end_time":   dfp["end_utc"],
        "energy_kwh": dfp["Energy_kWh"].astype(float),
    }).sort_values(["station_id","start_time"])
    std_out = RAW_OUT_DIR / "boulder_staging_202209_202308.parquet"
    std.to_parquet(std_out, index=False)

    print("=== Boulder filter → parquet ===")
    print(f"source : {CSV.resolve()}")
    print(f"rows   : total={before:,}  after_qc={after_qc:,}  after_period={after_period:,}")
    print(f"saved  : {raw_out} , {std_out}")

if __name__ == "__main__":
    if not CSV.exists():
        raise FileNotFoundError(f"CSV not found: {CSV.resolve()}")
    main()
