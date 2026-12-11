"""Kilit ekranında şimdiki/sıradaki ders ve dersin öğretmeni (0.24.0): ajan tarafı.

`gun_programi.coz` (izinli alanlar), `gun_programi.saat_farki` (gün sarması, ölü bölge, oynama payı), servisin
belleği (diske yazılmaz), ekranın saf işlevleri (`ders_ozeti`, `ders_ozeti_bloklari`, `kilit_program_satir_metni`,
`gunluk_program_gorunumu`). GTK gerekmez; bütün adlar uydurmadır.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from tahta_ajan import ekran, gun_programi

BUGUN = "2026-11-17"


def ders(no=1, bas="08:00", bit="08:40", sube="9/A", adi="Örnek Ders", **ek):
    return {"ders_no": no, "baslangic": bas, "bitis": bit, "sube": sube, "ders_adi": adi, **ek}


def durum(satirlar, **ek):
    return {"gun_programi": {"tarih": BUGUN, "dersler": satirlar, **ek}}


def gun(ogretmenli=True):
    """Dört ders: 08:00–08:40, 08:50–09:30, 09:40–10:20, 10:30–11:10 (tek şube)."""
    adlar = [("Matematik", "Ayşe Yapay"), ("Fizik", "Ali Uydurma"), ("Coğrafya", "İlker Örnek"), ("Kimya", "")]
    return [ders(no=i + 1, bas=f"{8 + (i * 50) // 60:02d}:{(i * 50) % 60:02d}",
                 bit=f"{8 + (i * 50 + 40) // 60:02d}:{(i * 50 + 40) % 60:02d}", adi=ad,
                 **({"ogretmen": ogretmen} if ogretmenli and ogretmen else {})) for i, (ad, ogretmen) in enumerate(adlar)]  # fmt: skip


def gorunum(satirlar, simdi, **ek):
    return ekran.gunluk_program_gorunumu(durum(satirlar, **ek), sayfa=None, bugun=BUGUN, simdi=simdi)


# ---- gun_programi.coz: izinli alanlar ---------------------------------------------------------------------
def test_coz_ogretmeni_kabul_eder_baska_kisi_alanlarini_atar():
    ham = {"tarih": BUGUN, "ileti": "", "saat_sn": 100, "saat_farki": 5, "ogretmenler": ["Liste Kişisi"],
           "dersler": [ders(ogretmen="  Yapay   Öğretmen ", ogrenci="Uydurma Öğrenci", ogrenciler=["Uydurma Öğrenci"],
                            ogretmenler=["Liste Kişisi"], ogretmen_id=7, kod="101", pin="1234")]}  # fmt: skip
    cozulen = gun_programi.coz(ham)
    assert cozulen == {"tarih": BUGUN, "ileti": "", "dersler": [
        {"ders_no": 1, "baslangic": "08:00", "bitis": "08:40", "sube": "9/A", "ders_adi": "Örnek Ders",
         "ogretmen": "Yapay Öğretmen"}]}  # fmt: skip
    metin = json.dumps(cozulen, ensure_ascii=False)
    for iz in ("Uydurma", "Liste Kişisi", "ogretmen_id", "101", "1234", "saat_sn", "saat_farki"):
        assert iz not in metin, iz


@pytest.mark.parametrize("deger", [
    None, "", "   ", 7, ["Yapay Kişi"], {"ad": "Yapay"}, True, "Kişi 12345678901",
    # 11 hane denetimi KESMEDEN ÖNCE yapılır: sınıra denk gelen sayı kesilince 10 haneye inip geçmesin.
    "a" * 50 + "12345678901",       # 61 karakter: 60'ta kesilse "…1234567890" kalırdı
    "a" * 49 + " 12345678901",
    "a" * 60 + " 12345678901",      # sayı bütünüyle sınırın ötesinde: yine atılır (ham metne bakılır)
    "a" * 200 + "12345678901",
    "Kişi   12345678901   Yapay",   # sadeleştirmeden sonra da 11 hane
    "a" * 49 + "123456789012",      # 12 hane (eşleşmez) kesilince 11 haneye iner: kesmeden sonra da bakılır
])  # fmt: skip
def test_coz_bozuk_ogretmende_alani_hic_koymaz(deger):
    (satir,) = gun_programi.coz({"tarih": BUGUN, "dersler": [ders(ogretmen=deger)]})["dersler"]
    assert "ogretmen" not in satir
    assert not gorunum([ders(ogretmen=deger)], "08:10")["satirlar"][0]["ogretmen"]


def test_coz_ogretmeni_altmis_karakterde_keser():
    (satir,) = gun_programi.coz({"tarih": BUGUN, "dersler": [ders(ogretmen="a" * 200)]})["dersler"]
    assert satir["ogretmen"] == "a" * 60 == "a" * gun_programi.OGRETMEN_EN_UZUN
    assert ekran.KILIT_PROGRAM_OGRETMEN_SINIRI == gun_programi.OGRETMEN_EN_UZUN
    # 11 haneli olmayan sayılar ve sınırın tam içindeki ad kesilmeden/atılmadan geçer.
    for gecen in ("a" * 60, "Yapay Öğretmen 1234567890", "Yapay 123456789012 Kişi", "b" * 49 + "1234567890"):
        (satir,) = gun_programi.coz({"tarih": BUGUN, "dersler": [ders(ogretmen=gecen)]})["dersler"]
        assert satir["ogretmen"] == gecen, gecen
    assert gun_programi.ogretmen_coz("  Yapay   Öğretmen ") == "Yapay Öğretmen"
    assert gun_programi.ogretmen_coz("a" * 61 + " 1234567890") == "a" * 60  # 10 hane: atılmaz, kesilir


# ---- gun_programi.coz: `eksik` bayrağı ve adlandırılmış sınırlar ------------------------------------------
@pytest.mark.parametrize("deger", [1, "true", "True", [True], {"eksik": True}, 1.0, None, False, 0, ""])
def test_coz_eksik_bayragini_yalniz_tam_true_ise_gecirir(deger):
    assert "eksik" not in gun_programi.coz({"tarih": BUGUN, "dersler": [ders()], "eksik": deger})


def test_coz_eksik_true_gecer_yokken_alan_hic_olmaz():
    assert gun_programi.coz({"tarih": BUGUN, "dersler": [ders()], "eksik": True}) == {
        "tarih": BUGUN, "ileti": "", "eksik": True,
        "dersler": [{"ders_no": 1, "baslangic": "08:00", "bitis": "08:40", "sube": "9/A", "ders_adi": "Örnek Ders"}]}  # fmt: skip
    assert set(gun_programi.coz({"tarih": BUGUN, "dersler": [ders()]})) == {"tarih", "dersler", "ileti"}


def test_sinirlar_ajan_ve_ekranda_ayni():
    """Sunucu tarafıyla eşleme: tests/test_gun_programi_zincir.py."""
    assert gun_programi.SATIR_EN_COK == ekran.KILIT_PROGRAM_SATIR_SINIRI == 24
    assert gun_programi.SUBE_EN_UZUN == ekran.KILIT_PROGRAM_SUBE_SINIRI == 16
    assert gun_programi.DERS_ADI_EN_UZUN == ekran.KILIT_PROGRAM_DERS_ADI_SINIRI == 80
    assert gun_programi.ILETI_EN_UZUN == ekran.KILIT_PROGRAM_ILETI_SINIRI == 160
    assert gun_programi.DERS_NO_EN_COK == ekran.KILIT_PROGRAM_DERS_NO_SINIRI == 20
    # Sınırın tam üstündeki değerler: ajan keser, ekran kesilmişi kabul eder (iki sınır aynı olduğu sürece).
    ham = {"tarih": BUGUN, "ileti": "i" * 200, "dersler": [ders(no=i % 20 + 1, sube="s" * 30, adi="d" * 100,
           bas=f"{8 + i // 6:02d}:{i % 6 * 10:02d}", bit=f"{8 + i // 6:02d}:{i % 6 * 10 + 5:02d}") for i in range(30)]}  # fmt: skip
    cozulen = gun_programi.coz(ham)
    assert len(cozulen["dersler"]) == 24 and len(cozulen["ileti"]) == 160
    assert {len(d["sube"]) for d in cozulen["dersler"]} == {16} and {len(d["ders_adi"]) for d in cozulen["dersler"]} == {80}
    g = ekran.gunluk_program_gorunumu({"gun_programi": cozulen}, sayfa=0, bugun=BUGUN, simdi="07:00")
    assert g["sayfa_sayisi"] == 6 and len(g["ileti"]) == 160
    assert gun_programi.coz({"tarih": BUGUN, "dersler": [ders(no=21), ders(no=20)]})["dersler"][0]["ders_no"] == 20


# ---- saat farkı -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("deger", [None, True, False, "3600", 3600.0, -1, 86400, [1]])
def test_saat_sn_bozuksa_yok_sayilir(deger):
    assert gun_programi.saat_sn_coz(deger) is None


def test_saat_sn_gecerli_aralik():
    assert gun_programi.saat_sn_coz(0) == 0 and gun_programi.saat_sn_coz(86399) == 86399


@pytest.mark.parametrize(("sunucu", "yerel", "beklenen"), [
    (36000, 36000, 0),
    (36000, 36000 - 3 * 3600, 3 * 3600),      # tahtanın saat dilimi UTC: sunucu 3 saat ileride
    (36000, 36000 + 3600, -3600),             # tahta bir saat ileride
    (300, 86400 - 300, 600),                  # gün sarması: sunucu 00:05, tahta 23:55 → +10 dk (−86100 değil)
    (86400 - 300, 300, -600),                 # tersi: sunucu 23:55, tahta 00:05
    (30, 86400 - 30, 0),                      # gece yarısı çevresinde 60 sn: ölü bölge
    (0, 43200, -43200),                       # tam yarım gün: aralığın ucu
    (43200, 0, -43200),
])  # fmt: skip
def test_saat_farki_gun_sarmasiyla(sunucu, yerel, beklenen):
    fark = gun_programi.saat_farki(sunucu, yerel)
    assert fark == beklenen and -43200 <= fark <= 43200


def test_saat_farki_eski_sunucuda_sifir():
    assert gun_programi.saat_farki(None, 12345) == 0
    assert gun_programi.saat_farki(None, 12345, onceki=600) == 0


@pytest.mark.parametrize(("fark", "beklenen"), [(0, 0), (89, 0), (-89, 0), (90, 90), (-90, -90), (91, 91), (5000, 5000)])
def test_saat_farki_doksan_saniyelik_olu_bolge(fark, beklenen):
    assert gun_programi.SAAT_OLU_BOLGE_SN == 90
    assert gun_programi.saat_farki(40000 + fark, 40000) == beklenen


def test_saat_farki_otuz_saniyeden_az_oynayan_olcum_saklananı_degistirmez():
    assert gun_programi.SAAT_OYNAMA_SN == 30
    yerel = 40000
    assert gun_programi.saat_farki(yerel + 629, yerel, onceki=600) == 600   # +29: korunur
    assert gun_programi.saat_farki(yerel + 571, yerel, onceki=600) == 600   # −29: korunur
    assert gun_programi.saat_farki(yerel + 630, yerel, onceki=600) == 630   # +30: güncellenir
    assert gun_programi.saat_farki(yerel + 570, yerel, onceki=600) == 570
    # Eşiğin çevresinde gidip gelmez: 95 saklıyken 85 ölçülürse 95 kalır (0'a düşüp yayın tetiklemez).
    assert gun_programi.saat_farki(yerel + 85, yerel, onceki=95) == 95
    assert gun_programi.saat_farki(yerel + 60, yerel, onceki=95) == 0       # 35 sn oynadı ve ölü bölgede: 0
    assert gun_programi.saat_farki(yerel + 20, yerel, onceki=0) == 0
    assert gun_programi.saat_farki(yerel + 100, yerel, onceki=0) == 100
    # Saklanan fark yarım günün ucundayken küçük oynama sarma yüzünden "büyük değişim" sayılmaz.
    assert gun_programi.saat_farki(yerel + 43195, yerel, onceki=-43195) == -43195


# ---- servis: bellek, saat farkı, disk ---------------------------------------------------------------------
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
    return s, servis_mod, ayar, tmp_path


def program(**ek):
    return {"tarih": BUGUN, "gecerli_sn": 3600, "ileti": "",
            "dersler": [ders(adi="Yapay Ders", ogretmen="Bellekteki Öğretmen", ogrenci="Gitmeyecek Öğrenci")], **ek}


def tahta_saati(monkeypatch, mod, saniye):
    """Servisin gördüğü yerel saat (gece yarısından beri saniye)."""
    asil = time.localtime

    def sahte(*a):
        if a:
            return asil(*a)
        return time.struct_time((2026, 11, 17, saniye // 3600, saniye // 60 % 60, saniye % 60, 1, 321, 0))

    monkeypatch.setattr(mod.time, "localtime", sahte)


def test_servis_ogretmeni_bellekte_tutar_diske_ve_sunucuya_giden_duruma_yazmaz(servis):
    s, mod, ayar, dizin = servis
    assert "gun_programi_ogretmen" in mod.YETENEKLER and "gun_programi" in mod.YETENEKLER
    s._yanit_isle({"ayar": {"gun_programi": program(saat_sn=36000)}})
    g = s.gorunum()["gun_programi"]
    assert g["dersler"][0]["ogretmen"] == "Bellekteki Öğretmen"
    assert "Gitmeyecek" not in json.dumps(s.gorunum(), ensure_ascii=False)
    with s.kilit:
        s._kaydet()
    assert "Bellekteki" not in json.dumps(ayar.durum_oku(), ensure_ascii=False)
    assert "Bellekteki" not in json.dumps(s.durum_ozeti(), ensure_ascii=False)
    # Ayar ve durum dizinlerindeki hiçbir dosyada ad yok.
    for dosya in dizin.rglob("*"):
        if dosya.is_file():
            assert "Bellekteki" not in dosya.read_text(encoding="utf-8", errors="replace"), dosya.name
    # Sunucu ayarı kapatınca (alan gelmez) ad bellekten de kalkar.
    p = program()
    del p["dersler"][0]["ogretmen"]
    s._yanit_isle({"ayar": {"gun_programi": p}})
    assert "Bellekteki" not in json.dumps(s.gorunum(), ensure_ascii=False)


def test_servis_saat_farkini_gorunume_koyar_eski_sunucuda_sifir(servis, monkeypatch):
    s, mod, _, _ = servis
    tahta_saati(monkeypatch, mod, 36000 - 10800)  # tahta UTC'de: 07:00, sunucu 10:00
    s._yanit_isle({"ayar": {"gun_programi": program(saat_sn=36000)}})
    assert s.gorunum()["gun_programi"]["saat_farki"] == 10800
    assert "saat_sn" not in s.gorunum()["gun_programi"]
    # Eski sunucu (saat_sn yok) ya da bozuk değer: fark 0.
    s._yanit_isle({"ayar": {"gun_programi": program()}})
    assert s.gorunum()["gun_programi"]["saat_farki"] == 0
    s._yanit_isle({"ayar": {"gun_programi": program(saat_sn="36000")}})
    assert s.gorunum()["gun_programi"]["saat_farki"] == 0
    # Küçük fark ölü bölgededir.
    s._yanit_isle({"ayar": {"gun_programi": program(saat_sn=36000 - 10800 + 45)}})
    assert s.gorunum()["gun_programi"]["saat_farki"] == 0
    # Program kalkınca fark da sıfırlanır.
    s._yanit_isle({"ayar": {"gun_programi": program(saat_sn=36000)}})
    s._yanit_isle({"ayar": {"gun_programi": None}})
    assert s.gorunum()["gun_programi"] is None and s.gun_programi_saat_farki is None


def test_servis_kucuk_saat_oynamasinda_yayin_yapmaz(servis, monkeypatch):
    s, mod, _, _ = servis
    tahta_saati(monkeypatch, mod, 30000)
    s._yanit_isle({"ayar": {"gun_programi": program(saat_sn=30600)}})
    yayinlar = []
    monkeypatch.setattr(s, "yayinla", lambda *a, **k: yayinlar.append(s.gorunum()["gun_programi"]["saat_farki"]))
    for sunucu in (30605, 30590, 30629, 30600):  # ±29 sn içinde: saklanan 600 korunur
        s._yanit_isle({"ayar": {"gun_programi": program(saat_sn=sunucu)}})
    assert yayinlar == [] and s.gorunum()["gun_programi"]["saat_farki"] == 600
    s._yanit_isle({"ayar": {"gun_programi": program(saat_sn=30700)}})  # 100 sn oynadı: güncellenir, bir kez yayınlanır
    assert yayinlar == [700]
    s._yanit_isle({"ayar": {"gun_programi": program(saat_sn=30710)}})
    assert yayinlar == [700]


def test_servis_gece_yarisinda_ogretmenli_program_da_kalkar(servis, monkeypatch):
    s, mod, _, _ = servis
    saat = [100.0]
    monkeypatch.setattr(mod.time, "monotonic", lambda: saat[0])
    s._yanit_isle({"ayar": {"gun_programi": program(gecerli_sn=120, saat_sn=36000)}})
    assert "Bellekteki" in json.dumps(s.gorunum(), ensure_ascii=False)
    saat[0] += 121
    assert s.gorunum()["gun_programi"] is None
    assert s._gun_programi_suresi_denetle() is True
    assert s.gun_programi is None and s.gun_programi_saat_farki is None


# ---- ekran: şimdiki ve sıradaki ders (saf) ----------------------------------------------------------------
def test_ders_icinde_simdi_ve_siradaki():
    g = gorunum(gun(), "08:58")
    o = g["ozet"]
    assert o["durum"] == "ders" and o["simdi"]["ders_no"] == 2 and o["siradaki"]["ders_no"] == 3 and o["kalan_dk"] == 32
    assert g["bloklar"] == [
        {"tur": "simdi", "baslik": "ŞİMDİ · 2. ders · Fizik", "ayrinti": "08:50–09:30 · 32 dk kaldı · Ali Uydurma"},
        {"tur": "sonra", "baslik": "SIRADAKİ · 3. ders · Coğrafya", "ayrinti": "09:40'ta · İlker Örnek"},
    ]
    assert g["simdiki"] == [1] and g["sayfa"] == 0


@pytest.mark.parametrize(("simdi", "kalan"), [("08:50", 40), ("09:18", 12), ("09:29", 1)])
def test_kalan_dakika(simdi, kalan):
    assert gorunum(gun(), simdi)["ozet"]["kalan_dk"] == kalan


def test_sinirlar_baslangic_dahil_bitis_haric():
    assert gorunum(gun(), "08:50")["ozet"]["simdi"]["ders_no"] == 2  # baslangic ≤ an
    bitis = gorunum(gun(), "09:30")["ozet"]  # an < bitis: 09:30'da ders bitmiştir (teneffüs)
    assert bitis["durum"] == "teneffus" and bitis["simdi"] is None and bitis["siradaki"]["ders_no"] == 3
    assert gorunum(gun(), "09:40")["ozet"]["durum"] == "ders"


def test_teneffuste_yalniz_siradaki():
    g = gorunum(gun(), "09:35")
    assert g["ozet"]["durum"] == "teneffus" and g["ozet"]["kalan_dk"] is None
    assert g["bloklar"] == [{"tur": "sonra", "baslik": "SIRADAKİ · 3. ders · Coğrafya", "ayrinti": "09:40'ta · İlker Örnek"}]
    assert g["simdiki"] == []


def test_ilk_dersten_once_yalniz_siradaki():
    g = gorunum(gun(), "07:30")
    assert g["ozet"]["durum"] == "once"
    assert g["bloklar"] == [{"tur": "sonra", "baslik": "SIRADAKİ · 1. ders · Matematik", "ayrinti": "08:00'de · Ayşe Yapay"}]


def test_son_derste_siradaki_yok_sonra_dersler_bitti():
    son = gorunum(gun(), "10:45")
    assert son["ozet"]["durum"] == "ders" and son["ozet"]["siradaki"] is None
    # Son dersin öğretmeni yok: o parça yazılmaz.
    assert son["bloklar"] == [{"tur": "simdi", "baslik": "ŞİMDİ · 4. ders · Kimya", "ayrinti": "10:30–11:10 · 25 dk kaldı"}]
    bitti = gorunum(gun(), "11:10")
    assert bitti["ozet"]["durum"] == "bitti"
    assert bitti["bloklar"] == [{"tur": "bitti", "baslik": "Bugünün dersleri bitti.", "ayrinti": ""}]
    assert gorunum(gun(), "23:59")["bloklar"] == bitti["bloklar"]


# ---- ekran: eksik program (sunucu kesti ya da bir şubenin satırlarını atladı) -----------------------------
def test_eksik_programda_dersler_bitti_blogu_uretilmez():
    """Tahtaya inen liste günün tamamı değilse elde ders kalmaması "dersler bitti" demek değildir."""
    tam = gorunum(gun(), "11:10")
    assert tam["eksik"] is False and tam["bloklar"] == [{"tur": "bitti", "baslik": "Bugünün dersleri bitti.", "ayrinti": ""}]
    eksik = gorunum(gun(), "11:10", eksik=True)
    assert eksik["eksik"] is True and eksik["bloklar"] == [] and eksik["ozet"]["durum"] == ""
    assert eksik["ozet"]["simdi"] is None and eksik["ozet"]["siradaki"] is None
    assert len(eksik["satirlar"]) == 4 and eksik["sayfa"] == 0 and eksik["simdiki"] == []  # liste yerinde kalır
    assert "bitti" not in str(gorunum(gun(), "23:59", eksik=True)["bloklar"])


def test_eksik_programda_suren_ders_kalir_siradaki_yoksa_yazilmaz():
    son = gorunum(gun(), "10:45", eksik=True)  # elimizdeki son ders sürüyor; sıradaki bilinmiyor
    assert son["ozet"]["durum"] == "ders" and son["ozet"]["siradaki"] is None
    assert son["bloklar"] == [{"tur": "simdi", "baslik": "ŞİMDİ · 4. ders · Kimya", "ayrinti": "10:30–11:10 · 25 dk kaldı"}]
    # Sıradaki biliniyorsa eksik bayrağı hiçbir şeyi değiştirmez (ders içi, teneffüs, ilk dersten önce).
    for an in ("08:58", "09:35", "07:30"):
        assert gorunum(gun(), an, eksik=True)["bloklar"] == gorunum(gun(), an)["bloklar"], an


@pytest.mark.parametrize("deger", [1, "true", None, False, [True], 1.0])
def test_eksik_bayragi_ekranda_da_yalniz_tam_true_ise_sayilir(deger):
    g = gorunum(gun(), "11:10", eksik=deger)
    assert g["eksik"] is False and g["ozet"]["durum"] == "bitti"


def test_satir_sinirina_ulasan_liste_bayraksiz_da_eksik_sayilir():
    """Bayrağı bilmeyen eski sunucu da listeyi 24'te keser: gelen satır sayısı sınıra ulaştıysa "bitti" yazılmaz."""

    def satirlar(n):  # 08:00'den başlayan 10 dakikalık n ders; sonuncusu en geç 11:55'te biter
        return [ders(no=i % 20 + 1, bas=f"{8 + i // 6:02d}:{i % 6 * 10:02d}", bit=f"{8 + i // 6:02d}:{i % 6 * 10 + 5:02d}")
                for i in range(n)]  # fmt: skip

    yirmi_uc = gorunum(satirlar(23), "18:00")
    assert yirmi_uc["eksik"] is False and yirmi_uc["bloklar"] == [{"tur": "bitti", "baslik": ekran.KILIT_DERSLER_BITTI, "ayrinti": ""}]
    for n in (ekran.KILIT_PROGRAM_SATIR_SINIRI, 25, 40):
        g = gorunum(satirlar(n), "18:00")
        assert g["eksik"] is True and g["bloklar"] == [] and g["ozet"]["durum"] == "", n
        assert g["sayfa"] == g["sayfa_sayisi"] - 1 == 5  # liste yine son sayfadan açılır
    # Sınır GELEN satır sayısına bakar (doğrulamadan önce): bozuk satırlarla dolu 24'lük liste de eksik sayılır.
    bozuk = [*satirlar(3), *[{"ders_no": "x"}] * 21]
    assert gorunum(bozuk, "18:00")["eksik"] is True and gorunum(bozuk, "18:00")["bloklar"] == []
    # Süren ders varken blok kalır.
    assert [b["tur"] for b in gorunum(satirlar(24), "11:52")["bloklar"]] == ["simdi"]


