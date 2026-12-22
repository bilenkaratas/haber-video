"""D95 (23.12.2026): beslemeler/liste.txt'deki RSS'leri okur, haber_gorsel üzerinden Drive'a bırakır (news oradan okur).
Reddeden site zorlanmaz, atlanır. İçerik iş günlüğüne ya da depoya yazılmaz. --kuru: göndermeden dener."""
import os, re, sys, time
import requests

UA = "HaberOkuyucu/1.0 (+https://github.com/bilenkaratas/haber-video; RSS reader)"
KURU = "--kuru" in sys.argv
KOK = os.path.dirname(os.path.abspath(__file__))


def coz(r):
    """XML bildirimindeki kodlama HTTP başlığından önce gelir; çıktı UTF-8 bildirilir."""
    m = re.search(rb'<\?xml[^>]*encoding=["\']([\w\-]+)', r.content[:300])
    try:
        t = r.content.decode(m[1].decode() if m else "utf-8", "replace")
    except LookupError:
        t = r.content.decode("utf-8", "replace")
    return re.sub(r'(<\?xml[^>]*encoding=["\'])[\w\-]+', r"\1UTF-8", t.lstrip("\ufeff"), count=1)


def oku(u):
    r = requests.get(u, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml, */*"}, timeout=40)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    t = coz(r)
    n = len(re.findall(r"<(?:item|entry)[\s>]", t))
    if not n:
        raise RuntimeError("besleme değil")
    return t, n


def gonder(u, t):
    son = ""
    for d in range(3):
        try:
            j = requests.post(os.environ["GORSEL_URL"], json={"token": os.environ["GORSEL_TOKEN"], "islem": "besleme", "adres": u, "metin": t}, timeout=180).json()
            if j.get("ok"):
                return
            son = str(j.get("hata"))
            if son == "iş yok":
                raise SystemExit("haber_gorsel'in eski sürümü yayında: Dağıt → Dağıtımları yönet → Yeni sürüm gerekli.")
        except (requests.RequestException, ValueError) as e:
            son = type(e).__name__          # adres günlüğe yazılmaz
        time.sleep(5 * (d + 1))
    raise RuntimeError("gönderilemedi: " + son)


tamam = 0
adresler = [s.strip() for s in open(os.path.join(KOK, "liste.txt"), encoding="utf-8") if s.strip() and not s.startswith("#")]
for u in adresler:
    try:
        t, n = oku(u)
        if not KURU:
            gonder(u, t)
        tamam += 1
        print(f"✓ {u}: {n} haber" + (" (kuru)" if KURU else ""), flush=True)
    except Exception as e:
        print(f"✗ {u}: {e if isinstance(e, RuntimeError) else type(e).__name__}", flush=True)
sys.exit(0 if tamam else 1)
