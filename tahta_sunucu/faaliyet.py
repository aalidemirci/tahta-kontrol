"""Faaliyet bildirimi (0.27.0, kural 44; FastAPI'siz): mazeret/izin kaydı olan öğrenci sınıfın tahtasında görünür.

Kullanıcı kararı (15.12.2026): "öğrencinin hangi sürelerde faaliyette olduğu tahtada görünebilir; özel nitelikli bir
kişisel veri değil". Tahtaya mazeret TÜRÜ gitmez, yalnız iki etiket gider:
  gorevli  → "Görevli"
  izinli, raporlu, mazeretli → "İzinli"   (raporlu sağlık verisidir; tahtada ayırt edilmez)
Dayanak, tarih aralığı, kaydı giren, geçmiş gün tahtaya gitmez.

İki yerde görünür:
  1. Ders başında köşe bildirimi: `ajan_gorunumu` her /ajan/bekle yanıtında yeniden hesaplanır (durumdur, komut
     değil); yalnız dersin ilk PENCERE_SN saniyesinde ve yalnız tahtanın şubelerinin o anki dersi için doludur.
  2. Yoklama listesi: `liste_turleri` /ajan/yoklama/liste yanıtının `faaliyet` alanını üretir.
Ayar (`faaliyet_bildirimi`) varsayılan KAPALIDIR; kapalıyken iki yolda da mazeret tablosu OKUNMAZ.
"""

from __future__ import annotations

from datetime import datetime

from . import acil, maske, metin, program, vt
from . import yoklama as yk
from . import yoklama_defter as yd

AYAR_ANAHTARI = "faaliyet_bildirimi"
YETENEK = "faaliyet"  # ajandaki servis.YETENEKLER ile aynı ad (test karşılaştırır)
NOBETCI = "fb_formu"
ISLEM_ADI = "Faaliyet bildirimi ayarı kaydedildi"
PENCERE_SN = 600  # ders başından itibaren bildirimin tahtaya gittiği süre
OGRENCI_EN_COK = 12  # ders başına bildirimdeki öğrenci (ajandaki faaliyet.OGRENCI_EN_COK ile aynı)
DERS_EN_COK = 4  # aynı anda bildirilen ders saati (ajandaki faaliyet.DERS_EN_COK ile aynı)
TURLER = ("gorevli", "izinli")
ETIKETLER = {"gorevli": "Görevli", "izinli": "İzinli"}


def ayar_al(b) -> bool:
    return vt.ayar_al(b, AYAR_ANAHTARI) is True


def ayar_coz(form) -> bool:
    """Nöbetçi yoksa ValueError: işaretsiz kutu "kapalı" sayılıp ayar ezilmesin (0.16.0 tuzağı)."""
    if not form.get(NOBETCI):
        raise ValueError("Ayar formu eksik geldi; sayfayı yenileyip yeniden deneyin.")
    return form.get("fb_acik") == "1"


def tahta_turu(tur: str) -> str | None:
    """Mazeret türünün tahtadaki karşılığı; iptal ve bilinmeyen tür None."""
    if tur == "gorevli":
        return "gorevli"
    if tur in yk.MAZERET_TURLERI:
        return "izinli"
    return None


def ogrenci_turleri(b, ogrenci_idleri, tarih: str, ders_no: int, devre: str | None) -> dict[int, str]:
    """{öğrenci kimliği: "gorevli" | "izinli"} — o gün ve ders saatini kapsayan geçerli mazeret. Görevli önce gelir."""
    idler = sorted({int(i) for i in ogrenci_idleri})
    sonuc: dict[int, str] = {}
    for parca in range(0, len(idler), 500):
        dilim = idler[parca : parca + 500]
        isaret = ",".join("?" * len(dilim))
        for m in b.execute(
            f"SELECT ogrenci_id, bas_tarih, bit_tarih, ders_bas, ders_bit, devre, tur FROM yoklama_mazeret "
            f"WHERE ogrenci_id IN ({isaret}) AND bas_tarih <= ? AND bit_tarih >= ? AND tur != ?",
            (*dilim, tarih, tarih, yk.MAZERET_IPTAL),
        ):
            tur = tahta_turu(m["tur"])
            if tur and yd.mazeret_kapsar(m, tarih, ders_no, devre) and sonuc.get(m["ogrenci_id"]) != "gorevli":
                sonuc[m["ogrenci_id"]] = tur
    return sonuc


