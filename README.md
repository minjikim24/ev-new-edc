# EV charging demand forecasting for new stations using simulation-based augmentation (US)

**Goal.** 신규 EV 충전소 수요를 외생변수(시뮬레이션)로 보강하여 예측하는 실험 코드베이스.
도메인: **ACN + Cary + Boulder (US)**, 시뮬레이션: **BEAM `sf-light`**.

---

## Quickstart

### 0) Requirements

* Windows, Python 3.9+
* VS Code + Python extension
* Git (optional: GitHub 계정)

### 1) Setup

```bash
# 가상환경 생성/활성화 (Windows CMD)
python -m venv .venv
.\.venv\Scripts\activate

# (선택) pip 업그레이드
python -m pip install --upgrade pip

# 필수 패키지
pip install pandas pyarrow pyyaml numpy pyproj tqdm fastparquet lightgbm scikit-learn statsmodels
```

### 2) Prepare project folders

```bash
python scripts/prepare_dirs.py configs/project.yaml
```

> 경로/시간해상도/스키마는 **`configs/project.yaml`**에서 일괄 관리됩니다.

---

## Project Structure

```
beam/            # BEAM 입력/출력 (sf-light, outputs)
data_raw/        # 원시 데이터(ACN/Cary/Boulder)       ← Git ignore
data_proc/       # 전처리 라벨/메타 (parquet)          ← Git ignore
features/        # 외생변수/조인 뷰 (parquet)          ← Git ignore
experiments/     # 실험 설정(YAML), runs/
scripts/         # 파이프라인 스크립트 (python)
configs/         # 전역 설정 (project.yaml)
reports/         # 결과 요약/그래프
```

---

## Data Contract (핵심 스키마)

* **labels_kwhh** — 시간별 소비 에너지
  `domain:str`, `station_id:str`, `ts:Timestamp[UTC]`, `kwh:float`

* **exog_beam** — 시뮬 기반 외생변수(랭크/신뢰도)
  `ts:Timestamp[UTC]`, `arrivals_rank:float`, `dwell_rank:float`, `congestion_rank:float`, `r:float`

* **train_matrix** — 학습용 조인 뷰
  `(domain, station_id, ts)` 키 + 정적 메타 + 캘린더 + exog*

> 모든 시간열은 **UTC** 저장, 리샘플 해상도는 `configs.project.time_resolution`(기본 `60min`).

---

## How to Run (Milestones)

1. **라벨 생성 (ACN → kWh/h)**

   * 원본 세션 CSV를 `data_raw/acn/`에 저장
   * `scripts/acn_sessions_to_labels.py` (추가 예정)
   * 출력: `data_proc/labels_kwhh/acn_*.parquet`

2. **외생변수 생성 (BEAM)**

   * `beam/sf-light` 실행 → `beam/outputs` 이벤트 파싱
   * 출력: `features/exog_beam/sf_light_rank.parquet`

3. **학습/평가 (ST2 vs ST3)**

   * `features/joins/train_matrix.parquet` 생성
   * LightGBM 회귀/핀볼 → nRMSE/MAE/SMAPE, **ST3 대비 ST2 개선률** 보고

---

## Config

* 전역 설정: `configs/project.yaml`

  * `paths.*` : 폴더 경로 (data_raw, data_proc, features, beam/outputs …)
  * `project.timezone_storage` : `"UTC"`
  * `project.time_resolution` : `"60min"`
  * `project.domains` : `["acn::caltech","acn::jpl","cary","boulder"]`
  * `schemas.*` : 필수 컬럼/타입 정의
* 스크립트는 **절대 경로 하드코딩 없이** 항상 `configs/project.yaml`을 로드.

---

## Repro Checklist

* [ ] `.venv` 활성 및 패키지 설치
* [ ] `python scripts/prepare_dirs.py configs/project.yaml` 성공
* [ ] `data_proc/labels_kwhh/*.parquet` 생성(라벨 파이프라인)
* [ ] `features/exog_beam/*.parquet` 생성(BEAM 파서)
* [ ] `features/joins/train_matrix.parquet` 생성 및 ST2/3 평가

---

