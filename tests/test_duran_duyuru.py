"""0.25.0 (kural 42): kilit ekranında duran duyuru ve biçimli metin. Uydurma veriyle.

Tek çözücü `tahta_ajan.bicim` (sunucu önizlemesi, eski ajana giden düz metin ve tahtadaki Pango aynı yerden);
duran duyuru durumdur (`ayar.duran_duyurular`), tam ekran komutu yalnız bir kez ve yalnız kilidi açık tahtada görünür.
"""

from __future__ import annotations

import time

import pytest
from yardimci import bekle, ileti, kimlik, komut_verisi, kur_ve_gir, sorgu, tahta_ekle

from tahta_ajan import bicim, duran_duyuru, ekran
from tahta_sunucu import duyuru, vt, zamanlama

YENI = {"kilitli": False, "yetenekler": ["acil", "duyuru_id", "duyuru_bicim", "duran_duyuru"]}
ESKI = {"kilitli": False, "yetenekler": ["acil", "duyuru_id"]}


# ---- biçim çözücü -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("metin", "beklenen"),
    [
        ("**kalın** ve *italik*", [["kalın", "k"], [" ve ", ""], ["italik", "i"]]),
        ("==Cuma 14:00==", [["Cuma 14:00", "v"]]),
        ("**kalın *ve italik***", [["kalın ", "k"], ["ve italik", "ki"]]),
        ("2 * 3 * 4", [["2 * 3 * 4", ""]]),  # boşlukla çevrili yıldız işaret değildir
        ("** boşluklu **", [["** boşluklu **", ""]]),
        ("\\*\\*düz\\*\\*", [["**düz**", ""]]),
        ("**açılıp kapanmayan", [["**açılıp kapanmayan", ""]]),
    ],
)
def test_satir_ici_isaretler(metin, beklenen):
    assert bicim.coz(metin) == [{"tur": "p", "parcalar": beklenen}]


def test_bloklar_baslik_madde_ve_bos_satir():
    bloklar = bicim.coz("\n## Veli toplantısı\n\n\n- 9. sınıflar\n• 10. **sınıflar**\n\n")
    assert [b["tur"] for b in bloklar] == ["baslik", "bos", "madde", "madde"]
    assert bloklar[3]["parcalar"] == [["10. ", ""], ["sınıflar", "k"]]
    assert bicim.duz("## Başlık\n- bir\n**iki**") == "Başlık\n• bir\niki"
    assert bicim.coz("#etiket")[0]["tur"] == "p"  # # ardından boşluk yoksa başlık değil


def test_pango_her_metni_kacirir_ve_rengi_dogrular():
    cikti = bicim.pango('<b>&</b> ==x== <span foreground="red">', "#aabbcc")
    assert "&lt;b&gt;&amp;&lt;/b&gt;" in cikti and '<span foreground="#aabbcc">x</span>' in cikti
    assert "<span foreground=\"red\">" not in cikti
    assert bicim.pango("==x==", 'red" weight="bold') == "<b>x</b>"  # geçersiz renk: vurgu kalın yazılır
    assert bicim.pango("## A\n- b") == '<span size="larger" weight="bold">A</span>\n•  b'


def test_ozel_kullanim_karakterleri_atilir_ve_kacir_geri_doner():
    assert bicim.duz("ab") == "ab"
    for metin in ("Ah*** Yı****", "x == y \\ z", "## değil\n- değil\n# değil"):
        assert bicim.duz(bicim.kacir(metin)) == metin
        assert not bicim.bicimli_mi(bicim.kacir(metin))


def test_derin_ic_ice_girdi_sinirlanir():
    metin = "*" * 2000 + "a" + "*" * 2000
    assert isinstance(bicim.coz(metin), list)


