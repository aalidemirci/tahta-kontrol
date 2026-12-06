"""ETAP güncellemesi (0.23.0, kural 40): kurulum sürerken kapatmayı bekletme, ağsız durum raporu, envanter paket listesi,
tanılamanın depo denetimi ve paneldeki gösterim. Ajan ETAP'ı GÜNCELLEMEZ; bütün okumalar sahte kökte ve sahte komutla
yapılır. Veriler UYDURMADIR.
"""

from __future__ import annotations

import gzip
import os
import threading
import time

import pytest
from yardimci import bekle, gir, kimlik, kullanici_ekle, kur_ve_gir, tahta_ekle

from tahta_ajan import envanter as ajan_envanter
from tahta_ajan import etap_guncelleme as eg
from tahta_ajan import sistem, tani
from tahta_sunucu import envanter as sunucu_envanter
from tahta_sunucu import etap_guncelleme as seg


def yaz(kok, goreli: str, metin: str | bytes):
    yol = os.path.join(str(kok), *goreli.split("/"))
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    if isinstance(metin, bytes):
        with open(yol, "wb") as f:
            f.write(metin)
    else:
        with open(yol, "w", encoding="utf-8", newline="\n") as f:
            f.write(metin)
    return yol


# ---- kurulum sürüyor mu? -------------------------------------------------------------------------------
def test_proc_locks_aygit_onaltilik_inode_onluk_okunur():
    metin = (
        "1: POSIX  ADVISORY  WRITE 1234 08:02:131090 0 EOF\n"
        "1: -> POSIX  ADVISORY  WRITE 1240 08:02:131090 0 EOF\n"
        "2: FLOCK  ADVISORY  WRITE 99 00:1a:77 0 EOF\n"
        "bozuk satır\n"
    )
    assert eg.tutulan_kilitler(metin) == {(8, 2, 131090), (0, 26, 77)}


def test_kilit_tutuluyor_dpkg_kilidinin_kimligiyle_eslesir(tmp_path, monkeypatch):
    proc = tmp_path / "proc"
    yaz(proc, "locks", "1: POSIX  ADVISORY  WRITE 1234 08:02:131090 0 EOF\n")
    monkeypatch.setattr(eg, "_kilit_kimlikleri", lambda kok: {(8, 2, 131090)})
    assert eg.kilit_tutuluyor(str(tmp_path), str(proc)) is True
    monkeypatch.setattr(eg, "_kilit_kimlikleri", lambda kok: {(8, 2, 5)})
    assert eg.kilit_tutuluyor(str(tmp_path), str(proc)) is False
    monkeypatch.setattr(eg, "_kilit_kimlikleri", lambda kok: set())  # kilit dosyası yok (ETAP değil)
    assert eg.kilit_tutuluyor(str(tmp_path), str(proc)) is False


def surec(proc, pid, comm="dpkg", uid="0\t0\t0\t0", durum="S (sleeping)", argv=("dpkg", "--configure", "-a")):
    yaz(proc, f"{pid}/comm", comm + "\n")
    yaz(proc, f"{pid}/status", f"Name:\t{comm}\nState:\t{durum}\nUid:\t{uid}\nGid:\t0\t0\t0\t0\n")
    if argv is not None:
        yaz(proc, f"{pid}/cmdline", "\0".join(argv) + "\0")


def test_dpkg_sureci_yalniz_tam_adla_sayilir(tmp_path):
    proc = tmp_path / "proc"
    surec(proc, 10, comm="dpkg-query")
    surec(proc, 11, comm="dpkg-deb")
    yaz(proc, "self/comm", "dpkg\n")  # sayısal olmayan girdi atlanır
    assert eg.dpkg_calisiyor(str(proc)) is False
    surec(proc, 12)
    assert eg.dpkg_calisiyor(str(proc)) is True


def test_dpkg_sureci_kok_olmali_zombi_ve_salt_okur_sayilmaz(tmp_path):
    proc = str(tmp_path / "proc")
    # Süreç adını her kullanıcı değiştirebilir (echo -n dpkg > /proc/self/comm): kök olmayan "dpkg" kapatmayı
    # bekletemez (inceleme bulgusu; kök olmayan dpkg zaten kurulum yapamaz).
    surec(proc, 20, uid="1000\t1000\t1000\t1000")
    surec(proc, 21, uid="1000\t0\t0\t0")  # gerçek kimlik kök değil
    yaz(proc, "22/comm", "dpkg\n")  # status okunamıyor: kök olduğu doğrulanamaz
    surec(proc, 23, durum="Z (zombie)")
    # Kendi raporumuz ve apt-get'in salt okur dpkg çağrıları kurulum sayılmaz.
    surec(proc, 24, argv=("dpkg", "--print-foreign-architectures"))
    surec(proc, 25, argv=("/usr/bin/dpkg", "--audit"))
    surec(proc, 26, argv=("dpkg", "--compare-versions", "1.0", "lt", "2.0"))
    surec(proc, 27, argv=("dpkg", "--assert-multi-conf-ver"))
    assert eg.dpkg_calisiyor(proc) is False
    surec(proc, 28, argv=("dpkg", "--status-fd", "3", "--no-triggers", "--unpack", "/var/cache/apt/a.deb"))
    assert eg.dpkg_calisiyor(proc) is True
    os.remove(os.path.join(proc, "28", "cmdline"))  # komut satırı okunamayan kök dpkg temkinle sayılır
    assert eg.dpkg_calisiyor(proc) is True
    assert eg.salt_okur_mu("dpkg\0-l\0eta-*\0") is True and eg.salt_okur_mu("dpkg\0") is False
    assert eg.salt_okur_mu("dpkg\0-i\0x.deb\0") is False
    # apt temel komuta DPkg::Options'ı ekler (otomatik güncelleme ayarlarında yaygın): değiştiriciler eylem sayılmaz.
    assert eg.salt_okur_mu("dpkg\0--force-confdef\0--force-confold\0--print-foreign-architectures\0") is True
    assert eg.salt_okur_mu("dpkg\0--root\0/x\0--admindir=/y\0-l\0") is True
    assert eg.salt_okur_mu("dpkg\0--force-confdef\0--status-fd\0" "12\0--configure\0-a\0") is False
    assert eg.salt_okur_mu("dpkg\0--force-confdef\0") is False  # eylem yok: temkinle kurulum