## Git Workflow (간단)

```bash
git add .
git commit -m "feat: ~ or fix/chore: ~"
git push
# 처음 한 번만:
# git branch -M main
# git remote add origin https://github.com/<your-id>/ev-new.git
# git push -u origin main
```

---

## License

TBD

---

## Progress

* ✅ **Boulder 원본 세션 → (현지기간 필터) → UTC 변환**
  `scripts/boulder_filter_to_parquet.py`

  * 입력: `data_raw/boulder/Electric_Vehicle_Charging_Station_Data_Boulder.csv`
  * 기간: **America/Denver 기준 2022-09-01 ~ 2023-08-31** → UTC로 변환 후 필터
  * 출력:

    * `out/boulder_staging_202209_202308.parquet` (표준 스키마: `station_id, start_time, end_time, energy_kwh`)
    * *(선택)* `data_raw/boulder/boulder_202209_202308_raw.csv` (원본 컬럼 유지 서브셋)

* ✅ **세션 → 60분 kWh/h 라벨 생성**
  `scripts/make_labels_hourly.py`

  * 입력: `out/boulder_staging_202209_202308.parquet`
  * 출력(파티션 데이터셋): `data_proc/labels_kwhh/boulder/year=*/month=*/part-000.parquet`

* ⏳ **meta(정적 메타)**: 아직 미생성 → Day3-2에서 `data_proc/meta/boulder_stations.parquet` 예정

---

## Usage — Boulder 파이프라인

### 1) 전처리: CSV → (현지기간 필터) → UTC → staging

```bash
# 기간 경계는 스크립트 상단에서 America/Denver → UTC 변환으로 고정
python scripts/boulder_filter_to_parquet.py
# 결과: out/boulder_staging_202209_202308.parquet
```

### 2) 라벨 생성: 세션 → 60분 슬롯 kWh/h

```bash
# 고정형(스크립트 내부 경로 설정)
python scripts/make_labels_hourly.py

# 또는 argparse 버전(범용)
python scripts/make_labels_hourly.py ^
  --in out/boulder_staging_202209_202308.parquet ^
  --out data_proc/labels_kwhh/boulder ^
  --domain boulder
```

### 3) 산출물 확인

```bash
python - << "PY"
import glob, pandas as pd
paths = glob.glob(r"data_proc/labels_kwhh/boulder/year=*/month=*/part-000.parquet")
print("files:", len(paths))
df = pd.read_parquet(paths[0])
print("sample:", df.head(3))
print("time span:", df['ts'].min(), "→", df['ts'].max())
print("stations:", df['station_id'].nunique(), "rows:", len(df))
PY
```

> **Timezone 주의:** 라벨의 `ts`는 **UTC** 저장. 월 파티션을 **현지 달**로 나누려면 저장 직전
> `ts_local = df['ts'].dt.tz_convert('America/Denver')`로 `year/month`를 생성하세요.

---

## What’s Next

* **meta 스테이션 테이블 생성** → `data_proc/meta/boulder_stations.parquet`

  * 필수: `domain, station_id, lat, lon, ports, level, access`
  * 소스: 원본 컬럼 + **AFDC Station Locator API** 결합(좌표 근접/이름 유사 매칭)
  * 파생: `region3(CBD/Inner/Outer)`, `size_bin(S/M/L)`

* **Cary 파이프라인 동일 적용** → `data_proc/labels_kwhh/cary/...`

* **(옵션) ACN 라벨 생성** → `data_proc/labels_kwhh/acn/...`

---

## Known Pitfalls & Tips

* **9월 파티션이 생기는 현상**: UTC 경계로 자르면 **현지 8/31 밤**이 UTC 9/1로 넘어가 `month=09`가 생길 수 있음 → **현지 경계(America/Denver)로 필터**하면 해결.
* **ArcGIS CSV/TSV**: 탭( TSV )인 경우가 많음 → 로더에서 `sep=None → '\t'` 자동 스니핑 처리.
* **.gitignore**: `data_raw/`, `data_proc/`, `out/`, `beam/outputs/` 등 **데이터/산출물은 푸시 금지** (코드·설정만 버전관리).



