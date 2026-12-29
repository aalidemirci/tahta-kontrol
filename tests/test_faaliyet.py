"""0.27.0 — faaliyet bildirimi (kural 44): mazeret/izin kaydı olan öğrenci sınıfın tahtasında "Görevli" / "İzinli".
Bütün adlar ve numaralar UYDURMADIR."""

# ruff: noqa: F811  (içe aktarılan fikstürler test parametresi olarak yeniden adlandırılır)
from __future__ import annotations

import json
import time

import pytest
from test_yoklama import OGRENCI_CSV, ajan, baslat, hazir, ogrenci_id  # noqa: F401
from test_yoklama_defter import defterli  # noqa: F401
from yardimci import an, bekle, ileti, sorgu, yeni_ajan_durumu

from tahta_ajan import faaliyet as ajan_faaliyet
from tahta_ajan import servis as servis_mod
from tahta_sunucu import faaliyet, vt
from tahta_sunucu import yoklama as yk

YETENEKLI = yeni_ajan_durumu(yetenekler=["acil", "duyuru_id", "yoklama", "faaliyet"])
DERS_BOYU = yeni_ajan_durumu(yetenekler=["acil", "duyuru_id", "yoklama", "faaliyet", "faaliyet_ders"])


def mazeret(okul_no: str, tur: str, bas="2026-11-18", bit="2026-11-18", ders=None) -> None:
    ders_bas, ders_bit = ders or (None, None)
    with vt.islem() as b:
        b.execute(
            "INSERT INTO yoklama_mazeret (ogrenci_id, bas_tarih, bit_tarih, ders_bas, ders_bit, devre, tur, giren, olusturma) "
            "VALUES (?, ?, ?, ?, ?, '', ?, 'deneme', 0)", (ogrenci_id(okul_no), bas, bit, ders_bas, ders_bit, tur))  # fmt: skip


def ac(panel, acik=True):
    return panel.post("/ayarlar", data={"bolum": "faaliyet", "fb_formu": "1", **({"fb_acik": "1"} if acik else {})})


def tahta_satiri():
    with vt.islem() as b:
        return b.execute("SELECT * FROM tahta WHERE subeler = '10/A'").fetchone()


def gorunum(saat, dakika=0, butun_ders=False):
    with vt.islem() as b:
        return faaliyet.ajan_gorunumu(b, tahta_satiri(), int(an(18, saat, dakika).timestamp()), butun_ders)


def test_ayar_varsayilan_kapali_ve_nobetcisiz_form_yazmaz(panel, defterli):
    with vt.islem() as b:
        assert faaliyet.ayar_al(b) is False
    yanit = panel.post("/ayarlar", data={"bolum": "faaliyet", "fb_acik": "1"})
    assert "t=hata" in yanit.headers["location"]
    with vt.islem() as b:
        assert faaliyet.ayar_al(b) is False
    assert "t=hata" not in ac(panel).headers["location"]
    with vt.islem() as b:
        assert faaliyet.ayar_al(b) is True
    assert sorgu("SELECT ayrinti FROM kayit WHERE islem = ?", faaliyet.ISLEM_ADI) == [{"ayrinti": "açık"}]
    ac(panel, acik=False)
    with vt.islem() as b:
        assert faaliyet.ayar_al(b) is False


def test_ayar_metni_bildirimin_kapatilana_kadar_durdugunu_soyler(panel, defterli):
    """0.28.0'dan beri bildirim süreyle kalkmaz; ayar metni eski "2 dakika"yı söylemez."""
    metin = " ".join(panel.get("/ayarlar/yoklama").text.split())
    assert "Kapat'a basılana ya da ders bitene kadar durur" in metin and "ders başında 2 dakika" not in metin


def test_tahtada_yalniz_iki_etiket_raporlu_izinli_gorunur():
    assert faaliyet.tahta_turu("gorevli") == "gorevli"
    for tur in ("izinli", "raporlu", "mazeretli"):
        assert faaliyet.tahta_turu(tur) == "izinli"
    assert faaliyet.tahta_turu("iptal") is None and faaliyet.tahta_turu("bilinmeyen") is None
    assert set(yk.MAZERET_TURLERI) == {"izinli", "raporlu", "mazeretli", "gorevli"}  # yeni tür eklenirse burası düşünülür


