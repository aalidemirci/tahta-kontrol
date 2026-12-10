"""Kilit ekranında sayaçlar (0.26.0, kural 43; tasarım §6.2). FastAPI'siz.

İki tür sunucuda tutulur:
- `gun`: bir sınava ya da tarihe kalan gün ("TYT · 183 gün"). Tarih idarece girilir; program sınav tarihi YAZMAZ.
- `deneme`: panelden başlatılan deneme sınavı süresi; tahtada tam ekran büyük sayaç.

Hedef kayıtta çözülür ve `sayac_tahta`'ya yazılır. Tahtaya giden görünüm DURUMDUR: her `/ajan/bekle` yanıtında
yeniden hesaplanır (`gun_gorunumu`, `deneme_gorunumu`); yalnız `sayac` yeteneğini bildiren ajana gider.
Tahtada öğretmenin başlattığı süre sayacı burada yoktur (yalnız ajan belleğinde).
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from . import hedef, vt, zamanlama
from .zamanlama import ISTANBUL

YETENEK = "sayac"
HAZIR_ADLAR = ("TYT", "AYT", "YDT", "LGS", "MSÜ")
AD_EN_UZUN = 40
GUN_EN_COK = 3  # tahtada aynı anda gösterilen gün sayacı
GUN_UZAK_EN_COK = 3 * 366  # en çok ~3 yıl sonrası
DENEME_SURE_DK = (1, 300)
DENEME_ILERI_EN_COK = 24 * 3600  # başlangıç en çok 24 saat sonrası
AYAR = "sayac"
VARSAYILAN_AYAR = {"gun": True, "deneme": True}


def ayar_al(b) -> dict:
    ham = vt.ayar_al(b, AYAR) or {}
    return {a: bool(ham.get(a, v)) if isinstance(ham, dict) else v for a, v in VARSAYILAN_AYAR.items()}


def ayar_coz(form) -> dict:
    """Ayar formu: nöbetçi `sayac_formu` yoksa ValueError (işaretsiz kutu "kapalı" sayılıp ayar ezilmesin)."""
    if not form.get("sayac_formu"):
        raise ValueError("Ayar formu eksik geldi; sayfayı yenileyip yeniden deneyin.")
    return {a: form.get(f"sayac_{a}") == "1" for a in VARSAYILAN_AYAR}


def ad_coz(form) -> str:
    """Hazır ad (TYT …) ya da `ad_serbest`. T.C. kimlik numarasına benzeyen sayı reddedilir."""
    secim = str(form.get("ad_secim") or "").strip()
    ad = secim if secim in HAZIR_ADLAR else str(form.get("ad_serbest") or "").strip()
    ad = " ".join(ad.split())
    if not ad:
        raise ValueError("Sayacın adını seçin ya da yazın.")
    if len(ad) > AD_EN_UZUN:
        raise ValueError(f"Sayacın adı en çok {AD_EN_UZUN} karakter olabilir.")
    from . import guvenlik

    if guvenlik.tc_kimlik_var(ad):
        raise ValueError("Ad T.C. kimlik numarasına benzeyen bir sayı içeriyor.")
    return ad


def bugun(simdi: int | None = None) -> date:
    an = datetime.now(ISTANBUL) if simdi is None else datetime.fromtimestamp(simdi, ISTANBUL)
    return an.date()


def gun_tarihi_coz(form, simdi: int) -> str:
    gun = zamanlama.tarih_coz(form.get("tarih"), "Sayacın tarihini seçin.")
    if gun < bugun(simdi):
        raise ValueError("Geçmiş bir tarih seçilemez.")
    if (gun - bugun(simdi)).days > GUN_UZAK_EN_COK:
        raise ValueError("Tarih en çok üç yıl sonrası olabilir.")
    return gun.isoformat()


def deneme_coz(form, simdi: int) -> tuple[int, int]:
    """Deneme formu → (başlangıç, bitiş) epoch. Başlangıç "hemen" ya da bugün/yarın bir saat."""
    try:
        sure = int(str(form.get("sure_dk") or "").strip())
    except ValueError as hata:
        raise ValueError("Süreyi dakika olarak yazın.") from hata
    if not DENEME_SURE_DK[0] <= sure <= DENEME_SURE_DK[1]:
        raise ValueError(f"Süre {DENEME_SURE_DK[0]}–{DENEME_SURE_DK[1]} dakika olmalı.")
    if str(form.get("baslangic") or "hemen") == "saat":
        saat = zamanlama.saat_coz(form.get("bas_saat"), "Başlangıç saatini seçin.")
        bas = zamanlama.an_hesapla(bugun(simdi), saat)
        if bas < simdi - 60:  # bugünün geçmiş saati → yarın
            bas = zamanlama.an_hesapla(bugun(simdi) + timedelta(days=1), saat)
        if bas - simdi > DENEME_ILERI_EN_COK:
            raise ValueError("Başlangıç en çok 24 saat sonrası olabilir.")
    else:
        bas = simdi
    return bas, bas + sure * 60


def ekle(b, *, tur: str, ad: str, temiz_hedef: dict, kullanici_id, simdi: int, tarih: str | None = None,
         baslangic: int | None = None, bitis: int | None = None) -> tuple[int, list[int]]:  # fmt: skip
    """Sayacı yazar, hedefi çözüp `sayac_tahta`'ya yazar. Dönen: (kimlik, hedef tahta kimlikleri)."""
    imlec = b.execute(
        "INSERT INTO sayac (tur, ad, hedef_json, tarih, baslangic, bitis, olusturan, olusturma, uyandirildi) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (tur, ad, json.dumps(temiz_hedef, ensure_ascii=False), tarih, baslangic, bitis, kullanici_id, simdi,
         int(tur != "deneme" or (baslangic or 0) <= simdi)),
    )  # fmt: skip
    sayac_id = imlec.lastrowid
    idler = hedef_yaz(b, sayac_id, temiz_hedef)
    return sayac_id, idler


