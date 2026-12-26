"""0.29.0 (kural 45): duyuruya görsel ekleme. Uydurma görsellerle.

Görsel duyurunun ekidir: komutta ve durumda yalnız özet listesi gider, baytları tahta kendi anahtarıyla ve yalnız
kendisine giden süren yayın için alır; dosyadaki üst veri saklanmaz."""

from __future__ import annotations

import hashlib
import json
import struct
import threading
import time
import zlib

import pytest
from yardimci import (
    bekle,
    gir,
    ileti,
    komut_verisi,
    kullanici_ekle,
    kur_ve_gir,
    plan_formu,
    sorgu,
    tahta_ekle,
)

from tahta_ajan import ayar as ajan_ayar
from tahta_ajan import baglanti, duran_duyuru, ekran, servis
from tahta_ajan import gorsel as ajan_gorsel
from tahta_sunucu import gorsel, vt

YENI = {"kilitli": False, "yetenekler": ["acil", "duyuru_id", "duyuru_bicim", "duran_duyuru", "duyuru_gorsel"]}
ESKI = {"kilitli": False, "yetenekler": ["acil", "duyuru_id", "duyuru_bicim", "duran_duyuru"]}
GIZLI = b"GPS 41.0 29.0 Uydurma Telefon"


def _parca(tur: bytes, veri: bytes) -> bytes:
    return struct.pack(">I", len(veri)) + tur + veri + struct.pack(">I", zlib.crc32(tur + veri))


def png(en=64, boy=64, renk=0, ek=b"") -> bytes:
    satir = b"\0" + bytes([renk, 0, 0]) * en
    return (b"\x89PNG\r\n\x1a\n" + _parca(b"IHDR", struct.pack(">IIBBBBB", en, boy, 8, 2, 0, 0, 0)) + ek
            + _parca(b"IDAT", zlib.compress(satir * boy)) + _parca(b"IEND", b""))  # fmt: skip


def _bolum(isaret: int, veri: bytes) -> bytes:
    return bytes([0xFF, isaret]) + struct.pack(">H", len(veri) + 2) + veri


def jpeg(en=640, boy=480) -> bytes:
    """Yapısı geçerli (iki taramalı, RST ve 00 kaçışlı) uydurma JPEG; konum bilgisi ve sonuna eklenmiş video taşır."""
    return (b"\xff\xd8" + _bolum(0xE0, b"JFIF\0") + _bolum(0xE1, b"Exif\0\0" + GIZLI) + _bolum(0xFE, GIZLI)
            + _bolum(0xEE, b"Adobe") + _bolum(0xC2, struct.pack(">BHHB", 8, boy, en, 3) + b"\0" * 9)
            + _bolum(0xDA, b"\0" * 6) + b"ab\xff\x00cd\xff\xd0ef" + _bolum(0xC4, b"\0" * 4)
            + _bolum(0xDA, b"\0" * 6) + b"gh\xff\xd9" + GIZLI)  # fmt: skip


# ---- denetim ve üst veri ----------------------------------------------------------------------------------------
def test_ust_veri_ve_ekler_atilir():
    asil = png(ek=_parca(b"tEXt", GIZLI) + _parca(b"eXIf", GIZLI)) + GIZLI
    temiz, tur, en, boy = gorsel.hazirla(asil)
    assert (tur, en, boy) == ("png", 64, 64) and temiz == png()
    temiz, tur, en, boy = gorsel.hazirla(jpeg())
    assert (tur, en, boy) == ("jpeg", 640, 480)
    assert GIZLI not in temiz and b"JFIF" in temiz and b"Adobe" in temiz
    assert temiz.endswith(b"gh\xff\xd9") and b"ab\xff\x00cd\xff\xd0ef" in temiz
    assert gorsel.hazirla(temiz)[0] == temiz


@pytest.mark.parametrize(
    ("veri", "beklenen"),
    [
        (b"%PDF-1.7", "PNG ya da JPEG"),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "PNG ya da JPEG"),
        (png(10, 64), "64–4096"),
        (jpeg(5000, 100), "64–4096"),
        (png()[:-20], "okunamadı"),
        (png().replace(b"IDAT", b"IDAX"), "okunamadı"),
        (jpeg()[:60], "okunamadı"),
        (b"\xff\xd8\xff", "okunamadı"),
        (png() + b"\0" * gorsel.BOYUT_EN_COK, "1 MB"),
    ],
)
def test_gecersiz_gorsel_reddedilir(veri, beklenen):
    with pytest.raises(ValueError, match=beklenen):
        gorsel.hazirla(veri)


