#!/usr/bin/env python3
"""
Sınıfın Sesi · dikey haber videosu üretici

Apps Script web uygulamasından (Gorsel.gs) "GÖRSEL HAZIR" haberleri alır:
  1) her fotoğrafı 1080×1920 (9:16) düzenler (bulanık dolgu + tam fotoğraf, kırpmasız)
  2) her haber için en çok 45 sn'lik dikey video yapar (yavaş yakınlaşma, geçiş,
     başlık + ekran cümleleri, kaynak notu, isteğe bağlı müzik)
  3) sonuçları Drive'a geri yükler: dikey/NN.jpg, kapak.jpg, <kimlik>.mp4

Kullanım
  Web:   GORSEL_URL=... GORSEL_TOKEN=... python render.py
  Yerel: python render.py --yerel ornek/isler.json --cikti cikti
         (isler.json içinde gorseller: [{"yol": "foto.jpg", "kaynak": "site.com"}])
Gerekenler: Python 3.9+, Pillow, requests, ffmpeg (PATH'te)
"""
import argparse, base64, io, json, math, os, shutil, subprocess, sys, tempfile, time
from datetime import datetime

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

W, H = 1080, 1920
FPS = 30
GECIS = 0.5          # geçiş süresi (sn)
YAKINLASMA = 0.07    # slayt boyunca %7 zoom
ZP_KAT = 1.5           # zoompan girdisi kaç kat büyük (yumuşak hareket için)
PARCA = 5 * 1024 * 1024
KOK = os.path.dirname(os.path.abspath(__file__))
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
         "Eylül", "Ekim", "Kasım", "Aralık"]
VURGU = (214, 40, 40)
SARI = (255, 212, 0)
HOOK_SURE = 3.2      # açılış kancası (sn)
SLOGAN_SURE = 4.2    # kapanış sloganı (sn)
SLOGANLAR = [        # Apps Script slogan göndermezse kullanılır
    "Birlikte durursak kazanırız.",
    "Emek kazanacak, insanlık kazanacak.",
    "Haberi bil, sesini yükselt.",
    "Karanlık uzun sürmez; sabah bizim.",
    "Yalnız değilsin. Biz çoğuz.",
    "Bugün öğrendik, yarın değiştireceğiz.",
]
CTA = "Günün bülteni: Telegram @gunluk_haber"

# ------------------------------------------------------------------ yazı tipi
def _font_yolu(kalin):
    adaylar = [os.path.join(KOK, "assets", "font-bold.ttf" if kalin else "font.ttf")]
    if kalin:
        adaylar += ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                    r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf",
                    "/System/Library/Fonts/Supplemental/Arial Bold.ttf"]
    else:
        adaylar += ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                    r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf",
                    "/System/Library/Fonts/Supplemental/Arial.ttf"]
    for a in adaylar:
        if os.path.exists(a):
            return a
    raise SystemExit("Türkçe karakterli bir TTF yazı tipi bulunamadı; assets/font.ttf ve font-bold.ttf koyun.")

_fcache = {}
def font(boy, kalin=False):
    k = (boy, kalin)
    if k not in _fcache:
        _fcache[k] = ImageFont.truetype(_font_yolu(kalin), boy)
    return _fcache[k]

# ------------------------------------------------------------------ görsel
def kapla(img, w, h):
    """Kırparak doldur (cover)."""
    return ImageOps.fit(img, (w, h), Image.LANCZOS, centering=(0.5, 0.4))

def sigdir(img, w, h):
    """Kırpmadan sığdır (contain)."""
    o = min(w / img.width, h / img.height)
    return img.resize((max(1, round(img.width * o)), max(1, round(img.height * o))), Image.LANCZOS)

