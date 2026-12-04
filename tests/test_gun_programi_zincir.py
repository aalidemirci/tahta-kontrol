"""`gun_programi` sözleşmesi uçtan uca (0.24.0 inceleme bulgusu): sunucunun GERÇEK çıktısı ajandan ve ekrandan geçer.

Zincir: `kilit_program.ajan_gorunumu` → JSON (ağ) → `Servis._yanit_isle` → `Servis.gorunum()` → JSON (yerel soket) →
`ekran.gunluk_program_gorunumu`. İki tarafın ayrı testleri (elle kurulmuş sözlüklerle) birleşince çıkan kusuru
göremez: 24 satırda kesilen programda ekranın "Bugünün dersleri bitti." demesi tam bu boşluktan geçmişti.

Ayrıca iki tarafta ayrı ayrı yazılı sınırlar (24 satır, 80/160/16/60 karakter, ders no 20) burada eşlenir.
Bütün adlar uydurmadır; GTK gerekmez.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tahta_ajan import ekran, gun_programi
from tahta_sunucu import kilit_program, vt

ISTANBUL = ZoneInfo("Europe/Istanbul")
TARIH = "2026-11-17"  # salı (gun=1)
AN = int(datetime(2026, 11, 17, 8, tzinfo=ISTANBUL).timestamp())
TAHTA = {"subeler": "9/A"}


@pytest.fixture
def veri(tmp_path, monkeypatch):
    """Sunucunun veritabanı."""
    monkeypatch.setenv("TAHTA_VERI_DIZINI", str(tmp_path / "sunucu"))
    vt.hazirla()
    with vt.islem() as b:
        yield b


@pytest.fixture
def servis(tmp_path, monkeypatch):
    """Tahtadaki servis (ağsız; yanıt elle verilir). Tahtanın saati sunucununkiyle aynıdır (17 Kasım 08:00:00):
    saat farkı testin çalıştığı ana bağlı olmasın."""
    monkeypatch.setenv("TAHTA_AJAN_DIZIN", str(tmp_path / "ayar"))
    monkeypatch.setenv("TAHTA_AJAN_DURUM", str(tmp_path / "durum"))
    from tahta_ajan import ayar
    from tahta_ajan import servis as servis_mod

    monkeypatch.setattr(servis_mod.sistem, "etkin_oturum", lambda: {"sinif": "ogretmen", "tur": "x11"})
    asil = time.localtime
    tahta_saati = time.struct_time((2026, 11, 17, 8, 0, 0, 1, 321, 0))
    monkeypatch.setattr(servis_mod.time, "localtime", lambda *a: asil(*a) if a else tahta_saati)
    ayar.yaz({"sunucu": "https://ornek.invalid:8788", "tahta_id": 7, "anahtar": "uydurma"})
    s = servis_mod.Servis()
    s.yapi = ayar.oku()  # gerçek döngüde `_tur` ilk yanıttan önce ajan.json'u okur: tahta kayıtlıdır
    return s


def ogretmen(b, ad, soyad, aktif=1) -> int:
    return b.execute("INSERT INTO ogretmen(ad,soyad,aktif) VALUES(?,?,?)", (ad, soyad, aktif)).lastrowid


def ders(b, ogretmen_id=None, sube="9/A", no=1, adi="Örnek Ders", gun=1):
    """`no`. ders: 08:00'den başlayan 40 dk ders + 10 dk teneffüs (1 → 08:00–08:40, 7 → 13:00–13:40)."""
    i = no - 1
    bas, bit = f"{8 + (i * 50) // 60:02d}:{(i * 50) % 60:02d}", f"{8 + (i * 50 + 40) // 60:02d}:{(i * 50 + 40) % 60:02d}"
    b.execute("INSERT INTO ogretmen_program(sube,gun,ders_no,baslangic,bitis,ders_adi,ogretmen_id,guncelleme) "
              "VALUES(?,?,?,?,?,?,?,?)", (sube, gun, no, bas, bit, adi, ogretmen_id, AN))  # fmt: skip


