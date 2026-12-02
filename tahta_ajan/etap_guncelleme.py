"""ETAP (işletim sistemi) güncellemesinin tahtadaki durumu (0.23.0, kullanıcı isteği 02.12.2026; kural 40).

YALNIZ OKUR. Ajan ETAP güncellemesini indirmez, kurmaz, paket listesini tazelemez; ağa çıkmaz (kural 1 ve 32
değişmedi). Güncellemeyi ETAP'ın kendi araçları yapar: Pardus Güncelleyici (etapadmin parolasıyla) ve ETAP
02.10.2026'dan beri dağıttığı `eta-unattended-upgrade` (Debian'ın unattended-upgrades aracı). Bu modülün iki işi var:

1. `suruyor`: tahtada şu an paket kuruluyor mu? dpkg kilidi tutuluyor ya da `dpkg` süreci çalışıyorsa evet.
   Ajan bu sürerken kapatma / yeniden başlatma komutunu ve kendi güncellemesini bekletir: kurulum yarıda
   kesilirse tahta açılmayabilir (servis.py `_guc_uygula`).
2. `durum`: panel için sayılar ve tarih: otomatik güncelleme kurulu/açık mı, en son ne zaman güncelleme
   kurulmuş, paket listesinin yaşı, tahtanın KENDİ listesine göre bekleyen güncelleme sayısı, yarım kalmış
   kurulum, ETAP sürümü (base-files sürüm dizesi). Paket adı, hata metni ve dosya yolu sunucuya GİTMEZ.

İşlevler `kok`/`proc` ve `calistir` alır: testler sahte klasör ve sahte komut verir.
"""

from __future__ import annotations

import gzip
import os
import re
import time
import zlib

DPKG_KILITLERI = ("var/lib/dpkg/lock-frontend", "var/lib/dpkg/lock")
DPKG_GUNCELLEMELER = "var/lib/dpkg/updates"
APT_GECMISI = "var/log/apt"
APT_LISTELERI = "var/lib/apt/lists"
GECMIS_EN_BUYUK_BAYT = 8 * 1024 * 1024  # dosya başına (açılmış) okuma sınırı
GECMIS_DOSYA_EN_COK = 13
ADRES_EN_COK = 3
# Paket listesinden okunan sabit adlar (envanter de aynı adları ilk sıraya koyar).
OTOMATIK_PAKET = "unattended-upgrades"
ETAP_OTOMATIK_PAKET = "eta-unattended-upgrade"
SURUM_PAKETI = "base-files"
DEPO_SONEKLERI = ("etap.org.tr", "pardus.org.tr")
_TARIH = re.compile(r"^Start-Date:\s*(\d{4}-\d{2}-\d{2})\b")
_KILIT_AYGIT = re.compile(r"^([0-9a-f]+):([0-9a-f]+):(\d+)$")
_SURUM = re.compile(r"^[0-9A-Za-z.+~:-]{1,80}$")
_PERIODIC = re.compile(r'^APT::Periodic::([A-Za-z-]+)\s+"([^"]*)";\s*$')
# Paket listesinin tazelendiğini YERELDE gösteren damgalar (apt.systemd.daily / unattended-upgrades dokunur).
# lists/*Release dosyalarının zamanı tazelemeyi değil deponun yayınını gösterir: apt indirdiği dosyaya sunucunun
# Last-Modified değerini yazar, değişmemiş depoda (304) dosyaya hiç dokunmaz.
# Tazeleme damgası: yalnız BAŞARILI tazelemede dokunulan dosya. `update-stamp` bilerek yok: apt.systemd.daily onu
# `apt-get update` 0 ile çıkınca yazar, depoya ulaşılamadığında da (yalnız "W:" uyarısı) 0 döner; liste haftalarca
# eski kalırken "1 saat önce tazelendi" gösterilirdi.
APT_DAMGALARI = ("var/lib/apt/periodic/update-success-stamp",)
# Salt okur dpkg çağrıları (apt-get her çalışmada `dpkg --print-foreign-architectures` çağırır): kurulum sayılmaz.
_DPKG_SALT_OKUR = frozenset((
    "--print-architecture", "--print-foreign-architectures", "--audit", "-C", "--compare-versions", "--version",
    "--help", "-l", "--list", "-s", "--status", "-L", "--listfiles", "-S", "--search", "-p", "--print-avail",
    "--get-selections", "--verify", "-V", "--robot",
))  # fmt: skip
# Eylem değil değiştirici olan seçenekler (apt temel dpkg komutuna `DPkg::Options`'ı da ekler: ör. otomatik güncelleme
# ayarlarındaki `--force-confdef`): salt okur kararında yok sayılır. Değeri ayrı bağımsız değişkenle alanlar ayrıca.
_DPKG_DEGISTIRICI_ONEK = ("--force-", "--no-force-", "--refuse-")
_DPKG_DEGISTIRICI = frozenset((
    "--root", "--admindir", "--instdir", "--log", "--status-fd", "--status-logger", "--no-triggers", "--triggers",
    "--no-pager", "--abort-after", "--no-debsig", "--debug", "-D", "--path-include", "--path-exclude",
    "--pre-invoke", "--post-invoke", "--ignore-depends",
))  # fmt: skip
_DPKG_DEGERLI = frozenset((
    "--root", "--admindir", "--instdir", "--log", "--status-fd", "--status-logger", "--abort-after",
    "--path-include", "--path-exclude", "--pre-invoke", "--post-invoke", "--ignore-depends",
))  # fmt: skip
# Yarım kurulum: gerçek durum harfi (db:Status-Abbrev'in İKİNCİ harfi) yarım-kurulu, açılmış, yarım-yapılandırılmış,
# tetik bekliyor; ya da üçüncü harf "R" (yeniden kurulmalı).
_YARIM_DURUMLAR = frozenset("HUFWt")


