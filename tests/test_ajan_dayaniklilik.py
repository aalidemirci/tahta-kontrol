"""0.28.1: ajan hata altında da çalışmayı sürdürür (hatalı kod beklemesi, yazılamayan disk, beklenmeyen tur hatası)."""

from __future__ import annotations

import errno
import hashlib
import json
import time

import pytest

from tahta_ajan import ayar
from tahta_ajan import servis as servis_mod

KOD = "482913"


@pytest.fixture
def servis(tmp_path, monkeypatch):
    monkeypatch.setenv("TAHTA_AJAN_DIZIN", str(tmp_path / "ayar"))
    monkeypatch.setenv("TAHTA_AJAN_DURUM", str(tmp_path / "durum"))
    s = servis_mod.Servis()
    s.yapi = {"tahta_id": 1, "sunucu": "https://10.0.0.5:8788"}
    s.son_temas = time.time()
    s.bildir = lambda: None
    s.gelen = []
    s.ekranlar[1] = {"gonder": s.gelen.append, "bilgi": {"arayuz": "gtk3"}}
    tuz = "ab" * 16
    ozet = hashlib.pbkdf2_hmac("sha256", KOD.encode(), bytes.fromhex(tuz), 1000).hex()
    s.kilit_kodu = {"tuz": tuz, "tur": 1000, "ozet": ozet}
    s.kilitli, s.kilit_kaynak = True, "idare"
    return s


@pytest.fixture
def mono(monkeypatch):
    """Servisin monotonik saati elle ilerletilir."""

    class Saat:
        t = 1000.0  # tam sayı: kesirli başlangıçta (t + 60) - t yuvarlanıp 60'ı tutturamıyordu

    monkeypatch.setattr(servis_mod.time, "monotonic", lambda: Saat.t)
    return Saat


def hatali_dene(s):
    for _ in range(servis_mod.KOD_DENEME_SINIRI):
        s.ekran_mesaji(1, {"tur": "kod", "kod": "000000"})


# ---- hatalı kod beklemesi ----------------------------------------------------------------------
def test_hatali_kod_beklemesi_dolunca_ekrana_bildirilir_ve_kod_calisir(servis, mono):
    """Bekleme bitince yayın yoktu: ekran "60 saniye bekleyin"de donuyor, "Kilidi aç" geri gelmiyordu."""
    servis._bekci_turu()  # çevrimdışı durumunun ilk yayını
    hatali_dene(servis)
    assert servis.gelen[-1]["bekleme"] == servis_mod.KOD_BEKLEME_SN
    servis.ekran_mesaji(1, {"tur": "kod", "kod": KOD})
    assert servis.kilitli  # beklerken doğru kod da kabul edilmez
    servis.gelen.clear()
    mono.t += servis_mod.KOD_BEKLEME_SN - 1
    servis._bekci_turu()
    assert servis.gelen == []
    mono.t += 1
    servis._bekci_turu()
    assert [m["bekleme"] for m in servis.gelen] == [0]
    servis._bekci_turu()
    assert len(servis.gelen) == 1  # bir kez bildirilir
    servis.ekran_mesaji(1, {"tur": "kod", "kod": KOD})
    assert not servis.kilitli


def test_kod_beklemesi_tahta_saati_degisince_uzamaz(servis, mono, monkeypatch):
    hatali_dene(servis)
    monkeypatch.setattr(servis_mod.time, "time", lambda: servis.son_temas - 7200)  # saat iki saat geri alındı
    mono.t += servis_mod.KOD_BEKLEME_SN
    servis._bekci_turu()
    assert servis.gorunum()["bekleme"] == 0


# ---- yazılamayan disk --------------------------------------------------------------------------
@pytest.fixture
def dolu_disk(monkeypatch):
    durum = {"dolu": True}
    asil = ayar.durum_yaz

    def yaz(veri):
        if durum["dolu"]:
            raise OSError(errno.ENOSPC, "No space left on device")
        asil(veri)

    monkeypatch.setattr(ayar, "durum_yaz", yaz)
    return durum


def test_disk_doluyken_kilit_kodla_ve_panelden_acilir_ekran_yenilenir(servis, dolu_disk):
    servis.ekran_mesaji(1, {"tur": "kod", "kod": KOD})
    assert not servis.kilitli and servis.gelen[-1]["kilitli"] is False
    assert servis.komut_uygula({"tur": "kilitle"})[0] is True and servis.kilitli
    assert servis.komut_uygula({"tur": "kilit_ac"})[0] is True and not servis.kilitli
    servis._yanit_isle({"durum": "onayli", "ayar": {"okul_adi": "Örnek Lisesi"}})  # döngüyü düşürmez
    assert servis.gelen[-1]["okul_adi"] == "Örnek Lisesi"


def test_disk_duzelince_durum_kendiliginden_yazilir(servis, dolu_disk, mono):
    servis.ekran_mesaji(1, {"tur": "kod", "kod": KOD})
    dolu_disk["dolu"] = False
    servis._bekci_turu()
    assert not (ayar.durum_dizini() / "durum.json").exists()  # her saniye denenmez
    mono.t += servis_mod.KAYIT_YENILE_SN
    servis._bekci_turu()
    assert json.loads((ayar.durum_dizini() / "durum.json").read_text(encoding="utf-8"))["kilitli"] is False


def test_sunucu_turunun_beklenmeyen_hatasi_donguyu_dusurmez(servis, monkeypatch):
    turlar, beklemeler = [], []

    def tur():
        turlar.append(1)
        if len(turlar) == 1:
            raise RuntimeError("beklenmeyen")
        servis.dur.set()
        return 0

    monkeypatch.setattr(servis, "_tur", tur)
    monkeypatch.setattr(servis.dur, "wait", lambda sn: beklemeler.append(sn))
    servis._dongu()
    assert len(turlar) == 2 and beklemeler == [servis_mod.TUR_HATA_SN]


# ---- ekran yardımcısının bildirdiği alanlar -------------------------------------------------------
def test_ekran_bilgisi_yalniz_bilinen_kisa_alanlari_alir(servis):
    servis.ekran_mesaji(1, {"tur": "ekran_durumu", "genislik": 1920, "yukseklik": 1080, "klavye_kilidi": "alındı",
                            "dugme": True, "hata": "x" * 5000, "masaustu": {"ic": "ice"}, "uydurma": "y" * 60000,
                            "arayuz": "gtk3"})  # fmt: skip
    bilgi = servis.ekranlar[1]["bilgi"]
    assert bilgi == {"arayuz": "gtk3", "genislik": 1920, "yukseklik": 1080, "klavye_kilidi": "alındı", "dugme": True,
                     "hata": "x" * servis_mod.EKRAN_BILGI_EN_UZUN}  # fmt: skip
    assert len(json.dumps(servis.durum_ozeti())) < 5000


def test_ekranin_yolladigi_alanlar_listede():
    """`_ortam_bilgisi` ya da `merhaba`ya alan eklenirse listeye de eklenir (yoksa tanılamada kaybolur)."""
    from tahta_ajan import ekran

    assert set(ekran._ortam_bilgisi()) - {"oturum_baslangic"} <= set(servis_mod.EKRAN_BILGI_ALANLARI)
