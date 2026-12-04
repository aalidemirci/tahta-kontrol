"""Kilit ekranında dersin öğretmeninin adı (0.24.0, kullanıcı isteği 04.12.2026): sunucu tarafı.

Ayar `kilit_ogretmen_adi` (kapali | tam | kisa; varsayılan kapalı), yanıttaki `ogretmen` alanı (yalnız ayar açıkken,
yalnız `gun_programi_ogretmen` yeteneğini bildiren ajana, yalnız etkin ve eşleşmiş öğretmen), çok öğretmenli ders
saati, `saat_sn`, Ayarlar kartı. Bütün adlar uydurmadır.
"""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from yardimci import ayar_sayfasi, bekle, gir, ileti, kullanici_ekle, kur_ve_gir, sorgu, tahta_ekle

from tahta_ajan import gun_programi as ajan_gun_programi
from tahta_ajan import servis as ajan_servis
from tahta_sunucu import ayar_bolumleri, kilit_program, vt, yoklama

ISTANBUL = ZoneInfo("Europe/Istanbul")
AN = int(datetime(2026, 11, 17, 8, tzinfo=ISTANBUL).timestamp())  # salı (gun=1)
TAHTA = {"subeler": "9/A"}
YENI = {"kilitli": False, "yetenekler": ["gun_programi", "gun_programi_ogretmen"]}
ESKI = {"kilitli": False, "yetenekler": ["gun_programi"]}


@pytest.fixture
def veri(tmp_path, monkeypatch):
    monkeypatch.setenv("TAHTA_VERI_DIZINI", str(tmp_path))
    vt.hazirla()
    with vt.islem() as b:
        yield b


def ogretmen(b, ad, soyad, aktif=1) -> int:
    return b.execute("INSERT INTO ogretmen(ad,soyad,aktif) VALUES(?,?,?)", (ad, soyad, aktif)).lastrowid


def ders(b, ogretmen_id=None, sube="9/A", no=1, bas="08:00", bit="08:40", adi="Örnek Ders", gun=1):
    b.execute("INSERT INTO ogretmen_program(sube,gun,ders_no,baslangic,bitis,ders_adi,ogretmen_id,guncelleme) "
              "VALUES(?,?,?,?,?,?,?,?)", (sube, gun, no, bas, bit, adi, ogretmen_id, AN))  # fmt: skip


# ---- ayar ve biçim ----------------------------------------------------------------------------------------
def test_ayar_varsayilan_kapali_ve_bozuk_deger_kapaliya_duser(veri):
    assert kilit_program.VARSAYILAN == "kapali" and list(kilit_program.SECENEKLER) == ["kapali", "tam", "kisa"]
    assert kilit_program.ayar_al(veri) == "kapali"
    for bozuk in ("hepsi", 1, None, ["tam"], {"kip": "tam"}):
        vt.ayar_yaz(veri, kilit_program.AYAR_ANAHTARI, bozuk)
        assert kilit_program.ayar_al(veri) == "kapali", bozuk
    vt.ayar_yaz(veri, kilit_program.AYAR_ANAHTARI, "kisa")
    assert kilit_program.ayar_al(veri) == "kisa"


def test_form_cozucu_bilinmeyen_ve_eksik_degeri_reddeder():
    assert kilit_program.ayar_coz({"ko_kip": "tam"}) == "tam"
    assert kilit_program.ayar_coz({"ko_kip": "kapali"}) == "kapali"
    for govde in ({}, {"ko_kip": ""}, {"ko_kip": "Tam"}, {"ko_kip": "ogretmen"}, {"og_kip": "tam"}):
        assert kilit_program.ayar_coz(govde) is None, govde