def test_sinirlar_sunucu_ajan_ve_istemciyle_ayni():
    for ad in ("EN_COK", "BOYUT_EN_COK", "DONUS_SN", "DONUS_VARSAYILAN"):
        assert getattr(gorsel, ad) == getattr(ajan_gorsel, ad), ad
    assert baglanti.GORSEL_SINIRI == gorsel.BOYUT_EN_COK
    assert ekran.GORSEL_METIN_SINIRI > gorsel.BOYUT_EN_COK * 4 // 3
    assert gorsel.YETENEK in servis.YETENEKLER


# ---- panel ----------------------------------------------------------------------------------------------------------
@pytest.fixture()
def okul(panel, tahta):
    kur_ve_gir(panel)
    return {"yeni": tahta_ekle(panel, tahta, "Yeni", durum=YENI), "eski": tahta_ekle(panel, tahta, "Eski", durum=ESKI)}


def _yukle(panel, veri=None) -> str:
    yanit = panel.post("/api/duyuru-gorsel", files={"gorsel_dosya": ("Ayşe'nin fotoğrafı.png", veri or png())})
    assert yanit.status_code == 200, yanit.text
    return yanit.json()["sha256"]


def _form(gorseller=(), **ek) -> dict:
    return {"baslik": "Afiş", "metin": "", "sure_dk": "5", "kapatilabilir": "1", "kime": "tumu", "zaman": "hemen",
            "gorsel": list(gorseller), "gorsel_sn": "20", **ek}  # fmt: skip


DURAN = {"kip": "duran", "kalis": "1", "kalis_birim": "gun"}


def _komutlar() -> dict:
    return {s["tahta_id"]: komut_verisi(s) for s in sorgu("SELECT * FROM komut WHERE tur = 'duyuru' ORDER BY id")}


def test_yukleme_ucu_oturum_ister_ve_ad_saklamaz(okul, panel, tmp_path):
    sha = _yukle(panel, png(renk=1))
    assert sha == hashlib.sha256(png(renk=1)).hexdigest()
    yanit = panel.get(f"/duyurular/gorsel/{sha}")
    assert yanit.content == png(renk=1) and yanit.headers["content-type"] == "image/png"
    assert "sandbox" in yanit.headers["content-security-policy"]
    assert [y.name for y in (tmp_path / "gorseller").iterdir()] == [sha]
    assert "Ayşe" not in json.dumps([sorgu("SELECT * FROM gorsel"), sorgu("SELECT * FROM kayit")], ensure_ascii=False)
    assert panel.post("/api/duyuru-gorsel", files={"gorsel_dosya": ("a", b"GIF89a")}).status_code == 400
    assert panel.post("/api/duyuru-gorsel", files={"gorsel_dosya": ("a", b"x" * 1_200_000)}).status_code == 413
    assert panel.get("/duyurular/gorsel/" + "0" * 64).status_code == 404
    panel.cookies.clear()
    assert panel.get(f"/duyurular/gorsel/{sha}").status_code == 401
    assert panel.post("/api/duyuru-gorsel", files={"gorsel_dosya": ("a", png())}).status_code == 401


def test_tam_ekran_yayin_komut_ve_tahta_yetkisi(okul, panel, tahta, saat):
    a, b_ = _yukle(panel, png(renk=1)), _yukle(panel, png(renk=2))
    yanit = panel.post("/duyurular", data=_form([b_, a, b_]))
    assert ileti(yanit) == "Duyuru 2 tahtaya gönderildi. 1 tahtanın ajanı eski: orada yalnız yazı görünür."
    yeni, eski = _komutlar()[1], _komutlar()[2]
    assert yeni["gorseller"] == [b_, a] and yeni["gorsel_sn"] == 20
    assert "gorseller" not in eski and eski["baslik"] == "Afiş"
    assert any("2 görsel" in k["ayrinti"] and a not in k["ayrinti"] for k in sorgu("SELECT * FROM kayit"))
    assert 'data-gorsel-sayisi>2 görsel' in panel.get("/duyurular").text

    yol = f"/ajan/gorsel/{a}"
    alinan = tahta.get(yol, headers=okul["yeni"])
    assert alinan.content == png(renk=1) and alinan.headers["x-sha256"] == a
    assert tahta.get(yol).status_code == 401
    baska = _yukle(panel, png(renk=3))  # yayında olmayan görsel tahtaya verilmez
    assert tahta.get(f"/ajan/gorsel/{baska}", headers=okul["yeni"]).status_code == 404
    saat.ilerlet(301)
    assert tahta.get(yol, headers=okul["yeni"]).status_code == 404


