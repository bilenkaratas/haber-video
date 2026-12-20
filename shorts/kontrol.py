"""20.12.2026 (D89e): Shorts işi başında hızlı kontrol — torch/librosa kurmadan önce yapılacak bölüm var mı?
GITHUB_OUTPUT'a is_var=true|false yazar. Yalnız requests gerekir."""
import json, os, sys
from datetime import datetime, timedelta, timezone

import requests

gun = os.environ.get("GUN") or datetime.now(timezone(timedelta(hours=3))).strftime("%Y%m%d")
yeniden = os.environ.get("SHORTS_YENIDEN", "").lower() in ("1", "true", "evet")
try:
    j = requests.get(os.environ["GORSEL_URL"], params={"islem": "shorts_isleri", "gun": gun, "token": os.environ["GORSEL_TOKEN"]},
                     timeout=120).json()
    isler = j.get("isler") or []
except Exception as e:   # kontrol başarısızsa iş yine çalışsın (asıl adım hatayı gösterir)
    print("kontrol yapılamadı:", e); isler = None
if isler is None:
    var = True
else:
    bekleyen = [i["bolum"] for i in isler if i.get("mp3") and (yeniden or not i.get("yapildi"))]
    print(f"{gun}: {len(isler)} hazır bölüm, Shorts bekleyen: {bekleyen or 'yok'}")
    var = bool(bekleyen)
with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as f:
    f.write(f"is_var={'true' if var else 'false'}\n")
