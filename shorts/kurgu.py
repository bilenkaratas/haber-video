"""Shorts kurgusu (20.12.2026, D89): podcast diyaloğu + haber fotoğrafları → 9:16 MP4.
Her görsel en çok AZAMI_GORSEL sn ekranda; görsel, haberin sesi başladığı karede değişir.
Vurgu kartları ('ifade' + 'replik') rakam söylendiği an gelir ve büyüyüp küçülür.
Replikler arasına doğal duraklamanın üstüne 0,5–1 sn ek boşluk konur. Konuşma yazısı (altyazı) çizilmez."""
import argparse, json, os, random, re, subprocess
from PIL import Image, ImageDraw, ImageFont, ImageFilter

def ff(komut, **kw):
    """20.12.2026 (D89c): ffmpeg'i girişsiz (-nostdin), süre sınırıyla (FF_SINIR sn) ve günlüklü çalıştırır.
    GitHub'da bir ffmpeg adımı 58 dk takıldı; artık takılan adım hata verir, o Shorts atlanır, iş sürer."""
    import time as _t
    komut = [komut[0], "-nostdin"] + list(komut[1:])
    kw.pop("check", None)
    bas = _t.time()
    try:
        r = subprocess.run(komut, stdin=subprocess.DEVNULL, timeout=float(os.environ.get("FF_SINIR", "420")), check=True, **kw)
    except subprocess.TimeoutExpired:
        print(f"   ⚠ ffmpeg {os.environ.get('FF_SINIR', '420')} sn'de bitmedi: {' '.join(map(str, komut))[:400]}", flush=True)
        raise
    sure = _t.time() - bas
    if sure > 20 or os.environ.get("FF_GUNLUK"):
        print(f"   ffmpeg {sure:.0f} sn: {' '.join(map(str, komut))[:300]}", flush=True)
    return r


W, H, FPS = 1080, 1920, 30
AZAMI_GORSEL = 13.0
SON_KART = 4.0
FD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts") + "/"
NAVY = (10, 14, 30); KIRMIZI = (230, 57, 70); MAVI = (34, 158, 217); BEYAZ = (245, 247, 250); GRI = (165, 172, 195)
SP_RENK = {"Deniz": (255, 196, 61), "Mert": (94, 210, 160)}
LINK_METNI = "t.me/gunluk_haber"; HESAP = "@gunluk724"


def font(ad, boy): return ImageFont.truetype(FD + ad, boy)


def sar(d, metin, f, gen):
    s, sat = [], ""
    for k in metin.split():
        dn = (sat + " " + k).strip()
        if d.textlength(dn, font=f) <= gen: sat = dn
        else:
            if sat: s.append(sat)
            sat = k
    if sat: s.append(sat)
    return s


def sigdir(d, metin, ad, boylar, gen, maks):
    for b in boylar:
        f = font(ad, b); s = sar(d, metin, f, gen)
        if len(s) <= maks: return f, s, b
    f = font(ad, boylar[-1]); return f, sar(d, metin, f, gen)[:maks], boylar[-1]