def test_hedef_disi_tahta_gorseli_alamaz(okul, panel, tahta):
    a = _yukle(panel)
    panel.post("/duyurular", data=_form([a], kime="secim", hedef_tahta="1"))
    assert tahta.get(f"/ajan/gorsel/{a}", headers=okul["yeni"]).status_code == 200
    assert tahta.get(f"/ajan/gorsel/{a}", headers=okul["eski"]).status_code == 404


def test_duran_yayin_durumu_ve_durdurma(okul, panel, tahta):
    a = _yukle(panel)
    panel.post("/duyurular", data=_form([a], **DURAN))
    oge = bekle(tahta, okul["yeni"], YENI)["ayar"]["duran_duyurular"][0]
    assert oge["gorseller"] == [a] and oge["gorsel_sn"] == 20 and oge["metin"] == ""
    assert duran_duyuru.coz([oge])[0]["gorseller"] == [a]
    eski = bekle(tahta, okul["eski"], ESKI)["ayar"]["duran_duyurular"][0]
    assert "gorseller" not in eski and "gorsel_sn" not in eski
    panel.post(f"/duyurular/yayin/{oge['id']}/durdur")
    assert tahta.get(f"/ajan/gorsel/{a}", headers=okul["yeni"]).status_code == 404
    # Yeniden gönder ve düzenleyip gönder görseli korur.
    assert f'value="{a}"' in panel.get(f"/duyurular/yeni?yayin={oge['id']}").text
    panel.post(f"/duyurular/yayin/{oge['id']}/yeniden")
    assert bekle(tahta, okul["yeni"], YENI)["ayar"]["duran_duyurular"][0]["gorseller"] == [a]


def test_form_kurallari_ve_hatada_gorsel_kaybolmaz(okul, panel):
    a = _yukle(panel)
    for ek, beklenen in (({"baslik": ""}, "başlığı"), ({"gorsel_sn": "7"}, "dönüş süresini"),
                         ({"gorsel": [a, "0" * 64]}, "bulunamadı"), ({"kime": "secim"}, "")):  # fmt: skip
        yanit = panel.post("/duyurular", data={**_form([a]), **ek})
        assert yanit.status_code == 400 and beklenen in ileti(yanit)
        assert f'name="gorsel" value="{a}"' in yanit.text
    assert "boş olamaz" in ileti(panel.post("/duyurular", data=_form([])))
    assert not sorgu("SELECT * FROM duyuru")


def test_js_siz_yukleme_cikarma_ve_sinir(okul, panel):
    a = _yukle(panel, png(renk=1))
    dosyalar = [("gorsel_dosya", (f"{i}.png", png(renk=10 + i))) for i in range(2)]
    panel.post("/duyurular", data={**_form([a]), "gorsel_cikar": a}, files=dosyalar)
    beklenen = [hashlib.sha256(png(renk=10 + i)).hexdigest() for i in range(2)]
    assert _komutlar()[1]["gorseller"] == beklenen
    # Dosya seçilmeden gönderilen boş dosya alanı görsel sayılmaz.
    yanit = panel.post("/duyurular", data=_form([], metin="Yazı"), files=[("gorsel_dosya", ("", b""))])
    assert yanit.status_code == 303 and "gorseller" not in _komutlar()[1]
    cok = [("gorsel_dosya", (f"{i}.png", png(renk=100 + i))) for i in range(11)]
    yanit = panel.post("/duyurular", data=_form([]), files=cok)
    assert yanit.status_code == 400 and "en çok 10" in ileti(yanit) and yanit.text.count('name="gorsel" value=') == 10


