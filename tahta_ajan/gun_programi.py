"""Ekrana giden günlük programın izinli alanları; yalnız standart kitaplık.

0.24.0 (kullanıcı isteği 04.12.2026): dersin öğretmeni (`ogretmen`, en çok OGRETMEN_EN_UZUN karakter) de izinli
alandır; sunucu onu yalnız ayar açıkken ve `gun_programi_ogretmen` yeteneğini bildiren ajana gönderir. Başka hiçbir
alan (öğrenci, öğretmen listesi, kod, kimlik…) geçmez. Program yalnız servis belleğindedir; diske yazılmaz.

`saat_sn` (sunucunun yerel saatinin gece yarısından beri saniyesi) programın PARÇASI DEĞİLDİR: `coz` onu atar
(her yanıtta değişir; program "değişti" sayılmasın). Servis onu `saat_farki` ile tahtanın saatine göre farka çevirir.

`eksik` (0.24.0): sunucu listeyi SATIR_EN_COK'ta kestiyse ya da devresi belirsiz bir şubenin satırlarını atladıysa
`true` gönderir; yalnız değeri tam `True` ise geçer (yoksa alan hiç olmaz). Ekran eksik programda "Bugünün dersleri
bitti." demez. Sınırlar sunucu (`kilit_program`) ve ekranla (`ekran.KILIT_PROGRAM_*`) aynıdır; test karşılaştırır.
"""

from __future__ import annotations

import re
from datetime import date

SAAT = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
SATIR_EN_COK = 24  # sunucudaki kilit_program.EN_COK_SATIR ve ekran.KILIT_PROGRAM_SATIR_SINIRI ile aynı (test karşılaştırır)
DERS_NO_EN_COK = 20
SUBE_EN_UZUN = 16
DERS_ADI_EN_UZUN = 80  # sunucudaki kilit_program.DERS_ADI_EN_UZUN ile aynı
ILETI_EN_UZUN = 160
OGRETMEN_EN_UZUN = 60  # sunucudaki kilit_program.OGRETMEN_EN_UZUN ile aynı (test karşılaştırır)
_ON_BIR_HANE = re.compile(r"(?<!\d)\d{11}(?!\d)")  # T.C. kimlik numarasına benzeyen değer belleğe de alınmaz

GUN_SN = 86400
SAAT_OLU_BOLGE_SN = 90  # bundan küçük fark 0 sayılır (ağ gecikmesi, saniye yuvarlaması)
SAAT_OYNAMA_SN = 30  # saklanan farktan bundan az oynayan yeni ölçüm farkı değiştirmez


def coz(deger) -> dict | None:
    if not isinstance(deger, dict):
        return None
    try:
        tarih = date.fromisoformat(str(deger.get("tarih", ""))).isoformat()
    except ValueError:
        return None
    dersler = []
    for d in (deger.get("dersler") if isinstance(deger.get("dersler"), list) else [])[:SATIR_EN_COK]:
        if not isinstance(d, dict):
            continue
        no = d.get("ders_no")
        if isinstance(no, bool) or not isinstance(no, int) or not 1 <= no <= DERS_NO_EN_COK:
            continue
        bas, bit = d.get("baslangic"), d.get("bitis")
        if not isinstance(bas, str) or not isinstance(bit, str) or not SAAT.fullmatch(bas) or not SAAT.fullmatch(bit) or bit <= bas:
            continue
        ders = {"ders_no": no, "baslangic": bas, "bitis": bit,
                "sube": temizle(d.get("sube"), SUBE_EN_UZUN), "ders_adi": temizle(d.get("ders_adi"), DERS_ADI_EN_UZUN)}
        ogretmen = ogretmen_coz(d.get("ogretmen"))
        if ogretmen:  # alan yalnız doluysa vardır (eski sunucu: hiç yok)
            ders["ogretmen"] = ogretmen
        dersler.append(ders)
    sonuc = {"tarih": tarih, "dersler": dersler, "ileti": temizle(deger.get("ileti"), ILETI_EN_UZUN)}
    if deger.get("eksik") is True:  # yalnız tam True; 1, "true", [] … geçmez. Yokken alan hiç olmaz (eski sunucu).
        sonuc["eksik"] = True
    return sonuc


def ogretmen_coz(deger) -> str:
    """Dersin öğretmeni: sadeleştirilmiş, en çok OGRETMEN_EN_UZUN karakter; kabul edilmezse "".

    11 hane denetimi KESMEDEN ÖNCE, ham (sadeleştirilmiş) metne yapılır: sınıra denk gelen 11 haneli sayı kesilince
    10 haneye inip süzgeçten geçmesin. Kesmeden sonra bir kez daha bakılır (12+ haneli dizi kesilince 11 haneye
    inebilir). Eşleşirse alan hiç eklenmez; uzun ad atılmaz, kesilir.
    """
    if not isinstance(deger, str):
        return ""
    sade = " ".join(deger.split())
    if not sade or _ON_BIR_HANE.search(sade):
        return ""
    kesik = sade[:OGRETMEN_EN_UZUN]
    return "" if _ON_BIR_HANE.search(kesik) else kesik


def temizle(deger, sinir: int) -> str:
    return " ".join(deger.split())[:sinir] if isinstance(deger, str) else ""


def saat_sn_coz(deger) -> int | None:
    """Sunucunun `saat_sn` alanı: 0..86399 tam sayı; yoksa (eski sunucu) ya da bozuksa None."""
    if isinstance(deger, bool) or not isinstance(deger, int) or not 0 <= deger < GUN_SN:
        return None
    return deger


def _sar(fark: int) -> int:
    """Gün sarması: farkı −43200..43199 aralığına getirir (23:59 ile 00:01 arası 120 sn'dir, 86280 değil)."""
    return (fark + GUN_SN // 2) % GUN_SN - GUN_SN // 2


def saat_farki(sunucu_sn: int | None, yerel_sn: int, onceki: int | None = None) -> int:
    """Tahtanın yerel saatine eklenecek düzeltme (sn): sunucunun saati − tahtanın saati, gün sarmasıyla.

    Tahtanın saati ya da saat dilimi yanlışsa "şimdiki ders" bununla doğru hesaplanır. `sunucu_sn` yoksa (eski
    sunucu) 0. |fark| < SAAT_OLU_BOLGE_SN ise 0 sayılır. `onceki` (saklanan fark) verilmişse ve yeni ölçüm ondan
    SAAT_OYNAMA_SN'den az oynuyorsa `onceki` korunur: her yanıtta birkaç saniyelik oynama durum yayını tetiklemez.
    """
    if sunucu_sn is None:
        return 0
    ham = _sar(int(sunucu_sn) - int(yerel_sn))
    if onceki is not None and abs(_sar(ham - onceki)) < SAAT_OYNAMA_SN:
        return onceki
    return 0 if abs(ham) < SAAT_OLU_BOLGE_SN else ham
