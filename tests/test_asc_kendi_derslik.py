"""aSc içe aktarma: "Dersleri sınıfın kendi dersliğinde de say" seçeneği.

Seçenek açıkken ders, kartın/dersin dersliğine EK OLARAK derse giren her sınıfın ana dersliğine (class@classroomids, tek
derslik) de yazılır; varsayılan kapalıdır ve kapalıyken çözüm eskisiyle aynıdır. Veriler UYDURMADIR: derslikler Z-04,
Z-05, Fizik Lab, Spor Salonu; sınıflar 9/A (ana dersliği Z-04), 9/B (Z-05), 10/C (ana dersliği yok), 11/D (iki derslik).
Öğretmen ve ders adı okunmaz (kural 30); bu seçenek yeni öznitelik okumaz.
"""

from __future__ import annotations

from test_eokul_program import UC_BLOK, rapor_matrisi
from test_program_aktar import SAATLER, asc_xml, kart, okul, onizleme_kimligi, yukle_tablo
from yardimci import gir, ileti, kullanici_ekle, sorgu

from tahta_sunucu import eokul, eokul_program, program_aktar, vt

SINIFLAR = [("c1", "9/A", "9A", "r1"), ("c2", "9/B", "9B", "r2"), ("c3", "10/C", "10C", ""), ("c4", "11/D", "11D", "r1,r2")]
TAHTALAR = [{"id": 1, "ad": "Z-04 tahtası", "derslik": "Z-04", "subeler": ""}, {"id": 2, "ad": "Z-05", "derslik": "", "subeler": ""},
            {"id": 3, "ad": "Fizik Lab", "derslik": "Fizik Lab", "subeler": ""},
            {"id": 4, "ad": "Spor Salonu", "derslik": "", "subeler": ""}]  # fmt: skip
ACIK = {"kendi_derslik": "1"}
AD = "Dersleri sınıfın kendi dersliğinde de say"


def ders(kimlik, siniflar, oda="", grup=""):
    return (kimlik, siniflar, oda, "1", "1", grup)


def xml(kartlar, dersler, **ek) -> bytes:
    return asc_xml(kartlar, dersler, **{"siniflar": SINIFLAR, **ek})


def sayaclar(cozum) -> tuple:
    """(yazılan, dolu, birleşik, tahtasız): dördü de tekil ders saati sayar."""
    return cozum["ek_yazilan"], cozum["ek_dolu"], cozum["ek_birlesik"], cozum["ek_tahtasiz"]


def coz(kartlar, dersler, secimler=None, tahta=None, **ek):
    secimler = dict(secimler or {})
    okunan = program_aktar.asc_ara(program_aktar.asc_oku(xml(kartlar, dersler, **ek)), secimler)
    cozum = program_aktar.esle({"kaynak": "asc", "ara": okunan["ara"], "bilgi": okunan["bilgi"]}, SAATLER,
                               TAHTALAR if tahta is None else tahta, {}, secimler)  # fmt: skip
    return okunan, cozum


def yer(gun: int, no: int) -> tuple:
    return (gun, "normal", no)


# ---- saf: asc_ara + esle -------------------------------------------------------------------------------------------
def test_kapaliyken_ek_yerlesim_yok_ve_cozum_eskisiyle_ayni():
    kartlar = [kart("L1", 0, 1, "r3"), kart("L2", 0, 2, "r4")]
    dersler = [ders("L1", "c1"), ders("L2", "c1,c2")]
    okunan, cozum = coz(kartlar, dersler)
    okunan0, cozum0 = coz(kartlar, dersler, {"kendi_derslik": "0"})
    assert okunan["kendi_derslik"] is False and okunan["ek_sayisi"] == 0
    assert all("ek" not in y for y in okunan["ara"]) and all(set(y) == {"d", "s", "g", "p", "n"} for y in okunan["ara"])
    assert okunan["ara"] == okunan0["ara"] and okunan["bilgi"] == okunan0["bilgi"] and cozum == cozum0
    # ders yalnız kartın dersliğine yazılır; sınıfın ana dersliği eşleme listesine bile girmez (bugünkü davranış)
    assert cozum["satirlar"] == {3: {yer(0, 1): "9/A"}, 4: {yer(0, 2): "9/A"}}
    assert [e["ad"] for e in cozum["eslesme"]["derslik"]] == ["Fizik Lab (FL)", "Spor Salonu (SS)"]
    assert sayaclar(cozum) == (0, 0, 0, 0)


def test_acikken_laboratuvar_karti_hem_laboratuvara_hem_ana_dersligine_yazilir():
    kartlar, dersler = [kart("L1", 0, 1, "r3")], [ders("L1", "c1")]
    okunan, cozum = coz(kartlar, dersler, ACIK)
    assert okunan["kendi_derslik"] is True and okunan["ek_sayisi"] == 1
    ek = okunan["ara"][-1]
    assert ek["ek"] == 1 and ek["s"] == ["9/A"] and "ek" not in okunan["ara"][0]  # ek yerleşim sonda, yalnız o sınıf
    assert cozum["satirlar"] == {3: {yer(0, 1): "9/A"}, 1: {yer(0, 1): "9/A"}}  # "yerine" değil "ek olarak"
    assert (1, "normal") in cozum["kapsam"] and cozum["ek_yazilan"] == 1
    # ek yerleşim kaynak sayımlarını şişirmez
    _, kapali = coz(kartlar, dersler)
    assert cozum["yerlesim_sayisi"] == kapali["yerlesim_sayisi"] == 1 and cozum["atlanan"] == kapali["atlanan"] == 0
    assert cozum["uyarilar"] == kapali["uyarilar"] and cozum["hata_sayisi"] == 0