# ---------------------------------------------------------------- görsel katmanı
def dikey(yol):
    """Fotoğraf → 1080x1920: bulanık zemin + ortada tam görünen fotoğraf (Ken Burns için %12 büyük)."""
    img = Image.open(yol).convert("RGB")
    K = 1.12; w, h = int(W * K), int(H * K)
    zemin = img.copy(); r = max(w / zemin.width, h / zemin.height)
    zemin = zemin.resize((int(zemin.width * r) + 2, int(zemin.height * r) + 2)).crop((0, 0, w, h))
    zemin = zemin.filter(ImageFilter.GaussianBlur(40)); zemin = Image.blend(zemin, Image.new("RGB", (w, h), NAVY), 0.45)
    r = min(w / img.width, (h * 0.52) / img.height)
    on = img.resize((int(img.width * r), int(img.height * r)), Image.LANCZOS)
    zemin.paste(on, ((w - on.width) // 2, int(h * 0.17)))
    return zemin


def bilgi_karti(kart):
    w, h = int(W * 1.12), int(H * 1.12)
    img = Image.new("RGB", (w, h), NAVY); d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h; d.line([(0, y), (w, y)], fill=(int(10 + 14 * t), int(14 + 20 * t), int(30 + 40 * t)))
    ox = (w - W) // 2
    f1, s1, b1 = sigdir(d, kart["buyuk"], "InterDisplay-Black.otf", [190, 160, 130, 110], W - 160, 2)
    y = int(h * 0.30)
    for s in s1:
        d.text(((w - d.textlength(s, font=f1)) / 2, y), s, font=f1, fill=BEYAZ); y += int(b1 * 1.08)
    d.rectangle([(w / 2 - 90), y + 48, (w / 2 + 90), y + 60], fill=KIRMIZI)
    f2, s2, b2 = sigdir(d, kart["alt"], "InterDisplay-Bold.otf", [58, 52, 46], W - 200, 3)
    y += 110
    for s in s2:
        d.text(((w - d.textlength(s, font=f2)) / 2, y), s, font=f2, fill=GRI); y += int(b2 * 1.25)
    return img


def nabiz_klip(kart, sure, cikti, i):
    """Vurgu kartı: büyük yazı 'büyüyüp küçülür' (ilk ~3 sn üç nabız, sonra sakin)."""
    import math
    zemin = Image.new("RGB", (W, H), NAVY); dz = ImageDraw.Draw(zemin)
    for yy in range(H):
        tt = yy / H; dz.line([(0, yy), (W, yy)], fill=(int(10 + 14 * tt), int(14 + 20 * tt), int(30 + 40 * tt)))
    f1, s1, b1 = sigdir(dz, kart["buyuk"], "InterDisplay-Black.otf", [190, 160, 130, 110], W - 200, 2)
    satir = int(b1 * 1.08)
    blok = Image.new("RGBA", (W, len(s1) * satir + int(b1 * 0.3)), (0, 0, 0, 0)); db = ImageDraw.Draw(blok)
    for k, sat in enumerate(s1):
        db.text(((W - db.textlength(sat, font=f1)) / 2, k * satir), sat, font=f1, fill=BEYAZ)
    y0 = int(H * 0.27)                                   # büyük yazı bloğunun üstü
    yc = y0 + blok.height // 2                            # nabız bu merkez etrafında
    alt_y = y0 + blok.height + int(b1 * 0.25)              # büyük yazı en çok %16 büyür → payı bırak
    dz.rectangle([W / 2 - 90, alt_y, W / 2 + 90, alt_y + 12], fill=KIRMIZI)
    f2, s2, b2 = sigdir(dz, kart["alt"], "InterDisplay-Bold.otf", [58, 52, 46], W - 200, 3)
    yy = alt_y + 60
    for sat in s2:
        dz.text(((W - dz.textlength(sat, font=f2)) / 2, yy), sat, font=f2, fill=GRI); yy += int(b2 * 1.25)
    kd = os.path.dirname(cikti) + f"/n{i}"; os.makedirs(kd, exist_ok=True)
    n = max(1, int(round(sure * FPS)))
    for fr in range(n):
        tt = fr / FPS
        olcek = 1 + (0.16 * abs(math.sin(math.pi * tt / 0.9)) if tt < 2.7 else 0.03 * math.sin(math.pi * (tt - 2.7) / 1.5))
        if tt < 0.18: olcek *= 0.6 + 0.4 * tt / 0.18          # giriş: küçükten büyüyerek gelir
        bl = blok.resize((int(blok.width * olcek), int(blok.height * olcek)), Image.BICUBIC)
        kare = zemin.copy(); kare.paste(bl, ((W - bl.width) // 2, yc - bl.height // 2), bl)
        kare.save(f"{kd}/{fr:04d}.jpg", quality=92)
    yol = cikti + f".g{i}.mp4"
    ff(["ffmpeg", "-y", "-v", "error", "-framerate", str(FPS), "-i", f"{kd}/%04d.jpg", "-vf", "format=yuv420p",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", yol], check=True)
    return yol


def ifade_zamani(kart, zaman, rep, ses_parca_map):
    """Kartın 'ifade'sinin söylendiği an (çıktı videosunda): replik içinde ifadenin geçtiği cümlenin başı."""
    ri = kart["replik"]; metin = rep[ri]["metin"]; ra, rz = zaman[ri]
    k = metin.lower().find(kart["ifade"].lower())
    bas_c = max(metin.rfind(". ", 0, k), metin.rfind("? ", 0, k), metin.rfind("! ", 0, k))
    bas_c = 0 if bas_c < 0 else bas_c + 2
    return ses_parca_map[ri] + (rz - ra) * bas_c / len(metin)


def gorsel_klip(img, sure, cikti, i):
    p = cikti + f".g{i}.png"; img.save(p)
    n = max(1, int(round(sure * FPS)))
    z = f"1.12-0.12*on/{n}" if i % 2 == 0 else f"1+0.12*on/{n}"
    ff(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(FPS), "-t", f"{sure + 0.1:.3f}", "-i", p,
                    "-vf", f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps={FPS},format=yuv420p",
                    "-frames:v", str(n), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", cikti + f".g{i}.mp4"], check=True)
    os.remove(p)
    return cikti + f".g{i}.mp4"


# ---------------------------------------------------------------- yazı katmanı (RGBA)
def ust_katman(tarih, ilerleme_yok=True):
    k = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(k)
    for y in range(0, 230):
        d.line([(0, y), (W, y)], fill=(6, 9, 20, int(200 * (1 - y / 230))))
    for y in range(980, H):
        d.line([(0, y), (W, y)], fill=(6, 9, 20, int(min(235, (y - 980) / 300 * 235))))
    f = font("InterDisplay-Black.otf", 44)
    d.ellipse([60, 118, 84, 142], fill=KIRMIZI); d.text((100, 106), "GÜNLÜK HABER", font=f, fill=BEYAZ)
    f2 = font("Inter-SemiBold.otf", 34); d.text((W - 60 - d.textlength(tarih, font=f2), 114), tarih, font=f2, fill=GRI)
    return k


def durum_karesi(taban, sahne, replik, kaynak, link, kart=False):
    k = taban.copy(); d = ImageDraw.Draw(k)
    if sahne and not kart:
        fk = font("Inter-ExtraBold.otf", 32); tw = d.textlength(sahne["kicker"], font=fk)
        d.rounded_rectangle([60, 1010, 60 + tw + 40, 1066], radius=10, fill=KIRMIZI); d.text((80, 1019), sahne["kicker"], font=fk, fill=BEYAZ)
        fb, sb, bb = sigdir(d, sahne["baslik"], "InterDisplay-Black.otf", [66, 60, 54], W - 120, 3)
        y = 1086
        for s in sb: d.text((60, y), s, font=fb, fill=BEYAZ); y += int(bb * 1.1)
    if replik:
        sp, metin = replik
        fs = font("Inter-ExtraBold.otf", 30); fm, sm, mb = sigdir(d, metin, "Inter-SemiBold.otf", [40, 37, 34], W - 170, 4)
        kut = 70 + len(sm) * int(mb * 1.28)
        y0 = 1340
        d.rounded_rectangle([50, y0, W - 50, y0 + kut], radius=24, fill=(255, 255, 255, 235))
        d.text((80, y0 + 18), sp.upper(), font=fs, fill=tuple(int(c * 0.75) for c in SP_RENK.get(sp, MAVI)))
        yy = y0 + 58
        for s in sm: d.text((80, yy), s, font=fm, fill=NAVY); yy += int(mb * 1.28)
    if kaynak:
        fk = font("Inter-Medium.otf", 24); t = "Görsel: " + kaynak
        d.text((W - 60 - d.textlength(t, font=fk), 960), t, font=fk, fill=(230, 232, 240, 210))
    if link:
        by, bh = 1670, 96
        d.rounded_rectangle([50, by, W - 50, by + bh], radius=26, fill=MAVI + (255,))
        f1 = font("Inter-SemiBold.otf", 24); f2 = font("InterDisplay-Black.otf", 42)
        t1 = "Bültenin tamamı Telegram'da"
        d.text(((W - d.textlength(t1, font=f1)) / 2, by + 12), t1, font=f1, fill=(235, 246, 255))
        d.text(((W - d.textlength(LINK_METNI, font=f2)) / 2, by + 40), LINK_METNI, font=f2, fill=BEYAZ)
    return k


def bitis_karesi(tarih, link):
    img = Image.new("RGB", (W, H), NAVY); d = ImageDraw.Draw(img)
    img.paste(ust_katman(tarih).convert("RGB"), (0, 0), ust_katman(tarih))
    f1 = font("InterDisplay-Black.otf", 100); f2 = font("Inter-SemiBold.otf", 42)
    if link:
        y = 600
        for s in ["Bültenin", "tamamı", "Telegram'da"]:
            d.text(((W - d.textlength(s, font=f1)) / 2, y), s, font=f1, fill=BEYAZ); y += 116
        y += 40; d.rounded_rectangle([90, y, W - 90, y + 160], radius=34, fill=MAVI)
        f3 = font("InterDisplay-Black.otf", 70); d.text(((W - d.textlength(LINK_METNI, font=f3)) / 2, y + 40), LINK_METNI, font=f3, fill=BEYAZ)
        t = "Her sabah 09:00'da yeni bülten"; d.text(((W - d.textlength(t, font=f2)) / 2, y + 220), t, font=f2, fill=GRI)
    else:
        y = 660
        for s in ["Yarın sabah", "09:00'da", "yeni bülten"]:
            d.text(((W - d.textlength(s, font=f1)) / 2, y), s, font=f1, fill=BEYAZ); y += 116
        t = "Takipte kalın  " + HESAP; d.text(((W - d.textlength(t, font=f2)) / 2, y + 60), t, font=f2, fill=GRI)
    return img


# ---------------------------------------------------------------- kurgu
def cumleler(metin):
    p = re.split(r"(?<=[.!?])\s+", metin.strip())
    out = []
    for c in p:   # çok uzun cümleyi virgülden böl
        if len(c) > 150 and "," in c:
            parca, buf = c.split(", "), ""
            for x in parca:
                if len(buf) + len(x) > 110 and buf: out.append(buf.rstrip(",") + ","); buf = x
                else: buf = (buf + ", " + x) if buf else x
            out.append(buf)
        else: out.append(c)
    return [c for c in out if c]


def uret(plan, cikti_dizin, link, kaynak_goster, hz, mp3):
    os.makedirs(cikti_dizin, exist_ok=True)
    ad = plan["ad"] + ("-link" if link else "-linksiz")
    tmp = os.path.join(cikti_dizin, "_" + ad); os.makedirs(tmp, exist_ok=True); tp = os.path.join(tmp, "x")
    zaman, rep = hz["zaman"], hz["replikler"]
    # 1) ses parçaları → çıktı zaman çizelgesi
    # D: her replik ayrı ses parçası; replikler arasına 0,5–1 sn ek boşluk (tohumlu, her videoda aynı)
    rnd = random.Random(plan["ad"])
    ses_parca, sahneler, altyazi, bosluklar, t, rep_yer = [], [], [], [], 0.0, {}
    for bi, b in enumerate(plan["bolumler"]):
        bas_t = t
        for ri in range(b["replik"][0], b["replik"][1] + 1):
            ra, rz = zaman[ri]
            if ses_parca:
                # doğal duraklama (podcasttaki) korunur, üstüne 0,5–1 sn ek boşluk
                dogal = (ra - ses_parca[-1][1]) if ses_parca[-1][1] <= ra < ses_parca[-1][1] + 2 else 0.3
                ek = round(rnd.uniform(0.5, 1.0), 2); bosluklar.append(ek); t += dogal + ek
                if ri == b["replik"][0]: bas_t = t   # görsel, yeni haberin sesi başladığı karede değişir
            ses_parca.append((ra, rz, t)); rep_yer[ri] = t
            t += rz - ra
        sahneler.append(dict(b, bas=bas_t, son=t))
    for i in range(len(sahneler) - 1): sahneler[i]["son"] = sahneler[i + 1]["bas"]
    konusma = t
    toplam = konusma + SON_KART
    # 2) görsel dizisi: her bölümün süresi ≤AZAMI_GORSEL'lik dilimlere bölünür
    dilimler = []
    for s in sahneler:
        fotolar = list(s.get("fotolar", [])); serbest = [k for k in s.get("kartlar", []) if "ifade" not in k]
        sabit = []
        for k in s.get("kartlar", []):
            if "ifade" in k:
                a0 = max(s["bas"], ifade_zamani(k, zaman, rep, rep_yer)); sabit.append((a0, min(s["son"], a0 + k.get("sure", 5.0)), k))
        sabit.sort(key=lambda x: x[0])
        # çakışan kartlar: öncekinin en az 3 sn'si kalıyorsa kısalt, kalmıyorsa yeni kartı atla;
        # iki kart arasında 3 sn'den kısa boşluk kalırsa önceki kart o boşluğu da kaplar (kısa fotoğraf yanıp sönmesin)
        duz = []
        for a0, z0, k in sabit:
            if duz and a0 < duz[-1][1]:
                if a0 - duz[-1][0] >= 3.0: duz[-1] = (duz[-1][0], a0, duz[-1][2])
                else: continue
            elif duz and a0 - duz[-1][1] < 3.0:
                duz[-1] = (duz[-1][0], a0, duz[-1][2])
            duz.append((a0, z0, k))
        if duz and s["son"] - duz[-1][1] < 3.0: duz[-1] = (duz[-1][0], s["son"], duz[-1][2])
        sabit = duz
        araliklar, c = [], s["bas"]
        for a0, z0, k in sabit:
            if a0 - c > 0.05: araliklar.append((c, a0))
            c = z0
        if s["son"] - c > 0.05: araliklar.append((c, s["son"]))
        fi, ki, sira = 0, 0, 0
        for a0, z0 in araliklar:
            n = max(1, int(-(-(z0 - a0) // AZAMI_GORSEL)))
            kalan = len(fotolar) - fi
            if kalan > 0 and n > kalan and (z0 - a0) / kalan <= 15: n = kalan   # fotoğraf tekrarlanmasın (≤15 sn)
            for j in range(n):
                if not fotolar and not serbest:   # D92: fotoğrafsız ve kartsız konu → kendi başlık kartı, ödünç fotoğraf yok
                    x = ("kart", {"buyuk": s.get("kicker") or "HABER", "alt": s.get("baslik") or ""})
                elif (sira % 3 == 2 and ki < len(serbest)) or not fotolar:
                    x = ("kart", serbest[ki % max(1, len(serbest))]); ki += 1
                else:
                    x = ("foto", fotolar[fi % len(fotolar)]); fi += 1
                dilimler.append((a0 + (z0 - a0) * j / n, a0 + (z0 - a0) * (j + 1) / n, x, s)); sira += 1
        for a0, z0, k in sabit: dilimler.append((a0, z0, ("vurgu", k), s))
    dilimler.sort(key=lambda d: d[0])
    # 3) görsel klipler + bitiş kartı, geçişsiz birleştirme (kesme)
    klipler, liste = [], tp + ".list"
    for i, (a, z, (tur, x), s) in enumerate(dilimler):
        if tur == "vurgu": klipler.append(nabiz_klip(x, z - a, tp, i)); continue
        img = dikey(x["yol"]) if tur == "foto" else bilgi_karti(x)
        klipler.append(gorsel_klip(img, z - a, tp, i))
    son = bitis_karesi(plan["tarih"], link); son.save(tp + ".son.png")
    ff(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(FPS), "-t", f"{SON_KART:.3f}", "-i", tp + ".son.png",
                    "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", tp + ".son.mp4"], check=True)
    with open(liste, "w") as f:
        for k in klipler + [tp + ".son.mp4"]: f.write(f"file '{os.path.abspath(k)}'\n")
    ff(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", liste, "-c", "copy", tp + ".gorsel.mp4"], check=True)
    # 4) yazı katmanı: durum değişim anlarında RGBA kareler (concat demuxer ile süreli)
    taban = ust_katman(plan["tarih"])
    anlar = sorted({0.0, konusma} | {a for a, *_ in altyazi} | {z for _, z, *_ in altyazi} | {s["bas"] for s in sahneler}
                   | {a for a, *_ in dilimler})
    anlar = [x for x in anlar if x <= konusma]
    katman_list = tp + ".katman.list"; parcalar = []
    for i, a in enumerate(anlar[:-1]):
        z = anlar[i + 1]
        if z - a < 0.02: continue
        m = (a + z) / 2
        sahne = next((s for s in sahneler if s["bas"] <= m < s["son"]), None)
        rp = None   # konuşma yazısı kaldırıldı
        dil = next((d for d in dilimler if d[0] <= m < d[1]), None)
        kyn = dil[2][1].get("kaynak") if (dil and dil[2][0] == "foto" and kaynak_goster) else None
        p = f"{tp}.k{i:04d}.png"
        durum_karesi(taban, sahne, rp, kyn, link, kart=bool(dil and dil[2][0] in ('kart', 'vurgu'))).save(p)
        parcalar.append((p, z - a))
    with open(katman_list, "w") as f:
        for p, d in parcalar: f.write(f"file '{os.path.abspath(p)}'\nduration {d:.3f}\n")
        f.write(f"file '{os.path.abspath(parcalar[-1][0])}'\n")
    ff(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", katman_list, "-vf", f"fps={FPS},format=rgba",
                    "-c:v", "qtrle", tp + ".katman.mov"], check=True)
    # 5) ses (D89c): MP3 bir kez çözülür, replik parçaları numpy ile yerlerine konur, loudnorm ayrı adımda.
    #    Eski yol (tek filter_complex'te [2:a] başına atrim+adelay+amix) GitHub'da 25+ parçalı Shorts'ta 7 dk'yı aştı.
    import numpy as np
    SR = 48000
    ham = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", mp3, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=300).stdout
    kaynak = np.frombuffer(ham, dtype=np.float32)
    iz = np.zeros(int(round(toplam * SR)) + SR, dtype=np.float32)
    gi, gc = int(0.03 * SR), int(0.05 * SR)
    for a, z, yer in ses_parca:
        p0, p1 = int(round(a * SR)), int(round(z * SR))
        parca = kaynak[p0:p1].copy()
        if len(parca) > gi + gc:
            parca[:gi] *= np.linspace(0, 1, gi, dtype=np.float32)
            parca[-gc:] *= np.linspace(1, 0, gc, dtype=np.float32)
        h0 = int(round(yer * SR)); h1 = min(len(iz), h0 + len(parca))
        iz[h0:h1] += parca[:h1 - h0]
    iz = iz[:int(round(toplam * SR))]
    ham_wav = tp + ".ses.f32"; iz.tofile(ham_wav)
    ses_wav = tp + ".ses.wav"
    ff(["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", ham_wav,
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", ses_wav], check=True)
    # 6) birleştir: görüntü + yazı katmanı + ilerleme çubuğu + hazır ses
    mp4 = os.path.join(cikti_dizin, ad + ".mp4")
    ff(["ffmpeg", "-y", "-v", "error", "-i", tp + ".gorsel.mp4", "-i", tp + ".katman.mov", "-i", ses_wav,
        "-filter_complex", f"color=c=0xE63946:s={W}x8:r={FPS}:d={konusma:.3f}[bar];[0:v][1:v]overlay=0:0:eof_action=pass[ov];"
        f"[ov][bar]overlay=x='-W+W*t/{konusma:.3f}':y=60:eof_action=pass,format=yuv420p[v]",
        "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-t", f"{toplam:.3f}", "-movflags", "+faststart", mp4], check=True)
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    # 7) gönderi metni + zaman işaretleri
    kaynaklar = sorted({d[2][1]["kaynak"] for d in dilimler if d[2][0] == "foto"})
    metin = plan["gonderi"] + (f"\n\nBültenin tamamı: {LINK_METNI}" if link else "") + \
        (f"\n\nGörseller: {', '.join(kaynaklar)}" if kaynak_goster else "")
    with open(os.path.join(cikti_dizin, ad + "-gonderi.txt"), "w", encoding="utf-8") as f: f.write(metin + "\n")
    with open(os.path.join(cikti_dizin, ad + "-zaman.txt"), "w", encoding="utf-8") as f:
        f.write(f"{ad}.mp4 · toplam {toplam:.1f} sn\n\nPODCAST KESİTLERİ ({plan.get('mp3_ad', os.path.basename(mp3))})\n")
        for b, s in zip(plan["bolumler"], sahneler):
            a, z = zaman[b["replik"][0]][0], zaman[b["replik"][1]][1]
            f.write(f"  {b['baslik']}\n    podcastta {a:6.2f} – {z:6.2f} sn  →  videoda {s['bas']:6.2f} – {s['son']:6.2f} sn\n")
        f.write(f"\nREPLİKLER ARASI EK BOŞLUK: {len(bosluklar)} yerde, {min(bosluklar):.2f}–{max(bosluklar):.2f} sn (toplam {sum(bosluklar):.1f} sn)\n")
        for a, z, yer in ses_parca:
            f.write(f"  podcast {a:6.2f}–{z:6.2f} → video {yer:6.2f}–{yer + z - a:6.2f}\n")
        f.write("\nGÖRSEL SIRASI\n")
        for a, z, (tur, x), s in dilimler:
            f.write(f"  {a:6.2f} – {z:6.2f} sn ({z - a:4.1f}) {'foto: ' + x['kaynak'] if tur == 'foto' else ('VURGU kartı (sesle aynı anda): ' if tur == 'vurgu' else 'kart: ') + x['buyuk']}\n")
    return mp4, toplam


