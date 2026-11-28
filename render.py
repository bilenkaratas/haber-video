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
PARCA = 5 * 1024 * 1024
KOK = os.path.dirname(os.path.abspath(__file__))
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
         "Eylül", "Ekim", "Kasım", "Aralık"]
VURGU = (214, 40, 40)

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

def katman(baslik, metin, sira, toplam, kaynak, tarih, marka, ilk):
    """Saydam yazı katmanı (RGBA)."""
    k = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(k)
    # alt karartma
    for y in range(1020, H):
        a = int(235 * min(1, (y - 1020) / 520) ** 1.2)
        d.line([(0, y), (W, y)], fill=(0, 0, 0, a))
    # üst karartma
    for y in range(0, 330):
        d.line([(0, y), (W, y)], fill=(0, 0, 0, int(150 * (1 - y / 330))))
    # ilerleme çubukları (hikâye tarzı)
    bosluk, x0, x1, y0 = 10, 60, W - 60, 140
    gen = (x1 - x0 - bosluk * (toplam - 1)) / toplam
    for i in range(toplam):
        xa = x0 + i * (gen + bosluk)
        d.rounded_rectangle([xa, y0, xa + gen, y0 + 7], 4,
                            fill=(255, 255, 255, 235 if i <= sira else 90))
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

# ------------------------------------------------------------------ süre
def sureler(parcalar, maks):
    d = []
    for p in parcalar:
        kelime = len(p.split())
        d.append(min(9.0, max(3.8, 1.6 + kelime / 2.6)))
    toplam = sum(d) - GECIS * (len(d) - 1)
    if toplam > maks:
        f = (maks - 0.3 + GECIS * (len(d) - 1)) / sum(d)
        d = [max(GECIS + 1.2, x * f) for x in d]
    return d

# ------------------------------------------------------------------ video
def video_yap(fotolar, katmanlar, ds, cikti, gecici):
    n = len(fotolar)
    girdiler, filtre = [], []
    for i in range(n):
        fp, kp = os.path.join(gecici, f"f{i}.png"), os.path.join(gecici, f"k{i}.png")
        fotolar[i].save(fp)
        katmanlar[i].save(kp)
        t = ds[i] + 0.05
        girdiler += ["-loop", "1", "-framerate", str(FPS), "-t", f"{t:.3f}", "-i", fp,
                     "-loop", "1", "-framerate", str(FPS), "-t", f"{t:.3f}", "-i", kp]
        z = f"(1+{YAKINLASMA}*t/{ds[i]:.3f})" if i % 2 == 0 else f"(1+{YAKINLASMA}*(1-t/{ds[i]:.3f}))"
        filtre.append(
            f"[{2*i}:v]scale=w='2*trunc({W}*{z}/2)':h=-2:eval=frame:flags=bicubic,"
            f"crop={W}:{H},setsar=1[p{i}];"
            f"[p{i}][{2*i+1}:v]overlay=0:0:format=auto,fps={FPS},format=yuv420p,settb=AVTB[v{i}]")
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
           "-filter_complex", ";".join(filtre), "-map", f"[{son}]", "-map", "[a]",
           "-t", f"{toplam:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
           "-maxrate", "4M", "-bufsize", "8M", "-pix_fmt", "yuv420p", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", cikti]
    subprocess.run(kmt, check=True)
    return toplam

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
    parcalar = [baslik] + [e for e in is_.get("ekran", []) if e.strip()][:4]

    kareler = []
    for i, (img, kaynak) in enumerate(gorseller):
        kare = dikey_kare(img)
        kare.save(os.path.join(klasor, "dikey", f"{i+1:02d}.jpg"), quality=90)
        kareler.append((kare, kaynak))
    if not kareler:
        kareler = [(yazisiz_zemin(), "")]

    # slayt sayısı: metin parçaları; fotoğraf fazlaysa kalan fotoğraflar başlıkla gösterilir
    n = max(len(parcalar), min(len(kareler), 6))
    metinler = parcalar[1:] or [baslik]
    k = 0
    while len(parcalar) < n:              # fazla fotoğraf: cümleler sırayla tekrar
        parcalar.append(metinler[k % len(metinler)])
        k += 1
    ds = sureler(parcalar, float(is_.get("maks_saniye", 45)))
    fotolar, katmanlar = [], []
    for i in range(n):
        kare, kaynak = kareler[i % len(kareler)]
        fotolar.append(kare)
        katmanlar.append(katman(baslik, parcalar[i], i, n, kaynak, tarih, marka, ilk=(i == 0)))
    kapak = Image.alpha_composite(fotolar[0].convert("RGBA"), katmanlar[0]).convert("RGB")
    kapak.save(os.path.join(klasor, "kapak.jpg"), quality=90)

    with tempfile.TemporaryDirectory() as g:
        sure = video_yap(fotolar, katmanlar, ds, os.path.join(klasor, "video.mp4"), g)
    return sure, len(gorseller)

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
            w.yukle(is_["id"], os.path.join(klasor, "kapak.jpg"), "kapak.jpg", "image/jpeg")
            w.yukle(is_["id"], os.path.join(klasor, "video.mp4"), is_["id"] + ".mp4", "video/mp4")
            w.post(islem="bitti", is_id=is_["id"],
                   **{"not": f"{adet} fotoğraf, {sure:.1f} sn video"})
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
    for is_ in isler:
        gorseller = []
        for g in is_.get("gorseller", []):
            p = g["yol"] if os.path.isabs(g["yol"]) else os.path.join(taban, g["yol"])
            img = resim_ac(open(p, "rb").read())
            if img:
                gorseller.append((img, g.get("kaynak", "")))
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
