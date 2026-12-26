"""0.29.0 (kural 46): duyuruya video ekleme. Uydurma (oynatılamayan ama yapısı geçerli) MP4 dosyalarıyla.

Video duyurunun ekidir; kilitli tahtada oynatılmaz; tahta videoyu önceden indirir ve sonucu sunucuya bildirir."""

from __future__ import annotations

import hashlib
import io
import json
import os
import struct
import time
from datetime import datetime
from types import SimpleNamespace

import pytest
from yardimci import TZ, gir, ileti, kur_ve_gir, plan_formu, sorgu, tahta_ekle

from tahta_ajan import ayar as ajan_ayar
from tahta_ajan import baglanti, ekran, servis, sistem, tani, yuzer
from tahta_ajan import video as ajan_video
from tahta_sunucu import dugme, video, vt

ORTAK = ["acil", "duyuru_id", "duyuru_bicim", "duran_duyuru", "duyuru_gorsel"]
YENI = {"kilitli": False, "yetenekler": [*ORTAK, "duyuru_video"], "video_oynatici": "vlc"}
LISTELI = {**YENI, "yetenekler": [*YENI["yetenekler"], "video_liste"]}
GIZLI = b"+41.0082+028.9784/ Uydurma Telefon"


def kutu(tur: bytes, *icerik: bytes) -> bytes:
    veri = b"".join(icerik)
    return struct.pack(">I4s", len(veri) + 8, tur) + veri


def _iz(tur: bytes, kodek: bytes, en: int, boy: int) -> bytes:
    hdlr = kutu(b"hdlr", b"\0" * 8, tur, b"\0" * 12, b"Uydurma\0")
    giris = kutu(kodek, b"\0" * 24, struct.pack(">HH", en, boy), b"\0" * 50)
    stbl = kutu(b"stbl", kutu(b"stsd", b"\0" * 4, struct.pack(">I", 1), giris))
    return kutu(b"trak", kutu(b"tkhd", b"\0" * 84), kutu(b"mdia", hdlr, kutu(b"minf", stbl)), kutu(b"udta", GIZLI))


def mp4(sure=12.0, kodek=b"avc1", en=1280, boy=720, renk=0, izler=None, son=b"") -> bytes:
    mvhd = kutu(b"mvhd", b"\0" * 12, struct.pack(">II", 1000, int(sure * 1000)), b"\0" * 80)
    izler = izler if izler is not None else [_iz(b"vide", kodek, en, boy), _iz(b"soun", b"mp4a", 0, 0), _iz(b"meta", b"mebx", 0, 0)]
    moov = kutu(b"moov", mvhd, *izler, kutu(b"udta", kutu(b"\xa9xyz", GIZLI)), kutu(b"meta", GIZLI))
    return kutu(b"ftyp", b"isom\0\0\2\0") + moov + kutu(b"uuid", GIZLI) + kutu(b"mdat", bytes([renk]) * 3000) + son


def _hazirla(tmp_path, veri: bytes):
    yol = tmp_path / "d.mp4"
    yol.write_bytes(veri)
    return video.hazirla(yol), yol.read_bytes()


# ---- MP4 denetimi --------------------------------------------------------------------------------------------------
def test_gecerli_video_ve_ust_veri_yerinde_silinir(tmp_path):
    asil = mp4(sure=12.3)
    bilgi, temiz = _hazirla(tmp_path, asil)
    assert bilgi == {"sure_sn": 13, "en": 1280, "boy": 720, "boyut": len(asil)}
    assert GIZLI not in temiz and b"mebx" not in temiz  # konum izi de gider
    assert len(temiz) == len(asil) and temiz.index(b"mdat") == asil.index(b"mdat")  # görüntü verisi kaymaz
    assert b"avc1" in temiz and b"mp4a" in temiz
    assert _hazirla(tmp_path, temiz)[1] == temiz


def test_64_bitlik_kutu_ve_mvhd(tmp_path):
    veri = b"x" * 100
    buyuk = struct.pack(">I4sQ", 1, b"mdat", len(veri) + 16) + veri
    mvhd = kutu(b"mvhd", b"\1\0\0\0", b"\0" * 16, struct.pack(">IQ", 600, 6000), b"\0" * 80)
    dosya = kutu(b"ftyp", b"isom") + buyuk + kutu(b"moov", mvhd, _iz(b"vide", b"avc1", 640, 360))
    assert _hazirla(tmp_path, dosya)[0]["sure_sn"] == 10


@pytest.mark.parametrize(
    ("veri", "beklenen"),
    [
        (b"", "MP4 olmalı"),
        (b"\x1aE\xdf\xa3 webm", "MP4 olmalı"),
        (mp4(kodek=b"hvc1"), "H.264 değil"),
        (mp4(en=3840, boy=2160), "1920x1080"),
        (mp4(sure=video.SURE_EN_COK + 1), "20 dakika"),
        (mp4(sure=0), "okunamadı"),  # parçalı (akış) dosyası
        (mp4(izler=[_iz(b"soun", b"mp4a", 0, 0)]), "okunamadı"),
        (mp4()[:-100], "okunamadı"),
        (mp4(son=b"\0\0"), "okunamadı"),
        (kutu(b"ftyp", b"isom") + kutu(b"mdat", b"x"), "okunamadı"),
        (kutu(b"ftyp", b"isom") + kutu(b"moov", b"\0" * 40) + kutu(b"mdat", b"x"), "okunamadı"),
    ],
)
def test_gecersiz_video_reddedilir(tmp_path, veri, beklenen):
    with pytest.raises(ValueError, match=beklenen):
        _hazirla(tmp_path, veri)


