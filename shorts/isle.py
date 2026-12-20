#!/usr/bin/env python3
"""Günün bölümlerinden Shorts üretir (20.12.2026, D89).

Web (GitHub Actions):  python -m shorts.isle --web [--gun 20261220]
  haber_gorsel web uygulamasından (GORSEL_URL/GORSEL_TOKEN) bölüm manifestleri, MP3'ler ve fotoğraflar alınır;
  her bölüm için:
    <bölüm>-zaman.json       → her repliğin ve haberin podcasttaki başlangıç/bitiş saniyesi (+ konuşmacı uyumu)
    <ad>.mp4                 → 80–120 sn Shorts (LINK/KAYNAK ayarına göre)
    <ad>-gonderi.txt, <ad>-zaman.txt
  Drive › <görsel kökü>/<gün>/shorts/ klasörüne yazılır. 7 günden eski shorts klasörleri haber_gorsel'de temizlenir.
Yerel deneme:  python -m shorts.isle --yerel <konular/bölüm klasörü> --mp3 <bölüm>.mp3 --cikti cikti
Ayarlar (ortam): SHORTS_LINK=true|false (varsayılan true), SHORTS_KAYNAK=true|false (varsayılan false).
"""
import argparse, base64, glob, json, os, subprocess, sys, tempfile
from datetime import datetime, timedelta, timezone

from . import hizala, kurgu, plan as planlama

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


AYLAR = ["OCAK", "ŞUBAT", "MART", "NİSAN", "MAYIS", "HAZİRAN", "TEMMUZ", "AĞUSTOS", "EYLÜL", "EKİM", "KASIM", "ARALIK"]


def ayar(ad, varsayilan):
    return str(os.environ.get(ad, varsayilan)).strip().lower() == "true"


def gun_yazi(gun):
    d = datetime.strptime(gun, "%Y%m%d")
    return f"{d.day} {AYLAR[d.month - 1]} {d.year}"