@pytest.mark.parametrize(("ad", "soyad", "tam", "kisa"), [
    ("Ayşe", "Yılmaz", "Ayşe Yılmaz", "A. Yılmaz"),
    ("İlker", "Çelik", "İlker Çelik", "İ. Çelik"),
    ("ilker", "Çelik", "ilker Çelik", "İ. Çelik"),  # baş harf Türkçe büyütülür (i → İ)
    ("ışıl", "Öz", "ışıl Öz", "I. Öz"),
    ("Mehmet  Ali", " Şahin ", "Mehmet Ali Şahin", "M. Şahin"),
    # Soyad boş (isteğe bağlı alan; tam ad "Ad"a yazılmış olabilir): tek sözcük olduğu gibi gider ("Y." bilgi
    # taşımaz); birden çok sözcükte son sözcük soyad sayılır (toplu yüklemenin kuralı).
    ("Yapay", "", "Yapay", "Yapay"),
    ("Ayşe Yılmaz", "", "Ayşe Yılmaz", "A. Yılmaz"),
    ("Mehmet Ali Şahin", "  ", "Mehmet Ali Şahin", "M. Şahin"),
    ("ilker  çelik", None, "ilker çelik", "İ. çelik"),
    ("", "Yılmaz", "Yılmaz", "Yılmaz"),
    ("", "", "", ""),
])  # fmt: skip
def test_ogretmen_etiketi_tam_ve_kisa(ad, soyad, tam, kisa):
    assert kilit_program.ogretmen_etiketi(ad, soyad, "tam") == tam
    assert kilit_program.ogretmen_etiketi(ad, soyad, "kisa") == kisa
    assert kilit_program.ogretmen_etiketi(ad, soyad, "kapali") == ""
    assert kilit_program.ogretmen_etiketi(ad, soyad, "bilinmeyen") == ""


def test_soyadsiz_kisa_etiket_ortak_yoklama_etiketini_degistirmez(veri):
    """Kural yalnız kilit ekranı içindir: yoklama ve USB anahtar etiketi (`yoklama.ogretmen_etiketi`) aynı kalır."""
    assert yoklama.ogretmen_etiketi("Yapay", "") == "Y."
    assert yoklama.ogretmen_etiketi("Ayşe Yılmaz", "") == "A."
    ders(veri, ogretmen(veri, "Ayşe Yılmaz", ""), no=1)
    ders(veri, ogretmen(veri, "Yapay", ""), no=2, bas="08:50", bit="09:30")
    assert [d["ogretmen"] for d in kilit_program.ajan_gorunumu(veri, TAHTA, AN, "kisa")["dersler"]] == ["A. Yılmaz", "Yapay"]
    assert [d["ogretmen"] for d in kilit_program.ajan_gorunumu(veri, TAHTA, AN, "tam")["dersler"]] == ["Ayşe Yılmaz", "Yapay"]


def test_ogretmenler_kimlikle_sayilir_kisa_cakismada_tam_ad_yazilir():
    yaz = kilit_program.ogretmenleri_yaz
    assert yaz({}, "kisa") == "" and yaz({}, "tam") == "" and yaz({1: ("Ayşe", "Yapay")}, "kapali") == ""
    uc = {1: ("Ayşe", "Yapay"), 2: ("Ali", "Yapay"), 3: ("Zeki", "Uydurma")}
    assert yaz(uc, "tam") == "Ali Yapay, Ayşe Yapay, Zeki Uydurma"
    # Kısa kipte "A. Yapay" iki ayrı öğretmene düşer: o ders saatinin adları tam yazılır (üç öğretmen iki ad olmasın).
    assert yaz(uc, "kisa") == "Ali Yapay, Ayşe Yapay, Zeki Uydurma"
    # Çakışma yoksa kısa biçim korunur.
    assert yaz({1: ("Ayşe", "Yapay"), 3: ("Zeki", "Uydurma")}, "kisa") == "A. Yapay, Z. Uydurma"
    # Çakışan adlar tam biçimde sığmıyorsa sayı KİMLİKTEN gelir (ayrık kısa etiket 3, öğretmen 4).
    dort = {1: ("Ayşegül", "Uzunsoyadlıkişi"), 2: ("Aliihsan", "Uzunsoyadlıkişi"), 3: ("Zekeriya", "Uydurmaoğulları"),
            4: ("Çağlayan", "Yapaysoyadlı")}  # fmt: skip
    assert yaz(dort, "kisa") == "4 öğretmen" and yaz(dort, "tam") == "4 öğretmen"
    # Tam kipte birebir adaş iki öğretmen tek ad olarak yazılır; taşmada sayı yine kimlikten gelir.
    adas = {1: ("Ali", "Yapay"), 2: ("Ali", "Yapay")}
    assert yaz(adas, "tam") == "Ali Yapay"
    uzun_adas = {1: ("Abdurrahman Selahattin", "Uydurmaoğulları"), 2: ("Abdurrahman Selahattin", "Uydurmaoğulları"),
                 3: ("Muhammed Mustafa", "Yapaysoyadlıkişi")}  # fmt: skip
    assert yaz(uzun_adas, "tam") == "3 öğretmen"  # ayrık ad 2, öğretmen 3
    # Kısa kipte birebir adaşları tam biçim ayırmaz: kısa biçim kalır (ayırmayan tam ad açılmaz), üçüncü kişi de kısa.
    assert yaz(adas, "kisa") == "A. Yapay"
    assert yaz({**adas, 3: ("Zeki", "Uydurma")}, "kisa") == "A. Yapay, Z. Uydurma"
    # Adaşlarla birlikte tam biçimin ayırdığı bir çakışma varsa tam biçime dönülür.
    assert yaz({**adas, 3: ("Ayşe", "Yapay")}, "kisa") == "Ali Yapay, Ayşe Yapay"
    # Yalnız harf büyüklüğü farklı kayıt birebir adaştır: tam ad açılmaz.
    assert yaz({1: ("Ali", "Yapay"), 2: ("ali", "Yapay")}, "kisa") == "A. Yapay"
    # Etiketi boş çıkan kayıt sayılmaz.
    assert yaz({1: ("", ""), 2: ("Zeki", "Uydurma")}, "kisa") == "Z. Uydurma"
    # `ogretmenleri_birlestir`in sayısı verilmezse ayrık etiket sayısıdır (eski çağrı biçimi).
    assert kilit_program.ogretmenleri_birlestir(["A" * 30, "B" * 29], sayi=5) == "5 öğretmen"
    assert kilit_program.ogretmenleri_birlestir(["A" * 29, "B" * 29], sayi=5) == "A" * 29 + ", " + "B" * 29


