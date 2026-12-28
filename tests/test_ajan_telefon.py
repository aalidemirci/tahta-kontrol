"""Tahta ajanında telefon kodu (0.31.0, kural 48): kod sayfası, kilit açma, yoklamaya geçiş. Veriler uydurmadır."""

from __future__ import annotations

import json
import time

import pytest
from test_ajan_usb import BASLAT, servis, tak  # noqa: F401

from tahta_ajan import ayar
from tahta_ajan.ekran import telefon_tusu

KILIT_AC, YOKLAMA = "/ajan/telefon/kilit_ac", "/ajan/telefon/yoklama"


@pytest.fixture()
def s(servis, monkeypatch):  # noqa: F811
    monkeypatch.setattr(servis, "_etkin_oturumdan", lambda no: no == 1)
    servis._yanit_isle({"ayar": {"telefon_kodu": {"etkin": True, "kilit_acar": True}, "yoklama_etkin": True}})
    servis.istemci.yanitlar.update({KILIT_AC: (200, {"tamam": True, "devam": "GIZLI-DEVAM", "devam_sn": 300}),
                                    YOKLAMA: (200, BASLAT)})  # fmt: skip
    kilitle(servis)
    return servis


def kilitle(s):
    s.kilitli, s.kilit_kaynak = True, "idare"


def ac(s, kod="112", pin="482913"):
    s.ekran_mesaji(1, {"tur": "telefon_kilit_ac"})
    s.ekran_mesaji(1, {"tur": "telefon_pin", "kod": kod, "pin": pin})


def test_tuslar():
    kod = pin = ""
    for t in "112482913":
        kod, pin, gonder = telefon_tusu(kod, pin, t)
        assert not gonder
    assert (kod, pin) == ("112", "482913")
    assert telefon_tusu(kod, pin, "7") == ("112", "482913", False)
    assert telefon_tusu(kod, pin, "Tamam")[2] is True and telefon_tusu("112", "4829", "Tamam")[2] is False
    assert telefon_tusu("112", "4", "Sil") == ("112", "", False) and telefon_tusu("112", "", "Sil") == ("11", "", False)


def test_dogru_kod_kilidi_acar(s):
    s.ekran_mesaji(1, {"tur": "telefon_kilit_ac"})
    assert s.gorunum()["telefon"] == {"kilit_ac": True, "pin": {"hata": "", "istek": False, "bekleme": 0}}
    s.ekran_mesaji(1, {"tur": "telefon_pin", "kod": "112", "pin": "482913"})
    assert s.istemci.istekler[-1] == (KILIT_AC, {"kod": "112", "pin": "482913"})
    assert s.kilitli is False and "Kilit tahtadan telefon koduyla açıldı." in s.olaylar
    gorunen = json.dumps(s.gorunum(), ensure_ascii=False) + "".join(str(o) for o in s.olaylar)
    diskteki = "".join(p.read_text(encoding="utf-8", errors="replace") for p in ayar.durum_dizini().rglob("*") if p.is_file())
    for sir in ("GIZLI-DEVAM", "482913"):
        assert sir not in gorunen and sir not in diskteki


def test_acan_ogretmen_yoklamada_yeniden_kod_girmez(s):
    ac(s)
    s.ekran_mesaji(1, {"tur": "yoklama_ac"})
    assert (YOKLAMA, {"devam": "GIZLI-DEVAM"}) in s.istemci.istekler and s.yoklama["asama"] == "liste"
    s.ekran_mesaji(1, {"tur": "yoklama_kapat"})
    s.ekran_mesaji(1, {"tur": "yoklama_ac"})
    assert s.yoklama["asama"] == "pin"  # tek kullanımlık


@pytest.mark.parametrize("nasil", ["sure", "kilit", "sunucu"])
def test_gecis_hakki_dusunce_pin_sorulur(s, nasil):
    ac(s)
    if nasil == "sure":
        s._telefon_devam = (s._telefon_devam[0], time.monotonic() - 1)
    elif nasil == "kilit":
        kilitle(s)
        s._telefon_denetle()
        s._kilit_birak()
    else:
        s.istemci.yanitlar[YOKLAMA] = (401, {"hata": "bitti"})
    s.ekran_mesaji(1, {"tur": "yoklama_ac"})
    assert s.yoklama["asama"] == "pin" and s.yoklama["istek"] is False
    assert (YOKLAMA in s.istemci.yollar()) is (nasil == "sunucu")


def test_hatali_kod_ve_bekleme(s):
    s.istemci.yanitlar[KILIT_AC] = (403, {"hata": "hatalı", "bekleme_sn": 0})
    ac(s)
    assert s.kilitli and s.gorunum()["telefon"]["pin"]["hata"] == "hatalı"
    s.istemci.yanitlar[KILIT_AC] = (429, {"hata": "çok", "bekleme_sn": 120})
    s.ekran_mesaji(1, {"tur": "telefon_pin", "kod": "112", "pin": "482913"})
    sayi = len(s.istemci.istekler)
    s.ekran_mesaji(1, {"tur": "telefon_pin", "kod": "112", "pin": "482913"})
    assert len(s.istemci.istekler) == sayi and s.gorunum()["telefon"]["pin"]["bekleme"] > 100
    s._telefon_pin["bekleme_bitis"] = time.monotonic() - 1
    s._telefon_denetle()
    assert s.gorunum()["telefon"]["pin"] == {"hata": "", "istek": False, "bekleme": 0}