def test_cok_sinifli_ders_her_sinifin_ana_dersligine_kendi_subesiyle_yazilir():
    _, cozum = coz([kart("L1", 1, 3, "r4")], [ders("L1", "c1,c2")], ACIK)
    assert cozum["satirlar"] == {4: {yer(1, 3): "9/A"}, 1: {yer(1, 3): "9/A"}, 2: {yer(1, 3): "9/B"}}
    assert cozum["ek_yazilan"] == 2 and cozum["ek_dolu"] == 0
    birlesik = [u for u in cozum["uyarilar"] if "birleşik" in u]
    assert birlesik == ["Spor Salonu (SS) Sal 3. ders: 9/A + 9/B birleşik; 9/A yazıldı."]  # yalnız asıl kart için
    assert not any("farklı şubeler" in u for u in cozum["uyarilar"])


def test_ana_dersligi_olmayan_ve_cok_derslikli_sinif_etkilenmez_grup_dersi_sinifina_gider():
    kartlar = [kart("L1", 0, 1, "r3"), kart("L2", 0, 2, "r3")]
    okunan, cozum = coz(kartlar, [ders("L1", "c3"), ders("L2", "c4")], ACIK)  # 10/C: derslik yok; 11/D: iki derslik
    _, kapali = coz(kartlar, [ders("L1", "c3"), ders("L2", "c4")])
    assert okunan["ek_sayisi"] == 0 and cozum["satirlar"] == kapali["satirlar"] == {3: {yer(0, 1): "10/C", yer(0, 2): "11/D"}}
    # ders gruba (9/A'nın yarısı) yazılmış olsa da grubun sınıfının ana dersliği sayılır
    gruplar = '<group id="g1" classid="c1" name="Grup 1" entireclass="0" divisiontag="1"/>'
    _, cozum = coz([kart("L1", 2, 4, "r3")], [ders("L1", "", grup="g1")], ACIK, gruplar=gruplar)
    assert cozum["satirlar"] == {3: {yer(2, 4): "9/A"}, 1: {yer(2, 4): "9/A"}}


def test_cift_kayit_yok_ve_dolu_ders_saati_ezilmez():
    # (a) kartın dersliği zaten sınıfın ana dersliği: ek yerleşim üretilmez
    okunan, cozum = coz([kart("L1", 0, 1, "r1"), kart("L2", 0, 2)], [ders("L1", "c1"), ders("L2", "c1")], ACIK)
    assert okunan["ek_sayisi"] == 0 and cozum["satirlar"] == {1: {yer(0, 1): "9/A", yer(0, 2): "9/A"}} and cozum["ek_yazilan"] == 0
    # (b) bölünmüş grup: yarısı laboratuvarda, yarısı sınıfta; ana derslikte tek satır, sayaç artmaz
    gruplar = '<group id="g1" classid="c1" name="G1"/><group id="g2" classid="c1" name="G2"/>'
    _, cozum = coz([kart("L1", 0, 1, "r3"), kart("L2", 0, 1, "r1")], [ders("L1", "", grup="g1"), ders("L2", "", grup="g2")], ACIK,
                   gruplar=gruplar)  # fmt: skip
    assert cozum["satirlar"] == {3: {yer(0, 1): "9/A"}, 1: {yer(0, 1): "9/A"}} and (cozum["ek_yazilan"], cozum["ek_dolu"]) == (0, 0)
    # (c) 9/A laboratuvardayken Z-04'te gerçekten 9/B'nin dersi var: o yazılı kalır (dosya sırasından bağımsız),
    # "çakışma" uyarısı çıkmaz; 9/B'nin kendi dersliği (Z-05) ek olarak yazılır
    for kartlar in ([kart("L1", 0, 1, "r3"), kart("L2", 0, 1, "r1")], [kart("L2", 0, 1, "r1"), kart("L1", 0, 1, "r3")]):
        _, cozum = coz(kartlar, [ders("L1", "c1"), ders("L2", "c2")], ACIK)
        assert cozum["satirlar"] == {3: {yer(0, 1): "9/A"}, 1: {yer(0, 1): "9/B"}, 2: {yer(0, 1): "9/B"}}
        assert sayaclar(cozum) == (1, 1, 0, 0) and not any("farklı şubeler" in u for u in cozum["uyarilar"])
    # (d) laboratuvar ve ana derslik aynı tahtaya eşlenmişse tek satır
    okunan, _ = coz([kart("L1", 0, 1, "r3")], [ders("L1", "c1")], ACIK)
    secim = {**ACIK, "derslik": {a: "3" for a in okunan["bilgi"]["derslik"]}}
    _, cozum = coz([kart("L1", 0, 1, "r3")], [ders("L1", "c1")], secim)
    assert cozum["satirlar"] == {3: {yer(0, 1): "9/A"}} and cozum["ek_yazilan"] == 0


def test_dersligi_belli_olmayan_ders_kendi_dersligine_yazilinca_dersliksiz_sayilmaz():
    kartlar, dersler = [kart("L1", 3, 5)], [ders("L1", "c1,c2")]  # birleşik ders, derslik yok; tahtalarda şube yok
    _, kapali = coz(kartlar, dersler)
    assert kapali["satirlar"] == {} and kapali["dersliksiz_sayi"] == 1 and kapali["dersliksiz"] == ["9/A · Perşembe Normal 5. ders"]
    _, cozum = coz(kartlar, dersler, ACIK)
    assert cozum["satirlar"] == {1: {yer(3, 5): "9/A"}, 2: {yer(3, 5): "9/B"}}
    assert cozum["dersliksiz_sayi"] == 0 and cozum["dersliksiz"] == [] and cozum["ek_yazilan"] == 2


