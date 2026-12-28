"""Telefon kodu (0.31.0, kural 48): TOTP, tanımlama, tek kullanım, kilit açma, yoklama. Bütün veriler UYDURMADIR."""

from __future__ import annotations

import base64
import html
import re

import pytest
from test_usb_anahtar import USB_DURUMU, anahtar_al, usb, usb_ayar
from test_yoklama import (  # noqa: F401
    YOKLAMA_DURUMU,
    ajan,
    baslat,
    hazir,
    ogretmen_ekle,
    tahta_ekle,
    tum_metin,
)
from yardimci import bekle, gir, ileti, kimlik, kullanici_ekle, sorgu

from tahta_sunucu import acil, sinav, vt
from tahta_sunucu import telefon_kod as tk
from tahta_sunucu import yoklama as yk

RFC_GIZLI = base64.b32encode(b"12345678901234567890").decode()


def ayar_ac(panel, **alanlar):
    form = {"bolum": "telefon_kodu", "tk_formu": "1", "tk_etkin": "1", "tk_kilit_acar": "1", **alanlar}
    return panel.post("/ayarlar", data={k: v for k, v in form.items() if v is not None})


@pytest.fixture()
def saat(monkeypatch):
    """vt.simdi'yi elle ilerletir: her adımda yeni kod."""
    an = {"t": vt.simdi()}
    monkeypatch.setattr(vt, "simdi", lambda: an["t"])

    def ilerlet(sn=tk.ADIM_SN):
        an["t"] += sn
        return an["t"]

    return ilerlet


def karekod_sayfasi(panel, oid):
    yanit = panel.post("/ogretmenler/telefon", data={"id": str(oid)})
    assert yanit.status_code == 200, ileti(yanit)
    belirtec = re.search(r'name="belirtec" value="([^"]+)"', yanit.text)[1]
    gizli = re.search(r'karekod-anahtar">([A-Z2-7 ]+)<', yanit.text)[1].replace(" ", "")
    return yanit, belirtec, gizli


def telefon_tanimla(panel, oid) -> str:
    _, belirtec, gizli = karekod_sayfasi(panel, oid)
    yanit = panel.post("/ogretmenler/telefon/dogrula", data={"belirtec": belirtec, "kod": simdiki(gizli)})
    assert yanit.status_code == 303 and "telefon tanımlandı" in ileti(yanit), yanit.text
    return gizli