def test_her_yerden_kesilen_ya_da_bozulan_dosya_yalniz_valueerror_verir(tmp_path):
    asil = mp4()
    bas = asil.index(b"mdat")
    for i in range(0, bas, 7):
        for veri in (asil[:i], asil[:i] + b"\xff\xff\xff" + asil[i + 3 :], asil[:i] + b"\0\0\0" + asil[i + 3 :]):
            try:
                _hazirla(tmp_path, veri)
            except ValueError:
                pass


def test_sinirlar_sunucu_ve_ajanda_ayni():
    assert (video.BOYUT_EN_COK, video.SURE_EN_COK) == (ajan_video.BOYUT_EN_COK, ajan_video.SURE_EN_COK)
    assert {video.YETENEK, video.LISTE_YETENEGI} <= set(servis.YETENEKLER)
    assert video.LISTE_EN_COK == ajan_video.SECILEN_EN_COK
    assert set(video._METINDEN) == set(ajan_video.SONUC.values())  # panel her sonucu tanır
    assert ajan_video.BASARISIZ | ajan_video.EKRAN_KODLARI <= set(ajan_video.SONUC)


# ---- panel ----------------------------------------------------------------------------------------------------------
@pytest.fixture()
def okul(panel, tahta):
    kur_ve_gir(panel)
    return {
        "yeni": tahta_ekle(panel, tahta, "Yeni", durum=YENI),
        "eski": tahta_ekle(panel, tahta, "Eski", durum={"kilitli": False, "yetenekler": ORTAK}),
    }


def _yukle(panel, veri=None) -> str:
    yanit = panel.post("/api/duyuru-video", content=veri or mp4())
    assert yanit.status_code == 200, yanit.text
    return yanit.json()["sha256"]


def _form(sha, **alanlar):
    return plan_formu(**{"zaman": "hemen", "baslik": "Tanıtım", "metin": "", "video": sha, **alanlar})


def _komutlar() -> dict:
    return {s["tahta_id"]: json.loads(s["veri_json"]) for s in sorgu("SELECT * FROM komut WHERE tur = 'duyuru' ORDER BY id")}


def _bekle(tahta, t, durum=YENI, sonuclar=(), bekle=0):
    return tahta.post("/ajan/bekle", json={"durum": durum, "sonuclar": list(sonuclar), "bekle": bekle}, headers=t).json()


def test_yukleme_ucu(okul, panel, tahta, tmp_path, monkeypatch):
    yanit = panel.post("/api/duyuru-video", content=mp4()).json()
    assert yanit["sure"] == "0:12" and set(yanit) == {"sha256", "sure_sn", "boyut", "sure"}
    assert _yukle(panel) == yanit["sha256"]  # aynı dosya ikinci kez: tek kopya
    assert [y.name for y in (tmp_path / "videolar").iterdir()] == [yanit["sha256"]]
    assert panel.post("/api/duyuru-video", content=mp4(kodek=b"hvc1")).json()["hata"] == video.ILETI_KODEK
    assert len(list((tmp_path / "videolar").iterdir())) == 1  # reddedilenin geçici dosyası kalmaz
    with monkeypatch.context() as m:
        m.setattr(video, "BOYUT_EN_COK", 1000)
        assert panel.post("/api/duyuru-video", content=mp4()).status_code == 413
    monkeypatch.setattr(video, "TOPLAM_EN_COK", 10)
    assert panel.post("/api/duyuru-video", content=mp4(renk=1)).status_code == 507
    goster = panel.get(f"/duyurular/video/{yanit['sha256']}", headers={"Range": "bytes=0-7"})
    assert goster.status_code == 206 and len(goster.content) == 8
    assert panel.get("/duyurular/video/..%2ftahta-kontrol.db").status_code == 404
    panel.cookies.clear()
    assert panel.post("/api/duyuru-video", content=mp4()).status_code == 401
    assert panel.get(f"/duyurular/video/{yanit['sha256']}").status_code == 401
    assert "ideo" not in " ".join(f"{s['islem']} {s['ayrinti']}" for s in sorgu("SELECT * FROM kayit"))


def test_yayin_komut_dagitim_listesi_ve_yetki(okul, panel, tahta, saat):
    sha = _yukle(panel)
    y = panel.post("/duyurular", data=_form(sha, sure_dk="10"))
    metin = ileti(y)
    assert "1 tahtanın ajanı eski" in metin
    yeni, eski = _komutlar()[1], _komutlar()[2]
    boyut = len(mp4())
    assert yeni["video"] == {"sha256": sha, "boyut": boyut, "sure_sn": 12} and "video" not in eski
    yayin = sorgu("SELECT * FROM duyuru")[0]
    # Pencere 10 dk; yayın, son anda başlayan videonun bitişine kadar sürer (panelden durdurulabilsin).
    assert yayin["sure_sn"] == 600 and yayin["bitis"] == saat.t + 600 + 12 + video.YAYIN_PAYI_SN
    ayar = _bekle(tahta, okul["yeni"])["ayar"]
    assert ayar["videolar"] == [{"sha256": sha, "boyut": boyut}]
    assert "videolar" not in _bekle(tahta, okul["eski"], {"yetenekler": ORTAK})["ayar"]
    b = okul["yeni"]
    tam = tahta.get(f"/ajan/video/{sha}", headers=b)
    assert tam.status_code == 200 and hashlib.sha256(tam.content).hexdigest() == sha
    kalan = tahta.get(f"/ajan/video/{sha}", headers={**b, "Range": "bytes=1000-"})
    assert kalan.status_code == 206 and kalan.content == tam.content[1000:]
    assert kalan.headers["content-range"].startswith("bytes 1000-")
    assert tahta.get(f"/ajan/video/{sha}").status_code == 401
    assert tahta.get(f"/ajan/video/{'0' * 64}", headers=b).status_code == 404
    panel.post(f"/duyurular/yayin/{yayin['id']}/durdur")
    assert _bekle(tahta, okul["yeni"])["ayar"]["videolar"] == []
    assert tahta.get(f"/ajan/video/{sha}", headers=b).status_code == 404