# ---- ajanın çözücüsü ve sınırların eşliği ---------------------------------------------------------------------
def test_sinirlar_sunucu_ajan_ve_ekranla_ayni():
    assert duran_duyuru.BASLIK_EN_UZUN == zamanlama.DURAN_BASLIK_EN_UZUN
    assert duran_duyuru.METIN_EN_UZUN == zamanlama.DURAN_METIN_EN_UZUN
    assert duran_duyuru.EN_COK == duyuru.DURAN_EN_COK
    assert duran_duyuru.KALAN_EN_COK >= zamanlama.DURAN_KALIS_SN[1]
    from tahta_ajan import servis

    assert duyuru.BICIM_YETENEGI in servis.YETENEKLER and duyuru.DURAN_YETENEGI in servis.YETENEKLER


def test_ajan_cozucu_suzer_ve_keser():
    ham = [
        {"id": 3, "baslik": "B" * 200, "metin": "M" * 900, "kalan_sn": 10**9},
        {"id": 3, "baslik": "", "metin": "aynı kimlik", "kalan_sn": 60},
        {"id": True, "metin": "bool kimlik", "kalan_sn": 60},
        {"id": 4, "metin": "  ", "kalan_sn": 60},
        {"id": 5, "metin": "süresi yok", "kalan_sn": 0},
        "bozuk",
        {"id": 6, "metin": "iki", "kalan_sn": 60},
        {"id": 7, "metin": "üç", "kalan_sn": 60},
        {"id": 8, "metin": "fazla", "kalan_sn": 60},
    ]
    liste = duran_duyuru.coz(ham)
    assert [d["id"] for d in liste] == [3, 6, 7]
    assert len(liste[0]["baslik"]) == 80 and len(liste[0]["metin"]) == 600
    assert liste[0]["kalan_sn"] == duran_duyuru.KALAN_EN_COK
    assert duran_duyuru.coz(None) == [] and duran_duyuru.coz({"id": 1}) == []


# ---- form doğrulaması --------------------------------------------------------------------------------------------
class F(dict):
    def getlist(self, ad):
        return []


def _form(**ek):
    return F({"metin": "Veli toplantısı", "sure_dk": "5", "kip": "duran", "kalis": "2", "kalis_birim": "gun", **ek})


def test_form_duran_alanlari():
    bilgi = zamanlama.form_coz(_form(), 1_800_000_000)
    assert bilgi["kip"] == "duran" and bilgi["kalis_sn"] == 2 * 86400
    assert zamanlama.form_coz(F({"metin": "x", "sure_dk": "5"}), 1_800_000_000)["kip"] == "tam"
    for ek, ileti_ in (
        ({"kalis": "31"}, "1 saat ile 30 gün"),
        ({"kalis": "0"}, "1 saat ile 30 gün"),
        ({"kalis_birim": "hafta"}, "1 saat ile 30 gün"),
        ({"kalis": "1", "kalis_birim": "saat", "sure_dk": "90"}, "tam ekran süresinden kısa"),
        ({"metin": "x" * 601}, "600"),
        ({"baslik": "b" * 81}, "80"),
        ({"kip": "yan"}, "nerede"),
    ):
        with pytest.raises(ValueError, match=ileti_):
            zamanlama.form_coz(_form(**ek), 1_800_000_000)
    # Tam ekranda eski sınırlar geçerli (4000 karakter).
    assert zamanlama.form_coz(F({"metin": "x" * 3000, "sure_dk": "5", "kip": "tam"}), 1_800_000_000)["kalis_sn"] == 0


# ---- sunucu: yayın, ajan yanıtı, durdurma ----------------------------------------------------------------------
@pytest.fixture()
def okul(panel, tahta):
    kur_ve_gir(panel)
    return {"yeni": tahta_ekle(panel, tahta, "Yeni", durum=YENI), "eski": tahta_ekle(panel, tahta, "Eski", durum=ESKI)}


def _yayimla(panel, **ek):
    form = {"baslik": "Veli", "metin": "## Toplantı\n- **Cuma** ==14:00==", "sure_dk": "5", "kapatilabilir": "1",
            "kime": "tumu", "zaman": "hemen", "kip": "duran", "kalis": "1", "kalis_birim": "gun", **ek}  # fmt: skip
    yanit = panel.post("/duyurular", data=form)
    assert yanit.status_code == 303, ileti(yanit)
    return sorgu("SELECT * FROM duyuru ORDER BY id DESC")[0]


