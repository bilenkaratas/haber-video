/**
 * SINIFIN SESİ · HABER GÖRSEL + DİKEY VİDEO
 * -----------------------------------------------------------------------------
 * Bu proje "Görsel Video" adlı yeni bir Google E-Tablosuna bağlı (Uzantılar →
 * Apps Script) çalışır. Mevcut news / haberozet / podcast_uretici projelerine
 * DOKUNMAZ; news tablosunu yalnız OKUR.
 *
 * Akış:
 *  1) gorselGunluk (tetikleyici, bülten hazır olduktan sonra):
 *     günün bülten senaryolarını okur → DeepSeek ile bültende işlenen en önemli
 *     N haberi seçer → "Seçim" sayfasına yazar.
 *  2) gorselleriCek: yalnız "Seç" kutusu işaretli haberler için news tablosunda
 *     eşleşen linkleri bulur, sayfalardan og:image / twitter:image / JSON-LD
 *     fotoğrafını indirir, Drive → gorsel/yyyymmdd/NN_baslik/kaynak/ klasörüne koyar.
 *  3) GitHub Actions (ya da Windows PC) render.py çalışır: fotoğrafları
 *     1080×1920 (9:16) düzenler, her haber için en çok 45 sn video üretir ve
 *     bu projenin web uygulamasına geri yükler (dikey/, video.mp4, kapak.jpg).
 *
 * Kurulum: KURULUM.md
 */

var CONFIG_G = {
  // news tablosunun kimliği (URL'deki /d/<KIMLIK>/edit)
  // Seçim/Log tablosu. Proje tabloya bağlıysa boş kalabilir (bağlı tablo kullanılır).
  GORSEL_TABLO_ID: '',               // canlı projede dolu
  NEWS_TABLO_ID: '',
  NEWS_TABLO_ADI: 'news',          // kimlik boşsa bu adla aranır
  // Bülten senaryo Google Doc'larının üretildiği klasör(ler). Boşsa arşiv klasörü
  // ve "senaryo" adlı belgeler aranır.
  SENARYO_KLASOR_IDLERI: [],
  SENARYO_KLASOR_ADLARI: ['Podcast_Cikti'],   // kimlik yoksa bu adlarla aranır
  ARSIV_KLASOR_ID: '1Pd2wZVWLz7JdZ108wmuFZXj1KPl8wzuV',
  KOK_KLASOR_ADI: 'gorsel',

  HABER_SAYISI: 6,          // (eski, artık kullanılmıyor)
  KATEGORI_BASINA: 3,       // her bölüm/kategori senaryosundan video yapılacak haber          // bülten başına seçilecek haber
  HABER_BASINA_LINK: 6,     // fotoğraf için denenecek en çok link
  HABER_BASINA_GORSEL: 4,   // haber başına en çok fotoğraf
  MIN_GENISLIK: 500,        // bundan küçük fotoğraflar alınmaz (px)
  MIN_BAYT: 15000,          // ikon/logo elemek için
  MAKS_SANIYE: 45,          // haber başına video üst sınırı

  // true: seçim yapılır ama fotoğraf çekmek için senin "Seç" kutularını
  // düzenleyip menüden "Fotoğrafları çek"e basman beklenir.
  // false: seçim + fotoğraf + video kendiliğinden ilerler (kutuyu sonradan
  // kaldırıp menüden yeniden çalıştırabilirsin).
  ONAY_BEKLE: false,

  // Bülten hazır olduktan sonraki çalışma saatleri (TR). Tam bülten 09:00'a hazır.
  CALISMA_SAATLERI: [[9, 20]],     // öğlen/akşam için örn. [[9,20],[13,10],[19,20]]
  BEKLEME_SON_SAAT: 12,            // senaryo yoksa bu saate kadar 20 dk'da bir yeniden dener

  HARIC_SEKMELER: ['linkler', 'log', 'Özet', 'Rapor', 'Özet Teşhisi', 'Kaynak Testi',
                   'sosyal eşleşme', 'Ayarlar', 'Takip Dosyaları'],
  ATLANAN_ALANLAR: ['news.google.', 't.me', 'telegram.', 'bsky.app', 'x.com', 'twitter.com',
                    'facebook.com', 'instagram.com', 'youtube.com', 'youtu.be'],
  KOTU_GORSEL: /(logo|favicon|placeholder|default[-_]?(image|img|og)|sprite|blank|spacer|avatar|icon[-_]|share[-_]?default|og[-_]default)/i,

  DEEPSEEK_MODEL: 'deepseek-chat',
  OPENROUTER_MODEL: '',            // örn. 'deepseek/deepseek-chat-v3-0324:free' (yedek)

  GITHUB_REPO: 'bilenkaratas/haber-video',                 // örn. 'bilenkaratas/haber-video'
  MARKA: 'SINIFIN SESİ',
  TZ: 'Europe/Istanbul'
};

var SAYFA_SECIM = 'Seçim';
var SAYFA_LOG = 'Log';
var BASLIKLAR = ['Tarih', 'Sıra', 'Bülten', 'Başlık', 'Ekran metni', 'Anahtar kelimeler', 'Seç',
                 'Linkler', 'Görseller', 'Kaynaklar', 'Durum', '9:16 kareler', 'Video', 'Not', 'Kimlik'];
var K = {}; BASLIKLAR.forEach(function (b, i) { K[b] = i; });

// Durumlar
var D_SECILDI = 'SEÇİLDİ', D_GORSEL = 'GÖRSEL HAZIR', D_ISLENIYOR = 'VİDEO YAPILIYOR',
    D_VIDEO = 'VİDEO HAZIR', D_GORSEL_YOK = 'GÖRSEL BULUNAMADI', D_HATA = 'HATA';

/* =========================== MENÜ VE KURULUM =========================== */

function onOpen() {
  SpreadsheetApp.getUi().createMenu('🎬 Görsel Video')
    .addItem('Bugünün haberlerini seç (bülten hazırsa)', 'secimYap')
    .addItem('İşaretli haberlerin fotoğraflarını çek', 'gorselleriCek')
    .addItem('Video üretimini şimdi tetikle (GitHub)', 'videoTetikle')
    .addSeparator()
    .addItem('Kuru test (model ve indirme yok)', 'gorselKuruTest')
    .addItem('Kurulum / tetikleyicileri yenile', 'kurulum')
    .addToUi();
}

function kurulum() {
  var ss = tablo_();
  if (/Başlıksız|Untitled/i.test(ss.getName())) ss.rename('Görsel Video');
  var sh = ss.getSheetByName(SAYFA_SECIM) || ss.insertSheet(SAYFA_SECIM);
  if (sh.getLastRow() === 0) {
    sh.getRange(1, 1, 1, BASLIKLAR.length).setValues([BASLIKLAR]).setFontWeight('bold');
    sh.setFrozenRows(1);
    sh.setColumnWidth(K['Başlık'] + 1, 320); sh.setColumnWidth(K['Ekran metni'] + 1, 380);
  }
  if (!ss.getSheetByName(SAYFA_LOG)) ss.insertSheet(SAYFA_LOG).appendRow(['Zaman', 'İşlev', 'Mesaj']);

  var p = PropertiesService.getScriptProperties();
  if (!p.getProperty('GORSEL_TOKEN')) p.setProperty('GORSEL_TOKEN', Utilities.getUuid().replace(/-/g, ''));
  kokKlasor_();

  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (['gorselGunluk', 'gorselTekrar', 'onOpen'].indexOf(t.getHandlerFunction()) >= 0) ScriptApp.deleteTrigger(t);
  });
  // Bağımsız projede menü için tabloya "açılınca" tetikleyicisi
  try { if (!SpreadsheetApp.getActive()) ScriptApp.newTrigger('onOpen').forSpreadsheet(ss).onOpen().create(); } catch (e) {
    ScriptApp.newTrigger('onOpen').forSpreadsheet(ss).onOpen().create(); }
  CONFIG_G.CALISMA_SAATLERI.forEach(function (hm) {
    ScriptApp.newTrigger('gorselGunluk').timeBased().atHour(hm[0]).nearMinute(hm[1])
      .everyDays(1).inTimezone(CONFIG_G.TZ).create();
  });
  var eksik = [];
  try { log_('kurulum', 'news tablosu: ' + newsTabloId_()); } catch (e) { eksik.push('CONFIG_G.NEWS_TABLO_ID'); }
  if (!llmAnahtari_('DEEPSEEK')) eksik.push('Komut dosyası özelliği DEEPSEEK_API_KEY');
  if (!CONFIG_G.GITHUB_REPO || !p.getProperty('GITHUB_TOKEN')) eksik.push('GITHUB_REPO + GITHUB_TOKEN (video için)');
  var msj = 'Kurulum tamam. GORSEL_TOKEN: ' + p.getProperty('GORSEL_TOKEN') +
            (eksik.length ? '\nEksik: ' + eksik.join(', ') : '');
  log_('kurulum', msj);
  try { SpreadsheetApp.getUi().alert(msj); } catch (e) {}
}