def test_hedef_disi_tahta_videoyu_alamaz(okul, panel, tahta):
    sha = _yukle(panel)
    panel.post("/duyurular", data=_form(sha, kime="secim", hedef_tahta=[str(2)]))
    assert tahta.get(f"/ajan/video/{sha}", headers=okul["yeni"]).status_code == 404


def test_form_kurallari(okul, panel):
    sha = _yukle(panel)
    for alanlar, beklenen in (
        ({"baslik": ""}, "başlığı"),
        ({"kip": "duran", "kalis": "7", "kalis_birim": "gun"}, "Video kilit ekranında oynatılmaz"),
        ({"video": "f" * 64}, "Video sunucuda bulunamadı"),
    ):
        y = panel.post("/duyurular", data=_form(sha, **alanlar))
        assert y.status_code == 400 and beklenen in y.text, alanlar
        if "video" not in alanlar:
            assert f'name="video" value="{sha}"' in y.text  # hata çiziminde video kaybolmaz
    from test_duyuru_gorsel import png

    g = panel.post("/api/duyuru-gorsel", files={"gorsel_dosya": ("a.png", png())}).json()["sha256"]
    y = panel.post("/duyurular", data=_form(sha, gorsel=[g]))
    assert y.status_code == 400 and "ikisi birden olmaz" in y.text
    assert sorgu("SELECT * FROM duyuru") == []
    # JS'siz çıkarma kutusu.
    panel.post("/duyurular", data=_form(sha, metin="Yazı", video_cikar="1"))
    assert "video" not in _komutlar()[1]


def test_plan_onceden_dagitilir_yayimlanir_ve_kacan_yeniden_gonderilir(okul, panel, tahta, uygulama, saat):
    a, c = _yukle(panel), _yukle(panel, mp4(renk=1))
    zaman = {"zaman": "bir_kez", "bir_tarih": "2026-11-18", "bir_saat": "09:30"}
    panel.post("/duyurular", data=_form(a, **zaman))
    assert f'name="video" value="{a}"' in panel.get("/duyurular/plan/1").text
    assert f'name="video" value="{a}"' in panel.get("/duyurular/yeni?kopya=1").text
    panel.post("/duyurular/plan/1", data={**_form(c, **zaman), "eylem": "kaydet"})
    assert _bekle(tahta, okul["yeni"])["ayar"]["videolar"] == []  # gösterime bir günden çok var
    saat.ilerlet(86400 + 7200)
    assert [v["sha256"] for v in _bekle(tahta, okul["yeni"])["ayar"]["videolar"]] == [c]
    saat.ilerlet(5 * 86400)
    uygulama.state.duyuru_zamanlayici(datetime.fromtimestamp(saat.t, TZ))
    gir(panel, "yonetici")
    kacan = sorgu("SELECT * FROM duyuru")[0]
    assert kacan["durum"] == "kacirildi" and kacan["video"] == c
    panel.post(f"/duyurular/yayin/{kacan['id']}/yeniden")
    assert _komutlar()[1]["video"]["sha256"] == c


def test_plan_zamaninda_videoyla_yayimlanir(okul, panel, uygulama, saat):
    sha = _yukle(panel)
    panel.post("/duyurular", data=_form(sha, zaman="bir_kez", bir_tarih="2026-11-16", bir_saat="09:30"))
    saat.ilerlet(1800)
    uygulama.state.duyuru_zamanlayici(datetime.fromtimestamp(saat.t, TZ))
    assert _komutlar()[1]["video"]["sha256"] == sha


def test_sonuclar_ve_kilitli_oynaticisiz_uyarisi(okul, panel, tahta, saat):
    kilitli = tahta_ekle(panel, tahta, "Kilitli", durum={**YENI, "kilitli": True})
    tahta_ekle(panel, tahta, "Oynatıcısız", durum={**YENI, "video_oynatici": ""})
    metin = ileti(panel.post("/duyurular", data=_form(_yukle(panel))))
    assert "1 tahtada video oynatıcı" in metin and "1 tahta kilitli" in metin
    for t, kod in ((okul["yeni"], "oynatildi"), (kilitli, "kilitli"), (okul["eski"], None)):
        k = [x for x in _bekle(tahta, t)["komutlar"] if x["tur"] == "duyuru"][0]
        if kod:
            _bekle(tahta, t, sonuclar=[{"komut_id": k["id"], "basarili": True, "cikti": ajan_video.SONUC[kod]}])
        else:
            _bekle(tahta, t, sonuclar=[{"komut_id": k["id"], "basarili": True, "cikti": "Duyuru gösterildi."}])
    sayfa = panel.get("/duyurular").text
    assert "Video: 1 oynatıldı · 1 tahta kilitliydi · 1 yalnız yazı · 1 bekliyor" in sayfa


