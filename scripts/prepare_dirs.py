import os, sys, yaml, pathlib  # 표준 라이브러리와 yaml 파서 임포트

def main(cfg_path: str):
    # 설정 파일 경로(cfg_path)를 받아 디렉터리 구조를 준비하는 메인 함수
    cfg = yaml.safe_load(open(cfg_path, "r", encoding="utf-8"))  # YAML 파일 읽어 파이썬 객체로 변환
    paths = cfg["paths"]  # project.yaml의 paths 섹션을 가져옴

    # 필수 경로 생성
    for k in ["raw","proc","beam_in","beam_out","features","joins"]:
        # parents=True는 상위 디렉터리가 없으면 함께 생성, exist_ok=True는 이미 있어도 에러 없이 통과
        pathlib.Path(paths[k]).mkdir(parents=True, exist_ok=True)

    # 루트 하위 폴더 자리표시자 유지
    roots = [".","data_raw","data_proc","beam","features","experiments","reports","scripts","configs"]
    for r in roots:
        pathlib.Path(r).mkdir(parents=True, exist_ok=True)  # 루트 목록의 디렉터리 생성(이미 있어도 무시)
        # .gitkeep 파일을 만들어 빈 디렉터리를 Git에 보존(없으면 새로 생성, 있으면 수정하지 않음)
        open(os.path.join(r, ".gitkeep"), "a").close()

    print("[prepare] Folders ready.")  # 작업 완료 표시

if __name__ == "__main__":
    # 스크립트를 직접 실행할 때의 진입점
    cfg = "configs/project.yaml"  # 기본 설정 파일 경로(인수가 없을 때 사용)
    if len(sys.argv) > 1:
        cfg = sys.argv[-1]  # 커맨드라인 인수가 있으면 마지막 값을 설정 파일 경로로 사용
    main(cfg)  # 디렉터리 준비 실행
