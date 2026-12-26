"""Duyuru videosu (0.29.0, kural 46): denetim, üst veri temizliği, saklama, tahtaya dağıtım listesi ve sonuç sayımı.
FastAPI'siz.

Video duyurunun ekidir (kural 11); bir duyuruda en çok bir video vardır ve görselle birlikte kullanılmaz. Yalnız H.264
görüntülü MP4 kabul edilir; yapı dosyanın kendi kutularından okunur, dönüştürme yapılmaz (ffmpeg yok). Dosya
`veri_dizini/videolar/<sha256>` adıyla durur, kullanıcının dosya adı hiçbir yere yazılmaz. Konum, cihaz ve başlık
bilgisi taşıyan kutular yerinde sıfırlanır (boyları değişmez, görüntü verisinin yeri kaymaz).
"""

from __future__ import annotations

import hashlib
import os
import shutil
import struct
import tempfile
from pathlib import Path

from tahta_ajan import video as ajan_video

from . import ayar, zamanlama
from . import hedef as hedef_mod
from .gorsel import ozet_mi

YETENEK = "duyuru_video"
LISTE_YETENEGI = "video_liste"  # 0.30.0 (kural 47): yüzer düğmeden başlatılan video
LISTE_EN_COK = 6  # bir tahtanın menüsünde en çok video (en yenisi önde); ajanla eşlenir
BOYUT_EN_COK = 200 * 1024 * 1024
SURE_EN_COK = 20 * 60
KENAR_EN_COK = (1920, 1088)  # uzun, kısa (1088: H.264 1080'i 16'nın katına tamamlar)
MOOV_EN_COK = 32 * 1024 * 1024
TOPLAM_EN_COK = 5 * 1024 * 1024 * 1024  # sunucuda saklanan videoların toplamı
BOS_YER = 1024 * 1024 * 1024  # yüklemeden sonra sunucunun diskinde kalması gereken yer
ONCEDEN_SN = 86400  # planlı gösterimden bu kadar önce tahtalara dağıtılır
SAKLAMA_SN = 30 * 86400
SAHIPSIZ_SN = 86400
YAYIN_PAYI_SN = 60  # pencerenin son anında başlayan video da panelden durdurulabilsin

ILETI_TUR = "Video MP4 olmalı (H.264). Telefon ya da program başka biçimde kaydettiyse MP4 (H.264) olarak dışa aktarın."
ILETI_KODEK = "Bu videonun görüntüsü H.264 değil; tahtada oynamayabilir. MP4 (H.264) olarak dışa aktarıp yeniden yükleyin."
ILETI_BOYUT = f"Video en çok {BOYUT_EN_COK // 1024 // 1024} MB olabilir."
ILETI_SURE = f"Video en çok {SURE_EN_COK // 60} dakika olabilir."
ILETI_KENAR = "Video en çok 1920x1080 olabilir; Full HD ya da HD olarak dışa aktarın."
ILETI_BOZUK = "Video dosyası okunamadı; MP4 (H.264) olarak yeniden dışa aktarıp yükleyin."
ILETI_YER = "Sunucuda video için yer kalmadı."
ILETI_YOK = "Video sunucuda bulunamadı; yeniden yükleyin."
ILETI_IKISI = "Duyuruya ya görsel ya da video eklenir; ikisi birden olmaz."
ILETI_KIP = "Video kilit ekranında oynatılmaz; \"Tam ekran\"ı seçin."

ILETI_LISTE = "Yüzer düğmede yalnız video durur; video ekleyin ya da başka bir seçenek işaretleyin."
ILETI_DUGME = "Yüzer düğme kapalı; öğretmen videoyu başlatamaz. Ayarlar'dan yüzer düğmeyi açın ya da \"Tam ekran\"ı seçin."

_UST_VERI = {b"udta", b"meta", b"uuid"}


class _Bozuk(ValueError):
    def __init__(self):
        super().__init__(ILETI_BOZUK)


# ---- MP4 denetimi ------------------------------------------------------------------------------------------------------
def _kutular(veri, bas: int, son: int):
    """[bas, son) içindeki kutular: (tür, kutu başı, içerik başı, kutu sonu). Taşan kutuda _Bozuk."""
    while bas < son:
        if son - bas < 8:
            raise _Bozuk
        uzunluk, tur = struct.unpack(">I4s", veri[bas : bas + 8])
        ic = bas + 8
        if uzunluk == 1:
            if son - bas < 16:
                raise _Bozuk
            uzunluk, ic = struct.unpack(">Q", veri[bas + 8 : bas + 16])[0], bas + 16
        elif uzunluk == 0:
            uzunluk = son - bas
        if uzunluk < ic - bas or bas + uzunluk > son:
            raise _Bozuk
        yield tur, bas, ic, bas + uzunluk
        bas += uzunluk


