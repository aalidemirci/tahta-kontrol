"""Duyuru metninin biçimi (0.25.0): küçük, kapalı bir işaret dili. YALNIZ standart kitaplık (saf; test edilir).

Sunucu da BU modülü kullanır (`tahta_sunucu` paketi `tahta_ajan`'ı içe aktarır): panel önizlemesi, eski ajana giden
düz metin ve tahtadaki görünüm aynı çözücüden çıkar. İkinci bir çözücü (JavaScript dahil) yazılmaz.

İşaretler (satır içi, aynı satırda açılıp kapanır; açılmayan işaret düz yazıdır):
    **kalın**   *italik*   ==vurgu==   (iç içe olabilir: **kalın *ve italik***)
Satır başında:
    ## Ara başlık     (bir, iki ya da üç #, ardından boşluk)
    - madde           ("- " ya da "• ")
Ters bölü işareti düz yazdırır: \\*  \\=  \\#  \\-  \\\\

Çıktı yapısı (`coz`): blok listesi; blok {"tur": "p" | "baslik" | "madde" | "bos", "parcalar": [[metin, bayrak]]},
bayrak "k" (kalın), "i" (italik), "v" (vurgu) harflerinden oluşan dize (sıra sabit: k, i, v). Ardışık boş satırlar
tek "bos" bloğudur; baştaki ve sondaki boş satırlar atılır.

Pango çıktısı (`pango`) her metni kaçırır: kullanıcının yazdığı `<`, `&` biçim etiketi olarak ASLA yorumlanmaz.
"""

from __future__ import annotations

import re

# Ters bölüyle düz yazılan karakterler için Özel Kullanım Alanı yer tutucuları (girdideki aynı karakterler atılır).
_KACIS = {"*": "\ue000", "=": "\ue001", "\\": "\ue002", "#": "\ue003", "-": "\ue004", "•": "\ue005"}
_GERI = {v: k for k, v in _KACIS.items()}
_YER_TUTUCU = re.compile("[\ue000-\ue005]")
_KACIS_DESENI = re.compile(r"\\([*=\\#\-•])")
_BASLIK = re.compile(r"^#{1,3}[ \t]+(\S.*)$")
_MADDE = re.compile(r"^[-•][ \t]+(\S.*)$")
# Soldaki eşleşme kazanır; aynı yerde "**" önce denenir. İçerik boşlukla başlamaz/bitmez (2 * 3 * 4 düz kalır).
_SATIR_ICI = re.compile(
    r"\*\*(?=\S)(?P<k>.+?)(?<=\S)\*\*(?!\*)"
    r"|==(?=\S)(?P<v>.+?)(?<=\S)=="
    r"|(?<!\*)\*(?=[^\s*])(?P<i>.+?)(?<=[^\s*])\*(?!\*)"
)
BAYRAK_SIRASI = "kiv"
DERINLIK_EN_COK = 6  # iç içe işaret sınırı (kötü niyetli girdi özyinelemeyi uzatmasın)
VURGU_RENGI = re.compile(r"^#[0-9a-fA-F]{6}$")


def _geri(metin: str) -> str:
    return _YER_TUTUCU.sub(lambda e: _GERI[e.group(0)], metin)


def _bayrak(var: str, ek: str) -> str:
    return "".join(b for b in BAYRAK_SIRASI if b in var or b in ek)


def _satir_ici(metin: str, bayrak: str = "", derinlik: int = 0) -> list[list[str]]:
    if derinlik >= DERINLIK_EN_COK:
        return [[metin, bayrak]] if metin else []
    sonuc: list[list[str]] = []
    konum = 0
    for eslesme in _SATIR_ICI.finditer(metin):
        if eslesme.start() > konum:
            sonuc.append([metin[konum : eslesme.start()], bayrak])
        tur = eslesme.lastgroup
        sonuc.extend(_satir_ici(eslesme.group(tur), _bayrak(bayrak, tur), derinlik + 1))
        konum = eslesme.end()
    if konum < len(metin):
        sonuc.append([metin[konum:], bayrak])
    return sonuc