def dikey_kare(img):
    """Fotoğrafı 1080×1920 düzenle: bulanık arka plan + kırpılmamış fotoğraf."""
    img = ImageOps.exif_transpose(img).convert("RGB")
    oran = img.width / img.height
    if 0.5 <= oran <= 0.62:                       # zaten neredeyse 9:16
        return kapla(img, W, H)
    arka = kapla(img, W, H).filter(ImageFilter.GaussianBlur(48))
    arka = ImageEnhance.Brightness(arka).enhance(0.42)
    on = sigdir(img, W, 1260)
    if on.width < W and on.height < 1260:         # küçük fotoğrafı büyüt
        on = sigdir(img.resize((img.width * 2, img.height * 2), Image.LANCZOS), W, 1260)
    y = 250 + (1260 - on.height) // 2
    # fotoğrafın altına hafif gölge
    golge = Image.new("L", (on.width + 60, on.height + 60), 0)
    ImageDraw.Draw(golge).rectangle([30, 30, on.width + 30, on.height + 30], fill=150)
    golge = golge.filter(ImageFilter.GaussianBlur(22))
    arka.paste((0, 0, 0), ((W - on.width) // 2 - 30, y - 20), golge)
    arka.paste(on, ((W - on.width) // 2, y))
    return arka

def yazisiz_zemin():
    """Fotoğraf bulunamazsa koyu degrade zemin."""
    z = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(z)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(70 * (1 - t) + 12 * t), int(14 * (1 - t) + 10 * t), int(18 * (1 - t) + 14 * t)))
    return z

def sar(metin, f, genislik, d):
    kelimeler, satirlar, s = metin.split(), [], ""
    for k in kelimeler:
        dene = (s + " " + k).strip()
        if d.textlength(dene, font=f) <= genislik:
            s = dene
        else:
            if s:
                satirlar.append(s)
            s = k
    if s:
        satirlar.append(s)
    return satirlar

def katman(baslik, metin, sira, toplam, kaynak, tarih, marka, tur, cta=CTA):
    """Saydam yazı katmanı (RGBA). tur: hook | baslik | metin | slogan"""
    if tur == "hook":
        return hook_katmani(metin, sira, toplam, marka)
    if tur == "slogan":
        return slogan_katmani(metin, sira, toplam, marka, cta)
    ilk = tur == "baslik"
    k = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(k)
    # alt karartma
    for y in range(1020, H):
        a = int(235 * min(1, (y - 1020) / 520) ** 1.2)
        d.line([(0, y), (W, y)], fill=(0, 0, 0, a))
    # üst karartma
    for y in range(0, 330):
        d.line([(0, y), (W, y)], fill=(0, 0, 0, int(150 * (1 - y / 330))))
    ilerleme(d, sira, toplam)   # hikâye tarzı ilerleme çubukları
    # marka + tarih
    fm = font(34, True)
    mw = d.textlength(marka, font=fm)
    d.rounded_rectangle([60, 180, 60 + mw + 44, 240], 10, fill=VURGU + (255,))
    d.text((82, 210), marka, font=fm, fill="white", anchor="lm")
    d.text((W - 60, 210), tarih, font=font(30), fill=(255, 255, 255, 220), anchor="rm")

    # ana metin: Reels arayüzüne kapanmasın diye 1180–1640 arası
    alan_gen, ust, alt = W - 150, 1180, 1640
    if ilk:
        boy, kalin, satir_ara = 70, True, 1.18
    else:
        boy, kalin, satir_ara = 54, False, 1.32
    while True:
        f = font(boy, kalin)
        satirlar = sar(metin, f, alan_gen, d)
        yuk = len(satirlar) * boy * satir_ara
        if yuk <= alt - ust or boy <= 34:
            break
        boy -= 4
    y = alt - yuk
    if not ilk and baslik:      # sonraki slaytlarda küçük başlık
        fb = font(32, True)
        bs = sar(baslik, fb, alan_gen, d)[:2]
        yb = y - 30 - len(bs) * 40
        for s in bs:
            d.text((90, yb), s, font=fb, fill=(255, 205, 205, 255))
            yb += 40
    d.rectangle([60, y + 6, 68, y + yuk - boy * (satir_ara - 1) - 2], fill=VURGU + (255,))
    for s in satirlar:
        # hafif gölge
        d.text((92, y + 3), s, font=f, fill=(0, 0, 0, 160))
        d.text((90, y), s, font=f, fill="white")
        y += boy * satir_ara
    if kaynak:
        d.text((90, 1690), "Görsel: " + kaynak, font=font(26), fill=(255, 255, 255, 170))
    return k


def tr_buyuk(s):
    return s.replace("i", "İ").replace("ı", "I").upper()

def ilerleme(d, sira, toplam):
    bosluk, x0, x1, y0 = 10, 60, W - 60, 140
    gen = (x1 - x0 - bosluk * (toplam - 1)) / toplam
    for i in range(toplam):
        xa = x0 + i * (gen + bosluk)
        d.rounded_rectangle([xa, y0, xa + gen, y0 + 7], 4,
                            fill=(255, 255, 255, 235 if i <= sira else 90))

def sigan_satirlar(d, metin, kalin, boy, en_kucuk, genislik, yukseklik, ara):
    while True:
        f = font(boy, kalin)
        satirlar = sar(metin, f, genislik, d)
        if len(satirlar) * boy * ara <= yukseklik or boy <= en_kucuk:
            return f, boy, satirlar
        boy -= 4

def hook_katmani(metin, sira, toplam, marka):
    """İlk 3 sn: ekranın ortasında sarı zeminli, büyük, vurucu soru/cümle."""
    k = Image.new("RGBA", (W, H), (0, 0, 0, 105))
    d = ImageDraw.Draw(k)
    ilerleme(d, sira, toplam)
    f, boy, satirlar = sigan_satirlar(d, tr_buyuk(metin) if len(metin) < 60 else metin,
                                      True, 92, 54, W - 200, 760, 1.22)
    yuk = len(satirlar) * boy * 1.22
    y = 860 - yuk / 2
    for s in satirlar:
        g = d.textlength(s, font=f)
        x = (W - g) / 2
        d.rounded_rectangle([x - 26, y - 14, x + g + 26, y + boy * 1.08], 14, fill=SARI + (255,))
        d.text((x, y), s, font=f, fill=(15, 15, 15))
        y += boy * 1.22
    fm = font(34, True)
    mw = d.textlength(marka, font=fm)
    d.rounded_rectangle([(W - mw) / 2 - 22, 1500, (W + mw) / 2 + 22, 1560], 10, fill=VURGU + (255,))
    d.text((W / 2, 1530), marka, font=fm, fill="white", anchor="mm")
    return k

def slogan_katmani(metin, sira, toplam, marka, cta):
    """Kapanış: koyu kırmızı perde, büyük slogan, marka ve çağrı."""
    k = Image.new("RGBA", (W, H), (110, 8, 12, 205))
    d = ImageDraw.Draw(k)
    ilerleme(d, sira, toplam)
    f, boy, satirlar = sigan_satirlar(d, metin, True, 96, 56, W - 180, 700, 1.2)
    yuk = len(satirlar) * boy * 1.2
    y = 820 - yuk / 2
    for s in satirlar:
        d.text((W / 2 + 3, y + 3), s, font=f, fill=(0, 0, 0, 150), anchor="mt")
        d.text((W / 2, y), s, font=f, fill="white", anchor="mt")
        y += boy * 1.2
    d.rectangle([W / 2 - 90, y + 30, W / 2 + 90, y + 40], fill=SARI + (255,))
    d.text((W / 2, y + 110), marka, font=font(46, True), fill=SARI + (255,), anchor="mm")
    if cta:
        d.text((W / 2, 1560), cta, font=font(34), fill=(255, 255, 255, 230), anchor="mm")
    return k

# ------------------------------------------------------------------ süre
def sureler(parcalar, maks, sabit=None):
    """sabit: {indeks: saniye} — hook/slogan gibi süresi değişmeyen slaytlar."""
    sabit = sabit or {}
    d = []
    for i, p in enumerate(parcalar):
        if i in sabit:
            d.append(sabit[i]); continue
        kelime = len(p.split())
        d.append(min(8.0, max(3.6, 1.5 + kelime / 2.7)))
    toplam = sum(d) - GECIS * (len(d) - 1)
    alt = min(maks, float(os.environ.get("ALT_SANIYE", 32)))   # çok kısa kalmasın
    if toplam < alt:
        ek = (alt - toplam) / max(1, len(d) - len(sabit))
        d = [x if i in sabit else min(9.0, x + ek) for i, x in enumerate(d)]
        toplam = sum(d) - GECIS * (len(d) - 1)
    if toplam > maks:
        esnek = [x for i, x in enumerate(d) if i not in sabit]
        hedef = maks - 0.3 + GECIS * (len(d) - 1) - sum(sabit.values())
        f = hedef / sum(esnek) if esnek else 1
        d = [x if i in sabit else max(GECIS + 1.2, x * f) for i, x in enumerate(d)]
    return d

# ------------------------------------------------------------------ video
def video_yap(fotolar, katmanlar, ds, cikti, gecici):
    """ffmpeg runner'da ara sıra çöküyor (SIGSEGV): önce yakınlaşmalı, olmazsa bir kez daha,
    yine olmazsa yakınlaşmasız (daha hafif) dene."""
    for deneme, zoom in ((1, True), (2, True), (3, False)):
        try:
            return _video_yap(fotolar, katmanlar, ds, cikti, gecici, zoom)
        except subprocess.CalledProcessError as e:
            print(f"  ffmpeg denemesi {deneme} başarısız ({e.returncode}); yeniden deneniyor")
    raise RuntimeError("ffmpeg 3 denemede de başarısız")

def _video_yap(fotolar, katmanlar, ds, cikti, gecici, zoom=True):
    n = len(fotolar)
    girdiler, filtre = [], []
    for i in range(n):
        fp, kp = os.path.join(gecici, f"f{i}.png"), os.path.join(gecici, f"k{i}.png")
        katmanlar[i].save(kp)
        t = ds[i] + 0.05
        kare = int(math.ceil(t * FPS))
        if zoom:
            # 04.12.2026: her karede boyut değiştiren scale (eval=frame) runner'da rastgele SIGSEGV (-11) veriyor ve yavaştı.
            # Yerine çıktı boyutu sabit zoompan: fotoğraf 2 kat büyük verilir (titremesin), kare sayısı kadar üretilir.
            fotolar[i].resize((int(W * ZP_KAT) // 2 * 2, int(H * ZP_KAT) // 2 * 2), Image.BICUBIC).save(fp, compress_level=1)
            z = f"1+{YAKINLASMA}*on/{kare}" if i % 2 == 0 else f"1+{YAKINLASMA}*(1-on/{kare})"
            girdiler += ["-i", fp]
            olcek = (f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={kare}:s={W}x{H}:fps={FPS},")
        else:
            fotolar[i].save(fp, compress_level=1)
            girdiler += ["-loop", "1", "-framerate", str(FPS), "-t", f"{t:.3f}", "-i", fp]
            olcek = f"scale={W}:{H},"
        girdiler += ["-loop", "1", "-framerate", str(FPS), "-t", f"{t:.3f}", "-i", kp]
        filtre.append(
            f"[{2*i}:v]{olcek}setsar=1[p{i}];"
            f"[p{i}][{2*i+1}:v]overlay=0:0:format=auto:shortest=1,fps={FPS},format=yuv420p,settb=AVTB[v{i}]")
    son = "v0"
    ofs = 0.0
    for i in range(1, n):
        ofs += ds[i - 1] - GECIS
        filtre.append(f"[{son}][v{i}]xfade=transition=fade:duration={GECIS}:offset={ofs:.3f}[x{i}]")
        son = f"x{i}"
    toplam = sum(ds) - GECIS * (n - 1)

    muzik = os.environ.get("MUZIK") or os.path.join(KOK, "assets", "muzik.mp3")
    ai = 2 * n
    if os.path.exists(muzik):
        girdiler += ["-stream_loop", "-1", "-i", muzik]
        filtre.append(f"[{ai}:a]volume=0.25,afade=t=in:d=1,afade=t=out:st={max(0, toplam-1.5):.2f}:d=1.5,"
                      f"atrim=0:{toplam:.3f}[a]")
    else:
        girdiler += ["-f", "lavfi", "-t", f"{toplam:.3f}", "-i", "anullsrc=r=44100:cl=stereo"]
        filtre.append(f"[{ai}:a]anull[a]")
    kmt = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *girdiler,
           "-threads", "2", "-filter_complex_threads", "1", "-filter_complex", ";".join(filtre), "-map", f"[{son}]", "-map", "[a]",
           "-t", f"{toplam:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
           "-maxrate", "4M", "-bufsize", "8M", "-pix_fmt", "yuv420p", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", cikti]
    subprocess.run(kmt, check=True)
    return toplam

def tarih_yaz(tarih_s):
    try:
        dt = datetime.strptime(str(tarih_s), "%Y%m%d")
        return f"{dt.day} {AYLAR[dt.month-1]} {dt.year}"
    except ValueError:
        return str(tarih_s)

def ekran_coz(is_):
    """Ekran metninden HOOK: / SLOGAN: ayıklar → (hook, slogan, cümleler)."""
    hook, slogan, ekran = None, None, []
    for e in is_.get("ekran", []):
        e = e.strip()
        if not e:
            continue
        if e.upper().startswith("HOOK:"):
            hook = e[5:].strip()
        elif e.upper().startswith("SLOGAN:"):
            slogan = e[7:].strip()
        else:
            ekran.append(e)
    hook = hook or is_.get("hook")
    slogan = slogan or is_.get("slogan") or SLOGANLAR[sum(map(ord, str(is_.get("id", is_.get("baslik", ""))))) % len(SLOGANLAR)]
    return hook, slogan, ekran

def kisa_baslik(s, kelime=6):
    w = str(s).split()
    return " ".join(w[:kelime]) + ("…" if len(w) > kelime else "")

OZET_SURE = 6.0   # toplu videonun açılış özeti (sn)

def toplu_isle(is_, haber_gorselleri, klasor):
    """06.12.2026 (D67): bölüm başına toplu video.
    Sıra: kısa özet (sonda ne geleceğini hook'la söyler) → en az aranan haber → … → en çok aranan haber
    (başlığı ancak sonda açılır, izleyici sonuna kadar kalsın) → en çok arananın sloganı.
    haber_gorselleri: is_["haberler"] ile aynı sırada [(PIL.Image, kaynak)] listeleri."""
    os.makedirs(klasor, exist_ok=True)
    haberler = is_["haberler"]
    tarih = tarih_yaz(is_.get("tarih", ""))
    marka = is_.get("marka", "SINIFIN SESİ")
    son_hook, son_slogan, _ = ekran_coz(haberler[-1])
    onceki = [kisa_baslik(h["baslik"]) for h in haberler[:-1]]
    ozet = "Bu videoda: " + ", ".join(onceki) + " ve sonda: " + (son_hook or "bugünün en çok aranan haberi")

    parcalar, tur, fotolar, kaynaklar, basliklar = [ozet], ["hook"], [], [""], [""]
    ilk_kareler = haber_gorselleri[-1] or [(yazisiz_zemin(), "")]
    fotolar.append(dikey_kare(ilk_kareler[0][0]) if haber_gorselleri[-1] else ilk_kareler[0][0])
    for h, gorseller in zip(haberler, haber_gorselleri):
        _, _, ekran = ekran_coz(h)
        kareler = [(dikey_kare(img), k) for img, k in gorseller] or [(yazisiz_zemin(), "")]
        slaytlar = [(h["baslik"].strip(), "baslik")] + [(c, "metin") for c in ekran[:2]]
        for j, (metin, t) in enumerate(slaytlar):
            kare, kaynak = kareler[j % len(kareler)]
            parcalar.append(metin); tur.append(t); fotolar.append(kare); kaynaklar.append(kaynak); basliklar.append(h["baslik"].strip())
    parcalar.append(son_slogan); tur.append("slogan"); fotolar.append(fotolar[-1]); kaynaklar.append(""); basliklar.append("")

    n = len(parcalar)
    sabit = {0: OZET_SURE, n - 1: SLOGAN_SURE}
    ds = sureler(parcalar, float(is_.get("maks_saniye", 90)), sabit)
    katmanlar = [katman(basliklar[i], parcalar[i], i, n, kaynaklar[i] if tur[i] in ("baslik", "metin") else "",
                        tarih, marka, tur[i], is_.get("cta", CTA)) for i in range(n)]
    kapak = Image.alpha_composite(fotolar[0].convert("RGBA"), katmanlar[0]).convert("RGB")
    kapak.save(os.path.join(klasor, "kapak.jpg"), quality=90)
    with tempfile.TemporaryDirectory() as g:
        sure = video_yap(fotolar, katmanlar, ds, os.path.join(klasor, "video.mp4"), g)
    seo_dosyalari_yaz(is_, parcalar, ds, klasor)
    return sure, sum(len(x) for x in haber_gorselleri)

def haber_isle(is_, gorseller, klasor):
    """gorseller: [(PIL.Image, kaynak)] → klasöre dikey/*.jpg, kapak.jpg, video.mp4"""
    os.makedirs(os.path.join(klasor, "dikey"), exist_ok=True)
    tarih_s = str(is_.get("tarih", ""))
    try:
        dt = datetime.strptime(tarih_s, "%Y%m%d")
        tarih = f"{dt.day} {AYLAR[dt.month-1]} {dt.year}"
    except ValueError:
        tarih = tarih_s
    marka = is_.get("marka", "SINIFIN SESİ")
    baslik = is_["baslik"].strip()
    hook, slogan, ekran = ekran_coz(is_)

    kareler = []
    for i, (img, kaynak) in enumerate(gorseller):
        kare = dikey_kare(img)
        kare.save(os.path.join(klasor, "dikey", f"{i+1:02d}.jpg"), quality=90)
        kareler.append((kare, kaynak))
    if not kareler:
        kareler = [(yazisiz_zemin(), "")]

    # slaytlar: [hook] + başlık + 2-4 cümle (+ fazla fotoğraf için tekrar) + slogan
    orta = [baslik] + ekran[:4]
    turler = ["baslik"] + ["metin"] * (len(orta) - 1)
    metinler = ekran[:4] or [baslik]
    k = 0
    while len(orta) < min(len(kareler), 5):       # fazla fotoğraf: cümleler sırayla tekrar
        orta.append(metinler[k % len(metinler)]); turler.append("metin"); k += 1
    parcalar, tur = [], []
    if hook:
        parcalar.append(hook); tur.append("hook")
    parcalar += orta; tur += turler
    parcalar.append(slogan); tur.append("slogan")
    n = len(parcalar)
    sabit = {i: (HOOK_SURE if t == "hook" else SLOGAN_SURE) for i, t in enumerate(tur) if t in ("hook", "slogan")}
    ds = sureler(parcalar, float(is_.get("maks_saniye", 45)), sabit)
    fotolar, katmanlar = [], []
    for i in range(n):
        kare, kaynak = kareler[i % len(kareler)]
        fotolar.append(kare)
        katmanlar.append(katman(baslik, parcalar[i], i, n, kaynak if tur[i] in ("baslik", "metin") else "",
                                tarih, marka, tur[i], is_.get("cta", CTA)))
    # Reels kapağı: hook varsa hook karesi, yoksa başlık karesi
    kapak = Image.alpha_composite(fotolar[0].convert("RGBA"), katmanlar[0]).convert("RGB")
    kapak.save(os.path.join(klasor, "kapak.jpg"), quality=90)

    with tempfile.TemporaryDirectory() as g:
        sure = video_yap(fotolar, katmanlar, ds, os.path.join(klasor, "video.mp4"), g)
    seo_dosyalari_yaz(is_, parcalar, ds, klasor)   # 06.12.2026 (D67)
    return sure, len(gorseller)

# ------------------------------------------------------------------ SEO (06.12.2026, D67)
# YouTube ve Instagram altyazıyı (SRT) aramada metin olarak okur; ekrandaki yazılar sesli okunmadığı için
# her slaytın metni kendi süresince altyazı olur. yukleme.txt: başlık, açıklama, etiketler (elle yüklerken kopyalanır).
def _srt_zaman(t):
    ms = int(round(max(0.0, t) * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

def seo_dosyalari_yaz(is_, parcalar, ds, klasor):
    satirlar, bas = [], 0.0
    for i, (metin, d) in enumerate(zip(parcalar, ds)):
        bit = bas + d - (GECIS if i < len(ds) - 1 else 0)
        satirlar += [str(i + 1), f"{_srt_zaman(bas)} --> {_srt_zaman(bit)}", " ".join(str(metin).split()), ""]
        bas = bit
    with open(os.path.join(klasor, "altyazi.srt"), "w", encoding="utf-8") as f:
        f.write("\n".join(satirlar))
    baslik = (is_.get("seo_baslik") or is_.get("baslik") or "").strip()
    aciklama = (is_.get("aciklama") or "").strip()
    etiketler = " ".join(is_.get("etiketler") or [])
    if is_.get("tur") == "toplu":
        sira = (f"YAYIN SIRASI:\nBölüm toplu videosu ({is_.get('bolum', '')}): ayrı videolardan sonra yayınlayın.\n"
                f"İçindeki sıra: özet → en az aranan → en çok aranan (sonda).\n\n")
    elif is_.get("yayin_sirasi"):
        sira = (f"YAYIN SIRASI: {is_['yayin_sirasi']}/{is_.get('yayin_toplam') or '?'} "
                f"(1 = bölümün en az aranan haberi, önce yayınlanır; en çok aranan en son)\n"
                + (f"GOOGLE TRENDS: {is_['trend']}\n" if is_.get("trend") else "") + "\n")
    else:
        sira = ""
    with open(os.path.join(klasor, "yukleme.txt"), "w", encoding="utf-8") as f:
        f.write(sira + f"BAŞLIK (YouTube Shorts / Reels, ≤60 karakter):\n{baslik}\n\n"
                f"AÇIKLAMA:\n{aciklama}\n\n"
                f"ETİKETLER:\n{etiketler}\n\n"
                f"DOSYA ADI:\n{dosya_adi(is_)}.mp4\n\n"
                "NOT: Altyazı için aynı adlı .srt dosyasını yükleyin; kapak olarak -kapak.jpg kullanılabilir.\n")

def dosya_adi(is_):
    """SEO dosya adı (haber_gorsel üretir); eski satırlarda kimlik."""
    ad = str(is_.get("dosya_adi") or "").strip()
    ad = "".join(c for c in ad.lower() if c.isascii() and (c.isalnum() or c == "-")).strip("-")
    return ad or str(is_["id"])

# ------------------------------------------------------------------ web istemcisi
class Web:
    def __init__(self, url, token):
        import requests
        self.r, self.url, self.token = requests.Session(), url, token

    def get(self, **p):
        p["token"] = self.token
        for d in range(3):
            try:
                j = self.r.get(self.url, params=p, timeout=120).json()
                if not j.get("ok"):
                    raise RuntimeError(j.get("hata"))
                return j
            except Exception as e:
                if d == 2:
                    raise
                print("  yeniden deneniyor:", e)
                time.sleep(5 * (d + 1))

    def post(self, **g):
        g["token"] = self.token
        for d in range(3):
            try:
                j = self.r.post(self.url, data=json.dumps(g), timeout=300,
                                headers={"Content-Type": "application/json"}).json()
                if not j.get("ok"):
                    raise RuntimeError(j.get("hata"))
                return j
            except Exception as e:
                if d == 2:
                    raise
                print("  yeniden deneniyor:", e)
                time.sleep(5 * (d + 1))

    def yukle(self, is_id, yol, ad, mime, alt=None):
        veri = open(yol, "rb").read()
        toplam = max(1, math.ceil(len(veri) / PARCA))
        for s in range(toplam):
            j = self.post(islem="parca", is_id=is_id, ad=ad, mime=mime, alt=alt, sira=s + 1, toplam=toplam,
                          veri=base64.b64encode(veri[s * PARCA:(s + 1) * PARCA]).decode())
        return j

    def shorts_yukle(self, gun, yol, ad, mime):
        """20.12.2026 (D89b): Shorts çıktısı → Drive <görsel kökü>/<gün>/shorts/.
        haber_gorsel yalnız Drive yükleme oturumu açar (shorts_oturum); dosya tek PUT ile doğrudan Drive'a gider.
        Oturum açılamazsa (eski dağıtım) parça parça shorts_parca'ya düşer (küçük dosyalarda çalışır)."""
        veri = open(yol, "rb").read()
        try:
            j = self.post(islem="shorts_oturum", gun=gun, ad=ad, mime=mime)
        except Exception as e:
            j = {"ok": False, "hata": str(e)}
        if j.get("ok") and j.get("url"):
            for deneme in range(4):
                try:
                    r = self.r.put(j["url"], data=veri, headers={"Content-Type": mime}, timeout=600)
                    if r.status_code in (200, 201):
                        return r.json()
                    hata = f"{r.status_code} {r.text[:200]}"
                except Exception as e:
                    hata = str(e)
                print(f"   yükleme denemesi {deneme + 1}: {hata}")
                time.sleep(10 * (deneme + 1))
            raise RuntimeError(f"Drive yüklemesi başarısız: {ad}")
        print(f"   ⚠ shorts_oturum yok ({j.get('hata')}); parça yüklemesine düşülüyor")
        toplam = max(1, math.ceil(len(veri) / PARCA))
        for s in range(toplam):
            j = self.post(islem="shorts_parca", gun=gun, ad=ad, mime=mime, sira=s + 1, toplam=toplam,
                          veri=base64.b64encode(veri[s * PARCA:(s + 1) * PARCA]).decode())
        return j

def resim_ac(veri):
    try:
        img = Image.open(io.BytesIO(veri))
        img.load()
        if min(img.size) < 300:
            return None
        return img
    except Exception:
        return None

def web_calistir(url, token, cikti):
    w = Web(url, token)
    isler = w.get(islem="isler")["isler"]
    print(f"{len(isler)} haber işlenecek")
    for is_ in isler:
        if is_.get("tur") == "toplu":   # 06.12.2026 (D67)
            toplu_web(w, is_, cikti)
            continue
        print("•", is_["id"], is_["baslik"])
        klasor = os.path.join(cikti, is_["id"])
        try:
            w.post(islem="basla", is_id=is_["id"])
            gorseller = []
            for g in is_["gorseller"]:
                d = w.get(islem="dosya", id=g["id"])
                img = resim_ac(base64.b64decode(d["veri"]))
                if img:
                    gorseller.append((img, g.get("kaynak", "")))
            sure, adet = haber_isle(is_, gorseller, klasor)
            for f in sorted(os.listdir(os.path.join(klasor, "dikey"))):
                w.yukle(is_["id"], os.path.join(klasor, "dikey", f), f, "image/jpeg", alt="dikey")
            ad = dosya_adi(is_)   # 06.12.2026 (D67): SEO dosya adı
            w.yukle(is_["id"], os.path.join(klasor, "kapak.jpg"), ad + "-kapak.jpg", "image/jpeg")
            w.yukle(is_["id"], os.path.join(klasor, "altyazi.srt"), ad + ".srt", "application/x-subrip")
            w.yukle(is_["id"], os.path.join(klasor, "yukleme.txt"), ad + "-yukleme.txt", "text/plain")
            w.yukle(is_["id"], os.path.join(klasor, "video.mp4"), ad + ".mp4", "video/mp4")
            w.post(islem="bitti", is_id=is_["id"],
                   **{"not": f"{adet} fotoğraf, {sure:.1f} sn video"})
            print(f"  tamam: {sure:.1f} sn")
        except Exception as e:
            print("  HATA:", e)
            try:
                w.post(islem="bitti", is_id=is_["id"], hata=True, **{"not": "render hatası: " + str(e)[:300]})
            except Exception:
                pass

TOPLU_FOTO = 2   # toplu videoda haber başına en çok fotoğraf (indirme ve süre)

def toplu_web(w, is_, cikti):
    print("■ toplu", is_["id"], is_.get("bolum", ""), f"({len(is_['haberler'])} haber)")
    klasor = os.path.join(cikti, is_["id"])
    try:
        w.post(islem="basla", is_id=is_["id"])
        haber_gorselleri = []
        for h in is_["haberler"]:
            l = []
            for g in h["gorseller"][:TOPLU_FOTO]:
                img = resim_ac(base64.b64decode(w.get(islem="dosya", id=g["id"])["veri"]))
                if img:
                    l.append((img, g.get("kaynak", "")))
            haber_gorselleri.append(l)
        sure, adet = toplu_isle(is_, haber_gorselleri, klasor)
        ad = dosya_adi(is_)
        w.yukle(is_["id"], os.path.join(klasor, "kapak.jpg"), ad + "-kapak.jpg", "image/jpeg")
        w.yukle(is_["id"], os.path.join(klasor, "altyazi.srt"), ad + ".srt", "application/x-subrip")
        w.yukle(is_["id"], os.path.join(klasor, "yukleme.txt"), ad + "-yukleme.txt", "text/plain")
        w.yukle(is_["id"], os.path.join(klasor, "video.mp4"), ad + ".mp4", "video/mp4")
        w.post(islem="bitti", is_id=is_["id"], **{"not": f"{len(is_['haberler'])} haber, {adet} fotoğraf, {sure:.1f} sn"})
        print(f"  tamam: {sure:.1f} sn")
    except Exception as e:
        print("  HATA:", e)
        try:
            w.post(islem="bitti", is_id=is_["id"], hata=True, **{"not": "render hatası: " + str(e)[:300]})
        except Exception:
            pass

def yerel_calistir(yol, cikti):
    isler = json.load(open(yol, encoding="utf-8"))
    taban = os.path.dirname(os.path.abspath(yol))
    def ac(liste):
        l = []
        for g in liste:
            p = g["yol"] if os.path.isabs(g["yol"]) else os.path.join(taban, g["yol"])
            img = resim_ac(open(p, "rb").read())
            if img:
                l.append((img, g.get("kaynak", "")))
        return l
    for is_ in isler:
        if is_.get("tur") == "toplu":
            sure, adet = toplu_isle(is_, [ac(h.get("gorseller", [])[:TOPLU_FOTO]) for h in is_["haberler"]],
                                    os.path.join(cikti, is_["id"]))
            print(f"{is_['id']} (toplu): {adet} fotoğraf, {sure:.1f} sn → {os.path.join(cikti, is_['id'])}")
            continue
        gorseller = ac(is_.get("gorseller", []))
        sure, adet = haber_isle(is_, gorseller, os.path.join(cikti, is_["id"]))
        print(f"{is_['id']}: {adet} fotoğraf, {sure:.1f} sn → {os.path.join(cikti, is_['id'])}")

if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--yerel", help="yerel isler.json (test)")
    a.add_argument("--cikti", default="cikti")
    o = a.parse_args()
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg bulunamadı")
    if o.yerel:
        yerel_calistir(o.yerel, o.cikti)
    else:
        url, tok = os.environ.get("GORSEL_URL"), os.environ.get("GORSEL_TOKEN")
        if not url or not tok:
            sys.exit("GORSEL_URL ve GORSEL_TOKEN ortam değişkenleri gerekli")
        web_calistir(url, tok, o.cikti)
