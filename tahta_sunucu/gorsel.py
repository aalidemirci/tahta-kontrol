"""Duyuru görselleri (0.29.0, kural 45): denetim, üst veri temizliği, saklama, yetki ve silme. FastAPI'siz.

Yalnız PNG ve JPEG kabul edilir; tür sihirli bayttan, ölçü dosya başlığından okunur (Pillow yok). Kullanıcının dosya
adı hiçbir yere yazılmaz: dosya `veri_dizini/gorseller/<sha256>` adıyla durur, aynı görsel bir kez saklanır. Saklanan
dosya yüklenenin kendisi değildir: fotoğrafın konum, cihaz ve açıklama bölümleri atılır (`temizle`).

Görsel duyurunun ekidir: `duyuru_gorsel` / `plan_gorsel` yalnız sıra ve özet tutar. Sınırlar ajanla
(`tahta_ajan.gorsel`) eşlenir; test karşılaştırır.
"""

from __future__ import annotations

import hashlib
import os
import re
import struct
import zlib
from pathlib import Path

from . import ayar, marka

YETENEK = "duyuru_gorsel"
EN_COK = 10  # bir duyurudaki en çok görsel
BOYUT_EN_COK = 1024 * 1024
KENAR = (64, 4096)
DONUS_SN = (5, 10, 20, 30)
DONUS_VARSAYILAN = 10
SAKLAMA_SN = 30 * 86400  # son yayının bitişinden sonra
SAHIPSIZ_SN = 86400  # yüklenip hiçbir duyuruya eklenmeyen görsel
TURLER = marka.TURLER

ILETI_TUR = "Görsel PNG ya da JPEG olmalı. Sunum ya da PDF'i resim olarak kaydedip yükleyin."
ILETI_BOYUT = "Görsel en çok 1 MB olabilir."
ILETI_KENAR = f"Görselin kenarları {KENAR[0]}–{KENAR[1]} piksel olmalı."
ILETI_BOZUK = "Görsel dosyası okunamadı."
ILETI_COK = f"Görsel sayısı en çok {EN_COK} olabilir."
ILETI_YOK = "Görsellerden biri sunucuda bulunamadı; yeniden yükleyin."

_OZET = re.compile(r"[0-9a-f]{64}")
# Görüntüyü çizmek için gereken PNG bölümleri; metin, tarih, konum (eXIf) ve hareketli görüntü bölümleri atılır.
_PNG_KALAN = {b"IHDR", b"PLTE", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"IDAT", b"IEND"}


def ozet_mi(deger) -> bool:
    return isinstance(deger, str) and _OZET.fullmatch(deger) is not None


def _png_temizle(veri: bytes) -> bytes:
    sonuc = bytearray(marka.PNG_IMZA)
    s, idat = len(marka.PNG_IMZA), False
    while s + 12 <= len(veri):
        uzunluk, tur = struct.unpack(">I4s", veri[s : s + 8])
        son = s + 12 + uzunluk
        if son > len(veri) or zlib.crc32(veri[s + 4 : son - 4]) != struct.unpack(">I", veri[son - 4 : son])[0]:
            break
        if tur in _PNG_KALAN:
            sonuc += veri[s:son]
        idat = idat or tur == b"IDAT"
        if tur == b"IEND" and idat:
            return bytes(sonuc)  # sonrasındaki eklenti baytlar atılır
        s = son
    raise ValueError(ILETI_BOZUK)