def test_kapaliyken_mazeret_tablosu_okunmaz_ve_liste_bos(panel, defterli):
    mazeret("1047", "raporlu")
    sorgular: list[str] = []
    with vt.islem() as b:
        b.set_trace_callback(sorgular.append)
        try:
            g = faaliyet.ajan_gorunumu(b, tahta_satiri(), int(an(18, 8, 21).timestamp()))
            liste = faaliyet.liste_turleri(b, [{"id": ogrenci_id("1047")}], "2026-11-18", "10/A", 1)
        finally:
            b.set_trace_callback(None)
    assert g == [] and liste == []
    assert not any("yoklama_mazeret" in s for s in sorgular)


def test_ders_basinda_on_dakika_yalniz_kapsanan_ogrenci_etiketle_gider(panel, defterli):
    ac(panel)
    mazeret("1047", "raporlu")  # tam gün
    mazeret("1102", "gorevli", ders=(1, 2))
    mazeret("0215", "izinli", bas="2026-11-19", bit="2026-11-19")  # başka gün
    mazeret("1150", "mazeretli", ders=(3, 3))
    g = gorunum(8, 21)
    assert len(g) == 1
    d = g[0]
    assert (d["sube"], d["ders_no"], d["fazla"]) == ("10/A", 1, 0) and 0 < d["kalan_sn"] <= faaliyet.PENCERE_SN
    # Etiket yoklama listesinin maskesiyle yazılır (bu fikstürde "Ayşe Y. (47)").
    assert d["ogrenciler"] == [{"etiket": "Ayşe Y. (47)", "tur": "izinli"}, {"etiket": "Burak K.", "tur": "gorevli"}]
    metin_ = json.dumps(g, ensure_ascii=False)
    for gizli in ("raporlu", "YILMAZ", "KAYA", "2026-11-19", "deneme"):
        assert gizli not in metin_
    assert gorunum(8, 31) == []  # 10 dakika geçti
    assert gorunum(9, 5) == []  # teneffüs
    ucuncu = gorunum(10, 1)
    assert [o["etiket"] for o in ucuncu[0]["ogrenciler"]] == ["Ayşe Y. (47)", "Ayşe Y. (50)"]


def test_iptal_edilen_mazeret_ve_yoklama_kapaliyken_gitmez(panel, defterli):
    ac(panel)
    mazeret("1047", "iptal")
    assert gorunum(8, 21) == []
    mazeret("1102", "izinli")
    with vt.islem() as b:
        ayar = yk.ayar_al(b)
        vt.ayar_yaz(b, "yoklama", {**ayar, "etkin": False})
    assert gorunum(8, 21) == []


def test_yalniz_yetenekli_ajana_ve_tahtanin_subesine_gider(panel, tahta, defterli, saat):
    ac(panel)
    mazeret("1047", "gorevli")
    mazeret("2001", "gorevli")  # 10/B: bu tahtanın şubesi değil
    saat.ayarla(an(18, 8, 22))
    eski = bekle(tahta, defterli["basliklar"], durum=yeni_ajan_durumu(yetenekler=["acil", "duyuru_id", "yoklama"]))
    assert "faaliyet" not in eski["ayar"]
    yeni = bekle(tahta, defterli["basliklar"], durum=YETENEKLI)
    assert [o["etiket"] for d in yeni["ayar"]["faaliyet"] for o in d["ogrenciler"]] == ["Ayşe Y. (47)"]


def test_ders_boyu_yetenekli_ajana_ders_bitene_kadar_bildir_yalniz_ilk_on_dakika(panel, defterli):
    """0.28.0: öğretmen yüzer düğmeden bütün ders boyunca açar; bildirim kendiliğinden yalnız ders başında açılır."""
    ac(panel)
    mazeret("1047", "gorevli")
    bas = gorunum(8, 21, butun_ders=True)
    assert len(bas) == 1 and bas[0]["bildir"] is True
    orta = gorunum(8, 45, butun_ders=True)
    assert len(orta) == 1 and orta[0]["bildir"] is False and orta[0]["anahtar"] == bas[0]["anahtar"]
    assert 0 < orta[0]["kalan_sn"] < bas[0]["kalan_sn"]
    assert bas[0]["kalan_sn"] > faaliyet.PENCERE_SN  # ders sonuna kadar
    assert gorunum(9, 5, butun_ders=True) == []  # teneffüs
    assert "bildir" not in gorunum(8, 21)[0] and gorunum(8, 45) == []  # eski ajan: değişmedi