# ---- şu an kurulum sürüyor mu? -------------------------------------------------------------------------
def _kilit_kimlikleri(kok: str) -> set[tuple[int, int, int]]:
    kimlikler = set()
    if not hasattr(os, "major"):  # yalnız POSIX (geliştirme bilgisayarında /proc/locks da yoktur)
        return kimlikler
    for yol in DPKG_KILITLERI:
        try:
            st = os.stat(os.path.join(kok, yol))
        except OSError:
            continue
        kimlikler.add((os.major(st.st_dev), os.minor(st.st_dev), st.st_ino))
    return kimlikler


def tutulan_kilitler(metin: str) -> set[tuple[int, int, int]]:
    """/proc/locks satırlarındaki (major, minor, inode) üçlüleri. Aygıt onaltılık, inode onluk yazılır
    (`1: POSIX  ADVISORY  WRITE 1234 08:02:131090 0 EOF`); bekleyen kilit satırları (`->`) da sayılır."""
    sonuc = set()
    for satir in metin.splitlines():
        for parca in satir.split():
            eslesme = _KILIT_AYGIT.match(parca)
            if eslesme:
                sonuc.add((int(eslesme[1], 16), int(eslesme[2], 16), int(eslesme[3])))
                break
    return sonuc


def kilit_tutuluyor(kok: str = "/", proc: str = "/proc") -> bool:
    """dpkg kilitlerinden biri (lock-frontend: apt/unattended-upgrades/Pardus Güncelleyici; lock: dpkg) tutuluyor mu."""
    kimlikler = _kilit_kimlikleri(kok)
    if not kimlikler:
        return False
    try:
        with open(os.path.join(proc, "locks"), encoding="ascii", errors="replace") as dosya:
            metin = dosya.read(1024 * 1024)
    except OSError:
        return False
    return bool(kimlikler & tutulan_kilitler(metin))


def _oku(yol: str, sinir: int = 4096) -> str | None:
    try:
        with open(yol, encoding="utf-8", errors="replace") as dosya:
            return dosya.read(sinir)
    except OSError:
        return None


def _kok_ve_canli(status: str) -> bool:
    """/proc/<pid>/status: gerçek ve etkin kullanıcı kimliği 0, süreç zombi değil. Süreç adını (comm) her süreç
    kendisi değiştirebilir; kök olmayan dpkg /var/lib/dpkg'ye yazamaz (kurulum yapamaz)."""
    uid = durum_harfi = None
    for satir in status.splitlines():
        if satir.startswith("Uid:"):
            uid = satir.split()[1:3]
        elif satir.startswith("State:"):
            durum_harfi = satir.split()[1:2]
    return uid == ["0", "0"] and durum_harfi not in (["Z"], ["X"])


def salt_okur_mu(cmdline: str) -> bool:
    """`/proc/<pid>/cmdline` (NUL ayrılmış) eylem olarak yalnız salt okur dpkg seçenekleri taşıyorsa True.
    Değiştiriciler (`--force-*`, `--root` …) yok sayılır; eylem kalmazsa False (kurulum sayılır: ihtiyatlı)."""
    secenekler = []
    atla = False
    for arg in cmdline.split("\0")[1:]:
        if atla:
            atla = False
            continue
        if not arg.startswith("-"):
            continue
        ad = arg.split("=", 1)[0]
        if ad in _DPKG_DEGISTIRICI or ad.startswith(_DPKG_DEGISTIRICI_ONEK):
            atla = ad in _DPKG_DEGERLI and "=" not in arg
            continue
        secenekler.append(ad)
    return bool(secenekler) and all(
        a in _DPKG_SALT_OKUR or a.startswith(("--assert-", "--validate-")) for a in secenekler
    )