def test_plan_gorseli_yayina_kopyaya_ve_kacirilana_tasinir(okul, panel, uygulama, saat):
    from datetime import datetime

    from yardimci import TZ

    a, b_ = _yukle(panel, png(renk=1)), _yukle(panel, png(renk=2))
    zaman = {"zaman": "bir_kez", "bir_tarih": "2026-11-16", "bir_saat": "09:30"}
    panel.post("/duyurular", data=plan_formu(gorsel=[a], gorsel_sn="5", **DURAN, **zaman))
    assert f'value="{a}"' in panel.get("/duyurular/plan/1").text and f'value="{a}"' in panel.get("/duyurular/yeni?kopya=1").text
    panel.post("/duyurular/plan/1", data={**plan_formu(gorsel=[b_, a], gorsel_sn="30", **DURAN, **zaman), "eylem": "kaydet"})
    assert [s["sha256"] for s in sorgu("SELECT * FROM plan_gorsel ORDER BY sira")] == [b_, a]
    # İki gün kapalı kalan sunucu: gösterim kaçırıldı; yeniden gönderilince planın aynısı (duran, görselli) çıkar.
    saat.ilerlet(3 * 86400)
    uygulama.state.duyuru_zamanlayici(datetime.fromtimestamp(saat.t, TZ))
    gir(panel, "yonetici")  # oturum bu sürede doldu
    kacan = sorgu("SELECT * FROM duyuru")[0]
    assert kacan["durum"] == "kacirildi" and kacan["kip"] == "duran" and kacan["gorsel_sn"] == 30
    panel.post(f"/duyurular/yayin/{kacan['id']}/yeniden")
    assert _komutlar()[1]["gorseller"] == [b_, a] and _komutlar()[1]["duran"] is True


def test_plan_zamaninda_gorselle_yayimlanir(okul, panel, uygulama, saat):
    from datetime import datetime

    from yardimci import TZ

    a = _yukle(panel)
    panel.post("/duyurular", data=plan_formu(gorsel=[a], zaman="bir_kez", bir_tarih="2026-11-16", bir_saat="09:30"))
    saat.ilerlet(1800)
    uygulama.state.duyuru_zamanlayici(datetime.fromtimestamp(saat.t, TZ))
    assert _komutlar()[1]["gorseller"] == [a]


def test_idareci_yukler_ve_silinmis_gorselle_duyuru_yaziyla_cikar(okul, panel, tmp_path):
    kullanici_ekle(panel, "idareci1")
    gir(panel, "idareci1")
    a = _yukle(panel)
    panel.post("/duyurular", data=_form([a], **DURAN))
    panel.post("/duyurular/yayin/1/durdur")
    (tmp_path / "gorseller" / a).unlink()  # yedekten dönülmüş kurulum: satır var, dosya yok
    assert panel.post("/duyurular/yayin/1/yeniden").status_code == 303
    assert "gorseller" not in _komutlar()[1]
    assert 'name="gorsel" value=' not in panel.get("/duyurular/yeni?yayin=1").text


def test_temizlik(okul, panel, uygulama, saat, tmp_path):
    yayin, plan, sahipsiz = (_yukle(panel, png(renk=i)) for i in (1, 2, 3))
    panel.post("/duyurular", data=_form([yayin]))
    panel.post("/duyurular", data=plan_formu(gorsel=[plan], zaman="tekrarli", siklik="gunluk", tekrar_saat="10:00",
                                              baslangic="2026-11-16", bitis="2027-06-01"))  # fmt: skip
    (tmp_path / "gorseller" / "yarim.yeni").write_bytes(b"x")

    def temizle() -> set:
        with vt.islem() as b:
            gorsel.temizlik(b, saat.t)
        kalan = {s["sha256"] for s in sorgu("SELECT sha256 FROM gorsel")}
        assert {y.name for y in (tmp_path / "gorseller").iterdir()} == kalan
        return kalan

    assert temizle() == {yayin, plan, sahipsiz}
    saat.ilerlet(86401)
    assert temizle() == {yayin, plan}
    saat.ilerlet(29 * 86400)
    assert temizle() == {yayin, plan}
    saat.ilerlet(86400)
    assert temizle() == {plan}
    gir(panel, "yonetici")  # oturum bu sürede doldu
    panel.post("/duyurular/plan/1", data={"eylem": "sil"})
    assert temizle() == set()
    assert sorgu("SELECT COUNT(*) AS n FROM duyuru_gorsel")[0]["n"] == 1  # geçmişteki "1 görsel" bilgisi kalır
    assert "gorsel_temizligi" in dict(uygulama.state.zamanlayicilar)


# ---- ajan: indirme ve depo --------------------------------------------------------------------------------------------
class SahteIstemci:
    def __init__(self, gorseller: dict):
        self.gorseller, self.istenen = gorseller, []

    def istek(self, yontem, yol, *a, **kw):
        self.istenen.append(yol.rsplit("/", 1)[1])
        veri = self.gorseller.get(self.istenen[-1])
        return (200, veri, {}) if veri else (404, b"{}", {})


GORSEL = {hashlib.sha256(v).hexdigest(): v for v in (png(renk=i) for i in range(3))}
A, B, C = GORSEL