def test_temizlik(okul, panel, uygulama, saat, tmp_path):
    yayin, plan, _sahipsiz = (_yukle(panel, mp4(renk=i)) for i in (1, 2, 3))
    panel.post("/duyurular", data=_form(yayin))
    panel.post("/duyurular", data=_form(plan, zaman="tekrarli", siklik="gunluk", tekrar_saat="10:00",
                                        baslangic="2026-11-16", bitis="2027-06-01"))  # fmt: skip
    (tmp_path / "videolar" / "suren.yeni").write_bytes(b"x")

    def temizle(an) -> set:
        with vt.islem() as b:
            video.temizlik(b, an)
        return {y.name for y in (tmp_path / "videolar").iterdir()}

    dosya_an = int((tmp_path / "videolar" / "suren.yeni").stat().st_mtime)
    assert len(temizle(min(saat.t, dosya_an))) == 4  # süren yükleme dosyasına dokunulmaz
    assert temizle(saat.t + 86400 * 2) - {"suren.yeni"} == {yayin, plan}
    assert temizle(saat.t + 86400 * 32) - {"suren.yeni"} == {plan}
    assert "suren.yeni" not in temizle(dosya_an + 86400 * 2)


# ---- ajan ------------------------------------------------------------------------------------------------------------
V = mp4()
SHA = hashlib.sha256(V).hexdigest()


class SahteIstemci:
    """`kes`: bir çağrıda en çok bu kadar bayt yazar, sonra bağlantı kopar."""

    def __init__(self, veri=V, kes=None):
        self.veri, self.kes, self.baslar = veri, kes, []

    def indir(self, yol, dosya, boyut, devam=lambda: True, zaman_asimi=30):
        bas = dosya.tell()
        self.baslar.append(bas)
        parca = self.veri[bas : bas + self.kes] if self.kes else self.veri[bas:]
        dosya.write(parca)
        if bas + len(parca) < len(self.veri):
            raise baglanti.BaglantiHatasi("koptu")
        return 206 if bas else 200


@pytest.fixture()
def ajan(tmp_path, monkeypatch):
    monkeypatch.setenv("TAHTA_AJAN_DIZIN", str(tmp_path / "etc"))
    monkeypatch.setenv("TAHTA_AJAN_DURUM", str(tmp_path / "var"))
    monkeypatch.setenv("TAHTA_AJAN_BENZETIM", "1")
    monkeypatch.setattr(sistem, "etkin_oturum_uid", lambda: None)
    monkeypatch.setattr(ajan_video, "BOS_YER", 0)
    ajan_ayar.yaz({"sunucu": "https://10.0.0.1:8788", "parmak_izi": "ab" * 32, "tahta_id": 1, "anahtar": "k"})
    s = servis.Servis()
    s.yapi = ajan_ayar.oku()
    s.istemci = SahteIstemci()
    s.cevrimdisi = lambda: False
    s.bildir = lambda: None
    s.kilitli = False
    s.ekranlar[1] = {"gonder": lambda m: None, "bilgi": {"arayuz": "gtk"}, "uid": None, "komut": False}
    return s


def _komut(metin="", **ek):
    return {"id": 77, "tur": "duyuru", "veri": {
        "duyuru_id": 5, "baslik": "Tanıtım", "metin": metin, "sure_sn": 600, "kapatilabilir": True,
        "video": {"sha256": SHA, "boyut": len(V), "sure_sn": 12}, **ek}}  # fmt: skip


def _tur(s):
    s._video_denetle()
    if s._video_is:
        s._video_is.join(10)


def _sonuc(s):
    return [(x["komut_id"], x["basarili"], x["cikti"]) for x in s.sonuclar]


def _oynat(s, **ek):
    assert s.komut_uygula(_komut(**ek)) is None  # sonuç ertelenir
    assert s.gorunum()["duyuru"] is None  # inene kadar ekranda bir şey yok
    _tur(s)
    assert s._video_denetle() is True
    return s.gorunum()["duyuru"]


def test_ajan_indirir_oynatir_sonucu_bildirir(ajan, tmp_path):
    d = _oynat(ajan)
    assert d["video"] == {"yol": str(ajan_video.yol(SHA)), "sure_sn": 12, "uid": None}
    assert ajan_video.yol(SHA).read_bytes() == V
    assert ajan.duyuru["bitis"] == pytest.approx(time.time() + 12 + ajan_video.BITIS_PAYI_SN, abs=2)
    ajan.ekran_mesaji(1, {"tur": "video_sonuc", "id": 99, "kod": "oynatildi"})  # başka duyurunun sonucu
    ajan.ekran_mesaji(1, {"tur": "video_sonuc", "id": 5, "kod": "kilitli"})  # ekranın bildiremeyeceği kod
    assert ajan.duyuru is not None
    ajan._kaydet()
    assert SHA not in json.dumps(ajan.durum_ozeti({})) and SHA not in (tmp_path / "var" / "durum.json").read_text("utf-8")
    ajan.ekran_mesaji(1, {"tur": "video_sonuc", "id": 5, "kod": "oynatildi"})
    assert ajan.duyuru is None and _sonuc(ajan) == [(77, True, ajan_video.SONUC["oynatildi"])]


