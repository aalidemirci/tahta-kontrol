"""Ekran yardımcısının tanılama günlüğü (0.26.1; yalnız standart kitaplık).

Güncellemeden sonra yüzer düğmenin donduğu bildirildi (11.12.2026, bir tahta; yeniden başlatınca geçti). Neden
kodda bulunamadığı için yardımcı kendi olaylarını kısa bir dosyaya yazar; sorun yeniden çıkarsa tahta yeniden
başlatılmadan önce dosyaya bakılır:

    ~/.cache/tahta-kontrol/ekran.log   (XDG_CACHE_HOME varsa onun altında)

KVKK (kural 6): günlüğe yalnız olay adı ve sayılar/kısa tanımlayıcılar yazılır. Durum iletisinin içeriği (duyuru,
öğrenci ya da öğretmen adı, ders, kod), hata iletisi metni, dosya yolu ve hesap adı YAZILMAZ: `yaz` dize değerlerini
`[A-Za-z0-9_.:-]` ile sınırlar, hata kaydı yalnız istisna türünü ve "dosya:satır:işlev" konumlarını taşır. Dosya
sunucuya gönderilmez; tanılama raporuna girmez. Boyut sınırlıdır (bir yedekle en çok ~2 × GUNLUK_EN_BUYUK).
Yazma hatası yardımcıyı ASLA durdurmaz.
"""

from __future__ import annotations

import os
import re
import sys
import threading
import time
import traceback

GUNLUK_EN_BUYUK = 256 * 1024  # bayt; aşınca ekran.log → ekran.log.1
DAKIKADA_EN_COK = 120  # satır; taşkın (ör. dokunma fırtınası) dosyayı doldurmasın
DEGER_EN_UZUN = 40
YIGIN_EN_COK = 12  # hata ve donma kaydında en çok bu kadar konum
DONMA_ESIGI_SN = 3.0  # ana döngü bu kadar nabız vermezse "tepkisiz" yazılır
YENIDEN_ORTAM = "TAHTA_EKRAN_YENIDEN"  # execv öncesi konur: yeni süreç "güncelleme sonrası" başladığını bilir

_GUVENLI = re.compile(r"[^A-Za-z0-9_.:-]")


def gunluk_yolu(ortam: dict | None = None) -> str | None:
    ortam = os.environ if ortam is None else ortam
    kok = ortam.get("XDG_CACHE_HOME") or ""
    if not kok:
        ev = ortam.get("HOME") or ""
        if not ev:
            return None
        kok = os.path.join(ev, ".cache")
    return os.path.join(kok, "tahta-kontrol", "ekran.log")


def deger(v) -> str:
    """Günlüğe giden tek değer: sayı ve mantıksal olduğu gibi, dize yalnız güvenli karakterlerle ve kısaltılarak."""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return f"{v:.2f}"
    if v is None:
        return "-"
    return _GUVENLI.sub("_", str(v))[:DEGER_EN_UZUN] or "-"


def satir(olay: str, an: float | None = None, pid: int | None = None, **alanlar) -> str:
    an = time.time() if an is None else an
    zaman = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(an)) + f".{int(an * 1000) % 1000:03d}"
    parcalar = [zaman, f"pid={os.getpid() if pid is None else pid}", deger(olay)]
    parcalar += [f"{deger(k)}={deger(v)}" for k, v in alanlar.items()]
    return " ".join(parcalar) + "\n"


def konumlar(cerceveler) -> str:
    """traceback çerçevelerinden yalnız "dosya:satır:işlev" (dosya adının kendisi; dizin yok), sondan YIGIN_EN_COK."""
    parca = []
    for c in list(cerceveler)[-YIGIN_EN_COK:]:
        dosya = os.path.basename(c.filename or "?")
        parca.append(_GUVENLI.sub("_", f"{dosya}:{c.lineno}:{c.name}")[:60])
    return ">".join(parca) or "-"