def test_duran_yayin_komutu_ve_durum_yetenege_gore(okul, panel, tahta, saat):
    d = _yayimla(panel)
    assert d["kip"] == "duran" and d["bicim"] == 1 and d["bitis"] == d["an"] + 86400
    assert {s["tahta_id"] for s in sorgu("SELECT tahta_id FROM duyuru_tahta WHERE duyuru_id = ?", d["id"])} == {
        kimlik(okul["yeni"]), kimlik(okul["eski"])}  # fmt: skip
    komutlar = {s["tahta_id"]: s for s in sorgu("SELECT * FROM komut WHERE tur = 'duyuru'")}
    yeni, eski = komut_verisi(komutlar[kimlik(okul["yeni"])]), komut_verisi(komutlar[kimlik(okul["eski"])])
    assert yeni["duran"] is True and yeni["bicim"] is True and yeni["metin"].startswith("## Toplantı")
    assert "duran" not in eski and "bicim" not in eski and eski["metin"] == "Toplantı\n• Cuma 14:00"
    assert yeni["bitis_sunucu"] == d["an"] + 300  # tam ekran yalnız sure_dk kadar

    ayar = bekle(tahta, okul["yeni"], YENI)["ayar"]
    assert ayar["duran_duyurular"] == [
        {"id": d["id"], "baslik": "Veli", "metin": "## Toplantı\n- **Cuma** ==14:00==", "kalan_sn": 86400}]
    assert "duran_duyurular" not in bekle(tahta, okul["eski"], ESKI)["ayar"]

    # Tam ekran süresi geçince de kilit ekranında durur; kalış bitince düşer.
    saat.ilerlet(3600)
    assert bekle(tahta, okul["yeni"], YENI)["ayar"]["duran_duyurular"][0]["kalan_sn"] == 86400 - 3600
    saat.ilerlet(86400)
    assert bekle(tahta, okul["yeni"], YENI)["ayar"]["duran_duyurular"] == []


def test_gunlerce_duran_yayinin_bitisi_tarihiyle_yazilir(okul, panel, saat):
    """Yalnız saat yazılırsa 5 gün duracak yayın bugün bitecekmiş gibi görünür (Duyurular ve Bugün)."""
    from datetime import datetime

    d = _yayimla(panel, kalis="5")
    tarih = datetime.fromtimestamp(d["bitis"], zamanlama.ISTANBUL).strftime("%d.%m.%Y %H:%M")
    assert f'<td data-etiket="Bitiş">{tarih}</td>' in panel.get("/duyurular").text
    assert f"{tarih}'" in panel.get("/").text.replace("&#39;", "'")


def test_en_cok_uc_en_yenisi_onde_ve_durdurma(okul, panel, tahta, saat):
    idler = []
    for i in range(4):
        idler.append(_yayimla(panel, baslik=f"D{i}")["id"])
        saat.ilerlet(10)
    liste = bekle(tahta, okul["yeni"], YENI)["ayar"]["duran_duyurular"]
    assert [x["id"] for x in liste] == idler[::-1][:3]
    assert panel.get("/duyurular").text.count("data-duran") == 4
    yanit = panel.post(f"/duyurular/yayin/{idler[3]}/durdur")
    assert yanit.status_code == 303 and "durduruldu" in ileti(yanit)
    assert [x["id"] for x in bekle(tahta, okul["yeni"], YENI)["ayar"]["duran_duyurular"]] == idler[::-1][1:4]


def test_tam_ekran_duyuru_listeye_girmez_ve_bicim_yetenege_gore(okul, panel, tahta):
    d = _yayimla(panel, kip="tam", metin="**önemli**")
    assert d["kip"] == "tam" and d["bitis"] == d["an"] + 300
    assert not sorgu("SELECT * FROM duyuru_tahta")
    assert bekle(tahta, okul["yeni"], YENI)["ayar"]["duran_duyurular"] == []
    eski = [komut_verisi(s) for s in sorgu("SELECT * FROM komut WHERE tur = 'duyuru' AND tahta_id = ?", kimlik(okul["eski"]))]
    assert eski[0]["metin"] == "önemli"


