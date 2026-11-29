# Haber Görsel + Dikey Video — Kurulum

İki parçadan oluşur:

| Parça | Nerede çalışır | Ne yapar |
|---|---|---|
| `appscript/Gorsel.gs` | ipekkaratas2007 hesabında, yeni "Görsel Video" tablosuna bağlı Apps Script | Bülten bitince senaryodan haberleri seçer, yalnız **Seç** kutusu işaretli haberlerin linklerinden fotoğraf çeker, Drive'a koyar, video üreticiyi tetikler, sonuçları geri alır |
| `render.py` + `.github/workflows/video.yml` | GitHub Actions (bilgisayar kapalıyken de çalışır) ya da Windows PC | Fotoğrafları 1080×1920 (9:16) düzenler, her haber için ≤45 sn video yapar, Drive'a yükler |

Mevcut `news`, `haberozet`, `podcast_uretici` projelerine dokunulmaz; news tablosu yalnız okunur. Yeni bir sekme açılmadığı için `HARIC_SEKMELER` listelerini değiştirmeye gerek yok.

## 1. Apps Script (ipekkaratas2007 hesabı)
1. Drive → Yeni → Google E-Tablolar → adı **Görsel Video**.
2. Uzantılar → Apps Script → `Kod.gs` içeriğini sil, `Gorsel.gs` içeriğini yapıştır, kaydet.
3. Dosyanın başındaki `CONFIG_G` alanlarını doldur:
   - `NEWS_TABLO_ID`: news tablosunun URL'sindeki kimlik.
   - `SENARYO_KLASOR_IDLERI`: podcast_uretici'nin senaryo Google Doc'larını yazdığı klasör(ler). Boş bırakılırsa bugün oluşturulmuş, adında "senaryo/bülten" geçen belgeler ve arşiv klasörü aranır.
   - `GITHUB_REPO`: örn. `bilenkaratas/haber-video`.
   - İstersen: `HABER_SAYISI` (varsayılan 6), `ONAY_BEKLE` (true = fotoğraf çekmeden önce senin onayını bekler), `CALISMA_SAATLERI` (varsayılan 09:20; öğle/akşam için `[[9,20],[13,10],[19,20]]`).
4. Proje Ayarları → Komut dosyası özellikleri:
   - `DEEPSEEK_API_KEY` = mevcut DeepSeek anahtarı (haber seçimi için; çalıştırma başına ~0,5 sent).
   - `GITHUB_TOKEN` = 2. adımdaki ince ayarlı token.
   - İsteğe bağlı: `OPENROUTER_API_KEY` + `CONFIG_G.OPENROUTER_MODEL` (DeepSeek hata verirse yedek).
