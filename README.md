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