def test_ders_boyu_yalniz_yetenegi_bildiren_ajana(panel, tahta, defterli, saat):
    ac(panel)
    mazeret("1047", "gorevli")
    saat.ayarla(an(18, 8, 45))
    assert bekle(tahta, defterli["basliklar"], durum=YETENEKLI)["ayar"]["faaliyet"] == []
    yeni = bekle(tahta, defterli["basliklar"], durum=DERS_BOYU)["ayar"]["faaliyet"]
    assert [o["etiket"] for d in yeni for o in d["ogrenciler"]] == ["Ayşe Y. (47)"] and yeni[0]["bildir"] is False


def test_yoklama_listesinde_tur_kimlikle_gider(panel, tahta, defterli, saat):
    saat.ayarla(an(18, 8, 25))
    mazeret("1102", "raporlu")
    belirtec = baslat(tahta, defterli).json()["belirtec"]
    kapali = ajan(tahta, defterli["basliklar"], "liste", {"belirtec": belirtec, "sube": "10/A", "ders_no": 1}).json()
    assert kapali["faaliyet"] == []
    ac(panel)
    acik = ajan(tahta, defterli["basliklar"], "liste", {"belirtec": belirtec, "sube": "10/A", "ders_no": 1}).json()
    assert acik["faaliyet"] == [{"id": ogrenci_id("1102"), "tur": "izinli"}]
    assert "raporlu" not in json.dumps(acik) and acik["yok"] == []  # etiket yoklama durumunu değiştirmez


def test_ayar_sayfasinda_kart_ve_eski_ajan_uyarisi(panel, defterli):
    sayfa = panel.get("/ayarlar/yoklama").text
    assert 'id="faaliyet"' in sayfa and 'name="fb_formu"' in sayfa and "Görevli" in sayfa
    yanit = ac(panel)
    assert "ajan güncellenmeli" in ileti(yanit)


# ---- ajan tarafı ---------------------------------------------------------------------------------------
def test_sinirlar_iki_tarafta_ayni():
    assert ajan_faaliyet.OGRENCI_EN_COK == faaliyet.OGRENCI_EN_COK
    assert ajan_faaliyet.DERS_EN_COK == faaliyet.DERS_EN_COK
    assert ajan_faaliyet.KALAN_EN_COK_SN == faaliyet.KALAN_EN_COK_SN
    assert faaliyet.DERS_YETENEGI in servis_mod.YETENEKLER
    assert ajan_faaliyet.ETIKETLER == faaliyet.ETIKETLER
    assert faaliyet.YETENEK in servis_mod.YETENEKLER