def test_kesilen_indirme_kaldigi_yerden_surer_bozuk_dosya_bastan_iner(ajan):
    ajan.istemci = SahteIstemci(kes=1500)
    ajan._yanit_isle({"ayar": {"videolar": [{"sha256": SHA, "boyut": len(V)}, {"sha256": "x"}, 3]}})
    for _ in range(3):
        _tur(ajan)
        ajan._video_hatali.clear()
    assert ajan.istemci.baslar == [0, 1500, 3000] and ajan.video_hazir == {SHA}
    # Listeden düşen silinir.
    ajan._yanit_isle({"ayar": {"videolar": []}})
    _tur(ajan)
    assert ajan_video.mevcut() == set() and ajan.video_hazir == set()
    ajan.istemci = SahteIstemci(b"y" * len(V))
    ajan._yanit_isle({"ayar": {"videolar": [{"sha256": SHA, "boyut": len(V)}]}})
    _tur(ajan)
    assert ajan.video_hazir == set() and list(ajan_video.dizin().iterdir()) == []
    _tur(ajan)
    assert ajan.istemci.baslar == [0]  # hemen yeniden denenmez
    ajan._video_hatali.clear()
    ajan.istemci = SahteIstemci()
    _tur(ajan)
    assert ajan.video_hazir == {SHA}


def test_yer_yoksa_indirilmez(ajan, monkeypatch):
    monkeypatch.setattr(ajan_video, "BOS_YER", 1 << 60)
    ajan.komut_uygula(_komut())
    _tur(ajan)
    assert ajan.istemci.baslar == [] and ajan.video_hazir == set()


def test_kilitli_tahtada_oynatilmaz(ajan):
    ajan.kilitli = True
    assert ajan.komut_uygula(_komut()) == (True, ajan_video.SONUC["kilitli"])
    ajan.kilitli = False
    _oynat(ajan)
    ajan.kilitli = True
    assert ajan.gorunum()["duyuru"] is None  # bekçi gelmeden de ekrandan kalkar
    ajan._video_denetle()
    assert ajan.duyuru is None and _sonuc(ajan) == [(77, True, ajan_video.SONUC["kesildi"])]


def test_uygun_olmayan_ekranda_bekler_sure_dolunca_bildirir(ajan):
    ajan.ekranlar.clear()
    ajan.komut_uygula(_komut())
    _tur(ajan)
    assert ajan._video_denetle() is False and ajan.duyuru["video_durum"] == "bekliyor"
    ajan.duyuru["bitis"] = ajan.duyuru["pencere"] = time.time() - 1
    ajan._video_denetle()
    assert ajan.duyuru is None and _sonuc(ajan) == [(77, False, ajan_video.SONUC["uygun_degil"])]
    ajan.sonuclar.clear()
    ajan.video_hazir.clear()
    ajan.komut_uygula(_komut())
    ajan.duyuru["bitis"] = time.time() - 1
    assert ajan.gorunum()["duyuru"] is None
    assert _sonuc(ajan) == [(77, False, ajan_video.SONUC["inmedi"])]


@pytest.mark.parametrize(("metin", "yazi_kalir"), [("Yazı", True), ("", False)])
def test_oynatilamayan_video_yaziya_doner(ajan, metin, yazi_kalir):
    _oynat(ajan, metin=metin)
    ajan.ekran_mesaji(1, {"tur": "video_sonuc", "id": 5, "kod": "oynatici_yok"})
    assert _sonuc(ajan) == [(77, False, ajan_video.SONUC["oynatici_yok"])]
    d = ajan.gorunum()["duyuru"]
    assert (d is not None and "video" not in d and d["metin"] == "Yazı") is yazi_kalir


def test_kapatma_kaldirma_ve_yeni_duyuru_sonucu_tek_kez_yazar(ajan):
    _oynat(ajan)
    ajan.ekran_mesaji(1, {"tur": "duyuru_kapat"})
    ajan.ekran_mesaji(1, {"tur": "video_sonuc", "id": 5, "kod": "kesildi"})
    assert _sonuc(ajan) == [(77, True, ajan_video.SONUC["kapatildi"])]
    ajan.sonuclar.clear()
    ajan.komut_uygula(_komut())
    ajan.komut_uygula({"id": 78, "tur": "duyuru_kaldir", "veri": {"duyuru_id": 5}})
    assert _sonuc(ajan) == [(77, True, ajan_video.SONUC["durduruldu"])]
    ajan.sonuclar.clear()
    ajan.komut_uygula(_komut())
    ajan.komut_uygula({"id": 79, "tur": "duyuru", "veri": {"duyuru_id": 6, "baslik": "", "metin": "Yeni", "sure_sn": 60}})
    assert _sonuc(ajan) == [(77, True, ajan_video.SONUC["kesildi"])] and ajan.gorunum()["duyuru"]["id"] == 6


def test_oynatici_secimi_komutu_ve_tanilama(monkeypatch):
    monkeypatch.setattr(ajan_video.shutil, "which", lambda ad: f"/usr/bin/{ad}" if ad == "mpv" else None)
    assert ajan_video.oynaticilar() == [("mpv", "/usr/bin/mpv")]
    assert tani._video_oynatici() == (tani.TAMAM, "mpv")
    monkeypatch.setattr(ajan_video.shutil, "which", lambda ad: None)
    assert tani._video_oynatici()[0] == tani.UYARI
    for ad, xid in (("vlc", "--drawable-xid=66"), ("mpv", "--wid=66")):
        k = ajan_video.komut(ad, f"/usr/bin/{ad}", 66, "/var/lib/x.mp4")
        assert k[0] == f"/usr/bin/{ad}" and k[-1] == "/var/lib/x.mp4" and xid in k
    assert ajan_video.bitis_kodu(12, 12) == "oynatildi" and ajan_video.bitis_kodu(0.4, 12) == "hata"
    assert ajan_video.bitis_kodu(0.2, 1) == "hata"


