"""Kilit ekranı sayaçları (0.26.0, kural 43): ajan ve ekran (saf). Bütün veriler UYDURMADIR."""

from __future__ import annotations

import hashlib
import time

import pytest

from tahta_ajan import ekran, sayac, yuzer


# ---- çözücü --------------------------------------------------------------------------------------------------------
def test_gun_coz_suzer_ve_sinirlar():
    ham = {"gecerli_sn": 3600, "liste": [
        {"id": 1, "ad": " TYT ", "gun": 183}, {"id": "2", "ad": "AYT", "gun": 184}, {"id": 3, "ad": "", "gun": 1},
        {"id": 4, "ad": "Kişi 12345678950", "gun": 2}, {"id": 5, "ad": "LGS", "gun": -1}, {"id": 6, "ad": "MSÜ", "gun": 0},
        {"id": 7, "ad": "YDT", "gun": True}, {"id": 8, "ad": "A", "gun": 5}, {"id": 9, "ad": "B", "gun": 6},
    ]}  # fmt: skip
    g = sayac.gun_coz(ham)
    assert g["liste"] == [{"id": 1, "ad": "TYT", "gun": 183}, {"id": 6, "ad": "MSÜ", "gun": 0},
                          {"id": 8, "ad": "A", "gun": 5}]  # fmt: skip
    assert sayac.gun_coz({"liste": ham["liste"]})["liste"] == []  # geçerlilik süresi yoksa gösterilmez
    assert sayac.gun_coz(None) == {"liste": [], "gecerli_sn": 0}


def test_deneme_coz():
    iyi = {"id": 3, "ad": "TYT denemesi", "kalan_sn": 600, "toplam_sn": 8100, "bitis_saati": "11:15"}
    assert sayac.deneme_coz(iyi) == iyi
    assert sayac.deneme_coz(dict(iyi, bitis_saati="11:15:00"))["bitis_saati"] == ""
    for bozuk in (dict(iyi, kalan_sn=0), dict(iyi, kalan_sn=9000), dict(iyi, toplam_sn=301 * 60, kalan_sn=10),
                  dict(iyi, ad=""), dict(iyi, id=None), "x", None):  # fmt: skip
        assert sayac.deneme_coz(bozuk) is None


def test_metinler_ve_tahta_suresi():
    assert sayac.kalan_metni(3725) == "1:02:05" and sayac.kalan_metni(65) == "01:05" and sayac.kalan_metni(-3) == "00:00"
    assert sayac.tahta_suresi(10) == 600 and sayac.tahta_suresi(5) is None and sayac.tahta_suresi(12) is None and sayac.tahta_suresi(181) is None
    assert sayac.tahta_suresi("10") is None
    assert all(sayac.tahta_suresi(dk) for dk in sayac.TAHTA_HAZIR_DK)
    assert yuzer.SURE_SECENEKLERI == sayac.TAHTA_HAZIR_DK
    assert "sayac" in yuzer.ETIKETLER


# ---- ekran (saf) ---------------------------------------------------------------------------------------------------
def test_gun_kartlari():
    durum = {"sayaclar": [{"id": 1, "ad": "TYT", "gun": 183}, {"id": 2, "ad": "LGS", "gun": 0}, {"ad": "", "gun": 1}]}
    assert ekran.gun_sayaclari_gorunumu(durum) == [{"ad": "TYT", "sayi": "183", "alt": "gün kaldı"},
                                                   {"ad": "LGS", "sayi": "Bugün", "alt": ""}]  # fmt: skip
    assert ekran.gun_sayaclari_gorunumu({}) == [] and ekran.gun_sayaclari_gorunumu({"sayaclar": "x"}) == []


def test_sayac_gorunumu():
    g = ekran.sayac_gorunumu({"ad": "TYT denemesi", "kalan": 500, "toplam": 1000, "bitis_saati": "11:15",
                              "kaynak": "panel", "gizle_kodsuz": False})  # fmt: skip
    assert g["kalan_metni"] == "08:20" and g["oran"] == 0.5 and g["bitis"] == "Bitiş 11:15"
    assert g["son"] is True and g["dugme"] == "Gizle" and g["kodlu"] is True and g["doldu"] is False
    assert ekran.sayac_gorunumu({"ad": "x", "kalan": 900, "toplam": 1000, "kaynak": "panel", "gizle_kodsuz": True})["kodlu"] is False
    tahta = ekran.sayac_gorunumu({"ad": "Süre sayacı", "kalan": 1200, "toplam": 1200, "kaynak": "tahta"})
    assert tahta["dugme"] == "Kapat" and not tahta["kodlu"] and not tahta["son"] and tahta["oran"] == 0
    doldu = ekran.sayac_gorunumu({"ad": "x", "kalan": 0, "toplam": 60, "kaynak": "panel", "doldu": True})
    assert doldu["kalan_metni"] == "Süre doldu" and doldu["dugme"] == "Kapat" and not doldu["kodlu"] and doldu["bitis"] == ""
    assert ekran.sayac_gorunumu(None) is None and ekran.sayac_gorunumu({"ad": "x", "toplam": 0}) is None