@pytest.fixture()
def ajan(tmp_path, monkeypatch):
    monkeypatch.setenv("TAHTA_AJAN_DIZIN", str(tmp_path / "etc"))
    monkeypatch.setenv("TAHTA_AJAN_DURUM", str(tmp_path / "var"))
    monkeypatch.setenv("TAHTA_AJAN_BENZETIM", "1")
    ajan_ayar.yaz({"sunucu": "https://10.0.0.1:8788", "parmak_izi": "ab" * 32, "tahta_id": 1, "anahtar": "k"})

    def yeni(gorseller=GORSEL):
        s = servis.Servis()
        s.yapi = ajan_ayar.oku()
        s.istemci = SahteIstemci(gorseller)
        s.cevrimdisi = lambda: False
        s.bildir = lambda: None
        return s

    return yeni


def _duran(*gorseller, kimlik=5, metin=""):
    return {"duran_duyurular": [{"id": kimlik, "baslik": "Afiş", "metin": metin, "kalan_sn": 3600,
                                 "gorseller": list(gorseller), "gorsel_sn": 5}]}  # fmt: skip


def _indir(s):
    s._gorsel_denetle()
    if s._gorsel_is:
        s._gorsel_is.join(10)


def test_ajan_indirir_ekrana_yalniz_inenleri_bildirir(ajan):
    s = ajan({A: GORSEL[A], B: b"bozuk"})
    s._yanit_isle({"ayar": _duran(A, B)})
    oge = s.gorunum()["duran_duyurular"][0]
    assert oge.pop("kalan") > 3590
    assert oge == {
        "id": 5, "baslik": "Afiş", "metin": "", "gorselli": True, "gorseller": [], "gorsel_sn": 5}  # fmt: skip
    _indir(s)
    assert s.gorunum()["duran_duyurular"][0]["gorseller"] == [A]
    assert ajan_gorsel.mevcut() == {A}
    _indir(s)
    assert s.istemci.istenen == [A, B]  # bozuk gelen hemen yeniden istenmez
    s._gorsel_hatali[B] = 0
    s.istemci.gorseller = GORSEL
    _indir(s)
    assert s.gorunum()["duran_duyurular"][0]["gorseller"] == [A, B]
    # Öğe değişmediyse yeniden yayın yok; görsel listesi değişince var.
    assert s._duran_isle(_duran(A, B)["duran_duyurular"]) is False
    assert s._duran_isle(_duran(B)["duran_duyurular"]) is True


def test_ajan_listeden_duseni_siler_ve_yeniden_acilista_indirmez(ajan):
    s = ajan()
    s._yanit_isle({"ayar": _duran(A, B)})
    _indir(s)
    s2 = ajan()  # servis yeniden başladı: sunucu yanıtı gelmeden depo boşaltılmaz
    s2._gorsel_denetle()
    assert ajan_gorsel.mevcut() == {A, B}
    s2._yanit_isle({"ayar": _duran(B)})
    _indir(s2)
    assert ajan_gorsel.mevcut() == {B} and s2.istemci.istenen == []
    s2._yanit_isle({"ayar": {"duran_duyurular": []}})
    _indir(s2)
    assert ajan_gorsel.mevcut() == set()


def test_ajan_tam_ekran_komutu_ve_sifirsiz_iz(ajan, tmp_path):
    s = ajan()
    s.komut_uygula({"tur": "duyuru", "veri": {"duyuru_id": 3, "baslik": "Afiş", "metin": "", "sure_sn": 60, "gorseller": [C, "x", C], "gorsel_sn": 99}})
    _indir(s)
    d = s.gorunum()["duyuru"]
    assert d["gorseller"] == [C] and d["gorsel_sn"] == 10 and d["id"] == 3
    assert C not in json.dumps(s.durum_ozeti({}))  # sunucuya giden durumda iz yok
    durum = tmp_path / "var" / "durum.json"
    s._kaydet()
    assert C not in durum.read_text(encoding="utf-8")
    s.komut_uygula({"tur": "duyuru", "veri": {"duyuru_id": 4, "baslik": "", "metin": "Yazı", "sure_sn": 60}})
    assert "gorselli" not in s.gorunum()["duyuru"]  # görselsiz duyuruda eski biçim


