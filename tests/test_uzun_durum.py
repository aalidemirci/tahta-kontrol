"""0.28.1: tek tahtanın aşırı uzun ya da bozuk durumu paneli ve otomatik kapatmayı düşürmez."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from yardimci import bekle, kimlik, kur_ve_gir, sorgu, tahta_ekle, yeni_ajan_durumu

from tahta_sunucu import acil, sinav, vt, web

SAYFALAR = ("/", "/tahtalar", "/api/durum", "/envanter", "/acil", "/ayarlar/sunucu")


@pytest.fixture()
def okul(panel, tahta):
    kur_ve_gir(panel)
    return tahta_ekle(panel, tahta, "T1"), tahta_ekle(panel, tahta, "T2")


def acilir(panel, tahta_id):
    for yol in (*SAYFALAR, f"/tahta/{tahta_id}", f"/tahta/{tahta_id}?sekme=bakim"):
        assert panel.get(yol).status_code == 200, yol


def test_uzun_durum_gecerli_json_olarak_kisaltilir(panel, tahta, okul):
    durum = yeni_ajan_durumu(kilitli=True, ekranlar=[{"arayuz": "gtk3", "dolgu": "x" * 30000}], dolgu="y" * 30000)
    bekle(tahta, okul[0], durum)
    ham = sorgu("SELECT durum_json FROM tahta WHERE id = ?", kimlik(okul[0]))[0]["durum_json"]
    sakli = json.loads(ham)
    assert len(ham) <= web.DURUM_EN_UZUN and "dolgu" not in ham
    assert sakli["kilitli"] is True and acil.ekran_var(sakli) and sakli["yetenekler"] == durum["yetenekler"]
    acilir(panel, kimlik(okul[0]))


def test_cok_alanli_uzun_durum_siniri_asmaz():
    metin = web.durum_metni({"kilitli": True, **{f"a{i}": "z" * 1500 for i in range(40)}})
    assert len(metin) <= web.DURUM_EN_UZUN and json.loads(metin)["kilitli"] is True


def test_olagan_durum_oldugu_gibi_saklanir():
    durum = yeni_ajan_durumu(ekranlar=[{"arayuz": "gtk3", "genislik": 1920}])
    assert json.loads(web.durum_metni(durum)) == durum


@pytest.mark.parametrize("bozuk", ['{"kilitli": true, "ekranlar": [{"ara', "[]", ""])
def test_onceden_bozuk_saklanmis_durum_paneli_dusurmez(panel, okul, bozuk):
    with vt.islem() as b:
        b.execute("UPDATE tahta SET durum_json = ? WHERE id = ?", (bozuk, kimlik(okul[0])))
    acilir(panel, kimlik(okul[0]))


@pytest.mark.parametrize("bozuk", ['{"sinav": {"ki', "[]", "3", "", None])
def test_bozuk_durum_sinav_ozetini_dusurmez(bozuk):
    ozet = sinav.tahta_durum_ozeti({"durum_json": bozuk, "son_gorulme": 100}, 1, 1, 50)
    assert ozet["cevrimici"] is True and ozet["ekran"] is None


@pytest.mark.parametrize("ekranlar", [5, True, "gtk3", {"arayuz": "gtk3"}])
def test_beklenmedik_bicimde_ekranlar_paneli_dusurmez(panel, tahta, okul, ekranlar):
    assert acil.ekran_var({"ekranlar": ekranlar}) is False
    bekle(tahta, okul[0], yeni_ajan_durumu(ekranlar=ekranlar))
    acilir(panel, kimlik(okul[0]))


@pytest.mark.parametrize("oturum", ["ogretmen", ["x"], {"sinif": ["ogretmen"]}, None])
def test_beklenmedik_bicimde_oturum_paneli_dusurmez(panel, tahta, okul, oturum):
    bekle(tahta, okul[0], yeni_ajan_durumu(oturum=oturum))
    acilir(panel, kimlik(okul[0]))


def test_durum_json_yalniz_acil_durum_oku_ile_cozulur():
    """CLAUDE.md kuralı (0.28.1): sunucuda `durum_json`'u çıplak `json.loads` ile çözen başka yer yoktur."""
    cozen = re.compile(r"""json\.loads\([^)\n]*\[["']durum_json["']\]""")
    klasor = Path(acil.__file__).parent
    yerler = {d.name: len(cozen.findall(d.read_text(encoding="utf-8"))) for d in klasor.glob("*.py")}
    assert {ad: n for ad, n in yerler.items() if n} == {"acil.py": 1}