def test_ana_dersligin_tahtasi_yoksa_yazilmaz_ve_ayri_sayilir():
    _, cozum = coz([kart("L1", 0, 1, "r3"), kart("L1", 0, 0, "r3")], [ders("L1", "c1")], ACIK, tahta=TAHTALAR[2:])
    assert cozum["satirlar"] == {3: {yer(0, 1): "9/A"}}
    assert (cozum["ek_yazilan"], cozum["ek_tahtasiz"]) == (0, 1)  # "0" ders saati yok sayılır: ek yerleşim sayılmaz
    assert cozum["atlanan"] == 1 and cozum["yerlesim_sayisi"] == 2  # yalnız asıl kartlar
    assert {e["ad"]: e["durum"] for e in cozum["eslesme"]["derslik"]} == {"Fizik Lab (FL)": "otomatik", "Z-04 (Z04)": "eslesmedi"}


IKI_GRUP = '<group id="g1" classid="c1" name="G1"/><group id="g2" classid="c1" name="G2"/>'


def test_sayaclar_ek_yerlesim_degil_tekil_ders_saati_sayar():
    """Bölünmüş grup: aynı sınıfın aynı saatte iki kartı vardır, iki ek yerleşim de AYNI (ana derslik, ders saati)
    içindir. Önizleme "N ders saati" dediği için sayaç bir artar (eskiden ek yerleşim başına artıyordu)."""
    dersler = [ders("L1", "", grup="g1"), ders("L2", "", grup="g2")]
    kartlar = [kart("L1", 0, 1, "r3"), kart("L2", 0, 1, "r4")]  # 9/A: g1 Fizik Lab'da, g2 Spor Salonu'nda
    # (1) Z-04'ün tahtası yok: yazılamayan TEK ders saati
    okunan, cozum = coz(kartlar, dersler, ACIK, tahta=TAHTALAR[2:], gruplar=IKI_GRUP)
    assert okunan["ek_sayisi"] == 2 and cozum["satirlar"] == {3: {yer(0, 1): "9/A"}, 4: {yer(0, 1): "9/A"}}
    assert sayaclar(cozum) == (0, 0, 0, 1)
    # ayrı ders saatleri ayrı sayılır (tekilleştirme saatleri birbirine katmaz)
    _, cozum = coz([*kartlar, kart("L1", 0, 2, "r3"), kart("L2", 1, 1, "r4")], dersler, ACIK, tahta=TAHTALAR[2:], gruplar=IKI_GRUP)
    assert sayaclar(cozum) == (0, 0, 0, 3)
    # (2) Z-04'te o saatte gerçekten 9/B'nin dersi var: dolu sayılan TEK (tahta, ders saati); dosya sırasından bağımsız
    for sira in ([*kartlar, kart("L3", 0, 1, "r1")], [kart("L3", 0, 1, "r1"), *kartlar]):
        _, cozum = coz(sira, [*dersler, ders("L3", "c2")], ACIK, gruplar=IKI_GRUP)
        assert cozum["satirlar"] == {3: {yer(0, 1): "9/A"}, 4: {yer(0, 1): "9/A"}, 1: {yer(0, 1): "9/B"}, 2: {yer(0, 1): "9/B"}}
        assert sayaclar(cozum) == (1, 1, 0, 0)  # yazılan: 9/B'nin kendi dersliği (Z-05)
    # ana derslikte iki grup da başka yerdeyken yazılan da bir kez sayılır
    _, cozum = coz(kartlar, dersler, ACIK, gruplar=IKI_GRUP)
    assert cozum["satirlar"][1] == {yer(0, 1): "9/A"} and sayaclar(cozum) == (1, 0, 0, 0)


def test_birlesik_dersin_ilk_subesi_yazili_saat_baska_sinifin_dersi_sayilmaz():
    """Birleşik dersin bir kartı 9/B'nin ana dersliğindeyse asıl kart o tahtaya düzey sırasındaki ilk şubeyi (9/A)
    yazar. Ek yerleşim dolu saati ezmez: YAZILAN PROGRAM seçenek kapalıyken olduğu gibidir; bu durum "başka bir sınıfın
    dersi var" (`ek_dolu`) değil ayrı sayaçtır (`ek_birlesik`)."""
    kartlar, dersler = [kart("L1", 0, 1, "r1"), kart("L2", 0, 1, "r2")], [ders("L1", "c1,c2"), ders("L2", "c1,c2")]
    _, kapali = coz(kartlar, dersler)
    assert kapali["satirlar"] == {1: {yer(0, 1): "9/A"}, 2: {yer(0, 1): "9/A"}} and sayaclar(kapali) == (0, 0, 0, 0)
    for sira in (kartlar, kartlar[::-1]):
        okunan, cozum = coz(sira, dersler, ACIK)
        assert okunan["ek_sayisi"] == 2  # L1 → (Z-05, 9/B), L2 → (Z-04, 9/A)
        assert cozum["satirlar"] == kapali["satirlar"] and cozum["kapsam"] == kapali["kapsam"]
        assert sorted(cozum["uyarilar"]) == sorted(kapali["uyarilar"]) and sayaclar(cozum) == (0, 0, 1, 0)
    # ders sınıfla değil gruplarla tanımlı (seçmeli havuzun aSc'deki olağan biçimi): aynı sonuç
    gruplar = "".join(f'<group id="g{i}" classid="{c}" name="G{i}"/>' for i, c in ((1, "c1"), (2, "c1"), (3, "c2"), (4, "c2")))
    _, cozum = coz(kartlar, [ders("L1", "", grup="g1,g3"), ders("L2", "", grup="g2,g4")], ACIK, gruplar=gruplar)
    assert cozum["satirlar"] == kapali["satirlar"] and sayaclar(cozum) == (0, 0, 1, 0)


