"""Duyuru videosu (0.29.0, kural 46): izinli alanlar, diskteki depo, oynatıcı komutu ve sonuç metinleri. Saf + dosya.

Servis videoyu `<durum>/video/<sha256>.mp4` olarak indirir. Oynatıcıyı ekran yardımcısı oturum sahibinin kimliğiyle
başlattığı için inen dosya herkesçe okunur (0644); dizin listelenemez (0711), yarım dosya 0600'dür. Diskte yalnız
sunucunun `ayar.videolar` listesindekiler durur. `durum.json`'a, günlüğe ve tanılamaya video özeti yazılmaz.
"""

from __future__ import annotations

import hashlib
import os
import shutil

from . import ayar
from .gorsel import ozet_mi

BOYUT_EN_COK = 200 * 1024 * 1024
SURE_EN_COK = 20 * 60
LISTE_EN_COK = 20
TOPLAM_EN_COK = 1024 * 1024 * 1024  # tahtanın diskinde en çok
BOS_YER = 1024 * 1024 * 1024  # indirdikten sonra tahtanın diskinde kalması gereken yer
BITIS_PAYI_SN = 20  # oynatıcının açılış ve kapanış payı

# Tahtanın sunucuya bildirdiği sonuçlar; panel bu metinlerden sayar (`tahta_sunucu.video.sonuclar`).
SONUC = {
    "oynatildi": "Video oynatıldı.",
    "kapatildi": "Video tahtadan kapatıldı.",
    "kesildi": "Video yarıda kaldı.",
    "durduruldu": "Duyuru kaldırıldı; video durdu.",
    "kilitli": "Tahta kilitli; video oynatılmadı.",
    "oynatici_yok": "Tahtada video oynatıcı (VLC ya da mpv) bulunamadı.",
    "hata": "Video oynatılamadı.",
    "inmedi": "Video, gösterim süresi içinde tahtaya inmedi.",
    "uygun_degil": "Video, gösterim süresi içinde başlayamadı (tahtanın ekranı uygun değildi).",
}
BASARISIZ = {"oynatici_yok", "hata", "inmedi", "uygun_degil"}
EKRAN_KODLARI = {"oynatildi", "kesildi", "hata", "oynatici_yok"}  # ekran yardımcısının bildirebileceği sonuçlar
OYNATICILAR = ("vlc", "mpv")


def _sayi(ham, en_cok: int) -> bool:
    return type(ham) is int and 0 < ham <= en_cok


def coz(ham) -> dict | None:
    """Komuttaki `video`: {"sha256", "boyut", "sure_sn"} ya da None."""
    if not isinstance(ham, dict) or not ozet_mi(ham.get("sha256")):
        return None
    if not _sayi(ham.get("boyut"), BOYUT_EN_COK) or not _sayi(ham.get("sure_sn"), SURE_EN_COK):
        return None
    return {"sha256": ham["sha256"], "boyut": ham["boyut"], "sure_sn": ham["sure_sn"]}


def liste_coz(ham) -> dict[str, int]:
    """`ayar.videolar`: özet -> boyut; biçimsiz öğe atılır."""
    if not isinstance(ham, list):
        return {}
    return {
        v["sha256"]: v["boyut"]
        for v in ham[:LISTE_EN_COK]
        if isinstance(v, dict) and ozet_mi(v.get("sha256")) and _sayi(v.get("boyut"), BOYUT_EN_COK)
    }


# ---- tahtadaki depo --------------------------------------------------------------------------------------------------
def dizin():
    return ayar.durum_dizini() / "video"


def yol(sha: str):
    return dizin() / f"{sha}.mp4"


def yarim_yol(sha: str):
    return dizin() / f"{sha}.yarim"


def mevcut() -> set[str]:
    try:
        return {y.stem for y in dizin().iterdir() if y.suffix == ".mp4" and ozet_mi(y.stem)}
    except OSError:
        return set()


def ayikla(kalsin) -> None:
    """Listede olmayan inmiş ve yarım dosyaları siler."""
    try:
        dosyalar = list(dizin().iterdir())
    except OSError:
        return
    for y in dosyalar:
        if y.stem not in kalsin:
            try:
                y.unlink()
            except OSError:
                pass


