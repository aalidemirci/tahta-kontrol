"""Günlük dersler servis belleğinde; durum dosyası ve tanılamaya girmez."""

from __future__ import annotations

import json

import pytest


@pytest.fixture
def servis(tmp_path, monkeypatch):
    monkeypatch.setenv("TAHTA_AJAN_DIZIN", str(tmp_path / "ayar"))
    monkeypatch.setenv("TAHTA_AJAN_DURUM", str(tmp_path / "durum"))
    from tahta_ajan import ayar
    from tahta_ajan import servis as servis_mod

    monkeypatch.setattr(servis_mod.sistem, "etkin_oturum", lambda: {"sinif": "ogretmen", "tur": "x11"})
    ayar.yaz({"sunucu": "https://ornek.invalid:8788", "tahta_id": 7, "anahtar": "uydurma"})
    s = servis_mod.Servis()
    s.yapi = ayar.oku()  # gerçek döngüde `_tur` ilk yanıttan önce ajan.json'u okur: tahta kayıtlıdır
    return s, servis_mod, ayar


def program():
    return {"tarih": "2026-11-17", "dersler": [{"ders_no": 1, "baslangic": "08:00", "bitis": "08:40",
            "sube": "9/A", "ders_adi": "Yapay Ders", "ogrenci": "Gönderilmeyecek Kişi"}], "gecerli_sn": 120}


def test_program_kisi_alanlari_ayiklanir_ve_diske_yazilmaz(servis):
    s, _, ayar = servis
    s._yanit_isle({"ayar": {"gun_programi": program()}})
    assert s.gorunum()["gun_programi"]["dersler"][0]["ders_adi"] == "Yapay Ders"
    assert "Gönderilmeyecek" not in json.dumps(s.gorunum(), ensure_ascii=False)
    assert "gun_programi" not in s.durum_ozeti()
    assert "Yapay Ders" not in json.dumps(ayar.durum_oku(), ensure_ascii=False)


def test_gece_yarisi_suresinde_program_kalkar(servis, monkeypatch):
    s, mod, _ = servis
    saat = [100.0]
    monkeypatch.setattr(mod.time, "monotonic", lambda: saat[0])
    s._yanit_isle({"ayar": {"gun_programi": program()}})
    saat[0] += 121
    assert s.gorunum()["gun_programi"] is None


def test_eski_sunucu_ve_eksik_omur_programi_temizler(servis):
    s, _, _ = servis
    s._yanit_isle({"ayar": {"gun_programi": program()}})
    s._yanit_isle({"ayar": {}})
    assert s.gorunum()["gun_programi"] is None
    p = program()
    del p["gecerli_sn"]
    s._yanit_isle({"ayar": {"gun_programi": p}})
    assert s.gorunum()["gun_programi"] is None


def test_sunucu_null_gonderince_program_kalkar_ve_ekrana_null_gider(servis):
    """Program ya da şube yokken sunucu `null` gönderir: ekran kutuyu hiç göstermez."""
    from tahta_ajan import ekran

    s, _, _ = servis
    s._yanit_isle({"ayar": {"gun_programi": program()}})
    assert s.gorunum()["gun_programi"] is not None
    s._yanit_isle({"ayar": {"gun_programi": None}})
    assert s.gorunum()["gun_programi"] is None
    assert not ekran.gunluk_program_gorunumu(s.gorunum(), sayfa=None)["gorunur"]


def test_cevrimdisiyken_suresi_dolan_program_ekrana_yayinlanir(servis, monkeypatch):
    """Sunucuya ulaşılamazken gece yarısı geçilirse bekçi programı kaldırır ve bunu ekrana bildirir."""
    s, mod, _ = servis
    saat = [100.0]
    monkeypatch.setattr(mod.time, "monotonic", lambda: saat[0])
    s._yanit_isle({"ayar": {"gun_programi": program()}})
    yayinlar = []
    monkeypatch.setattr(s, "yayinla", lambda *a, **k: yayinlar.append(s.gorunum()["gun_programi"]))

    class TekTur:
        def __init__(self, tur):
            self.kalan = tur

        def wait(self, _sn):
            self.kalan -= 1
            return self.kalan < 0

    s._son_cevrimdisi = (s.cevrimdisi(), False)
    s.dur = TekTur(1)
    s._bekci()
    assert yayinlar == []  # süre dolmadan yayın yok
    saat[0] += 121
    s._son_cevrimdisi = (s.cevrimdisi(), False)
    s.dur = TekTur(2)
    s._bekci()
    assert yayinlar == [None]  # bir kez, programsız durumla
    assert s.gun_programi is None