# ---- istemci: akışlı indirme --------------------------------------------------------------------------------------------
class _Yanit(io.BytesIO):
    def __init__(self, status, veri, basliklar):
        super().__init__(veri)
        self.status, self.basliklar = status, basliklar

    def getheader(self, ad):
        return self.basliklar.get(ad)


def _indir(monkeypatch, yanit, once=b"", boyut=10):
    istemci = baglanti.Istemci("https://10.0.0.1:8788", "ab" * 32, 1, "k")
    giden = {}

    class B:
        def request(self, yontem, yol, headers):
            giden.update(headers)

        def getresponse(self):
            return yanit

        def close(self):
            pass

    monkeypatch.setattr(istemci, "_baglan", lambda zaman_asimi: B())
    dosya = io.BytesIO(once)
    dosya.seek(0, 2)
    try:
        return istemci.indir("/x", dosya, boyut), dosya.getvalue(), giden
    except baglanti.BaglantiHatasi:
        return None, dosya.getvalue(), giden


def test_istemci_araligi_surdurur_ya_da_bastan_yazar(monkeypatch):
    kod, veri, giden = _indir(monkeypatch, _Yanit(206, b"56789", {"Content-Range": "bytes 5-9/10"}), b"01234")
    assert (kod, veri, giden["Range"]) == (206, b"0123456789", "bytes=5-")
    assert _indir(monkeypatch, _Yanit(200, b"0123456789", {}), b"abcde")[:2] == (200, b"0123456789")
    assert _indir(monkeypatch, _Yanit(206, b"xx", {"Content-Range": "bytes 0-1/10"}), b"01234")[:2] == (None, b"01234")
    assert _indir(monkeypatch, _Yanit(404, b"yok", {}), b"01")[:2] == (404, b"01")
    kod, veri, _ = _indir(monkeypatch, _Yanit(200, b"0" * 11, {}))
    assert kod is None and len(veri) <= 10


# ---- 0.30.0 (kural 47): öğretmenin başlattığı video ----------------------------------------------------------------
LISTE = {"kip": "liste", "kalis": "7", "kalis_birim": "gun"}


def test_liste_kipi_durumdur_komutu_yalniz_yetenekliye_gider(okul, panel, tahta, saat):
    listeli = tahta_ekle(panel, tahta, "Listeli", durum=LISTELI)  # 3 numaralı tahta
    sha = _yukle(panel)
    metin = ileti(panel.post("/duyurular", data=_form(sha, **LISTE)))
    assert "2 tahtanın ajanı eski: orada video görünmez." in metin
    assert {t: v for t, v in _komutlar().items()} == {3: {"duyuru_id": 1, "liste": True}}
    yayin = sorgu("SELECT * FROM duyuru")[0]
    assert (yayin["kip"], yayin["bitis"]) == ("liste", saat.t + 7 * 86400)
    y = _bekle(tahta, listeli, LISTELI)
    assert y["ayar"]["video_listesi"] == [{
        "id": 1, "baslik": "Tanıtım", "kalan_sn": 7 * 86400, "video": {"sha256": sha, "boyut": len(mp4()), "sure_sn": 12}}]  # fmt: skip
    assert [v["sha256"] for v in y["ayar"]["videolar"]] == [sha]
    assert y["ayar"]["duran_duyurular"] == []  # kilit ekranına girmez
    assert "video_listesi" not in _bekle(tahta, okul["yeni"])["ayar"]
    assert tahta.get(f"/ajan/video/{sha}", headers=listeli).status_code == 200
    k = y["komutlar"][0]
    _bekle(tahta, listeli, LISTELI, [{"komut_id": k["id"], "basarili": True, "cikti": ajan_video.SONUC["listede"]}])
    sayfa = panel.get("/duyurular").text
    assert "Video: 1 tahtanın yüzer düğmesinde" in sayfa and "yüzer düğmede" in sayfa
    # Süre dolunca ya da durdurulunca düşer.
    saat.ilerlet(6 * 86400)
    assert _bekle(tahta, listeli, LISTELI)["ayar"]["video_listesi"][0]["kalan_sn"] == 86400
    gir(panel, "yonetici")
    panel.post("/duyurular/yayin/1/durdur")
    y = _bekle(tahta, listeli, LISTELI)
    assert y["ayar"]["video_listesi"] == [] and [k["tur"] for k in y["komutlar"]] == ["duyuru_kaldir"]


def test_liste_kipi_form_kurallari(okul, panel):
    sha = _yukle(panel)
    for alanlar, beklenen in (
        ({"video": "", "metin": "Yazı"}, "Yüzer düğmede yalnız video durur"),
        ({"kalis": "31"}, "1 saat ile 30 gün"),
        ({"kalis": "x"}, "1 saat ile 30 gün"),
    ):
        y = panel.post("/duyurular", data=_form(sha, **{**LISTE, **alanlar}))
        assert y.status_code == 400 and beklenen in y.text, alanlar
        assert 'value="liste" checked' in y.text
    with vt.islem() as b:
        vt.ayar_yaz(b, dugme.AYAR_ANAHTARI, {"acik": False})
    y = panel.post("/duyurular", data=_form(sha, **LISTE))
    assert y.status_code == 400 and "Yüzer düğme kapalı" in y.text
    assert sorgu("SELECT * FROM duyuru") == []