def yer_var_mi(sha: str, boyut: int) -> bool:
    dizin().mkdir(parents=True, exist_ok=True)
    toplam = sum(y.stat().st_size for y in dizin().iterdir() if y.stem != sha)
    return toplam + boyut <= TOPLAM_EN_COK and shutil.disk_usage(dizin()).free - boyut >= BOS_YER


def _gecilebilir(yer, izin: int) -> None:
    if (yer.stat().st_mode & 0o777) != izin:
        os.chmod(yer, izin)


def yarim_ac(sha: str):
    """Yarım dosyayı sona ekleyerek yazmak için açar (yoksa oluşturur; 0600, sembolik bağ izlenmez)."""
    dizin().mkdir(parents=True, exist_ok=True)
    bayrak = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    dosya = os.fdopen(os.open(yarim_yol(sha), bayrak, 0o600), "r+b")
    dosya.seek(0, os.SEEK_END)
    return dosya


def tamamla(sha: str, boyut: int) -> bool:
    """Yarım dosya tamamsa yerine koyar ve True döner; özeti tutmuyorsa siler (baştan insin)."""
    yarim = yarim_yol(sha)
    with open(yarim, "rb") as dosya:
        ozet = hashlib.sha256()  # hashlib.file_digest Python 3.11 ister; ajan 3.9'da da çalışır
        while parca := dosya.read(1024 * 1024):
            ozet.update(parca)
        tamam = dosya.tell() == boyut and ozet.hexdigest() == sha
    if not tamam:
        yarim.unlink()
        return False
    if os.name != "nt":
        # Oynatıcı oturum sahibinin kimliğiyle çalışır: dosyayı okuyabilmeli, dizinlerden geçebilmeli.
        os.chmod(yarim, 0o644)
        _gecilebilir(dizin(), 0o711)
        ust = dizin().parent
        _gecilebilir(ust, (ust.stat().st_mode & 0o777) | 0o011)
    os.replace(yarim, yol(sha))
    return True


# ---- oynatıcı --------------------------------------------------------------------------------------------------------
def oynaticilar() -> list[tuple[str, str]]:
    """Kurulu ve ekranımızın içinde çalışabilen oynatıcılar: [(ad, yol)], yeğlenen önde."""
    return [(ad, bulunan) for ad in OYNATICILAR if (bulunan := shutil.which(ad))]


def komut(ad: str, program: str, xid: int, dosya: str) -> list[str]:
    """Videoyu verilen X penceresinin içinde, denetimsiz ve bir kez oynatan komut. Kullanıcının oynatıcı ayarları
    okunmaz, ağa çıkılmaz, dokunma ve klavye oynatıcıya gitmez."""
    if ad == "vlc":
        return [
            program, "--intf", "dummy", "--ignore-config", "--no-one-instance", "--play-and-exit", "--no-loop",
            "--no-repeat", "--no-video-title-show", "--no-osd", "--no-mouse-events", "--no-keyboard-events",
            "--no-metadata-network-access", "--no-sub-autodetect-file", f"--drawable-xid={int(xid)}", dosya,
        ]  # fmt: skip
    return [
        program, "--no-config", "--no-terminal", "--no-osc", "--osd-level=0", "--no-input-default-bindings",
        "--ytdl=no", "--sub-auto=no", "--audio-file-auto=no", "--loop-file=no", "--keep-open=no", f"--wid={int(xid)}",
        "--", dosya,
    ]  # fmt: skip


def bitis_kodu(gecen_sn: float, sure_sn: int) -> str:
    """Oynatıcı kendiliğinden kapandı: süresinin çoğunda çalıştıysa oynatıldı, hemen kapandıysa hata. Çıkış koduna
    bakılmaz (ses aygıtı olmayan tahtada görüntü oynasa da hata kodu döner)."""
    return "oynatildi" if gecen_sn >= max(0.5, min(sure_sn * 0.6, sure_sn - 1)) else "hata"