def test_ders_ozeti_eksik_parametresi_saf():
    satirlar = [{"ders_no": 1, "baslangic": "08:00", "bitis": "08:40", "sube": "9/A", "ders": "Fizik", "ogretmen": ""}]
    assert ekran.ders_ozeti(satirlar, "09:00")["durum"] == "bitti"
    assert ekran.ders_ozeti(satirlar, "09:00", eksik=True)["durum"] == ""
    assert ekran.ders_ozeti(satirlar, "08:10", eksik=True)["durum"] == "ders"
    assert ekran.ders_ozeti(satirlar, "07:00", eksik=True)["durum"] == "once"
    assert ekran.ders_ozeti_bloklari(ekran.ders_ozeti(satirlar, "09:00", eksik=True)) == []


def test_ogretmen_yoksa_o_parca_yazilmaz():
    g = gorunum(gun(ogretmenli=False), "08:58")
    assert [b["ayrinti"] for b in g["bloklar"]] == ["08:50–09:30 · 32 dk kaldı", "09:40'ta"]
    assert g["satir_metinleri"] == ["1. 08:00–08:40 · Matematik", "2. 08:50–09:30 · Fizik",
                                    "3. 09:40–10:20 · Coğrafya", "4. 10:30–11:10 · Kimya"]  # fmt: skip
    assert "Yapay" not in str(g) and "Uydurma" not in str(g)