def test_ders_ilerleme():
    simdi = {"baslangic": "10:00", "bitis": "10:40"}
    assert ekran.ders_ilerleme({"simdi": simdi, "kalan_dk": 10}) == 0.75
    assert ekran.ders_ilerleme({"simdi": None, "kalan_dk": None}) is None
    assert ekran.ders_ilerleme({}) is None


def test_ekran_sayac_sayfasi_onceligi_ve_kilidi_degistirmez():
    kaynak = ekran.__file__
    metin = open(kaynak, encoding="utf-8").read()
    ciz = metin.split("        def _sayfayi_ciz(self):", 1)[1].split("\n        def ", 1)[0]
    # Sınav ve acil sayaçtan önce; duyuru sonra.
    assert ciz.index("if acil:") < ciz.index("elif sayac_g is not None and not sinav:") < ciz.index("elif duyuru:")
    dal = ciz.split("elif sayac_g is not None and not sinav:", 1)[1].split("elif duyuru:", 1)[0]
    assert 'self._goster(kilit=bool(durum.get("kilitli")))' in dal


# ---- servis --------------------------------------------------------------------------------------------------------
@pytest.fixture
def servis(tmp_path, monkeypatch):
    monkeypatch.setenv("TAHTA_AJAN_DIZIN", str(tmp_path / "ayar"))
    monkeypatch.setenv("TAHTA_AJAN_DURUM", str(tmp_path / "durum"))
    from tahta_ajan import ayar
    from tahta_ajan import servis as servis_mod

    s = servis_mod.Servis()
    s.yapi = ayar.oku()
    s.kok = tmp_path
    monkeypatch.setattr(s, "yayinla", lambda: None)
    return s


def kod_kur(servis, kod="2468"):
    tuz = b"tuz-deneme-0123"
    servis.kilit_kodu = {"tuz": tuz.hex(), "tur": 1000,
                         "ozet": hashlib.pbkdf2_hmac("sha256", kod.encode(), tuz, 1000).hex()}  # fmt: skip


def test_servis_gun_sayaclari_bellekte_ve_suresinde_kalkar(servis):
    from tahta_ajan import servis as servis_mod

    assert "sayac" in servis_mod.YETENEKLER
    servis._yanit_isle({"ayar": {"sayaclar": {"liste": [{"id": 1, "ad": "TYT", "gun": 183}], "gecerli_sn": 60}}})
    assert servis.gorunum()["sayaclar"] == [{"id": 1, "ad": "TYT", "gun": 183}]
    servis.sayac_gun["bitis"] = time.monotonic() - 1
    assert servis._sayac_suresi_denetle() is True and servis.gorunum()["sayaclar"] == []
    # Eski sunucu: anahtar yoksa dokunulmaz.
    servis._yanit_isle({"ayar": {"sayaclar": {"liste": [{"id": 1, "ad": "TYT", "gun": 1}], "gecerli_sn": 60}}})
    servis._yanit_isle({"ayar": {}})
    assert servis.gorunum()["sayaclar"]


def test_servis_panel_denemesi_doldu_ve_bitirilen(servis):
    d = {"id": 4, "ad": "TYT denemesi", "kalan_sn": 3, "toplam_sn": 600, "bitis_saati": "11:15"}
    servis._yanit_isle({"ayar": {"deneme": d}})
    g = servis.gorunum()["deneme"]
    assert g["kaynak"] == "panel" and g["doldu"] is False and g["kalan"] == 3
    # Sunucu artık göndermiyor ve süre bitmek üzereydi: "Süre doldu" 2 dk kalır.
    servis._yanit_isle({"ayar": {"deneme": None}})
    assert servis.gorunum()["deneme"]["doldu"] is True
    servis.deneme_doldu["bitis"] = time.monotonic() - 1
    servis._sayac_suresi_denetle()
    assert servis.gorunum()["deneme"] is None
    # Panelden bitirilen (süre çok varken kalkan) deneme "doldu" göstermez.
    servis._yanit_isle({"ayar": {"deneme": dict(d, kalan_sn=500)}})
    servis._yanit_isle({"ayar": {"deneme": None}})
    assert servis.gorunum()["deneme"] is None