def hedef_yaz(b, sayac_id: int, temiz_hedef: dict) -> list[int]:
    b.execute("DELETE FROM sayac_tahta WHERE sayac_id = ?", (sayac_id,))
    idler = [t["id"] for t in hedef.coz(b, temiz_hedef)]
    b.executemany("INSERT INTO sayac_tahta (sayac_id, tahta_id) VALUES (?, ?)", [(sayac_id, i) for i in idler])
    return idler


def tahtalari(b, sayac_id: int) -> list[int]:
    return [s[0] for s in b.execute("SELECT tahta_id FROM sayac_tahta WHERE sayac_id = ?", (sayac_id,))]


def gun_gorunumu(b, tahta_id: int, simdi: int) -> dict:
    """`ayar.sayaclar`: {"liste": [{"id", "ad", "gun"}], "gecerli_sn"}; en yakın tarih önde, en çok GUN_EN_COK.
    `gun` 0 = bugün. Gün sayısı SUNUCU tarihinden; liste gece yarısında tahtada kalkar (`gecerli_sn`)."""
    gece_yarisi = datetime.combine(bugun(simdi) + timedelta(days=1), datetime.min.time(), ISTANBUL)
    gecerli = max(60, int(gece_yarisi.timestamp()) - simdi)
    if not ayar_al(b)["gun"]:
        return {"liste": [], "gecerli_sn": gecerli}
    bugun_ = bugun(simdi)
    satirlar = b.execute(
        "SELECT s.id, s.ad, s.tarih FROM sayac s JOIN sayac_tahta st ON st.sayac_id = s.id "
        "WHERE st.tahta_id = ? AND s.tur = 'gun' AND s.durum = 'etkin' AND s.gorunur = 1 AND s.tarih >= ? "
        "ORDER BY s.tarih, s.id LIMIT ?",
        (tahta_id, bugun_.isoformat(), GUN_EN_COK),
    ).fetchall()
    liste = [{"id": s["id"], "ad": s["ad"][:AD_EN_UZUN], "gun": (date.fromisoformat(s["tarih"]) - bugun_).days}
             for s in satirlar]  # fmt: skip
    return {"liste": liste, "gecerli_sn": gecerli}