@pytest.mark.parametrize(("saat", "ekli"), [("10:40", "10:40'ta"), ("11:30", "11:30'da"), ("08:00", "08:00'de"),
                                            ("13:05", "13:05'te"), ("09:10", "09:10'da")])  # fmt: skip
def test_siradaki_saat_eki(saat, ekli):
    ss, dd = int(saat[:2]), int(saat[3:])
    bit = f"{ss + (dd + 40) // 60:02d}:{(dd + 40) % 60:02d}"
    g = gorunum([ders(bas=saat, bit=bit, adi="Fizik", ogretmen="Ali Uydurma")], "07:00")
    assert g["bloklar"][0]["ayrinti"] == f"{ekli} · Ali Uydurma"


def test_tarih_farkliysa_ozet_ve_vurgu_yok_liste_kalir():
    g = ekran.gunluk_program_gorunumu(durum(gun()), sayfa=None, bugun="2026-11-18", simdi="08:58")
    assert g["gorunur"] and len(g["satirlar"]) == 4
    assert g["bloklar"] == [] and g["simdiki"] == [] and g["ozet"]["durum"] == "" and g["sayfa"] == 0
    assert g["baslik"] == "17 Kasım Salı ders programı · 9/A"


def test_program_yoksa_ya_da_ders_yoksa_ozet_yok():
    for veri in ({}, {"gun_programi": None}):
        g = ekran.gunluk_program_gorunumu(veri, sayfa=None, bugun=BUGUN, simdi="09:00")
        assert g["bloklar"] == [] and g["simdiki"] == [] and g["satir_metinleri"] == [] and g["tek_sube"] == ""
    bos = gorunum([], "09:00", ileti="Bugün tatil; ders programı yok.")
    assert bos["bloklar"] == [] and bos["ozet"]["durum"] == "" and bos["baslik"] == "Bugünün ders programı"