def test_suruyor_hicbir_kosulda_hata_firlatmaz(tmp_path, monkeypatch):
    assert eg.suruyor(str(tmp_path / "yok"), str(tmp_path / "yok")) is False

    def patla(*_):
        raise RuntimeError("beklenmedik")

    monkeypatch.setattr(eg, "kilit_tutuluyor", patla)
    assert eg.suruyor(str(tmp_path), str(tmp_path)) is False


# ---- rapor --------------------------------------------------------------------------------------------
APT_CONFIG = 'APT "";\nAPT::Periodic "";\nAPT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n'
PAKETLER = (
    "base-files\t12.4+pardus23.4.3+etap23.4.3\tii \n"
    "unattended-upgrades\t2.9.1+nmu3\tii \n"
    "eta-unattended-upgrade\t1.0.0\tii \n"
)
SIMULASYON = (
    "Reading package lists...\nInst eta-ornek [1.0] (1.1 yirmiuc [all])\nInst libornek1 [2.0] (2.1 guvenlik [amd64])\n"
    "Conf eta-ornek (1.1 yirmiuc [all])\n"
)


YARIM_SORGUSU = ["dpkg-query", "-W", "-f", "${db:Status-Abbrev}\n"]


def sahte_calistir(paketler=PAKETLER, ayar=APT_CONFIG, sim=SIMULASYON, durumlar="ii \nii \nrc \nhi \n", kayit=None,
                   ayar_kodu=0):  # fmt: skip
    def calistir(komut, zaman_asimi=8):
        if kayit is not None:
            kayit.append(list(komut))
        if komut == YARIM_SORGUSU:
            return (0, durumlar) if durumlar is not None else (None, "dpkg-query yok")
        if komut[0] == "dpkg-query":
            return 0, paketler
        if komut[:2] == ["apt-config", "dump"]:
            return ayar_kodu, ayar
        if "apt-get" in komut:
            return (0, sim) if sim is not None else (100, "E: kilit")
        raise AssertionError(komut)  # `dpkg --audit` artık çağrılmaz (dpkg adlı süreç "kurulum" sayılırdı)

    return calistir


def test_otomatik_guncelleme_durumu():
    assert eg.otomatik_durumu(False, {"Unattended-Upgrade": "1"}) == "yok"
    assert eg.otomatik_durumu(True, eg.periodic_ayarlari(APT_CONFIG)) == "acik"
    assert eg.otomatik_durumu(True, {"Unattended-Upgrade": "0"}) == "kapali"
    assert eg.otomatik_durumu(True, {}) == "kapali"
    assert eg.otomatik_durumu(True, {"Unattended-Upgrade": "always"}) == "acik"
    assert eg.otomatik_durumu(True, {"Enable": "0", "Unattended-Upgrade": "1"}) == "kapali"


def test_son_guncelleme_yalniz_upgrade_kaydi_sayilir():
    eski = "Start-Date: 2026-10-01  10:00:00\nCommandline: apt-get install x\nInstall: x:amd64 (1)\nEnd-Date: 2026-10-01\n"
    yeni = (
        "Start-Date: 2026-11-20  09:00:00\nUpgrade: eta-ornek:amd64 (1.0, 1.1)\nEnd-Date: 2026-11-20\n\n"
        "Start-Date: 2026-11-25  09:00:00\nRemove: y:amd64 (1)\nEnd-Date: 2026-11-25\n"
    )
    assert eg.son_guncelleme_tarihi([eski]) is None
    assert eg.son_guncelleme_tarihi([eski, yeni]) == "2026-11-20"


def test_durum_sahte_kokte_ve_paket_adi_tasimaz(tmp_path):
    kok = str(tmp_path)
    yaz(kok, "var/log/apt/history.log", "Start-Date: 2026-11-28  08:00:00\nUpgrade: a:amd64 (1, 2)\n")
    yaz(kok, "var/log/apt/history.log.1.gz", gzip.compress(b"Start-Date: 2026-11-30  08:00:00\nUpgrade: b:amd64 (1, 2)\n"))
    yaz(kok, "var/log/apt/baska.log", "Start-Date: 2026-12-01  08:00:00\nUpgrade: c:amd64 (1, 2)\n")  # okunmaz
    liste = yaz(kok, "var/lib/apt/lists/depo.etap.org.tr_etap_dists_yirmiuc_InRelease", "x")
    os.utime(liste, (1_000_000, 1_000_000))
    os.makedirs(os.path.join(kok, "var/lib/dpkg/updates"))
    komutlar: list = []
    d = eg.durum(kok, sahte_calistir(kayit=komutlar), simdi=1_000_000 + 5 * 3600 + 10)
    assert d == {
        "oto": "acik", "eta_oto": True, "son_guncelleme": "2026-11-30", "liste_yasi_saat": 5, "liste_kaynak": "depo",
        "bekleyen": 2, "yarim": False, "base_files": "12.4+pardus23.4.3+etap23.4.3",
    }  # fmt: skip
    metin = repr(d)
    assert "eta-ornek" not in metin and "libornek" not in metin and kok not in metin
    # Benzetim kilit almaz, önbellek yazmaz; hiçbir komut ağa çıkmaz ya da paket kurmaz.
    apt = next(k for k in komutlar if "apt-get" in k)
    assert "-s" in apt and "Debug::NoLocking=1" in apt and "Dir::Cache::pkgcache=" in apt
    assert not any(a in k for k in komutlar for a in ("update", "install", "upgrade", "-y"))
    assert not any("dpkg" in k for k in komutlar)  # `dpkg` adlı süreç başlatılmaz (kurulum sayılırdı)