def test_cok_ogretmen_sirali_birlesir_altmis_karakteri_asinca_sayi_yazilir():
    assert kilit_program.ogretmenleri_birlestir([]) == ""
    assert kilit_program.ogretmenleri_birlestir(["Zeki Uydurma", "", "Çağla Yapay", "Zeki Uydurma"]) == "Çağla Yapay, Zeki Uydurma"
    # Türkçe sıra: Ç, C'den sonra; Ö, O'dan sonra; Ş, S'den sonra.
    assert kilit_program.ogretmenleri_birlestir(["Şule A", "Sena A", "Çağla A", "Cem A"]) == "Cem A, Çağla A, Sena A, Şule A"
    tam_altmis = ["A" * 29, "B" * 29]  # 29 + 2 + 29 = 60: sığar
    assert kilit_program.ogretmenleri_birlestir(tam_altmis) == "A" * 29 + ", " + "B" * 29
    assert kilit_program.ogretmenleri_birlestir(["A" * 30, "B" * 29]) == "2 öğretmen"
    uzun = [f"Uydurma Öğretmen {i:02d}" for i in range(5)]
    assert kilit_program.ogretmenleri_birlestir(uzun) == "5 öğretmen"
    assert kilit_program.OGRETMEN_EN_UZUN == ajan_gun_programi.OGRETMEN_EN_UZUN == 60


def test_yetenek_adlari_ajanla_ayni():
    assert kilit_program.YETENEK == "gun_programi" and kilit_program.YETENEK in ajan_servis.YETENEKLER
    assert kilit_program.OGRETMEN_YETENEGI == "gun_programi_ogretmen"
    assert kilit_program.OGRETMEN_YETENEGI in ajan_servis.YETENEKLER


# ---- ajan_gorunumu ----------------------------------------------------------------------------------------
def test_kapaliyken_yanitta_ogretmenle_ilgili_hicbir_alan_yok(veri):
    ders(veri, ogretmen(veri, "Yapay", "Öğretmen"))
    for kip in ("kapali", "bilinmeyen", "", None):
        g = kilit_program.ajan_gorunumu(veri, TAHTA, AN, kip) if kip is not None else kilit_program.ajan_gorunumu(veri, TAHTA, AN)
        assert set(g["dersler"][0]) == {"sube", "ders_no", "baslangic", "bitis", "ders_adi"}, kip
        assert "Yapay" not in json.dumps(g, ensure_ascii=False) and "ogretmen" not in json.dumps(g), kip