def mp3_birlestir(yollar, hedef):
    if len(yollar) == 1:
        return yollar[0]
    with open(hedef + ".list", "w") as f:
        for y in yollar:
            f.write(f"file '{os.path.abspath(y)}'\n")
    ff(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", hedef + ".list", "-c", "copy", hedef], check=True)
    return hedef


def bolum_isle(manifest, mp3, foto_yolu, cikti, link, kaynak):
    """Bir bölüm: hizala → planla → üret. Döner: üretilen dosya yolları listesi."""
    reps = [{"sp": r["sp"], "metin": r["metin"]} for r in manifest["replikler"]]
    zaman, toplam, uyum = hizala.hizala(mp3, reps)
    hz = {"zaman": zaman, "replikler": manifest["replikler"]}
    bolum = manifest["bolum"]
    zj = os.path.join(cikti, bolum + "-zaman.json")
    json.dump({"bolum": bolum, "mp3_sure": round(toplam, 2), "yontem": "resemblyzer+dp (D89)",
               "replikler": [{"no": i, "sp": r["sp"], "bas": z[0], "son": z[1], "uyum": u}
                             for i, (r, z, u) in enumerate(zip(reps, zaman, uyum))],
               "haberler": [{"no": k["no"], "tur": k.get("tur"), "baslik": k["baslik"],
                             "bas": zaman[k["bas"]][0], "son": zaman[k["son"]][1]} for k in manifest["konular"]]},
              open(zj, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # konuşmacı uyumu düşükse (sınır şüpheli) uyar; Shorts yine üretilir
    supheli = [i for i, (r, u) in enumerate(zip(reps, uyum)) if (u < 0.6 if r["sp"].startswith("Deniz") else u > 0.4)]
    if supheli:
        print(f"  ⚠ konuşmacı uyumu düşük replikler: {supheli}")
    planlar, atlanan = planlama.plan_kur(manifest, zaman, gun_yazi(manifest["tarih"]), foto_yolu)
    for a, s in atlanan:
        print(f"  – atlandı ({s} sn < {planlama.ASGARI:.0f}): {a}")
    dosyalar = [zj]
    import time as _t
    for p in planlar:
        p["mp3_ad"] = os.path.basename(mp3)
        print(f"  … {p['ad']} üretiliyor ({len(p['haberler'])} haber)", flush=True)
        t0 = _t.time()
        try:
            mp4, sure = kurgu.uret(p, cikti, link, kaynak, hz, mp3)
        except Exception as e:   # bir Shorts düşerse bölümün ötekileri sürer (D89c)
            print(f"  ✗ {p['ad']}: {str(e)[:300]}", flush=True)
            continue
        print(f"    {(_t.time() - t0):.0f} sn", flush=True)
        ad = os.path.splitext(mp4)[0]
        print(f"  ✓ {os.path.basename(mp4)}  {sure:.1f} sn  ({', '.join(h['baslik'][:40] for h in p['haberler'])})")
        dosyalar += [mp4, ad + "-gonderi.txt", ad + "-zaman.txt"]
    return dosyalar


# ------------------------------------------------------------------ yerel deneme
def yerel(klasor, mp3, cikti, link, kaynak):
    m = json.load(open(os.path.join(klasor, "konular.json"), encoding="utf-8"))
    # yerel klasörde fotoğraflar NN_konu/0K_site.ext; manifestteki sıra ile eşlenir
    konu_klasor = {int(os.path.basename(d).split("_")[0]): d for d in glob.glob(os.path.join(klasor, "[0-9][0-9]_*"))}
    sayac = {}

    def foto_yolu(g):
        for k in m["konular"]:
            if g in (k.get("gorseller") or []):
                d = konu_klasor.get(k["no"])
                if not d:
                    return None
                i = (k.get("gorseller") or []).index(g)
                f = sorted(glob.glob(os.path.join(d, "*")))
                return f[i] if i < len(f) else None
        return None
    os.makedirs(cikti, exist_ok=True)
    return bolum_isle(m, mp3, foto_yolu, cikti, link, kaynak)


# ------------------------------------------------------------------ web (haber_gorsel)
def web(gun, cikti, link, kaynak):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from render import Web
    w = Web(os.environ["GORSEL_URL"], os.environ["GORSEL_TOKEN"])
    isler = w.get(islem="shorts_isleri", gun=gun)["isler"]
    print(f"{gun}: {len(isler)} bölüm")
    os.makedirs(cikti, exist_ok=True)
    for is_ in isler:
        bolum = is_["bolum"]
        if is_.get("yapildi") and os.environ.get("SHORTS_YENIDEN", "").lower() not in ("1", "true", "evet"):
            print("•", bolum, "— Shorts zaten var, atlandı"); continue
        if not is_.get("mp3"):
            print("•", bolum, "— MP3 yok, atlandı"); continue
        print("•", bolum)
        try:
            gec = tempfile.mkdtemp()
            m = w.get(islem="dosya", id=is_["manifest"])
            manifest = json.loads(base64.b64decode(m["veri"]).decode("utf-8"))
            yollar = []
            for j, mid in enumerate(is_["mp3"]):
                d = w.get(islem="dosya", id=mid)
                p = os.path.join(gec, f"ses{j}.mp3"); open(p, "wb").write(base64.b64decode(d["veri"])); yollar.append(p)
            mp3 = mp3_birlestir(yollar, os.path.join(gec, bolum + ".mp3"))
            # D89e: ikiye bölünen bölümün yalnız ilk parçası hazırsa ses metinden çok kısa kalır → bu tur atla, sonraki tur alır
            sure = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mp3],
                                        capture_output=True, text=True).stdout.strip() or 0)
            beklenen = sum(len(r["metin"]) for r in manifest["replikler"]) / 14.8   # 20.12 Türkiye: 14,8 karakter/sn
            if sure < 0.6 * beklenen:
                print(f"  ⏳ ses eksik görünüyor ({sure:.0f} sn, metne göre ~{beklenen:.0f} sn); sonraki tura kaldı"); continue
            onbellek = {}

            def foto_yolu(g):
                if g["id"] in onbellek:
                    return onbellek[g["id"]]
                try:
                    d = w.get(islem="dosya", id=g["id"])
                    uz = {"image/png": ".png", "image/webp": ".webp"}.get(d.get("mime"), ".jpg")
                    p = os.path.join(gec, g["id"] + uz); open(p, "wb").write(base64.b64decode(d["veri"]))
                    from PIL import Image
                    with Image.open(p) as im:
                        ok = min(im.size) >= 300
                    onbellek[g["id"]] = p if ok else None
                except Exception as e:
                    print("   fotoğraf alınamadı:", g.get("id"), e); onbellek[g["id"]] = None
                return onbellek[g["id"]]
            hedef = os.path.join(cikti, bolum); os.makedirs(hedef, exist_ok=True)
            for f in bolum_isle(manifest, mp3, foto_yolu, hedef, link, kaynak):
                mime = "video/mp4" if f.endswith(".mp4") else ("application/json" if f.endswith(".json") else "text/plain")
                print("  ↑", os.path.basename(f), f"{os.path.getsize(f) // 1024} KB")
                w.shorts_yukle(gun, f, os.path.basename(f), mime)
            w.post(islem="shorts_bitti", gun=gun, bolum=bolum)
        except Exception as e:
            print("  HATA:", e)
            try:
                w.post(islem="shorts_bitti", gun=gun, bolum=bolum, hata=str(e)[:300])
            except Exception:
                pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--web", action="store_true")
    ap.add_argument("--gun", default=datetime.now(timezone(timedelta(hours=3))).strftime("%Y%m%d"))
    ap.add_argument("--yerel"); ap.add_argument("--mp3")
    ap.add_argument("--cikti", default="cikti_shorts")
    a = ap.parse_args()
    link, kaynak = ayar("SHORTS_LINK", "true"), ayar("SHORTS_KAYNAK", "false")
    if a.web:
        web(a.gun, a.cikti, link, kaynak)
    elif a.yerel:
        yerel(a.yerel, a.mp3, a.cikti, link, kaynak)
    else:
        ap.error("--web ya da --yerel gerekli")


if __name__ == "__main__":
    main()