def test_liste_yasi_tazeleme_damgasindan_depo_yayini_yalniz_ust_sinir(tmp_path):
    kok = str(tmp_path)
    liste = yaz(kok, "var/lib/apt/lists/depo.etap.org.tr_etap_dists_yirmiuc_InRelease", "x")
    os.utime(liste, (1_000_000, 1_000_000))  # deponun yayını (apt sunucunun Last-Modified'ını yazar)
    assert eg.liste_yasi(kok, 1_000_000 + 240 * 3600) == (240, "depo")
    damga = yaz(kok, "var/lib/apt/periodic/update-success-stamp", "")
    os.utime(damga, (1_000_000 + 239 * 3600, 1_000_000 + 239 * 3600))  # dün tazelendi, depo değişmemiş (304)
    assert eg.liste_yasi(kok, 1_000_000 + 240 * 3600) == (1, "damga")
    os.utime(damga, (900_000, 900_000))  # damga eski, depo yayını daha yeni: yaş üst sınırdır
    assert eg.liste_yasi(kok, 1_000_000 + 240 * 3600) == (240, "depo")
    assert eg.liste_yasi(str(tmp_path / "bos"), 0) == (None, None)
    # update-stamp başarısız tazelemede de yazılır (apt-get update ağsızken 0 döner): damga sayılmaz.
    os.remove(damga)
    yaz(kok, "var/lib/apt/periodic/update-stamp", "")
    assert eg.liste_yasi(kok, time.time())[1] == "depo"


def test_durum_yarim_ve_okunamayan_alanlar(tmp_path):
    kok = str(tmp_path)
    yaz(kok, "var/lib/dpkg/updates/0003", "")
    d = eg.durum(kok, sahte_calistir(sim=None, durumlar=None))
    assert d["yarim"] is True and d["bekleyen"] is None and d["son_guncelleme"] is None and d["liste_yasi_saat"] is None
    assert d["liste_kaynak"] is None
    os.remove(os.path.join(kok, "var/lib/dpkg/updates/0003"))
    assert eg.durum(kok, sahte_calistir(durumlar=None))["yarim"] is None
    # Gerçek durum harfi (İKİNCİ harf): açılmış, yarım yapılandırılmış, tetik bekliyor; ya da "yeniden kurulmalı".
    for durum in ("iU ", "iF ", "iH ", "iW ", "it ", "iiR"):
        assert eg.durum(kok, sahte_calistir(durumlar=f"ii \n{durum}\n"))["yarim"] is True, durum
    assert eg.durum(kok, sahte_calistir())["yarim"] is False  # ii, rc, hi olağandır
    # dpkg-query çıktısı yoksa (ETAP değil) otomatik güncelleme bilinmez; paket yoksa "yok".
    assert eg.durum(kok, sahte_calistir(paketler=""))["oto"] is None
    d = eg.durum(kok, sahte_calistir(paketler="base-files\t12.4\tii \n"))
    assert d["oto"] == "yok" and d["eta_oto"] is False and d["base_files"] == "12.4"

    def patlayan(komut, zaman_asimi=8):
        raise OSError("yok")

    assert eg.durum(kok, patlayan)["oto"] is None  # hata fırlatmaz


def test_paket_durumu_ikinci_harften_ayar_okunamazsa_bilinmez(tmp_path):
    kok = str(tmp_path)
    tutulan = "base-files\t12.4\tii \nunattended-upgrades\t2.9\thi \neta-unattended-upgrade\t1.0\trc \n"
    d = eg.durum(kok, sahte_calistir(paketler=tutulan))
    assert d["oto"] == "acik" and d["eta_oto"] is False  # tutulan (hold) kurulu; kaldırılmış (rc) değil
    # apt-config hata verirse (bozuk apt.conf.d, zaman aşımı) "kapalı" değil "okunamadı".
    assert eg.durum(kok, sahte_calistir(ayar_kodu=100))["oto"] is None
    assert eg.durum(kok, sahte_calistir(ayar_kodu=None))["oto"] is None


def test_bozuk_sikistirilmis_gecmis_yalniz_kendini_bos_sayar(tmp_path, monkeypatch):
    import zlib

    kok = str(tmp_path)
    yaz(kok, "var/log/apt/history.log", "Start-Date: 2026-11-28  08:00:00\nUpgrade: a:amd64 (1, 2)\n")
    yaz(kok, "var/log/apt/history.log.1.gz", gzip.compress(b"Start-Date: 2026-11-30  08:00:00\nUpgrade: b:amd64 (1)\n"))

    def zlib_hatasi(*_a, **_k):  # bozuk deflate verisi: zlib.error OSError'ın alt sınıfı değildir
        raise zlib.error("Error -3 while decompressing data")

    monkeypatch.setattr(eg.gzip, "open", zlib_hatasi)
    assert eg.durum(kok, sahte_calistir())["son_guncelleme"] == "2026-11-28"  # sağlam dosyanın tarihi kaybolmaz


def test_bekleyen_sayisi_cikti_kesilmeden_sayilir(monkeypatch):
    # sistem.calistir çıktıyı 6000 karakterde keser; aylarca güncellenmemiş tahtada sayı ~30'da kalıyordu.
    satirlar = "".join(f"Inst paket{i:03d} [1.0] (1.1 yirmiuc [amd64])\nConf paket{i:03d} (1.1 yirmiuc [amd64])\n"
                       for i in range(500))  # fmt: skip

    class Sonuc:
        returncode = 0
        stdout = "Reading package lists...\n" + satirlar
        stderr = ""

    monkeypatch.setattr(sistem.subprocess, "run", lambda *a, **k: Sonuc())
    assert eg.bekleyen_sayisi(sistem.calistir) < 500  # kesilen yol: yanlış sayı
    assert eg.bekleyen_sayisi(sistem.calistir_tam) == 500
    from tahta_ajan import servis as servis_mod

    assert "sistem.calistir_tam" in open(servis_mod.__file__, encoding="utf-8").read()
    assert len(sistem.calistir_tam(["x"])[1]) > 6000 and len(sistem.calistir(["x"])[1]) == 6000