# ---- öğretmen adı sunucuya ulaşılamayan / tanınmayan tahtada kalmaz (0.24.0 inceleme bulgusu) -----------------
class SahteIstemci:
    """Istemci yerine geçer: `cevap` (kod, yanıt) ya da None (bağlantı hatası)."""

    cevap = None

    def __init__(self, *a, **k):
        pass

    def istek(self, yontem, yol, govde=None, zaman_asimi=15, ham=False):
        from tahta_ajan.baglanti import BaglantiHatasi

        if SahteIstemci.cevap is None:
            raise BaglantiHatasi("bağlantı reddedildi")
        kod, yanit = SahteIstemci.cevap
        return kod, yanit, {}


def ogretmenli_program():
    return {"tarih": "2026-11-17", "gecerli_sn": 50000, "ileti": "", "dersler": [
        {"ders_no": 1, "baslangic": "08:00", "bitis": "08:40", "sube": "9/A", "ders_adi": "Yapay Ders",
         "ogretmen": "Uydurma Öğretmen"},
        {"ders_no": 2, "baslangic": "08:50", "bitis": "09:30", "sube": "9/A", "ders_adi": "Adsız Ders"}]}  # fmt: skip


def onayli(prog):
    return 200, {"durum": "onayli", "komutlar": [], "ayar": {"gun_programi": prog}}


@pytest.fixture
def agli(servis, monkeypatch):
    """Ağı sahte istemciyle verilen servis; `yayinlar` her yayında ekrana giden gün programını toplar."""
    s, mod, _ = servis
    monkeypatch.setattr(mod, "Istemci", SahteIstemci)
    monkeypatch.setattr(mod.sistem, "ag_bilgisi", lambda *a: {})
    monkeypatch.setattr(mod.sistem, "donanim_bilgisi", lambda: {})
    SahteIstemci.cevap = None
    yayinlar = []
    monkeypatch.setattr(s, "yayinla", lambda *a, **k: yayinlar.append(s.gorunum()["gun_programi"]))
    return s, mod, yayinlar


def adlar(gorunum_programi) -> str:
    return json.dumps(gorunum_programi, ensure_ascii=False)


def test_cevrimdisi_tahtada_ogretmen_adi_ekrana_gitmez_ders_ve_saat_kalir(agli):
    s, mod, _ = agli
    s._yanit_isle({"ayar": {"gun_programi": ogretmenli_program()}})
    assert s.gorunum()["gun_programi"]["dersler"][0]["ogretmen"] == "Uydurma Öğretmen"
    s.son_temas = mod.time.time() - mod.ayar.CEVRIMDISI_SN - 1
    g = s.gorunum()
    assert g["cevrimdisi"] is True
    assert g["gun_programi"]["dersler"] == [
        {"ders_no": 1, "baslangic": "08:00", "bitis": "08:40", "sube": "9/A", "ders_adi": "Yapay Ders"},
        {"ders_no": 2, "baslangic": "08:50", "bitis": "09:30", "sube": "9/A", "ders_adi": "Adsız Ders"}]  # fmt: skip
    assert "Uydurma" not in adlar(g) and "ogretmen" not in adlar(g["gun_programi"])
    # Görünüm KOPYADIR: bellekteki program değişmez; bağlantı dönünce ad yeni yanıt beklemeden geri gelir.
    assert s.gun_programi["dersler"][0]["ogretmen"] == "Uydurma Öğretmen"
    s.son_temas = mod.time.time()
    assert s.gorunum()["gun_programi"]["dersler"][0]["ogretmen"] == "Uydurma Öğretmen"


def test_cevrimdisi_olcutunun_sinirinda_ad_durur(agli):
    """Ölçüt servisin var olan çevrimdışı ölçütüdür (CEVRIMDISI_SN): süre dolmadan ad kalkmaz."""
    s, mod, _ = agli
    s._yanit_isle({"ayar": {"gun_programi": ogretmenli_program()}})
    s.son_temas = mod.time.time() - mod.ayar.CEVRIMDISI_SN + 5
    assert s.gorunum()["cevrimdisi"] is False
    assert s.gorunum()["gun_programi"]["dersler"][0]["ogretmen"] == "Uydurma Öğretmen"


def test_kayitli_olmayan_tahtada_ogretmen_adi_ekrana_gitmez(agli):
    s, _, _ = agli
    s._yanit_isle({"ayar": {"gun_programi": ogretmenli_program()}})
    s.yapi = {}
    g = s.gorunum()
    assert g["kayitli"] is False and "Uydurma" not in adlar(g)
    assert [d["ders_adi"] for d in g["gun_programi"]["dersler"]] == ["Yapay Ders", "Adsız Ders"]