/* ============================ GÜNLÜK AKIŞ ============================ */

function gorselGunluk() {
  var n = secimYap_();
  if (n === -1) {   // bülten henüz yok → yeniden dene
    var saat = Number(Utilities.formatDate(new Date(), CONFIG_G.TZ, 'H'));
    if (saat < CONFIG_G.BEKLEME_SON_SAAT) tekrarKur_(20);
    return;
  }
  if (n > 0 && !CONFIG_G.ONAY_BEKLE) tekrarKur_(1, 'gorselleriCek');   // ayrı yürütme: 6 dk sınırı
}

function gorselTekrar() { temizleTetikleyici_('gorselTekrar'); gorselGunluk(); }

function secimYap() {
  var n = secimYap_();
  var m = n === -1 ? 'Bugün yeni bülten senaryosu bulunamadı.' : n + ' haber seçildi. "Seç" kutularını düzenleyip "Fotoğrafları çek" diyebilirsin.';
  try { tablo_().toast(m, 'Görsel Video', 8); } catch (e) {}
}

/** @return {number} seçilen haber sayısı, senaryo yoksa -1
 *  Her bölüm/kategori senaryosundan CONFIG_G.KATEGORI_BASINA (3) haber seçer.
 *  Süre dolarsa kalan bölümler için 1 dk sonra kendini yeniden kurar. */
function secimYap_() {
  var basla = Date.now();
  var docs = bugununSenaryolari_();
  var p = PropertiesService.getScriptProperties();
  var gun = bugun_();
  var islenen = JSON.parse(p.getProperty('ISLENEN_' + gun) || '[]');
  var yeni = docs.filter(function (d) { return islenen.indexOf(d.id) < 0; });
  if (!yeni.length) { log_('secim', 'Yeni senaryo yok (' + docs.length + ' belge daha önce işlenmiş).'); return -1; }

  var adet = CONFIG_G.KATEGORI_BASINA || 3;
  var sh = secimSayfasi_();
  var toplam = 0, biten = [];
  for (var di = 0; di < yeni.length; di++) {
    if (Date.now() - basla > 4 * 60 * 1000) { tekrarKur_(1, 'gorselTekrar'); log_('secim', 'Süre doldu, kalan ' + (yeni.length - di) + ' bölüm 1 dk sonra.'); break; }
    var d = yeni[di];
    var oncekiBasliklar = bugununSecimleri_().map(function (r) { return r[K['Başlık']]; });
    var haberler = haberSecLLM_('### ' + d.ad + '\n' + d.metin, oncekiBasliklar, adet);
    if (!haberler || !haberler.length) haberler = haberSecYedek_([d], adet);
    haberler = haberler.slice(0, adet);
    var mevcut = bugununSecimleri_().length;
    var satirlar = haberler.map(function (h, i) {
      var r = new Array(BASLIKLAR.length).join('.').split('.').map(function () { return ''; });
      var ekran = (h.ekran || []).slice(0, 4);
      var hook = h.hook || hookYedek_(h);
      if (hook) ekran.unshift('HOOK: ' + hook);
      if (h.slogan) ekran.push('SLOGAN: ' + h.slogan);
      r[K['Tarih']] = gun; r[K['Sıra']] = mevcut + i + 1; r[K['Bülten']] = d.ad;
      r[K['Başlık']] = h.baslik; r[K['Ekran metni']] = ekran.join(' | ');
      r[K['Anahtar kelimeler']] = (h.anahtar || []).join(', ');
      r[K['Seç']] = true; r[K['Durum']] = D_SECILDI;
      r[K['Kimlik']] = gun + '-' + ('0' + (mevcut + i + 1)).slice(-2);
      return r;
    });
    if (satirlar.length) {
      var bas = sh.getLastRow() + 1;
      sh.getRange(bas, 1, satirlar.length, BASLIKLAR.length).setValues(satirlar);
      sh.getRange(bas, K['Seç'] + 1, satirlar.length, 1).insertCheckboxes();
      sh.getRange(bas, K['Seç'] + 1, satirlar.length, 1).setValue(true);
      SpreadsheetApp.flush();
    }
    toplam += satirlar.length; biten.push(d.id);
    islenen.push(d.id);
    p.setProperty('ISLENEN_' + gun, JSON.stringify(islenen));
    log_('secim', d.ad + ': ' + satirlar.length + ' haber seçildi.');
  }
  return toplam;
}

/* ====================== SENARYOLARI BULMA ====================== */

function bugununSenaryolari_(gunGeri) {
  var gece = new Date(Utilities.formatDate(new Date(), CONFIG_G.TZ, "yyyy-MM-dd'T'00:00:00XXX"));
  if (gunGeri) gece = new Date(gece.getTime() - gunGeri * 864e5);   // kuru test için
  var sonuc = [], gorulen = {};
  function ekle(f) {
    if (gorulen[f.getId()] || f.getMimeType() !== MimeType.GOOGLE_DOCS) return;
    if (f.getDateCreated() < gece) return;
    gorulen[f.getId()] = true;
    var t = '';
    try { t = DocumentApp.openById(f.getId()).getBody().getText(); } catch (e) { return; }
    if (t.length < 400) return;
    sonuc.push({ id: f.getId(), ad: f.getName(), metin: t, zaman: f.getDateCreated() });
  }
  var klasorler = CONFIG_G.SENARYO_KLASOR_IDLERI.slice();
  if (!klasorler.length) (CONFIG_G.SENARYO_KLASOR_ADLARI || []).forEach(function (ad) {
    var it0 = DriveApp.getFoldersByName(ad); while (it0.hasNext()) klasorler.push(it0.next().getId());
  });
  klasorler.forEach(function (id) {
    try {
      var k = DriveApp.getFolderById(id);
      var it = k.getFilesByType(MimeType.GOOGLE_DOCS); while (it.hasNext()) ekle(it.next());
      var alt = k.getFolders();  // bir alt seviye (örn. günlük çıktı klasörü)
      while (alt.hasNext()) { var it2 = alt.next().getFilesByType(MimeType.GOOGLE_DOCS); while (it2.hasNext()) ekle(it2.next()); }
    } catch (e) { log_('senaryo', 'Klasör açılamadı ' + id + ': ' + e); }
  });
  if (!klasorler.length) {
    var q = "mimeType = 'application/vnd.google-apps.document' and trashed = false and " +
            "createdDate > '" + Utilities.formatDate(gece, 'UTC', "yyyy-MM-dd'T'HH:mm:ss") + "' and " +
            "(title contains 'senaryo' or title contains 'Senaryo' or title contains 'bülten' or title contains 'Bülten')";
    var it3 = DriveApp.searchFiles(q); while (it3.hasNext()) ekle(it3.next());
    if (CONFIG_G.ARSIV_KLASOR_ID) { try { var it4 = DriveApp.getFolderById(CONFIG_G.ARSIV_KLASOR_ID).getFilesByType(MimeType.GOOGLE_DOCS); while (it4.hasNext()) ekle(it4.next()); } catch (e) {} }
  }
  // "sosyal eşleşme" içeriği asla kullanılmaz
  sonuc = sonuc.filter(function (d) { return !/sosyal\s*e[şs]le[şs]me/i.test(d.ad); });
  sonuc.sort(function (a, b) { return a.zaman - b.zaman; });
  // Bülten bitmiş mi? En yeni belge 10 dk'dan yeniyse üretim sürüyor olabilir → bekle
  if (sonuc.length && (new Date() - sonuc[sonuc.length - 1].zaman) < 10 * 60 * 1000) return [];
  return sonuc;
}

/* ========================= HABER SEÇİMİ (LLM) ========================= */