def test_ajan_cozucusu_bozuk_ve_tc_benzeri_ogeyi_atar():
    ham = [
        {"anahtar": "a", "sube": "10/A", "ders_no": 1, "kalan_sn": 300,
         "ogrenciler": [{"etiket": "1047 Ayşe Y.", "tur": "gorevli"}, {"etiket": "12345678901", "tur": "izinli"},
                        {"etiket": "1102 Burak K.", "tur": "raporlu"}, {"etiket": "0215 Cemre D.", "tur": "izinli"}],
         "fazla": 3, "dayanak": "belge"},
        {"anahtar": "b", "sube": "10/B", "ders_no": True, "kalan_sn": 300, "ogrenciler": [{"etiket": "x", "tur": "izinli"}]},
        {"anahtar": "c", "sube": "10/C", "ders_no": 2, "kalan_sn": 0, "ogrenciler": [{"etiket": "x", "tur": "izinli"}]},
        "bozuk",
    ]  # fmt: skip
    sonuc = ajan_faaliyet.coz(ham)
    assert sonuc == [{"anahtar": "a", "sube": "10/A", "ders_no": 1, "kalan_sn": 300.0, "fazla": 3, "bildir": True,
                      "ogrenciler": [{"etiket": "1047 Ayşe Y.", "tur": "gorevli"}, {"etiket": "0215 Cemre D.", "tur": "izinli"}]}]  # fmt: skip
    cok = [{**ham[0], "anahtar": str(i), "ogrenciler": [{"etiket": f"{i} Ad S.", "tur": "izinli"}] * 20} for i in range(9)]
    sonuc = ajan_faaliyet.coz(cok)
    assert len(sonuc) == ajan_faaliyet.DERS_EN_COK and all(len(d["ogrenciler"]) == ajan_faaliyet.OGRENCI_EN_COK for d in sonuc)
    assert ajan_faaliyet.coz(None) == [] and ajan_faaliyet.coz({"a": 1}) == []
    # 0.28.0: `bildir` yalnız açıkça False ise False (0.27.0 sunucusu alanı göndermez, listeyi yalnız ders başında yollar)
    assert ajan_faaliyet.coz([{**ham[0], "bildir": False}])[0]["bildir"] is False
    assert ajan_faaliyet.coz([{**ham[0], "bildir": "hayır"}])[0]["bildir"] is True
    assert ajan_faaliyet.coz([{**ham[0], "kalan_sn": 99999}])[0]["kalan_sn"] == ajan_faaliyet.KALAN_EN_COK_SN
    assert ajan_faaliyet.liste_coz([{"id": 1, "tur": "gorevli"}, {"id": 2, "tur": "raporlu"}, {"id": 9, "tur": "izinli"}], {1, 2}) == {1: "gorevli"}


def test_bildirim_metni_ve_imza():
    dersler = [{"anahtar": "k2", "sube": "10/A", "ders_no": 3, "fazla": 2,
                "ogrenciler": [{"etiket": "1047 Ayşe Y.", "tur": "izinli"}, {"etiket": "1102 Burak K.", "tur": "gorevli"}]},
               {"anahtar": "k1", "sube": "10/B", "ders_no": 3, "fazla": 0, "ogrenciler": [{"etiket": "2001 Deniz Ç.", "tur": "izinli"}]}]  # fmt: skip
    assert ajan_faaliyet.bildirim_metni(dersler) == (
        "10/A · 3. ders\nGörevli: 1102 Burak K.\nİzinli: 1047 Ayşe Y.\nve 2 öğrenci daha\n10/B · 3. ders\nİzinli: 2001 Deniz Ç.")
    assert ajan_faaliyet.imza(dersler) == "k1|k2"
    assert ajan_faaliyet.ogrenci_sayisi(dersler) == 5  # 2 + "ve 2 öğrenci daha" + 1
    assert ajan_faaliyet.kendiliginden_acilir(dersler)  # alan yok: eski sunucu, ders başı
    assert not ajan_faaliyet.kendiliginden_acilir([{**d, "bildir": False} for d in dersler])


def test_yuzer_dugmede_gorevli_izinli_ogesi_yalniz_liste_doluyken_en_basta():
    from tahta_ajan import yuzer

    dugme = {"acik": True, "islemler": ["kilitle", "sayac"], "kilitle_kullanilabilir": True}
    bos = yuzer.dugme_ayari({"dugme": dugme, "faaliyet": []})
    assert bos["faaliyet"] == 0 and [o["islem"] for o in yuzer.menu_ogeleri(bos)] == ["kilitle", "sayac"]
    liste = [{"anahtar": "a", "sube": "10/A", "ders_no": 1, "fazla": 1, "bildir": False,
              "ogrenciler": [{"etiket": "1047 Ayşe Y.", "tur": "gorevli"}]}]  # fmt: skip
    dolu = yuzer.dugme_ayari({"dugme": dugme, "faaliyet": liste})
    ogeler = yuzer.menu_ogeleri(dolu)
    assert ogeler[0] == {"islem": "faaliyet", "etiket": "Görevli/izinli (2)", "etkin": True}
    assert "Ayşe" not in json.dumps(dolu, ensure_ascii=False)  # menüye ad girmez, yalnız sayı
    # Düğme kapalıysa öğe de yoktur (liste tek başına düğmeyi göstermez).
    assert yuzer.dugme_ayari({"dugme": {"acik": False}, "faaliyet": liste})["faaliyet"] == 0