def _jpeg_temizle(veri: bytes) -> bytes:
    """Uygulama (APP1–APP15) ve açıklama bölümlerini atar; JFIF (APP0) ve Adobe renk bilgisi (APP14) kalır."""
    sonuc = bytearray(b"\xff\xd8")
    s, tarama = 2, False
    while s + 2 <= len(veri):
        if veri[s] != 0xFF:
            break
        isaret = veri[s + 1]
        if isaret == 0xFF:  # dolgu baytı
            s += 1
            continue
        if isaret == 0xD9 and tarama:
            return bytes(sonuc + b"\xff\xd9")  # sonrasındaki eklenti (hareketli fotoğraf vb.) atılır
        if s + 4 > len(veri):
            break
        son = s + 2 + struct.unpack(">H", veri[s + 2 : s + 4])[0]
        if son > len(veri) or son < s + 4:
            break
        if not (0xE1 <= isaret <= 0xEF and isaret != 0xEE) and isaret != 0xFE:
            sonuc += veri[s:son]
        s = son
        if isaret == 0xDA:  # sıkıştırılmış veri: 00 ve RSTn dışındaki ilk işaretçiye kadar aynen
            tarama = True
            bas = s
            while True:
                s = veri.find(b"\xff", s)
                if s < 0 or s + 1 >= len(veri):
                    raise ValueError(ILETI_BOZUK)
                if veri[s + 1] == 0 or 0xD0 <= veri[s + 1] <= 0xD7:
                    s += 2
                    continue
                break
            sonuc += veri[bas:s]
    raise ValueError(ILETI_BOZUK)


def hazirla(veri: bytes) -> tuple[bytes, str, int, int]:
    """(saklanacak baytlar, tür, en, boy); geçersizse kullanıcıya gösterilecek iletiyle ValueError."""
    if len(veri) > BOYUT_EN_COK:
        raise ValueError(ILETI_BOYUT)
    if veri.startswith(marka.PNG_IMZA):
        if len(veri) < 24 or veri[12:16] != b"IHDR":
            raise ValueError(ILETI_BOZUK)
        tur, (en, boy) = "png", struct.unpack(">II", veri[16:24])
    elif veri.startswith(b"\xff\xd8\xff"):
        try:
            tur, (en, boy) = "jpeg", marka.jpeg_olcu(veri)
        except ValueError:
            raise ValueError(ILETI_BOZUK) from None
    else:
        raise ValueError(ILETI_TUR)
    if not (KENAR[0] <= en <= KENAR[1] and KENAR[0] <= boy <= KENAR[1]):
        raise ValueError(ILETI_KENAR)
    return (_png_temizle if tur == "png" else _jpeg_temizle)(veri), tur, en, boy


# ---- saklama --------------------------------------------------------------------------------------------------------
def dizin() -> Path:
    return ayar.veri_dizini() / "gorseller"


def ekle(b, veri: bytes, simdi: int) -> dict:
    """Görseli denetler, temizler, saklar; {"sha256", "en", "boy"}. Satır dosyadan ÖNCE yazılır: veritabanının yazma
    kilidi alınır ve aynı anda çalışan `temizlik` yeni dosyayı silemez."""
    temiz, tur, en, boy = hazirla(veri)
    sha = hashlib.sha256(temiz).hexdigest()
    b.execute(
        "INSERT INTO gorsel (sha256, tur, en, boy, boyut, olusturma) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (sha256) DO UPDATE SET olusturma = excluded.olusturma",
        (sha, tur, en, boy, len(temiz), simdi),
    )
    dizin().mkdir(parents=True, exist_ok=True)
    gecici = dizin() / f"{sha}.yeni"
    with open(gecici, "wb") as dosya:
        dosya.write(temiz)
        dosya.flush()
        os.fsync(dosya.fileno())
    os.replace(gecici, dizin() / sha)
    return {"sha256": sha, "en": en, "boy": boy}


def oku(b, sha: str) -> tuple[bytes, str] | None:
    """(baytlar, tür); satır ya da dosya yoksa (yedekten dönülmüş kurulum) ya da özet tutmuyorsa None."""
    satir = b.execute("SELECT tur FROM gorsel WHERE sha256 = ?", (sha,)).fetchone() if ozet_mi(sha) else None
    if not satir:
        return None
    try:
        veri = (dizin() / sha).read_bytes()
    except OSError:
        return None
    return (veri, satir["tur"]) if hashlib.sha256(veri).hexdigest() == sha else None


def var_olanlar(b, ozetler) -> list[str]:
    """Hem satırı hem dosyası duran görseller; sıra korunur, yinelenen ve biçimsiz değer atılır."""
    sonuc = []
    for sha in dict.fromkeys(o for o in ozetler if ozet_mi(o)):
        if b.execute("SELECT 1 FROM gorsel WHERE sha256 = ?", (sha,)).fetchone() and (dizin() / sha).is_file():
            sonuc.append(sha)
    return sonuc