def test_eksik_kod_sunucuya_gitmez(s):
    ac(s, "11", "482913")
    ac(s, "112", "48291")
    assert KILIT_AC not in s.istemci.yollar() and "6 hanelidir" in s._telefon_pin["hata"]


def test_vazgecilince_gelen_yanit_kilidi_acmaz(s):
    s.ekran_mesaji(1, {"tur": "telefon_kilit_ac"})
    sayfa = s._telefon_pin
    s.ekran_mesaji(1, {"tur": "telefon_vazgec"})
    s._telefon_kilit_gonder(sayfa, "112", "482913")
    assert s.kilitli and s._telefon_devam is None


def test_baska_oturum_ve_komut_istemcisi_acamaz(s):
    s.ekranlar[2] = {"gonder": lambda m: None, "bilgi": {"arayuz": "komut"}}
    s.ekran_mesaji(2, {"tur": "telefon_kilit_ac"})
    assert s._telefon_pin is None
    s.ekran_mesaji(1, {"tur": "telefon_kilit_ac"})
    s.ekran_mesaji(2, {"tur": "telefon_pin", "kod": "112", "pin": "482913"})
    assert KILIT_AC not in s.istemci.yollar()


def test_acil_cevrimdisi_ve_kapali_ayarda_sayfa_acilmaz(s):
    s.acil = {"id": 1, "tur": "acil", "baslik": "Deneme", "metin": "Deneme", "bitis": time.time() + 60}
    s._telefon_iste()
    assert s._telefon_pin is None
    s.acil = None
    s._telefon_iste()
    s.son_temas = 0
    s._telefon_denetle()
    assert s._telefon_pin is None and s.gorunum()["telefon"]["kilit_ac"] is False
    s.son_temas = time.time()
    s._yanit_isle({"ayar": {"yoklama_etkin": True}})  # alan yok: eski sunucu ya da kapalı
    assert s.gorunum()["telefon"] is None


def test_bosta_kalan_sayfa_kapanir(s):
    s._telefon_iste()
    s._telefon_pin["son_dokunma"] -= 91
    s._telefon_denetle()
    assert s._telefon_pin is None and s.kilitli


def test_onceki_kilidin_gec_yaniti_yeni_kilidi_acmaz(s):
    s.ekran_mesaji(1, {"tur": "telefon_kilit_ac"})
    sayfa = s._telefon_pin
    s.komut_uygula({"tur": "kilit_ac"})
    s.komut_uygula({"tur": "kilitle"})
    s._telefon_kilit_gonder(sayfa, "112", "482913")
    assert s.kilitli and s._telefon_devam is None


@pytest.mark.parametrize("veri", [{}, {"kaynak": "program", "sure_sn": 600}])
def test_yeniden_kilitlenince_gecis_hakki_aninda_duser(s, veri):
    ac(s)
    assert s._telefon_devam
    s.komut_uygula({"tur": "kilitle", "veri": veri})
    assert s.kilitli and s._telefon_devam is None


@pytest.mark.parametrize("sayfa", ["telefon", "usb"])
def test_bekleme_bitmeden_kod_sayfasi_kapanmaz(s, sayfa, monkeypatch):
    an = {"t": time.monotonic()}
    monkeypatch.setattr(time, "monotonic", lambda: an["t"])
    p = {"hata": "çok", "istek": False, "bekleme_bitis": an["t"] + 120, "son_dokunma": an["t"]}
    monkeypatch.setattr(s, "_usb_kilit_acilabilir", lambda: True)
    setattr(s, f"_{sayfa}_pin", p)
    denetle = s._telefon_denetle if sayfa == "telefon" else s._usb_denetle
    yayin = []
    monkeypatch.setattr(s, "yayinla", lambda: yayin.append(1))
    an["t"] += 100
    s.son_temas = time.time()
    denetle()
    assert getattr(s, f"_{sayfa}_pin") is p and p["bekleme_bitis"] and yayin  # açık kalır, kalan süre sayar
    an["t"] += 21
    denetle()
    assert getattr(s, f"_{sayfa}_pin") is p and p["bekleme_bitis"] == 0 and p["hata"] == ""
    an["t"] += 91
    denetle()
    assert getattr(s, f"_{sayfa}_pin") is None


def test_usb_takiliyken_yoklama_anahtar_sahibinin_adina_acilir(s):
    ayarlar = {"telefon_kodu": {"etkin": True, "kilit_acar": True}, "yoklama_etkin": True, "usb_anahtar": {"etkin": True}}
    s._yanit_isle({"ayar": ayarlar})
    ac(s)
    assert s._telefon_devam
    tak(s)
    s.ekran_mesaji(1, {"tur": "yoklama_ac"})
    assert "/ajan/usb/yoklama" in s.istemci.yollar() and YOKLAMA not in s.istemci.yollar()
    assert s._telefon_devam is None