def test_uc_sinifli_havuzda_birlesik_sayaci_tahta_basina_bir_artar():
    siniflar = [("c1", "9/A", "9A", "r1"), ("c2", "9/B", "9B", "r2"), ("c3", "9/C", "9C", "r3")]
    kartlar = [kart("L1", 0, 1, "r1"), kart("L2", 0, 1, "r2"), kart("L3", 0, 1, "r3")]
    dersler = [ders(k, "c1,c2,c3") for k in ("L1", "L2", "L3")]
    okunan, cozum = coz(kartlar, dersler, ACIK, siniflar=siniflar)
    _, kapali = coz(kartlar, dersler, siniflar=siniflar)
    assert okunan["ek_sayisi"] == 6  # her kart öbür iki sınıfın ana dersliğine
    assert cozum["satirlar"] == kapali["satirlar"] == {1: {yer(0, 1): "9/A"}, 2: {yer(0, 1): "9/A"}, 3: {yer(0, 1): "9/A"}}
    # etkilenen iki tahta (9/B'nin ve 9/C'nin ana dersliği); eskiden "başka sınıfın dersi" diye 4 sayılıyordu
    assert sayaclar(cozum) == (0, 0, 2, 0)


def test_birlesik_ve_gercekten_baska_sinifin_dersi_ayri_sayilir():
    kartlar = [kart("L1", 0, 1, "r1"), kart("L2", 0, 1, "r2"),  # 1. ders: 9/A + 9/B birleşik, iki ana derslikte
               kart("L3", 0, 2, "r3"), kart("L4", 0, 2, "r1")]  # 2. ders: 9/A laboratuvarda, Z-04'te 9/B'nin dersi  # fmt: skip
    dersler = [ders("L1", "c1,c2"), ders("L2", "c1,c2"), ders("L3", "c1"), ders("L4", "c2")]
    _, cozum = coz(kartlar, dersler, ACIK)
    assert cozum["satirlar"] == {1: {yer(0, 1): "9/A", yer(0, 2): "9/B"}, 2: {yer(0, 1): "9/A", yer(0, 2): "9/B"},
                                 3: {yer(0, 2): "9/A"}}  # fmt: skip
    assert sayaclar(cozum) == (1, 1, 1, 0)
    # birleşik ders başka bir derslikteyken (Spor Salonu) ana derslikte öbür sınıfın AYRI dersi varsa bu "dolu"dur:
    # yazılı satır (10/C) birleşik dersin değil
    _, cozum = coz([kart("L1", 0, 1, "r4"), kart("L2", 0, 1, "r2")], [ders("L1", "c1,c2"), ders("L2", "c3")], ACIK)
    assert cozum["satirlar"][2] == {yer(0, 1): "10/C"} and sayaclar(cozum) == (1, 1, 0, 0)


def test_sube_bilgisi_guncellemesi_secenekle_tutarli():
    """Bütün dersleri laboratuvarda geçen sınıfın ana dersliği kapalıyken eşleme listesinde yoktur; açıkken listeye
    girer ve şube bilgisi güncellemesi o tahtayı da önerir (yazılan program satırıyla aynı tahta)."""
    kartlar, dersler = [kart("L1", 0, 1, "r3")], [ders("L1", "c1")]
    okunan, cozum = coz(kartlar, dersler)
    assert okunan["bilgi"]["sinif_dersligi"] == {} and program_aktar.sube_guncellemesi(okunan["bilgi"], cozum, TAHTALAR) == []
    okunan, cozum = coz(kartlar, dersler, ACIK)
    assert list(okunan["bilgi"]["sinif_dersligi"]) == ["9/A"]
    g = program_aktar.sube_guncellemesi(okunan["bilgi"], cozum, TAHTALAR)
    assert [(x["id"], x["subeler"]) for x in g] == [(1, "9/A")] and 1 in cozum["satirlar"]


def test_secenek_ogretmen_ve_ders_adi_okumaz():
    okunan, cozum = coz([kart("L1", 0, 1, "r3")], [ders("L1", "c1,c2")], ACIK)
    metin_ = str(okunan) + str(cozum)
    for yasak in ("Ö1", "Ö2", "Matematik", "MAT", "teacher", "subject"):
        assert yasak not in metin_
    assert set(program_aktar.ASC_ATLA) >= {"teachers", "subjects"}


# ---- panel: eşleme formu kutusu → önizleme sayısı → onay → hatırlama ------------------------------------------------
LAB_XML = xml([kart("L1", 0, 1, "r3"), kart("L1", 0, 2)], [ders("L1", "c1")])  # 9/A: 1. ders laboratuvarda, 2. ders sınıfta


def yukle_asc(panel, bayt=LAB_XML):
    return panel.post("/program/aktar/asc", files={"dosya": ("p.xml", bayt, "text/xml")})


def kutu(sayfa: str) -> str:
    """Eşleme formundaki işaret kutusunun etiketi (öznitelikleriyle)."""
    return sayfa.split('name="kendi_derslik" value="1"')[1].split(">")[0]