@pytest.fixture()
def servis(tmp_path, monkeypatch):
    monkeypatch.setenv("TAHTA_AJAN_DIZIN", str(tmp_path / "ayar"))
    monkeypatch.setenv("TAHTA_AJAN_DURUM", str(tmp_path / "durum"))
    from tahta_ajan import ayar

    monkeypatch.setattr(servis_mod.sistem, "kapat", lambda: "benzetim")
    monkeypatch.setattr(servis_mod.sistem, "yeniden_baslat", lambda: "benzetim")
    s = servis_mod.Servis()
    s.yapi = ayar.oku()
    s.kok = tmp_path
    return s


def test_servis_listesi_bellekte_suresinde_kalkar_ve_diske_yazilmaz(servis, monkeypatch):
    yayin = []
    monkeypatch.setattr(servis, "yayinla", lambda: yayin.append(1))
    monkeypatch.setattr(servis, "cevrimdisi", lambda: False)
    monkeypatch.setattr(servis, "kayitli", lambda: True)
    ham = [{"anahtar": "a", "sube": "10/A", "ders_no": 1, "kalan_sn": 60, "ogrenciler": [{"etiket": "1047 Ayşe Y.", "tur": "gorevli"}]}]
    servis._yanit_isle({"ayar": {"faaliyet": ham}})
    assert yayin and servis.gorunum()["faaliyet"][0]["ogrenciler"] == [{"etiket": "1047 Ayşe Y.", "tur": "gorevli"}]
    assert servis.gorunum()["faaliyet"][0]["bildir"] is True
    sayi = len(yayin)
    servis._yanit_isle({"ayar": {"faaliyet": [{**ham[0], "kalan_sn": 50}]}})
    assert len(yayin) == sayi  # yalnız kalan süre değişti: yeniden yayın yok
    servis._yanit_isle({"ayar": {}})  # anahtar yok (eski sunucu): dokunulmaz
    assert servis.faaliyet
    servis._kaydet()
    for dosya in servis.kok.rglob("*"):
        if dosya.is_file():
            assert "Ayşe" not in dosya.read_text(encoding="utf-8", errors="ignore"), dosya
    monkeypatch.setattr(servis, "cevrimdisi", lambda: True)
    assert servis.gorunum()["faaliyet"] == []  # sunucuya ulaşılamıyorken ad ekrana gitmez
    servis.faaliyet[0]["bitis"] = time.monotonic() - 1
    assert servis._faaliyet_suresi_denetle() and servis.faaliyet == []
    servis._yanit_isle({"ayar": {"faaliyet": ham}})
    servis._yanit_isle({"ayar": {"faaliyet": []}})  # boş liste temizler
    assert servis.faaliyet == []


def test_ekran_etiketi_yoklama_durumundan_sonra_gelir_bildirim_kilitte_bekler():
    from tahta_ajan import ekran

    assert ekran.ogrenci_durum_yazisi("var", "gorevli") == ("GÖREVLİ", "faaliyet")
    assert ekran.ogrenci_durum_yazisi("var", "izinli") == ("İZİNLİ", "faaliyet")
    assert ekran.ogrenci_durum_yazisi("yok", "izinli") == ("YOK", "yok")  # öğretmen yine "yok" işaretleyebilir
    assert ekran.ogrenci_durum_yazisi("var", None) == ("", "")
    dolu = {"faaliyet": [{"anahtar": "a"}]}
    assert ekran.faaliyet_bildirim_gosterilir(dolu, ana_gorunur=False)
    assert not ekran.faaliyet_bildirim_gosterilir(dolu, ana_gorunur=True)  # tam ekran sayfa (kilit, yoklama…)
    assert not ekran.faaliyet_bildirim_gosterilir({**dolu, "kilitli": True}, ana_gorunur=False)
    assert not ekran.faaliyet_bildirim_gosterilir({**dolu, "acil": {"tur": "acil"}}, ana_gorunur=False)
    assert not ekran.faaliyet_bildirim_gosterilir({"faaliyet": []}, ana_gorunur=False)
    # Sağ üst köşe; yüzer düğme oradaysa onun altına iner.
    assert ekran.faaliyet_bildirim_konumu((0, 0, 1920, 1080), 600, 200, 18) == (1302, 18)
    assert ekran.faaliyet_bildirim_konumu((0, 0, 1920, 1080), 600, 200, 18, (1800, 40, 96)) == (1302, 154)
