"""Bölüm manifestinden (konular.json) Shorts planı (20.12.2026, D89).

Kurallar:
  • Yalnız fotoğrafı olan haber konuları (haber/ekonomi/spor/kultur) Shorts'a girer; açılış, şiir, geçiş, kapanış girmez.
  • Ardışık konular bir Shorts'ta toplanır; süre (ek boşluklarla) ASGARI–AZAMI sn (80–120) arasında kalır.
  • 120 sn'den uzun tek konu, replik sınırından kısaltılır. 80 sn'ye ulaşamayan artık önceki Shorts'a sığarsa eklenir, sığmazsa atlanır.
  • Vurgu kartları: replikte geçen "17 milyar lira", "1196 gözaltı", "yüzde 30" gibi rakam+birim ifadeleri; ~20 sn'de en çok bir kart.
    Puan: para (+büyüklük) > insan sayısı (gözaltı, ölü, işçi…) > diğer; "70 ilde" gibi il sayıları kart olmaz.
"""
import hashlib, os, re, unicodedata

ASGARI, AZAMI = 80.0, 120.0
EK_BOSLUK = 0.75          # replik başına ortalama ek boşluk (kurgu 0,5–1 sn arasında rastgele koyar)
SHORTS_TURLERI = {"haber", "ekonomi", "spor", "kultur"}

PARA = r"lira|dolar|avro|euro|yen|sterlin|ruble|dinar"
INSAN = r"kişi|gözaltı|tutuklama|tutuklu|ölü|yaralı|kayıp|işçi|madenci|asker|aile|çocuk|sivil|mülteci|vaka"
DIGER = r"gemi|tanker|megavat|ton|sayfalık|konut|oy|ilde|il|yıl|ay|hafta"
# Türkçe ek: "lirayı", "liralık", "kişiyi", "işçinin" … (il/yıl/ay/hafta eksiz: "ilk", "ile", "ayrıca" yakalanmasın)
SAYI_RE = re.compile(r"(?<![\w,.])(\d{1,3}(?:[.]\d{3})+|\d+(?:,\d+)?)\s*(trilyon|milyar|milyon|bin)?\s*"
                     r"(?:((?:" + PARA + r")[a-zçğıöşü]{0,4})|((?:" + INSAN + r")[a-zçğıöşü]{0,4})|(" + DIGER + r"))\b", re.I)
YUZDE_RE = re.compile(r"\byüzde\s*(\d+(?:,\d+)?)\b", re.I)
AGIRLIK = {"trilyon": 5, "milyar": 4, "milyon": 3, "bin": 1}
KOK = {"lira": "TL", "dolar": "DOLAR", "avro": "AVRO", "euro": "AVRO", "yen": "YEN", "sterlin": "STERLİN", "ruble": "RUBLE",
       "dinar": "DİNAR", "ilde": "İL", "il": "İL"}


def birim_yaz(b):
    b = b.lower()
    for k, v in KOK.items():
        if b.startswith(k) and (k not in ("il",) or b in ("il", "ilde")):
            return v
    for k in re.split(r"\|", INSAN):
        if b.startswith(k):
            return k
    return b


def tr_buyuk(s):
    return s.replace("i", "İ").replace("ı", "I").upper()


def slug(s, n=48):
    s = s.replace("ı", "i").replace("İ", "i")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:n].rstrip("-")


def cumle(metin, k):
    bas = max(metin.rfind(". ", 0, k), metin.rfind("? ", 0, k), metin.rfind("! ", 0, k))
    bas = 0 if bas < 0 else bas + 2
    son = min([x for x in (metin.find(". ", k), metin.find("? ", k), metin.find("! ", k)) if x >= 0] or [len(metin)])
    return metin[bas:son + 1].strip()