def zincir(b, s, kip="kapali", simdi="08:10", tahta=TAHTA, an=AN, eski_sunucu=False):
    """(sunucunun sözlüğü, servisin ekrana verdiği durum, ekranın görünümü). Her adım JSON'dan geçer."""
    sunucu = kilit_program.ajan_gorunumu(b, tahta, an, kip)
    tel = json.loads(json.dumps(sunucu))  # ağdan geçen biçim
    if eski_sunucu and isinstance(tel, dict):
        tel.pop("eksik", None)  # bayrağı bilmeyen (0.24.0 öncesi) sunucu
    s._yanit_isle({"ayar": {"gun_programi": tel}})
    durum = json.loads(json.dumps(s.gorunum()))  # yerel soketten geçen biçim
    return sunucu, durum, ekran.gunluk_program_gorunumu(durum, sayfa=None, bugun=TARIH, simdi=simdi)


# ---- sınırlar üç yerde aynı -------------------------------------------------------------------------------
def test_sinirlar_sunucu_ajan_ve_ekranda_ayni():
    assert kilit_program.EN_COK_SATIR == gun_programi.SATIR_EN_COK == ekran.KILIT_PROGRAM_SATIR_SINIRI == 24
    assert kilit_program.DERS_ADI_EN_UZUN == gun_programi.DERS_ADI_EN_UZUN == ekran.KILIT_PROGRAM_DERS_ADI_SINIRI == 80
    assert kilit_program.OGRETMEN_EN_UZUN == gun_programi.OGRETMEN_EN_UZUN == ekran.KILIT_PROGRAM_OGRETMEN_SINIRI == 60
    assert gun_programi.SUBE_EN_UZUN == ekran.KILIT_PROGRAM_SUBE_SINIRI == 16
    assert gun_programi.ILETI_EN_UZUN == ekran.KILIT_PROGRAM_ILETI_SINIRI == 160
    assert gun_programi.DERS_NO_EN_COK == ekran.KILIT_PROGRAM_DERS_NO_SINIRI == 20
    # Sayfa satırı sınırı tam böler: son sayfa yarım kalmaz.
    assert ekran.KILIT_PROGRAM_SATIR_SINIRI % ekran.KILIT_PROGRAM_SAYFA_SATIRI == 0


def test_sunucunun_butun_iletileri_ajanin_ve_ekranin_sinirina_sigar(veri, servis, monkeypatch):
    """Sunucunun ürettiği her ileti zincirden KESİLMEDEN ve atılmadan geçer."""
    iletiler = []
    ders(veri, gun=3)  # bugün (salı) için satır yok
    sunucu, _, g = zincir(veri, servis)
    iletiler.append((sunucu["ileti"], g["ileti"]))
    for s in "ABCD":
        for no in range(1, 9):
            ders(veri, sube=f"9/{s}", no=no)
    sunucu, _, g = zincir(veri, servis, tahta={"subeler": "9/A,9/B,9/C,9/D"})
    iletiler.append((sunucu["ileti"], g["ileti"]))
    asil = kilit_program.program.gun_plani
    bas = datetime(2026, 11, 17, 9, tzinfo=ISTANBUL)
    monkeypatch.setattr(kilit_program.program, "gun_plani", lambda *a: {"tatil": None, "program_gunu": 1, "dersler": [
        ("sabah", "Sabah", 1, bas, bas.replace(minute=35)), ("ogle", "Öğle", 1, bas.replace(hour=13), bas.replace(hour=13, minute=35))]})  # fmt: skip
    sunucu, _, g = zincir(veri, servis)
    iletiler.append((sunucu["ileti"], g["ileti"]))
    monkeypatch.setattr(kilit_program.program, "gun_plani", lambda *a: {"tatil": "Tatil"})
    sunucu, _, g = zincir(veri, servis)
    iletiler.append((sunucu["ileti"], g["ileti"]))
    monkeypatch.setattr(kilit_program.program, "gun_plani", asil)
    assert [i for i, _ in iletiler] == [
        "Bugün için aktarılmış ders programı yok.", "Programın ilk 24 dersi gösteriliyor.",
        "Şube devresi günün çizelgesiyle eşleştirilemedi; idare derslik programını kontrol etsin.",
        "Bugün tatil; ders programı yok."]  # fmt: skip
    for sunucudaki, ekrandaki in iletiler:
        assert sunucudaki == ekrandaki and 0 < len(sunucudaki) <= gun_programi.ILETI_EN_UZUN