def deneme_gorunumu(b, tahta_id: int, simdi: int) -> dict | None:
    """`ayar.deneme`: süren deneme {"id", "ad", "kalan_sn", "toplam_sn", "bitis_saati"} ya da None.
    Aynı tahtada birden çok varsa en son başlayan."""
    if not ayar_al(b)["deneme"]:
        return None
    s = b.execute(
        "SELECT s.id, s.ad, s.baslangic, s.bitis FROM sayac s JOIN sayac_tahta st ON st.sayac_id = s.id "
        "WHERE st.tahta_id = ? AND s.tur = 'deneme' AND s.durum = 'etkin' AND s.baslangic <= ? AND s.bitis > ? "
        "ORDER BY s.baslangic DESC, s.id DESC LIMIT 1",
        (tahta_id, simdi, simdi),
    ).fetchone()
    if not s:
        return None
    return {
        "id": s["id"],
        "ad": s["ad"][:AD_EN_UZUN],
        "kalan_sn": int(s["bitis"] - simdi),
        "toplam_sn": int(s["bitis"] - s["baslangic"]),
        "bitis_saati": datetime.fromtimestamp(s["bitis"], ISTANBUL).strftime("%H:%M"),
    }


def baslayanlar(b, simdi: int) -> list[int]:
    """Zamanlayıcı: saati gelen (ileri saatli) denemelerin hedef tahtaları; bir kez (`uyandirildi`)."""
    idler: set[int] = set()
    for s in b.execute(
        "SELECT id FROM sayac WHERE tur = 'deneme' AND durum = 'etkin' AND uyandirildi = 0 AND baslangic <= ?",
        (simdi,),
    ).fetchall():
        b.execute("UPDATE sayac SET uyandirildi = 1 WHERE id = ?", (s["id"],))
        idler.update(tahtalari(b, s["id"]))
    return sorted(idler)


def liste(b, simdi: int) -> dict:
    """Panel sayfası: gün sayaçları (yakın önde; geçenler sonda) ve denemeler (süren/bekleyen önde, son 20)."""
    bugun_ = bugun(simdi).isoformat()
    sayilar = {s[0]: s[1] for s in b.execute("SELECT sayac_id, COUNT(*) FROM sayac_tahta GROUP BY sayac_id")}
    gunler = []
    for s in b.execute("SELECT * FROM sayac WHERE tur = 'gun' AND durum = 'etkin' ORDER BY tarih < ?, tarih, id",
                       (bugun_,)):  # fmt: skip
        kalan = (date.fromisoformat(s["tarih"]) - date.fromisoformat(bugun_)).days
        gunler.append({"id": s["id"], "ad": s["ad"], "tarih": zamanlama.tarih_yaz(date.fromisoformat(s["tarih"])),
                       "tarih_iso": s["tarih"], "kalan": kalan, "gecti": kalan < 0, "gorunur": bool(s["gorunur"]),
                       "tahta_sayisi": sayilar.get(s["id"], 0), "hedef": _hedef_ozet(b, s["hedef_json"])})  # fmt: skip
    denemeler = []
    for s in b.execute("SELECT * FROM sayac WHERE tur = 'deneme' ORDER BY baslangic DESC, id DESC LIMIT 20"):
        if s["durum"] == "bitirildi":
            durum = "bitirildi"
        elif s["bitis"] <= simdi:
            durum = "bitti"
        elif s["baslangic"] > simdi:
            durum = "bekliyor"
        else:
            durum = "suruyor"
        denemeler.append({
            "id": s["id"], "ad": s["ad"], "durum": durum, "sure_dk": int((s["bitis"] - s["baslangic"]) // 60),
            "baslangic": zamanlama.an_yaz(s["baslangic"]), "bitis": zamanlama.an_yaz(s["bitis"]),
            "kalan_dk": max(0, int((s["bitis"] - simdi + 59) // 60)), "tahta_sayisi": sayilar.get(s["id"], 0),
            "hedef": _hedef_ozet(b, s["hedef_json"]),
        })  # fmt: skip
    return {"gunler": gunler, "denemeler": denemeler}


def _hedef_ozet(b, hedef_json: str) -> str:
    try:
        return hedef.ozet(b, hedef.dogrula(hedef_json))
    except ValueError:
        return "?"
