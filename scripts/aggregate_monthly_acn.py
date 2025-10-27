# scripts/aggregate_monthly_acn.py
import json                 # JSONL 파일 파싱에 사용
from pathlib import Path    # 파일 경로 조작 (Windows 경로 지원)
from datetime import datetime  # 년-월-일 처리(월 집계용)
import pandas as pd         # 데이터프레임 및 집계
import numpy as np          # 수치 계산 (예: np.arange)
from dateutil import parser as dp  # 다양한 날짜 문자열 파싱

# 입력/출력 디렉터리 설정
RAW_DIR = Path("data_raw/acn")                        # 원시 JSONL 파일 위치
OUT_DIR = Path("data_proc/qc"); OUT_DIR.mkdir(parents=True, exist_ok=True)  # 출력 CSV 디렉터리(자동 생성)
REP_DIR = Path("reports/figs"); REP_DIR.mkdir(parents=True, exist_ok=True)  # 그래프 저장 디렉터리(자동 생성)

def iter_sessions():
    """
    Read JSONL files: sessions_<site>_<YYYY-MM>.jsonl
    Yield: (site, station_id, timestamp, kwh) with basic robustness.

    동작 요약:
    - RAW_DIR에서 sessions_*.jsonl 파일을 찾음
    - 각 라인을 JSON으로 파싱, 필요한 필드(stationID, kWhDelivered, connectionTime) 검사
    - kWh 문자열에 쉼표가 있으면 제거 후 float로 변환
    - 음수/0 에너지는 무시
    - 날짜 문자열을 dateutil.parser로 파싱하여 datetime 객체로 변환
    - (site, station_id, datetime, kwh) 튜플을 yield
    """
    for p in sorted(RAW_DIR.glob("sessions_*.jsonl")):
        parts = p.stem.split("_")
        if len(parts) < 3:
            continue  # 파일명 포맷이 맞지 않으면 건너뜀
        site = parts[1]  # 예: caltech | jpl | office001
        with p.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue  # 빈 라인 무시
                try:
                    obj = json.loads(line)
                except Exception:
                    continue  # JSON 파싱 실패 라인 무시
                sid = str(obj.get("stationID", "")).strip().lower()  # station ID 표준화(소문자)
                kwh_raw = obj.get("kWhDelivered", None)
                ct = obj.get("connectionTime", None)
                if not sid or kwh_raw is None or ct is None:
                    continue  # 필수 필드 없으면 건너뜀
                try:
                    # kWh가 문자열일 경우 쉼표 제거 후 float 변환
                    kwh = float(kwh_raw.replace(",", "")) if isinstance(kwh_raw, str) else float(kwh_raw)
                except Exception:
                    continue  # 숫자 변환 실패 시 건너뜀
                if kwh <= 0:
                    continue  # 에너지가 0 이하이면 세션으로 보지 않음
                try:
                    t0 = dp.parse(ct)  # 다양한 포맷의 날짜 문자열 파싱
                except Exception:
                    continue  # 날짜 파싱 실패 시 건너뜀
                yield site, sid, t0, kwh  # 호출자에게 안전한 튜플 제공

def make_monthly():
    """Build monthly totals per site + overall (acn_all).

    동작 요약:
    - iter_sessions()에서 모든 세션을 읽어 (site, station_id, month(1st day), kwh)로 변환
    - site별, month별로 그룹화하여 n_sessions, total_kwh, n_active_stations 집계
    - 전체(acn_all)는 month별로 전체 데이터를 그룹화하여 동일한 집계 생성
    - 결과를 합쳐 정렬된 DataFrame 반환
    """
    rows = []
    for site, sid, t0, kwh in iter_sessions():
        ym = datetime(t0.year, t0.month, 1)  # 월 단위 키 (해당 월의 1일)
        rows.append((site, sid, ym, kwh))
    df = pd.DataFrame(rows, columns=["site", "station_id", "month", "kwh"])
    if df.empty:
        raise SystemExit("no data found in data_raw/acn/*.jsonl")  # 데이터 없으면 종료

    # Site별 월 총량 집계: 세션 수, 총 kWh, 활성 스테이션 수
    out = (df.groupby(["site", "month"])
             .agg(n_sessions=("kwh", "size"),
                  total_kwh=("kwh", "sum"),
                  n_active_stations=("station_id", "nunique"))
             .reset_index())

    # ACN 전체 합계 (acn_all): 모든 site를 합쳐 month별 집계
    all_out = (df.groupby("month")
                 .agg(n_sessions=("kwh", "size"),
                      total_kwh=("kwh", "sum"),
                      n_active_stations=("station_id", "nunique"))
                 .reset_index())
    all_out.insert(0, "site", "acn_all")  # site 열을 추가하여 나중에 concat할 때 형태 통일

    monthly = pd.concat([out, all_out], ignore_index=True)          # site별 + 전체 합치기
    monthly = monthly.sort_values(["site", "month"]).reset_index(drop=True)  # 정렬 후 인덱스 리셋
    return monthly