def test_ders_ozeti_bozuk_ani_reddeder():
    satirlar = [{"ders_no": 1, "baslangic": "08:00", "bitis": "08:40", "sube": "9/A", "ders": "Fizik", "ogretmen": ""}]
    for an in (None, "", "8:10", "25:00", 810, "08:10:00"):
        assert ekran.ders_ozeti(satirlar, an)["durum"] == "", an
    assert ekran.ders_ozeti(satirlar, "08:10")["durum"] == "ders"


# ---- ekran: saat farkı ve tarih ---------------------------------------------------------------------------
def tahta_ani(saat, dakika, gun_=17):
    """Tahtanın (yanlış olabilen) saati: 2026-11-<gun_> SS:DD yerel; saat diliminden bağımsız kurulur."""
    return time.mktime((2026, 11, gun_, saat, dakika, 30, 0, 0, -1))


def test_saat_farki_simdiki_dersi_duzeltir():
    # Tahta 05:58 gösteriyor (saat dilimi yanlış); sunucu 3 saat ileride: gerçek saat 08:58.
    veri = durum(gun(), saat_farki=10800)
    g = ekran.gunluk_program_gorunumu(veri, sayfa=None, tahta_an=tahta_ani(5, 58))
    assert g["ozet"]["durum"] == "ders" and g["ozet"]["simdi"]["ders_no"] == 2 and g["ozet"]["kalan_dk"] == 32
    # Fark olmasaydı tahta "ilk dersten önce" sanardı.
    farksiz = ekran.gunluk_program_gorunumu(durum(gun()), sayfa=None, tahta_an=tahta_ani(5, 58))
    assert farksiz["ozet"]["durum"] == "once"
    assert ekran.duzeltilmis_an(10800, tahta_ani(5, 58)) == (BUGUN, "08:58")
    assert ekran.duzeltilmis_an(0, tahta_ani(5, 58)) == (BUGUN, "05:58")
    assert ekran.duzeltilmis_an(-3600, tahta_ani(9, 58)) == (BUGUN, "08:58")