def test_depo_adresleri_tahtanin_kaynaklarindan(tmp_path):
    kok = str(tmp_path)
    yaz(kok, "etc/apt/sources.list", "# deb http://eski.ornek.org/ x\ndeb http://depo.etap.org.tr/etap yirmiuc main\n")
    yaz(kok, "etc/apt/sources.list.d/guvenlik.list", "deb [arch=amd64] http://depo.etap.org.tr/etap yirmiuc-deb main\n")
    yaz(kok, "etc/apt/sources.list.d/pardus.sources", "Types: deb\nURIs: https://depo.pardus.org.tr/pardus\nSuites: x\n")
    yaz(kok, "etc/apt/sources.list.d/baska.list", "deb http://ornek.com/depo x main\ndeb http://depo.etap.org.tr:8080/e x m\n")
    assert eg.depo_adresleri(kok) == [("depo.etap.org.tr", 80), ("depo.etap.org.tr", 8080), ("depo.pardus.org.tr", 443)]
    assert eg.depo_adresleri(str(tmp_path / "bos")) == []


def test_tanilama_depoyu_tahtanin_adresinden_dener(monkeypatch):
    denenen = []
    monkeypatch.setattr(tani, "_erisim", lambda m, p, zaman_asimi=3: denenen.append((m, p)) or m == "1.1.1.1")
    monkeypatch.setattr(tani.etap_guncelleme, "depo_adresleri", lambda kok="/": [])
    sonuc, ayrinti = tani._depo()
    assert denenen[0] == ("depo.etap.org.tr", 80) and "depo.pardus.org.tr" not in ayrinti
    assert "erişilemiyor" in ayrinti and "genel internet: var" in ayrinti


# ---- envanter paket listesi ---------------------------------------------------------------------------
def test_envanter_paket_listesi_oncelikli_ve_sinir_uc_yerde_ayni():
    cikti = "".join(f"eta-a{i:03d} 1.0\n" for i in range(80)) + "base-files 12.4+etap23.4\nzlib 1\neta-touchdrv 0.5.1\n"
    secilen = sistem.etap_paket_sec(cikti)
    assert secilen[:2] == ["base-files 12.4+etap23.4", "eta-touchdrv 0.5.1"]
    assert len(secilen) == 60 and "zlib 1" not in secilen
    assert sistem.ETAP_PAKET_EN_COK == ajan_envanter.ETAP_PAKET_EN_COK == sunucu_envanter.ETAP_PAKET_EN_COK == 60
    env = ajan_envanter.topla({"etap_paketleri": secilen})
    assert len(env["etap_paketleri"]) == 60
    assert len(sunucu_envanter.gorunum(__import__("json").dumps(env))["etap_paketleri"]) == 60
    # Sorgu durum harfini de okur: kaldırılmış ama yapılandırması kalmış (rc) paket kurulu gösterilmez.
    durumlu = "ii \tbase-files 12.4+etap23.4\nrc \tunattended-upgrades 2.9\nhi \teta-touchdrv 0.5.1\n"
    assert sistem.etap_paket_sec(durumlu) == ["base-files 12.4+etap23.4", "eta-touchdrv 0.5.1"]
    assert "${db:Status-Abbrev}" in sistem.ETAP_PAKET_SORGUSU[-1]


# ---- servis: kapatma bekletilir ------------------------------------------------------------------------
@pytest.fixture
def servis(tmp_path, monkeypatch):
    monkeypatch.setenv("TAHTA_AJAN_DIZIN", str(tmp_path / "ayar"))
    monkeypatch.setenv("TAHTA_AJAN_DURUM", str(tmp_path / "durum"))
    from tahta_ajan import servis as servis_mod

    durum = {"suruyor": True, "guc": []}
    monkeypatch.setattr(servis_mod.etap_guncelleme, "suruyor", lambda kok="/", proc="/proc": durum["suruyor"])
    monkeypatch.setattr(servis_mod.sistem, "kapat", lambda: durum["guc"].append("kapat") or (True, "benzetim"))
    monkeypatch.setattr(servis_mod.sistem, "yeniden_baslat", lambda: durum["guc"].append("yeniden") or (True, "b"))
    monkeypatch.setattr(servis_mod.sistem, "etkin_oturum", lambda: {"sinif": "ogretmen", "tur": "x11"})
    s = servis_mod.Servis()
    s.gelen = []
    s.ekranlar[1] = {"gonder": s.gelen.append, "bilgi": {"arayuz": "gtk3"}}
    s.bildir = lambda: None
    s.zamanlanan = []
    s.zamanla = lambda sn, is_: s.zamanlanan.append((sn, is_))
    s.arka_plan = lambda is_: is_()
    s.etap_calistir = sahte_calistir()
    s.etap_kok = str(tmp_path / "kok")
    return s, durum, servis_mod


def zamanlananlari_calistir(s):
    bekleyen, s.zamanlanan = s.zamanlanan, []
    for _, is_ in bekleyen:
        is_()


def test_panel_kapatmasi_kurulum_surerken_bekletilir_bitince_uygulanir(servis, monkeypatch):
    s, durum, servis_mod = servis
    basarili, cikti = s.komut_uygula({"tur": "kapat", "veri": {}})
    assert basarili and "paket kuruluyor" in cikti and "uygulanmaz" in cikti  # söz verilmez
    assert durum["guc"] == [] and s.guc_bekleyen["eylem"] == "kapat"
    assert s.gorunum()["guncelleme_bekliyor"] == {"eylem": "kapat"}
    assert s.durum_ozeti(env={})["etap_guncelleme"]["guc_bekliyor"] == "kapat"
    # Sürdükçe uygulanmaz; bitince GUC_ERTELEME_BOS_SN boyunca kesintisiz "sürmüyor" görülmeli.
    saat = [1000.0]
    monkeypatch.setattr(servis_mod.time, "monotonic", lambda: saat[0])
    s.guc_bekleyen["baslangic"] = saat[0]
    s._guc_bekleyen_denetle()
    durum["suruyor"] = False
    s._guc_bekleyen_denetle()
    saat[0] += 5
    durum["suruyor"] = True  # yeni paket başladı: sayaç sıfırlanır
    s._guc_bekleyen_denetle()
    durum["suruyor"] = False
    s._guc_bekleyen_denetle()
    saat[0] += servis_mod.GUC_ERTELEME_BOS_SN - 1
    s._guc_bekleyen_denetle()
    assert s.guc_bekleyen is not None and s.zamanlanan == []
    saat[0] += 1
    s._guc_bekleyen_denetle()
    assert s.guc_bekleyen is None and any("bitti" in o for o in s.olaylar)
    zamanlananlari_calistir(s)
    assert durum["guc"] == ["kapat"]


