"""Tahtalardaki ETAP (işletim sistemi) güncellemesinin durumu (0.23.0, kullanıcı isteği 02.12.2026; kural 40).

Program ETAP'ı GÜNCELLEMEZ: tahtalar ve sunucu internete bu iş için çıkmaz (kural 1 ve 32 değişmedi). Güncellemeyi
ETAP'ın kendi araçları yapar (Pardus Güncelleyici; ETAP'ın dağıttığı `eta-unattended-upgrade`). Bu modül yalnız
ajanın bildirdiğini panel için süzer:

- `suruyor`: tahtada şu an paket kuruluyor; ajan kapatmayı/yeniden başlatmayı bitene dek bekletir; 30 dk dolarsa ya da acil/sınav başlarsa uygulamaz.
- `guc_bekliyor`: bekletilen eylem ("kapatma" | "yeniden başlatma").
- otomatik güncelleme kurulu/açık mı, en son güncelleme tarihi, paket listesinin yaşı, tahtanın KENDİ listesine göre
  bekleyen güncelleme sayısı, yarım kalmış kurulum, ETAP sürümü (base-files sürüm dizesinden).

Paket adı, dosya yolu, hata metni ajandan gelmez; gelen değerler burada yeniden doğrulanır (bilinmeyen atılır).
Bugün yalnız SORUNU (yarım kalmış kurulum) gösterir; gerisi tahta sayfasında ve Envanter'dedir.
"""

from __future__ import annotations

import datetime
import json
import re

from . import acil, ayar, vt

YETENEK = "etap_guncelleme"
OTO_ADI = {"acik": "açık", "kapali": "kapalı", "yok": "kurulu değil"}
GUC_ADI = {"kapat": "kapatma", "yeniden_baslat": "yeniden başlatma"}
LISTE_ESKI_SAAT = 7 * 24  # paket listesi bundan eskiyse "bekleyen" sayısı güncel olmayabilir
# Liste yaşının kaynağı (ajan): "damga" = son tazeleme anı; "depo" = listedeki en yeni depo yayını (tazeleme en geç
# o zamandan sonradır, yaş üst sınırdır). "Eski" uyarısı yalnız damgadan verilir: seyrek yayın yapan depoda her gün
# tazelenen liste de "eski" görünürdü.
LISTE_KAYNAKLARI = ("damga", "depo")
_TARIH = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ETAP = re.compile(r"etap(\d{1,3}(?:\.\d{1,3}){0,3})")
_PARDUS = re.compile(r"pardus(\d{1,3}(?:\.\d{1,3}){0,3})")
_YARIM_ON_SUZGEC = '%"yarim": true%'


def surum_coz(base_files) -> str:
    """base-files sürüm dizesinden okunur ad: "12.4+pardus23.4.3+etap23.4.3" → "ETAP 23.4.3"; ETAP eki yoksa
    "Pardus 23.4"; tanınmazsa ""."""
    if not isinstance(base_files, str) or len(base_files) > 80:
        return ""
    eslesme = _ETAP.search(base_files)
    if eslesme:
        return f"ETAP {eslesme[1]}"
    eslesme = _PARDUS.search(base_files)
    return f"Pardus {eslesme[1]}" if eslesme else ""


def _tarih(deger) -> str:
    """"2026-11-20" → "20.11.2026"; geçersizse ""."""
    if not isinstance(deger, str) or not _TARIH.match(deger):
        return ""
    try:
        return datetime.date.fromisoformat(deger).strftime("%d.%m.%Y")
    except ValueError:
        return ""


def _sayi(deger, en_cok: int) -> int | None:
    if isinstance(deger, bool) or not isinstance(deger, int) or not 0 <= deger <= en_cok:
        return None
    return deger


def tahta_durumu(durum, cevrimici: bool = True) -> dict | None:
    """Ajanın `etap_guncelleme` alanını panel için süzer; alan yoksa (eski ajan) None.

    Dönüş: {"suruyor", "guc_bekliyor" ("" | "kapatma" | "yeniden başlatma"), "okundu", "oto" ("" = okunamadı),
    "eta_oto", "son_guncelleme" ("gg.aa.yyyy" | ""), "liste_yasi_saat" (int | None), "liste_kaynak" ("damga" |
    "depo" | ""), "liste_eski", "bekleyen" (int | None), "yarim", "surum" ("ETAP 23.4.3" | "")}.
    `suruyor` ve `guc_bekliyor` "şu an" bilgisidir: çevrimdışı tahtada (son bildirimi eskidi) gösterilmez; öbür
    alanlar son bilinen değerdir."""
    ham = durum.get("etap_guncelleme") if isinstance(durum, dict) else None
    if not isinstance(ham, dict):
        return None
    yas = _sayi(ham.get("liste_yasi_saat"), 10**6)
    kaynak = ham.get("liste_kaynak") if ham.get("liste_kaynak") in LISTE_KAYNAKLARI else ""
    guc = ham.get("guc_bekliyor")
    oto = ham.get("oto")
    return {
        "suruyor": cevrimici and ham.get("suruyor") is True,
        "guc_bekliyor": GUC_ADI.get(guc, "") if cevrimici and isinstance(guc, str) else "",
        "okundu": ham.get("okundu") is True,
        "oto": OTO_ADI.get(oto, "") if isinstance(oto, str) else "",
        "eta_oto": ham.get("eta_oto") is True,
        "son_guncelleme": _tarih(ham.get("son_guncelleme")),
        "liste_yasi_saat": yas if kaynak else None,
        "liste_kaynak": kaynak if yas is not None else "",
        "liste_eski": kaynak == "damga" and yas is not None and yas > LISTE_ESKI_SAAT,
        "bekleyen": _sayi(ham.get("bekleyen"), 100_000),
        "yarim": ham.get("yarim") is True,
        "surum": surum_coz(ham.get("base_files")),
    }


def cevrimici_mi(tahta) -> bool:
    """`tahta` satırı çevrimiçi mi (web.tahta_gorunumu ile aynı ölçüt); `son_gorulme` sütunu yoksa True."""
    try:
        son = tahta["son_gorulme"]
    except (IndexError, KeyError):
        return True
    return bool(son) and vt.simdi() - son < ayar.CEVRIMICI_ESIK_SN


def tahta_satiri(tahta) -> dict | None:
    """Bir `tahta` satırının (durum_json) süzülmüş durumu; okunamazsa None."""
    try:
        durum = json.loads(tahta["durum_json"] or "{}")
    except (ValueError, TypeError):
        return None
    return tahta_durumu(durum, cevrimici_mi(tahta))


def yetenekli(tahta) -> bool:
    return YETENEK in acil.yetenekler(tahta)


def yarim_sayisi(b) -> int:
    """Onaylı tahtalardan yarım kalmış kurulum bildirenlerin sayısı. Bugün bunu /api/durum'da 4 sn'de bir çağırır:
    TEK sorgudur ve LIKE ön süzgeciyle yalnız aday satırlar çözülür (asıl karar JSON'dan;
    `test_bugun_sorgu_sayisi_tahta_ve_ogrenci_sayisindan_bagimsiz`)."""
    sayi = 0
    for t in b.execute(
        "SELECT durum_json FROM tahta WHERE durum = 'onayli' AND durum_json LIKE ?", (_YARIM_ON_SUZGEC,)
    ):
        d = tahta_satiri(t)
        if d and d["yarim"]:
            sayi += 1
    return sayi