def test_tarih_karsilastirmasi_duzeltilmis_saatle_yapilir():
    # Tahta 16 Kasım 23:30 gösteriyor, sunucu 9 saat ileride: düzeltilmiş an 17 Kasım 08:30 → program BUGÜNÜNdür.
    veri = durum(gun(), saat_farki=9 * 3600)
    g = ekran.gunluk_program_gorunumu(veri, sayfa=None, tahta_an=tahta_ani(23, 30, gun_=16))
    assert g["baslik"] == "Bugünün ders programı · 9/A" and g["ozet"]["durum"] == "ders" and g["ozet"]["simdi"]["ders_no"] == 1
    # Fark uygulanmasaydı tarih tutmaz, özet çıkmazdı.
    farksiz = ekran.gunluk_program_gorunumu(durum(gun()), sayfa=None, tahta_an=tahta_ani(23, 30, gun_=16))
    assert farksiz["bloklar"] == [] and farksiz["baslik"].startswith("17 Kasım Salı")
    # Tahtanın tarihi günlerce yanlışsa (saat pili bitmiş) fark günü düzeltmez: özet gösterilmez, liste kalır.
    eski = ekran.gunluk_program_gorunumu(veri, sayfa=None, tahta_an=tahta_ani(8, 58, gun_=3))
    assert eski["gorunur"] and eski["bloklar"] == [] and len(eski["satirlar"]) == 4