def test_uygulama_aninda_yeniden_denetlenir(servis):
    s, durum, _ = servis
    durum["suruyor"] = False
    basarili, cikti = s.komut_uygula({"tur": "yeniden_baslat", "veri": {}})
    assert basarili and "üç saniye" in cikti
    durum["suruyor"] = True  # üç saniye içinde kurulum başladı
    zamanlananlari_calistir(s)
    assert durum["guc"] == [] and s.guc_bekleyen["eylem"] == "yeniden_baslat"
    # Bekleyen yeniden başlatmanın üstüne gelen kapatma onu ezer.
    s.komut_uygula({"tur": "kapat", "veri": {}})
    assert s.guc_bekleyen["eylem"] == "kapat"


def test_otuz_dakikada_bitmezse_uygulanmaz(servis, monkeypatch):
    s, durum, servis_mod = servis
    # Saat sabit tam değerden başlar: gerçek monotonic'ten (ör. 450.075282468) türetilen `(a + 1800) - a` kayan noktada
    # 1799.999… çıkıp sınırı tutturmuyordu (CI, 06.12.2026; sonuç makinenin açık kalma süresine bağlıydı).
    saat = [5000.0]
    monkeypatch.setattr(servis_mod.time, "monotonic", lambda: saat[0])
    s.komut_uygula({"tur": "kapat", "veri": {}})
    saat[0] += servis_mod.GUC_ERTELEME_EN_UZUN_SN
    s._guc_bekleyen_denetle()
    assert s.guc_bekleyen is None and durum["guc"] == [] and s.zamanlanan == []
    assert any("30 dakikada bitmedi" in o for o in s.olaylar)


def test_acil_yayin_ve_vazgec_bekleyen_kapatmayi_dusurur(servis):
    s, durum, _ = servis
    s.komut_uygula({"tur": "kapat", "veri": {}})
    s.ekran_mesaji(1, {"tur": "kapatma_iptal"})
    assert s.guc_bekleyen is None and any("tahtadan iptal" in o for o in s.olaylar)
    s.komut_uygula({"tur": "yeniden_baslat", "veri": {}})
    s._acil_isle({"id": 7, "tur": "tatbikat", "baslik": "Tatbikat", "metin": "", "kalan_sn": 600})
    assert s.guc_bekleyen is None and durum["guc"] == []


def test_uyari_suresi_dolan_kapatma_ve_yuzer_dugme_de_bekletilir(servis):
    s, durum, servis_mod = servis
    s._guc_uygula("kapat", "uyarı süresi doldu")
    assert durum["guc"] == [] and s.guc_bekleyen["eylem"] == "kapat"
    s.guc_bekleyen = None
    s._yanit_isle({"ayar": {"dugme": {"acik": True, "islemler": ["kapat"]}}})
    basarili, metin = s.dugme_islemi("kapat")
    assert basarili and metin == servis_mod.ILETI_GUC_ERTELENDI["kapat"] and durum["guc"] == []


def test_acil_ya_da_sinavda_kurulum_surerken_kapatma_bastan_uygulanmadi_der(servis, monkeypatch):
    # Bekletilen eylem acil/sınavda zaten düşer: panel "kapanacak" sanmasın (inceleme bulgusu).
    s, durum, servis_mod = servis
    s._acil_isle({"id": 3, "tur": "acil", "baslik": "Acil", "metin": "", "kalan_sn": 600})
    basarili, cikti = s.komut_uygula({"tur": "kapat", "veri": {}})
    assert basarili and "acil yayın sürüyor" in cikti and "uygulanmadı" in cikti
    assert s.guc_bekleyen is None and durum["guc"] == [] and any("uygulanmadı" in o for o in s.olaylar)
    s.acil = None
    monkeypatch.setattr(s, "sinav_ekrani_acik", lambda: True)
    basarili, cikti = s.komut_uygula({"tur": "yeniden_baslat", "veri": {}})
    assert "sınav sürüyor" in cikti and s.guc_bekleyen is None
    # Kurulum yokken panelin uyarısız kapatması eskisi gibi her durumda uygulanır.
    durum["suruyor"] = False
    assert "üç saniye" in s.komut_uygula({"tur": "kapat", "veri": {}})[1]


def test_yeniden_bekletilen_eylem_ozgun_baslangici_korur(servis, monkeypatch):
    s, durum, servis_mod = servis
    saat = [5000.0]
    monkeypatch.setattr(servis_mod.time, "monotonic", lambda: saat[0])
    s.komut_uygula({"tur": "kapat", "veri": {}})
    durum["suruyor"] = False
    s._guc_bekleyen_denetle()
    saat[0] += servis_mod.GUC_ERTELEME_BOS_SN
    s._guc_bekleyen_denetle()
    assert s.guc_bekleyen is None and len(s.zamanlanan) == 1
    durum["suruyor"] = True  # üç saniyelik arada yeni adım başladı (ör. autoremove)
    saat[0] += 3
    zamanlananlari_calistir(s)
    assert s.guc_bekleyen["baslangic"] == 5000.0  # 30 dk sınırı baştan başlamaz
    saat[0] = 5000.0 + servis_mod.GUC_ERTELEME_EN_UZUN_SN
    s._guc_bekleyen_denetle()
    assert s.guc_bekleyen is None and durum["guc"] == []


