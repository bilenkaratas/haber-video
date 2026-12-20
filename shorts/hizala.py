"""Podcast sesi ↔ senaryo replikleri hizalaması (20.12.2026, D89).

Gemini TTS bir bölümü tek seferde seslendirdiği için hangi repliğin hangi saniyede başladığı bilinmiyor.
Burada hiçbir API çağrılmadan bulunur:
  1. Ses duraklamalardan konuşma parçalarına bölünür (enerji < 0,004, ≥0,12 sn).
  2. Her parçanın konuşmacısı Resemblyzer gömmeleriyle (paketle gelen model) 2 kümeye ayrılır.
  3. Parçalar sırayla repliklere dağıtılır (dinamik programlama). Maliyet: yanlış konuşmacıya düşen süre
     + repliğin karakter sayısından beklenen süreden sapma. Replik sınırı yalnız duraklamaya düşer.
Senaryoda sunucular her replikte sırayla konuşur (Deniz, Mert, …); hizalama buna dayanır.
"""
import numpy as np


def _parcalar(y, sr, hop=160, esik=0.004, en_az=0.12):
    import librosa
    rms = librosa.feature.rms(y=y, frame_length=400, hop_length=hop)[0]
    t = np.arange(len(rms)) * hop / sr
    q = rms < esik
    reg, i = [], 0
    while i < len(q):
        if q[i]:
            j = i
            while j < len(q) and q[j]:
                j += 1
            if (j - i) * hop / sr >= en_az:
                reg.append((t[i], t[min(j, len(t) - 1)]))
            i = j
        else:
            i += 1
    parca, bas = [], 0.0
    for a, b in reg:
        if a - bas > 0.25:
            parca.append((bas, a))
        bas = b
    if t[-1] - bas > 0.25:
        parca.append((bas, t[-1]))
    return parca, float(t[-1])


def _konusmaci(y, sr, parca, ilk_deniz):
    import torch
    from sklearn.cluster import KMeans
    _tl = torch.load
    torch.load = lambda *a, **k: _tl(*a, **dict(k, weights_only=False))   # Resemblyzer'ın kendi ağırlık dosyası
    try:
        from resemblyzer import VoiceEncoder
        enc = VoiceEncoder("cpu", verbose=False)
    finally:
        torch.load = _tl
    E = np.array([enc.embed_utterance(y[int(a * sr):int(b * sr)]) for a, b in parca])
    km = KMeans(2, n_init=20, random_state=0).fit(E)
    c = km.cluster_centers_ / np.linalg.norm(km.cluster_centers_, axis=1, keepdims=True)
    sim = E @ c.T
    dz = int(km.labels_[0]) if ilk_deniz else 1 - int(km.labels_[0])
    return 1 / (1 + np.exp(-(sim[:, dz] - sim[:, 1 - dz]) * 25))      # parçanın Deniz olma olasılığı


def hizala(mp3, replikler, sunucu_a="Deniz"):
    """replikler: [{"sp": ad, "metin": ...}] → (zaman [[bas, son]], toplam, uyum [Deniz-benzerliği])"""
    import librosa
    y, sr = librosa.load(mp3, sr=16000)
    parca, toplam = _parcalar(y, sr)
    pD = _konusmaci(y, sr, parca, replikler[0]["sp"].startswith(sunucu_a))
    L = np.array([b - a for a, b in parca])
    n, K = len(parca), len(replikler)
    cs = np.r_[0, np.cumsum(L)]
    cD = np.r_[0, np.cumsum(L * pD)]
    hiz = cs[-1] / sum(len(r["metin"]) for r in replikler)
    INF = 1e18
    dp = np.full((K + 1, n + 1), INF)
    yol = np.zeros((K + 1, n + 1), int)
    dp[0, 0] = 0
    for k in range(1, K + 1):
        beklenen = len(replikler[k - 1]["metin"]) * hiz
        deniz = replikler[k - 1]["sp"].startswith(sunucu_a)
        for j in range(k, n + 1):
            best, bi = INF, -1
            for i in range(k - 1, j):
                if dp[k - 1, i] >= INF:
                    continue
                sure = cs[j] - cs[i]
                if sure > beklenen * 2.2 + 3:
                    continue
                ters = (sure - (cD[j] - cD[i])) if deniz else (cD[j] - cD[i])
                c = dp[k - 1, i] + ((sure - beklenen) / (0.18 * beklenen + 1.0)) ** 2 + 6.0 * ters
                if c < best:
                    best, bi = c, i
            dp[k, j], yol[k, j] = best, bi
    sinir, j = [], n
    for k in range(K, 0, -1):
        i = yol[k, j]
        sinir.append((i, j))
        j = i
    sinir.reverse()
    zaman = [[round(parca[i][0], 2), round(parca[j - 1][1], 2)] for i, j in sinir]
    uyum = [round(float((cD[j] - cD[i]) / max(1e-6, cs[j] - cs[i])), 2) for i, j in sinir]
    return zaman, toplam, uyum
