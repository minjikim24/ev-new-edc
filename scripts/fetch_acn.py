# scripts/fetch_acn.py
import os, sys, json, requests
from datetime import datetime

API_BASE = "https://ev.caltech.edu/api/v1/sessions"

def fetch_month(site: str, start_gmt: str, end_gmt: str, out_path: str):
    """start_gmt, end_gmt 예: 'Mon, 01 Jan 2024 00:00:00 GMT'"""
    key = os.environ.get("ACN_API_KEY", "").strip()
    assert key, "환경변수 ACN_API_KEY 가 필요합니다"
    
    #headers = {"x-api-key": key}
    headers = {"Authorization": f"Bearer {key}"}
    params = {
        "where": f'connectionTime>="{start_gmt}" and connectionTime<"{end_gmt}"'
    }
       
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    n = 0
    with open(out_path, "w", encoding="utf-8") as f:
        first = True
        url = None
        while True:
            if first:
                r = requests.get(f"{API_BASE}/{site}", params=params,
                                 headers=headers, timeout=60)
                first = False
            else:
                if not url:
                    break
                r = requests.get(url, headers=headers, timeout=60)

            r.raise_for_status()            
            payload = r.json()
            
            # ✅ 'data' 대신 '_items' 사용
            for row in payload.get("_items", []):
                f.write(json.dumps(row) + "\n")
                n += 1
            
            # next URL 처리
            next_link = (payload.get("_links") or {}).get("next")
            if next_link:
                if isinstance(next_link, dict):
                    next_href = next_link.get("href", "")
                else:
                    next_href = next_link
                
                if next_href and not next_href.startswith("http"):
                    url = f"https://ev.caltech.edu/api/v1/{next_href}"
                else:
                    url = next_href
            else:
                url = None

    print(f"[ok] {site}: wrote {n} sessions → {out_path}")

if __name__ == "__main__":
    # 예) python scripts/fetch_acn.py caltech 2024-07
    site = sys.argv[1]                 # caltech | jpl | office001
    ym   = sys.argv[2]                 # YYYY-MM
    start = datetime.strptime(ym+"-01", "%Y-%m-%d")
    # 다음 달 1일 계산
    if start.month == 12:
        nextm = start.replace(year=start.year+1, month=1)
    else:
        nextm = start.replace(month=start.month+1)
    start_gmt = start.strftime("%a, %d %b %Y 00:00:00 GMT")
    end_gmt   = nextm.strftime("%a, %d %b %Y 00:00:00 GMT")

    out = f"data_raw/acn/sessions_{site}_{ym}.jsonl"
    fetch_month(site, start_gmt, end_gmt, out)