def liste_turleri(b, ogrenciler, tarih: str, sube: str, ders_no: int) -> list[dict]:
    """/ajan/yoklama/liste için [{"id","tur"}]; ayar kapalıysa [] (tablo okunmaz)."""
    if not ayar_al(b) or not ogrenciler:
        return []
    gun = datetime.fromisoformat(tarih).date()
    devre = yk.sube_devresi(b, program.gun_plani(b, gun), sube)
    turler = ogrenci_turleri(b, [o["id"] for o in ogrenciler], tarih, ders_no, devre)
    return [{"id": o["id"], "tur": turler[o["id"]]} for o in ogrenciler if o["id"] in turler]


def _tahta_subeleri(b, tahta, an_dt) -> list[str]:
    subeler = [s for ham in str(tahta["subeler"] or "").split(",") if (s := metin.sube_duzelt(ham))]
    simdiki = program.simdiki_ders(b, tahta, an_dt)
    if simdiki and (s := metin.sube_duzelt(simdiki["sube"] or "")) and s not in subeler:
        subeler.append(s)
    return subeler


def ajan_gorunumu(b, tahta, an: int) -> list[dict]:
    """Ders başında tahtaya giden liste: [{"anahtar","sube","ders_no","kalan_sn","ogrenciler":[{"etiket","tur"}]}].

    Boş liste de bir durumdur (ajan bildirimini kaldırır). Ayar ya da yoklama kapalıyken mazeret tablosu okunmaz.
    Yalnız tahtanın şubelerinin, ders başından itibaren PENCERE_SN içindeki dersi; öğrenci sırası okul numarasıdır.
    """
    if not ayar_al(b) or not yk.etkin(b):
        return []
    an_dt = datetime.fromtimestamp(an, program.ISTANBUL)
    gun = an_dt.date()
    plan = program.gun_plani(b, gun)
    if plan.get("tatil") or not plan.get("dersler"):
        return []
    tarih = gun.isoformat()
    maske_ = None
    sonuc = []
    for sube in _tahta_subeleri(b, tahta, an_dt):
        devre = yk.sube_devresi(b, plan, sube)
        if devre is None:
            continue
        ders = next((d for d in yk.devre_saatleri(plan, devre) if d["bas"] <= an < min(d["bas"] + PENCERE_SN, d["bit"])), None)
        if ders is None:
            continue
        ogrenciler = yk.ogrenci_sirala(sorted(yk.sube_ogrencileri(b, sube), key=lambda o: o["id"]))
        turler = ogrenci_turleri(b, [o["id"] for o in ogrenciler], tarih, ders["ders_no"], devre)
        if not turler:
            continue
        if maske_ is None:
            maske_ = yk.ayar_al(b)["maske"]
        etiketler = maske.sinif_etiketleri(ogrenciler, maske_)
        secilen = [o for o in ogrenciler if o["id"] in turler]
        sonuc.append({
            "anahtar": f"{tarih}:{devre}:{sube}:{ders['ders_no']}",
            "sube": sube,
            "ders_no": ders["ders_no"],
            "kalan_sn": min(ders["bas"] + PENCERE_SN, ders["bit"]) - an,
            "ogrenciler": [{"etiket": etiketler[o["id"]], "tur": turler[o["id"]]} for o in secilen[:OGRENCI_EN_COK]],
            "fazla": max(0, len(secilen) - OGRENCI_EN_COK),
        })
        if len(sonuc) >= DERS_EN_COK:
            break
    return sonuc


def yetenekli(tahta) -> bool:
    return YETENEK in acil.yetenekler(tahta)


def ozet(acik: bool) -> str:
    return "açık" if acik else "kapalı"