5. İşlev listesinden `kurulum` → Çalıştır → izinleri onayla. Ekranda çıkan **GORSEL_TOKEN**'ı not al. "Seçim" ve "Log" sayfaları, Drive'da `gorsel` klasörü ve günlük tetikleyici kurulur.
6. Dağıt → Yeni dağıtım → Tür: **Web uygulaması** → "Şu kullanıcı olarak çalıştır: Ben", "Erişimi olanlar: Herkes" → Dağıt. Çıkan `/exec` ile biten adres = **GORSEL_URL**. (Her istek token ister; token'sız istek reddedilir.)
7. Tabloyu yenile → menüde **🎬 Görsel Video** → "Kuru test" (model çağırmaz, indirme yapmaz): Log sayfasında bugünkü senaryolar, news satır sayıları ve örnek link eşleşmeleri görünür.

## 2. GitHub (bilenkaratas hesabı)
1. Yeni depo: `haber-video` (gizli olabilir; aylık ücretsiz 2000 dk yeter, her haber ~30-60 sn).
2. Bu klasördeki her şeyi depoya yükle (`render.py`, `requirements.txt`, `.github/workflows/video.yml`, `assets/`).
3. Depo → Settings → Secrets and variables → Actions → New secret: `GORSEL_URL`, `GORSEL_TOKEN`.
4. github.com/settings/personal-access-tokens → Fine-grained token → yalnız bu depo → Permissions: **Contents: Read and write** → bu token Apps Script'teki `GITHUB_TOKEN` olur.
5. İsteğe bağlı: `assets/muzik.mp3` (telifsiz fon müziği; yoksa video sessiz ses kanalıyla çıkar), `assets/font.ttf` + `assets/font-bold.ttf` (kendi yazı tipin).
6. Deneme: Actions → Haber videolari → Run workflow.

## Günlük akış
1. 09:20 `gorselGunluk`: Bugünün senaryo belgelerini okur. Son belge 10 dk'dan yeniyse bülten bitmemiş sayar; senaryo yoksa 12:00'ye kadar 20 dk'da bir yeniden dener.
2. DeepSeek bültende anlatılan en önemli 6 haberi seçer (trafik kazası, magazin, hava, maç sonucu, şiir/hikâye seçilmez; iş cinayetinde ölen adı ekrana yazılmaz). "Seçim" sayfasına başlık, ekran cümleleri, anahtar kelimeler ve işaretli **Seç** kutusuyla yazar.
3. Yalnız işaretli haberler için news tablosunda anahtar kelimelerle eşleşen linkler bulunur (her siteden bir link önce; Google News, X, Telegram, Bluesky linkleri atlanır). Sayfadan `og:image` / `twitter:image` / JSON-LD fotoğrafı alınır. 500 px'ten dar, logo, ikon ve şerit görseller elenir. Aynı fotoğraf iki kez alınmaz. Haber başına en çok 4 fotoğraf.
4. Drive: `gorsel/yyyymmdd/NN_baslik/kaynak/` (orijinaller, açıklamada kaynak linki) → GitHub tetiklenir.
5. render.py: `dikey/01.jpg…` (1080×1920, bulanık dolgu, fotoğraf kırpılmaz), `kapak.jpg` (Reels kapağı, başlıklı), `<kimlik>.mp4` (1080×1920, 30 fps, H.264). Video, başlık + 2-4 ekran cümlesinden oluşur. Her slayt okunma süresine göre 3,8–9 sn, toplam **en çok 45 sn**. Yavaş yakınlaşma, geçiş, "Görsel: site" notu. Yazılar Reels arayüzünün altında kalmasın diye 1180–1640 px arasında.
6. Seçim sayfasında Durum: SEÇİLDİ → GÖRSEL HAZIR → VİDEO YAPILIYOR → VİDEO HAZIR (Video sütununda link).

**Seçimi değiştirmek:** Bir haberin kutusunu kaldır. Yeniden denemek istediğin haberin Durum'unu `SEÇİLDİ` yap, menüden "İşaretli haberlerin fotoğraflarını çek"e bas.

## Windows PC'de çalıştırmak (GitHub yerine ya da yanında)
```
pip install pillow requests
winget install Gyan.FFmpeg
set GORSEL_URL=https://script.google.com/macros/s/.../exec
set GORSEL_TOKEN=...
python render.py
```
Görev Zamanlayıcı'ya 09:45 için eklenebilir. Bilgisayar kapalıysa çalışmaz; bu yüzden GitHub önerilir.

## Bilinmesi gerekenler
- Haber fotoğrafları çoğunlukla ajans ya da gazete telifindedir. "Görsel: site" notu lisans yerine geçmez. Instagram'da herkese açık paylaşımda risk sende; kendi arşivin, AA/Wikimedia Commons gibi lisanslı kaynaklar daha güvenlidir.
- Paywall'lı ya da bot engelli siteler (ft, bloomberg vb.) fotoğraf vermeyebilir. O zaman diğer kaynaklar denenir, hiçbiri yoksa Durum "GÖRSEL BULUNAMADI" olur ve video yapılmaz. İstersen Durum'u elle "GÖRSEL HAZIR" yap: o haber için koyu zemin üzerine yazılı video üretilir.
- Silme kuralı: Bu proje hiçbir haber, özet, çıktı ya da arşiv dosyasını silmez. Yalnız kendi `_parcalar` geçici dosyalarını çöpe atar ve aynı adla yeniden yüklenen videonun eskisini çöpe taşır.

## 29.11.2026 güncellemesi: kategori başına 3 haber + hook + slogan
- `secimYap_` artık her bölüm/kategori senaryosundan ayrı ayrı `CONFIG_G.KATEGORI_BASINA` (3) haber seçer. 13 kategoride günde ~39 video olur. Süre dolarsa kalan bölümler için 1 dk sonra kendini yeniden kurar. Fotoğraf çekme ayrı yürütmede başlar (6 dk sınırı).
- Model her haber için `hook` (ilk 3 sn, ≤55 karakter) ve `slogan` (kapanış, ≤45 karakter) üretir. Bunlar "Ekran metni" sütununda `HOOK: ...` ve `SLOGAN: ...` olarak durur, elle düzeltilebilir.
- render.py video yapısı: sarı zeminli hook (3,2 sn) → başlık → 3-4 cümle → koyu kırmızı slogan kartı + "Telegram @gunluk_haber" (4,2 sn). Toplam 32–45 sn.
- `denemeVideo()`: son fotoğraflı satırı kopyalayıp (kimlik `<gün>-90`) hook + slogan ekler ve GitHub'ı tetikler.
- Depo herkese açık: Actions dakika sınırı yok. Videolar artık Actions "artifact" olarak saklanmaz, yalnız Drive'a yüklenir.