def vurgu_adaylari(replikler, bas, son):
    aday = []
    for ri in range(bas, son + 1):
        m = replikler[ri]["metin"]
        for x in SAYI_RE.finditer(m):
            sayi, buy = x.group(1), (x.group(2) or "")
            para, insan, diger = x.group(3), x.group(4), x.group(5)
            birim = para or insan or diger
            if not buy and diger and diger.lower() in ("yıl", "ay", "hafta"):
                continue                                  # tarih/süre vurgu değil
            puan = AGIRLIK.get(buy.lower(), 0) + (2 if para else 3 if insan else 0 if diger.lower() in ("il", "ilde") else 1)
            yazi = " ".join(p for p in (sayi, buy, birim_yaz(birim)) if p)
            aday.append({"replik": ri, "konum": x.start(), "ifade": x.group(0), "buyuk": tr_buyuk(yazi), "puan": puan,
                         "alt": kisalt(cumle(m, x.start()), 95)})
        for x in YUZDE_RE.finditer(m):
            aday.append({"replik": ri, "konum": x.start(), "ifade": x.group(0), "buyuk": "%" + x.group(1), "puan": 2,
                         "alt": kisalt(cumle(m, x.start()), 95)})
    return aday


def kisalt(s, n):
    if len(s) <= n:
        return s
    return s[:n].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def plan_kur(manifest, zaman, gun_yazi, foto_yolu):
    """foto_yolu(gorsel_dict) → yerel dosya yolu ya da None. Döner: (shorts planları, atlananlar)."""
    rep = manifest["replikler"]
    kd = lambda a, b: zaman[b][1] - zaman[a][0] + EK_BOSLUK * (b - a)     # replik a..b süresi (ek boşlukla)
    konular = []
    # 21.12.2026 (D92) GÖRSEL BEKÇİSİ: bir fotoğraf (Drive kimliği ya da içerik özeti aynı) yalnız onu ilk alan konuda
    # kullanılır; sonraki konudan çıkarılır. Fotoğrafı kalmayan haber konusu başka konunun fotoğrafını ÖDÜNÇ ALMAZ:
    # başlık kartıyla girer (SHORTS_FOTOSUZ=false ise eskisi gibi atlanır). Hiç fotoğrafı olmayan Shorts üretilmez.
    fotosuz_izin = os.environ.get("SHORTS_FOTOSUZ", "true").lower() not in ("0", "false", "hayir")
    goruldu = {}
    for k in manifest["konular"]:
        fotolar = []
        for g in (k.get("gorseller") or []):
            p = foto_yolu(g)
            if not p:
                continue
            try:
                with open(p, "rb") as f: ozet = hashlib.md5(f.read()).hexdigest()
            except OSError:
                ozet = None
            anahtarlar = [x for x in (g.get("id"), ozet) if x]
            sahibi = next((goruldu[x] for x in anahtarlar if x in goruldu), None)
            if sahibi is not None and sahibi != k.get("no"):
                print(f"  ⚠ görsel bekçisi: {k.get('baslik', '')[:50]} — fotoğraf {sahibi}. konuya ait, kullanılmadı")
                continue
            for x in anahtarlar: goruldu[x] = k.get("no")
            fotolar.append(dict(yol=p, kaynak=g.get("kaynak", "")))
        tur_ok = k.get("tur") in SHORTS_TURLERI
        uygun = tur_ok and (fotolar or fotosuz_izin)
        konular.append(dict(k, fotolar=fotolar, uygun=bool(uygun)))
    gruplar, simdiki, atlanan = [], [], []

    def sure(g):
        return sum(kd(x["bas"], x["son"]) for x in g) + EK_BOSLUK * (len(g) - 1)

    def kapat():
        nonlocal simdiki
        if not simdiki:
            return
        if sure(simdiki) >= ASGARI:
            gruplar.append(simdiki)
        elif gruplar and gruplar[-1][-1]["no"] + 1 == simdiki[0]["no"] and sure(gruplar[-1] + simdiki) <= AZAMI + 5:
            gruplar[-1] = gruplar[-1] + simdiki
        else:
            atlanan.append((", ".join(x["baslik"] for x in simdiki), round(sure(simdiki), 1)))
        simdiki = []

    for k in konular:
        if not k["uygun"]:
            kapat(); continue
        if kd(k["bas"], k["son"]) > AZAMI:                    # tek başına uzun konu: replik sınırından kısalt
            kapat()
            son = k["bas"]
            while son + 1 <= k["son"] and kd(k["bas"], son + 1) <= AZAMI:
                son += 1
            gruplar.append([dict(k, son=son)]); continue
        if simdiki and sure(simdiki + [k]) > AZAMI:
            kapat()
        simdiki.append(k)
        if sure(simdiki) >= ASGARI:
            kapat()
    kapat()

    # D92: içinde hiç fotoğraflı konu olmayan Shorts yalnız kartlardan oluşurdu → atlanır
    temiz = []
    for g in gruplar:
        if any(x["fotolar"] for x in g):
            temiz.append(g)
        else:
            atlanan.append((", ".join(x["baslik"] for x in g) + " [fotoğraf yok]", round(sure(g), 1)))
    gruplar = temiz

    planlar = []
    bolum_kisa = manifest.get("bolum_anahtar") or slug(manifest.get("bolum", ""))
    if "-aksam-" in str(manifest.get("bolum", "")) and not bolum_kisa.startswith("aksam"):
        bolum_kisa = "aksam-" + bolum_kisa   # D89f: akşam Türkiye bülteninin Shorts adları sabahınkiyle çakışmasın
    for g in gruplar:
        bolumler = []
        for k in g:
            aday = sorted(vurgu_adaylari(rep, k["bas"], k["son"]), key=lambda a: (-a["puan"], a["replik"]))
            azami_kart = max(1, round(kd(k["bas"], k["son"]) / 20))
            secilen, ifadeler = [], set()
            for a in aday:
                if len(secilen) >= azami_kart or a["buyuk"] in ifadeler or a["puan"] < 1:
                    continue
                # aynı cümlede ikinci kart yok; aynı replikte en az ~6 sn ara (≈90 karakter) olsun (kartlar 5 sn)
                if any(s["replik"] == a["replik"] and (s["alt"] == a["alt"] or abs(s["konum"] - a["konum"]) < 90) for s in secilen):
                    continue
                secilen.append(a); ifadeler.add(a["buyuk"])
            kartlar = [dict(a, sure=5.0) for a in secilen]
            if not k["fotolar"]:   # D92: fotoğrafsız konu → kendi başlık kartı (başka konunun fotoğrafı değil)
                kartlar.append({"buyuk": tr_buyuk(k.get("kicker") or k.get("tur", "") or "HABER"),
                                "alt": kisalt(k["baslik"] or "", 95), "baslik_karti": True})
            bolumler.append({"replik": [k["bas"], k["son"]], "kicker": tr_buyuk(k.get("kicker") or k.get("tur", "")),
                             "baslik": k["baslik"], "fotolar": k["fotolar"], "kartlar": kartlar})
        ilk = g[0]
        etiket = []
        for k in g:
            for e in (k.get("etiketler") or [])[:2]:
                if e not in etiket:
                    etiket.append(e)
        gonderi = (ilk.get("hook") or ilk["baslik"]).strip()
        if ilk.get("aciklama"):
            gonderi += "\n\n" + ilk["aciklama"].strip()
        if len(g) > 1:
            gonderi += "\n\nAyrıca: " + "; ".join(k["baslik"] for k in g[1:])
        gonderi += "\n\n" + " ".join("#" + e for e in etiket[:4])
        planlar.append({"ad": f"{manifest['tarih']}-{bolum_kisa}-{slug(ilk['baslik'])}", "tarih": gun_yazi,
                        "gonderi": gonderi, "bolumler": bolumler,
                        "haberler": [{"no": k["no"], "baslik": k["baslik"]} for k in g]})
    return planlar, atlanan