def test_kapaliyken_ogretmen_tablosu_hic_okunmaz(veri):
    ders(veri, ogretmen(veri, "Yapay", "Öğretmen"))
    sorgular: list[str] = []
    veri.set_trace_callback(sorgular.append)
    try:
        kilit_program.ajan_gorunumu(veri, TAHTA, AN, "kapali")
        kapali = list(sorgular)
        sorgular.clear()
        kilit_program.ajan_gorunumu(veri, TAHTA, AN, "tam")
        acik = list(sorgular)
    finally:
        veri.set_trace_callback(None)
    assert not any("JOIN ogretmen" in s or "FROM ogretmen " in s for s in kapali)
    assert sum("JOIN ogretmen o" in s for s in acik) == 1


def test_acikken_ad_yalniz_ogretmen_tablosundan_ve_bicimiyle_gelir(veri):
    ders(veri, ogretmen(veri, "İlker", "Çelik"), adi="Yapay Ders")
    tam = kilit_program.ajan_gorunumu(veri, TAHTA, AN, "tam")["dersler"][0]
    kisa = kilit_program.ajan_gorunumu(veri, TAHTA, AN, "kisa")["dersler"][0]
    assert tam == {"sube": "9/A", "ders_no": 1, "baslangic": "08:00", "bitis": "08:40", "ders_adi": "Yapay Ders",
                   "ogretmen": "İlker Çelik"}  # fmt: skip
    assert kisa["ogretmen"] == "İ. Çelik"
    # Kimlik, kod, PIN, öğretmenin öbür dersleri yanıtta yoktur.
    assert set(tam) == {"sube", "ders_no", "baslangic", "bitis", "ders_adi", "ogretmen"}


def test_pasif_ve_eslesmemis_ogretmende_ad_yok(veri):
    pasif = ogretmen(veri, "Pasif", "Uydurma", aktif=0)
    ders(veri, pasif, no=1)
    ders(veri, None, no=2, bas="08:50", bit="09:30", adi="Eşleşmemiş - Kişi Adı Değil")  # ders başlığından ad ÇIKARILMAZ
    etkin = ogretmen(veri, "Etkin", "Uydurma")
    ders(veri, etkin, no=3, bas="09:40", bit="10:20")
    dersler = kilit_program.ajan_gorunumu(veri, TAHTA, AN, "tam")["dersler"]
    assert ["ogretmen" in d for d in dersler] == [False, False, True]
    assert dersler[2]["ogretmen"] == "Etkin Uydurma"
    assert "Pasif" not in json.dumps(dersler, ensure_ascii=False)
    # Öğretmen sonradan silinirse (ON DELETE SET NULL) ad da kalkar.
    veri.execute("DELETE FROM ogretmen WHERE id = ?", (etkin,))
    assert "ogretmen" not in kilit_program.ajan_gorunumu(veri, TAHTA, AN, "tam")["dersler"][2]


def test_secmeli_gruplarda_adlar_birlesir_pasif_olan_cikar(veri):
    a = ogretmen(veri, "Zeki", "Uydurma")
    b_ = ogretmen(veri, "Çağla", "Yapay")
    c = ogretmen(veri, "Pasif", "Kişi", aktif=0)
    ders(veri, a, adi="Seçmeli A")
    ders(veri, b_, adi="Seçmeli B")
    ders(veri, c, adi="Seçmeli C")
    ders(veri, None, adi="Seçmeli D")
    (tek,) = kilit_program.ajan_gorunumu(veri, TAHTA, AN, "tam")["dersler"]
    assert tek["ders_adi"] == "Seçmeli A / Seçmeli B / Seçmeli C / Seçmeli D"
    assert tek["ogretmen"] == "Çağla Yapay, Zeki Uydurma"
    assert kilit_program.ajan_gorunumu(veri, TAHTA, AN, "kisa")["dersler"][0]["ogretmen"] == "Ç. Yapay, Z. Uydurma"


def test_cok_ogretmen_sigmazsa_sayi_yazilir(veri):
    for i in range(4):
        ders(veri, ogretmen(veri, f"Uydurma{i}", "Uzunsoyadlıöğretmen"), adi=f"Seçmeli {i}")
    (tek,) = kilit_program.ajan_gorunumu(veri, TAHTA, AN, "tam")["dersler"]
    assert tek["ogretmen"] == "4 öğretmen"
    # Kısa kipte dördü de "U. Uzunsoyadlıöğretmen" olurdu (dört öğretmen tek ad): çakışmada tam adlara dönülür,
    # onlar da sığmadığı için öğretmen sayısı yazılır.
    assert kilit_program.ajan_gorunumu(veri, TAHTA, AN, "kisa")["dersler"][0]["ogretmen"] == "4 öğretmen"