def test_sinav_sube_duyurusu_bicimli_degildir(okul):
    """Maskeli adlardaki yıldızlar (Ah*** Yı****) işaret sayılmaz: komut_metni olan yayın biçimsizdir."""
    with vt.islem() as b:
        duyuru_id, _ = duyuru.duyuru_yayimla(
            b, baslik="Sınav", metin="özet", sure_sn=60, kapatilabilir=True, hedef={"tumu": True}, olusturan="deneme",
            an=vt.simdi(), komut_metni="Ah*** Yı****", bicim=True)  # fmt: skip
    assert sorgu("SELECT bicim FROM duyuru WHERE id = ?", duyuru_id)[0]["bicim"] == 0
    for s in sorgu("SELECT * FROM komut WHERE duyuru_id = ?", duyuru_id):
        veri = komut_verisi(s)
        assert veri["metin"] == "Ah*** Yı****" and "bicim" not in veri


def test_plan_duran_kalisla_isler(okul, panel, tahta, saat):
    from datetime import datetime

    form = {"baslik": "Plan", "metin": "*a*", "sure_dk": "5", "kapatilabilir": "1", "kime": "tumu", "zaman": "bir_kez",
            "bir_tarih": "2026-11-16", "bir_saat": "10:00", "kip": "duran", "kalis": "3", "kalis_birim": "saat"}  # fmt: skip
    assert panel.post("/duyurular", data=form).status_code == 303
    plan = sorgu("SELECT * FROM duyuru_plani")[0]
    assert plan["kip"] == "duran" and plan["kalis_sn"] == 3 * 3600 and plan["bicim"] == 1
    # Sunucu 10:30'da açıldı: tam ekran süresi geçmiş, kilit ekranında kalış sürüyor → yayımlanır, komut yazılmaz.
    saat.ilerlet(int(1.5 * 3600))
    with vt.islem() as b:
        yayin, uyandir = duyuru.planlari_isle(b, datetime.fromtimestamp(vt.simdi(), zamanlama.ISTANBUL))
    assert yayin == 1 and uyandir
    d = sorgu("SELECT * FROM duyuru WHERE plan_id = ?", plan["id"])[0]
    assert d["kip"] == "duran" and d["bicim"] == 1
    assert not sorgu("SELECT * FROM komut WHERE tur = 'duyuru' AND duyuru_id = ?", d["id"])
    assert [x["id"] for x in bekle(tahta, okul["yeni"], YENI)["ayar"]["duran_duyurular"]] == [d["id"]]


def test_onizleme_ucu_tek_cozucuyu_kullanir(okul, panel):
    yanit = panel.post("/api/duyuru-bicim", data={"metin": "## A\n- **b**"})
    assert yanit.status_code == 200 and yanit.headers["cache-control"] == "no-store"
    assert yanit.json()["bloklar"] == bicim.coz("## A\n- **b**")
    sayfa = panel.get("/duyurular/yeni").text
    assert 'name="kip"' in sayfa and "data-bicim-cubugu" in sayfa


def test_onizleme_ucu_oturum_ister(panel):
    kur_ve_gir(panel)
    panel.cookies.clear()
    assert panel.post("/api/duyuru-bicim", data={"metin": "x"}).status_code == 401


# ---- ajan servisi ------------------------------------------------------------------------------------------------
@pytest.fixture()
def servis(tmp_path, monkeypatch):
    monkeypatch.setenv("TAHTA_AJAN_DIZIN", str(tmp_path / "ayar"))
    monkeypatch.setenv("TAHTA_AJAN_DURUM", str(tmp_path / "durum"))
    from tahta_ajan import ayar
    from tahta_ajan import servis as servis_mod

    monkeypatch.setattr(servis_mod.sistem, "kapat", lambda: "benzetim")
    monkeypatch.setattr(servis_mod.sistem, "yeniden_baslat", lambda: "benzetim")
    s = servis_mod.Servis()
    s.yapi = ayar.oku()
    s.kok = tmp_path
    return s


