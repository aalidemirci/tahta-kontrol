"""Kilit ekranı sayaçları (0.26.0, kural 43): sunucu tarafı.

Gün sayacı ve deneme sayacının panelden eklenmesi, tahtaya giden durum (`ayar.sayaclar`, `ayar.deneme`), yetenek
kapısı, ayar nöbetçisi, saatli başlangıç ve ajanla eşlenen sınırlar. Bütün veriler UYDURMADIR.
"""

from __future__ import annotations

import pytest
from yardimci import bekle, gir, ileti, kullanici_ekle, kur_ve_gir, sorgu, tahta_ekle

from tahta_ajan import sayac as ajan_sayac
from tahta_sunucu import sayac, vt

YENI = {"kilitli": True, "yetenekler": ["acil", "duyuru_id", "program_kilidi", "sayac"],
        "ekranlar": [{"arayuz": "gtk3"}]}  # fmt: skip
ESKI = {"kilitli": True, "yetenekler": ["acil", "duyuru_id", "program_kilidi"], "ekranlar": [{"arayuz": "gtk3"}]}


@pytest.fixture
def okul(panel, tahta, saat):
    kur_ve_gir(panel)
    return {"yeni": tahta_ekle(panel, tahta, "T-01", YENI, surum="0.26.0"),
            "eski": tahta_ekle(panel, tahta, "T-02", ESKI, surum="0.25.0")}  # fmt: skip


def ayar(tahta, basliklar, durum=None) -> dict:
    return bekle(tahta, basliklar, durum or YENI, surum="0.26.0")["ayar"]


def gun_ekle(panel, **alanlar):
    veri = {"tur": "gun", "ad_secim": "TYT", "tarih": "2027-06-19", "kime": "tumu", **alanlar}
    return panel.post("/sayaclar", data=veri)


def deneme_ekle(panel, **alanlar):
    veri = {"tur": "deneme", "ad_secim": "", "ad_serbest": "TYT denemesi", "sure_dk": "135", "baslangic": "hemen",
            "kime": "tumu", **alanlar}  # fmt: skip
    return panel.post("/sayaclar", data=veri)


def test_sinirlar_ajanla_ayni():
    assert sayac.AD_EN_UZUN == ajan_sayac.AD_EN_UZUN
    assert sayac.GUN_EN_COK == ajan_sayac.GUN_EN_COK
    assert sayac.DENEME_SURE_DK == ajan_sayac.DENEME_SURE_DK
    assert sayac.GUN_UZAK_EN_COK <= ajan_sayac.GUN_EN_BUYUK


def test_sayfa_acilir_ve_gun_sayaci_tahtaya_gider(panel, tahta, okul):
    assert panel.get("/sayaclar").status_code == 200
    yanit = gun_ekle(panel)
    assert yanit.status_code == 303 and ileti(yanit) == "Gün sayacı 2 tahtaya eklendi."
    # 16.11.2026 → 19.06.2027
    g = ayar(tahta, okul["yeni"])["sayaclar"]
    assert g["liste"] == [{"id": 1, "ad": "TYT", "gun": 215}] and 60 <= g["gecerli_sn"] <= 86400
    # Eski ajana alan gitmez.
    assert "sayaclar" not in ayar(tahta, okul["eski"], ESKI) and "deneme" not in ayar(tahta, okul["eski"], ESKI)
    assert sorgu("SELECT ayrinti FROM kayit WHERE islem = 'Gün sayacı eklendi'") == [{"ayrinti": "#1 TYT · 2 tahta"}]


def test_gun_sayaclari_en_yakin_once_en_cok_uc_ve_gizlenen_gitmez(panel, tahta, okul):
    for ad, tarih in (("AYT", "2027-06-20"), ("LGS", "2027-06-13"), ("TYT", "2027-06-19"), ("YDT", "2027-06-21")):
        gun_ekle(panel, ad_secim=ad, tarih=tarih)
    adlar = [o["ad"] for o in ayar(tahta, okul["yeni"])["sayaclar"]["liste"]]
    assert adlar == ["LGS", "TYT", "AYT"]
    lgs = sorgu("SELECT id FROM sayac WHERE ad = 'LGS'")[0]["id"]
    panel.post(f"/sayaclar/{lgs}/gorunur", data={"gorunur": "0"})
    assert [o["ad"] for o in ayar(tahta, okul["yeni"])["sayaclar"]["liste"]] == ["TYT", "AYT", "YDT"]
    panel.post(f"/sayaclar/{lgs}/sil")
    assert sorgu("SELECT COUNT(*) AS n FROM sayac_tahta WHERE sayac_id = ?", lgs)[0]["n"] == 0


