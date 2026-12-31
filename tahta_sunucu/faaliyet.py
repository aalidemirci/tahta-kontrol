"""Faaliyet bildirimi (0.27.0, kural 44; FastAPI'siz): mazeret/izin kaydı olan öğrenci sınıfın tahtasında görünür.

Kullanıcı kararı (15.12.2026): "öğrencinin hangi sürelerde faaliyette olduğu tahtada görünebilir; özel nitelikli bir
kişisel veri değil". Tahtaya mazeret TÜRÜ gitmez, yalnız iki etiket gider:
  gorevli  → "Görevli"
  izinli, mazeretli → "İzinli"   (raporlu öğrenci de "izinli" girilir; ayrı tür yoktur, kural 35)
Dayanak, tarih aralığı, kaydı giren, geçmiş gün tahtaya gitmez.

İki yerde görünür:
  1. Köşe bildirimi: `ajan_gorunumu` her /ajan/bekle yanıtında yeniden hesaplanır (durumdur, komut değil); yalnız
     tahtanın şubelerinin o anki dersi için doludur. 0.28.0 (kullanıcı isteği 16.12.2026): `faaliyet_ders` yeteneğini
     bildiren ajana liste BÜTÜN DERS boyunca gider (öğretmen yüzer düğmeden açar); `bildir` yalnız dersin ilk
     PENCERE_SN saniyesinde True'dur (bildirim kendiliğinden yalnız ders başında açılır). Eski ajana eskisi gibi
     yalnız ilk PENCERE_SN.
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
DERS_YETENEGI = "faaliyet_ders"  # 0.28.0: liste bütün ders boyunca + `bildir` alanı
NOBETCI = "fb_formu"
ISLEM_ADI = "Faaliyet bildirimi ayarı kaydedildi"
PENCERE_SN = 600  # ders başından itibaren bildirimin kendiliğinden açıldığı süre (eski ajana listenin gittiği süre)
KALAN_EN_COK_SN = 7200  # bir öğenin tahtada kalabileceği en uzun süre (ajandaki faaliyet.KALAN_EN_COK_SN ile aynı)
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


def ajan_gorunumu(b, tahta, an: int, butun_ders: bool = False) -> list[dict]:
    """Tahtaya giden liste: [{"anahtar","sube","ders_no","kalan_sn","ogrenciler":[{"etiket","tur"}],"fazla"(,"bildir")}].

    Boş liste de bir durumdur (ajan bildirimini kaldırır). Ayar ya da yoklama kapalıyken mazeret tablosu okunmaz.
    Yalnız tahtanın şubelerinin o anki dersi; öğrenci sırası okul numarasıdır. `butun_ders` yanlışsa (eski ajan) yalnız
    ders başından itibaren PENCERE_SN; doğruysa ders bitene kadar ve öğede `bildir` (ilk PENCERE_SN içinde mi) vardır.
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
        ders = next((d for d in yk.devre_saatleri(plan, devre) if d["bas"] <= an < _bitis(d, butun_ders)), None)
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
        oge = {
            "anahtar": f"{tarih}:{devre}:{sube}:{ders['ders_no']}",
            "sube": sube,
            "ders_no": ders["ders_no"],
            "kalan_sn": min(_bitis(ders, butun_ders) - an, KALAN_EN_COK_SN),
            "ogrenciler": [{"etiket": etiketler[o["id"]], "tur": turler[o["id"]]} for o in secilen[:OGRENCI_EN_COK]],
            "fazla": max(0, len(secilen) - OGRENCI_EN_COK),
        }
        if butun_ders:
            oge["bildir"] = an < ders["bas"] + PENCERE_SN
        sonuc.append(oge)
        if len(sonuc) >= DERS_EN_COK:
            break
    return sonuc


def _bitis(ders, butun_ders: bool) -> int:
    return ders["bit"] if butun_ders else min(ders["bas"] + PENCERE_SN, ders["bit"])


def yetenekli(tahta) -> bool:
    return YETENEK in acil.yetenekler(tahta)


def ozet(acik: bool) -> str:
    return "açık" if acik else "kapalı"
