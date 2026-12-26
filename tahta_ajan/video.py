"""Duyuru videosu (0.29.0, kural 46): izinli alanlar, diskteki depo, oynatıcı komutu ve sonuç metinleri. Saf + dosya.

Servis videoyu `<durum>/video/<sha256>.mp4` olarak indirir. Oynatıcıyı ekran yardımcısı oturum sahibinin kimliğiyle
başlattığı için inen dosya herkesçe okunur (0644); dizin listelenemez (0711), yarım dosya 0600'dür. Diskte yalnız
sunucunun `ayar.videolar` listesindekiler durur. `durum.json`'a, günlüğe ve tanılamaya video özeti yazılmaz.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import socket
import tempfile
import time

from . import ayar
from .gorsel import ozet_mi

BOYUT_EN_COK = 200 * 1024 * 1024
SURE_EN_COK = 20 * 60
LISTE_EN_COK = 20
TOPLAM_EN_COK = 1024 * 1024 * 1024  # tahtanın diskinde en çok
BOS_YER = 1024 * 1024 * 1024  # indirdikten sonra tahtanın diskinde kalması gereken yer
BITIS_PAYI_SN = 20  # oynatıcının açılış ve kapanış payı
DURAKLAMA_EN_COK_SN = 15 * 60  # 0.30.0: duraklatılıp unutulan video bu kadar sonra ekrandan kalkar
# 0.30.0 (kural 47): yüzer düğmenin menüsünde duran videolar (`ayar.video_listesi`); sunucudakiyle eşlenir.
SECILEN_EN_COK = 6
BASLIK_EN_UZUN = 200
KALAN_EN_COK = 31 * 86400

# Tahtanın sunucuya bildirdiği sonuçlar; panel bu metinlerden sayar (`tahta_sunucu.video.sonuclar`).
SONUC = {
    "oynatildi": "Video oynatıldı.",
    "kapatildi": "Video tahtadan kapatıldı.",
    "kesildi": "Video yarıda kaldı.",
    "durduruldu": "Duyuru kaldırıldı; video durdu.",
    "kilitli": "Tahta kilitli; video oynatılmadı.",
    "listede": "Video yüzer düğmenin menüsüne eklendi.",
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


def secilenler_coz(ham) -> list[dict]:
    """`ayar.video_listesi`: [{"id", "baslik", "kalan_sn", "video"}]; biçimsiz ya da yinelenen öğe atılır."""
    sonuc: list[dict] = []
    for oge in ham[: SECILEN_EN_COK * 2] if isinstance(ham, list) else []:
        if not isinstance(oge, dict):
            continue
        v, baslik = coz(oge.get("video")), oge.get("baslik")
        if v is None or not isinstance(baslik, str) or not _sayi(oge.get("id"), 1 << 53):
            continue
        if not _sayi(oge.get("kalan_sn"), KALAN_EN_COK) or any(s["id"] == oge["id"] for s in sonuc):
            continue
        sonuc.append({"id": oge["id"], "baslik": baslik.strip()[:BASLIK_EN_UZUN] or "Video", "kalan_sn": oge["kalan_sn"], "video": v})
        if len(sonuc) >= SECILEN_EN_COK:
            break
    return sonuc


def sure_yaz(sn: float) -> str:
    sn = max(0, int(sn))
    return f"{sn // 60}:{sn % 60:02d}"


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


def komut(ad: str, program: str, xid: int, dosya: str, yuva: str = "") -> list[str]:
    """Videoyu verilen X penceresinin içinde bir kez oynatan komut. Kullanıcının oynatıcı ayarları okunmaz, ağa
    çıkılmaz, dokunma ve klavye oynatıcıya gitmez. Denetim (0.30.0): VLC standart girdisinden, mpv `yuva` yolundaki
    yerel soketten yönetilir (`Denetim`); VLC'nin denetim modülü kurulu değilse video yine oynar."""
    if ad == "vlc":
        return [
            program, "--intf", "dummy", "--extraintf", "oldrc", "--rc-fake-tty", "--ignore-config",
            "--no-one-instance", "--play-and-exit", "--no-loop",
            "--no-repeat", "--no-video-title-show", "--no-osd", "--no-mouse-events", "--no-keyboard-events",
            "--no-metadata-network-access", "--no-sub-autodetect-file", f"--drawable-xid={int(xid)}", dosya,
        ]  # fmt: skip
    return [
        program, "--no-config", "--no-terminal", "--no-osc", "--osd-level=0", "--no-input-default-bindings",
        # `sdl` çıkışı gömülmez, görüntü bizim pencerede çıkmaz (ekran kartı hızlandırması olmayan yerde seçiliyordu).
        "--vo=gpu,xv,x11", "--ytdl=no", "--sub-auto=no", "--audio-file-auto=no", "--loop-file=no", "--keep-open=no", f"--wid={int(xid)}",
        *([f"--input-ipc-server={yuva}"] if yuva else []), "--", dosya,
    ]  # fmt: skip