@pytest.mark.parametrize("bozuk", [None, "600", 600.5, True, 43201, -43201, [600]])
def test_bozuk_saat_farki_sifir_sayilir(bozuk):
    assert ekran.kilit_saat_farki({"saat_farki": bozuk}) == 0
    assert ekran.kilit_saat_farki(None) == 0 and ekran.kilit_saat_farki({}) == 0


def test_gecerli_saat_farki_aralik_uclari():
    for fark in (-43200, -90, 0, 600, 43200):
        assert ekran.kilit_saat_farki({"saat_farki": fark}) == fark


# ---- ekran: liste satırı, başlık, vurgu -------------------------------------------------------------------
def test_tek_subede_sube_basliga_tasinir_satirda_ogretmen_sonda():
    g = gorunum(gun(), "08:58")
    assert g["baslik"] == "Bugünün ders programı · 9/A" and g["tek_sube"] == "9/A"
    assert g["satir_metinleri"] == ["1. 08:00–08:40 · Matematik · Ayşe Yapay", "2. 08:50–09:30 · Fizik · Ali Uydurma",
                                    "3. 09:40–10:20 · Coğrafya · İlker Örnek", "4. 10:30–11:10 · Kimya"]  # fmt: skip


def test_cok_subede_sube_satirda_ve_ozet_basliginda_kalir():
    satirlar = [ders(no=1, adi="Matematik", ogretmen="Ayşe Yapay"),
                ders(no=1, bas="13:00", bit="13:40", sube="10/B", adi="Fizik", ogretmen="Ali Uydurma")]  # fmt: skip
    g = gorunum(satirlar, "08:10")
    assert g["baslik"] == "Bugünün ders programı" and g["tek_sube"] == ""
    assert g["satir_metinleri"] == ["1. 08:00–08:40 · 9/A · Matematik · Ayşe Yapay",
                                    "1. 13:00–13:40 · 10/B · Fizik · Ali Uydurma"]  # fmt: skip
    assert [b["baslik"] for b in g["bloklar"]] == ["ŞİMDİ · 9/A · 1. ders · Matematik", "SIRADAKİ · 10/B · 1. ders · Fizik"]


def test_ayni_anda_iki_sube_dersteyse_ilki_yazilir_otekiler_sayilir():
    satirlar = [ders(adi="Matematik"), ders(sube="9/B", adi="Fizik"), ders(no=2, bas="08:50", bit="09:30", adi="Kimya")]
    g = gorunum(satirlar, "08:10")
    assert g["ozet"]["ek"] == 1 and g["simdiki"] == [0, 1]
    assert g["bloklar"][0] == {"tur": "simdi", "baslik": "ŞİMDİ · 9/A · 1. ders · Matematik",
                               "ayrinti": "08:00–08:40 · 30 dk kaldı · +1 ders"}  # fmt: skip


def test_simdiki_satir_vurgusu_gorunen_sayfaya_goredir():
    on = [ders(no=i + 1, bas=f"{8 + (i * 50) // 60:02d}:{(i * 50) % 60:02d}",
               bit=f"{8 + (i * 50 + 40) // 60:02d}:{(i * 50 + 40) % 60:02d}") for i in range(10)]  # fmt: skip
    oto = gorunum(on, "11:30")  # 5. ders sürüyor: ikinci sayfanın ilk satırı
    assert oto["sayfa"] == 1 and oto["simdiki"] == [0]
    elle = ekran.gunluk_program_gorunumu(durum(on), sayfa=0, bugun=BUGUN, simdi="11:30")
    assert elle["sayfa"] == 0 and elle["simdiki"] == []  # elle açılan başka sayfada vurgu yok; özet yine şimdiki ders
    assert elle["ozet"]["simdi"]["ders_no"] == 5