def simdiki(gizli, kayma=0):
    return tk.kod_hesapla(gizli, vt.simdi() // tk.ADIM_SN + kayma)


def kilit_ac(tahta, h, pin, kod=None):
    return tahta.post("/ajan/telefon/kilit_ac", headers=h["basliklar"], json={"kod": kod or h["kod"], "pin": pin})


@pytest.fixture()
def telefonlu(hazir, panel, saat):  # noqa: F811
    assert "Telefon kodu açık" in ileti(ayar_ac(panel))
    gizli = telefon_tanimla(panel, hazir["ogretmen_id"])
    saat()
    return {**hazir, "gizli": gizli}


# ---- TOTP -------------------------------------------------------------------------------------
@pytest.mark.parametrize("an, kod", [(59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (20000000000, "353130")])
def test_kod_rfc6238_ornekleriyle_ayni(an, kod):
    assert tk.kod_hesapla(RFC_GIZLI, an // 30) == kod
    assert tk.adim_bul(RFC_GIZLI, kod, an) == an // 30


def test_kod_yalniz_bir_adim_payla_ve_dogru_bicimde_gecer():
    an = 1_800_000_000
    assert tk.adim_bul(RFC_GIZLI, tk.kod_hesapla(RFC_GIZLI, an // 30 - 1), an) == an // 30 - 1
    assert tk.adim_bul(RFC_GIZLI, tk.kod_hesapla(RFC_GIZLI, an // 30 + 1), an) == an // 30 + 1
    assert tk.adim_bul(RFC_GIZLI, tk.kod_hesapla(RFC_GIZLI, an // 30 - 2), an) is None
    for bozuk in ("", None, "12345", "1234567", "12345a", "١٢٣٤٥٦"):
        assert tk.adim_bul(RFC_GIZLI, bozuk, an) is None


def test_adreste_kisi_ve_okul_adi_yok_ve_karekod_cizilir():
    adres = tk.adres("112", RFC_GIZLI)
    assert adres.startswith("otpauth://totp/Tahta%20Kontrol:") and f"secret={RFC_GIZLI}" in adres and "112" in adres
    kare = tk.karekod(adres)
    assert kare["kenar"] >= 29 and re.fullmatch(r"(M\d+ \d+h\d+v1h-\d+z)+", kare["yol"])


# ---- ayar ve panel ----------------------------------------------------------------------------
def test_ayar_varsayilan_kapali_ve_nobetcisiz_form_yazmaz(hazir, panel, tahta):  # noqa: F811
    with vt.islem() as b:
        assert tk.ayar_al(b) == {"etkin": False, "kilit_acar": True}
    assert "form eksik" in ileti(panel.post("/ayarlar", data={"bolum": "telefon_kodu", "tk_etkin": "1"}))
    assert kilit_ac(tahta, hazir, "123456").status_code == 409
    assert "Telefon kodu kapalı" in ileti(panel.post("/ogretmenler/telefon", data={"id": str(hazir["ogretmen_id"])}))
    assert 'scope="col">Telefon<' not in panel.get("/ogretmenler").text


def test_ajana_yalniz_yetenek_varsa_iki_bayrak_gider(telefonlu, tahta):
    assert "telefon_kodu" not in bekle(tahta, telefonlu["basliklar"], YOKLAMA_DURUMU)["ayar"]
    durum = {**YOKLAMA_DURUMU, "yetenekler": [*YOKLAMA_DURUMU["yetenekler"], "telefon_kodu"]}
    assert bekle(tahta, telefonlu["basliklar"], durum)["ayar"]["telefon_kodu"] == {"etkin": True, "kilit_acar": True}


def test_tanimlama_dogru_kod_girilmeden_yazilmaz(hazir, panel, tahta, saat):  # noqa: F811
    ayar_ac(panel)
    yanit, belirtec, gizli = karekod_sayfasi(panel, hazir["ogretmen_id"])
    assert "no-store" in yanit.headers["cache-control"] and "<svg class=\"karekod\"" in yanit.text
    assert " style=" not in yanit.text
    yanlis = f"{(int(simdiki(gizli)) + 1) % 10**6:06d}"
    yanit = panel.post("/ogretmenler/telefon/dogrula", data={"belirtec": belirtec, "kod": yanlis})
    assert yanit.status_code == 400 and "Kod doğrulanamadı" in yanit.text and gizli[:4] in yanit.text
    assert not sorgu("SELECT * FROM ogretmen_telefon")
    assert baslat(tahta, hazir).status_code == 200  # PIN geçerli kalır
    # Saat farkı: kod 5 dakika ilerideki telefondan geliyor.
    yanit = panel.post("/ogretmenler/telefon/dogrula", data={"belirtec": belirtec, "kod": simdiki(gizli, 10)})
    assert "yaklaşık 5 dakika geri" in html.unescape(yanit.text) and not sorgu("SELECT * FROM ogretmen_telefon")
    saat(tk.TANIM_OMRU_SN)
    assert "süresi doldu" in ileti(panel.post("/ogretmenler/telefon/dogrula", data={"belirtec": belirtec, "kod": simdiki(gizli)}))


def test_idareci_tanimlayamaz_ve_kaldiramaz(telefonlu, panel):
    kullanici_ekle(panel, "idareci1")
    gir(panel, "idareci1")
    for uc in ("", "/kaldir", "/dogrula"):
        yanit = panel.post(f"/ogretmenler/telefon{uc}", data={"id": str(telefonlu["ogretmen_id"])})
        assert yanit.status_code == 303 and "yönetici yetkisi" in ileti(yanit)
    metin = panel.get("/ogretmenler").text
    assert "tanımlı ·" in metin and "/ogretmenler/telefon" not in metin
    assert len(sorgu("SELECT * FROM ogretmen_telefon")) == 1


# ---- yoklama ----------------------------------------------------------------------------------
def test_telefonlu_ogretmende_pin_gecmez_kod_gecer(telefonlu, tahta):
    yanit = baslat(tahta, telefonlu)
    assert yanit.status_code == 403 and tk.ILETI_IPUCU in yanit.json()["hata"]
    assert baslat(tahta, telefonlu, pin=simdiki(telefonlu["gizli"])).status_code == 200


def test_telefonu_olmayan_ogretmen_pinle_girer(telefonlu, panel, tahta):
    from test_yoklama import pin_uret

    oid, kod = ogretmen_ekle(panel, "Başka", "Öğretmen")
    assert baslat(tahta, telefonlu, kod=kod, pin=pin_uret(panel, oid)).status_code == 200


def test_kaldirinca_ve_ozellik_kapaninca_pin_doner(telefonlu, panel, tahta, saat):
    ayar_ac(panel, tk_etkin=None)
    assert baslat(tahta, telefonlu).status_code == 200
    ayar_ac(panel)
    assert baslat(tahta, telefonlu).status_code == 403
    assert "PIN'iyle girer" in ileti(panel.post("/ogretmenler/telefon/kaldir", data={"id": str(telefonlu["ogretmen_id"])}))
    assert not sorgu("SELECT * FROM yoklama_belirtec")  # açık oturum da düştü
    assert baslat(tahta, telefonlu).status_code == 200
    assert kilit_ac(tahta, telefonlu, simdiki(telefonlu["gizli"])).status_code == 403


# ---- kilit ------------------------------------------------------------------------------------
def test_kod_kilidi_acar_ve_bir_kez_gecer(telefonlu, tahta, saat):
    kod = simdiki(telefonlu["gizli"])
    yanit = kilit_ac(tahta, telefonlu, kod)
    assert yanit.status_code == 200 and yanit.json()["tamam"] is True
    for tekrar in (kilit_ac(tahta, telefonlu, kod), baslat(tahta, telefonlu, pin=kod)):
        assert tekrar.status_code == 403 and tekrar.json()["hata"] == tk.ILETI_KULLANILDI
    onceki = kilit_ac(tahta, telefonlu, simdiki(telefonlu["gizli"], -1))
    assert onceki.json()["hata"] == tk.ILETI_KULLANILDI  # daha eski adım da geçmez
    assert sorgu("SELECT hatali_sayi FROM ogretmen_pin WHERE kod = ?", telefonlu["kod"])[0]["hatali_sayi"] == 0
    saat()
    assert kilit_ac(tahta, telefonlu, simdiki(telefonlu["gizli"])).status_code == 200


def test_pin_hicbir_ogretmende_kilit_acmaz(telefonlu, panel, tahta):
    from test_yoklama import pin_uret

    oid, kod = ogretmen_ekle(panel, "Başka", "Öğretmen")
    pin = pin_uret(panel, oid)
    a, b = kilit_ac(tahta, telefonlu, pin, kod=kod), kilit_ac(tahta, telefonlu, telefonlu["pin"])
    assert a.status_code == b.status_code == 403 and a.json() == b.json()  # telefonu olan/olmayan ayırt edilmez
    assert sorgu("SELECT hatali_sayi FROM ogretmen_pin WHERE ogretmen_id = ?", oid)[0]["hatali_sayi"] == 0


def test_dort_tahtadan_hatali_kod_yalniz_bekletir_ve_telefonu_belli_etmez(telefonlu, panel, tahta, saat):
    """Öğretmen kodunu bilen öğrenci öğretmeni kalıcı kilitleyemez; telefonu olan ve olmayan aynı yanıtları alır."""
    tahtalar = [telefonlu["basliklar"]] + [tahta_ekle(panel, tahta, f"Tahta {i}") for i in range(3)]
    _, diger = ogretmen_ekle(panel, "Başka", "Öğretmen")
    yanitlar = {}
    for kod in (telefonlu["kod"], diger):
        yanitlar[kod] = [
            tahta.post("/ajan/telefon/kilit_ac", headers=tahtalar[i % 4], json={"kod": kod, "pin": "000000"}) for i in range(11)
        ]
        saat(tk.DEVAM_SN * 3)
    a, b = ([(y.status_code, y.json()) for y in yanitlar[k]] for k in (telefonlu["kod"], diger))
    assert a == b and [d for d, _ in a][-2:] == [429, 429] and a[-1][1]["bekleme_sn"] == yk.TELEFON_BEKLEME_SN
    assert sorgu("SELECT hatali_sayi, kilitli FROM ogretmen_pin WHERE kod = ?", telefonlu["kod"])[0] == {"hatali_sayi": 0, "kilitli": 0}
    assert kilit_ac(tahta, telefonlu, simdiki(telefonlu["gizli"])).status_code == 200  # bekleme bitince kendiliğinden


def test_bekleme_surerken_dogru_kod_da_gecmez_ama_usb_anahtar_calisir(telefonlu, panel, tahta):
    usb_ayar(panel, ua_pin_ogretmen="1")
    anahtar, _ = anahtar_al(panel, "ogretmen", telefonlu["ogretmen_id"])
    h = telefonlu["basliklar"]
    bekle(tahta, h, USB_DURUMU)
    for i in range(10):  # aynı tahta: tahta sınırı da dolsun
        kilit_ac(tahta, telefonlu, "000000", kod=telefonlu["kod"] if i % 2 else f"{200 + i}")
    assert kilit_ac(tahta, telefonlu, simdiki(telefonlu["gizli"])).status_code == 429
    assert usb(tahta, h, "tani", anahtar).status_code == 200
    yanit = usb(tahta, h, "kilit_ac", anahtar, pin=simdiki(telefonlu["gizli"]))
    assert yanit.status_code == 403 and tk.ILETI_USB_PIN in yanit.json()["hata"]  # anahtarda PIN sorulur
    assert usb(tahta, h, "kilit_ac", anahtar, pin=telefonlu["pin"]).status_code == 200


def test_usb_anahtarda_pini_olmayan_ogretmen_telefon_kodu_girer(telefonlu, panel, tahta):
    usb_ayar(panel, ua_pin_ogretmen="1")
    anahtar, _ = anahtar_al(panel, "ogretmen", telefonlu["ogretmen_id"])
    bekle(tahta, telefonlu["basliklar"], USB_DURUMU)
    with vt.islem() as b:
        b.execute("UPDATE ogretmen_pin SET pin_ozet = NULL")
    yanit = usb(tahta, telefonlu["basliklar"], "kilit_ac", anahtar, pin="000000")
    assert yanit.status_code == 403 and tk.ILETI_USB_KOD in yanit.json()["hata"]
    assert usb(tahta, telefonlu["basliklar"], "kilit_ac", anahtar, pin=simdiki(telefonlu["gizli"])).status_code == 200
    assert "PIN üretin" in ileti(panel.post("/ogretmenler/telefon/kaldir", data={"id": str(telefonlu["ogretmen_id"])}))


def test_pin_kilidi_telefon_kodunu_durdurmaz(telefonlu, panel, tahta):
    with vt.islem() as b:
        b.execute("UPDATE ogretmen_pin SET kilitli = 1")
    yanit = baslat(tahta, telefonlu, pin=simdiki(telefonlu["gizli"]))
    assert yanit.status_code == 200
    liste = ajan(tahta, telefonlu["basliklar"], "liste", {"belirtec": yanit.json()["belirtec"], "sube": "10/A", "ders_no": 1})
    assert liste.status_code != 401  # açılan oturum da yaşar
    yanit = panel.post("/ogretmenler", data={"eylem": "pin_kilit_ac", "id": str(telefonlu["ogretmen_id"])})
    assert "telefon kodunu kullanır" in ileti(yanit) and "aynı PIN" not in ileti(yanit)


def test_dogru_pin_hata_sayacini_sifirlar(hazir, tahta):  # noqa: F811
    yanlis = "000000" if hazir["pin"] != "000000" else "111111"
    assert baslat(tahta, hazir, pin=yanlis).status_code == 403
    assert baslat(tahta, hazir).status_code == 200
    assert sorgu("SELECT hatali_sayi, hatali_ilk FROM ogretmen_pin")[0] == {"hatali_sayi": 0, "hatali_ilk": None}


@pytest.mark.parametrize("nasil", ["degistir", "kaldir"])
def test_eski_telefonun_gecis_hakki_duser(telefonlu, panel, tahta, saat, nasil):
    devam = kilit_ac(tahta, telefonlu, simdiki(telefonlu["gizli"])).json()["devam"]
    if nasil == "kaldir":
        panel.post("/ogretmenler/telefon/kaldir", data={"id": str(telefonlu["ogretmen_id"])})
    telefon_tanimla(panel, telefonlu["ogretmen_id"])
    assert tahta.post("/ajan/telefon/yoklama", headers=telefonlu["basliklar"], json={"devam": devam}).status_code == 401


def test_yarim_kalan_tanimin_gizlisi_zamanlayicida_silinir(hazir, panel, saat, uygulama):  # noqa: F811
    ayar_ac(panel)
    karekod_sayfasi(panel, hazir["ogretmen_id"])
    temizle = dict(uygulama.state.zamanlayicilar)["telefon_tanimlari"]
    temizle()
    assert len(uygulama.state.telefon_tanimlari._kayitlar) == 1
    saat(tk.TANIM_OMRU_SN)
    temizle()
    assert not uygulama.state.telefon_tanimlari._kayitlar


def test_sinavda_acilde_ve_ayar_kapaliyken_acmaz(telefonlu, panel, tahta, monkeypatch):
    kod = simdiki(telefonlu["gizli"])
    with monkeypatch.context() as m:
        m.setattr(sinav, "tahta_sinav_penceresinde", lambda *a, **k: True)
        assert kilit_ac(tahta, telefonlu, kod).status_code == 409
    with monkeypatch.context() as m:
        m.setattr(acil, "aktif", lambda *a, **k: {"id": 1})
        assert kilit_ac(tahta, telefonlu, kod).status_code == 409
    ayar_ac(panel, tk_kilit_acar=None)
    assert kilit_ac(tahta, telefonlu, kod).status_code == 409
    assert baslat(tahta, telefonlu, pin=kod).status_code == 200  # yalnız yoklama kipi; kod tüketilmemişti


def test_pasif_ogretmen_acamaz(telefonlu, panel, tahta):
    panel.post("/ogretmenler", data={"eylem": "durum", "id": str(telefonlu["ogretmen_id"])})
    assert kilit_ac(tahta, telefonlu, simdiki(telefonlu["gizli"])).status_code == 403


def test_kilitten_yoklamaya_gecis_tek_kullanimlik_ve_sureli(telefonlu, tahta, saat):
    def gec(devam):
        return tahta.post("/ajan/telefon/yoklama", headers=telefonlu["basliklar"], json={"devam": devam})

    devam = kilit_ac(tahta, telefonlu, simdiki(telefonlu["gizli"])).json()["devam"]
    assert gec("uydurma").status_code == 401 and gec(None).status_code == 401
    yanit = gec(devam)
    assert yanit.status_code == 200 and yanit.json()["ogretmen"]["kod"] == telefonlu["kod"]
    assert ajan(tahta, telefonlu["basliklar"], "liste", {"belirtec": yanit.json()["belirtec"], "sube": "10/A", "ders_no": 1}).status_code in (200, 400)
    assert gec(devam).status_code == 401
    saat()
    devam = kilit_ac(tahta, telefonlu, simdiki(telefonlu["gizli"])).json()["devam"]
    saat(tk.DEVAM_SN)
    assert gec(devam).status_code == 401


def test_devam_baska_tahtada_gecmez():
    depo = tk.DevamDeposu()
    devam = depo.ver(1, 5, 100)
    assert depo.al(2, devam, 101) is None and depo.al(1, devam, 101) == 5 and depo.al(1, devam, 101) is None


# ---- gizlilik -----------------------------------------------------------------------------------
def test_gizli_ve_kod_kayda_ve_sayfaya_girmez(telefonlu, panel, tahta):
    kod = simdiki(telefonlu["gizli"])
    kilit_ac(tahta, telefonlu, "000001")
    kilit_ac(tahta, telefonlu, kod)
    kayit = "\n".join(repr(tuple(s.values())) for s in sorgu("SELECT * FROM kayit"))
    assert telefonlu["gizli"] not in kayit and "000001" not in kayit
    assert not re.search(rf"(?<!\d){kod}(?!\d)", kayit)
    assert "Kilit telefon koduyla açıldı" in kayit and "Ayşe" not in kayit
    assert tum_metin().count(telefonlu["gizli"]) == 1  # yalnız ogretmen_telefon
    assert telefonlu["gizli"] not in panel.get("/ogretmenler").text
    assert kimlik(telefonlu["basliklar"])


def test_ogretmen_silinince_telefonu_da_silinir(telefonlu):
    with vt.islem() as b:
        b.execute("DELETE FROM ogretmen WHERE id = ?", (telefonlu["ogretmen_id"],))
        assert not b.execute("SELECT 1 FROM ogretmen_telefon").fetchone()