def secimler() -> dict:
    with vt.islem() as b:
        return vt.ayar_al(b, "program_onizleme")["veri"]["secimler"]


def esle(panel, **alanlar):
    return panel.post("/program/aktar/esle", data={"onizleme": onizleme_kimligi(), **alanlar})


def dersler_(tahta_id: int) -> set:
    return {(s["gun"], s["ders_no"], s["sube"]) for s in sorgu("SELECT * FROM tahta_ders WHERE tahta_id = ?", tahta_id)}


def secenek_satirlari() -> list:
    return sorgu("SELECT kaynak, anahtar, tahta_id, deger FROM program_eslesme WHERE tur = 'secenek'")


def test_panel_kutu_onizleme_sayisi_onay_ve_hatirlama(uygulama, panel, tahta, saat):
    z04, z05, lab = okul(panel, tahta)
    assert yukle_asc(panel).headers["location"] == "/program/aktar?adim=esleme"
    sayfa = panel.get("/program/aktar?adim=esleme").text
    assert 'name="kendi_derslik_formu" value="1"' in sayfa and AD in sayfa and "checked" not in kutu(sayfa)  # varsayılan kapalı
    assert "program kilidi o saatte o tahtayı “dersi yok” diye kilitlemez" in sayfa and "boş ders uyarısı açıksa" in sayfa
    assert 'action="/program/aktar/unut"' not in sayfa
    onizleme = panel.get("/program/aktar?adim=onizleme").text
    assert "2 tahtanın programı değişecek · 2 ders saati eklenecek" in onizleme and 'id="kendi-derslik-ozet"' not in onizleme
    # nöbetçi alan yoksa kutu okunmaz (eksik gövde seçeneği ne açar ne kapatır)
    esle(panel, kendi_derslik="1")
    assert "kendi_derslik" not in secimler()
    # kutu işaretli: önizleme yeniden hesaplanır, etkisi sayıyla görünür
    yanit = esle(panel, kendi_derslik_formu="1", kendi_derslik="1")
    assert yanit.headers["location"] == "/program/aktar?adim=onizleme" and secimler()["kendi_derslik"] == "1"
    assert sorgu("SELECT ayrinti FROM kayit WHERE islem = 'Ders programı eşlemesi değişti'") == [{"ayrinti": "1 eşleme"}]
    onizleme = panel.get("/program/aktar?adim=onizleme").text
    assert "2 tahtanın programı değişecek · 3 ders saati eklenecek" in onizleme
    assert f"“{AD}” açık: 1 ders saati sınıfın kendi dersliğinde de sayıldı." in onizleme
    sayfa = panel.get("/program/aktar?adim=esleme").text
    assert "checked" in kutu(sayfa) and "Hatırlanan" not in sayfa.split('id="kendi-derslik"')[1].split("</fieldset>")[0]
    # onay: laboratuvar kartı hem laboratuvara hem 9/A'nın kendi dersliğine yazılır
    assert "2 tahtanın programı güncellendi" in ileti(panel.post("/program/aktar/onayla", data={"onizleme": onizleme_kimligi()}))
    assert dersler_(lab) == {(0, 1, "9/A")} and dersler_(z04) == {(0, 1, "9/A"), (0, 2, "9/A")} and dersler_(z05) == set()
    assert len(sorgu("SELECT * FROM tahta_ders")) == 3  # çift kayıt yok
    kayit = sorgu("SELECT ayrinti FROM kayit WHERE islem = 'Ders programı içe aktarıldı'")[0]["ayrinti"]
    assert kayit == ("aSc Timetables XML · 2 tahta · +3 −0 ~0 · 0 hatalı satır atlandı · "
                     "sınıfın kendi dersliğinde de sayılan 1 ders saati")  # fmt: skip
    assert secenek_satirlari() == [{"kaynak": "asc", "anahtar": "kendi_derslik", "tahta_id": None, "deger": "1"}]
    # sonraki aSc aktarımında ön seçili gelir; program değişmediği için "değişiklik yok" doğru hesaplanır
    yukle_asc(panel)
    sayfa = panel.get("/program/aktar?adim=esleme").text
    assert "checked" in kutu(sayfa) and "Hatırlanan" in sayfa.split('id="kendi-derslik"')[1].split("</fieldset>")[0]
    eslesme_sayisi = len(sorgu("SELECT * FROM program_eslesme WHERE kaynak = 'asc' AND tur != 'secenek'"))
    assert f"bu kaynak için {eslesme_sayisi} eşleşme hatırlanıyor" in sayfa and f"“{AD}” seçiminiz de hatırlanıyor" in sayfa
    onizleme = panel.get("/program/aktar?adim=onizleme").text
    assert "Hiçbir tahtanın programı değişmiyor" in onizleme and "açık: 1 ders saati" in onizleme
    assert "Değişecek tahta yok" in ileti(panel.post("/program/aktar/onayla", data={"onizleme": onizleme_kimligi()}))
    # hatırlanan seçim dokunulmadan gönderilirse oturum seçimi sayılmaz ve eşleme değişmiş görünmez
    esle(panel, kendi_derslik_formu="1", kendi_derslik="1")
    assert "kendi_derslik" not in secimler()
    # kutu kaldırılır (işaretsiz kutu gönderilmez, yalnız nöbetçi gelir): ek satır silinir, hatırlanan da kalkar
    esle(panel, kendi_derslik_formu="1")
    assert secimler()["kendi_derslik"] == "0"
    onizleme = panel.get("/program/aktar?adim=onizleme").text
    assert "1 tahtanın programı değişecek · 0 ders saati eklenecek · 1 silinecek" in onizleme and 'id="kendi-derslik-ozet"' not in onizleme
    panel.post("/program/aktar/onayla", data={"onizleme": onizleme_kimligi()})
    assert dersler_(z04) == {(0, 2, "9/A")} and dersler_(lab) == {(0, 1, "9/A")} and secenek_satirlari() == []
    assert "sınıfın kendi dersliğinde" not in sorgu("SELECT ayrinti FROM kayit WHERE islem = 'Ders programı içe aktarıldı' "
                                                    "ORDER BY id DESC")[0]["ayrinti"]  # fmt: skip
    # geri yükleme: seçenekle yazılan program "Önceki programlar"dan aynen döner
    surum = sorgu("SELECT id FROM program_surum ORDER BY id DESC")[0]["id"]
    panel.post(f"/program/gecmis/{surum}/geri-yukle", data={"onay": "1"})
    assert dersler_(z04) == {(0, 1, "9/A"), (0, 2, "9/A")} and len(sorgu("SELECT * FROM tahta_ders")) == 3