def test_kisa_kipte_ayni_etikete_dusen_ogretmenler_tam_adla_yazilir(veri):
    for ad, soyad, baslik in (("Ayşe", "Yapay", "Seçmeli A"), ("Ali", "Yapay", "Seçmeli B"), ("Zeki", "Uydurma", "Seçmeli C")):
        ders(veri, ogretmen(veri, ad, soyad), adi=baslik)
    # Çakışma yalnız o ders saatini etkiler: 2. derste çakışma yok, kısa biçim sürer.
    ders(veri, ogretmen(veri, "Çağla", "Örnek"), no=2, bas="08:50", bit="09:30", adi="Fizik")
    kisa = kilit_program.ajan_gorunumu(veri, TAHTA, AN, "kisa")["dersler"]
    assert [d["ogretmen"] for d in kisa] == ["Ali Yapay, Ayşe Yapay, Zeki Uydurma", "Ç. Örnek"]
    tam = kilit_program.ajan_gorunumu(veri, TAHTA, AN, "tam")["dersler"]
    assert [d["ogretmen"] for d in tam] == ["Ali Yapay, Ayşe Yapay, Zeki Uydurma", "Çağla Örnek"]
    assert "ogretmen_id" not in json.dumps(kisa) and "ogretmen_id" not in json.dumps(tam)  # kimlik yanıta girmez


def test_kisa_kipte_cakisan_adlar_sigmazsa_sayi_ogretmen_sayisidir(veri):
    for ad, soyad in (("Ayşegül", "Uzunsoyadlıkişi"), ("Aliihsan", "Uzunsoyadlıkişi"), ("Zekeriya", "Uydurmaoğulları"),
                      ("Çağlayan", "Yapaysoyadlı")):  # fmt: skip
        ders(veri, ogretmen(veri, ad, soyad), adi=f"Seçmeli {ad}")
    assert kilit_program.ajan_gorunumu(veri, TAHTA, AN, "kisa")["dersler"][0]["ogretmen"] == "4 öğretmen"  # 3 değil


def test_ayni_ogretmenin_iki_satiri_tek_kisi_sayilir_adaslar_ayri_sayilir(veri):
    ayni = ogretmen(veri, "Zeki", "Uydurma")
    ders(veri, ayni, adi="Seçmeli A")
    ders(veri, ayni, adi="Seçmeli B")
    assert kilit_program.ajan_gorunumu(veri, TAHTA, AN, "kisa")["dersler"][0]["ogretmen"] == "Z. Uydurma"
    assert kilit_program.ajan_gorunumu(veri, TAHTA, AN, "tam")["dersler"][0]["ogretmen"] == "Zeki Uydurma"
    # Birebir adaş iki AYRI öğretmen (2. ders): tam kipte tek ad; uzun bir üçüncüyle taşınca sayı 3'tür (2 değil).
    for _ in range(2):
        ders(veri, ogretmen(veri, "Abdurrahman Selahattin", "Uydurmaoğulları"), no=2, bas="08:50", bit="09:30", adi="Seçmeli")
    assert kilit_program.ajan_gorunumu(veri, TAHTA, AN, "tam")["dersler"][1]["ogretmen"] == "Abdurrahman Selahattin Uydurmaoğulları"
    ders(veri, ogretmen(veri, "Muhammed Mustafa", "Yapaysoyadlıkişi"), no=2, bas="08:50", bit="09:30", adi="Seçmeli")
    assert kilit_program.ajan_gorunumu(veri, TAHTA, AN, "tam")["dersler"][1]["ogretmen"] == "3 öğretmen"
    # Pasif öğretmen sayıya da girmez.
    veri.execute("UPDATE ogretmen SET aktif = 0 WHERE ad = 'Muhammed Mustafa'")
    assert kilit_program.ajan_gorunumu(veri, TAHTA, AN, "tam")["dersler"][1]["ogretmen"] == "Abdurrahman Selahattin Uydurmaoğulları"


