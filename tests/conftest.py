"""Ortak fikstürler. Eski test dosyaları kendi yerel `ortam` fikstürlerini kullanmayı sürdürür."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def saat(monkeypatch):
    """vt.simdi()'yi elle ilerletilen sabit bir saate bağlar (pazartesi 16.11.2026 09:00)."""
    from yardimci import an

    from tahta_sunucu import vt

    class Saat:
        def __init__(self):
            self.t = int(an(16, 9).timestamp())

        def ayarla(self, zaman) -> None:
            self.t = int(zaman.timestamp())

        def ilerlet(self, saniye: int) -> None:
            self.t += saniye

    s = Saat()
    monkeypatch.setattr(vt, "simdi", lambda: s.t)
    return s


@pytest.fixture()
def uygulama(tmp_path, monkeypatch, saat):
    monkeypatch.setenv("TAHTA_VERI_DIZINI", str(tmp_path))
    from tahta_sunucu import web

    return web.uygulama_olustur("ab" * 32)


@pytest.fixture()
def panel(uygulama):
    return TestClient(uygulama, client=("127.0.0.1", 50000), follow_redirects=False)


@pytest.fixture()
def tahta(uygulama):
    return TestClient(uygulama, client=("10.0.0.20", 40000))


@pytest.fixture(autouse=True)
def hizli_test(request, monkeypatch):
    """Test takımının süresi için iki pahalı işi hafifletir (programın davranışı değişmez):

    - Parola/PIN özeti (scrypt) n=2**8 ile hesaplanır. Özet biçimi ve doğrulama aynıdır; değiştirge özete yazılmadığı
      için aynı test içinde üretilen her özet aynı değerle doğrulanır. Üretim değerini sınayan test
      `@pytest.mark.gercek_scrypt` ile işaretlenir ve hafifletilmez.
    - SQLite `synchronous` OFF: geçici veritabanında her işlemde diske kesin yazma beklenmez.

    Ölçüm (06.12.2026, Windows): kurulum süresinin ~%25'i scrypt'ti; CI Windows işi 30 dk sınırına yaklaşıyordu.
    """
    from tahta_sunucu import guvenlik, vt

    if request.node.get_closest_marker("gercek_scrypt") is None:
        monkeypatch.setattr(guvenlik, "_N", 2**8)
    monkeypatch.setattr(vt, "SENKRON", "OFF")


@pytest.fixture(autouse=True)
def ag_kapali(monkeypatch):
    """Test takımı GERÇEK AĞA ÇIKMAZ: GitHub sürüm denetiminin ağ kapısı her testte sahtesiyle değişir.

    Denetim tetiklenirse (zamanlayıcı ya da "Şimdi denetle") istek yerine hata üretilir; sonuç "ulaşılamadı"
    olur. `cagrilar` tetiklenme sayısını tutar. Kendi getiricisini veren test `uygulama_olustur(...,
    guncelleme_getirici=...)` ya da `guncelleme.Denetleyici(getirici)` kullanır.
    """
    from tahta_sunucu import guncelleme

    cagrilar: list[str] = []

    def yasak(*a, **kw):
        cagrilar.append("ag")
        raise guncelleme.GuncellemeHatasi("testlerde ağ kapalı")

    monkeypatch.setattr(guncelleme, "github_getir", yasak)
    monkeypatch.setattr(guncelleme, "_ac", yasak)
    return cagrilar