function haberSecLLM_(metin, oncekiBasliklar, adet) {
  adet = adet || CONFIG_G.KATEGORI_BASINA || 3;
  var sistem = 'Sen Sınıfın Sesi haber bülteninin görsel editörüsün. Yalnız verilen bülten senaryosunda ' +
    'GERÇEKTEN anlatılan haberlerden seçim yaparsın, bilgi uydurmazsın. Yalnız JSON döndürürsün.';
  var istem = [
    'Aşağıdaki bülten bölümünden (tek kategori) dikey (9:16) kısa video yapılacak en önemli ' + adet + ' haberi seç.',
    'Kurallar:',
    '- Bu bölümde anlatılan en önemli ' + adet + ' haber; bölümde daha az haber varsa olan kadar.',
    '- Trafik kazası, magazin, hava durumu ve maç sonucu seçme. Şiir, hikâye, açılış ve kapanış seçilmez.',
    '- İş cinayetlerinde ölenlerin adını ekrana yazma; olayı ve sorumluluğu anlat.',
    '- "hook": videonun ilk 3 saniyesi. En çok 55 karakter. İzleyeni durduracak vurucu bir cümle ya da soru;',
    '  rakam, çarpıcı karşıtlık ya da somut ayrıntı kullan. Yalnız senaryodaki bilgiye dayan, abartma, tık tuzağı yapma.',
    '- "baslik": en çok 70 karakter, Türkçe, haber dili.',
    '- "ekran": 3-4 kısa cümle (her biri en çok 110 karakter), yalnız senaryodaki bilgiler; son cümle "neden önemli".',
    '- "slogan": en çok 45 karakter, enerjik ve umutlu kapanış; emek, dayanışma, insanlığın kazanacağı duygusu.',
    '  Her haber için farklı olsun; haberle bağlantılı olsun; parti adı, hakaret, şiddet çağrısı yok.',
    '- "anahtar": haberin kaynak satırlarında geçecek 4-8 ayırt edici kelime: özel adlar (kişi, kurum, yer, şirket) ' +
      'öncelikli; yabancı haberse adın özgün yazımını ve İngilizcesini de ekle (ör. "Sofia", "София").',
    '- "onem": 1-10.',
    oncekiBasliklar && oncekiBasliklar.length ? '- Bugün zaten seçilmiş şu haberleri yeni gelişme yoksa tekrar seçme: ' + oncekiBasliklar.slice(-60).join(' / ') : '',
    'Biçim: {"haberler":[{"bolum":"...","hook":"...","baslik":"...","ekran":["..."],"slogan":"...","anahtar":["..."],"onem":8}]}',
    '', 'SENARYO:', metin.slice(0, 60000)
  ].join('\n');
  var cevap = llm_(sistem, istem);
  if (!cevap) return null;
  try {
    var j = JSON.parse(cevap.replace(/^\x60{3}(json)?/i, '').replace(/\x60{3}\s*$/, '').trim());
    var l = (j.haberler || j).filter(function (h) { return h && h.baslik; });
    l.sort(function (a, b) { return (b.onem || 0) - (a.onem || 0); });
    return l;
  } catch (e) { log_('secim', 'LLM JSON okunamadı: ' + String(cevap).slice(0, 300)); return null; }
}

/** Model yoksa: en uzun paragraflar + büyük harfli kelimeler */
function haberSecYedek_(docs, adet) {
  adet = adet || CONFIG_G.KATEGORI_BASINA || 3;
  var paragraflar = [];
  docs.forEach(function (d) {
    d.metin.split(/\n{1,}/).forEach(function (p) {
      p = p.replace(/^[^:]{1,25}:\s*/, '').trim();   // "Deniz:" etiketleri
      if (p.length > 250 && !/(şiir|hikâye|hikaye|günaydın|iyi akşamlar|iyi günler|dize|yazar)/i.test(p.slice(0, 160))) paragraflar.push(p);
    });
  });
  paragraflar.sort(function (a, b) { return b.length - a.length; });
  return paragraflar.slice(0, adet).map(function (p) {
    var cumleler = p.split(/(?<=[.!?])\s+/).filter(function (c) { return c.length > 20; });
    var ozel = (p.match(/\b[A-ZÇĞİÖŞÜ][a-zçğıöşüâîû]{2,}(?:\s+[A-ZÇĞİÖŞÜ][a-zçğıöşüâîû]{2,})?/g) || [])
      .filter(function (w, i, a) { return a.indexOf(w) === i; }).slice(0, 8);
    return { baslik: cumleler[0].slice(0, 70), ekran: cumleler.slice(1, 4).map(function (c) { return c.slice(0, 110); }), anahtar: ozel, onem: 5 };
  });
}

/** Model hook vermezse: başlıktaki rakam ya da kısa çarpıcı kalıp */
function hookYedek_(h) {
  var b = String(h.baslik || '');
  var sayi = b.match(/\d[\d.,]*\s*\S+/);
  if (sayi) return sayi[0] + '. Bunu bilmelisiniz.';
  return b.length <= 55 ? b + '?' : 'Bu haberi kaçırmayın.';
}

function llmAnahtari_(tur) {
  var p = PropertiesService.getScriptProperties();
  var adlar = tur === 'DEEPSEEK' ? ['DEEPSEEK_API_KEY', 'DEEPSEEK_KEY', 'deepseek_api_key'] : ['OPENROUTER_API_KEY', 'OPENROUTER_KEY'];
  for (var i = 0; i < adlar.length; i++) { var v = p.getProperty(adlar[i]); if (v) return v; }
  return '';
}

function llm_(sistem, istem) {
  var denemeler = [];
  if (llmAnahtari_('DEEPSEEK')) denemeler.push({ url: 'https://api.deepseek.com/chat/completions', key: llmAnahtari_('DEEPSEEK'), model: CONFIG_G.DEEPSEEK_MODEL, json: true });
  if (llmAnahtari_('OPENROUTER') && CONFIG_G.OPENROUTER_MODEL) denemeler.push({ url: 'https://openrouter.ai/api/v1/chat/completions', key: llmAnahtari_('OPENROUTER'), model: CONFIG_G.OPENROUTER_MODEL, json: false });
  for (var i = 0; i < denemeler.length; i++) {
    var d = denemeler[i];
    try {
      var govde = { model: d.model, temperature: 0.2, messages: [{ role: 'system', content: sistem }, { role: 'user', content: istem }] };
      if (d.json) govde.response_format = { type: 'json_object' };
      var r = UrlFetchApp.fetch(d.url, { method: 'post', contentType: 'application/json', muteHttpExceptions: true,
        headers: { Authorization: 'Bearer ' + d.key }, payload: JSON.stringify(govde) });
      if (r.getResponseCode() === 200) return JSON.parse(r.getContentText()).choices[0].message.content;
      log_('llm', d.model + ' HTTP ' + r.getResponseCode() + ': ' + r.getContentText().slice(0, 200));
    } catch (e) { log_('llm', d.model + ': ' + e); }
  }
  return null;
}

/* =================== LİNK EŞLEME + FOTOĞRAF ÇEKME =================== */