def test_yalniz_tahtanin_subelerinin_bugunku_derslerindeki_ad_gider(veri):
    bu = ogretmen(veri, "Bu", "Sınıfın")
    baska = ogretmen(veri, "Başka", "Şubenin")
    yarin = ogretmen(veri, "Yarınki", "Dersin")
    ders(veri, bu)
    ders(veri, baska, sube="10/B")
    ders(veri, yarin, gun=2)
    ders(veri, bu, sube="11/C", no=5, bas="12:00", bit="12:40")  # aynı öğretmenin başka şubedeki dersi gitmez
    g = kilit_program.ajan_gorunumu(veri, TAHTA, AN, "tam")
    metin = json.dumps(g, ensure_ascii=False)
    assert [d["ogretmen"] for d in g["dersler"]] == ["Bu Sınıfın"]
    assert "Başka" not in metin and "Yarınki" not in metin and "11/C" not in metin


def test_sorgu_sayisi_ogretmen_ve_ders_sayisindan_bagimsiz(veri):
    def say(n):
        veri.execute("DELETE FROM ogretmen_program")
        for i in range(n):
            ders(veri, ogretmen(veri, f"Uydurma{i}", "Kişi"), no=i % 8 + 1, bas=f"{8 + i % 8:02d}:00", bit=f"{8 + i % 8:02d}:40",
                 adi=f"Ders {i}")  # fmt: skip
        sorgular: list[str] = []
        veri.set_trace_callback(sorgular.append)
        try:
            kilit_program.ajan_gorunumu(veri, TAHTA, AN, "tam")
        finally:
            veri.set_trace_callback(None)
        return len(sorgular)

    assert say(1) == say(24)


def test_saat_sn_sunucunun_istanbul_saatidir(veri):
    ders(veri)
    assert kilit_program.ajan_gorunumu(veri, TAHTA, AN)["saat_sn"] == 8 * 3600
    an = int(datetime(2026, 11, 17, 23, 59, 59, tzinfo=ISTANBUL).timestamp())
    g = kilit_program.ajan_gorunumu(veri, TAHTA, an)
    assert g["saat_sn"] == 86399 and g["gecerli_sn"] == 1
    assert kilit_program.saat_sn(int(datetime(2026, 11, 17, 0, 0, 0, tzinfo=ISTANBUL).timestamp())) == 0
    # Tatil/boş gün iletisinde de bulunur (ajan saat farkını her durumda ölçebilsin).
    veri.execute("DELETE FROM ogretmen_program")
    ders(veri, gun=3)
    bos = kilit_program.ajan_gorunumu(veri, TAHTA, AN)
    assert bos["dersler"] == [] and bos["saat_sn"] == 8 * 3600


# ---- uçtan uca: /ajan/bekle ve Ayarlar --------------------------------------------------------------------
@pytest.fixture
def okul(panel, tahta, saat):
    """Pazartesi 16.11.2026 09:00 (gun=0); bir yeni, bir eski ajanlı tahta, ikisi de 9/A."""
    kur_ve_gir(panel)
    with vt.islem() as b:
        kimlik = ogretmen(b, "Yapay", "Öğretmen")
        b.execute("INSERT INTO ogretmen_pin(ogretmen_id, kod) VALUES(?, '101')", (kimlik,))
        ders(b, kimlik, gun=0, bas="09:00", bit="09:40", adi="Yapay Ders")
    return {"yeni": tahta_ekle(panel, tahta, "T-01", YENI, surum="0.24.0", subeler="9/A"),
            "eski": tahta_ekle(panel, tahta, "T-02", ESKI, surum="0.23.0", subeler="9/A")}  # fmt: skip


def program(tahta, basliklar, durum):
    return bekle(tahta, basliklar, durum)["ayar"]["gun_programi"]


def kaydet(panel, kip):
    return panel.post("/ayarlar", data={"bolum": "kilit_ogretmen_adi", "ko_kip": kip})


def test_varsayilan_kapali_yanitta_ad_yok(panel, tahta, okul):
    g = program(tahta, okul["yeni"], YENI)
    assert len(g["dersler"]) == 1 and "ogretmen" not in g["dersler"][0]
    assert "Yapay Öğretmen" not in json.dumps(bekle(tahta, okul["yeni"], YENI), ensure_ascii=False)
    assert g["saat_sn"] == 9 * 3600