def test_panel_hatirlananlari_unut_secenegi_de_sifirlar(uygulama, panel, tahta, saat):
    okul(panel, tahta)
    yukle_asc(panel)
    esle(panel, kendi_derslik_formu="1", kendi_derslik="1")
    panel.post("/program/aktar/onayla", data={"onizleme": onizleme_kimligi()})
    assert len(secenek_satirlari()) == 1
    eslesme_sayisi = len(sorgu("SELECT * FROM program_eslesme WHERE kaynak = 'asc' AND tur != 'secenek'"))
    with vt.islem() as b:
        assert program_aktar.hatirlanan_sayisi(b, "asc") == eslesme_sayisi and program_aktar.secenek_hatirlanan(b, "asc")
        assert not program_aktar.secenek_hatirlanan(b, "tablo")
    yukle_asc(panel)
    yanit = panel.post("/program/aktar/unut", data={"onizleme": onizleme_kimligi(), "onay": "1"})
    assert ileti(yanit) == (f"Hatırlanan {eslesme_sayisi} eşleşme silindi; eşleme dosyadan ve tahta bilgilerinden yeniden "
                            f"önerildi. “{AD}” seçimi de unutuldu.")  # fmt: skip
    assert sorgu("SELECT * FROM program_eslesme WHERE kaynak = 'asc'") == []
    assert sorgu("SELECT ayrinti FROM kayit WHERE islem = 'Hatırlanan ders programı eşleşmeleri silindi'") == [
        {"ayrinti": f"aSc · {eslesme_sayisi} eşleşme · kendi dersliğinde say seçeneği"}]
    sayfa = panel.get("/program/aktar?adim=esleme").text
    assert "checked" not in kutu(sayfa) and 'action="/program/aktar/unut"' not in sayfa
    assert 'id="kendi-derslik-ozet"' not in panel.get("/program/aktar?adim=onizleme").text


def test_panel_yalniz_secenek_hatirlaniyorsa_da_unut_formu_gorunur(uygulama, panel, tahta, saat):
    okul(panel, tahta)
    with vt.islem() as b:
        b.execute("INSERT INTO program_eslesme (kaynak, tur, anahtar, tahta_id, deger, guncelleme) "
                  "VALUES ('asc', 'secenek', 'kendi_derslik', NULL, '1', 0)")  # fmt: skip
    yukle_asc(panel)
    sayfa = panel.get("/program/aktar?adim=esleme").text
    assert "checked" in kutu(sayfa) and 'action="/program/aktar/unut"' in sayfa and "bu kaynak için 0 eşleşme hatırlanıyor" in sayfa
    yanit = panel.post("/program/aktar/unut", data={"onizleme": onizleme_kimligi(), "onay": "1"})
    assert "Hatırlanan 0 eşleşme silindi" in ileti(yanit) and "seçimi de unutuldu" in ileti(yanit) and secenek_satirlari() == []


def derslik_sirasi(ad: str) -> int:
    """Eşleme formunda `d_<n>` alanının sırası (o anki çözümden)."""
    with vt.islem() as b:
        derslikler = program_aktar.coz(b, vt.ayar_al(b, "program_onizleme")["veri"])["cozum"]["eslesme"]["derslik"]
    return next(i for i, e in enumerate(derslikler) if e["ad"].startswith(ad))