def test_uzun_satirda_ders_adi_kisalir_ogretmen_gorunur_kalir():
    satir = {"ders_no": 3, "baslangic": "10:40", "bitis": "11:20", "sube": "9/A", "ogretmen": "Ayşe Yapay",
             "ders": "Seçmeli Peygamberimizin Hayatı / Seçmeli Temel Dini Bilgiler"}  # fmt: skip
    yazi = ekran.kilit_program_satir_metni(satir, tek_sube=True)
    assert len(yazi) == ekran.KILIT_PROGRAM_SATIR_HARF == 48 and ekran.KILIT_PROGRAM_SATIR_ENI == 44
    assert yazi.startswith("3. 10:40–11:20 · Seçmeli Pey") and yazi.endswith("… · Ayşe Yapay")
    # Sınırı aşmayan satıra dokunulmaz (bir iki harf için ders adı kesilmez).
    tam_sinirda = "3. 10:40–11:20 · Matematik Uygulama · Ayşe Yapay"
    assert len(tam_sinirda) == 48
    assert ekran.kilit_program_satir_metni(dict(satir, ders="Matematik Uygulama"), True) == tam_sinirda
    # Öğretmen yoksa ders adı kısaltılmaz (kesmeyi etiket yapar).
    assert ekran.kilit_program_satir_metni(dict(satir, ogretmen=""), True) == "3. 10:40–11:20 · " + satir["ders"]
    # Ders adına 8 karakter bile kalmıyorsa metne dokunulmaz.
    uzun = dict(satir, ogretmen="Çağla Yapay, Zeki Uydurma, Mehmet Ali Örnek")
    assert ekran.kilit_program_satir_metni(uzun, False).endswith(satir["ders"] + " · " + uzun["ogretmen"])
    assert ekran.kilit_program_satir_metni(dict(satir, ders="Fizik"), False) == "3. 10:40–11:20 · 9/A · Fizik · Ayşe Yapay"


@pytest.mark.parametrize("ogretmen", ["a" * 61, "Kişi 12345678901", "iki\nsatır", 7, None, ["Yapay Kişi"]])
def test_bozuk_ogretmen_atilir_ders_satiri_kalir(ogretmen):
    g = gorunum([ders(adi="Fizik", ogretmen=ogretmen)], "08:10")
    assert g["satirlar"][0]["ogretmen"] == "" and g["satir_metinleri"] == ["1. 08:00–08:40 · Fizik"]
    assert g["bloklar"][0]["ayrinti"] == "08:00–08:40 · 30 dk kaldı"


def test_altmis_karakterlik_ogretmen_kabul_edilir():
    ad = "Çağla Yapay, Zeki Uydurma, Mehmet Ali Örnek, Ayşe Nur Kişi X"
    assert len(ad) == 60
    g = gorunum([ders(adi="Fizik", ogretmen=ad)], "08:10")
    assert g["satirlar"][0]["ogretmen"] == ad and g["bloklar"][0]["ayrinti"].endswith(ad)


# ---- ekran: yerleşim sözleşmesi (GTK'sız; gerçek ölçüm scripts/ekran_olcum.py, kilit-ders-*) --------------------
KAYNAK = Path(ekran.__file__).read_text(encoding="utf-8")


def test_ozet_blogu_sol_sutunda_saatin_altinda_ve_sabit_enli():
    sayfa = KAYNAK.split("        def _kilit_sayfasi(self):", 1)[1].split("        def _tus_ac", 1)[0]
    assert "self._ekle(sol, self.kilit_ders_kutu" in sayfa
    assert sayfa.index("for parca in (self.saat, self.tarih):") < sayfa.index("self._ekle(sol, self.kilit_ders_kutu")
    # 0.26.0: gün sayaçları ders kartının altında, program kilidi gerekçesi en altta.
    assert sayfa.index("self._ekle(sol, self.kilit_ders_kutu") < sayfa.index("self._ekle(sol, self.gun_kutu")
    assert sayfa.index("self._ekle(sol, self.gun_kutu") < sayfa.index("sol.pack_start(self.program_bilgi")
    # Doğal en sabit (karakter eni): metin dakikada bir değişince sol sütun oynamaz; sütunun kendisi de sabit enli.
    # Eni pikselle sabit (sol sütun eksi dolgu); karakter eni sütunu 34 px taşırıyordu (CI ölçümü 11.12.2026).
    assert "self._olcu(etiket.set_size_request, KILIT_OZET_EN, -1)" in sayfa and "set_width_chars(en)" not in sayfa
    assert ekran.KILIT_OZET_EN == ekran.KILIT_SOL_EN - 2 * 22
    assert "KILIT_OZET_BASLIK_ENI" in sayfa and "KILIT_OZET_AYRINTI_ENI" in sayfa
    assert "self._olcu(sol.set_size_request, KILIT_SOL_EN, -1)" in sayfa
    # Sağ karta eklenmez.
    assert "sag.pack_start(self.kilit_ders_kutu" not in sayfa


def test_dakika_degisince_cizilir_her_saniye_cizilmez():
    saniye = KAYNAK.split("        def _saniye(self):", 1)[1].split("\n        def ", 1)[0]
    assert "self._kilit_program_anahtari(elle) != self.kilit_program_cizim" in saniye
    ciz = KAYNAK.split("        def _kilit_program_ciz(self):", 1)[1].split("        def _kilit_program_anahtari", 1)[0]
    assert "self.kilit_program_cizim = self._kilit_program_anahtari(elle)" in ciz
    assert 'self._sinif_ayarla(etiket, "simdi", i in gorunum["simdiki"])' in ciz
    assert "set_markup" not in ciz  # ad ve ders başlığı işaretleme dili olarak işlenmez