class Gunluk:
    def __init__(self, yol: str | None = None, saat=time.time):
        self.yol = gunluk_yolu() if yol is None else yol
        self.saat = saat
        self.kilit = threading.Lock()
        self.dakika = -1
        self.sayi = 0
        self.susturuldu = False

    def yaz(self, olay: str, **alanlar) -> None:
        if not self.yol:
            return
        try:
            an = self.saat()
            with self.kilit:
                dakika = int(an // 60)
                if dakika != self.dakika:
                    atlanan = self.sayi - DAKIKADA_EN_COK if self.susturuldu else 0
                    self.dakika, self.sayi, self.susturuldu = dakika, 0, False
                    if atlanan > 0:
                        self._ekle(satir("satir_atlandi", an, sayi=atlanan))
                self.sayi += 1
                if self.sayi > DAKIKADA_EN_COK:
                    self.susturuldu = True
                    return
                self._ekle(satir(olay, an, **alanlar))
        except Exception:
            pass  # günlük yardımcıyı durdurmaz

    def _ekle(self, metin: str) -> None:
        dizin = os.path.dirname(self.yol)
        os.makedirs(dizin, mode=0o700, exist_ok=True)
        try:
            if os.path.getsize(self.yol) > GUNLUK_EN_BUYUK:
                os.replace(self.yol, self.yol + ".1")
        except OSError:
            pass
        fd = os.open(self.yol, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            os.write(fd, metin.encode("utf-8"))
        finally:
            os.close(fd)

    def hata(self, olay: str, tur, iz) -> None:
        """İstisna: yalnız türü ve konumları (ileti metni kişi verisi taşıyabilir; yazılmaz)."""
        try:
            yer = konumlar(traceback.extract_tb(iz)) if iz is not None else "-"
        except Exception:
            yer = "-"
        self.yaz(olay, tur=getattr(tur, "__name__", "?"), yer=yer)

    def hata_kancasi_kur(self) -> None:
        """sys.excepthook: GTK geri çağrılarındaki yakalanmamış hatalar da (PyGObject bunu çağırır) günlüğe girer."""
        onceki = sys.excepthook

        def kanca(tur, deger_, iz):
            self.hata("yakalanmamis_hata", tur, iz)
            onceki(tur, deger_, iz)

        sys.excepthook = kanca


def diger_yardimcilar(proc: str = "/proc", benim: int | None = None, uid: int | None = None) -> int:
    """Aynı kullanıcının başka kaç ekran yardımcısı süreci var ("python3 -m tahta_ajan ekran"). Okunamazsa -1."""
    benim = os.getpid() if benim is None else benim
    if uid is None:
        uid = os.getuid() if hasattr(os, "getuid") else -1
    try:
        adlar = os.listdir(proc)
    except OSError:
        return -1
    sayi = 0
    for ad in adlar:
        if not ad.isdigit() or int(ad) == benim:
            continue
        try:
            with open(os.path.join(proc, ad, "cmdline"), "rb") as f:
                parcalar = f.read(4096).split(b"\0")
            if b"tahta_ajan" not in parcalar or b"ekran" not in parcalar:
                continue
            if os.stat(os.path.join(proc, ad)).st_uid != uid:
                continue
            with open(os.path.join(proc, ad, "stat"), "rb") as f:
                durum = f.read(512).rsplit(b")", 1)[-1].split()
            if durum and durum[0] in (b"Z", b"X"):
                continue
        except OSError:
            continue
        sayi += 1
    return sayi


class DonmaBekcisi:
    """Ana döngünün nabzını izler: `nabiz()` ana döngüden düzenli çağrılır; DONMA_ESIGI_SN geçerse ana iş
    parçacığının o anki konumu (yalnız dosya:satır:işlev) bir kez yazılır, döngü dönünce süresi yazılır."""

    def __init__(self, gunluk: Gunluk, esik: float = DONMA_ESIGI_SN, saat=time.monotonic):
        self.gunluk = gunluk
        self.esik = esik
        self.saat = saat
        self.son = saat()
        self.dondu_an = None
        self.ana = threading.main_thread().ident

    def nabiz(self) -> bool:
        simdi = self.saat()
        if self.dondu_an is not None:
            self.gunluk.yaz("ana_dongu_dondu", sn=simdi - self.dondu_an)
            self.dondu_an = None
        self.son = simdi
        return True  # GLib.timeout_add sürsün

    def denetle(self) -> None:
        simdi = self.saat()
        gecen = simdi - self.son
        if gecen >= self.esik and self.dondu_an is None:
            self.dondu_an = self.son
            try:
                cerceve = sys._current_frames().get(self.ana)
                yer = konumlar(traceback.extract_stack(cerceve)) if cerceve is not None else "-"
            except Exception:
                yer = "-"
            self.gunluk.yaz("ana_dongu_tepkisiz", sn=gecen, yer=yer)

    def baslat(self, aralik: float = 1.0) -> None:
        def dongu():
            while True:
                time.sleep(aralik)
                try:
                    self.denetle()
                except Exception:
                    pass

        threading.Thread(target=dongu, daemon=True, name="donma-bekcisi").start()