def test_en_uzun_ders_adi_ve_sube_zincirden_atilmadan_gecer(veri, servis):
    """Sunucu birleşik ders adını 80'de keser; ajan ve ekran aynı sınırı kullandığı için satır atılmaz."""
    for i in range(4):
        ders(veri, sube="Hazırlık/G", adi=f"Seçmeli Uydurma Uzun Adlı Ders {i} " + "x" * 20)
    sunucu, durum, g = zincir(veri, servis, tahta={"subeler": "Hazırlık/G"})
    (satir,) = sunucu["dersler"]
    assert len(satir["ders_adi"]) == kilit_program.DERS_ADI_EN_UZUN
    assert durum["gun_programi"]["dersler"][0]["ders_adi"] == satir["ders_adi"]
    assert g["satirlar"][0]["ders"] == satir["ders_adi"] and g["tek_sube"] == "Hazırlık/G"


# ---- öğretmen alanı: kapalı / tam / kısa ------------------------------------------------------------------
def test_ayar_kapaliyken_zincirin_hicbir_halkasinda_ogretmen_yok(veri, servis):
    ders(veri, ogretmen(veri, "Ayşe", "Yapay"), no=1, adi="Matematik")
    ders(veri, ogretmen(veri, "Ali", "Uydurma"), no=2, adi="Fizik")
    sunucu, durum, g = zincir(veri, servis, "kapali", simdi="08:10")
    for halka in (sunucu, durum, g, servis.gun_programi):
        metin = json.dumps(halka, ensure_ascii=False)
        assert "Yapay" not in metin and "Uydurma" not in metin
    assert "ogretmen" not in json.dumps(sunucu) and "ogretmen" not in json.dumps(durum["gun_programi"])
    assert g["satir_metinleri"] == ["1. 08:00–08:40 · Matematik", "2. 08:50–09:30 · Fizik"]
    assert g["bloklar"] == [
        {"tur": "simdi", "baslik": "ŞİMDİ · 1. ders · Matematik", "ayrinti": "08:00–08:40 · 30 dk kaldı"},
        {"tur": "sonra", "baslik": "SIRADAKİ · 2. ders · Fizik", "ayrinti": "08:50'de"}]  # fmt: skip
    assert set(durum["gun_programi"]) == {"tarih", "dersler", "ileti", "saat_farki"}  # saat_sn, gecerli_sn geçmez