def test_acik_ve_yetenekli_ajana_ad_gider_eski_ajana_gitmez(panel, tahta, okul):
    yanit = kaydet(panel, "tam")
    assert yanit.status_code == 303 and "t=hata" not in yanit.headers["location"]
    assert yanit.headers["location"].startswith("/ayarlar/kilit?yer=ogretmen_adi&m=")
    assert "1 tahtada ajan güncellenmeli" in ileti(yanit)
    assert program(tahta, okul["yeni"], YENI)["dersler"][0]["ogretmen"] == "Yapay Öğretmen"
    eski = bekle(tahta, okul["eski"], ESKI)
    assert "ogretmen" not in eski["ayar"]["gun_programi"]["dersler"][0]
    assert "Yapay Öğretmen" not in json.dumps(eski, ensure_ascii=False)
    # Kod, PIN, kimlik hiçbir kipte gitmez.
    tam_yanit = json.dumps(bekle(tahta, okul["yeni"], YENI), ensure_ascii=False)
    assert "ogretmen_id" not in tam_yanit and '"101"' not in tam_yanit and "pin" not in tam_yanit.lower()
    kaydet(panel, "kisa")
    assert program(tahta, okul["yeni"], YENI)["dersler"][0]["ogretmen"] == "Y. Öğretmen"
    kaydet(panel, "kapali")
    assert "ogretmen" not in program(tahta, okul["yeni"], YENI)["dersler"][0]


def test_gun_programi_yetenegi_olmayan_ajana_program_da_gitmez(panel, tahta, okul):
    kaydet(panel, "tam")
    yanit = bekle(tahta, okul["yeni"], {"kilitli": False, "yetenekler": ["gun_programi_ogretmen"]})
    assert "gun_programi" not in yanit["ayar"]


def test_ayar_yalniz_kendi_anahtarini_yazar_ve_kayda_ad_dusmez(panel, tahta, okul):
    def tablo():
        return {s["anahtar"]: s["deger"] for s in sorgu("SELECT anahtar, deger FROM ayar")}

    once = tablo()
    kaydet(panel, "tam")
    sonra = tablo()
    assert {a for a in set(once) | set(sonra) if once.get(a) != sonra.get(a)} == {kilit_program.AYAR_ANAHTARI}
    kayit = sorgu("SELECT * FROM kayit WHERE islem = ?", kilit_program.ISLEM_ADI)
    assert len(kayit) == 1 and kayit[0]["ayrinti"] == "ad ve soyad"
    assert "Yapay" not in json.dumps(sorgu("SELECT * FROM kayit"), ensure_ascii=False)
    # Aynı değer yeniden gönderilince kayıt düşmez.
    assert "değişmedi" in ileti(kaydet(panel, "tam"))
    assert len(sorgu("SELECT * FROM kayit WHERE islem = ?", kilit_program.ISLEM_ADI)) == 1


@pytest.mark.parametrize("govde", [
    {"bolum": "kilit_ogretmen_adi"},
    {"bolum": "kilit_ogretmen_adi", "ko_kip": ""},
    {"bolum": "kilit_ogretmen_adi", "ko_kip": "hepsi"},
    {"bolum": "kilit_ogretmen_adi", "og_kip": "ogretmen", "kilit_kodu": "1234", "okul_adi": "Başka"},
])  # fmt: skip
def test_eksik_ya_da_bozuk_form_hicbir_sey_yazmaz(panel, tahta, okul, govde):
    kaydet(panel, "kisa")
    once = sorgu("SELECT anahtar, deger FROM ayar ORDER BY anahtar")
    yanit = panel.post("/ayarlar", data=govde)
    assert yanit.status_code == 303 and "t=hata" in yanit.headers["location"]
    assert sorgu("SELECT anahtar, deger FROM ayar ORDER BY anahtar") == once


def test_baska_bolumun_formu_ogretmen_adi_ayarini_degistirmez(panel, tahta, okul):
    kaydet(panel, "tam")
    panel.post("/ayarlar", data={"bolum": "otomatik_giris", "og_kip": "kapali", "ko_kip": "kapali"})
    panel.post("/ayarlar", data={"bolum": "acilis_kilidi", "ko_kip": "kapali"})
    with vt.islem() as b:
        assert kilit_program.ayar_al(b) == "tam"


