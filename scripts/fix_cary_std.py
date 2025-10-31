import pandas as pd

IN  = r"data_raw\cary\cary_202201_202212_raw.csv"
OUT = r"data_raw\cary\cary_202201_202212_raw.std.csv"

# 1) BOM 안전하게 읽기
df = pd.read_csv(IN, dtype=str, engine="python", encoding="utf-8-sig")

# 2) 헤더 정리: BOM/따옴표/양쪽 공백 제거
cols = (pd.Index(df.columns.astype(str))
        .str.replace(r"^\ufeff", "", regex=True)
        .str.replace('"', "", regex=False)
        .str.strip())
df.columns = cols

# 3) Station Name -> Station_Name (여러 변형 대응)
cands = [c for c in df.columns if c.lower().replace("_"," ") == "station name"]
if cands:
    df.rename(columns={cands[0]: "Station_Name"}, inplace=True)

# 4) Address 만들기: Address 없으면 Address 1/2 합치기
def pick(regex):
    m = df.columns.str.match(regex, case=False, na=False)
    return df.loc[:, m].iloc[:, 0] if m.any() else pd.Series([""] * len(df))

if "Address" not in df.columns:
    a1 = pick(r"^address\s*1$")
    a2 = pick(r"^address\s*2$")
    df["Address"] = (a1.fillna("") + " " + a2.fillna("")).str.strip()

# 5) 저장
df.to_csv(OUT, index=False)
print("[ok] wrote:", OUT)
print("[cols]", df.columns.tolist())
