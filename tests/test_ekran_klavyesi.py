"""Kilit sırasında ETAP ekran klavyesinin gizlenmesi (0.31.1): sahte Gio ile, gerçek veri yolu yok."""

from __future__ import annotations

import inspect
from types import SimpleNamespace

from tahta_ajan import ekran, ekran_klavyesi


class Yol:
    def __init__(self, bozuk=False):
        self.cagrilar, self.cikis, self.bozuk = [], True, bozuk

    def set_exit_on_close(self, deger):
        self.cikis = deger

    def call(self, *deger):
        if self.bozuk:
            raise RuntimeError("kapalı")
        self.cagrilar.append(deger)


class Gio:
    BusType = SimpleNamespace(SESSION="oturum")
    DBusCallFlags = SimpleNamespace(NO_AUTO_START="baslatma")

    def __init__(self, yol=None, hata=None):
        self.yol, self.hata, self.geri = yol, hata, None

    def bus_get(self, tur, _iptal, geri):
        assert tur == "oturum"
        self.geri = geri

    def bus_get_finish(self, _sonuc):
        if self.hata:
            raise self.hata
        return self.yol

    def baglan(self):
        self.geri(None, "sonuc")


def test_kilitte_klavyeye_gizlen_komutu_gider_klavye_baslatilmaz():
    gio = Gio(Yol())
    g = ekran_klavyesi.Gizleyici(gio)
    gio.baglan()
    assert gio.yol.cagrilar == []  # kilit yokken klavyeye dokunulmaz
    g.gizle()
    (cagri,) = gio.yol.cagrilar
    assert cagri[:4] == ("org.eta.virtualkeyboard", "/VirtualKeyboard", "org.eta.virtualkeyboard", "hide")
    assert cagri[6] == "baslatma" and cagri[-1] is None  # yanıt beklenmez
    assert gio.yol.cikis is False  # veri yolu kapanınca kilit ekranı kapanmasın


def test_baglanti_kilitten_sonra_kurulursa_hemen_gizler_kilit_kalktiysa_gizlemez():
    gio = Gio(Yol())
    g = ekran_klavyesi.Gizleyici(gio)
    g.gizle()
    gio.baglan()
    assert len(gio.yol.cagrilar) == 1
    gio = Gio(Yol())
    g = ekran_klavyesi.Gizleyici(gio)
    g.gizle()
    g.birak()
    gio.baglan()
    assert gio.yol.cagrilar == []


def test_veri_yolu_yoksa_ya_da_bozuksa_kilit_etkilenmez():
    hatalar = []
    gio = Gio(hata=RuntimeError("yol yok"))
    g = ekran_klavyesi.Gizleyici(gio, hatalar.append)
    gio.baglan()
    g.gizle()
    gio = Gio(Yol(bozuk=True))
    g = ekran_klavyesi.Gizleyici(gio, hatalar.append)
    gio.baglan()
    g.gizle()
    g.gizle()
    assert len(hatalar) == 2  # her saniye yeniden yazılmaz


def test_ekran_yalniz_kilitte_gizler_kilit_kalkinca_birakir():
    kaynak = inspect.getsource(ekran)
    goster = kaynak.split("def _goster(self")[1].split("def _durum_bildir")[0]
    kilitli, acik = goster.split("            if kilit:")[1].split("            else:")
    assert "ekran_klavyesi.gizle()" in kilitli and "ekran_klavyesi.birak()" in acik.split("if ilk")[0]
    assert "ekran_klavyesi.birak()" in kaynak.split("def _gizle(self)")[1].split("def _klavye_kilitle")[0]
    saniye = kaynak.split("def _saniye(self)")[1].split("def _ciz(self)")[0]
    assert "if self.kilit_modu:\n                    self.ekran_klavyesi.gizle()" in saniye