def test_bekletilen_kapatma_servis_yeniden_baslasa_da_ayni_acilista_surer(servis, monkeypatch):
    s, durum, servis_mod = servis
    monkeypatch.setattr(servis_mod.sistem, "acilis_kimligi", lambda: "acilis-1")
    s.acilis = "acilis-1"
    s.komut_uygula({"tur": "kapat", "veri": {}})
    kayit = servis_mod.ayar.durum_oku()["guc_bekleyen"]
    assert kayit["eylem"] == "kapat" and kayit["acilis"] == "acilis-1"
    yeni = servis_mod.Servis()  # ajan güncellemesinde postinst servisi yeniden başlatır
    assert yeni.guc_bekleyen["eylem"] == "kapat" and any("bekletilen kapatma sürüyor" in o for o in yeni.olaylar)
    assert time_yakin(yeni.guc_bekleyen["baslangic"], servis_mod.time.monotonic())
    # Başka açılışta (tahta yeniden açıldı) ya da 30 dk dolmuşsa geri yüklenmez.
    monkeypatch.setattr(servis_mod.sistem, "acilis_kimligi", lambda: "acilis-2")
    assert servis_mod.Servis().guc_bekleyen is None
    monkeypatch.setattr(servis_mod.sistem, "acilis_kimligi", lambda: "acilis-1")
    eski = dict(kayit, duvar=kayit["duvar"] - servis_mod.GUC_ERTELEME_EN_UZUN_SN)
    assert servis_mod._guc_bekleyen_coz(eski, "acilis-1") is None
    assert servis_mod._guc_bekleyen_coz(dict(kayit, eylem="sil"), "acilis-1") is None
    assert servis_mod._guc_bekleyen_coz(kayit, "") is None
    # Vazgeç kaydı da temizler.
    s.ekran_mesaji(1, {"tur": "kapatma_iptal"})
    assert servis_mod.ayar.durum_oku()["guc_bekleyen"] is None


def time_yakin(a, b, pay=5.0):
    return abs(a - b) < pay


def test_rapor_okunurken_kurulum_baslarsa_sonuc_atilir_bitince_yeniden_okunur(servis, monkeypatch):
    s, durum, servis_mod = servis
    durum["suruyor"] = False
    s._baslangic_mono -= servis_mod.ETAP_DURUM_ILK_SN
    temel = sahte_calistir(durumlar="ii \niU \n")  # dpkg çalışırken paketler "açılmış" görünür

    def calistir(komut, zaman_asimi=8):
        if "apt-get" in komut:
            durum["suruyor"] = True  # benzetim sürerken unattended-upgrades başladı
        return temel(komut, zaman_asimi)

    s.etap_calistir = calistir
    s.durum_ozeti(env={})
    assert s._etap_durum is None  # geçiş hali "yarım kurulum" diye saklanmadı
    durum["suruyor"] = False
    s.etap_calistir = sahte_calistir()
    s.durum_ozeti(env={})
    assert s._etap_durum["yarim"] is False
    # Kurulum (ya da onarım) bitince 6 saat beklenmeden yeniden okunur.
    s._etap_durum["bekleyen"] = 99
    durum["suruyor"] = True
    s.durum_ozeti(env={})
    durum["suruyor"] = False
    s.durum_ozeti(env={})
    assert s._etap_durum["bekleyen"] == 2


def test_yarim_rapor_kisa_aralikla_yenilenir(servis, monkeypatch):
    s, durum, servis_mod = servis
    durum["suruyor"] = False
    s._baslangic_mono -= servis_mod.ETAP_DURUM_ILK_SN
    s.etap_calistir = sahte_calistir(durumlar="iF \n")
    s.durum_ozeti(env={})
    assert s._etap_durum["yarim"] is True
    s.etap_calistir = sahte_calistir()
    s._etap_durum_zaman -= servis_mod.ETAP_DURUM_YARIM_YENILE_SN
    s.durum_ozeti(env={})
    assert s._etap_durum["yarim"] is False


def test_yarim_surerken_kisa_yenileme_yalniz_yarim_denetler(servis):
    s, durum, servis_mod = servis
    durum["suruyor"] = False
    s._baslangic_mono -= servis_mod.ETAP_DURUM_ILK_SN
    s.etap_calistir = sahte_calistir(durumlar="iF \n")
    s.durum_ozeti(env={})
    assert s._etap_durum["yarim"] is True
    # Yarım günlerce sürebilir: 10 dk'da bir apt benzetimi ve geçmiş YENİDEN okunmaz, yalnız dpkg-query.
    komutlar: list = []
    s.etap_calistir = sahte_calistir(durumlar="iF \n", kayit=komutlar)
    for _ in range(3):
        s._etap_durum_zaman -= servis_mod.ETAP_DURUM_YARIM_YENILE_SN
        if s._etap_yarim_zaman is not None:
            s._etap_yarim_zaman -= servis_mod.ETAP_DURUM_YARIM_YENILE_SN
        s.durum_ozeti(env={})
    assert len(komutlar) == 3 and all(k == YARIM_SORGUSU for k in komutlar)
    assert s._etap_durum["yarim"] is True
    # Hemen ardından yeniden bakılmaz (son hafif denetim 10 dk'yı saymaya başlattı).
    komutlar.clear()
    s.durum_ozeti(env={})
    assert komutlar == []


def test_okuma_surerken_baslayip_biten_kurulum_sonucu_bayatlatmaz(servis):
    s, durum, servis_mod = servis
    durum["suruyor"] = False
    s._baslangic_mono -= servis_mod.ETAP_DURUM_ILK_SN
    bekleyen_isler: list = []
    s.arka_plan = bekleyen_isler.append  # okuma "sürüyor": iş henüz çalışmadı
    s.durum_ozeti(env={})
    assert len(bekleyen_isler) == 1
    durum["suruyor"] = True  # okuma sürerken kurulum başladı ...
    s.durum_ozeti(env={})
    durum["suruyor"] = False  # ... ve okuma bitmeden bitti
    s.durum_ozeti(env={})
    s.etap_calistir = sahte_calistir()
    bekleyen_isler.pop()()  # okuma şimdi biter: kurulum öncesi sayılar atılır
    assert s._etap_durum is None and s._etap_durum_zaman is None
    s.durum_ozeti(env={})
    bekleyen_isler.pop()()
    assert s._etap_durum["bekleyen"] == 2