def test_panel_unut_bu_oturumda_yeniden_isaretlenen_secimi_de_kaldirir(uygulama, panel, tahta, saat):
    """Seçenek hatırlanıyorken kutu kaldırılıp yeniden işaretlenirse oturum seçimi "1" olur ve hatırlananın önüne
    geçer. "Unut" form metninde ("kapalıya döner") ve iletide ("seçimi de unutuldu") söylediğini yapar: oturum seçimi
    de kalkar. Öbür eşleme seçimleri (d_<n>) durur."""
    z04, z05, lab = okul(panel, tahta)
    yukle_asc(panel)
    esle(panel, kendi_derslik_formu="1", kendi_derslik="1")
    panel.post("/program/aktar/onayla", data={"onizleme": onizleme_kimligi()})
    assert len(secenek_satirlari()) == 1
    yukle_asc(panel)
    esle(panel, kendi_derslik_formu="1")  # kutu kaldırıldı
    assert secimler()["kendi_derslik"] == "0"
    n = derslik_sirasi("Fizik Lab")
    esle(panel, kendi_derslik_formu="1", kendi_derslik="1", **{f"d_{n}": str(z05)})  # yeniden işaretlendi + bir eşleme seçimi
    onceki = secimler()
    assert onceki["kendi_derslik"] == "1" and list(onceki["derslik"].values()) == [str(z05)]
    sayfa = panel.get("/program/aktar?adim=esleme").text
    assert "checked" in kutu(sayfa) and f"“{AD}” seçiminiz de hatırlanıyor; unutunca o da kapalıya döner." in sayfa
    assert 'id="kendi-derslik-ozet"' in panel.get("/program/aktar?adim=onizleme").text
    yanit = panel.post("/program/aktar/unut", data={"onizleme": onizleme_kimligi(), "onay": "1"})
    assert f"“{AD}” seçimi de unutuldu." in ileti(yanit) and secenek_satirlari() == []
    sonraki = secimler()
    assert "kendi_derslik" not in sonraki and sonraki["derslik"] == onceki["derslik"]  # yalnız seçenek kalktı
    sayfa = panel.get("/program/aktar?adim=esleme").text
    assert "checked" not in kutu(sayfa) and 'action="/program/aktar/unut"' not in sayfa
    assert 'id="kendi-derslik-ozet"' not in panel.get("/program/aktar?adim=onizleme").text
    # onaylanırsa ek satır yazılmaz, seçenek yeniden hatırlanmaz
    panel.post("/program/aktar/onayla", data={"onizleme": onizleme_kimligi()})
    assert dersler_(z04) == {(0, 2, "9/A")} and secenek_satirlari() == []


def test_panel_unut_secenek_hatirlanmiyorsa_oturum_secimine_dokunmaz(uygulama, panel, tahta, saat):
    """Seçenek hatırlanmıyorsa form da ileti de ondan söz etmez: bu oturumda işaretlenen kutu, öbür eşleme seçimleri
    gibi durur."""
    okul(panel, tahta)
    yukle_asc(panel)
    panel.post("/program/aktar/onayla", data={"onizleme": onizleme_kimligi()})  # seçenek kapalı: yalnız eşleşmeler hatırlanır
    assert secenek_satirlari() == [] and sorgu("SELECT * FROM program_eslesme WHERE kaynak = 'asc'")
    yukle_asc(panel)
    esle(panel, kendi_derslik_formu="1", kendi_derslik="1")
    sayfa = panel.get("/program/aktar?adim=esleme").text
    assert 'action="/program/aktar/unut"' in sayfa and "seçiminiz de hatırlanıyor" not in sayfa
    yanit = panel.post("/program/aktar/unut", data={"onizleme": onizleme_kimligi(), "onay": "1"})
    assert "eşleşme silindi" in ileti(yanit) and "seçimi de unutuldu" not in ileti(yanit)
    assert secimler()["kendi_derslik"] == "1" and "checked" in kutu(panel.get("/program/aktar?adim=esleme").text)
    assert 'id="kendi-derslik-ozet"' in panel.get("/program/aktar?adim=onizleme").text


def test_panel_onizleme_birlesik_dersi_ayri_cumleyle_soyler(uygulama, panel, tahta, saat):
    z04, z05, lab = okul(panel, tahta)
    # 9/A + 9/B birleşik, iki kart iki ana derslikte: Z-05'te birleşik dersin ilk şubesi (9/A) yazılı kalır
    yukle_asc(panel, xml([kart("L1", 0, 1, "r1"), kart("L2", 0, 1, "r2")], [ders("L1", "c1,c2"), ders("L2", "c1,c2")]))
    esle(panel, kendi_derslik_formu="1", kendi_derslik="1")
    onizleme = panel.get("/program/aktar?adim=onizleme").text
    assert (f"“{AD}” açık: 0 ders saati sınıfın kendi dersliğinde de sayıldı · 1 ders saatinde birleşik dersin ilk şubesi "
            "yazılı (değişmedi).") in onizleme  # fmt: skip
    assert "başka bir sınıfın dersi var" not in onizleme
    panel.post("/program/aktar/onayla", data={"onizleme": onizleme_kimligi()})
    assert dersler_(z04) == {(0, 1, "9/A")} and dersler_(z05) == {(0, 1, "9/A")}  # yazılan program değişmedi
    # gerçekten başka sınıfın dersi: eski cümle, tekil ders saatiyle (bölünmüş grubun iki kartı bir sayılır)
    yukle_asc(panel, xml([kart("L1", 1, 1, "r3"), kart("L2", 1, 1, "r4"), kart("L3", 1, 1, "r1")],
                         [ders("L1", "", grup="g1"), ders("L2", "", grup="g2"), ders("L3", "c2")], gruplar=IKI_GRUP))  # fmt: skip
    esle(panel, kendi_derslik_formu="1", kendi_derslik="1")
    onizleme = panel.get("/program/aktar?adim=onizleme").text
    assert ("açık: 1 ders saati sınıfın kendi dersliğinde de sayıldı · 1 ders saatinde o derslikte başka bir sınıfın dersi "
            "var (o yazılı kaldı).") in onizleme and "birleşik dersin ilk şubesi" not in onizleme  # fmt: skip


def test_panel_ipucu_yoklama_etkisini_de_soyler(uygulama, panel, tahta, saat):
    okul(panel, tahta)
    yukle_asc(panel)
    ipucu = panel.get("/program/aktar?adim=esleme").text.split('id="kendi-derslik-ipucu">')[1].split("</p>")[0]
    assert ("Yoklamada da o saat sınıfın programında sayılır: kendi tahtası o şubeyi ön seçer; laboratuvarın tahtası yoksa "
            "ya da ders birleşikse günlük yoklamada “alınmadı” sayısı artabilir.") in ipucu  # fmt: skip
    assert ipucu.count("Yoklamada") == 1 and "program kilidi o saatte" in ipucu and "boş ders uyarısı açıksa" in ipucu