def dpkg_calisiyor(proc: str = "/proc") -> bool:
    """Kök yetkiyle çalışan, salt okur olmayan, adı tam `dpkg` olan süreç var mı (dpkg-query, dpkg-deb sayılmaz).
    Kilitsiz çalışan `dpkg -i` için. Komut satırı okunamazsa (kök süreçse) sayılır."""
    try:
        girdiler = os.scandir(proc)
    except OSError:
        return False
    with girdiler:
        for girdi in girdiler:
            if not girdi.name.isdigit():
                continue
            comm = _oku(os.path.join(girdi.path, "comm"), 32)
            if comm is None or comm.strip() != "dpkg":
                continue
            status = _oku(os.path.join(girdi.path, "status"))
            if status is None or not _kok_ve_canli(status):
                continue
            cmdline = _oku(os.path.join(girdi.path, "cmdline"))
            if cmdline is not None and salt_okur_mu(cmdline):
                continue
            return True
    return False


def suruyor(kok: str = "/", proc: str = "/proc") -> bool:
    """Tahtada paket kuruluyor mu? Okunamayan her şey "hayır" sayılır (kapatma sonsuza dek bekletilmesin)."""
    try:
        return kilit_tutuluyor(kok, proc) or dpkg_calisiyor(proc)
    except Exception:  # bu denetim hiçbir koşulda kapatmayı ya da ajanı düşürmez
        return False


# ---- rapor: sayılar ve tarih --------------------------------------------------------------------------
def periodic_ayarlari(metin: str) -> dict[str, str]:
    """`apt-config dump` çıktısındaki APT::Periodic::* değerleri."""
    sonuc = {}
    for satir in metin.splitlines():
        eslesme = _PERIODIC.match(satir.strip())
        if eslesme:
            sonuc[eslesme[1]] = eslesme[2]
    return sonuc


def _acik_mi(deger: str | None) -> bool:
    """APT::Periodic değeri: "0", boş ya da yok kapalıdır; "always" ya da sıfırdan büyük gün sayısı açıktır."""
    if deger is None:
        return False
    deger = deger.strip().lower()
    if deger == "always":
        return True
    try:
        return int(deger) > 0
    except ValueError:
        return False


def otomatik_durumu(kurulu: bool, periodic: dict[str, str]) -> str:
    """"yok" (unattended-upgrades kurulu değil) | "kapali" | "acik"."""
    if not kurulu:
        return "yok"
    if "Enable" in periodic and not _acik_mi(periodic["Enable"]):
        return "kapali"
    return "acik" if _acik_mi(periodic.get("Unattended-Upgrade")) else "kapali"


def paket_bilgileri(metin: str) -> dict[str, tuple[str, bool]]:
    """`dpkg-query -W -f '${Package}\\t${Version}\\t${db:Status-Abbrev}\\n'` çıktısı → ad: (sürüm, kurulu mu).
    Bulunamayan paketin hata satırı (tek satır, sekmesiz) atlanır."""
    sonuc = {}
    for satir in metin.splitlines():
        parcalar = satir.split("\t")
        if len(parcalar) != 3:
            continue
        ad, surum, durum = (p.strip() for p in parcalar)
        # İkinci harf GERÇEK durumdur (ilki istenen: "hi" tutulmuş ama kurulu, "rc" kaldırılmış).
        sonuc[ad] = (surum, durum[1:2] in ("i", "W", "t"))
    return sonuc


def _gecmis_dosyalari(kok: str) -> list[str]:
    dizin = os.path.join(kok, APT_GECMISI)
    try:
        adlar = [a for a in os.listdir(dizin) if a == "history.log" or re.fullmatch(r"history\.log\.\d+(\.gz)?", a)]
    except OSError:
        return []
    return [os.path.join(dizin, a) for a in sorted(adlar)[:GECMIS_DOSYA_EN_COK]]