def test_servis_bekci_sureyi_doldurur(servis):
    servis._yanit_isle({"ayar": {"deneme": {"id": 4, "ad": "D", "kalan_sn": 100, "toplam_sn": 600}}})
    servis.deneme["bitis"] = time.monotonic() - 0.1
    assert servis._sayac_suresi_denetle() is True
    assert servis.gorunum()["deneme"]["doldu"] is True


def test_panel_denemesi_kodla_gizlenir_kodsuz_gizlenmez(servis):
    kod_kur(servis)
    servis.son_temas = time.time()
    servis._yanit_isle({"ayar": {"deneme": {"id": 4, "ad": "D", "kalan_sn": 500, "toplam_sn": 600}}})
    assert servis.gorunum()["deneme"]["gizle_kodsuz"] is False
    servis.sayac_kapat(None)
    assert servis.gorunum()["deneme"] is not None
    servis.sayac_kapat("0000")
    assert servis.gorunum()["deneme"] is not None and servis.hatali_deneme == 1
    servis.sayac_kapat("2468")
    assert servis.gorunum()["deneme"] is None
    # Aynı deneme yeniden gelse de bu tahtada gizli kalır.
    servis._yanit_isle({"ayar": {"deneme": {"id": 4, "ad": "D", "kalan_sn": 490, "toplam_sn": 600}}})
    assert servis.gorunum()["deneme"] is None
    # Sunucuya ulaşılamıyorken kodsuz gizlenir (kural 3).
    servis._yanit_isle({"ayar": {"deneme": {"id": 5, "ad": "E", "kalan_sn": 500, "toplam_sn": 600}}})
    servis.son_temas = 0
    assert servis.gorunum()["deneme"]["gizle_kodsuz"] is True
    servis.sayac_kapat(None)
    assert servis.gorunum()["deneme"] is None


def test_tahtada_sure_sayaci(servis):
    servis.dugme = {"acik": True, "islemler": ["kilitle", "sayac"]}
    servis.kilitli = False
    assert servis.sayac_baslat(7)[0] is False  # yalnız 10–180, 5'in katı
    basarili, metin = servis.sayac_baslat(20)
    assert basarili and "20 dk" in metin
    g = servis.gorunum()["deneme"]
    assert g["kaynak"] == "tahta" and g["toplam"] == 1200 and g["gizle_kodsuz"] is True
    servis.sayac_kapat(None)  # tahtada başlatılan kodsuz kapanır
    assert servis.gorunum()["deneme"] is None
    servis.kilitli = True
    assert servis.sayac_baslat(20)[0] is False
    servis.kilitli = False
    servis.dugme = {"acik": True, "islemler": ["kilitle"]}
    assert servis.sayac_baslat(20)[0] is False


def test_tus_takimi_katmani_show_all_ile_acilmaz():
    """Perde `set_no_show_all` taşır; GTK3'te show_all() onda hiçbir şey yapmaz (CI: "tuş takımı açılmadı")."""
    from pathlib import Path

    from tahta_ajan import ekran

    kaynak = Path(ekran.__file__).read_text(encoding="utf-8")
    ac = kaynak.split("        def _tus_ac(self):", 1)[1].split("        def _tus_kapat", 1)[0]
    assert "self.kod_kutusu.show_all()" in ac and "self.tus_perde.show()" in ac
    assert "tus_perde.show_all()" not in kaynak


def test_sayac_adi_iki_satirda_kesilir():
    from pathlib import Path

    from tahta_ajan import ekran

    kaynak = Path(ekran.__file__).read_text(encoding="utf-8")
    sayfa = kaynak.split("        def _sayac_sayfasi(self):", 1)[1].split("        def ", 1)[0]
    assert "self._olcu(self.sayac_ad.set_size_request, 1600, -1)" in sayfa
    assert "self.sayac_ad.set_lines(2)" in sayfa and "self.sayac_ad.set_ellipsize(Pango.EllipsizeMode.END)" in sayfa


def test_kod_alani_sabit_olculu():
    """CI ölçümü: kod girilince tuş takımı kartı genişliyordu."""
    from pathlib import Path

    from tahta_ajan import ekran

    kaynak = Path(ekran.__file__).read_text(encoding="utf-8")
    assert "self._kod_alani(self.kod_etiketi)" in kaynak and "self._kod_alani(self.sayac_kod)" in kaynak
    alan = kaynak.split("        def _kod_alani(self, etiket):", 1)[1].split("        def ", 1)[0]
    assert "set_size_request, KOD_ALANI_EN, 72" in alan and "EllipsizeMode.START" in alan