def test_stiller_olcekli_ve_renkler_paletten():
    from tahta_ajan import ayar

    assert b"#ders-ozet-baslik { font-size: 30px;" in ekran.STIL_OLCU and b"#ders-ozet-ayrinti { font-size: 26px;" in ekran.STIL_OLCU
    palet = dict(ayar.VARSAYILAN_PALET, ana="#9e4148", vurgu="#d4a017")
    stil = ekran.renk_stili(palet)
    assert f"#ders-ozet-baslik.simdi {{ color: {palet['vurgu']}; }}" in stil
    assert f"#gunluk-program-satir.simdi {{ background-color: {palet['ana']}; color: {palet['ana_metin']}; }}" in stil
    # Vurgu kalınlıkla yapılmaz: satırın doğal eni sayfadan sayfaya oynamasın.
    assert b"#gunluk-program-satir.simdi { border-radius" in ekran.STIL_OLCU
    assert b"gunluk-program-satir.simdi { font-weight" not in ekran.STIL_OLCU


# ---- scripts/ekran_olcum.py: "10 dk sonrası" denemesinin saf kısmı (betiğin kendisi Xvfb ister) --------------
def olcum_betigi(monkeypatch):
    """Ölçüm betiğini GTK olmadan içe aktarır: `gi` yerine boş bir modül verilir (betik GTK'ya yalnız işlevlerinin
    içinde dokunur). Yalnız saf yardımcıları (`simdi_ayari`, `simdiyi_ilerlet`) sınamak içindir."""
    import importlib.util
    import sys
    import types

    gi = types.ModuleType("gi")
    gi.require_version = lambda *a: None
    depo = types.ModuleType("gi.repository")
    depo.Gdk, depo.Gtk = types.SimpleNamespace(), types.SimpleNamespace()
    gi.repository = depo
    monkeypatch.setitem(sys.modules, "gi", gi)
    monkeypatch.setitem(sys.modules, "gi.repository", depo)
    monkeypatch.setattr(sys, "path", list(sys.path))  # betik depo kökünü sys.path'e ekler; test bitince geri alınır
    yol = Path(ekran.__file__).resolve().parent.parent / "scripts" / "ekran_olcum.py"
    tanim = importlib.util.spec_from_file_location("ekran_olcum_denemesi", yol)
    modul = importlib.util.module_from_spec(tanim)
    tanim.loader.exec_module(modul)
    return modul


@pytest.mark.parametrize(("saat", "dakika"), [
    (12, 0), (8, 55), (9, 0),            # olağan saatler
    (21, 4), (21, 5), (21, 6), (21, 10), (21, 15), (21, 16),  # hedef 09:05 için farkın yarım güne dayandığı pencere
    (23, 59), (0, 0), (2, 5),
])  # fmt: skip
def test_olcum_betigi_on_dakika_denemesi_farki_sarar_tarihi_birlikte_gunceller(monkeypatch, saat, dakika):
    olcum = olcum_betigi(monkeypatch)
    an = tahta_ani(saat, dakika)  # betiğin çalıştığı an (17 Kasım SS:DD:30)
    veri = {"dersler": gun(), "ileti": "", **olcum.simdi_ayari("09:05", an)}

    def ciz():
        return ekran.gunluk_program_gorunumu({"gun_programi": veri}, sayfa=None, tahta_an=an)

    once = ciz()
    assert -43200 <= veri["saat_farki"] <= 43199
    assert [b["ayrinti"] for b in once["bloklar"]] == ["08:50–09:30 · 25 dk kaldı · Ali Uydurma", "09:40'ta · İlker Örnek"]
    ilk_fark, ilk_tarih = veri["saat_farki"], veri["tarih"]
    eski = olcum.simdiyi_ilerlet(veri, 600, an)
    assert eski == (ilk_fark, ilk_tarih)
    # Fark ekranın kabul ettiği aralıkta kalır (bozuk sayılıp 0 alınmaz) ve tarih düzeltilmiş günle tutar.
    assert -43200 <= veri["saat_farki"] <= 43199 and ekran.kilit_saat_farki(veri) == veri["saat_farki"]
    assert veri["tarih"] == ekran.duzeltilmis_an(veri["saat_farki"], an)[0]
    sonra = ciz()
    assert sonra["baslik"] == once["baslik"] == "Bugünün ders programı · 9/A"
    assert [b["ayrinti"] for b in sonra["bloklar"]] == ["08:50–09:30 · 15 dk kaldı · Ali Uydurma", "09:40'ta · İlker Örnek"]
    assert sonra["sayfa"] == once["sayfa"]
    veri["saat_farki"], veri["tarih"] = eski  # ölçümden sonra ikisi birlikte geri alınır
    assert ciz() == once


def test_olcum_betigi_duz_toplama_yarim_gunu_asinca_ozet_kaybolurdu(monkeypatch):
    """Düzeltilen kusurun kendisi: 21:10'da fark +42890'dır; düz `+= 600` 43200'ü aşar, ekran farkı 0 sayar."""
    olcum = olcum_betigi(monkeypatch)
    an = tahta_ani(21, 10)
    veri = {"dersler": gun(), "ileti": "", **olcum.simdi_ayari("09:05", an)}
    assert veri["saat_farki"] == 42890 and veri["tarih"] == "2026-11-18"
    bozuk = dict(veri, saat_farki=veri["saat_farki"] + 600)
    assert ekran.kilit_saat_farki(bozuk) == 0
    assert ekran.gunluk_program_gorunumu({"gun_programi": bozuk}, sayfa=None, tahta_an=an)["bloklar"] == []
    olcum.simdiyi_ilerlet(veri, 600, an)
    assert veri["saat_farki"] == -42910 and veri["tarih"] == "2026-11-17"
    assert len(ekran.gunluk_program_gorunumu({"gun_programi": veri}, sayfa=None, tahta_an=an)["bloklar"]) == 2