@pytest.mark.parametrize(("kip", "ilk", "ikinci"), [("tam", "Ayşe Yapay", "Ali Uydurma"), ("kisa", "A. Yapay", "A. Uydurma")])
def test_ayar_acikken_ad_sunucudan_ekrana_ayni_bicimde_ulasir(veri, servis, kip, ilk, ikinci):
    ders(veri, ogretmen(veri, "Ayşe", "Yapay"), no=1, adi="Matematik")
    ders(veri, ogretmen(veri, "Ali", "Uydurma"), no=2, adi="Fizik")
    ders(veri, ogretmen(veri, "Pasif", "Kişi", aktif=0), no=3, adi="Kimya")
    sunucu, durum, g = zincir(veri, servis, kip, simdi="08:10")
    assert [d.get("ogretmen") for d in sunucu["dersler"]] == [ilk, ikinci, None]
    assert [d.get("ogretmen") for d in durum["gun_programi"]["dersler"]] == [ilk, ikinci, None]
    assert g["satir_metinleri"] == [f"1. 08:00–08:40 · Matematik · {ilk}", f"2. 08:50–09:30 · Fizik · {ikinci}",
                                    "3. 09:40–10:20 · Kimya"]  # fmt: skip
    assert g["bloklar"] == [
        {"tur": "simdi", "baslik": "ŞİMDİ · 1. ders · Matematik", "ayrinti": f"08:00–08:40 · 30 dk kaldı · {ilk}"},
        {"tur": "sonra", "baslik": "SIRADAKİ · 2. ders · Fizik", "ayrinti": f"08:50'de · {ikinci}"}]  # fmt: skip
    assert "Pasif" not in json.dumps([sunucu, durum, g], ensure_ascii=False)
    assert "ogretmen_id" not in json.dumps([sunucu, durum, g])  # kimlik hiçbir halkada yok


def test_ayni_saatte_cok_ogretmen_zincirden_gecer(veri, servis):
    # 1. ders: iki öğretmen sığar; 2. ders: dört uzun ad sığmaz; 3. ders: kısa kipte çakışan iki öğretmen.
    ders(veri, ogretmen(veri, "Zeki", "Uydurma"), no=1, adi="Seçmeli A")
    ders(veri, ogretmen(veri, "Çağla", "Yapay"), no=1, adi="Seçmeli B")
    for i in range(4):
        ders(veri, ogretmen(veri, f"Uydurma{i}", "Uzunsoyadlıöğretmen"), no=2, adi=f"Seçmeli {i}")
    ders(veri, ogretmen(veri, "Ayşe", "Örnek"), no=3, adi="Seçmeli X")
    ders(veri, ogretmen(veri, "Ali", "Örnek"), no=3, adi="Seçmeli Y")
    beklenen = {"tam": ["Çağla Yapay, Zeki Uydurma", "4 öğretmen", "Ali Örnek, Ayşe Örnek"],
                "kisa": ["Ç. Yapay, Z. Uydurma", "4 öğretmen", "Ali Örnek, Ayşe Örnek"]}  # fmt: skip
    for kip, adlar in beklenen.items():
        sunucu, durum, g = zincir(veri, servis, kip, simdi="08:55")
        assert [d["ogretmen"] for d in sunucu["dersler"]] == adlar, kip
        assert [s["ogretmen"] for s in g["satirlar"]] == adlar, kip
        assert g["bloklar"][0]["ayrinti"] == "08:50–09:30 · 35 dk kaldı · 4 öğretmen"
        assert g["bloklar"][1]["ayrinti"] == "09:40'ta · Ali Örnek, Ayşe Örnek"
        assert all(len(a) <= gun_programi.OGRETMEN_EN_UZUN for a in adlar)


def test_ayar_kapatilinca_ad_bir_sonraki_yanitta_zincirin_sonundan_da_kalkar(veri, servis):
    ders(veri, ogretmen(veri, "Ayşe", "Yapay"), adi="Matematik")
    assert zincir(veri, servis, "tam")[2]["satir_metinleri"] == ["1. 08:00–08:40 · Matematik · Ayşe Yapay"]
    _, durum, g = zincir(veri, servis, "kapali")
    assert g["satir_metinleri"] == ["1. 08:00–08:40 · Matematik"] and "Yapay" not in json.dumps(durum, ensure_ascii=False)
    assert "Yapay" not in json.dumps(servis.gun_programi, ensure_ascii=False)