def test_panel_secenek_acilinca_tahtasi_bulunamayan_ana_derslik_esleme_adiminda_gosterilir(uygulama, panel, tahta, saat):
    """9/B'nin ana dersliği (Spor Salonu) hiçbir kartta geçmez ve tahtası yoktur: seçenek açılınca eşleme listesine
    girer, kullanıcı önizlemeden önce bir kez daha eşleme adımına döner; önizleme yazılamayan dersi sayar."""
    z04, z05, lab = okul(panel, tahta)
    siniflar = [("c1", "9/A", "9A", "r1"), ("c2", "9/B", "9B", "r4")]
    bayt = asc_xml([kart("L1", 0, 1, "r3"), kart("L2", 0, 2, "r3")], [ders("L1", "c1"), ders("L2", "c2")], siniflar=siniflar)
    yukle_asc(panel, bayt)
    assert "Spor Salonu" not in panel.get("/program/aktar?adim=esleme").text
    yanit = esle(panel, kendi_derslik_formu="1", kendi_derslik="1")
    assert yanit.headers["location"].startswith("/program/aktar?adim=esleme")
    assert ileti(yanit) == (f"“{AD}” açıldı: eşleme listesine tahtası bulunamayan 1 derslik eklendi. Tahtasını seçin ya da "
                            "olduğu gibi bırakıp önizlemeye geçin.")  # fmt: skip
    sayfa = panel.get("/program/aktar?adim=esleme").text
    assert "Spor Salonu" in sayfa and "checked" in kutu(sayfa)
    assert esle(panel, kendi_derslik_formu="1", kendi_derslik="1").headers["location"] == "/program/aktar?adim=onizleme"
    onizleme = panel.get("/program/aktar?adim=onizleme").text
    assert "açık: 1 ders saati sınıfın kendi dersliğinde de sayıldı · 1 ders saati yazılamadı" in onizleme
    # tahtası seçilince o da yazılır
    with vt.islem() as b:
        derslikler = program_aktar.coz(b, vt.ayar_al(b, "program_onizleme")["veri"])["cozum"]["eslesme"]["derslik"]
    n = next(i for i, e in enumerate(derslikler) if e["ad"].startswith("Spor Salonu"))
    esle(panel, kendi_derslik_formu="1", kendi_derslik="1", **{f"d_{n}": str(z05)})
    panel.post("/program/aktar/onayla", data={"onizleme": onizleme_kimligi()})
    assert dersler_(lab) == {(0, 1, "9/A"), (0, 2, "9/B")} and dersler_(z04) == {(0, 1, "9/A")} and dersler_(z05) == {(0, 2, "9/B")}


def test_panel_kutu_yalniz_asc_kaynaginda(uygulama, panel, tahta, saat, monkeypatch):
    okul(panel, tahta)
    assert "kendi_derslik" not in panel.get("/program/aktar").text  # kaynak adımında yok
    # şablon (CSV): eşleme adımı açık, kutu yok; sahte alanlar okunmaz
    yukle_tablo(panel, "derslik;gun;ders;sube\nZ-04;Pzt;1;9/A\nOlmayan Derslik;Pzt;2;9/A\n")
    sayfa = panel.get("/program/aktar?adim=esleme").text
    assert 'action="/program/aktar/esle"' in sayfa and "kendi_derslik" not in sayfa and AD not in sayfa
    esle(panel, kendi_derslik_formu="1", kendi_derslik="1")
    assert "kendi_derslik" not in secimler() and "kendi-derslik-ozet" not in panel.get("/program/aktar?adim=onizleme").text
    with vt.islem() as b:
        sonuc = program_aktar.coz(b, vt.ayar_al(b, "program_onizleme")["veri"])
    assert sonuc["kendi_derslik"] is None and "secenekler" not in sonuc["cozum"]
    panel.post("/program/aktar/onayla", data={"onizleme": onizleme_kimligi()})
    assert secenek_satirlari() == []
    # e-Okul raporu: kutu yok
    monkeypatch.setattr(eokul_program, "matris_oku", lambda bayt: rapor_matrisi(UC_BLOK))
    panel.post("/program/aktar/eokul", files={"dosya": ("OOK11002_R01.XLS", eokul.OLE2 + b"\x00" * 64, "application/vnd.ms-excel")})
    sayfa = panel.get("/program/aktar?adim=esleme").text
    assert 'action="/program/aktar/esle"' in sayfa and "kendi_derslik" not in sayfa and AD not in sayfa
    # aSc'de var
    yukle_asc(panel)
    assert 'name="kendi_derslik" value="1"' in panel.get("/program/aktar?adim=esleme").text


def test_panel_idareci_secenegi_degistiremez(uygulama, panel, tahta, saat):
    okul(panel, tahta)
    yukle_asc(panel)
    kimlik_ = onizleme_kimligi()
    kullanici_ekle(panel, "idareci1")
    gir(panel, "idareci1")
    yanit = panel.post("/program/aktar/esle", data={"onizleme": kimlik_, "kendi_derslik_formu": "1", "kendi_derslik": "1"})
    assert "yönetici yetkisi" in ileti(yanit) and "kendi_derslik" not in secimler()
