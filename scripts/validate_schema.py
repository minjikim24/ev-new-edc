# ...existing code...
import sys, yaml, pandas as pd
from pathlib import Path

# check: 주어진 parquet 파일(path)이 스펙(spec)을 만족하는지 검증
# - path: Path 객체 (검증할 parquet 파일 경로)
# - spec: 스키마 사양(dict), project.yaml의 각 엔티티(예: labels_kwhh)의 정의
def check(path: Path, spec: dict):
    # 파일이 없으면 아직 준비되지 않은 상태로 간주하고 건너뜀(성공으로 처리)
    if not path.exists():
        print(f"[skip] {path} (not found yet)"); return True

    # parquet 파일을 pandas DataFrame으로 읽음
    df = pd.read_parquet(path)

    # 스펙에서 required 필드 집합을 가져와 DataFrame 컬럼과 비교
    need = set(spec["required"])
    ok = need.issubset(df.columns)              # 모든 필수 컬럼이 있는지 여부
    miss = list(need - set(df.columns))         # 누락된 필드 목록

    # 검사 결과 출력(파일명, 컬럼 상태, 행 수, 누락 필드)
    print(f"[check] {path.name}: cols_ok={ok}, rows={len(df)}, missing={miss}")
    return ok                                   # True면 스펙 통과

if __name__ == "__main__":
    # 커맨드라인 인수로 설정 파일 경로를 받을 수 있음(없으면 기본값 사용)
    cfg_path = sys.argv[1] if len(sys.argv) > 1 else "configs/project.yaml"

    # YAML 설정 파일 로드 -> 파이썬 dict
    cfg = yaml.safe_load(open(cfg_path, encoding="utf-8"))

    # P: paths 섹션, S: schemas 섹션 (project.yaml의 해당 맵)
    P, S = cfg["paths"], cfg["schemas"]

    # 검사할 구체적인 parquet 파일 경로들(프로젝트 디렉터리 구조에 따른 상대 경로)
    labels = Path(P["proc"]) / "labels_kwhh" / "sample.parquet"
    exog   = Path(P["features"]) / "exog_beam" / "sf_light_rank.parquet"

    # 전체 상태 집계용 플래그(모든 검사 통과해야 True)
    ok = True
    ok &= check(labels, S["labels_kwhh"])      # 라벨(타깃) 파일 검사
    ok &= check(exog,   S["exog_beam"])        # 외생변수(beam) 파일 검사

    # 최종 결과 출력
    print("[validate]", "OK" if ok else "FAILED")
# ...existing code...