def test_cevrimdisi_tahtada_ekrana_ad_gitmez_ders_ve_ozet_kalir(veri, servis):
    from tahta_ajan import ayar

    ders(veri, ogretmen(veri, "Ayşe", "Yapay"), adi="Matematik")
    zincir(veri, servis, "tam")
    servis.son_temas = time.time() - ayar.CEVRIMDISI_SN - 1
    durum = json.loads(json.dumps(servis.gorunum()))
    g = ekran.gunluk_program_gorunumu(durum, sayfa=None, bugun=TARIH, simdi="08:10")
    assert durum["cevrimdisi"] is True and "Yapay" not in json.dumps([durum, g], ensure_ascii=False)
    assert g["satir_metinleri"] == ["1. 08:00–08:40 · Matematik"]
    assert g["bloklar"] == [{"tur": "simdi", "baslik": "ŞİMDİ · 1. ders · Matematik", "ayrinti": "08:00–08:40 · 30 dk kaldı"}]


# ---- saat farkı zincirden geçer ---------------------------------------------------------------------------
def test_sunucunun_saati_yanlis_saatli_tahtada_simdiki_dersi_duzeltir(veri, servis, monkeypatch):
    """Tahta 05:58 gösteriyor (saat dilimi yanlış), sunucuda saat 08:58: özet sunucunun saatine göre 2. derstir."""
    from tahta_ajan import servis as servis_mod

    ders(veri, ogretmen(veri, "Ayşe", "Yapay"), no=1, adi="Matematik")
    ders(veri, ogretmen(veri, "Ali", "Uydurma"), no=2, adi="Fizik")
    tahta_an = time.mktime((2026, 11, 17, 5, 58, 0, 0, 0, -1))
    asil = time.localtime
    monkeypatch.setattr(servis_mod.time, "localtime", lambda *a: asil(*a) if a else asil(tahta_an))
    an = int(datetime(2026, 11, 17, 8, 58, tzinfo=ISTANBUL).timestamp())
    sunucu = kilit_program.ajan_gorunumu(veri, TAHTA, an, "tam")
    assert sunucu["saat_sn"] == 8 * 3600 + 58 * 60
    servis._yanit_isle({"ayar": {"gun_programi": json.loads(json.dumps(sunucu))}})
    durum = json.loads(json.dumps(servis.gorunum()))
    assert durum["gun_programi"]["saat_farki"] == 3 * 3600 and "saat_sn" not in durum["gun_programi"]
    g = ekran.gunluk_program_gorunumu(durum, sayfa=None, tahta_an=tahta_an)  # bugun/simdi verilmez: ekran kendi hesaplar
    assert g["baslik"] == "Bugünün ders programı · 9/A"
    assert g["bloklar"] == [{"tur": "simdi", "baslik": "ŞİMDİ · 2. ders · Fizik", "ayrinti": "08:50–09:30 · 32 dk kaldı · Ali Uydurma"}]


# ---- tatil, program yok -----------------------------------------------------------------------------------
def test_tatil_iletisi_ekrana_ulasir_ozet_ve_satir_yok(veri, servis, monkeypatch):
    ders(veri, ogretmen(veri, "Ayşe", "Yapay"), adi="Matematik")
    monkeypatch.setattr(kilit_program.program, "gun_plani", lambda *a: {"tatil": "Tatil"})
    sunucu, durum, g = zincir(veri, servis, "tam", simdi="09:00")
    assert sunucu["dersler"] == [] and "eksik" not in sunucu
    assert durum["gun_programi"] == {"tarih": TARIH, "dersler": [], "ileti": "Bugün tatil; ders programı yok.", "saat_farki": 0}
    assert g["gorunur"] and g["ileti"] == "Bugün tatil; ders programı yok." and g["satirlar"] == [] and g["bloklar"] == []
    assert "Yapay" not in json.dumps([sunucu, durum, g], ensure_ascii=False)


def test_program_ya_da_sube_yoksa_zincirin_sonunda_kutu_cikmaz(veri, servis):
    sunucu, durum, g = zincir(veri, servis, "tam")  # öğretmen programı hiç aktarılmamış
    assert sunucu is None and durum["gun_programi"] is None and not g["gorunur"]
    ders(veri)
    assert zincir(veri, servis)[2]["gorunur"]
    sunucu, durum, g = zincir(veri, servis, tahta={"subeler": ""})  # null: ajan elindeki programı da kaldırır
    assert sunucu is None and durum["gun_programi"] is None and not g["gorunur"]