function gorselleriCek() {
  var basla = Date.now();
  temizleTetikleyici_('gorselleriCek');   // tek seferlik devam tetikleyicileri birikmesin
  var sh = secimSayfasi_();
  var veri = sh.getDataRange().getValues();
  var bekleyen = [];
  for (var i = 1; i < veri.length; i++) {
    if (veri[i][K['Seç']] === true && veri[i][K['Durum']] === D_SECILDI) bekleyen.push(i);
  }
  if (!bekleyen.length) { log_('gorsel', 'İşaretli ve bekleyen haber yok.'); return; }

  var satirlar = haberSatirlari_();
  log_('gorsel', bekleyen.length + ' haber, news tablosunda ' + satirlar.length + ' satır.');
  var hazir = 0;
  for (var b = 0; b < bekleyen.length; b++) {
    if (Date.now() - basla > 4.5 * 60 * 1000) { tekrarKur_(1, 'gorselleriCek'); log_('gorsel', 'Süre doldu, 1 dk sonra devam.'); break; }
    var i2 = bekleyen[b], r = veri[i2];
    var anahtar = String(r[K['Anahtar kelimeler']]).split(',').map(function (s) { return s.trim(); }).filter(String);
    var eslesen = linkEsle_(satirlar, anahtar, r[K['Başlık']]);
    var klasor = haberKlasoru_(r[K['Tarih']], r[K['Kimlik']], r[K['Başlık']]);
    var kaynakKlasor = altKlasor_(klasor, 'kaynak');
    var sonuc = fotograflariIndir_(eslesen, kaynakKlasor);
    var satirNo = i2 + 1;
    sh.getRange(satirNo, K['Linkler'] + 1).setValue(eslesen.map(function (e) { return e.link; }).join('\n'));
    sh.getRange(satirNo, K['Görseller'] + 1).setValue(sonuc.map(function (g) { return g.id; }).join('\n'));
    sh.getRange(satirNo, K['Kaynaklar'] + 1).setValue(sonuc.map(function (g) { return g.kaynak; }).join('\n'));
    sh.getRange(satirNo, K['Not'] + 1).setValue(eslesen.length + ' link eşleşti, ' + sonuc.length + ' fotoğraf · ' + klasor.getUrl());
    sh.getRange(satirNo, K['Durum'] + 1).setValue(sonuc.length ? D_GORSEL : D_GORSEL_YOK);
    if (sonuc.length) hazir++;
  }
  SpreadsheetApp.flush();
  if (hazir) videoTetikle();
}