def _birlestir(parcalar: list[list[str]]) -> list[list[str]]:
    sonuc: list[list[str]] = []
    for metin, bayrak in parcalar:
        metin = _geri(metin)
        if not metin:
            continue
        if sonuc and sonuc[-1][1] == bayrak:
            sonuc[-1][0] += metin
        else:
            sonuc.append([metin, bayrak])
    return sonuc


def coz(metin) -> list[dict]:
    """Biçimli metni bloklara çözer (yukarıdaki yapı). Hata fırlatmaz; dize olmayan girdi boş liste verir."""
    if not isinstance(metin, str):
        return []
    metin = _YER_TUTUCU.sub("", metin.replace("\r\n", "\n").replace("\r", "\n"))
    metin = _KACIS_DESENI.sub(lambda e: _KACIS[e.group(1)], metin)
    bloklar: list[dict] = []
    for ham in metin.split("\n"):
        satir = ham.rstrip()
        if not satir.strip():
            if bloklar and bloklar[-1]["tur"] != "bos":
                bloklar.append({"tur": "bos", "parcalar": []})
            continue
        if eslesme := _BASLIK.match(satir.lstrip()):
            tur, icerik = "baslik", eslesme.group(1)
        elif eslesme := _MADDE.match(satir.lstrip()):
            tur, icerik = "madde", eslesme.group(1)
        else:
            tur, icerik = "p", satir
        parcalar = _birlestir(_satir_ici(icerik))
        if parcalar:
            bloklar.append({"tur": tur, "parcalar": parcalar})
    while bloklar and bloklar[-1]["tur"] == "bos":
        bloklar.pop()
    return bloklar


def duz(metin) -> str:
    """İşaretleri atılmış düz metin (eski ajan, panel listesi, işlem kaydı): madde "• " ile, başlık yalın satır."""
    satirlar = []
    for blok in coz(metin):
        yazi = "".join(p[0] for p in blok["parcalar"])
        satirlar.append("• " + yazi if blok["tur"] == "madde" else yazi)
    return "\n".join(satirlar)


def bicimli_mi(metin) -> bool:
    """Metinde düz metinden farklı görünecek bir biçim var mı (madde, başlık ya da satır içi işaret)."""
    return any(blok["tur"] in ("baslik", "madde") or any(p[1] for p in blok["parcalar"]) for blok in coz(metin))


_SATIR_BASI_ISARET = re.compile(r"^([ \t]*)([#\-•])", re.MULTILINE)


def kacir(metin) -> str:
    """Düz metni işaretlere karşı kaçırır: `coz` sonucu metnin AYNISINI düz yazar (eski, biçimsiz yayın için)."""
    if not isinstance(metin, str):
        return ""
    metin = re.sub(r"([\\*=])", r"\\\1", metin)
    return _SATIR_BASI_ISARET.sub(lambda e: e.group(1) + "\\" + e.group(2), metin)


def _kacir(metin: str) -> str:
    return metin.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def pango(metin, vurgu: str = "") -> str:
    """Pango işaretlemesi (GTK etiketi `set_markup`). Bütün metin kaçırılır; vurgu rengi yalnız #rrggbb ise kullanılır
    (değilse vurgu kalın yazılır)."""
    renk = vurgu if isinstance(vurgu, str) and VURGU_RENGI.match(vurgu) else ""
    satirlar = []
    for blok in coz(metin):
        parcalar = []
        for yazi, bayrak in blok["parcalar"]:
            parca = _kacir(yazi)
            if "i" in bayrak:
                parca = f"<i>{parca}</i>"
            if "k" in bayrak:
                parca = f"<b>{parca}</b>"
            if "v" in bayrak:
                parca = f'<span foreground="{renk}">{parca}</span>' if renk else f"<b>{parca}</b>"
            parcalar.append(parca)
        icerik = "".join(parcalar)
        if blok["tur"] == "baslik":
            icerik = f'<span size="larger" weight="bold">{icerik}</span>'
        elif blok["tur"] == "madde":
            icerik = "•  " + icerik
        satirlar.append(icerik)
    return "\n".join(satirlar)