# ---- 24 satırdan çok: eksik program -----------------------------------------------------------------------
def cok_sube(b, sube_sayisi, kimlik=None):
    subeler = [f"9/{harf}" for harf in "ABCDEFGH"[:sube_sayisi]]
    for sube in subeler:
        for no in range(1, 9):
            ders(b, kimlik, sube=sube, no=no, adi=f"Ders {no}")
    return {"subeler": ",".join(subeler)}


@pytest.mark.parametrize("kip", ["kapali", "tam", "kisa"])
def test_otuz_iki_satirlik_programda_yedinci_derste_dersler_bitti_yazilmaz(veri, servis, kip):
    """4 şube x 8 ders = 32 satır: sunucu ilk 24'ü (1.–6. dersler) gönderir. 7. ve 8. dersler sürerken ekran
    "Bugünün dersleri bitti." DEMEZ (0.24.0 inceleme bulgusu); listenin altında sunucunun iletisi durur."""
    tahta = cok_sube(veri, 4, ogretmen(veri, "Ayşe", "Yapay"))
    sunucu, durum, _ = zincir(veri, servis, kip, tahta=tahta)
    assert len(sunucu["dersler"]) == 24 and sunucu["eksik"] is True
    assert durum["gun_programi"]["eksik"] is True and len(durum["gun_programi"]["dersler"]) == 24
    assert max(d["bitis"] for d in sunucu["dersler"]) == "12:50"  # son inen satır 6. ders
    for simdi in ("13:10", "13:45", "14:00", "14:35", "18:00"):  # 7. ders, teneffüs, 8. ders, sonrası
        _, _, g = zincir(veri, servis, kip, simdi=simdi, tahta=tahta)
        assert g["eksik"] is True and g["bloklar"] == [] and g["ozet"]["durum"] == "", simdi
        assert ekran.KILIT_DERSLER_BITTI not in json.dumps(g, ensure_ascii=False), simdi
        assert g["ileti"] == "Programın ilk 24 dersi gösteriliyor." and g["sayfa"] == g["sayfa_sayisi"] - 1 == 5
    # 6. ders sürerken (elimizdeki son satırlar): ŞİMDİ bloğu kalır, SIRADAKİ yazılmaz (7. ders var ama listede yok).
    _, _, g = zincir(veri, servis, kip, simdi="12:20", tahta=tahta)
    assert [b["tur"] for b in g["bloklar"]] == ["simdi"] and g["bloklar"][0]["baslik"] == "ŞİMDİ · 9/A · 6. ders · Ders 6"
    assert g["bloklar"][0]["ayrinti"].startswith("12:10–12:50 · 30 dk kaldı") and g["bloklar"][0]["ayrinti"].endswith("+3 ders")
    # Günün ortasında eksik bayrağı hiçbir şeyi değiştirmez.
    _, _, g = zincir(veri, servis, kip, simdi="09:00", tahta=tahta)
    assert [b["tur"] for b in g["bloklar"]] == ["simdi", "sonra"]


def test_bayragi_bilmeyen_eski_sunucunun_kesik_listesinde_de_bitti_yazilmaz(veri, servis):
    tahta = cok_sube(veri, 4)
    _, durum, g = zincir(veri, servis, simdi="13:10", tahta=tahta, eski_sunucu=True)
    assert "eksik" not in durum["gun_programi"] and len(durum["gun_programi"]["dersler"]) == 24
    assert g["eksik"] is True and g["bloklar"] == []  # gelen satır sayısı sınıra ulaştı


