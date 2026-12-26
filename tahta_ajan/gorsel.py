"""Duyuru görselleri (0.29.0, kural 45): izinli alanlar, diskteki küçük depo ve gösterim sırası. Saf + dosya.

Servis görselleri kendi durum dizininde (`<durum>/gorsel/<sha256>`, 0600) tutar: yalnız süren duyuruların görselleri
durur, listeden düşenin dosyası silinir. `durum.json`'a, günlüğe ve tanılamaya görsel ya da özeti yazılmaz. Ekran
yardımcısı dosyayı okuyamaz; servis yerel soketten teker teker yollar. Sınırlar sunucuyla eşlenir (test karşılaştırır).
"""

from __future__ import annotations

import hashlib
import re

from . import ayar

EN_COK = 10
BOYUT_EN_COK = 1024 * 1024
TOPLAM_EN_COK = 60 * 1024 * 1024  # tahtanın diskinde en çok
DONUS_SN = (5, 10, 20, 30)
DONUS_VARSAYILAN = 10
_OZET = re.compile(r"[0-9a-f]{64}")


def ozet_mi(deger) -> bool:
    return isinstance(deger, str) and _OZET.fullmatch(deger) is not None


def coz(ham) -> list[str]:
    """Sunucudan gelen özet listesi: biçimsiz ve yinelenen değer atılır, en çok EN_COK."""
    if not isinstance(ham, list):
        return []
    return list(dict.fromkeys(o for o in ham if ozet_mi(o)))[:EN_COK]


def donus_coz(ham) -> int:
    return ham if type(ham) is int and ham in DONUS_SN else DONUS_VARSAYILAN


def gecerli(veri, sha: str) -> bool:
    """PNG ya da JPEG, sınır içinde ve özeti tutuyor mu?"""
    if not isinstance(veri, (bytes, bytearray)) or not 0 < len(veri) <= BOYUT_EN_COK:
        return False
    if veri[:8] != b"\x89PNG\r\n\x1a\n" and veri[:3] != b"\xff\xd8\xff":
        return False
    return hashlib.sha256(veri).hexdigest() == sha


# ---- tahtadaki depo --------------------------------------------------------------------------------------------------
def dizin():
    return ayar.durum_dizini() / "gorsel"


def mevcut() -> set[str]:
    """Diskteki görsellerin özetleri (içerik `oku`'da denetlenir)."""
    try:
        return {y.name for y in dizin().iterdir() if ozet_mi(y.name)}
    except OSError:
        return set()


def toplam() -> int:
    try:
        return sum(y.stat().st_size for y in dizin().iterdir())
    except OSError:
        return 0


def yaz(sha: str, veri: bytes) -> None:
    ayar.atomik_yaz(dizin() / sha, veri, dizin() / "gorsel.yeni", gizli=True)


def oku(sha: str) -> bytes | None:
    """Görselin baytları; dosya yoksa ya da bozulduysa None (bozuk dosya silinir ki yeniden insin)."""
    if not ozet_mi(sha):
        return None
    try:
        veri = (dizin() / sha).read_bytes()
    except OSError:
        return None
    if gecerli(veri, sha):
        return veri
    sil({sha})
    return None


def sil(ozetler) -> None:
    for sha in ozetler:
        try:
            (dizin() / sha).unlink()
        except OSError:
            pass


# ---- gösterim sırası (ekran yardımcısı) ----------------------------------------------------------------------------------
def slaytlar(duyuru, bozuk=()) -> list[str | None]:
    """Duyurunun sırayla gösterilecek sayfaları: metin varsa None (yazı sayfası), ardından inmiş ve bozuk olmayan
    görseller. Görsel yoksa boş liste (duyuru eskisi gibi yalnız yazıyla çizilir)."""
    if not isinstance(duyuru, dict):
        return []
    gorseller = [g for g in coz(duyuru.get("gorseller")) if g not in bozuk]
    if not gorseller:
        return []
    metin = duyuru.get("metin")
    return ([None] if isinstance(metin, str) and metin.strip() else []) + gorseller


class Sira:
    """Bir duyurunun dönen sayfası. Yeni duyuruda baştan başlar; liste uzarsa (görsel indikçe) yerini korur."""

    def __init__(self):
        self.anahtar = None
        self.sira = 0
        self.degisme = 0.0

    def ayarla(self, anahtar, simdi: float) -> None:
        if anahtar != self.anahtar:
            self.anahtar, self.sira, self.degisme = anahtar, 0, simdi

    def simdiki(self, sayi: int) -> int:
        self.sira = min(self.sira, max(0, sayi - 1))
        return self.sira

    def gec(self, fark: int, sayi: int, simdi: float) -> None:
        """Elle Önceki/Sonraki: başa ve sona sarar; süre yeniden başlar."""
        if sayi:
            self.sira, self.degisme = (self.simdiki(sayi) + fark) % sayi, simdi

    def ilerlet(self, sayi: int, sn: int, simdi: float) -> bool:
        """Süre dolduysa sonraki sayfaya geçer; geçtiyse True."""
        if sayi < 2 or simdi - self.degisme < sn:
            return False
        self.gec(1, sayi, simdi)
        return True