def test_cevrimdisina_geciste_bekci_adsiz_programi_yayinlar_donuste_ad_geri_gelir(agli):
    s, mod, yayinlar = agli
    s._yanit_isle({"ayar": {"gun_programi": ogretmenli_program()}})
    yayinlar.clear()
    s._son_cevrimdisi = (False, False)
    s._bekci_turu()
    assert yayinlar == []  # çevrimiçi ve değişiklik yok: yayın yok
    s.son_temas = mod.time.time() - mod.ayar.CEVRIMDISI_SN - 1
    s._bekci_turu()
    assert len(yayinlar) == 1 and "Uydurma" not in adlar(yayinlar[0])
    assert [d["baslangic"] for d in yayinlar[0]["dersler"]] == ["08:00", "08:50"]
    s._bekci_turu()
    assert len(yayinlar) == 1  # geçiş bir kez yayınlanır
    # Sunucu aynı programla döner (program "değişmedi"): bekçi çevrimiçi geçişini yayınlar, ad geri gelir.
    SahteIstemci.cevap = onayli(ogretmenli_program())
    assert s._tur() == 0
    s._bekci_turu()
    assert yayinlar[-1]["dersler"][0]["ogretmen"] == "Uydurma Öğretmen"


def test_baglanti_hatasi_turlarinda_bellek_degismez_cevrimdisi_sayilinca_ad_kalkar(agli):
    s, mod, yayinlar = agli
    s._yanit_isle({"ayar": {"gun_programi": ogretmenli_program()}})
    yayinlar.clear()
    for _ in range(4):
        assert s._tur() > 0
    assert yayinlar == [] and s.gun_programi["dersler"][0]["ogretmen"] == "Uydurma Öğretmen"
    assert s.gorunum()["gun_programi"]["dersler"][0]["ogretmen"] == "Uydurma Öğretmen"  # henüz çevrimdışı değil
    s.son_temas = mod.time.time() - mod.ayar.CEVRIMDISI_SN - 1
    assert "Uydurma" not in adlar(s.gorunum())


@pytest.mark.parametrize("kod", [401, 403])
def test_sunucu_tahtayi_tanimiyorsa_adlar_bellekten_silinir_ve_bir_kez_yayinlanir(agli, kod):
    s, _, yayinlar = agli
    s._yanit_isle({"ayar": {"gun_programi": ogretmenli_program()}})
    yayinlar.clear()
    SahteIstemci.cevap = (kod, {"hata": "tanınmıyor"})
    assert s._tur() == 30
    # Çevrimdışı sayılmayı (90 sn) beklemeden: ad bellekten de gider, ders ve saat kalır, bir kez yayınlanır.
    assert s.gorunum()["cevrimdisi"] is False
    assert len(yayinlar) == 1 and "Uydurma" not in adlar(yayinlar[0])
    assert all("ogretmen" not in d for d in s.gun_programi["dersler"])
    assert [(d["ders_no"], d["baslangic"], d["bitis"], d["ders_adi"]) for d in s.gun_programi["dersler"]] == [
        (1, "08:00", "08:40", "Yapay Ders"), (2, "08:50", "09:30", "Adsız Ders")]  # fmt: skip
    for _ in range(3):
        assert s._tur() == 30
    assert len(yayinlar) == 1  # sonraki 401/403 turları yeniden yayınlamaz
    # Sunucu tahtayı yeniden tanırsa (200) program adlarıyla gelir: "değişti" sayılır, ad geri gelir ve yayınlanır.
    SahteIstemci.cevap = onayli(ogretmenli_program())
    assert s._tur() == 0
    assert s.gorunum()["gun_programi"]["dersler"][0]["ogretmen"] == "Uydurma Öğretmen"
    assert yayinlar[-1]["dersler"][0]["ogretmen"] == "Uydurma Öğretmen"


def test_adsiz_programda_401_yayin_yapmaz(agli):
    """Ayar kapalıyken (alan hiç yok) ya da program yokken 401 dalı ekrana boşuna yayın yapmaz."""
    s, _, yayinlar = agli
    SahteIstemci.cevap = (401, {})
    assert s._tur() == 30 and yayinlar == []
    s._yanit_isle({"ayar": {"gun_programi": program()}})
    yayinlar.clear()
    onceki = s.gun_programi
    assert s._tur() == 30 and yayinlar == [] and s.gun_programi is onceki
