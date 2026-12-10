"""Kilit ekranı sayaçları (0.26.0, kural 43): sunucudan gelen durumun süzgeci ve ortak metinler. Saf; servis ve ekran
kullanır. Sunucudaki sınırlarla (`tahta_sunucu.sayac`) testle eşlenir.

- `gun_coz`: `ayar.sayaclar` → {"liste": [{"id","ad","gun"}], "gecerli_sn"}; bozuk öğe atılır, en çok GUN_EN_COK.
- `deneme_coz`: `ayar.deneme` → None ya da {"id","ad","kalan_sn","toplam_sn","bitis_saati"}.
- Tahtada başlatılan süre sayacının sınırları (TAHTA_SURE_DK) ve hazır süreleri.
"""

from __future__ import annotations

import re

AD_EN_UZUN = 40
GUN_EN_COK = 3
GUN_EN_BUYUK = 3 * 366 + 1
DENEME_SURE_DK = (1, 300)
TAHTA_SURE_DK = (10, 180)  # 5 dakikanın katı (tasarım §6.2)
TAHTA_HAZIR_DK = (10, 20, 30, 40, 60, 90)
DOLDU_SN = 120  # "Süre doldu" bu kadar görünür
SON_UYARI_SN = 600  # son 10 dakikada sayaç vurgu renginde
GECERLI_EN_COK = 86400 + 3600
_SAAT = re.compile(r"\d{2}:\d{2}")
_TC = re.compile(r"\d{11}")


def _ad(deger) -> str | None:
    if not isinstance(deger, str):
        return None
    ad = " ".join(deger.split())[:AD_EN_UZUN]
    if not ad or _TC.search(ad):
        return None
    return ad


def _tamsayi(deger) -> int | None:
    if isinstance(deger, bool) or not isinstance(deger, (int, float)):
        return None
    return int(deger)


def gun_coz(ham) -> dict:
    liste = []
    gecerli = 0
    if isinstance(ham, dict):
        gecerli = max(0, min(GECERLI_EN_COK, _tamsayi(ham.get("gecerli_sn")) or 0))
        for oge in ham.get("liste") or [] if isinstance(ham.get("liste"), list) else []:
            if not isinstance(oge, dict):
                continue
            kimlik, ad, gun = _tamsayi(oge.get("id")), _ad(oge.get("ad")), _tamsayi(oge.get("gun"))
            if kimlik is None or ad is None or gun is None or not 0 <= gun <= GUN_EN_BUYUK:
                continue
            liste.append({"id": kimlik, "ad": ad, "gun": gun})
            if len(liste) >= GUN_EN_COK:
                break
    return {"liste": liste if gecerli else [], "gecerli_sn": gecerli}


def deneme_coz(ham) -> dict | None:
    if not isinstance(ham, dict):
        return None
    kimlik, ad = _tamsayi(ham.get("id")), _ad(ham.get("ad"))
    kalan, toplam = _tamsayi(ham.get("kalan_sn")), _tamsayi(ham.get("toplam_sn"))
    saat = ham.get("bitis_saati")
    if kimlik is None or ad is None or kalan is None or toplam is None:
        return None
    if not 0 < kalan <= toplam <= DENEME_SURE_DK[1] * 60 or toplam < DENEME_SURE_DK[0] * 60:
        return None
    return {"id": kimlik, "ad": ad, "kalan_sn": kalan, "toplam_sn": toplam,
            "bitis_saati": saat if isinstance(saat, str) and _SAAT.fullmatch(saat) else ""}  # fmt: skip


def tahta_suresi(dk) -> int | None:
    """Tahtada başlatılan sayacın süresi (dakika) geçerliyse saniye, değilse None."""
    deger = _tamsayi(dk)
    if deger is None or not TAHTA_SURE_DK[0] <= deger <= TAHTA_SURE_DK[1] or deger % 5:
        return None
    return deger * 60


def kalan_metni(sn: int) -> str:
    """"1:24:35" ya da "24:35"."""
    sn = max(0, int(sn))
    saat, kalan = divmod(sn, 3600)
    dk, s = divmod(kalan, 60)
    return f"{saat}:{dk:02d}:{s:02d}" if saat else f"{dk:02d}:{s:02d}"


def gun_metni(gun: int) -> str:
    return "bugün" if gun == 0 else f"{gun} gün"