def save_plots(monthly):
    """Draw 4 PNGs (acn_all + 3 sites) with monthly total energy bars.

    동작 요약:
    - TARGET_SITES 순서대로 각 site의 month 정렬된 total_kwh를 막대그래프로 그림
    - Matplotlib 스타일을 IEEE 1-column 기준으로 설정
    - x축 레이블(YYYY-MM)을 일정 간격으로 표시 (기본은 3칸 간격)
    - 결과를 reports/figs 디렉터리에 PNG로 저장
    """
    import matplotlib as mpl
    import matplotlib.pyplot as plt

    TARGET_SITES = ["acn_all", "caltech", "jpl", "office001"]  # 출력 우선순위(존재하지 않으면 건너뜀)

    # IEEE 1-column friendly figure size & fonts
    FIG_W, FIG_H = 3.5, 2.4
    mpl.rcParams.update({
        "figure.figsize": (FIG_W, FIG_H),
        "font.family": "serif",
        "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
        "axes.labelsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7,
        "legend.fontsize": 7, "pdf.fonttype": 42, "ps.fonttype": 42,
    })

    COLOR_BAR = "#0072BD"  # 파란 막대 색상 (원본에서 사용)

    # 사이트별로 month 기준 정렬된 DataFrame 캐시
    grouped = {site: g.sort_values("month").reset_index(drop=True)
               for site, g in monthly.groupby("site")}

    for site in TARGET_SITES:
        if site not in grouped:
            continue  # 해당 site 데이터가 없으면 건너뜀
        g = grouped[site]
        x = np.arange(len(g))  # 막대의 x 위치 인덱스

        fig, ax = plt.subplots()
        ax.bar(x, g["total_kwh"].to_numpy(),
               color=COLOR_BAR, edgecolor="black", linewidth=0.4)  # 막대 그리기

        ax.set_ylabel("Monthly total energy (kWh)")
        labels = [m.strftime("%Y-%m") for m in g["month"]]  # x축 레이블 문자열 목록

        # x축 레이블 간격 설정:
        # - 데이터가 길면(여기선 18개 초과) 3칸(step=3) 간격으로 레이블 표시
        # - 그렇지 않으면 모든 레이블 표시
        tick_idx = np.arange(0, len(labels), 3) if len(labels) > 18 else np.arange(len(labels))
        ax.set_xticks(tick_idx)  # tick 위치 설정 (정수 인덱스)
        ax.set_xticklabels([labels[i] for i in tick_idx], rotation=45, ha="right")  # tick 레이블 설정 및 회전

        fig.tight_layout()
        out_base = REP_DIR / f"monthly_total_kwh_{site}"
        fig.savefig(f"{out_base}.png", dpi=600)  # 고해상도 PNG 저장
        plt.close(fig)  # 메모리 해제

# 스크립트 직접 실행 시 동작
if __name__ == "__main__":
    monthly = make_monthly()  # 월별 집계 생성
    monthly.to_csv(OUT_DIR / "acn_monthly_raw.csv", index=False)  # 원시 집계 CSV 저장
    save_plots(monthly)  # 플롯 생성 및 저장
    print("[ok] wrote:")  # 완료 메시지
    print(" -", OUT_DIR / "acn_monthly_raw.csv")
    print(" -", REP_DIR / "monthly_total_kwh_acn_all.png")
    print(" -", REP_DIR / "monthly_total_kwh_caltech.png")
    print(" -", REP_DIR / "monthly_total_kwh_jpl.png")
    print(" -", REP_DIR / "monthly_total_kwh_office001.png")