def bitis_kodu(gecen_sn: float, sure_sn: int) -> str:
    """Oynatıcı kendiliğinden kapandı: süresinin çoğunda çalıştıysa oynatıldı, hemen kapandıysa hata. Çıkış koduna
    bakılmaz (ses aygıtı olmayan tahtada görüntü oynasa da hata kodu döner)."""
    return "oynatildi" if gecen_sn >= max(0.5, min(sure_sn * 0.6, sure_sn - 1)) else "hata"


class Denetim:
    """Oynayan videonun yönetimi (0.30.0, kural 47): duraklat, sar, ses. Ekran yardımcısının ana döngüsünden çağrılır;
    hiçbir çağrı beklemez, oynatıcı kapandıysa sessizce geçer.

    - Konum oynatıcıdan saniyede bir sorulur; yanıt gelmese de duvar saatiyle ilerler (`konum`).
    - VLC'de "Sesi kapat" ses KANALINI kapatır (`atrack -1`), düzeyi 0 yapmaz: PulseAudio/PipeWire düzeyi saklar ve
      tahtadaki sonraki bütün VLC videoları sessiz açılırdı (kapta ölçüldü). Düzey bu yüzden EN_AZ_SES'in altına inmez.
    - `hazir`: oynatıcı denetimi yanıt verdi; verene kadar düğmeler pasiftir.
    """

    VLC_TAM = 256  # VLC'nin %100 düzeyi
    EN_AZ_SES = 20  # yüzde
    SES_ADIMI = 10

    def __init__(self, ad: str, surec, yuva: str = "", sure_sn: int = 0, saat=time.monotonic):
        self.ad, self.surec, self.yuva, self.sure_sn, self.saat = ad, surec, yuva, sure_sn, saat
        self.hazir = self.durdu = self.sessiz = False
        self.ses = 100
        self.ses_izi = None if ad == "vlc" else 1  # VLC ses kanalının numarası (`atrack` listesinden)
        self._sessiz_uygulandi = False
        self._taban, self._an, self._sorgu_an = 0.0, saat(), saat() - 1
        self._tampon, self._soket = b"", None
        if ad == "vlc":
            os.set_blocking(surec.stdout.fileno(), False)
            os.set_blocking(surec.stdin.fileno(), False)

    # ---- konum
    def konum(self) -> float:
        return self._taban + (0.0 if self.durdu else self.saat() - self._an)

    def _konum_yaz(self, sn: float):
        self._taban, self._an = float(sn), self.saat()

    # ---- oynatıcıyla konuşma
    def _yolla(self, satir: str):
        try:
            if self.ad == "vlc":
                self.surec.stdin.write(satir.encode() + b"\n")
                self.surec.stdin.flush()
            elif self._soket is not None:
                self._soket.sendall(satir.encode() + b"\n")
        except (OSError, ValueError):
            pass

    def _mpv(self, *komut, kimlik: int = 0):
        self._yolla(json.dumps({"command": list(komut), "request_id": kimlik}))

    def _oku(self) -> bytes:
        try:
            if self.ad == "vlc":
                return self.surec.stdout.read() or b""
            if self._soket is None:
                s = socket.socket(socket.AF_UNIX)
                s.settimeout(0.2)
                try:
                    s.connect(self.yuva)
                except OSError:
                    s.close()
                    return b""
                self._soket = s
            self._soket.setblocking(False)
            try:
                return self._soket.recv(65536)
            finally:
                self._soket.settimeout(0.2)
        except (OSError, ValueError):
            return b""

    def tur(self):
        """Zamanlayıcıdan (0,2 sn): gelenleri işler, saniyede bir konum sorar."""
        self._tampon = (self._tampon + self._oku())[-65536:]
        *satirlar, self._tampon = self._tampon.split(b"\n")
        for satir in satirlar:
            self.satir_isle(satir.decode("utf-8", "replace").strip())
        if self.saat() - self._sorgu_an >= 1:
            self._sorgu_an = self.saat()
            if self.ad == "vlc":
                self._yolla("get_time")
                if self.hazir and self.ses_izi is None:
                    self._yolla("atrack")
            else:
                self._mpv("get_property", "time-pos", kimlik=1)

    def satir_isle(self, satir: str):
        if self.ad == "vlc":
            if re.fullmatch(r"(> )*\d{1,6}", satir):
                self.hazir = True
                self._konum_geldi(float(satir.split()[-1]) + 0.5)
            elif m := re.search(r"audio volume: (\d+)", satir):
                self.ses = round(int(m.group(1)) * 100 / self.VLC_TAM)
            elif (m := re.match(r"\| (\d+) - .*\*$", satir)) and self.ses_izi is None:
                self.ses_izi = int(m.group(1))
            return
        try:
            yanit = json.loads(satir)
        except ValueError:
            return
        if isinstance(yanit, dict) and yanit.get("request_id") == 1 and isinstance(yanit.get("data"), (int, float)):
            self.hazir = True
            self._konum_geldi(float(yanit["data"]))

    def _konum_geldi(self, sn: float):
        if abs(sn - self.konum()) > 1.2:  # küçük fark titretmesin
            self._konum_yaz(sn)

    # ---- düğmeler
    def oynat(self, durdur: bool):
        if durdur == self.durdu:
            return
        self._konum_yaz(self.konum())
        self.durdu = durdur
        if self.ad == "vlc":
            self._yolla("pause")
            if not durdur:
                self._sessizligi_uygula()
        else:
            self._mpv("set_property", "pause", durdur)

    def git(self, sn: float):
        sn = max(0.0, min(float(sn), max(0.0, self.sure_sn - 1.0)))
        self._konum_yaz(sn)
        self._sorgu_an = self.saat()  # yoldaki eski yanıt yeni konumu ezmesin
        if self.ad == "vlc":
            self._yolla(f"seek {int(sn)}")
        else:
            self._mpv("seek", sn, "absolute")

    def ses_degis(self, yon: int):
        self.ses = max(self.EN_AZ_SES, min(100, self.ses + (self.SES_ADIMI if yon > 0 else -self.SES_ADIMI)))
        if self.ad == "vlc":
            self._yolla(f"volume {round(self.ses * self.VLC_TAM / 100)}")
        else:
            self._mpv("set_property", "volume", self.ses)
        if yon > 0 and self.sessiz:
            self.sesi_kapat(False)

    def sesi_kapat(self, kapat: bool):
        self.sessiz = kapat
        self._sessizligi_uygula()

    def _sessizligi_uygula(self):
        if self.ad == "mpv":
            self._mpv("set_property", "mute", self.sessiz)
        elif self.sessiz != self._sessiz_uygulandi and self.ses_izi is not None and not self.durdu:
            # Duraklamışken VLC kanal komutunu ertelemeden "oynat"a kadar bekletiriz.
            self._yolla("atrack -1" if self.sessiz else f"atrack {self.ses_izi}")
            self._sessiz_uygulandi = self.sessiz

    def kapat(self):
        for kaynak in (self._soket, getattr(self.surec, "stdin", None), getattr(self.surec, "stdout", None)):
            try:
                if kaynak is not None:
                    kaynak.close()
            except OSError:
                pass
        if self.yuva:
            shutil.rmtree(os.path.dirname(self.yuva), ignore_errors=True)


def yuva_ac() -> str:
    """mpv'nin yerel soketi için yalnız bu kullanıcının açabildiği (0700) geçici dizinde yol."""
    ust = os.environ.get("XDG_RUNTIME_DIR") or None
    return os.path.join(tempfile.mkdtemp(prefix="tahta-video-", dir=ust if ust and os.path.isdir(ust) else None), "s")
