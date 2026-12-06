"""Ajanın yerel soketi ve gizli dosya yazımı (0.24.1, bağımsız inceleme bulguları 1 ve 2).

Yerel soket: satır sınırı, yarım ilk satırın zaman aşımı, eşzamanlı bağlantı sınırı ve kısa ömürlü komut
istemcisinin (`arayuz: komut`) ekran iletilerini gönderememesi. Dosya: geçici dosya baştan 0600 açılır,
eski yarım dosya temizlenir, içerik tam yazılır.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import time

import pytest


@pytest.fixture
def ajan(tmp_path, monkeypatch):
    monkeypatch.setenv("TAHTA_AJAN_DIZIN", str(tmp_path / "ayar"))
    monkeypatch.setenv("TAHTA_AJAN_DURUM", str(tmp_path / "durum"))
    from tahta_ajan import ayar
    from tahta_ajan import servis as servis_mod

    monkeypatch.setattr(servis_mod.sistem, "ag_bilgisi", lambda *a: {})
    monkeypatch.setattr(servis_mod.sistem, "etkin_oturum", lambda: {"sinif": "ogretmen", "tur": "x11"})
    monkeypatch.setattr(servis_mod.sistem, "yerel_baglanti_uid", lambda *a: None)
    with socket.socket() as bos:
        bos.bind(("127.0.0.1", 0))
        port = bos.getsockname()[1]
    monkeypatch.setattr(ayar, "YEREL_PORT", port)
    return servis_mod, port


def _kapandi_mi(soket: socket.socket, sure: float = 5.0) -> bool:
    """Karşı taraf bağlantıyı kapattı mı? (gelen veriyi okuyup atar)"""
    soket.settimeout(sure)
    bitis = time.monotonic() + sure
    try:
        while time.monotonic() < bitis:
            if not soket.recv(65536):
                return True
    except (ConnectionResetError, ConnectionAbortedError):
        return True
    except TimeoutError:
        return False
    return False


def _sunucu(servis_mod):
    s = servis_mod.Servis()
    return s, s._yerel_sunucu()


def _kapat(yerel):
    yerel.shutdown()
    yerel.server_close()


def _gonder(soket, *iletiler):
    for m in iletiler:
        soket.sendall((json.dumps(m) + "\n").encode())


def test_satir_siniri_asilinca_baglanti_kapanir(ajan):
    servis_mod, port = ajan
    s, yerel = _sunucu(servis_mod)
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as soket:
            _gonder(soket, {"tur": "merhaba", "arayuz": "komut"})
            # Satır sonu olmadan sınırdan büyük veri: servis belleğe biriktirmez, bağlantıyı keser.
            try:
                soket.sendall(b"x" * (servis_mod.YEREL_SATIR_EN_COK + 10))
            except OSError:
                pass  # karşı taraf kapattıysa gönderim yarıda kalabilir
            assert _kapandi_mi(soket)
        bitis = time.monotonic() + 5
        while s.ekranlar and time.monotonic() < bitis:
            time.sleep(0.02)
        assert s.ekranlar == {} and s._yerel_baglanti == 0
    finally:
        _kapat(yerel)


def test_yarim_ilk_satir_sure_dolunca_kapanir(ajan, monkeypatch):
    servis_mod, port = ajan
    monkeypatch.setattr(servis_mod, "YEREL_ILK_SATIR_SN", 0.3)
    s, yerel = _sunucu(servis_mod)
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as soket:
            soket.sendall(b'{"tur": "merh')  # satır sonu hiç gelmez
            assert _kapandi_mi(soket, 3)
        assert s.ekranlar == {}
    finally:
        _kapat(yerel)


def test_hic_satir_gelmeyen_baglanti_eskisi_gibi_ekran_sayilir(ajan, monkeypatch):
    """Kural 20: ilk satır gelmezse bağlantı ekran yardımcısı sayılır (eski davranış değişmedi)."""
    servis_mod, port = ajan
    monkeypatch.setattr(servis_mod, "YEREL_ILK_SATIR_SN", 0.2)
    s, yerel = _sunucu(servis_mod)
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as soket:
            with soket.makefile("rb") as akis:
                ilk = json.loads(akis.readline())
            assert ilk["tur"] == "durum"
            with s.kilit:
                assert [e["komut"] for e in s.ekranlar.values()] == [False]
    finally:
        _kapat(yerel)


def test_eszamanli_baglanti_siniri(ajan, monkeypatch):
    servis_mod, port = ajan
    monkeypatch.setattr(servis_mod, "YEREL_BAGLANTI_EN_COK", 2)
    s, yerel = _sunucu(servis_mod)
    acik = []
    try:
        for _ in range(2):
            soket = socket.create_connection(("127.0.0.1", port), timeout=5)
            _gonder(soket, {"tur": "merhaba", "arayuz": "komut"})
            acik.append(soket)
        bitis = time.monotonic() + 5
        while len(s.ekranlar) < 2 and time.monotonic() < bitis:
            time.sleep(0.02)
        assert len(s.ekranlar) == 2
        with socket.create_connection(("127.0.0.1", port), timeout=5) as fazla:
            assert _kapandi_mi(fazla)
        assert len(s.ekranlar) == 2
        # Biri ayrılınca yer açılır.
        acik.pop().close()
        bitis = time.monotonic() + 5
        while s._yerel_baglanti > 1 and time.monotonic() < bitis:
            time.sleep(0.02)
        with socket.create_connection(("127.0.0.1", port), timeout=5) as yeni:
            _gonder(yeni, {"tur": "merhaba", "arayuz": "komut"})
            assert not _kapandi_mi(yeni, 0.5)
    finally:
        for soket in acik:
            soket.close()
        _kapat(yerel)


# ---- komut istemcisinin gönderebildikleri ---------------------------------------------
def _servis(servis_mod, monkeypatch):
    s = servis_mod.Servis()
    monkeypatch.setattr(s, "yayinla", lambda: None)  # yalnız iletinin işlenip işlenmediği sınanır
    monkeypatch.setattr(s, "bildir", lambda: None)
    gelen = []
    s.ekranlar[1] = {"gonder": gelen.append, "bilgi": {"arayuz": "ekran"}, "uid": None, "komut": False}
    s.ekranlar[2] = {"gonder": gelen.append, "bilgi": {"arayuz": "komut"}, "uid": None, "komut": True}
    return s, gelen


def test_komut_istemcisi_kilit_kodu_ve_ekran_iletisi_gonderemez(ajan, monkeypatch):
    servis_mod, _ = ajan
    s, _ = _servis(servis_mod, monkeypatch)
    denenen = []
    monkeypatch.setattr(s, "_kod_dene", denenen.append)
    s.duyuru = {"kapatilabilir": True, "bitis": time.time() + 60}
    s.kapatma = {"bitis": time.time() + 60}
    for ileti in (
        {"tur": "kod", "kod": "0000"}, {"tur": "duyuru_kapat"}, {"tur": "kapatma_iptal"},
        {"tur": "cevrimdisi_ac"}, {"tur": "gozetmen_kod", "kod": "123456"}, {"tur": "yoklama_pin", "pin": "1"},
    ):  # fmt: skip
        s.ekran_mesaji(2, ileti)
    assert denenen == [] and s.duyuru is not None and s.kapatma is not None
    # Aynı iletiler ekran yardımcısından gelince işlenir.
    s.ekran_mesaji(1, {"tur": "kod", "kod": "0000"})
    s.ekran_mesaji(1, {"tur": "duyuru_kapat"})
    assert denenen == ["0000"] and s.duyuru is None


def test_komut_istemcisi_yoklama_ac_ve_ariza_gonderebilir(ajan, monkeypatch):
    servis_mod, _ = ajan
    s, gelen = _servis(servis_mod, monkeypatch)
    acilan, arizalar = [], []
    monkeypatch.setattr(s, "_yoklama_ac", lambda: acilan.append(1))
    monkeypatch.setattr(s, "ariza_bildir", lambda k, a: arizalar.append(k) or (True, "tamam"))
    s.ekran_mesaji(2, {"tur": "yoklama_ac"})
    s.ekran_mesaji(2, {"tur": "ariza", "kategori": "ses", "aciklama": ""})
    assert acilan == [1] and arizalar == ["ses"] and gelen[-1]["tur"] == "ariza_sonuc"


def test_komut_istemcisi_sonradan_ekran_diye_tanitamaz(ajan, monkeypatch):
    servis_mod, _ = ajan
    s, _ = _servis(servis_mod, monkeypatch)
    s.ekran_mesaji(2, {"tur": "merhaba", "arayuz": "ekran"})
    assert s.ekranlar[2]["bilgi"]["arayuz"] == "komut"
    denenen = []
    monkeypatch.setattr(s, "_kod_dene", denenen.append)
    s.ekran_mesaji(2, {"tur": "kod", "kod": "0000"})
    assert denenen == []


# ---- gizli dosya yazımı ----------------------------------------------------------------
def test_atomik_yaz_icerik_tam_gecici_kalmaz_eski_yarim_dosya_temizlenir(tmp_path):
    from tahta_ajan import ayar

    yol = tmp_path / "a" / "ajan.json"
    gecici = yol.with_suffix(".yeni")
    gecici.parent.mkdir()
    gecici.write_text("yarım kalmış eski yazım")
    ayar.atomik_yaz(yol, b'{"anahtar": "x"}', gecici, gizli=True)
    assert yol.read_bytes() == b'{"anahtar": "x"}' and not gecici.exists()
    ayar.atomik_yaz(yol, b"{}", gecici, gizli=True)
    assert yol.read_bytes() == b"{}"


@pytest.mark.skipif(sys.platform.startswith("win"), reason="POSIX izinleri")
def test_atomik_yaz_gizli_dosya_bastan_0600_ve_bag_izlenmez(tmp_path, monkeypatch):
    from tahta_ajan import ayar

    yol = tmp_path / "ajan.json"
    gecici = yol.with_suffix(".yeni")
    acilan = []
    asil = os.open

    def izle(yolu, bayrak, mod=0o777, *a, **k):
        if str(yolu) == str(gecici):
            acilan.append((bayrak, mod))
        return asil(yolu, bayrak, mod, *a, **k)

    monkeypatch.setattr(ayar.os, "open", izle)
    hedef = tmp_path / "baska"
    gecici.symlink_to(hedef)  # yerine konmuş bağ silinir, izlenmez
    ayar.atomik_yaz(yol, b"{}", gecici, gizli=True)
    assert acilan and acilan[0][1] == 0o600 and acilan[0][0] & os.O_EXCL and acilan[0][0] & os.O_NOFOLLOW
    assert (yol.stat().st_mode & 0o777) == 0o600 and not hedef.exists()


def test_ajan_json_ve_durum_atomik_yazimdan_gecer(ajan, monkeypatch):
    servis_mod, _ = ajan
    from tahta_ajan import ayar

    cagri = []
    asil = ayar.atomik_yaz
    monkeypatch.setattr(ayar, "atomik_yaz", lambda yol, icerik, gecici, gizli: cagri.append((yol.name, gizli)) or asil(yol, icerik, gecici, gizli))
    ayar.yaz({"sunucu": "https://10.0.0.1:8788"})
    ayar.durum_yaz({"kilitli": False})
    ayar.logo_yaz(b"\x89PNG")
    assert cagri == [("ajan.json", True), ("durum.json", True), ("logo", True)]
    assert ayar.oku() == {"sunucu": "https://10.0.0.1:8788"} and ayar.durum_oku() == {"kilitli": False}


def test_kur_betigi_ajan_jsonu_bastan_0600_acar():
    from pathlib import Path

    metin = (Path(__file__).parents[1] / "tahta_sunucu" / "ajan_paket" / "kur.sh").read_text(encoding="utf-8")
    assert "os.O_EXCL | os.O_NOFOLLOW, 0o600" in metin and "os.fsync" in metin
    assert "os.chmod(yol" not in metin
    metin.encode("ascii")  # kural 9: kur.sh iletileri ASCII
