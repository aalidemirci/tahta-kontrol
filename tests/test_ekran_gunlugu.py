"""Ekran yardımcısının tanılama günlüğü (0.26.1): kişi verisi yazmaz, sınırlıdır, hata yardımcıyı durdurmaz."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from tahta_ajan import ekran_gunlugu as eg
from tahta_ajan import yuzer

KOK = Path(__file__).resolve().parents[1]


def test_yol_xdg_cache_ya_da_ev():
    assert eg.gunluk_yolu({"XDG_CACHE_HOME": "/c", "HOME": "/h"}) == os.path.join("/c", "tahta-kontrol", "ekran.log")
    assert eg.gunluk_yolu({"HOME": "/h"}) == os.path.join("/h", ".cache", "tahta-kontrol", "ekran.log")
    assert eg.gunluk_yolu({}) is None


def test_deger_yalniz_guvenli_karakter_ve_kisa():
    assert eg.deger("Ayşe Yılmaz /home/ogretmen") == "Ay_e_Y_lmaz__home_ogretmen"
    assert len(eg.deger("x" * 500)) == eg.DEGER_EN_UZUN
    assert eg.deger(True) == "1" and eg.deger(3) == "3" and eg.deger(None) == "-" and eg.deger(1.5) == "1.50"


def test_satir_bicimi():
    s = eg.satir("basladi", an=0.0, pid=7, surum="0.26.1", yeniden=True)
    assert s.endswith(" pid=7 basladi surum=0.26.1 yeniden=1\n")


def test_yazar_dakika_siniri_ve_atlanan_sayisi(tmp_path):
    an = [1000.0]
    g = eg.Gunluk(str(tmp_path / "a" / "ekran.log"), saat=lambda: an[0])
    for _ in range(eg.DAKIKADA_EN_COK + 30):
        g.yaz("dokunma")
    an[0] += 60
    g.yaz("sonra")
    satirlar = (tmp_path / "a" / "ekran.log").read_text(encoding="utf-8").splitlines()
    assert len(satirlar) == eg.DAKIKADA_EN_COK + 2
    assert "satir_atlandi sayi=30" in satirlar[-2]
    assert satirlar[-1].endswith(" sonra")


def test_boyut_asilinca_yedege_doner(tmp_path, monkeypatch):
    monkeypatch.setattr(eg, "GUNLUK_EN_BUYUK", 100)
    yol = tmp_path / "ekran.log"
    g = eg.Gunluk(str(yol))
    for i in range(20):
        g.dakika = -1  # dakika sınırına takılmasın
        g.yaz("olay", no=i)
    assert (tmp_path / "ekran.log.1").exists()
    assert yol.stat().st_size < 300


def test_yazma_hatasi_yutulur(tmp_path):
    engel = tmp_path / "dosya"
    engel.write_text("x")
    g = eg.Gunluk(str(engel / "alt" / "ekran.log"))  # üst "dizin" bir dosya: yazılamaz
    g.yaz("olay")  # istisna çıkmaz
    eg.Gunluk("").yaz("olay")


def test_hata_iletisi_yazilmaz_yalniz_tur_ve_konum(tmp_path):
    g = eg.Gunluk(str(tmp_path / "ekran.log"))
    try:
        raise ValueError("Ayşe Yılmaz 12345678901")
    except ValueError:
        tur, _, iz = sys.exc_info()
        g.hata("yakalanmamis_hata", tur, iz)
    metin = (tmp_path / "ekran.log").read_text(encoding="utf-8")
    assert "tur=ValueError" in metin and "test_ekran_gunlugu.py:" in metin
    assert "Ay" not in metin.split("pid=")[1] and "12345678901" not in metin
    assert str(tmp_path.parent) not in metin  # dizin yok, yalnız dosya adı


def test_diger_yardimcilar_proc_taramasi(tmp_path):
    def surec(pid, cmd, durum="S"):
        d = tmp_path / str(pid)
        d.mkdir()
        (d / "cmdline").write_bytes(b"\0".join(cmd) + b"\0")
        (d / "stat").write_bytes(f"{pid} (python3) {durum} 1 2".encode())

    surec(10, [b"python3", b"-m", b"tahta_ajan", b"ekran"])
    surec(11, [b"python3", b"-m", b"tahta_ajan", b"ekran"])  # kendisi
    surec(12, [b"python3", b"-m", b"tahta_ajan", b"servis"])
    surec(13, [b"python3", b"-m", b"tahta_ajan", b"ekran"], durum="Z")
    (tmp_path / "self").mkdir()
    uid = os.stat(tmp_path / "10").st_uid
    assert eg.diger_yardimcilar(str(tmp_path), benim=11, uid=uid) == 1
    assert eg.diger_yardimcilar(str(tmp_path / "yok"), benim=11, uid=uid) == -1


def test_donma_bekcisi_bir_kez_yazar_ve_donusu_yazar(tmp_path):
    an = [0.0]
    g = eg.Gunluk(str(tmp_path / "ekran.log"))
    b = eg.DonmaBekcisi(g, esik=3.0, saat=lambda: an[0])
    an[0] = 2.0
    b.denetle()
    an[0] = 5.0
    b.denetle()
    an[0] = 9.0
    b.denetle()  # aynı donma ikinci kez yazılmaz
    b.nabiz()
    satirlar = (tmp_path / "ekran.log").read_text(encoding="utf-8").splitlines()
    assert len(satirlar) == 2
    assert "ana_dongu_tepkisiz sn=5.00 yer=" in satirlar[0]
    assert "ana_dongu_dondu sn=9.00" in satirlar[1]


def test_takili_basis_on_saniyede_biter():
    assert not yuzer.takili_basis_mi(100.0, 95.0, True)
    assert yuzer.takili_basis_mi(100.0, 100.0 - yuzer.TAKILMA_SN, True)
    assert not yuzer.takili_basis_mi(100.0, 0.0, False)
    # Takılma süresi dokunma gölgesinden ve menünün kendiliğinden kapanmasından ayrı ve uzundur.
    assert yuzer.TAKILMA_SN > yuzer.DOKUNMA_GOLGESI_SN


def test_ekran_ve_yuzer_gunluge_durum_icerigi_yazmaz():
    """Günlüğe giden alanlar sabit adlıdır: durum iletisinden yalnız `surum` okunur (duyuru, ad, ders yok)."""
    import re

    for dosya, en_az in (("tahta_ajan/ekran.py", 7), ("tahta_ajan/yuzer.py", 12)):
        kaynak = (KOK / dosya).read_text(encoding="utf-8")
        cagrilar = re.findall(r"(?:gunluk\.yaz|self\._yaz)\(([^\n]*)", kaynak)
        assert len(cagrilar) >= en_az, dosya
        for cagri in cagrilar:
            assert "durum.get" not in cagri and "metin" not in cagri, cagri
    ekran = (KOK / "tahta_ajan/ekran.py").read_text(encoding="utf-8")
    assert 'os.environ[ekran_gunlugu.YENIDEN_ORTAM] = "1"' in ekran