/** news tablosundaki bütün haber satırları (yardımcı sekmeler hariç) */
function haberSatirlari_() {
  var ss = SpreadsheetApp.openById(newsTabloId_());
  var haric = CONFIG_G.HARIC_SEKMELER.map(norm_);
  var cikti = [];
  ss.getSheets().forEach(function (s) {
    if (haric.indexOf(norm_(s.getName())) >= 0) return;
    var v = s.getDataRange().getValues();
    if (v.length < 2) return;
    var kol = sutunBul_(v);
    if (kol.link < 0) return;
    for (var i = 1; i < v.length; i++) {
      var link = String(v[i][kol.link] || '').trim();
      if (!/^https?:\/\//.test(link)) continue;
      cikti.push({ sekme: s.getName(), link: link,
        baslik: kol.baslik >= 0 ? String(v[i][kol.baslik]) : '',
        ozet: kol.ozet >= 0 ? String(v[i][kol.ozet]) : '',
        kaynak: kol.kaynak >= 0 ? String(v[i][kol.kaynak]) : alan_(link),
        tum: v[i].filter(function (h) { return !/^https?:\/\//.test(String(h)); }).join(' ').slice(0, 3000) });   // başlık satırı yoksa yedek
    }
  });
  return cikti;
}

/** Başlık satırından sütunları bulur; bulamazsa veriden tahmin eder. */
function sutunBul_(v) {
  var bas = v[0].map(function (h) { return norm_(h); });
  function ara(re) { for (var i = 0; i < bas.length; i++) if (re.test(bas[i])) return i; return -1; }
  var kol = { baslik: ara(/^(baslik|title|haber|manset)/), link: ara(/(link|url|baglanti|adres)/),
              ozet: ara(/(ozet|summary|aciklama|description|icerik)/), kaynak: ara(/(kaynak|source|site|yayin)/) };
  if (kol.link < 0) {   // en çok http içeren sütun
    var say = bas.map(function () { return 0; });
    for (var r = 1; r < Math.min(v.length, 30); r++) v[r].forEach(function (h, c) { if (/^https?:\/\//.test(String(h))) say[c]++; });
    var enc = say.indexOf(Math.max.apply(null, say)); if (say[enc] > 0) kol.link = enc;
  }
  return kol;
}

/** Anahtar kelime puanıyla en iyi linkleri seçer (farklı sitelerden). */
function linkEsle_(satirlar, anahtar, baslik) {
  var ak = anahtar.map(norm_).filter(function (a) { return a.length >= 3; });
  if (!ak.length) ak = norm_(baslik).split(/\s+/).filter(function (w) { return w.length >= 5; });
  var esik = Math.max(2, Math.ceil(ak.length * 0.34));
  var puanli = [];
  satirlar.forEach(function (s) {
    if (atlanacakMi_(s.link)) return;
    var b = norm_(s.baslik), o = norm_((s.ozet || '') + ' ' + (s.baslik || s.ozet ? '' : (s.tum || ''))), p = 0;
    ak.forEach(function (a) { if (b.indexOf(a) >= 0) p += 1.5; else if (o.indexOf(a) >= 0) p += 1; });
    if (p >= esik) puanli.push({ link: s.link, kaynak: s.kaynak || alan_(s.link), puan: p, sekme: s.sekme });
  });
  puanli.sort(function (x, y) { return y.puan - x.puan; });
  var siteler = {}, secilen = [];
  puanli.forEach(function (x) {   // önce her siteden bir link
    var a = alan_(x.link); if (siteler[a] || secilen.length >= CONFIG_G.HABER_BASINA_LINK) return;
    siteler[a] = 1; secilen.push(x);
  });
  puanli.forEach(function (x) {
    if (secilen.length >= CONFIG_G.HABER_BASINA_LINK) return;
    if (secilen.indexOf(x) < 0 && secilen.every(function (s) { return s.link !== x.link; })) secilen.push(x);
  });
  return secilen;
}

function atlanacakMi_(link) {
  var a = alan_(link);
  return CONFIG_G.ATLANAN_ALANLAR.some(function (x) { return a === x || a.indexOf(x) === 0 || a.indexOf('.' + x) >= 0 || (x.slice(-1) === '.' && a.indexOf(x) >= 0); });
}

function fotograflariIndir_(eslesen, klasor) {
  var sonuc = [], ozetler = {};
  for (var i = 0; i < eslesen.length && sonuc.length < CONFIG_G.HABER_BASINA_GORSEL; i++) {
    var e = eslesen[i];
    try {
      var r = UrlFetchApp.fetch(e.link, { muteHttpExceptions: true, followRedirects: true, validateHttpsCertificates: false,
        headers: { 'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36', 'Accept-Language': 'tr,en;q=0.8' } });
      if (r.getResponseCode() >= 400) continue;
      var adaylar = gorselAdaylari_(r.getContentText().slice(0, 600000), e.link);
      for (var j = 0; j < adaylar.length && j < 3; j++) {
        var g = gorselIndir_(adaylar[j]);
        if (!g) continue;
        var md5 = Utilities.base64Encode(Utilities.computeDigest(Utilities.DigestAlgorithm.MD5, g.blob.getBytes()));
        if (ozetler[md5]) continue; ozetler[md5] = 1;
        var ad = ('0' + (sonuc.length + 1)).slice(-2) + '_' + alan_(e.link).replace(/[^a-z0-9.]/gi, '') + '.' + g.uzanti;
        var f = klasor.createFile(g.blob.setName(ad));
        f.setDescription('Kaynak: ' + e.link + '\nGörsel: ' + adaylar[j]);
        sonuc.push({ id: f.getId(), kaynak: alan_(e.link), genislik: g.genislik, yukseklik: g.yukseklik });
        break;   // her sayfadan bir fotoğraf
      }
    } catch (err) { log_('gorsel', e.link + ': ' + err); }
  }
  return sonuc;
}

/** Sayfadaki ana fotoğraf adayları (öncelik sırasıyla) */
function gorselAdaylari_(html, sayfa) {
  var l = [];
  function ekle(u) {
    if (!u) return; u = u.replace(/&amp;/g, '&').trim();
    if (/^data:/.test(u)) return;
    u = tamUrl_(u, sayfa);
    if (CONFIG_G.KOTU_GORSEL.test(u.split('?')[0])) return;
    if (/\.(svg|gif)(\?|$)/i.test(u)) return;
    if (l.indexOf(u) < 0) l.push(u);
  }
  var meta = html.match(/<meta\b[^>]*>/gi) || [];
  var oncelik = ['og:image:secure_url', 'og:image', 'og:image:url', 'twitter:image', 'twitter:image:src'];
  oncelik.forEach(function (ad) {
    meta.forEach(function (m) {
      var n = (m.match(/\b(?:property|name|itemprop)\s*=\s*["']([^"']+)["']/i) || [])[1];
      var c = (m.match(/\bcontent\s*=\s*["']([^"']+)["']/i) || [])[1];
      if (n && n.toLowerCase() === ad) ekle(c);
    });
  });
  var ld = html.match(/"image"\s*:\s*(\{[^}]*?"url"\s*:\s*"([^"]+)"|\[\s*"([^"]+)"|"([^"]+)")/i);
  if (ld) ekle((ld[2] || ld[3] || ld[4] || '').replace(/\\\//g, '/'));
  var rel = html.match(/<link[^>]+rel=["']image_src["'][^>]*href=["']([^"']+)["']/i); if (rel) ekle(rel[1]);
  // makale gövdesindeki ilk büyük <img>
  var imgler = html.match(/<img\b[^>]*>/gi) || [];
  for (var i = 0; i < imgler.length && l.length < 5; i++) {
    var src = (imgler[i].match(/\b(?:data-src|data-original|src)\s*=\s*["']([^"']+)["']/i) || [])[1];
    var w = Number((imgler[i].match(/\bwidth\s*=\s*["']?(\d+)/i) || [])[1] || 0);
    if (src && (w >= CONFIG_G.MIN_GENISLIK || /(\/(uploads|images|media|foto|resim)\/)/i.test(src))) ekle(src);
  }
  return l;
}

function gorselIndir_(url) {
  var r = UrlFetchApp.fetch(url, { muteHttpExceptions: true, followRedirects: true, validateHttpsCertificates: false,
    headers: { 'User-Agent': 'Mozilla/5.0 Chrome/124', Accept: 'image/avif,image/webp,image/jpeg,image/png,*/*' } });
  if (r.getResponseCode() !== 200) return null;
  var blob = r.getBlob(), bytes = blob.getBytes();
  if (bytes.length < CONFIG_G.MIN_BAYT || bytes.length > 20 * 1024 * 1024) return null;
  var o = gorselOlcu_(bytes);
  if (!o) return null;
  if (o.w < CONFIG_G.MIN_GENISLIK || o.h < 300) return null;
  if (o.w / o.h > 4 || o.h / o.w > 4) return null;   // şerit/banner
  blob.setContentType(o.mime);
  return { blob: blob, uzanti: o.uzanti, genislik: o.w, yukseklik: o.h };
}

/** JPEG / PNG / WebP başlığından boyut okur. */
function gorselOlcu_(b) {
  function u(i) { return b[i] & 255; }
  if (u(0) === 0x89 && u(1) === 0x50 && u(2) === 0x4E && u(3) === 0x47)
    return { mime: 'image/png', uzanti: 'png', w: (u(16) << 24 | u(17) << 16 | u(18) << 8 | u(19)), h: (u(20) << 24 | u(21) << 16 | u(22) << 8 | u(23)) };
  if (u(0) === 0xFF && u(1) === 0xD8) {
    var i = 2;
    while (i < b.length - 9) {
      if (u(i) !== 0xFF) { i++; continue; }
      var m = u(i + 1);
      if (m === 0xD8 || m === 0x01 || (m >= 0xD0 && m <= 0xD7)) { i += 2; continue; }
      var len = u(i + 2) << 8 | u(i + 3);
      if (m >= 0xC0 && m <= 0xCF && m !== 0xC4 && m !== 0xC8 && m !== 0xCC)
        return { mime: 'image/jpeg', uzanti: 'jpg', h: u(i + 5) << 8 | u(i + 6), w: u(i + 7) << 8 | u(i + 8) };
      i += 2 + len;
    }
    return null;
  }
  if (u(0) === 0x52 && u(1) === 0x49 && u(8) === 0x57 && u(9) === 0x45) {   // RIFF....WEBP
    var t = String.fromCharCode(u(12), u(13), u(14), u(15));
    if (t === 'VP8 ') return { mime: 'image/webp', uzanti: 'webp', w: (u(26) | u(27) << 8) & 0x3FFF, h: (u(28) | u(29) << 8) & 0x3FFF };
    if (t === 'VP8L') { var b0 = u(21), b1 = u(22), b2 = u(23), b3 = u(24);
      return { mime: 'image/webp', uzanti: 'webp', w: 1 + (((b1 & 0x3F) << 8) | b0), h: 1 + (((b3 & 0xF) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6)) }; }
    if (t === 'VP8X') return { mime: 'image/webp', uzanti: 'webp', w: 1 + (u(24) | u(25) << 8 | u(26) << 16), h: 1 + (u(27) | u(28) << 8 | u(29) << 16) };
  }
  return null;
}

/* ===================== VİDEO TETİKLEME (GitHub) ===================== */

function videoTetikle() {
  var p = PropertiesService.getScriptProperties();
  var tok = p.getProperty('GITHUB_TOKEN');
  if (!CONFIG_G.GITHUB_REPO || !tok) { log_('video', 'GITHUB_REPO/GITHUB_TOKEN yok; render.py elle ya da zamanlı çalışmalı.'); return; }
  var r = UrlFetchApp.fetch('https://api.github.com/repos/' + CONFIG_G.GITHUB_REPO + '/dispatches', {
    method: 'post', muteHttpExceptions: true, contentType: 'application/json',
    headers: { Authorization: 'Bearer ' + tok, Accept: 'application/vnd.github+json' },
    payload: JSON.stringify({ event_type: 'gorsel_hazir' }) });
  log_('video', 'GitHub tetikleme HTTP ' + r.getResponseCode() + (r.getResponseCode() === 204 ? ' (tamam)' : ': ' + r.getContentText().slice(0, 200)));
}

/* ======================= WEB UYGULAMASI (API) ======================= */
// render.py bu uçlarla konuşur. Dağıtım: "Ben olarak çalıştır", erişim "Herkes".
// Her istekte token zorunlu.

function doGet(e) {
  var p = e.parameter || {};
  if (!tokenGecerli_(p.token)) return json_({ ok: false, hata: 'yetki' });
  if (p.islem === 'isler') return json_({ ok: true, isler: isListesi_() });
  if (p.islem === 'dosya') {
    if (!izinliDosya_(p.id)) return json_({ ok: false, hata: 'izinsiz dosya' });
    var f = DriveApp.getFileById(p.id), bl = f.getBlob();
    return json_({ ok: true, ad: f.getName(), mime: bl.getContentType(), veri: Utilities.base64Encode(bl.getBytes()) });
  }
  return json_({ ok: false, hata: 'bilinmeyen işlem' });
}

function doPost(e) {
  var g; try { g = JSON.parse(e.postData.contents); } catch (x) { return json_({ ok: false, hata: 'json' }); }
  if (!tokenGecerli_(g.token)) return json_({ ok: false, hata: 'yetki' });
  var satir = satirBul_(g.is_id);
  if (!satir) return json_({ ok: false, hata: 'iş yok' });
  if (g.islem === 'basla') { durumYaz_(satir, D_ISLENIYOR, null); return json_({ ok: true }); }
  if (g.islem === 'parca') return json_(parcaKaydet_(satir, g));
  if (g.islem === 'bitti') {
    durumYaz_(satir, g.hata ? D_HATA : D_VIDEO, g.not || null);
    return json_({ ok: true });
  }
  return json_({ ok: false, hata: 'bilinmeyen işlem' });
}

function isListesi_() {
  var v = secimSayfasi_().getDataRange().getValues(), l = [];
  for (var i = 1; i < v.length; i++) {
    var r = v[i];
    if (r[K['Seç']] !== true || (r[K['Durum']] !== D_GORSEL && r[K['Durum']] !== D_ISLENIYOR)) continue;
    var ids = String(r[K['Görseller']]).split('\n').filter(String);
    var kay = String(r[K['Kaynaklar']]).split('\n');
    l.push({ id: r[K['Kimlik']], tarih: r[K['Tarih']], bulten: r[K['Bülten']], baslik: r[K['Başlık']],
      ekran: String(r[K['Ekran metni']]).split('|').map(function (s) { return s.trim(); }).filter(String),
      gorseller: ids.map(function (id, j) { return { id: id, kaynak: kay[j] || '' }; }),
      maks_saniye: CONFIG_G.MAKS_SANIYE, marka: CONFIG_G.MARKA });
  }
  return l;
}

function parcaKaydet_(satir, g) {
  var kilit = LockService.getScriptLock(); kilit.waitLock(30000);
  try {
    var v = secimSayfasi_().getRange(satir, 1, 1, BASLIKLAR.length).getValues()[0];
    var klasor = haberKlasoru_(v[K['Tarih']], v[K['Kimlik']], v[K['Başlık']]);
    var hedef = g.alt ? altKlasor_(klasor, g.alt) : klasor;
    var gecici = altKlasor_(klasor, '_parcalar');
    var anahtar = g.ad.replace(/[^\w.-]/g, '_');
    gecici.createFile(Utilities.newBlob(Utilities.base64Decode(g.veri), 'application/octet-stream', anahtar + '.p' + ('000' + g.sira).slice(-4)));
    var parcalar = [], it = gecici.getFiles();
    while (it.hasNext()) { var f = it.next(); if (f.getName().indexOf(anahtar + '.p') === 0) parcalar.push(f); }
    if (parcalar.length < g.toplam) return { ok: true, bekleniyor: g.toplam - parcalar.length };
    parcalar.sort(function (a, b) { return a.getName() < b.getName() ? -1 : 1; });
    var bytes = [];
    parcalar.forEach(function (f) { bytes = bytes.concat(f.getBlob().getBytes()); });
    var eski = hedef.getFilesByName(g.ad); while (eski.hasNext()) eski.next().setTrashed(true);
    var son = hedef.createFile(Utilities.newBlob(bytes, g.mime, g.ad));
    parcalar.forEach(function (f) { f.setTrashed(true); });
    var sh = secimSayfasi_();
    if (/^video\//.test(g.mime)) sh.getRange(satir, K['Video'] + 1).setValue(son.getUrl());
    else if (g.alt === 'dikey') sh.getRange(satir, K['9:16 kareler'] + 1).setValue(hedef.getUrl());
    return { ok: true, id: son.getId(), url: son.getUrl() };
  } finally { kilit.releaseLock(); }
}

/* ============================== YARDIMCI ============================== */

function tablo_() {
  try { var a = SpreadsheetApp.getActive(); if (a) return a; } catch (e) {}
  var p = PropertiesService.getScriptProperties();
  var ids = [p.getProperty('GORSEL_TABLO_ID'), CONFIG_G.GORSEL_TABLO_ID];
  for (var i = 0; i < ids.length; i++) {
    if (!ids[i]) continue;
    try { var ss = SpreadsheetApp.openById(ids[i]); ss.getName(); p.setProperty('GORSEL_TABLO_ID', ids[i]); return ss; } catch (e) {}
  }
  var it = DriveApp.getFilesByName('Görsel Video');
  while (it.hasNext()) { var f = it.next(); if (f.getMimeType() === MimeType.GOOGLE_SHEETS) { p.setProperty('GORSEL_TABLO_ID', f.getId()); return SpreadsheetApp.openById(f.getId()); } }
  var yeni = SpreadsheetApp.create('Görsel Video');
  p.setProperty('GORSEL_TABLO_ID', yeni.getId());
  return yeni;
}

function newsTabloId_() {
  if (CONFIG_G.NEWS_TABLO_ID) return CONFIG_G.NEWS_TABLO_ID;
  var it = DriveApp.getFilesByName(CONFIG_G.NEWS_TABLO_ADI);
  while (it.hasNext()) { var f = it.next(); if (f.getMimeType() === MimeType.GOOGLE_SHEETS) { CONFIG_G.NEWS_TABLO_ID = f.getId(); return f.getId(); } }
  throw new Error('news tablosu bulunamadı; CONFIG_G.NEWS_TABLO_ID doldurun.');
}

function secimSayfasi_() {
  var sh = tablo_().getSheetByName(SAYFA_SECIM);
  if (!sh) { kurulum(); sh = tablo_().getSheetByName(SAYFA_SECIM); }
  return sh;
}
function bugununSecimleri_() {
  var v = secimSayfasi_().getDataRange().getValues(), g = bugun_();
  return v.slice(1).filter(function (r) { return String(r[K['Tarih']]) === g; });
}
function satirBul_(id) {
  var v = secimSayfasi_().getRange(1, K['Kimlik'] + 1, secimSayfasi_().getLastRow(), 1).getValues();
  for (var i = 1; i < v.length; i++) if (String(v[i][0]) === String(id)) return i + 1;
  return 0;
}
function durumYaz_(satir, durum, not) {
  var sh = secimSayfasi_();
  sh.getRange(satir, K['Durum'] + 1).setValue(durum);
  if (not) sh.getRange(satir, K['Not'] + 1).setValue(not);
}
function izinliDosya_(id) {
  if (!id) return false;
  var v = secimSayfasi_().getDataRange().getValues();
  for (var i = 1; i < v.length; i++) if (String(v[i][K['Görseller']]).split('\n').indexOf(id) >= 0) return true;
  return false;
}
function tokenGecerli_(t) {
  var s = PropertiesService.getScriptProperties().getProperty('GORSEL_TOKEN');
  return !!s && t === s;
}
function json_(o) { return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON); }

function kokKlasor_() {
  var p = PropertiesService.getScriptProperties(), id = p.getProperty('KOK_KLASOR_ID');
  if (id) { try { return DriveApp.getFolderById(id); } catch (e) {} }
  var it = DriveApp.getFoldersByName(CONFIG_G.KOK_KLASOR_ADI);
  var k = it.hasNext() ? it.next() : DriveApp.createFolder(CONFIG_G.KOK_KLASOR_ADI);
  p.setProperty('KOK_KLASOR_ID', k.getId());
  return k;
}
function altKlasor_(ust, ad) { var it = ust.getFoldersByName(ad); return it.hasNext() ? it.next() : ust.createFolder(ad); }
function haberKlasoru_(tarih, kimlik, baslik) {
  var gun = altKlasor_(kokKlasor_(), String(tarih));
  var no = String(kimlik).split('-').pop();
  var it = gun.getFolders();
  while (it.hasNext()) { var f = it.next(); if (f.getName().indexOf(no + '_') === 0) return f; }
  return gun.createFolder(no + '_' + norm_(baslik).replace(/[^a-z0-9]+/g, '-').slice(0, 40));
}

function norm_(s) {
  return String(s || '').toLocaleLowerCase('tr').replace(/ı/g, 'i').replace(/ğ/g, 'g').replace(/ü/g, 'u')
    .replace(/ş/g, 's').replace(/ö/g, 'o').replace(/ç/g, 'c').normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim();
}
function alan_(u) { var m = String(u).match(/^https?:\/\/(?:www\.)?([^\/?#:]+)/i); return m ? m[1].toLowerCase() : ''; }
function tamUrl_(u, sayfa) {
  if (/^https?:\/\//i.test(u)) return u;
  var m = sayfa.match(/^(https?:)\/\/([^\/]+)/i);
  if (/^\/\//.test(u)) return m[1] + u;
  if (/^\//.test(u)) return m[1] + '//' + m[2] + u;
  return sayfa.replace(/[^\/]*([?#].*)?$/, '') + u;
}
function bugun_() { return Utilities.formatDate(new Date(), CONFIG_G.TZ, 'yyyyMMdd'); }
function saatEtiketi_() {
  var h = Number(Utilities.formatDate(new Date(), CONFIG_G.TZ, 'H'));
  return h < 12 ? 'Sabah' : h < 17 ? 'Öğle' : 'Akşam';
}
function tekrarKur_(dk, islev) {
  islev = islev || 'gorselTekrar';
  temizleTetikleyici_(islev);
  ScriptApp.newTrigger(islev).timeBased().after(dk * 60 * 1000).create();
}
function temizleTetikleyici_(islev) {
  ScriptApp.getProjectTriggers().forEach(function (t) { if (t.getHandlerFunction() === islev) ScriptApp.deleteTrigger(t); });
}
function log_(islev, mesaj) {
  try {
    var sh = tablo_().getSheetByName(SAYFA_LOG);
    if (sh) sh.appendRow([new Date(), islev, String(mesaj).slice(0, 5000)]);
  } catch (e) {}
  console.log(islev + ': ' + mesaj);
}

/* ============================== KURU TEST ============================== */
// Model çağırmaz, fotoğraf indirmez, hiçbir şey silmez. Log sayfasına yazar.
function gorselKuruTest() {
  var docs = bugununSenaryolari_();
  if (!docs.length) { docs = bugununSenaryolari_(1); log_('kuruTest', 'Bugün senaryo yok, dünküler denendi.'); }
  log_('kuruTest', 'Bugünün senaryoları: ' + docs.length + ' → ' + docs.map(function (d) { return d.ad + ' (' + d.metin.length + ' kr)'; }).join(', '));
  var satirlar = haberSatirlari_();
  var sekmeler = {}; satirlar.forEach(function (s) { sekmeler[s.sekme] = (sekmeler[s.sekme] || 0) + 1; });
  log_('kuruTest', 'news linkli satır: ' + satirlar.length + ' · ' + JSON.stringify(sekmeler));
  var ornek = docs.length ? haberSecYedek_(docs).slice(0, 3) : [];
  ornek.forEach(function (h) {
    var e = linkEsle_(satirlar, h.anahtar, h.baslik);
    log_('kuruTest', '«' + h.baslik + '» anahtar=' + h.anahtar.join(',') + ' → ' + e.length + ' link: ' + e.slice(0, 3).map(function (x) { return x.link; }).join(' '));
  });
  try { tablo_().toast('Kuru test bitti, Log sayfasına bak.', 'Görsel Video', 6); } catch (e) {}
}


/* =================== SENARYO ARŞİVİ (tek metin dosyası) =================== */
// Çöpe atılan Podcast_Cikti/<tarih> klasörlerindeki "(senaryo)" belgelerini çöpten çıkarıp
// arşiv klasörüne taşır; bütün senaryoları tarih + bülten + kategori başlıklı tek .txt dosyada
// birleştirir ve dosyayı spiker_eserler klasöründe tutar. Saatlik tetikleyici yeni senaryoları ekler.
// Hiçbir dosya silinmez.

var SA = {
  DOSYA_ADI: 'Senaryo Arşivi (tüm bültenler).txt',
  SPIKER_KLASORU: 'spiker_eserler',
  KURTARMA_KLASORU: 'Senaryo Belgeleri (çöpten kurtarılan)',
  CIKTI_KLASORU: 'Podcast_Cikti',
  BEKLE_DK: 15,           // son 15 dk içinde değişen belge henüz yazılıyor sayılır
  SURE_MS: 4.5 * 60 * 1000
};

/** Bir kez elle çalıştır: çöptekileri kurtarır, dosyayı kurar, saatlik tetikleyiciyi kurar. */
function senaryoArsiviKur() {
  temizleTetikleyici_('senaryoArsiviGuncelle');
  ScriptApp.newTrigger('senaryoArsiviGuncelle').timeBased().everyHours(1).create();
  senaryoArsiviGuncelle();
}

function senaryoArsiviGuncelle() {
  var basla = Date.now();
  temizleTetikleyici_('senaryoArsiviDevam');
  var kurtarilan = saKurtar_(basla);
  if (SA_YARIM_) {   // çöp bitmeden ekleme yapılmaz (sıra bozulmasın); 1 dk sonra devam
    ScriptApp.newTrigger('senaryoArsiviDevam').timeBased().after(60 * 1000).create();
    log_('arsiv', 'Çöpten kurtarılan senaryo: ' + kurtarilan + ' · çöp taraması sürüyor, 1 dk sonra devam');
    return;
  }
  var dosya = saDosya_();
  var icerik = dosya.getBlob().getDataAsString('UTF-8');
  var belgeler = saBelgeler_().filter(function (b) { return icerik.indexOf('⟦' + b.ad + '⟧') < 0; });
  var eklenen = 0, parcalar = [];
  for (var i = 0; i < belgeler.length; i++) {
    if (Date.now() - basla > SA.SURE_MS) {
      ScriptApp.newTrigger('senaryoArsiviDevam').timeBased().after(60 * 1000).create();
      break;
    }
    var b = belgeler[i], metin;
    try { metin = DocumentApp.openById(b.id).getBody().getText().trim(); } catch (e) { log_('arsiv', b.ad + ': ' + e); continue; }
    if (!metin) continue;
    parcalar.push(saBaslik_(b) + '\n⟦' + b.ad + '⟧\n\n' + metin + '\n\n');
    eklenen++;
  }
  if (parcalar.length) {
    if (!icerik) icerik = 'SINIFIN SESİ · BÜLTEN SENARYOLARI ARŞİVİ\n' +
      'Her bölüm: tarih · bülten · sıra · kategori. Yeni senaryolar saatlik olarak sona eklenir.\n\n';
    dosya.setContent(icerik + parcalar.join(''));
  }
  log_('arsiv', 'Çöpten kurtarılan senaryo: ' + kurtarilan + ' · arşive eklenen: ' + eklenen +
       ' · bekleyen: ' + (belgeler.length - eklenen) + ' · dosya: ' + dosya.getUrl());
}

function senaryoArsiviDevam() { senaryoArsiviGuncelle(); }
var SA_YARIM_ = false;

/** Çöpteki senaryo belgelerini arşiv klasörüne taşır (çöpten çıkarır). */
function saKurtar_(basla) {
  var hedefKok = altKlasor_(saArsivKok_(), SA.KURTARMA_KLASORU), n = 0;
  function tasi(f, tarih) {
    if (f.getMimeType() !== MimeType.GOOGLE_DOCS || !/\(senaryo\)/i.test(f.getName())) return;
    try {
      if (f.isTrashed()) f.setTrashed(false);
      f.moveTo(altKlasor_(hedefKok, tarih || saTarih_(f.getName()) || 'tarihsiz'));
      n++;
    } catch (e) { log_('arsiv', 'Taşınamadı ' + f.getName() + ': ' + e); }
  }
  // Not: Drive aramasında "(senaryo)" ve mimeType süzgeci çöpte sonuç vermiyor; çöpün tamamı gezilir.
  var it = DriveApp.searchFiles('trashed = true');
  while (it.hasNext()) {
    if (basla && Date.now() - basla > 3 * 60 * 1000) { SA_YARIM_ = true; break; }   // kalan bir sonraki turda
    var f = it.next();
    if (/\(senaryo\)/i.test(f.getName())) tasi(f, null);
  }
  return n;
}

/** Arşive girecek bütün senaryo belgeleri, kronolojik sırayla. */
function saBelgeler_() {
  var l = [], gorulen = {}, sinir = Date.now() - SA.BEKLE_DK * 60 * 1000;
  function tara(klasor) {
    var it = klasor.getFilesByType(MimeType.GOOGLE_DOCS);
    while (it.hasNext()) {
      var f = it.next(), ad = f.getName();
      if (!/\(senaryo\)/i.test(ad) || gorulen[ad]) continue;
      if (f.getLastUpdated().getTime() > sinir) continue;   // hâlâ yazılıyor olabilir
      gorulen[ad] = 1;
      l.push({ id: f.getId(), ad: ad, anahtar: saSiraAnahtari_(ad) });
    }
  }
  var kok = saArsivKok_().getFoldersByName(SA.KURTARMA_KLASORU);
  while (kok.hasNext()) { var g = kok.next().getFolders(); while (g.hasNext()) tara(g.next()); }
  var ck = DriveApp.getFoldersByName(SA.CIKTI_KLASORU);
  while (ck.hasNext()) {
    var c = ck.next(); if (c.isTrashed()) continue;
    tara(c);
    var alt = c.getFolders(); while (alt.hasNext()) { var a = alt.next(); if (!a.isTrashed()) tara(a); }
  }
  l.sort(function (a, b) { return a.anahtar < b.anahtar ? -1 : a.anahtar > b.anahtar ? 1 : 0; });
  return l;
}

function saDosya_() {
  var k = DriveApp.getFoldersByName(SA.SPIKER_KLASORU);
  var klasor = k.hasNext() ? k.next() : DriveApp.createFolder(SA.SPIKER_KLASORU);
  var it = klasor.getFilesByName(SA.DOSYA_ADI);
  return it.hasNext() ? it.next() : klasor.createFile(SA.DOSYA_ADI, '', MimeType.PLAIN_TEXT);
}

function saArsivKok_() {
  try { return DriveApp.getFolderById(CONFIG_G.ARSIV_KLASOR_ID); } catch (e) { return kokKlasor_(); }
}

function saTarih_(ad) { var m = String(ad).match(/^(\d{4}-\d{2}-\d{2})/); return m ? m[1] : ''; }

/** "2026-11-27-01-turkiye (senaryo)" → sıralama anahtarı: tarih | bülten sırası | bölüm no */
function saSiraAnahtari_(ad) {
  var p = saParcala_(ad);
  var bulten = p.bulten === 'sabah' ? 1 : p.bulten === 'ogle' ? 2 : p.bulten === 'aksam' ? 3 : 4;
  return p.tarih + '|' + bulten + '|' + ('00' + (p.no || 0)).slice(-3) + '|' + p.kategori;
}

function saParcala_(ad) {
  var govde = String(ad).replace(/\s*\(senaryo\)\s*$/i, '');
  var tarih = saTarih_(govde), kalan = govde.slice(tarih.length).replace(/^-/, '');
  var m = kalan.match(/^(\d+)-(.+)$/);
  if (m) return { tarih: tarih, bulten: 'sabah', no: Number(m[1]), kategori: m[2] };
  var m2 = kalan.match(/^(ogle|öğle|aksam|akşam)-(.+)$/i);
  if (m2) return { tarih: tarih, bulten: /^o/i.test(m2[1]) ? 'ogle' : 'aksam', no: 0, kategori: m2[2] };
  return { tarih: tarih, bulten: 'diger', no: 0, kategori: kalan };
}

function saBaslik_(b) {
  var p = saParcala_(b.ad);
  var adlar = { turkiye: 'Türkiye', iran: 'İran', rusya: 'Rusya', amerika: 'Amerika', ingiltere: 'İngiltere',
    almanya: 'Almanya', kibris: 'Kıbrıs', israil: 'İsrail', cin: 'Çin', diger: 'Diğer ülkeler',
    'bulgaristan-portekiz-kuba': 'Bulgaristan, Portekiz ve Küba', jeopolitik: 'Jeopolitik',
    'ekonomi-politik': 'Ekonomi-politik' };
  var bulten = { sabah: 'Sabah tam bülteni', ogle: 'Öğle Türkiye bülteni', aksam: 'Akşam Türkiye bülteni', diger: 'Bülten' }[p.bulten];
  var kat = adlar[p.kategori] || p.kategori;
  return '════════ ' + p.tarih + ' · ' + bulten + (p.no ? ' · ' + ('0' + p.no).slice(-2) : '') + ' · ' + kat + ' ════════';
}


/* ===================== DENEME VİDEOSU (hook + slogan) ===================== */
// Bugünün (yoksa son) GÖRSEL HAZIR / VİDEO HAZIR satırlarından birini kopyalar,
// hook + slogan ekler, "GÖRSEL HAZIR" yapar ve GitHub'ı tetikler.
// Kimlik: <gün>-90; video Drive'da gorsel/<gün>/90_.../ klasörüne düşer.
function denemeVideo() {
  var sh = secimSayfasi_();
  var v = sh.getDataRange().getValues();
  var kaynak = -1;
  for (var i = v.length - 1; i >= 1; i--) {
    if ((v[i][K['Durum']] === D_GORSEL || v[i][K['Durum']] === D_VIDEO) && String(v[i][K['Görseller']]).trim()) { kaynak = i; break; }
  }
  if (kaynak < 0) { log_('deneme', 'Fotoğraflı satır yok; önce "Fotoğrafları çek" çalışmalı.'); return 'fotoğraflı satır yok'; }
  var r = v[kaynak].slice();
  var ekran = String(r[K['Ekran metni']]).split('|').map(function (s) { return s.trim(); })
    .filter(function (s) { return s && !/^(HOOK|SLOGAN):/i.test(s); });
  var h = { baslik: r[K['Başlık']], ekran: ekran };
  var hs = hookSloganUret_(h);
  ekran.unshift('HOOK: ' + hs.hook);
  ekran.push('SLOGAN: ' + hs.slogan);
  var gun = String(r[K['Tarih']]);
  r[K['Kimlik']] = gun + '-90';
  r[K['Sıra']] = 90;
  r[K['Bülten']] = 'DENEME · ' + r[K['Bülten']];
  r[K['Ekran metni']] = ekran.join(' | ');
  r[K['Durum']] = D_GORSEL; r[K['Video']] = ''; r[K['9:16 kareler']] = ''; r[K['Not']] = 'deneme (kaynak satır ' + (kaynak + 1) + ')';
  // görselleri 90_ klasörüne kopyala (izinliDosya_ klasöre göre denetliyorsa)
  var hedef = haberKlasoru_(gun, r[K['Kimlik']], r[K['Başlık']]);
  var kaynakK = altKlasor_(hedef, 'kaynak');
  var yeniIds = String(r[K['Görseller']]).split('\n').filter(String).map(function (id) {
    try { return DriveApp.getFileById(id).makeCopy(kaynakK).getId(); } catch (e) { return id; }
  });
  r[K['Görseller']] = yeniIds.join('\n');
  var eski = satirBul_(r[K['Kimlik']]);
  var satirNo = eski || sh.getLastRow() + 1;
  sh.getRange(satirNo, 1, 1, BASLIKLAR.length).setValues([r]);
  sh.getRange(satirNo, K['Seç'] + 1).insertCheckboxes().setValue(true);
  SpreadsheetApp.flush();
  log_('deneme', 'Deneme satırı ' + satirNo + ': ' + r[K['Başlık']] + ' · HOOK: ' + hs.hook + ' · SLOGAN: ' + hs.slogan);
  videoTetikle();
  return 'satır ' + satirNo + ' · ' + hedef.getUrl();
}

function hookSloganUret_(h) {
  var cevap = llm_('Kısa dikey haber videoları için metin yazarısın. Yalnız JSON döndürürsün. Bilgi uydurmazsın.',
    ['Haber: ' + h.baslik, 'Ayrıntı: ' + (h.ekran || []).join(' '),
     '"hook": en çok 55 karakter, ilk 3 saniyede izleyeni durduran vurucu cümle ya da soru; yalnız verilen bilgiye dayan.',
     '"slogan": en çok 45 karakter, enerjik, umutlu; emek ve dayanışmanın, insanlığın kazanacağı duygusu.',
     'Biçim: {"hook":"...","slogan":"..."}'].join('\n'));
  try {
    var j = JSON.parse(String(cevap).replace(/^\x60{3}(json)?/i, '').replace(/\x60{3}\s*$/, '').trim());
    if (j.hook && j.slogan) return { hook: String(j.hook).slice(0, 70), slogan: String(j.slogan).slice(0, 60) };
  } catch (e) {}
  return { hook: hookYedek_(h), slogan: 'Birlikte durursak kazanırız.' };
}


/** Teşhis (yalnız okur): Seçim durumları + son Log satırları */
function durumOzeti() {
  var v = secimSayfasi_().getDataRange().getValues(), say = {};
  v.slice(1).forEach(function (r) { var k = r[K['Tarih']] + ' · ' + r[K['Durum']]; say[k] = (say[k] || 0) + 1; });
  console.log('Seçim satırları: ' + (v.length - 1) + ' · ' + JSON.stringify(say));
  v.slice(-4).forEach(function (r) { console.log('SATIR: ' + [r[K['Tarih']], r[K['Bülten']], r[K['Başlık']], r[K['Durum']], r[K['Not']]].join(' | ').slice(0, 300)); });
  var lg = tablo_().getSheetByName(SAYFA_LOG).getDataRange().getValues();
  lg.slice(-15).forEach(function (r) { console.log('LOG: ' + r[0] + ' | ' + r[1] + ' | ' + String(r[2]).slice(0, 250)); });
  var p = PropertiesService.getScriptProperties();
  console.log('DEEPSEEK anahtarı: ' + (llmAnahtari_('DEEPSEEK') ? 'var' : 'YOK') + ' · OPENROUTER: ' + (llmAnahtari_('OPENROUTER') ? 'var' : 'yok') + ' · GITHUB_TOKEN: ' + (p.getProperty('GITHUB_TOKEN') ? 'var' : 'YOK'));
}

/** Bugünün 'GÖRSEL BULUNAMADI' satırlarını SEÇİLDİ yapıp fotoğrafları yeniden çeker. */
function bugunuYenidenDene() {
  var sh = secimSayfasi_(), v = sh.getDataRange().getValues(), g = bugun_(), n = 0;
  for (var i = 1; i < v.length; i++) if (String(v[i][K['Tarih']]) === g && v[i][K['Durum']] === D_GORSEL_YOK) { sh.getRange(i + 1, K['Durum'] + 1).setValue(D_SECILDI); n++; }
  SpreadsheetApp.flush(); log_('yeniden', n + ' satır SEÇİLDİ yapıldı');
  gorselleriCek();
}
