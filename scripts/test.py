# 임시 파이썬 프롬프트/스크립트
import os, pandas as pd
from join_meta_afdc import fetch_afdc, CITY_CONF   # 같은 폴더에 있다면
afdc = fetch_afdc(CITY_CONF["boulder"]["city"], CITY_CONF["boulder"]["state"], os.getenv("NREL_API_KEY"))
print(afdc[afdc["address"].str.contains("spruce", case=False, na=False)][["afdc_station_name","address"]])