def _gecmis_oku(yol: str) -> str:
    try:
        if yol.endswith(".gz"):
            with gzip.open(yol, "rt", encoding="utf-8", errors="replace") as dosya:
                return dosya.read(GECMIS_EN_BUYUK_BAYT)
        with open(yol, encoding="utf-8", errors="replace") as dosya:
            return dosya.read(GECMIS_EN_BUYUK_BAYT)
    except (OSError, EOFError, ValueError, zlib.error):  # bozuk .gz yalnız kendisini boş sayar
        return ""


def son_guncelleme_tarihi(metinler: list[str]) -> str | None:
    """apt geçmişinde `Upgrade:` satırı olan en yeni kaydın tarihi ("2026-11-20"); yoksa None.
    Paket kurma/kaldırma (Install/Remove) güncelleme sayılmaz. Paket adları okunmaz, saklanmaz."""
    en_yeni = None
    for metin in metinler:
        tarih = None
        for satir in metin.splitlines():
            eslesme = _TARIH.match(satir)
            if eslesme:
                tarih = eslesme[1]
            elif satir.startswith("Upgrade:") and tarih and (en_yeni is None or tarih > en_yeni):
                en_yeni = tarih
    return en_yeni


def liste_yasi(kok: str, simdi: float) -> tuple[int | None, str | None]:
    """Paket listesinin yaşı (saat) ve kaynağı. "damga": tazeleme damgası (APT_DAMGALARI) en yenisi; yaş, son
    tazelemeden beri geçen süredir. "depo": listedeki en yeni Release/InRelease'in zamanı (deponun yayını) daha
    yeni; liste en geç o zamandan sonra tazelenmiştir, yaş bir ÜST sınırdır. Hiçbiri okunamazsa (None, None)."""
    adaylar: list[tuple[float, str]] = []
    for yol in APT_DAMGALARI:
        try:
            adaylar.append((os.stat(os.path.join(kok, yol), follow_symlinks=False).st_mtime, "damga"))
        except OSError:
            continue
    try:
        with os.scandir(os.path.join(kok, APT_LISTELERI)) as girdiler:
            for girdi in girdiler:
                if not girdi.name.endswith(("_Release", "_InRelease")):
                    continue
                try:
                    adaylar.append((girdi.stat(follow_symlinks=False).st_mtime, "depo"))
                except OSError:
                    continue
    except OSError:
        pass
    if not adaylar:
        return None, None
    zaman, kaynak = max(adaylar, key=lambda a: (a[0], a[1] == "damga"))
    return max(0, int((simdi - zaman) // 3600)), kaynak


def bekleyen_sayisi(calistir) -> int | None:
    """Tahtanın KENDİ (son tazelenmiş) listesine göre kurulacak paket sayısı. Benzetimdir: ağ yok, kilit alınmaz,
    önbellek dosyası yazılmaz (`Dir::Cache::pkgcache=`). Pardus Güncelleyici gibi full-upgrade sayılır."""
    kod, cikti = calistir(
        ["env", "LC_ALL=C", "apt-get", "-s", "-q", "-o", "Debug::NoLocking=1", "-o", "Dir::Cache::pkgcache=",
         "-o", "Dir::Cache::srcpkgcache=", "full-upgrade"],
        120,
    )  # fmt: skip
    if kod != 0:
        return None
    return sum(1 for satir in cikti.splitlines() if satir.startswith("Inst "))


def yarim_mi(kok: str, calistir) -> bool | None:
    """Yarım kalmış kurulum var mı (dpkg kesilmiş ya da bir paket yarım durumda)? Okunamazsa None. `dpkg --audit`
    ÇAĞRILMAZ: o süreç `dpkg` adını taşır ve kendi okumamız "kurulum sürüyor" sayılırdı; dpkg-query aynı durum
    harflerini okur."""
    try:
        if any(a.isdigit() for a in os.listdir(os.path.join(kok, DPKG_GUNCELLEMELER))):
            return True
    except OSError:
        pass
    kod, cikti = calistir(["dpkg-query", "-W", "-f", "${db:Status-Abbrev}\n"], 30)
    if kod != 0:
        return None
    return any(s[1:2] in _YARIM_DURUMLAR or s[2:3] == "R" for s in cikti.splitlines())


def durum(kok: str = "/", calistir=None, simdi: float | None = None) -> dict:
    """Rapor sözlüğü. Hiçbir koşulda hata fırlatmaz; okunamayan alan None kalır.

    {"oto": "acik"|"kapali"|"yok"|None, "eta_oto": bool|None, "son_guncelleme": "YYYY-AA-GG"|None,
     "liste_yasi_saat": int|None, "liste_kaynak": "damga"|"depo"|None, "bekleyen": int|None, "yarim": bool|None,
     "base_files": str}
    Paket kurulurken (`suruyor`) çağırmayın: bekleyen ve yarım değerleri geçiş halindedir (servis atlar, okuma
    sırasında kurulum başlarsa sonucu atar). `calistir` çıktıyı KESMEMELİ (varsayılan `sistem.calistir_tam`).
    """
    if calistir is None:
        from . import sistem

        calistir = sistem.calistir_tam
    simdi = time.time() if simdi is None else simdi
    sonuc: dict = {"oto": None, "eta_oto": None, "son_guncelleme": None, "liste_yasi_saat": None,
                   "liste_kaynak": None, "bekleyen": None, "yarim": None, "base_files": ""}  # fmt: skip
    try:
        _, cikti = calistir(
            ["dpkg-query", "-W", "-f", "${Package}\t${Version}\t${db:Status-Abbrev}\n",
             SURUM_PAKETI, OTOMATIK_PAKET, ETAP_OTOMATIK_PAKET],
            15,
        )  # fmt: skip
        paketler = paket_bilgileri(cikti or "")
        if paketler:
            surum = paketler.get(SURUM_PAKETI, ("", False))[0]
            sonuc["base_files"] = surum if _SURUM.match(surum) else ""
            sonuc["eta_oto"] = paketler.get(ETAP_OTOMATIK_PAKET, ("", False))[1]
            kurulu = paketler.get(OTOMATIK_PAKET, ("", False))[1]
            if not kurulu:
                sonuc["oto"] = "yok"
            else:
                kod, ayar_metni = calistir(["apt-config", "dump"], 15)
                # Okunamayan ayar "kapalı" değil, okunamadıdır.
                sonuc["oto"] = otomatik_durumu(True, periodic_ayarlari(ayar_metni)) if kod == 0 else None
    except Exception:  # rapor hiçbir koşulda ajanı düşürmez
        pass
    for anahtar, islev in (
        ("son_guncelleme", lambda: son_guncelleme_tarihi([_gecmis_oku(y) for y in _gecmis_dosyalari(kok)])),
        ("liste_yasi_saat", lambda: liste_yasi(kok, simdi)),
        ("bekleyen", lambda: bekleyen_sayisi(calistir)),
        ("yarim", lambda: yarim_mi(kok, calistir)),
    ):
        try:
            deger = islev()
        except Exception:
            deger = (None, None) if anahtar == "liste_yasi_saat" else None
        if anahtar == "liste_yasi_saat":
            sonuc["liste_yasi_saat"], sonuc["liste_kaynak"] = deger
        else:
            sonuc[anahtar] = deger
    return sonuc


# ---- tanılama: tahtanın kendi depo adresleri ----------------------------------------------------------
def depo_adresleri(kok: str = "/") -> list[tuple[str, int]]:
    """Tahtanın apt kaynaklarındaki ETAP/Pardus depoları: [(makine, kapı)], en çok 3. `.list` ve deb822 `.sources`.
    Tanılamanın erişim denemesi bunlara yapılır (0.22.0'a kadar sabit `depo.pardus.org.tr:443`'e bakıyordu; ETAP 23
    deposu `depo.etap.org.tr`dir ve yalnız HTTP'den çalışır)."""
    yollar = [os.path.join(kok, "etc/apt/sources.list")]
    dizin = os.path.join(kok, "etc/apt/sources.list.d")
    try:
        yollar += [os.path.join(dizin, a) for a in sorted(os.listdir(dizin)) if a.endswith((".list", ".sources"))]
    except OSError:
        pass
    adresler: list[tuple[str, int]] = []
    for yol in yollar:
        try:
            with open(yol, encoding="utf-8", errors="replace") as dosya:
                metin = dosya.read(64 * 1024)
        except OSError:
            continue
        for satir in metin.splitlines():
            satir = satir.split("#", 1)[0].strip()
            if satir.startswith(("deb ", "deb-src ")):
                parcalar = [p for p in satir.split() if "://" in p]
            elif satir.lower().startswith("uris:"):
                parcalar = satir.split(":", 1)[1].split()
            else:
                continue
            for uri in parcalar:
                eslesme = re.match(r"^(https?)://([a-z0-9.-]+)(?::(\d{1,5}))?(/|$)", uri.lower())
                if not eslesme or not eslesme[2].endswith(DEPO_SONEKLERI):
                    continue
                kapi = int(eslesme[3]) if eslesme[3] else (443 if eslesme[1] == "https" else 80)
                if (eslesme[2], kapi) not in adresler:
                    adresler.append((eslesme[2], kapi))
    return adresler[:ADRES_EN_COK]