def test_tanilama_erisim_ad_cozumlemesini_sinirlar(monkeypatch):
    olay = threading.Event()
    monkeypatch.setattr(tani.socket, "getaddrinfo", lambda *a, **k: olay.wait(5) or [])
    baslangic = time.monotonic()
    assert tani._erisim("depo.etap.org.tr", 80, zaman_asimi=0.2) is False
    assert time.monotonic() - baslangic < 2
    olay.set()


def test_tanilama_servisin_onbellegini_kullanir_apt_calistirmaz(monkeypatch):
    monkeypatch.setattr(tani.etap_guncelleme, "durum", lambda *a, **k: pytest.fail("tanılama rapor okumamalı"))
    monkeypatch.setattr(tani.etap_guncelleme, "suruyor", lambda *a, **k: pytest.fail("önbellek yeter"))
    sonuc, metin = tani._etap_guncellemesi({"suruyor": False, "okundu": False})
    assert "henüz okunmadı" in metin
    rapor = {"suruyor": False, "okundu": True, "oto": "acik", "eta_oto": True, "son_guncelleme": "2026-11-30",
             "liste_yasi_saat": 3, "liste_kaynak": "damga", "bekleyen": 4, "yarim": True, "base_files": "12.4"}  # fmt: skip
    sonuc, metin = tani._etap_guncellemesi(rapor)
    assert sonuc == tani.UYARI and "3 saat önce tazelendi" in metin and "bekleyen 4" in metin
    assert "kuruluyor" in tani._etap_guncellemesi({"suruyor": True})[1]
    assert "en yeni depo yayını" in tani._etap_guncellemesi(dict(rapor, liste_kaynak="depo"))[1]


def test_bekci_bir_turun_hatasiyla_durmaz(servis, monkeypatch):
    s, _, _ = servis
    turlar = []

    def tur():
        turlar.append(1)
        raise TypeError("'NoneType' object is not subscriptable")

    class Dur:
        kalan = 3

        def wait(self, _sn):
            self.kalan -= 1
            return self.kalan < 0

    monkeypatch.setattr(s, "_bekci_turu", tur)
    s.dur = Dur()
    s._bekci()
    assert len(turlar) == 3


def test_ekran_yoklama_acikken_kilitli_tahtada_da_guncelleme_sayfasini_cizer():
    from pathlib import Path

    from tahta_ajan import ekran

    kaynak = Path(ekran.__file__).read_text(encoding="utf-8")
    dal = kaynak.split('elif guncelleme and (not durum.get("kilitli") or yoklama):', 1)
    assert len(dal) == 2, "güncelleme dalı kapatma uyarısının kuralını izlemeli (yoklama açıkken de görünür)"
    assert 'self._goster(kilit=bool(durum.get("kilitli")))' in dal[1].split("elif ", 1)[0]


def test_kurulum_surerken_ajan_guncellemesi_kurulmaz(servis):
    s, _, servis_mod = servis
    s.istemci = None  # indirmeye hiç geçilmez
    assert s._guncelle({"surum": "9.9.9", "sha256": "ab"}) == (False, servis_mod.ILETI_GUNCELLEME_SURUYOR)


def test_rapor_acilistan_sonra_arka_planda_okunur_kurulum_surerken_okunmaz(servis, monkeypatch):
    s, durum, servis_mod = servis
    ozet = s.durum_ozeti(env={})["etap_guncelleme"]
    assert ozet == {"suruyor": True, "guc_bekliyor": None, "okundu": False}
    s._baslangic_mono -= servis_mod.ETAP_DURUM_ILK_SN
    assert s.durum_ozeti(env={})["etap_guncelleme"]["okundu"] is False  # sürerken okunmaz
    durum["suruyor"] = False
    s.durum_ozeti(env={})  # okuma tetiklenir (testte eşzamanlı)
    ozet = s.durum_ozeti(env={})["etap_guncelleme"]
    assert ozet["okundu"] is True and ozet["bekleyen"] == 2 and ozet["oto"] == "acik"
    assert "etap_guncelleme" in s.durum_ozeti(env={})["yetenekler"]


# ---- sunucu --------------------------------------------------------------------------------------------
def test_sunucu_suzgeci_bilinmeyeni_atar_surumu_okur():
    assert seg.tahta_durumu({}) is None and seg.tahta_durumu({"etap_guncelleme": "x"}) is None
    d = seg.tahta_durumu({"etap_guncelleme": {
        "suruyor": "evet", "guc_bekliyor": "sil", "okundu": True, "oto": "<b>", "eta_oto": 1,
        "son_guncelleme": "2026-02-30", "liste_yasi_saat": True, "bekleyen": -1, "yarim": "true",
        "base_files": "/home/ayse/x", "paket": "eta-gizli",
    }})  # fmt: skip
    assert d == {
        "suruyor": False, "guc_bekliyor": "", "okundu": True, "oto": "", "eta_oto": False, "son_guncelleme": "",
        "liste_yasi_saat": None, "liste_kaynak": "", "liste_eski": False, "bekleyen": None, "yarim": False,
        "surum": "",
    }  # fmt: skip
    # Liste yaşı: "eski" uyarısı yalnız tazeleme damgasından; deponun yayın zamanı yalnız üst sınırdır.
    ham = {"okundu": True, "liste_yasi_saat": 400}
    assert seg.tahta_durumu({"etap_guncelleme": ham})["liste_yasi_saat"] is None  # kaynağı bilinmiyor
    assert seg.tahta_durumu({"etap_guncelleme": dict(ham, liste_kaynak="damga")})["liste_eski"] is True
    depo = seg.tahta_durumu({"etap_guncelleme": dict(ham, liste_kaynak="depo")})
    assert depo["liste_eski"] is False and depo["liste_yasi_saat"] == 400 and depo["liste_kaynak"] == "depo"
    assert seg.tahta_durumu({"etap_guncelleme": dict(ham, liste_kaynak="<x>")})["liste_kaynak"] == ""
    # "Şu an" alanları çevrimdışı tahtada gösterilmez; son bilinen yarım kurulum kalır.
    canli = {"etap_guncelleme": {"suruyor": True, "guc_bekliyor": "kapat", "yarim": True}}
    kapali = seg.tahta_durumu(canli, cevrimici=False)
    assert kapali["suruyor"] is False and kapali["guc_bekliyor"] == "" and kapali["yarim"] is True
    assert seg.surum_coz("12.4+pardus23.4.3+etap23.4.3") == "ETAP 23.4.3"
    assert seg.surum_coz("12.4+pardus23.4") == "Pardus 23.4"
    assert seg.surum_coz("12.4") == ""