def test_ekrana_yalniz_suren_duyurunun_gorseli_gider_ve_bozulan_yeniden_iner(ajan):
    s = ajan()
    s._yanit_isle({"ayar": _duran(A)})
    _indir(s)
    ajan_gorsel.yaz(B, GORSEL[B])
    gelen = []
    s.ekranlar[1] = {"gonder": gelen.append, "bilgi": {}, "uid": None, "komut": False}
    s.ekranlar[2] = {"gonder": gelen.append, "bilgi": {"arayuz": "komut"}, "uid": None, "komut": True}
    s.ekran_mesaji(2, {"tur": "gorsel_iste", "sha256": A})  # komut istemcisine gitmez
    s.ekran_mesaji(1, {"tur": "gorsel_iste", "sha256": "../durum.json"})
    assert gelen == []
    s.ekran_mesaji(1, {"tur": "gorsel_iste", "sha256": B})
    s.ekran_mesaji(1, {"tur": "gorsel_iste", "sha256": A})
    assert gelen[0]["veri"] is None and gelen[1]["veri"]
    (ajan_gorsel.dizin() / A).write_bytes(b"bozuldu")
    s.ekran_mesaji(1, {"tur": "gorsel_iste", "sha256": A})
    assert gelen[2]["veri"] is None and s.gorunum()["duran_duyurular"][0]["gorseller"] == []
    _indir(s)
    assert ajan_gorsel.oku(A) == GORSEL[A]


def test_indirme_bekciyi_bekletmez_ve_tek_is_calisir(ajan):
    s = ajan()
    birak = threading.Event()
    asil = s.istemci.istek
    s.istemci.istek = lambda *a, **kw: (birak.wait(10), asil(*a, **kw))[1]
    s._yanit_isle({"ayar": _duran(A)})
    bas = time.monotonic()
    s._gorsel_denetle()
    is_ = s._gorsel_is
    s._gorsel_denetle()
    assert time.monotonic() - bas < 2 and s._gorsel_is is is_
    birak.set()
    is_.join(10)
    assert s.gorsel_hazir == {A}


def test_disk_payi_dolunca_saklanmaz(ajan, monkeypatch):
    monkeypatch.setattr(ajan_gorsel, "TOPLAM_EN_COK", len(GORSEL[A]) + 10)
    s = ajan()
    s._yanit_isle({"ayar": _duran(A, B)})
    _indir(s)
    assert ajan_gorsel.mevcut() == {A}


# ---- ekran: saf işlevler ------------------------------------------------------------------------------------------------
def test_slaytlar_ve_sira():
    d = {"metin": "yazı", "gorseller": [A, B, C]}
    assert ajan_gorsel.slaytlar(d) == [None, A, B, C]
    assert ajan_gorsel.slaytlar(dict(d, metin=" "), {B}) == [A, C]
    assert ajan_gorsel.slaytlar(dict(d, gorseller=[])) == [] and ajan_gorsel.slaytlar(None) == []
    s = ajan_gorsel.Sira()
    s.ayarla(1, 100.0)
    assert not s.ilerlet(3, 10, 109) and s.ilerlet(3, 10, 110) and s.sira == 1
    s.ayarla(1, 111.0)  # aynı duyuru: yerini korur
    assert s.sira == 1
    s.gec(1, 3, 112.0)
    s.gec(1, 3, 113.0)
    assert s.sira == 0 and not s.ilerlet(3, 10, 122)
    s.gec(-1, 3, 123.0)
    assert s.sira == 2 and s.simdiki(1) == 0  # liste kısaldı
    s.ayarla(2, 130.0)
    assert s.sira == 0 and not s.ilerlet(1, 5, 999)


def test_gorsel_olcusu():
    assert ekran.gorsel_olcusu(1920, 1080, 960, 960) == (960, 540)
    assert ekran.gorsel_olcusu(1080, 1920, 900, 500) == (281, 500)
    assert ekran.gorsel_olcusu(4096, 64, 100, 100) == (100, 1)
    assert ekran.gorsel_olcusu(64, 64, 900, 500) == (64, 64)
    assert ekran.gorsel_olcusu(64, 64, 900, 500, 3.0) == (192, 192)


def test_metinsiz_gorselli_duyuru_kartta_kalir():
    g = ekran.duran_duyuru_gorunumu({"duran_duyurular": [{"id": 1, "baslik": "Afiş", "metin": "", "gorselli": True}]})
    assert g["gorunur"] and g["baslik"] == "Afiş" and g["oge"]["id"] == 1
    assert not ekran.duran_duyuru_gorunumu({"duran_duyurular": [{"id": 1, "metin": ""}]})["gorunur"]