def test_liste_kipli_plan_ve_kopya_kipi_korur(okul, panel, tahta, uygulama, saat):
    listeli = tahta_ekle(panel, tahta, "Listeli", durum=LISTELI)
    sha = _yukle(panel)
    panel.post("/duyurular", data=_form(sha, **LISTE, zaman="bir_kez", bir_tarih="2026-11-16", bir_saat="09:30"))
    for yol in ("/duyurular/plan/1", "/duyurular/yeni?kopya=1"):
        assert 'value="liste" checked' in panel.get(yol).text
    saat.ilerlet(1800)
    uygulama.state.duyuru_zamanlayici(datetime.fromtimestamp(saat.t, TZ))
    assert _bekle(tahta, listeli, LISTELI)["ayar"]["video_listesi"][0]["video"]["sha256"] == sha
    assert 'value="liste" checked' in panel.get("/duyurular/yeni?yayin=1").text


def _listele(s, kalan=600, sha=SHA):
    s._yanit_isle({"ayar": {"videolar": [{"sha256": sha, "boyut": len(V)}], "video_listesi": [
        {"id": 5, "baslik": "Tanıtım", "kalan_sn": kalan, "video": {"sha256": sha, "boyut": len(V), "sure_sn": 12}},
        {"id": "x", "baslik": "Bozuk", "kalan_sn": 5, "video": None}]}})  # fmt: skip


def test_ajan_listeyi_gosterir_ogretmen_baslatir_yeniden_izletir(ajan, tmp_path):
    giden = []
    ajan.ekranlar[1]["gonder"] = giden.append
    _listele(ajan)
    oge = {"id": 5, "baslik": "Tanıtım", "sure_sn": 12}
    assert ajan.gorunum()["video_liste"] == [{**oge, "hazir": False}]
    ajan.ekran_mesaji(1, {"tur": "video_ac", "id": 5})
    assert ajan.duyuru is None and "iniyor" in giden[-1]["mesaj"]
    _tur(ajan)
    assert ajan.gorunum()["video_liste"] == [{**oge, "hazir": True}] and ajan.gorunum()["duyuru"] is None
    assert ajan.komut_uygula({"id": 80, "tur": "duyuru", "veri": {"duyuru_id": 5, "liste": True}}) == (True, ajan_video.SONUC["listede"])
    for _ in range(2):  # yeniden izletilir
        ajan.ekran_mesaji(1, {"tur": "video_ac", "id": 5})
        d = ajan.gorunum()["duyuru"]
        assert d["video"]["sure_sn"] == 12 and d["kapatilabilir"] is True
        ajan._kaydet()
        assert SHA not in (tmp_path / "var" / "durum.json").read_text("utf-8")
        ajan.ekran_mesaji(1, {"tur": "video_sonuc", "id": 5, "kod": "oynatildi"})
        assert ajan.duyuru is None and _sonuc(ajan) == []  # komutu yoktur: sonuç yazılmaz
    # Oynatılamazsa öğretmen nedenini görür.
    ajan.ekran_mesaji(1, {"tur": "video_ac", "id": 5})
    ajan.ekran_mesaji(1, {"tur": "video_sonuc", "id": 5, "kod": "oynatici_yok"})
    assert giden[-1]["tur"] == "dugme_sonuc" and giden[-1]["mesaj"] == ajan_video.SONUC["oynatici_yok"]
    # Panelden durdurulursa oynarken de kalkar.
    ajan.ekran_mesaji(1, {"tur": "video_ac", "id": 5})
    ajan.komut_uygula({"id": 81, "tur": "duyuru_kaldir", "veri": {"duyuru_id": 5}})
    ajan._yanit_isle({"ayar": {"videolar": [], "video_listesi": []}})
    assert ajan.duyuru is None and ajan.gorunum()["video_liste"] == []


def test_ajan_listeden_kilitliyken_acilmaz_suresi_dolunca_duser(ajan):
    _listele(ajan)
    _tur(ajan)
    ajan.kilitli = True
    assert ajan.video_ac(5)[0] is False
    ajan.kilitli = False
    assert ajan.video_ac(99)[0] is False
    ajan.ekranlar.clear()
    assert ajan.video_ac(5)[0] is False
    ajan.video_liste[0]["bitis"] = time.monotonic() - 1
    assert ajan.gorunum()["video_liste"] == [] and ajan._video_liste_suresi_denetle() is True


def test_duraklatma_suresi_uzatir_unutulan_video_kalkar(ajan):
    _oynat(ajan)

    def bildir(**ek):
        ajan.ekran_mesaji(1, {"tur": "video_kalan", "id": 5, **ek})
        return ajan.duyuru["bitis"] - time.time()

    assert bildir(kalan=8, durdu=True) == pytest.approx(8 + 20 + ajan_video.DURAKLAMA_EN_COK_SN, abs=2)
    assert bildir(kalan=12, durdu=False) == pytest.approx(32, abs=2)  # başa alındı
    for bozuk in ({"kalan": 13}, {"kalan": -1}, {"kalan": "5"}, {"kalan": True}, {}):
        assert bildir(durdu=True, **bozuk) == pytest.approx(32, abs=2)
    bildir(kalan=8, durdu=True)
    ajan.duyuru["bitis"] = time.time() - 1
    ajan._video_denetle()
    assert ajan.duyuru is None and _sonuc(ajan) == [(77, True, ajan_video.SONUC["kesildi"])]


