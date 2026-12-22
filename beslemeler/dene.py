"""D94 (23.12.2026): Google sunucusunu reddeden besleme adresleri GitHub'dan açılıyor mu? Yalnız dener:
hiçbir yere haber yazmaz, gizli anahtar kullanmaz. Bot denetimi ve ücretli duvar aşılmaz; reddeden site atlanır."""
import re, sys, time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import requests

UA = "HaberOkuyucu/1.0 (+https://github.com/bilenkaratas/haber-video; RSS reader)"
ADRESLER = [
    "https://www.bta.bg/en/rss/free",
    "https://www.timesofisrael.com/feed/",
    "https://www.haaretz.com/srv/haaretz-latest-headlines",
    "https://www.thecable.ng/feed",
    "https://addisstandard.com/feed/",
    "https://www.bls.gov/feed/bls_latest.rss",
    "https://www.972mag.com/feed/",
    "https://tvn24.pl/najnowsze.xml",
    "https://www.geo.tv/rss/1/1",
    "http://www.cubadebate.cu/feed/",
]


def tarih(s):
    s = (s or "").strip()
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def dene(u):
    try:
        r = requests.get(u, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml, */*"}, timeout=25)
    except Exception as e:
        return f"HATA {type(e).__name__}"
    m = re.findall(r"<(?:item|entry)[\s>].*?</(?:item|entry)>", r.text, re.S)
    if r.status_code != 200 or not m:
        return f"HTTP {r.status_code} · besleme değil ({len(r.content)} bayt)"
    al = lambda x, a: (re.search(rf"<{a}[^>]*>(.*?)</{a}>", x, re.S) or [None, ""])[1]
    ts = [t for t in (tarih(al(x, "pubDate") or al(x, "published") or al(x, "updated") or al(x, "dc:date")) for x in m) if t]
    sinir = datetime.now(timezone.utc) - timedelta(hours=24)
    oz = sum(1 for x in m if len(re.sub(r"<[^>]+>|<!\[CDATA\[|\]\]>", "", al(x, "description") or al(x, "summary")).strip()) > 40)
    return f"HTTP 200 · {len(m)} haber · özetli {oz} · son 24 sa {sum(t >= sinir for t in ts)} · en yeni {max(ts):%d.%m %H:%M} UTC" if ts else f"HTTP 200 · {len(m)} haber · özetli {oz} · tarih yok"


for u in (sys.argv[1:] or ADRESLER):
    print(f"{u}  →  {dene(u)}", flush=True)
    time.sleep(1)
