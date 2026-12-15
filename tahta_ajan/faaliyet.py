"""Faaliyet bildirimi (0.27.0, kural 44; saf, yalnız standart kitaplık).

Sunucudan gelen `ayar.faaliyet` listesinin izinli alanları ve ekrandaki metin. Liste yalnız servis belleğindedir
(durum.json, günlük, tanılama yok); süresi `kalan_sn` ile monotonik saatte dolar. Tahtada yalnız iki etiket vardır:
"Görevli" ve "İzinli" (mazeret türü, dayanak, tarih tahtaya gelmez).
"""

from __future__ import annotations

import re

OGRENCI_EN_COK = 12  # sunucudaki faaliyet.OGRENCI_EN_COK ile aynı (test karşılaştırır)
DERS_EN_COK = 4  # sunucudaki faaliyet.DERS_EN_COK ile aynı
ETIKET_EN_UZUN = 40  # yoklama listesindeki etiket sınırı
SUBE_EN_UZUN = 20
KALAN_EN_COK_SN = 600  # sunucudaki faaliyet.PENCERE_SN
ETIKETLER = {"gorevli": "Görevli", "izinli": "İzinli"}
_ON_BIR_HANE = re.compile(r"\d{11}")


def _metin(deger, sinir: int) -> str:
    if not isinstance(deger, str):
        return ""
    deger = " ".join(deger.split())
    if _ON_BIR_HANE.search(deger):  # T.C. kimlik numarasına benzeyen metin hiç gösterilmez
        return ""
    return deger[:sinir]


def coz(deger) -> list[dict]:
    """[{"anahtar","sube","ders_no","kalan_sn","ogrenciler":[{"etiket","tur"}],"fazla"}]; bozuk öğe atılır."""
    sonuc: list[dict] = []
    for oge in deger if isinstance(deger, list) else []:
        if len(sonuc) >= DERS_EN_COK:
            break
        if not isinstance(oge, dict):
            continue
        anahtar = _metin(oge.get("anahtar"), 60)
        sube = _metin(oge.get("sube"), SUBE_EN_UZUN)
        ders_no, kalan = oge.get("ders_no"), oge.get("kalan_sn")
        if not anahtar or not sube or not isinstance(ders_no, int) or isinstance(ders_no, bool) or not 1 <= ders_no <= 20:
            continue
        if not isinstance(kalan, (int, float)) or isinstance(kalan, bool) or kalan <= 0:
            continue
        ogrenciler = []
        for o in oge.get("ogrenciler") if isinstance(oge.get("ogrenciler"), list) else []:
            if len(ogrenciler) >= OGRENCI_EN_COK:
                break
            if isinstance(o, dict) and o.get("tur") in ETIKETLER and (etiket := _metin(o.get("etiket"), ETIKET_EN_UZUN)):
                ogrenciler.append({"etiket": etiket, "tur": o["tur"]})
        if not ogrenciler:
            continue
        fazla = oge.get("fazla")
        fazla = fazla if isinstance(fazla, int) and not isinstance(fazla, bool) and 0 < fazla < 1000 else 0
        sonuc.append({"anahtar": anahtar, "sube": sube, "ders_no": ders_no, "kalan_sn": min(float(kalan), KALAN_EN_COK_SN),
                      "ogrenciler": ogrenciler, "fazla": fazla})  # fmt: skip
    return sonuc


def liste_coz(deger, kimlikler) -> dict[int, str]:
    """/ajan/yoklama/liste yanıtının `faaliyet` alanı: {öğrenci kimliği: "gorevli" | "izinli"} (yalnız listedekiler)."""
    sonuc: dict[int, str] = {}
    for oge in deger if isinstance(deger, list) else []:
        if isinstance(oge, dict) and oge.get("id") in kimlikler and oge.get("tur") in ETIKETLER:
            sonuc[oge["id"]] = oge["tur"]
    return sonuc


def bildirim_metni(dersler: list[dict]) -> str:
    """Köşe bildiriminin metni: ders başına bir başlık satırı, her etiket için bir satır."""
    satirlar = []
    for d in dersler:
        satirlar.append(f"{d['sube']} · {d['ders_no']}. ders")
        for tur, ad in ETIKETLER.items():
            adlar = [o["etiket"] for o in d["ogrenciler"] if o["tur"] == tur]
            if adlar:
                satirlar.append(f"{ad}: " + ", ".join(adlar))
        if d.get("fazla"):
            satirlar.append(f"ve {d['fazla']} öğrenci daha")
    return "\n".join(satirlar)


def imza(dersler: list[dict]) -> str:
    """Bildirimin kimliği: aynı ders saatleri için bir kez gösterilir."""
    return "|".join(sorted(d["anahtar"] for d in dersler))