def test_servis_duran_listesi_bellekte_ve_suresinde_kalkar(servis, monkeypatch):
    yayin = []
    monkeypatch.setattr(servis, "yayinla", lambda: yayin.append(1))
    servis._yanit_isle({"ayar": {"duran_duyurular": [{"id": 1, "baslik": "B", "metin": "**m**", "kalan_sn": 5}]}})
    assert yayin and servis.gorunum()["duran_duyurular"][0]["metin"] == "**m**"
    sayi = len(yayin)
    servis._yanit_isle({"ayar": {"duran_duyurular": [{"id": 1, "baslik": "B", "metin": "**m**", "kalan_sn": 4}]}})
    assert len(yayin) == sayi  # yalnız kalan süre değişti: yeniden yayın yok
    servis._yanit_isle({"ayar": {}})  # anahtar yok (eski sunucu): dokunulmaz
    assert servis.duran
    # Yalnız bellekte: liste varken kaydedilen durum dosyasına ve ayar dizinine yazılmaz.
    servis._kaydet()
    for dosya in servis.kok.rglob("*"):
        if dosya.is_file():
            assert "**m**" not in dosya.read_text(encoding="utf-8", errors="ignore"), dosya
    servis.duran[0]["bitis"] = time.monotonic() - 1
    assert servis._duran_suresi_denetle() and servis.gorunum()["duran_duyurular"] == []


def test_kilitli_tahtada_duran_duyuru_tam_ekran_acmaz(servis):
    servis.kilitli = True
    sonuc = servis.komut_uygula({"id": 1, "tur": "duyuru", "veri": {"duyuru_id": 5, "metin": "m", "sure_sn": 60,
                                                                  "duran": True, "bicim": True}})  # fmt: skip
    assert sonuc == (True, "Tahta kilitli; duyuru kilit ekranında duruyor.") and servis.duyuru is None
    servis.kilitli = False
    servis.komut_uygula({"id": 2, "tur": "duyuru", "veri": {"duyuru_id": 5, "metin": "**m**", "sure_sn": 60,
                                                          "duran": True, "bicim": True}})  # fmt: skip
    assert servis.duyuru["bicim"] is True and servis.gorunum()["duyuru"]["bicim"] is True


# ---- ekran (saf) ---------------------------------------------------------------------------------------------------
def test_ekran_duyuru_sutunu_gorunumu():
    assert ekran.duran_duyuru_gorunumu({})["gorunur"] is False
    assert ekran.duran_duyuru_gorunumu({"duran_duyurular": "bozuk"})["gorunur"] is False
    durum = {"duran_duyurular": [{"id": 2, "baslik": "", "metin": "==a=="}, {"id": 1, "baslik": "Eski", "metin": "x" * 500}]}
    ilk = ekran.duran_duyuru_gorunumu(durum, None, "#112233")
    assert ilk["baslik"] == "Duyuru" and ilk["sayfa_metni"] == "1 / 2" and ilk["sinif"] == ""
    assert ilk["pango"] == '<span foreground="#112233">a</span>'
    ikinci = ekran.duran_duyuru_gorunumu(durum, 9)
    assert ikinci["sayfa"] == 1 and ikinci["sinif"] == "kucuk" and ikinci["baslik"] == "Eski"
    tek = ekran.duran_duyuru_gorunumu({"duran_duyurular": durum["duran_duyurular"][:1]})
    assert tek["sayfa_metni"] == ""
    # Sınıflar: uzunluk işaretsiz metinden.
    assert ekran.duran_metin_sinifi("**" + "a" * 160 + "**")[0] == ""
    assert ekran.duran_metin_sinifi("a" * 300)[0] == "orta"