YETENEKLER = ["acil", "duyuru_id", "envanter", "etap_guncelleme"]
RAPOR = {
    "suruyor": False, "guc_bekliyor": None, "okundu": True, "oto": "kapali", "eta_oto": False,
    "son_guncelleme": "2026-11-20", "liste_yasi_saat": 200, "liste_kaynak": "damga", "bekleyen": 14, "yarim": True,
    "base_files": "12.4+pardus23.4.3+etap23.4.3", "okuma_yasi_sn": 30,
}  # fmt: skip


@pytest.fixture
def okul(panel, tahta, saat):
    kur_ve_gir(panel)
    durum = {"kilitli": False, "yetenekler": YETENEKLER, "ekranlar": [], "etap_guncelleme": RAPOR}
    return {
        "yarim": tahta_ekle(panel, tahta, "T-01", durum, surum="0.23.0"),
        "eski": tahta_ekle(panel, tahta, "T-02", {"kilitli": False, "yetenekler": ["acil"]}, surum="0.22.0"),
    }


def test_tahta_sayfasi_envanter_ve_csv_durumu_gosterir(panel, tahta, okul, saat):
    sayfa = panel.get(f"/tahta/{kimlik(okul['yarim'])}?sekme=bakim").text
    assert "<dt>ETAP güncellemesi</dt>" in sayfa
    for parca in ("ETAP 23.4.3", "Otomatik güncelleme: kapalı", "Son güncelleme: 20.11.2026", "Bekleyen güncelleme: 14",
                  "8 gün önce tazelendi", "sayı güncel olmayabilir", "Yarım kalmış kurulum", "dpkg --configure -a"):
        assert parca in sayfa, parca
    eski = panel.get(f"/tahta/{kimlik(okul['eski'])}?sekme=bakim").text
    assert "<dt>ETAP güncellemesi</dt>" in eski and "ajan desteklemiyor" in eski
    envanter = panel.get("/envanter").text
    assert "ETAP güncellemesi" in envanter and "Yarım kurulum" in envanter and "14 bekliyor" in envanter
    csv = panel.get("/envanter.csv").content.decode("utf-8-sig")
    basliklar, *satirlar = [s for s in csv.split("\r\n") if s]
    assert basliklar.endswith("ETAP sürümü;Otomatik güncelleme;Son ETAP güncellemesi;Bekleyen güncelleme;Yarım kurulum")
    assert any(s.endswith("ETAP 23.4.3;kapalı;20.11.2026;14;evet") for s in satirlar)
    # Kuruluyor ve bekletilen kapatma.
    bekle(tahta, okul["yarim"], {"kilitli": False, "yetenekler": YETENEKLER, "ekranlar": [],
                                  "etap_guncelleme": {"suruyor": True, "guc_bekliyor": "kapat", "okundu": False}},
          surum="0.23.0")  # fmt: skip
    sayfa = panel.get(f"/tahta/{kimlik(okul['yarim'])}?sekme=bakim").text
    assert "Şu an kuruluyor" in sayfa and "Kapatma kurulum bitince uygulanacak; 30 dk içinde bitmezse" in sayfa
    assert "Kuruluyor" in panel.get("/envanter").text
    # Tahta çevrimdışı kalınca "şu an kuruluyor" ve bekletilen kapatma gösterilmez (son bildirim bayattır).
    saat.ilerlet(300)
    sayfa = panel.get(f"/tahta/{kimlik(okul['yarim'])}?sekme=bakim").text
    assert "Şu an kuruluyor" not in sayfa and "güncelleme bitince uygulanacak" not in sayfa
    assert "Kuruluyor" not in panel.get("/envanter").text


def test_tahta_sayfasi_depo_yayinini_tazeleme_diye_gostermez(panel, tahta, okul):
    bekle(tahta, okul["yarim"], {"kilitli": False, "yetenekler": YETENEKLER, "ekranlar": [],
                                  "etap_guncelleme": dict(RAPOR, liste_kaynak="depo")}, surum="0.23.0")  # fmt: skip
    sayfa = panel.get(f"/tahta/{kimlik(okul['yarim'])}?sekme=bakim").text
    assert "listedeki en yeni depo yayını 8 gün önce" in sayfa
    assert "tazelendi" not in sayfa.split('id="etap-guncelleme"')[1].split("</dd>")[0]
    assert "sayı güncel olmayabilir" not in sayfa


def test_envanter_bilinmeyen_etap_hucresi_siralamada_sona_kalir(panel, tahta, okul):
    envanter = panel.get("/envanter").text
    hucreler = [h.split('"', 1)[0] for h in envanter.split('data-etiket="ETAP güncellemesi" data-deger="')[1:]]
    assert sorted(hucreler) == ["", "0"]  # eski ajan: boş (panel.js boşu sona koyar), yarım kurulum: "0"


def test_bugun_yarim_kurulumu_yalniz_yoneticiye_gosterir(panel, tahta, okul):
    assert "1 tahtada ETAP güncellemesi yarım kalmış." in panel.get("/").text
    kullanici_ekle(panel, "idareci2")
    gir(panel, "idareci2")
    assert "ETAP güncellemesi yarım" not in panel.get("/").text
    gir(panel, "yonetici")
    bekle(tahta, okul["yarim"], {"kilitli": False, "yetenekler": YETENEKLER, "ekranlar": [],
                                  "etap_guncelleme": dict(RAPOR, yarim=False)}, surum="0.23.0")  # fmt: skip
    assert "ETAP güncellemesi yarım" not in panel.get("/").text
