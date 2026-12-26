"""Kilit ekranında duran duyurular (0.25.0, kural 42): sunucudan gelen listenin izinli alanları. Saf; test edilir.

Sunucu her `/ajan/bekle` yanıtında `ayar.duran_duyurular`'ı yeniden hesaplar (durum; komut değil). Liste yalnız
servisin BELLEĞİNDE durur (`durum.json`'a, günlüğe, tanılamaya yazılmaz); her öğe kendi kalan süresiyle kalkar.
Sınırlar sunucudakiyle (`tahta_sunucu.duyuru.DURAN_*`) eşlenir; test karşılaştırır.
"""

from __future__ import annotations

from . import gorsel

EN_COK = 3  # bir tahtada aynı anda en çok duran duyuru (en yenisi önde)
BASLIK_EN_UZUN = 80
METIN_EN_UZUN = 600
KALAN_EN_COK = 31 * 86400  # sunucunun izin verdiği en uzun kalış (30 gün) + pay


def _tamsayi(deger) -> int | None:
    return deger if type(deger) is int else None


def coz(ham) -> list[dict]:
    """Sunucunun gönderdiği listeyi süzer: [{"id", "baslik", "metin", "kalan_sn", "gorseller",
    "gorsel_sn"}], en çok EN_COK öğe, sıra korunur. Görselli öğede (0.29.0) metin boş olabilir.

    Liste olmayan değer (None dahil) boş liste verir. Kimliği, metni ya da kalan süresi geçersiz öğe atlanır; aynı
    kimlik ikinci kez gelirse atlanır. Başlık ve metin sınırda kesilir (biçim işaretleri kesikte düz görünebilir).
    """
    if not isinstance(ham, list):
        return []
    sonuc: list[dict] = []
    gorulen: set[int] = set()
    for oge in ham:
        if not isinstance(oge, dict):
            continue
        kimlik, kalan = _tamsayi(oge.get("id")), _tamsayi(oge.get("kalan_sn"))
        metin, baslik = oge.get("metin"), oge.get("baslik", "")
        if kimlik is None or kimlik <= 0 or kimlik in gorulen or kalan is None or kalan <= 0:
            continue
        gorseller = gorsel.coz(oge.get("gorseller"))
        if not isinstance(metin, str) or not (metin.strip() or gorseller) or not isinstance(baslik, str):
            continue
        gorulen.add(kimlik)
        sonuc.append({
            "id": kimlik,
            "baslik": baslik.strip()[:BASLIK_EN_UZUN],
            "metin": metin[:METIN_EN_UZUN],
            "kalan_sn": min(kalan, KALAN_EN_COK),
            "gorseller": gorseller,
            "gorsel_sn": gorsel.donus_coz(oge.get("gorsel_sn")),
        })  # fmt: skip
        if len(sonuc) >= EN_COK:
            break
    return sonuc