# ---- duyuru ve plan bağları -------------------------------------------------------------------------------------------
_BAGLAR = {"duyuru": ("duyuru_gorsel", "duyuru_id"), "plan": ("plan_gorsel", "plan_id")}


def bagla(b, tur: str, kimlik: int, ozetler) -> None:
    """Duyurunun ya da planın görsel listesini verilen sırayla yazar (öncekinin yerine)."""
    tablo, sutun = _BAGLAR[tur]
    b.execute(f"DELETE FROM {tablo} WHERE {sutun} = ?", (kimlik,))
    b.executemany(
        f"INSERT INTO {tablo} ({sutun}, sira, sha256) VALUES (?, ?, ?)",
        [(kimlik, i, sha) for i, sha in enumerate(list(ozetler)[:EN_COK])],
    )


def listesi(b, tur: str, kimlik: int) -> list[str]:
    """Bağlı görsellerin özetleri, sırayla (silinmiş görsel de listededir; kullanmadan önce `var_olanlar`)."""
    tablo, sutun = _BAGLAR[tur]
    return [s["sha256"] for s in b.execute(f"SELECT sha256 FROM {tablo} WHERE {sutun} = ? ORDER BY sira", (kimlik,))]


def sayilari(b, tur: str, kimlikler) -> dict[int, int]:
    tablo, sutun = _BAGLAR[tur]
    idler = [int(i) for i in kimlikler]
    if not idler:
        return {}
    isaret = ",".join("?" * len(idler))
    return {
        s["kimlik"]: s["sayi"]
        for s in b.execute(
            f"SELECT {sutun} AS kimlik, COUNT(*) AS sayi FROM {tablo} WHERE {sutun} IN ({isaret}) GROUP BY {sutun}", idler
        )
    }


def tahta_gorebilir(b, tahta_id: int, sha: str, simdi: int) -> bool:
    """Tahta yalnız kendisine giden ve süren yayının görselini alır."""
    return b.execute(
        "SELECT 1 FROM duyuru_gorsel g JOIN duyuru d ON d.id = g.duyuru_id "
        "JOIN duyuru_tahta t ON t.duyuru_id = d.id AND t.tahta_id = ? "
        "WHERE g.sha256 = ? AND d.durum = 'gonderildi' AND d.bitis > ? LIMIT 1",
        (tahta_id, sha, simdi),
    ).fetchone() is not None


def temizlik(b, simdi: int) -> int:
    """Artık gerekmeyen görselleri siler; silinen satır sayısı.

    Kalan: etkin ya da duraklatılmış planın görseli, süren ya da biteli 30 gün olmamış yayının görseli, son bir günde
    yüklenen (form hâlâ açık olabilir). DELETE önce çalışır (yazma kilidi), dosyalar aynı işlem içinde silinir; satırı
    olmayan dosya da süpürülür."""
    sayi = b.execute(
        "DELETE FROM gorsel WHERE olusturma < ? "
        "AND sha256 NOT IN (SELECT g.sha256 FROM plan_gorsel g JOIN duyuru_plani p ON p.id = g.plan_id "
        "                   WHERE p.durum IN ('etkin', 'duraklatildi')) "
        "AND sha256 NOT IN (SELECT g.sha256 FROM duyuru_gorsel g JOIN duyuru d ON d.id = g.duyuru_id WHERE d.bitis > ?)",
        (simdi - SAHIPSIZ_SN, simdi - SAKLAMA_SN),
    ).rowcount
    kalan = {s["sha256"] for s in b.execute("SELECT sha256 FROM gorsel")}
    try:
        dosyalar = list(dizin().iterdir())
    except OSError:
        dosyalar = []
    for dosya in dosyalar:
        if dosya.name not in kalan:
            try:
                dosya.unlink()
            except OSError:
                pass  # sonraki turda yeniden denenir
    return sayi