def test_yuzer_menude_videolar_ve_bildirim():
    liste = [{"id": 7, "baslik": "Çok uzun bir okul tanıtım filmi başlığı burada", "sure_sn": 754, "hazir": True},
             {"id": 8, "baslik": "İkinci", "sure_sn": 5, "hazir": False}]  # fmt: skip
    ayar = yuzer.dugme_ayari({"dugme": {"acik": True, "islemler": ["kilitle"]}, "video_liste": liste})
    assert [v["etkin"] for v in ayar["videolar"]] == [True, False]
    assert ayar["videolar"][0]["etiket"].endswith("… (12:34)") and ayar["videolar"][1]["etiket"] == "İkinci (iniyor)"
    assert yuzer.menu_ogeleri(ayar)[0] == {"islem": "video", "etiket": "Videolar (2)", "etkin": True}
    assert all(o["islem"] != "video" for o in yuzer.menu_ogeleri(yuzer.dugme_ayari({"dugme": {"acik": True, "islemler": []}})))
    assert ekran.yeni_video(liste, set())["id"] == 7 and ekran.yeni_video(liste, {7}) is None  # inmemişi bildirmez
    assert ekran.video_bildirim_gosterilir({}, False) is True
    for durum, ana in (({"kilitli": True}, False), ({"acil": {}, "sinav": {"x": 1}}, False), ({}, True)):
        assert ekran.video_bildirim_gosterilir(durum, ana) is False


# ---- oynatıcı denetimi (sahte VLC borusu ve mpv soketi) ----------------------------------------------------------------
class SahteDenetim(ajan_video.Denetim):
    def __init__(self, ad):
        self.an, self.giden, self.gelen = 100.0, [], b""
        boru = SimpleNamespace(fileno=lambda: 0, close=lambda: None)
        super().__init__(ad, SimpleNamespace(stdin=boru, stdout=boru), sure_sn=60, saat=lambda: self.an)

    def _yolla(self, satir):
        self.giden.append(satir)

    def _oku(self):
        veri, self.gelen = self.gelen, b""
        return veri

    def gecir(self, sn, gelen=b""):
        self.an += sn
        self.gelen = gelen
        self.giden.clear()
        self.tur()
        return self.giden


@pytest.fixture()
def boru_yok(monkeypatch):
    monkeypatch.setattr(os, "set_blocking", lambda *a: None, raising=False)


def test_vlc_denetimi(boru_yok):
    d = SahteDenetim("vlc")
    assert d.hazir is False
    d.gecir(1, b"VLC media player\r\n> 1\r\n( audio vol")
    assert d.hazir and d.konum() == pytest.approx(1, abs=0.6)
    assert d.gecir(1, b"ume: 256 )\r\n") == ["get_time", "atrack"] and d.ses == 100
    d.sesi_kapat(True)  # ses kanalı bilinmeden komut gitmez
    assert d.giden == ["get_time", "atrack"]
    d.gecir(1, b"+----[ Audio Track ]\r\n| -1 - Disable\r\n| 3 - Track 1 - [T\xc3\xbcrk\xc3\xa7e] *\r\n+----[ end ]\r\n")
    assert d.ses_izi == 3
    d.giden.clear()
    d.sesi_kapat(True)
    d.oynat(True)
    d.sesi_kapat(False)  # duraklamışken bekler, oynatınca uygulanır
    assert d.giden == ["atrack -1", "pause"]
    konum = d.konum()
    d.gecir(30)
    assert d.konum() == konum
    d.giden.clear()
    d.oynat(False)
    d.git(0)
    d.git(999)
    assert d.giden == ["pause", "atrack 3", "seek 0", "seek 59"]
    d.giden.clear()
    for _ in range(20):
        d.ses_degis(-1)
    assert d.ses == d.EN_AZ_SES and "volume 0" not in d.giden  # 0 düzeyi tahtada kalıcı olurdu
    d.sesi_kapat(True)
    d.ses_degis(1)
    assert d.sessiz is False and d.giden[-2:] == ["volume 77", "atrack 3"]


def test_mpv_denetimi():
    d = SahteDenetim("mpv")
    d.gecir(1, b'{"data":12.5,"request_id":1,"error":"success"}\n{"event":"idle"}\nbozuk\n[1]\n')
    assert d.hazir and d.konum() == 12.5
    d.giden.clear()
    d.oynat(True)
    d.sesi_kapat(True)
    d.git(5)
    d.ses_degis(1)
    assert [json.loads(x)["command"] for x in d.giden] == [
        ["set_property", "pause", True], ["set_property", "mute", True], ["seek", 5.0, "absolute"],
        ["set_property", "volume", 100], ["set_property", "mute", False]]  # fmt: skip
    k = ajan_video.komut("mpv", "mpv", 1, "a", "/x/s")
    assert "--input-ipc-server=/x/s" in k and "--vo=gpu,xv,x11" in k  # sdl çıkışı pencereye gömülmez
    assert "oldrc" in ajan_video.komut("vlc", "vlc", 1, "a")