def test_idareci_ayari_degistiremez(panel, tahta, okul):
    kullanici_ekle(panel, "idareci1")
    gir(panel, "idareci1")
    yanit = kaydet(panel, "tam")
    assert yanit.status_code in (303, 403)
    with vt.islem() as b:
        assert kilit_program.ayar_al(b) == "kapali"


def test_ayarlar_karti_ve_ozet(panel, tahta, okul):
    sayfa = ayar_sayfasi(panel, "kilit")
    assert 'id="ogretmen_adi"' in sayfa and "Kilit ekranında öğretmen adı" in sayfa
    assert 'name="ko_kip" value="kapali" checked' in sayfa
    for kod in kilit_program.SECENEKLER:
        assert f'name="ko_kip" value="{kod}"' in sayfa
    assert "programa göre" in sayfa and "o an sınıfta kimin olduğunu göstermez" in sayfa
    assert "tahtada ajan güncellenmeli; güncellenmeyen tahtada öğretmen adı görünmez" not in sayfa  # kapalıyken uyarı yok
    assert "Yapay Öğretmen" not in sayfa  # kartta kişi adı çizilmez
    kaydet(panel, "kisa")
    sayfa = ayar_sayfasi(panel, "kilit")
    assert 'name="ko_kip" value="kisa" checked' in sayfa
    assert "1 tahtada ajan güncellenmeli; güncellenmeyen tahtada öğretmen adı görünmez." in sayfa
    assert "Yapay Öğretmen" not in sayfa and "Y. Öğretmen" not in sayfa
    panel.post("/ayarlar", data={"bolum": "kilit_kodu", "kilit_kodu": "2468"})
    ozet = kilit_ozeti()["metin"]
    assert ozet.endswith(" · kilit ekranında öğretmen adı") and "Öğretmen" not in ozet.replace("öğretmen adı", "")
    assert "ogretmen_adi" in ayar_bolumleri.bolum("kilit")["yerler"]


def kilit_ozeti() -> dict:
    with vt.islem() as b:
        return ayar_bolumleri.ozetler(b, datetime.fromtimestamp(AN, ISTANBUL).date(), ipler=[])["kilit"]


def test_ozet_kilit_kodu_tanimsizken_de_ogretmen_adinin_acik_oldugunu_yazar(panel, tahta, okul):
    """Öğretmen adı kilit koduna bağlı değildir (program ve idare kilidi kodsuz da kilit ekranı açar): herkese açık
    ekranda ad yayımlayan ayar, kod tanımsızken de Ayarlar giriş kartının özetinde görünür."""
    assert kilit_ozeti() == {"metin": "Kod tanımsız", "ton": "uyari", "kisa": "Tanımsız"}
    for kip in ("tam", "kisa"):
        kaydet(panel, kip)
        assert kilit_ozeti() == {"metin": "Kod tanımsız · kilit ekranında öğretmen adı", "ton": "uyari", "kisa": "Tanımsız"}, kip
    assert "Kod tanımsız · kilit ekranında öğretmen adı" in panel.get("/ayarlar").text
    kaydet(panel, "kapali")
    assert kilit_ozeti()["metin"] == "Kod tanımsız"
    # Kod tanımlıyken: ayar açıkken ek var, kapalıyken yok; dar menüdeki kısa karşılık değişmez.
    panel.post("/ayarlar", data={"bolum": "kilit_kodu", "kilit_kodu": "2468"})
    kapali = kilit_ozeti()
    assert kapali["metin"].startswith("Kod tanımlı · açılışta kilit ") and "öğretmen adı" not in kapali["metin"]
    kaydet(panel, "tam")
    acik = kilit_ozeti()
    assert acik["metin"] == kapali["metin"] + " · kilit ekranında öğretmen adı"
    assert (acik["ton"], acik["kisa"]) == (kapali["ton"], kapali["kisa"]) == ("", "Tanımlı")


def test_program_aktarilmamissa_kart_uyarir(panel, tahta, okul):
    with vt.islem() as b:
        b.execute("DELETE FROM ogretmen_program")
    yanit = kaydet(panel, "tam")
    assert "Öğretmen programı henüz aktarılmadığı için" in ileti(yanit)
    assert "Öğretmen programı henüz aktarılmadı" in ayar_sayfasi(panel, "kilit")
