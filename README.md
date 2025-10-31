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

## Known Pitfalls & Tips

* **9월 파티션이 생기는 현상**: UTC 경계로 자르면 **현지 8/31 밤**이 UTC 9/1로 넘어가 `month=09`가 생길 수 있음 → **현지 경계(America/Denver)로 필터**하면 해결.
* **ArcGIS CSV/TSV**: 탭( TSV )인 경우가 많음 → 로더에서 `sep=None → '\t'` 자동 스니핑 처리.
* **.gitignore**: `data_raw/`, `data_proc/`, `out/`, `beam/outputs/` 등 **데이터/산출물은 푸시 금지** (코드·설정만 버전관리).

좋아, 지금 README 초안 아주 탄탄해요. 아래처럼 “이어붙일 수 있는” 형태로 바로 추가/수정하면 딱 맞습니다. (복붙해서 README에 넣어도 흐름이 자연스럽게 이어지도록 작성했어요.)

---

## US 오픈데이터 라벨·메타 구축

**목표 산출물**

* `data_proc/labels_kwhh/{boulder|cary}/year=*/...parquet`  (세션→시간별 kWh/h)
* `data_proc/meta/{boulder|cary}_stations.parquet`          (AFDC 결합 메타)
* `data_proc/meta/acn_stations.parquet`                     (최소 메타)
* `data_proc/fact/{acn|boulder|cary}_fact.parquet`          (라벨+메타 조인 팩트)

### 1) 라벨(kWh/h) 생성 (세션→슬롯)

> 모든 타임스탬프는 **UTC**로 저장 (내부 규칙).

* Boulder (현지 America/Denver 기준 2022-09–2023-08):

```bash
# 표준화된 원시 → 시간별 라벨
python scripts/sessions_to_kwhh_generic.py ^
  --in  data_raw/boulder/boulder_202209_202308_raw.std.csv ^
  --tz  America/Denver ^
  --start 2022-09-01 --end 2023-09-01 ^
  --out data_proc/labels_kwhh/boulder
```

* Cary (America/New_York, 타임존 보정으로 **2021-12~2022-12** 포함):

```bash
python scripts/sessions_to_kwhh_generic.py ^
  --in  data_raw/cary/cary_202201_202212_raw.std.csv ^
  --tz  America/New_York ^
  --start 2021-12-01 --end 2023-01-01 ^
  --out data_proc/labels_kwhh/cary
```

> 스키마 표준화 규칙: `station_id, start_time, end_time, energy_kwh` → (분해) → `station_id, ts(UTC), kwhh`.

### 2) 메타 생성/조인 (AFDC)

* NREL AFDC API 키 필요
  Windows(CMD):

  ```bat
  setx NREL_API_KEY YOUR_KEY_HERE
  ```
* 자동 결합 + 수동 보정(필요 시) 파이프라인:

```bash
# 1) 자동 결합
python scripts/join_meta_afdc.py --domain boulder --csv data_raw/boulder/boulder_202209_202308_raw.std.csv --score_cutoff 70
python scripts/join_meta_afdc.py --domain cary    --csv data_raw/cary/cary_202201_202212_raw.std.csv    --score_cutoff 70

# 2) 낮은 스코어 후보 생성(반경 600m Top-5)
python scripts/make_manual_candidates.py --domain boulder --csv ... --unmatched data_proc/meta/boulder_stations_unmatched.csv --near_m 600 --topk 5
python scripts/make_manual_candidates.py --domain cary    --csv ... --unmatched data_proc/meta/cary_stations_unmatched.csv    --near_m 600 --topk 5

# 3) manual_map 확인/수정 후 재실행(수동 매핑 반영)
python scripts/join_meta_afdc.py --domain boulder --csv ...
python scripts/join_meta_afdc.py --domain cary    --csv ...
```

* ACN은 최소 메타 생성(대부분 L2, 포트/좌표 미상은 NaN/Unknown):

```bash
python scripts/make_meta_acn_min.py
# → data_proc/meta/acn_stations.parquet
```

### 3) 팩트테이블(라벨↔메타) 생성

```bash
# 도메인별
python scripts/build_fact.py --domain boulder    # (기본 years=2022,2023)
python scripts/build_fact.py --domain cary       # (기본 2021-12~2022-12)
python scripts/build_fact.py --domain acn        # (전체)

# 한 번에 + 통합본(all_domains)까지
python scripts/build_fact.py --domain all
```

**출력**

* `data_proc/fact/{domain}_fact.parquet`
* (옵션) `data_proc/fact/all_domains_fact.parquet`

**QC 스냅**

```bash
python - <<'PY'
import pandas as pd
for d in ["boulder","cary","acn"]:
    f=f"data_proc/fact/{d}_fact.parquet"; df=pd.read_parquet(f)
    print(d, "rows:", len(df), "stations:", df['station_id'].nunique(),
          "span:", df['ts'].min(), "→", df['ts'].max())
PY
```

---

## Scripts (현재 저장된 핵심 스크립트)

* `scripts/standardize_cary.py`, `scripts/fix_cary_std.py`
  Cary 원본 헤더/인코딩 표준화
* `scripts/join_meta_afdc.py`, `scripts/make_manual_candidates.py`
  AFDC 자동/수동 결합
* `scripts/make_meta_acn_min.py`
  ACN 최소 메타 생성
* `scripts/build_fact.py`
  라벨↔메타 조인 + 캘린더 파생 → 팩트 저장
* `scripts/sessions_to_kwhh_generic.py` *(공통 라벨 생성기; 필요 시 저장)*

---

## Config Tips

* `configs/project.yaml`에서 **시간해상도(예: 60min)**, **저장 경로**, **도메인 프리셋(기간/연도)** 을 한 곳에서 관리하세요.
* Day3 기준 기본 프리셋

  * Boulder: `years=[2022, 2023]`
  * Cary: `start=2021-12-01, end=2023-01-01`
  * ACN: 필터 없음

---

## What’s Next

* **BEAM `sf-light` 외생변수** 추출(도시 공통 특징: 시간대별 속도/혼잡·도착/체류 랭크)
  → `features/exog_beam/sf_light_rank.parquet`
* **팩트 조인**: `fact ⟵(left) exog_beam`
  → `features/joins/{domain}_train_matrix.parquet`
* **ST2 vs ST3 실험**: LightGBM·핀볼 회귀, **sMAPE/nRMSE**, 개선률 목표(예: nRMSE 10–15%+)

---

## Known Pitfalls (정리)

* **타임존 이중 변환**: 로컬 파싱→즉시 UTC 변환 → 내부는 항상 UTC
* **메타 Unknown**: 초기에 `level/ports/network` 미상은 허용, 나중에 보강
* **스테이션 키**: 가능하면 **포트 단위**(station_id)로 통일
* **AFDC 스로틀**: 429/5xx 재시도 구현함 (`join_meta_afdc.py`)

---

## Changelog (요약)

* Day3: Boulder/Cary 라벨·메타 구축 + ACN 최소 메타 + 팩트테이블 생성 완료
* `build_fact.py`가 에너지 컬럼 자동 식별(`kwhh/kwh/energy_kwh…`) 및 `station_id` 표준화 지원

---

### 참고: .gitignore 권장

```
data_raw/
data_proc/
features/
beam/outputs/
reports/figs/
*.parquet
*.csv
```

---