def test_kesilmeyen_programda_son_dersten_sonra_dersler_bitti_yazilir(veri, servis):
    tahta = cok_sube(veri, 2)  # 2 x 8 = 16 satır
    sunucu, durum, g = zincir(veri, servis, simdi="14:35", tahta=tahta)
    assert "eksik" not in sunucu and "eksik" not in durum["gun_programi"] and g["eksik"] is False
    assert g["bloklar"] == [{"tur": "bitti", "baslik": "Bugünün dersleri bitti.", "ayrinti": ""}]
    _, _, g = zincir(veri, servis, simdi="14:00", tahta=tahta)  # 8. ders sürüyor
    assert [b["tur"] for b in g["bloklar"]] == ["simdi"]


def test_tam_sinir_kadar_dersi_olan_gunde_bitti_yazilmaz(veri, servis):
    """3 x 8 = 24: sunucu kesmez (bayrak yok) ama ekran sınıra ulaşan listeyi eksik sayar — zararsız yöndeki hata."""
    tahta = cok_sube(veri, 3)
    sunucu, _, g = zincir(veri, servis, simdi="14:35", tahta=tahta)
    assert len(sunucu["dersler"]) == 24 and "eksik" not in sunucu and sunucu["ileti"] == ""
    assert g["eksik"] is True and g["bloklar"] == [] and g["ileti"] == ""


def test_devresi_belirsiz_subenin_satirlari_atlaninca_bitti_yazilmaz(veri, servis, monkeypatch):
    """İki şubeli tahtada bir şubenin devresi eşleşmezse satırları atlanır; kalan şubenin dersleri bitince ekran
    "Bugünün dersleri bitti." demez (atlanan şubenin dersi sürüyor olabilir)."""
    ders(veri, sube="9/A", no=1, adi="Matematik")  # 08:00: çizelgedeki 1. derslerin hiçbirine uymuyor → belirsiz
    b_ = datetime(2026, 11, 17, 9, tzinfo=ISTANBUL)
    veri.execute("INSERT INTO ogretmen_program(sube,gun,ders_no,baslangic,bitis,ders_adi,guncelleme) "
                 "VALUES('10/A',1,1,'13:00','13:40','Fizik',?)", (AN,))  # fmt: skip
    monkeypatch.setattr(kilit_program.program, "gun_plani", lambda *a: {"tatil": None, "program_gunu": 1, "dersler": [
        ("sabah", "Sabah", 1, b_, b_.replace(minute=35)), ("ogle", "Öğle", 1, b_.replace(hour=13), b_.replace(hour=13, minute=35))]})  # fmt: skip
    sunucu, durum, g = zincir(veri, servis, simdi="14:00", tahta={"subeler": "9/A,10/A"})
    assert [d["sube"] for d in sunucu["dersler"]] == ["10/A"] and sunucu["eksik"] is True
    assert durum["gun_programi"]["eksik"] is True
    assert g["bloklar"] == [] and "eşleştirilemedi" in g["ileti"] and len(g["satirlar"]) == 1
    _, _, g = zincir(veri, servis, simdi="13:10", tahta={"subeler": "9/A,10/A"})
    assert [b["tur"] for b in g["bloklar"]] == ["simdi"]


def test_ayni_program_yeniden_gelince_yayin_yapilmaz_eksik_bayragi_degisince_yapilir(veri, servis, monkeypatch):
    """`eksik` programın parçasıdır (değişince ekrana yayınlanır); `saat_sn` ve `gecerli_sn` değildir."""
    tahta = cok_sube(veri, 4)
    zincir(veri, servis, tahta=tahta)
    yayinlar = []
    monkeypatch.setattr(servis, "yayinla", lambda *a, **k: yayinlar.append(1))
    zincir(veri, servis, tahta=tahta, an=AN + 20)  # 20 sn sonra aynı program (saat_sn, gecerli_sn farklı)
    assert yayinlar == []
    zincir(veri, servis, tahta=tahta, eski_sunucu=True)  # bayrak düştü: program değişti
    assert yayinlar == [1]