def _bul(veri, bas: int, son: int, *yol: bytes) -> tuple[int, int]:
    for ad in yol:
        for tur, _, ic, bitis in _kutular(veri, bas, son):
            if tur == ad:
                bas, son = ic, bitis
                break
        else:
            raise _Bozuk
    return bas, son


def _sil(moov: bytearray, bas: int, ic: int, son: int) -> None:
    """Kutuyu aynı boyda boş ("free") kutuya çevirir."""
    moov[bas + 4 : bas + 8] = b"free"
    moov[ic:son] = bytes(son - ic)


def _moov_coz(moov: bytearray) -> dict:
    """{"sure_sn", "en", "boy"}; üst veriyi ve görüntü/ses olmayan izleri (ör. konum izi) `moov` içinde siler."""
    en = boy = 0
    ic, _ = _bul(moov, 0, len(moov), b"mvhd")
    if moov[ic] == 1:
        olcek, sure = struct.unpack(">IQ", moov[ic + 20 : ic + 32])
    else:
        olcek, sure = struct.unpack(">II", moov[ic + 12 : ic + 20])
    if not olcek or not sure or sure == 0xFFFFFFFF:
        raise _Bozuk  # parçalı (akış için bölünmüş) dosya: süre bilinmez
    for tur, bas, ic, son in list(_kutular(moov, 0, len(moov))):
        if tur in _UST_VERI:
            _sil(moov, bas, ic, son)
        if tur != b"trak":
            continue
        mdia = _bul(moov, ic, son, b"mdia")
        isleyici = _bul(moov, *mdia, b"hdlr")[0]
        iz = bytes(moov[isleyici + 8 : isleyici + 12])
        if iz not in (b"vide", b"soun"):
            _sil(moov, bas, ic, son)
            continue
        if iz == b"vide":
            stsd, bitis = _bul(moov, *mdia, b"minf", b"stbl", b"stsd")
            if bitis - stsd < 44:
                raise _Bozuk
            if bytes(moov[stsd + 12 : stsd + 16]) not in (b"avc1", b"avc3"):
                raise ValueError(ILETI_KODEK)
            en, boy = struct.unpack(">HH", moov[stsd + 40 : stsd + 44])
        for alt, abas, aic, ason in list(_kutular(moov, ic, son)):
            if alt in _UST_VERI:
                _sil(moov, abas, aic, ason)
    if not en or not boy:
        raise _Bozuk
    return {"sure_sn": -(-sure // olcek), "en": en, "boy": boy}


def hazirla(yol: Path) -> dict:
    """Dosyayı denetler ve üst veriyi YERİNDE siler: {"sure_sn", "en", "boy", "boyut"}; geçersizse iletiyle ValueError."""
    boyut = yol.stat().st_size
    if boyut > BOYUT_EN_COK:
        raise ValueError(ILETI_BOYUT)
    with open(yol, "r+b") as d:
        if d.read(8)[4:8] != b"ftyp":
            raise ValueError(ILETI_TUR)
        moov_yeri, mdat, bas = None, False, 0
        while bas < boyut:
            d.seek(bas)
            baslik = d.read(16)
            if len(baslik) < 8:
                raise _Bozuk
            uzunluk, tur = struct.unpack(">I4s", baslik[:8])
            ic = 8
            if uzunluk == 1 and len(baslik) == 16:
                uzunluk, ic = struct.unpack(">Q", baslik[8:])[0], 16
            elif uzunluk == 0:
                uzunluk = boyut - bas
            if uzunluk < ic or bas + uzunluk > boyut:
                raise _Bozuk  # yarım kalmış dosya
            mdat = mdat or tur == b"mdat"
            if tur == b"moov":
                moov_yeri = (bas + ic, uzunluk - ic)
            elif tur in _UST_VERI:
                if uzunluk > MOOV_EN_COK:
                    raise _Bozuk
                d.seek(bas + 4)
                d.write(b"free")
                d.seek(bas + ic)
                d.write(bytes(uzunluk - ic))
            bas += uzunluk
        if moov_yeri is None or not mdat or moov_yeri[1] > MOOV_EN_COK:
            raise _Bozuk
        d.seek(moov_yeri[0])
        moov = bytearray(d.read(moov_yeri[1]))
        try:
            bilgi = _moov_coz(moov)
        except (struct.error, IndexError):
            raise _Bozuk from None
        if bilgi["sure_sn"] > SURE_EN_COK:
            raise ValueError(ILETI_SURE)
        if max(bilgi["en"], bilgi["boy"]) > KENAR_EN_COK[0] or min(bilgi["en"], bilgi["boy"]) > KENAR_EN_COK[1]:
            raise ValueError(ILETI_KENAR)
        d.seek(moov_yeri[0])
        d.write(moov)
        d.flush()
        os.fsync(d.fileno())
    return dict(bilgi, boyut=boyut)


# ---- saklama --------------------------------------------------------------------------------------------------------
def dizin() -> Path:
    return ayar.veri_dizini() / "videolar"


def yol(sha: str) -> Path:
    return dizin() / sha


def yer_var_mi(b, boyut: int) -> bool:
    dizin().mkdir(parents=True, exist_ok=True)
    toplam = b.execute("SELECT COALESCE(SUM(boyut), 0) FROM video").fetchone()[0]
    return toplam + boyut <= TOPLAM_EN_COK and shutil.disk_usage(dizin()).free - boyut >= BOS_YER


def gecici_ac():
    """Yüklemenin yazılacağı geçici dosya (açık); adı `.yeni` ile biter, `temizlik` eskiyeni süpürür."""
    dizin().mkdir(parents=True, exist_ok=True)
    return tempfile.NamedTemporaryFile(dir=dizin(), suffix=".yeni", delete=False)


def denetle_ve_ozetle(gecici: Path) -> dict:
    """Uzun süren kısım (veritabanı işleminin DIŞINDA, iş parçacığında): denetim, temizlik ve özet."""
    bilgi = hazirla(gecici)
    with open(gecici, "rb") as d:
        bilgi["sha256"] = hashlib.file_digest(d, "sha256").hexdigest()
    return bilgi


def ekle(b, gecici: Path, bilgi: dict, simdi: int) -> dict:
    """Denetlenmiş dosyayı yerine koyar. Satır dosyadan ÖNCE yazılır (`gorsel.ekle` ile aynı gerekçe)."""
    b.execute(
        "INSERT INTO video (sha256, boyut, sure_sn, en, boy, olusturma) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (sha256) DO UPDATE SET olusturma = excluded.olusturma",
        (bilgi["sha256"], bilgi["boyut"], bilgi["sure_sn"], bilgi["en"], bilgi["boy"], simdi),
    )
    hedef = yol(bilgi["sha256"])
    if hedef.is_file() and hedef.stat().st_size == bilgi["boyut"]:
        os.unlink(gecici)  # aynı video zaten var (o an tahtalara iniyor olabilir; Windows açık dosyayı değiştirmez)
    else:
        os.replace(gecici, hedef)
    return {k: bilgi[k] for k in ("sha256", "sure_sn", "boyut")}


def bilgisi(b, sha) -> dict | None:
    """Satırı ve dosyası duran videonun {"sha256", "boyut", "sure_sn"} bilgisi; yoksa None."""
    satir = b.execute("SELECT sha256, boyut, sure_sn FROM video WHERE sha256 = ?", (sha,)).fetchone() if ozet_mi(sha) else None
    try:
        if satir and yol(sha).stat().st_size == satir["boyut"]:
            return dict(satir)
    except OSError:
        pass
    return None


def sure_yaz(sn: int) -> str:
    return f"{sn // 60}:{sn % 60:02d}"


# ---- tahtaya dağıtım ---------------------------------------------------------------------------------------------------
def tahta_listesi(b, tahta_id: int, simdi: int) -> list[dict]:
    """`ayar.videolar`: tahtanın diskinde durması gereken videolar [{"sha256", "boyut"}]. DURUMDUR (her yanıtta yeniden
    hesaplanır): süren yayınların videosu ile önümüzdeki ONCEDEN_SN içinde gösterilecek planların videosu."""
    ozetler = [
        s["video"]
        for s in b.execute(
            "SELECT d.video FROM duyuru d JOIN duyuru_tahta t ON t.duyuru_id = d.id AND t.tahta_id = ? "
            "WHERE d.video != '' AND d.durum = 'gonderildi' AND d.bitis > ? ORDER BY d.an DESC, d.id DESC",
            (tahta_id, simdi),
        )
    ]
    for plan in b.execute("SELECT * FROM duyuru_plani WHERE durum = 'etkin' AND video != '' ORDER BY id").fetchall():
        sonraki = zamanlama.sonraki(plan, simdi, 1)
        if not sonraki or sonraki[0] > simdi + ONCEDEN_SN:
            continue
        try:
            hedefler = hedef_mod.coz(b, hedef_mod.dogrula(plan["hedef_json"]))
        except ValueError:
            continue
        if any(t["id"] == tahta_id for t in hedefler):
            ozetler.append(plan["video"])
    bilgiler = (bilgisi(b, sha) for sha in dict.fromkeys(ozetler))
    return [{"sha256": v["sha256"], "boyut": v["boyut"]} for v in bilgiler if v]


def liste_gorunumu(b, tahta_id: int, simdi: int) -> list[dict]:
    """`ayar.video_listesi` (0.30.0, kural 47): tahtanın yüzer düğme menüsünde duran videolar, en yenisi önde. DURUMDUR:
    durdurulan ya da süresi dolan yayın sonraki yanıtta düşer."""
    sonuc = []
    for s in b.execute(
        "SELECT d.id, d.baslik, d.bitis, v.sha256, v.boyut, v.sure_sn FROM duyuru d "
        "JOIN duyuru_tahta t ON t.duyuru_id = d.id AND t.tahta_id = ? JOIN video v ON v.sha256 = d.video "
        "WHERE d.kip = 'liste' AND d.durum = 'gonderildi' AND d.an <= ? AND d.bitis > ? "
        "ORDER BY d.an DESC, d.id DESC LIMIT ?",
        (tahta_id, simdi, simdi, LISTE_EN_COK),
    ):
        sonuc.append({"id": s["id"], "baslik": s["baslik"], "kalan_sn": s["bitis"] - simdi,
                      "video": {"sha256": s["sha256"], "boyut": s["boyut"], "sure_sn": s["sure_sn"]}})  # fmt: skip
    return sonuc


# ---- sonuç sayımı ------------------------------------------------------------------------------------------------------
_KUMELER = (
    ("oynatıldı", {"oynatildi"}),
    ("yarıda kaldı", {"kapatildi", "kesildi", "durduruldu"}),
    ("tahta kilitliydi", {"kilitli"}),
    ("tahtanın yüzer düğmesinde", {"listede"}),
    ("oynatılamadı", {"oynatici_yok", "hata", "inmedi", "uygun_degil"}),
)
_METINDEN = {metin: kume for kume, kodlar in _KUMELER for metin in (ajan_video.SONUC[k] for k in kodlar)}


def sonuclar(b, duyuru_idler, simdi: int) -> dict[int, str]:
    """Videolu yayın → "3 oynatıldı · 1 tahta kilitliydi · 1 bekliyor" (tahtaların bildirdiği sonuçlar; ad yok)."""
    idler = [int(i) for i in duyuru_idler]
    if not idler:
        return {}
    isaret = ",".join("?" * len(idler))
    sayac: dict[int, dict[str, int]] = {}
    for s in b.execute(
        "SELECT k.duyuru_id, k.durum, k.sonuc, d.bitis > ? AS suruyor, COUNT(*) AS n FROM komut k "
        f"JOIN duyuru d ON d.id = k.duyuru_id WHERE k.tur = 'duyuru' AND k.duyuru_id IN ({isaret}) "
        "GROUP BY k.duyuru_id, k.durum, k.sonuc",
        [simdi, *idler],
    ):
        if s["durum"] in ("tamam", "hata"):
            kume = _METINDEN.get(s["sonuc"], "yalnız yazı" if s["durum"] == "tamam" else "oynatılamadı")
        elif s["durum"] in ("bekliyor", "gonderildi"):
            kume = "bekliyor" if s["suruyor"] else "sonuç bildirilmedi"
        else:
            kume = "tahtaya ulaşmadı"
        kap = sayac.setdefault(s["duyuru_id"], {})
        kap[kume] = kap.get(kume, 0) + s["n"]
    sira = [k for k, _ in _KUMELER] + ["yalnız yazı", "bekliyor", "sonuç bildirilmedi", "tahtaya ulaşmadı"]
    return {i: " · ".join(f"{kap[k]} {k}" for k in sira if k in kap) for i, kap in sayac.items()}


# ---- temizlik ------------------------------------------------------------------------------------------------------------
def temizlik(b, simdi: int) -> int:
    """Artık gerekmeyen videoları siler (`gorsel.temizlik` ile aynı kurallar); silinen satır sayısı. Süren yüklemenin
    geçici dosyasına dokunulmaz, bir günden eskisi silinir."""
    sayi = b.execute(
        "DELETE FROM video WHERE olusturma < ? "
        "AND sha256 NOT IN (SELECT video FROM duyuru_plani WHERE durum IN ('etkin', 'duraklatildi')) "
        "AND sha256 NOT IN (SELECT video FROM duyuru WHERE bitis > ?)",
        (simdi - SAHIPSIZ_SN, simdi - SAKLAMA_SN),
    ).rowcount
    kalan = {s["sha256"] for s in b.execute("SELECT sha256 FROM video")}
    try:
        dosyalar = list(dizin().iterdir())
    except OSError:
        dosyalar = []
    for dosya in dosyalar:
        try:
            if dosya.name in kalan or (dosya.suffix == ".yeni" and simdi - dosya.stat().st_mtime < SAHIPSIZ_SN):
                continue
            dosya.unlink()
        except OSError:
            pass  # sonraki turda yeniden denenir (ör. o an indiriliyor)
    return sayi