def test_gun_sayaci_bugun_sifir_tarihten_sonra_kalkar(panel, tahta, okul, saat):
    gun_ekle(panel, tarih="2026-11-17")
    assert ayar(tahta, okul["yeni"])["sayaclar"]["liste"][0]["gun"] == 1
    saat.ilerlet(86400)
    assert ayar(tahta, okul["yeni"])["sayaclar"]["liste"][0]["gun"] == 0
    saat.ilerlet(86400)
    assert ayar(tahta, okul["yeni"])["sayaclar"]["liste"] == []


@pytest.mark.parametrize("alanlar, parca", [
    ({"tarih": "2026-11-15"}, "Geçmiş"),
    ({"tarih": "2031-01-01"}, "üç yıl"),
    ({"ad_secim": "", "ad_serbest": ""}, "adını"),
    ({"ad_secim": "", "ad_serbest": "x" * 41}, "en çok 40"),
    ({"ad_secim": "", "ad_serbest": "Deneme 12345678950"}, "T.C."),
])  # fmt: skip
def test_gun_sayaci_dogrulama(panel, okul, alanlar, parca):
    yanit = gun_ekle(panel, **alanlar)
    assert yanit.status_code == 400 and parca in yanit.text
    assert sorgu("SELECT COUNT(*) AS n FROM sayac")[0]["n"] == 0


def test_deneme_hemen_baslar_kalan_azalir_bitince_kalkar(panel, tahta, okul, saat):
    yanit = deneme_ekle(panel)
    assert ileti(yanit) == "Deneme sayacı 2 tahtada başladı."
    d = ayar(tahta, okul["yeni"])["deneme"]
    assert d["ad"] == "TYT denemesi" and d["kalan_sn"] == d["toplam_sn"] == 135 * 60 and d["bitis_saati"] == "11:15"
    saat.ilerlet(600)
    assert ayar(tahta, okul["yeni"])["deneme"]["kalan_sn"] == 125 * 60
    saat.ilerlet(125 * 60)
    assert ayar(tahta, okul["yeni"])["deneme"] is None


def test_deneme_bitir(panel, tahta, okul):
    deneme_ekle(panel)
    kimlik_ = sorgu("SELECT id FROM sayac")[0]["id"]
    assert ileti(panel.post(f"/sayaclar/{kimlik_}/bitir")) == "Deneme sayacı bitirildi."
    assert ayar(tahta, okul["yeni"])["deneme"] is None
    yanit = panel.post(f"/sayaclar/{kimlik_}/bitir")
    assert "zaten bitmiş" in ileti(yanit)


def test_deneme_saatli_baslar_ve_bir_kez_uyandirir(panel, tahta, okul, saat):
    yanit = deneme_ekle(panel, baslangic="saat", bas_saat="10:00", sure_dk="40")
    assert "saatinde" in ileti(yanit)
    assert ayar(tahta, okul["yeni"])["deneme"] is None
    with vt.islem() as b:
        assert sayac.baslayanlar(b, saat.t) == []
    saat.ilerlet(3600)
    with vt.islem() as b:
        assert len(sayac.baslayanlar(b, saat.t)) == 2
        assert sayac.baslayanlar(b, saat.t) == []
    assert ayar(tahta, okul["yeni"])["deneme"]["toplam_sn"] == 2400


def test_deneme_gecmis_saat_yarina_kayar(panel, okul, saat):
    deneme_ekle(panel, baslangic="saat", bas_saat="08:00", sure_dk="40")
    s = sorgu("SELECT baslangic FROM sayac")[0]
    assert s["baslangic"] - saat.t == 23 * 3600


@pytest.mark.parametrize("sure", ["0", "301", "abc"])
def test_deneme_sure_siniri(panel, okul, sure):
    assert deneme_ekle(panel, sure_dk=sure).status_code == 400


def test_secili_tahtaya_gider(panel, tahta, okul):
    yeni_id = okul["yeni"]["X-Tahta-Id"]
    deneme_ekle(panel, kime="secim", hedef_tahta=yeni_id)
    assert sorgu("SELECT tahta_id FROM sayac_tahta") == [{"tahta_id": int(yeni_id)}]


def test_ayar_nobetcisiz_ezmez_yalniz_yonetici(panel, tahta, okul):
    gun_ekle(panel)
    deneme_ekle(panel)
    yanit = panel.post("/sayaclar/ayar", data={})
    assert "eksik" in ileti(yanit)
    with vt.islem() as b:
        assert sayac.ayar_al(b) == {"gun": True, "deneme": True}
    panel.post("/sayaclar/ayar", data={"sayac_formu": "1", "sayac_deneme": "1"})
    a = ayar(tahta, okul["yeni"])
    assert a["sayaclar"]["liste"] == [] and a["deneme"] is not None
    kullanici_ekle(panel, "idareci1")
    gir(panel, "idareci1")
    assert "yalnız yönetici" in ileti(panel.post("/sayaclar/ayar", data={"sayac_formu": "1"}))
