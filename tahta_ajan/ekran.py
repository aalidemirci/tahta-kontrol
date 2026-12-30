"""Ekran yardımcısı: kilit, duyuru, kapatma uyarısı, acil yayın, sınav ve gözetmen ekranlarını çizer.

Her masaüstü oturumunda (otomatik başlatma ile) kullanıcının yetkisiyle
çalışır; ne göstereceğini ajan servisinden yerel soket üzerinden öğrenir.
Servisle bağlantı koparsa pencere kapanır: yardımcı tek başına tahtayı
kilitli tutmaz.

Görünüm: her sayfanın üstünde okulun logosu ve adı olan bir bant durur. Renkler
sunucuda hesaplanır (okunurluk eşikleri orada tutturulur) ve servis üzerinden
hex olarak gelir; burada yalnız doğrulanıp GTK stiline yazılır. Logo baytları
servisten "marka" mesajıyla gelir; yüklenemezse ekran logosuz çalışır.

Acil yayın sayfası okulun renginden bağımsız sabit renklerle (acil kırmızı, tatbikat
kehribar) tam ekran çizilir; her şeyin üstündedir ve kilitli tahtada klavye kilidi sürer.

Sınav kipi (Aşama 4): giriş ekranı (maskeli oturma listesi, yalnız başlangıçtan önceki 10 dk),
sınav ekranı (büyük geri sayım, bitiş, kurallar) ve gözetmen sayfaları (kod, menü, yoklama
ızgarası). Hepsinde klavye ve fare pencereye bağlıdır; ortak kilit kodu kabul edilmez. Gözetmen
belirteci bu yardımcıya hiç gelmez; kod servise iletilir ve sunucuda doğrulanır.

Ders yoklaması (Aşama 5; 0.14.0'da yeniden): PIN sayfası (öğretmen kodu + PIN, tuş takımı); kaydırmasız seçim
görünümü (solda düzey, ortada şube ızgarası, sağda ders saatleri; şubeye tek dokunuşla liste); sınıf listesi
(sunucunun sırasıyla iki satırlı düğmeler: üstte numara + YOK/GEÇ, altta ad; alanı paylaşan ızgara, 56'dan
kalabalık listede sayfalar); onay ve ileti sayfaları. Dokunuş: var → yok → (devrenin ilk dersinde) geç → var.
Liste yalnız servisten gelen durum iletisinde ve düğmelerde durur; yoklama kapanınca düğmeler yok edilir.
Etiketi sunucu üretir (burada maske, kısaltma, sıralama yoktur). Yoklama belirteci
bu yardımcıya hiç gelmez; PIN servise iletilir, burada saklanmaz. Öncelik: acil > kapatma > temizlik >
gözetmen > yoklama > duyuru > sınav > kilit. Klavye kilidi yalnız tahta kilitliyse alınır.

USB anahtar (0.11.0): kilit ekranında anahtarın bilgi satırı ve "USB anahtarla aç" düğmesi, kilit açma PIN
sayfası (usb-pin), yoklama PIN sayfasının USB kipi (öğretmen kodu sorulmaz) ve köşede odak çalmayan küçük
bildirim penceresi (UsbBildirimi). Takılınca hiçbir tam ekran sayfa kendiliğinden açılmaz; anahtar dosyası ve
gizli değer bu yardımcıya hiç gelmez (yalnız rol, kısa ad, kod ve izinler).

Oturum temizliği (K7, 0.8.0): kapatma uyarısı sayfası 60 sn geri sayımlı temizlik uyarısı olarak da
kullanılır; servisin "pencereleri_kapat" isteğinde pencere kapatma ayrı süreçte yapılır
(sistem.pencereleri_kapat) ve yalnız sayılar servise döner.
"""

from __future__ import annotations

import base64
import json
import math
import os
import re
import socket
import sys
import threading
import time
from datetime import date

from . import (
    __version__,
    ayar,
    bicim,
    ekran_gunlugu,
    ekran_klavyesi,
    gorsel,
    sayac,
    sistem,
    usb_anahtar,
    video,
)
from .faaliyet import bildirim_metni as faaliyet_bildirim_metni
from .faaliyet import imza as faaliyet_imzasi
from .faaliyet import kendiliginden_acilir as faaliyet_kendiliginden
from .yoklama import SAYFA_BOYU as YOKLAMA_SAYFA_BOYU
from .yoklama import sayfa_dilimi as yoklama_sayfa_dilimi
from .yoklama import sonraki_durum
from .yoklama import yerlesim as yoklama_yerlesim

# Oturum temizliği uyarısı (K7): neyin yapılıp neye dokunulmadığı açıkça yazılır.
TEMIZLIK_UYARI_METNI = (
    "Gün sonu oturum temizliği: açık pencereler kapanır, tarayıcı oturumları ve çerezler silinir.\n"
    "Dosyalarınıza, tarayıcı geçmişine ve kayıtlı parolalara dokunulmaz.\n"
    "Tahtayı kullanıyorsanız Vazgeç düğmesine dokunun."
)
# ETAP güncellemesi sürerken bekletilen kapatma (0.23.0, kural 40): sayaç yok (bitişi bilinmez); Vazgeç kapatmayı
# iptal eder, güncellemeye dokunmaz. Yalnız tahta kilitli değilken çizilir (kilitli tahtada kilit ekranı kalır).
GUNCELLEME_BEKLEME_METNI = {
    "kapat": "Tahta güncelleme bitince kapanacak.",
    "yeniden_baslat": "Tahta güncelleme bitince yeniden başlayacak.",
}
GUNCELLEME_BEKLEME_EK = (
    "\nTahtayı kapatmayın, fişini çekmeyin. Tahtayı kullanıyorsanız Vazgeç düğmesine dokunun;"
    " tahta açık kalır."
)

# ---- ekran ölçeği (saf; test edilir) -----------------------------------------------------------
# Bütün piksel ölçüleri (yazı boyları, boşluklar, tuş takımı, düğmeler) 1920x1080 yatay ekran için
# yazılır ve pencerenin bulunduğu ekranın boyutuna göre orantılı büyütülür/küçültülür. Sabit piksel
# genişlik VERMEYİN: GtkStack en geniş sayfasına göre boyutlanır; bir sayfadaki tek bir sabit ölçü
# bütün pencereyi ekrandan taşırır (0.7.0'da 1280x800 ve 1366x768 ekranda kilit ekranı sağa kaydı).
OLCEK_TABAN_EN = 1920
OLCEK_TABAN_BOY = 1080
OLCEK_EN_AZ = 0.4  # 768 px'ten dar ekranda yazı okunmaz olmasın (sığmayan içerik kaydırılır)
OLCEK_EN_COK = 3.0


def ekran_olcegi(en: int, boy: int) -> float:
    """1920x1080 için yazılmış ölçülerin bu ekrandaki çarpanı.

    Yatay ekran 1920x1080'e, dikey (portre) ekran 1080x1920'ye göre ölçülür; iki eksenden küçük
    oran alınır ki hiçbir yönde taşmasın (4:3 ekranda genişlik, 16:10'da yükseklik belirler).
    Ekran boyu bilinmiyorsa 1.
    """
    if not en or not boy or en <= 0 or boy <= 0:
        return 1.0
    uzun, kisa = max(en, boy), min(en, boy)
    olcek = min(uzun / OLCEK_TABAN_EN, kisa / OLCEK_TABAN_BOY)
    return round(min(OLCEK_EN_COK, max(OLCEK_EN_AZ, olcek)), 4)


def dikey_mi(en: int, boy: int) -> bool:
    """Portre ekran: yan yana iki sütunlu sayfalar (kilit, kod ve PIN) alt alta dizilir."""
    return bool(en and boy) and 0 < en < boy


def olcekle(piksel: int, olcek: float) -> int:
    """Bir piksel ölçüsünü ölçekler. 0 ve eksi değerler (GTK'da -1 = "doğal boy") olduğu gibi kalır;
    artı bir ölçü en az 1 px olur (ince kenarlıklar kaybolmasın)."""
    if piksel <= 0:
        return piksel
    return max(1, round(piksel * olcek))


def olcekli_stil(stil: bytes, olcek: float) -> bytes:
    """CSS'teki bütün `<sayı>px` değerlerini ölçekler (yazı boyu, dolgu, kenarlık, harf aralığı)."""
    return re.sub(rb"(\d+)px", lambda m: b"%dpx" % olcekle(int(m.group(1)), olcek), stil)


def pencere_olcusu(taban_en: int, taban_boy: int, ekran_en: int, ekran_boy: int, olcek: float) -> tuple[int, int]:
    """Tam ekran olmayan pencere (arıza bildirimi): ölçekli taban boyu, ekranın %94 x %90'ını aşmaz."""
    en, boy = olcekle(taban_en, olcek), olcekle(taban_boy, olcek)
    if ekran_en > 0:
        en = min(en, int(ekran_en * 0.94))
    if ekran_boy > 0:
        boy = min(boy, int(ekran_boy * 0.90))
    return max(1, en), max(1, boy)


# Ölçüler, ağırlıklar ve boşluklar: renk YOK (renkler renk_stili() ile ayrı sağlayıcıda).
# Değerler 1920x1080 içindir; ekranda olcekli_stil() ile ekran ölçeğine çevrilerek yüklenir.
STIL_OLCU = b"""
#okul { font-size: 40px; font-weight: 600; }
#bant-sag { font-size: 26px; }
#ust-bant { padding: 28px 48px; border-bottom-width: 6px; border-bottom-style: solid; }
#logo-kutu { border-radius: 16px; padding: 10px; }
#saat { font-size: 132px; font-weight: 700; }
#tarih { font-size: 30px; }
#kilit-yazi { font-size: 30px; font-weight: 700; }
#kilit-kart { border-radius: 20px; padding: 28px; }
#kilit-bos { font-size: 44px; font-weight: 600; }
#kilit-alt { border-radius: 16px; padding: 14px 24px; }
#kilit-alt button { font-size: 26px; padding: 10px 28px; }
#ders-ozet { border-radius: 16px; padding: 16px 22px; }
#ders-cubuk trough, #ders-cubuk progress { min-height: 10px; border-radius: 5px; }
#gun-kart { border-radius: 16px; padding: 10px 12px; }
#gun-ad { font-size: 24px; font-weight: 700; }
#gun-sayi { font-size: 56px; font-weight: 800; }
#gun-alt { font-size: 22px; }
#tus-kart { border-radius: 24px; padding: 32px 40px; }
#tus-baslik { font-size: 32px; font-weight: 700; }
#sayac-ad { font-size: 64px; font-weight: 700; }
#sayac-kalan { font-size: 280px; font-weight: 800; }
#sayac-bitis { font-size: 36px; }
#sayac-cubuk trough, #sayac-cubuk progress { min-height: 24px; border-radius: 12px; }
#program-bilgi { font-size: 32px; font-weight: 600; }
#gunluk-program-baslik { font-size: 26px; font-weight: 600; }
#gunluk-program-satir, #gunluk-program-sayfa { font-size: 24px; }
#gunluk-program-satir.simdi { border-radius: 6px; }
#ders-ozet-baslik { font-size: 30px; font-weight: 700; }
#ders-ozet-ayrinti { font-size: 26px; }
#gunluk-program-gezgin button { font-size: 22px; padding: 4px 14px; }
#usb-bilgi { font-size: 26px; font-weight: 600; }
#bilgi { font-size: 24px; }
#kod { font-size: 56px; letter-spacing: 12px; }
#duyuru-baslik { font-size: 72px; font-weight: 700; }
#duyuru-metin { font-size: 52px; }
#duyuru-metin.uzun { font-size: 40px; }
#duyuru-metin.cok-uzun { font-size: 32px; }
#duyuru-ust { font-size: 34px; font-weight: 600; }
#duran-kutu { border-left-width: 6px; border-left-style: solid; padding: 0px 0px 0px 24px; }
#duran-baslik { font-size: 34px; font-weight: 700; }
#duran-metin { font-size: 30px; }
#duran-metin.orta { font-size: 26px; }
#duran-metin.kucuk { font-size: 22px; }
#duran-gezgin button { font-size: 22px; padding: 4px 14px; }
#duran-sayfa { font-size: 24px; }
#gorsel-sayi { font-size: 20px; padding: 4px 14px; border-radius: 10px; }
#gorsel-baslik { font-size: 44px; font-weight: 700; }
#gorsel-buyuk-baslik { font-size: 30px; font-weight: 600; }
#video-baslik { font-size: 34px; font-weight: 600; }
#video-zaman { font-size: 30px; font-weight: 600; }
#video-cubuk { min-height: 48px; padding: 0px 18px; }
#video-cubuk trough { min-height: 12px; border-radius: 6px; border-width: 0px; background-image: none; }
#video-cubuk highlight { min-height: 12px; border-radius: 6px; border-width: 0px; background-image: none; }
#video-cubuk slider { min-width: 36px; min-height: 36px; margin: -12px; border-radius: 18px; border-width: 0px;
                      background-image: none; box-shadow: none; }
#kapatma-baslik { font-size: 64px; font-weight: 700; }
#kapatma-sayac { font-size: 170px; font-weight: 700; }
#kapatma-neden { font-size: 30px; }
#acil-bant { font-size: 60px; font-weight: 800; }
#acil-baslik { font-size: 84px; font-weight: 800; }
#acil-metin { font-size: 54px; }
#acil-metin.uzun { font-size: 40px; }
#acil-metin.cok-uzun { font-size: 32px; }
#acil-alt { font-size: 28px; }
#acil-kapat { border-width: 3px; }
#sinav-adi { font-size: 56px; font-weight: 700; }
#sinav-salon { font-size: 36px; font-weight: 600; }
#sinav-bilgi { font-size: 32px; }
#sinav-sayac { font-size: 220px; font-weight: 700; }
#sinav-bitis { font-size: 36px; font-weight: 600; }
#sinav-kurallar { font-size: 28px; }
#sinav-durum { font-size: 28px; font-weight: 600; }
#sinav-saat { font-size: 34px; font-weight: 600; }
#sinav-fazla { font-size: 26px; }
#sinav-cevrimdisi { font-size: 24px; }
#gozetmen-baslik { font-size: 52px; font-weight: 700; }
#gozetmen-bilgi { font-size: 28px; }
#gozetmen-hata { font-size: 28px; font-weight: 600; }
#koltuk { font-size: 22px; font-weight: 600; padding: 6px 8px; }
#yoklama-baslik { font-size: 52px; font-weight: 700; }
#yoklama-bilgi { font-size: 28px; }
#yoklama-adim { font-size: 32px; font-weight: 600; }
#yoklama-hata { font-size: 28px; font-weight: 600; }
#yoklama-ust { font-size: 30px; font-weight: 600; }
#yoklama-sube { font-size: 50px; font-weight: 800; }
#yoklama-ders { font-size: 42px; font-weight: 800; padding: 4px 22px; }
#yoklama-kalan { font-size: 34px; font-weight: 600; }
#yoklama-sayi { font-size: 32px; font-weight: 600; }
#yoklama-sayfa { font-size: 30px; font-weight: 600; }
#yoklama-onay-liste { font-size: 34px; }
#yoklama-onay-liste.uzun { font-size: 26px; }
#yoklama-ileti { font-size: 52px; font-weight: 600; }
#ogrenci { padding: 3px 7px; border-width: 3px; }
#ogrenci.gec { padding: 0px 4px; border-width: 6px; }
#ogrenci-no { font-size: 24px; font-weight: 800; }
#ogrenci-durum { font-size: 22px; font-weight: 800; }
#ogrenci-ad { font-size: 23px; font-weight: 600; }
.orta #ogrenci-no, .sik #ogrenci-no { font-size: 21px; }
.orta #ogrenci-durum, .sik #ogrenci-durum { font-size: 19px; }
#secim { font-size: 30px; padding: 4px 12px; border-width: 3px; }
#secim.ders { font-size: 24px; }
#secim.oneri { font-size: 30px; font-weight: 700; padding: 8px 18px; }
#secim-baslik { font-size: 26px; font-weight: 600; }
.liste-no { font-weight: 700; }
#ana-dugme:disabled, button:disabled { opacity: 0.45; }
button { font-size: 34px; font-weight: 600; padding: 14px 26px; border-radius: 12px; background-image: none;
         border-width: 1px; border-style: solid; box-shadow: none; text-shadow: none; }
"""

# Acil yayın renkleri SABİTTİR (okulun renginden bağımsız; kapatma başlığı gibi). Anlam:
# acil = koyu kırmızı zemin, beyaz yazı; tatbikat = koyu kehribar zemin, açık sarı bant.
# Yanıp sönme ya da animasyon YOK. Beyaz/açık sarı yazı her iki zeminde 7:1'i aşar.
ACIL_RENKLERI = (
    "window.acil { background-color: #7f1d1d; }\n"
    "window.acil label { color: #ffffff; }\n"
    "window.acil #acil-bant { color: #fecaca; }\n"
    "window.tatbikat { background-color: #713f12; }\n"
    "window.tatbikat label { color: #ffffff; }\n"
    "window.tatbikat #acil-bant { color: #fde68a; }\n"
    "#acil-kapat { background-color: #1c1917; border-color: #ffffff; }\n"
    "window.acil scrolledwindow, window.acil viewport, window.tatbikat scrolledwindow, "
    "window.tatbikat viewport { background-color: transparent; border-width: 0; }\n"
)

ACIL_BANT = {"acil": "ACİL DURUM", "tatbikat": "TATBİKAT — BU BİR TATBİKATTIR"}

# Sınav ekranı renkleri: son 5 dakikada sayaç kehribar (#fbbf24, markadan bağımsız; koyu zeminde
# 7:1'i aşar); gelmedi işaretli koltuk koyu kırmızı zemin + beyaz yazı; gözetmen hatası açık kırmızı.
SINAV_RENKLERI = (
    "#sinav-sayac.son { color: #fbbf24; }\n"
    "#gozetmen-hata { color: #fca5a5; }\n"
    "#koltuk:checked { background-color: #991b1b; border-color: #fca5a5; }\n"
    "#koltuk:checked label { color: #ffffff; }\n"
)
# Ders yoklaması: "yok" işaretli öğrenci düğmesi koyu kırmızı zemin + beyaz yazı + "YOK" yazısı; "geç" koyu
# kehribar zemin + kalın açık sarı kenar + "GEÇ" yazısı (renk tek başına anlam taşımaz; yanıp sönme yok); hata ve
# süre uyarısı açık kırmızı. Markadan bağımsız sabit renkler; beyaz yazı iki zeminde de 7:1'i aşar.
YOKLAMA_RENKLERI = (
    "#ogrenci.yok { background-color: #991b1b; border-color: #fca5a5; }\n"
    "#ogrenci.yok label { color: #ffffff; }\n"
    "#ogrenci.gec { background-color: #92400e; border-color: #fde68a; }\n"
    "#ogrenci.gec label { color: #ffffff; }\n"
    "#ogrenci.faaliyet { background-color: #1e3a8a; border-color: #93c5fd; }\n"
    "#ogrenci.faaliyet label { color: #ffffff; }\n"
    "#yoklama-hata { color: #fca5a5; }\n"
)
SINAV_SON_DAKIKALAR_SN = 300
GOZETMEN_KOD_ZAMAN_ASIMI_SN = 60  # gözetmen kodu sayfası dokunulmazsa kapanır (öğrenci önünde açık kalmasın)


def sayac_metni(saniye: int) -> str:
    """Geri sayım: bir saatten kısa "DD:ss", uzun "S:DD:ss"."""
    saniye = max(0, int(saniye))
    saat, kalan = divmod(saniye, 3600)
    dakika, sn = divmod(kalan, 60)
    return f"{saat}:{dakika:02d}:{sn:02d}" if saat else f"{dakika:02d}:{sn:02d}"


def baslama_metni(baslangic_saat: str, kalan_sn: int) -> str:
    """Giriş ekranı satırı: "Başlangıç 10:00 — 7 dk sonra"."""
    dakika = (max(0, int(kalan_sn)) + 59) // 60
    sonra = f"{dakika} dk sonra" if dakika > 1 else "1 dakika içinde"
    return f"Başlangıç {baslangic_saat} — {sonra}" if baslangic_saat else f"Sınav {sonra} başlıyor"


def bitis_metni(sinav: dict) -> str:
    """Tek ders: "Bitiş 10:40"; karma salonda her ders için "Matematik — 9. Sınıf: 10:40"."""
    dersler = [d for d in sinav.get("dersler") or [] if d.get("bitis_saat")]
    if len(dersler) > 1 and len({d["bitis_saat"] for d in dersler}) > 1:
        return "\n".join(f"{d.get('ad', '')}: {d['bitis_saat']}" for d in dersler[:6])
    return f"Bitiş {sinav.get('bitis_saat', '')}".strip()


def liste_sutun_sayisi(n: int, ekran_eni: int = 0, olcek: float = 1.0, karakter: int = 0) -> int:
    """Giriş ekranındaki liste: ≤ 20 kişi tek sütun, ≤ 40 iki, fazlası üç sütun. Ekran eni verilirse
    en küçük yazıyla bile sığmayan sütun sayısı azaltılır (portre ekran; liste kaydırılır).
    karakter: en uzun satırın harf sayısı (liste_satir_karakteri); verilmezse LISTE_SATIR_KARAKTER."""
    sutun = 1 if n <= 20 else 2 if n <= 40 else 3
    karakter = max(LISTE_SATIR_KARAKTER, karakter)
    if ekran_eni > 0:
        while sutun > 1 and (sutun * karakter * 0.6 * olcekle(22, olcek)
                             + (120 + 56 * (sutun - 1) + 88 * sutun) * olcek) > ekran_eni:  # fmt: skip
            sutun -= 1
    return sutun


LISTE_SATIR_KARAKTER = 34  # giriş listesinin bir sütun grubu: koltuk + maskeli ad + …no + şube (en az)


def liste_satir_karakteri(liste: list) -> int:
    """Listenin en uzun satırının harf sayısı (koltuk + maske + …no + şube). Uzun maskeli ad
    ("Mu****** Em** Ka*************") 34 harflik tahmini aşar; 1024x768'de şube sütunu ekrandan
    taşıyordu (0.7.1 denetimi). En az LISTE_SATIR_KARAKTER."""
    return max([LISTE_SATIR_KARAKTER] + [sum(len(h) for h in liste_hucreleri(oge)) for oge in liste or []])


def liste_punto(
    satir_sayisi: int, ekran_boyu: int, olcek: float = 1.0, ekran_eni: int = 0, sutun: int = 1, karakter: int = 0
) -> int:
    """Liste yazı boyu (px): ekran yüksekliğinden; 1920x1080'de 22–44 arası (arka sıradan okunabilsin),
    başka ekranda bu sınırlar da ölçeklenir. Ekran eni verilirse sütun grupları ene de sığdırılır
    (portre ekranda yazı büyüyüp yana taşmasın; en uzun satır `karakter` harf). Sığmayan uzun liste
    kaydırılır."""
    karakter = max(LISTE_SATIR_KARAKTER, karakter)
    kullanilir = (ekran_boyu or 1080) - 430 * olcek  # bant, başlık satırları ve alt satır
    punto = int(kullanilir / max(1, satir_sayisi) / 1.38)
    if ekran_eni > 0:
        sutun = max(1, sutun)
        serbest = ekran_eni - (120 + 56 * (sutun - 1) + 4 * 22 * sutun) * olcek  # kenarlar, ara, hücre boşluğu
        punto = min(punto, int(serbest / sutun / karakter / 0.6))
    return max(olcekle(22, olcek), min(olcekle(44, olcek), punto))


def liste_hucreleri(oge: dict) -> tuple[str, str, str, str]:
    """Bir liste satırının hücreleri: koltuk · maske · …no · şube (tam no ve ders yok)."""
    no = str(oge.get("n") or "")
    return str(oge.get("k", "")), str(oge.get("a") or ""), f"…{no}" if no else "", str(oge.get("s") or "")


def izgara_sutun(n: int, en: int = 0, boy: int = 0) -> int:
    """Yoklama ızgarasının sütun sayısı: ceil(sqrt(n·oran)) — düğmeler ekrana yayılır (oran ekranın
    en/boy oranı; bilinmiyorsa 16:9)."""
    oran = en / boy if en > 0 and boy > 0 else 16 / 9
    return max(1, math.ceil(math.sqrt(max(1, n) * oran)))


def izgara_dugme_olcusu(n: int, en: int, boy: int, olcek: float = 1.0) -> tuple[int, int]:
    """Gözetmen yoklama ızgarasındaki koltuk düğmesinin en küçük eni ve boyu (px). 1920x1080'de
    120–260 x 80–170; sınırlar ölçeklenir. Izgara ekrana sığmazsa kaydırılır."""
    en, boy = en or 1920, boy or 1080
    sutun = izgara_sutun(n, en, boy)
    satir = max(1, -(-max(1, n) // sutun))
    dugme_en = max(olcekle(120, olcek), min(olcekle(260, olcek), int((en - 120 * olcek) // sutun - 10 * olcek)))
    dugme_boy = max(olcekle(80, olcek), min(olcekle(170, olcek), int((boy - 430 * olcek) // satir - 10 * olcek)))
    return dugme_en, dugme_boy


def koltuk_etiketi(oge: dict, gelmedi: bool) -> str:
    koltuk, maske, no, _ = liste_hucreleri(oge)
    ust = f"{koltuk} · GELMEDİ" if gelmedi else koltuk
    return "\n".join(p for p in (ust, maske, no) if p)


def gozetmen_kod_hatasi(gozetmen: dict) -> str:
    """Kod sayfasındaki hata satırı. Bekleme sürerken servis hatayı silmiş olsa da (Vazgeç ile
    çıkılıp yeniden girildiğinde) pasif tuş takımının nedeni yazılır."""
    if gozetmen.get("durum") == "dogrulaniyor":
        return "Doğrulanıyor…"
    bekleme = int(gozetmen.get("bekleme") or 0)
    if bekleme > 0:
        dk = max(1, -(-bekleme // 60))
        return f"Çok fazla hatalı deneme. {dk} dakika sonra yeniden deneyin."
    return str(gozetmen.get("hata") or "")


def yoklama_engeli(gozetmen: dict) -> str:
    """"Yoklama al" düğmesi pasifse nedeni; değilse ""."""
    if not gozetmen.get("tahtadan_yoklama"):
        return "Bu salonun yoklaması panelden alınır."
    if not gozetmen.get("basladi"):
        return "Sınav başlayınca açılır."
    return ""


def acil_basligi(baslik, tatbikat: bool) -> str:
    """Acil sayfasındaki büyük başlık. Bant sözcüğünü tekrarlayan ya da boş başlık
    gösterilmez ("ACİL DURUM" alt alta iki kez yazılmasın); boş metin = etiket gizli."""
    metin = " ".join(str(baslik or "").split())

    def katla(s: str) -> str:  # Türkçe büyük/küçük harf duyarsız karşılaştırma
        return s.replace("İ", "I").replace("ı", "i").upper().rstrip(".!")

    tekrar = {katla(s) for s in ("ACİL DURUM", "TATBİKAT", ACIL_BANT["tatbikat"])}
    return "" if katla(metin) in tekrar else metin


# ---- ders yoklaması (A5; 0.14.0'da yeniden): saf yardımcılar (test edilir) -------------------
# Etiket (maske, kısaltma, sıra) SUNUCUDA üretilir; burada yalnız gösterim ve yerleşim vardır. Izgaralar homojen
# Gtk.Grid'dir: sabit en/boy verilmez, yalnız sütun x satır sayısı seçilir ve alan paylaşılır (kaydırma yok).
YOKLAMA_KOD_HANE = 3
YOKLAMA_PIN_HANE = 6
YOKLAMA_DOKUNMA_EN_AZ = 60  # düğmelerin en küçük boyu (1920x1080 birimi; ızgara genellikle daha büyüğünü verir)
YOKLAMA_TEMIZLE_ONAY_SN = 4  # [Temizle]'nin ikinci dokunuşu bu sürede gelmezse soru geri alınır
YOKLAMA_ONERI_BOY = 84  # seçim görünümünün üst satırı (öneri düğmesi ve ★ şubeler)
YOKLAMA_DUZEY_ESIGI = 15  # şube sayısı bunu aşarsa solda düzey sütunu çıkar
YOKLAMA_SUBE_SATIR_EN_AZ = 4  # az şubeli okulda düğmeler bütün alanı kaplayıp devleşmesin
YOKLAMA_DERS_SATIR_EN_AZ = 5
YOKLAMA_DIKEY_SUTUN = 3  # portre ekranda öğrenci ızgarası dar ve uzundur (16 harflik ad sığsın); 48 üstü 4 sütun
DURUM_YAZISI = {"var": "", "yok": "YOK", "gec": "GEÇ"}
# 0.27.0 (kural 44): "var" durumdaki öğrencinin mazeret/izin etiketi (sunucunun /liste yanıtındaki `faaliyet`).
# Öğretmen yine "yok" işaretleyebilir; o zaman YOK yazar (yoklama durumu etiketten önce gelir).
FAALIYET_YAZISI = {"gorevli": "GÖREVLİ", "izinli": "İZİNLİ"}


def ogrenci_durum_yazisi(durum: str, faaliyet_turu: str | None) -> tuple[str, str]:
    """(durum yazısı, stil sınıfı): YOK/GEÇ önce; "var" iken faaliyet etiketi; ikisi de yoksa ("", "")."""
    if durum in ("yok", "gec"):
        return DURUM_YAZISI[durum], durum
    if faaliyet_turu in FAALIYET_YAZISI:
        return FAALIYET_YAZISI[faaliyet_turu], "faaliyet"
    return "", ""


def yoklama_ust_metni(yoklama: dict) -> str:
    """Onay sayfasının üst satırı: "10/A · 3. ders (09:50–10:30) · A. Örnek"."""
    ogretmen = (yoklama.get("ogretmen") or {}).get("etiket") or ""
    parcalar = [yoklama.get("sube") or "Şube seçilmedi", yoklama.get("ders_metni") or "", yoklama.get("ders_adi") or "", ogretmen]
    return " · ".join(p for p in parcalar if p)


def yoklama_ders_basligi(yoklama: dict) -> str:
    """Listenin üstündeki büyük ders yazısı: "3. ders 09:50–10:30" (yanlış ön seçimin tek savunması)."""
    no = yoklama.get("ders_no")
    if not no:
        return "Ders seçilmedi"
    saat = next((d for d in yoklama.get("ders_saatleri") or [] if d.get("ders_no") == no), None) or {}
    return f"{no}. ders {saat['baslangic']}–{saat['bitis']}" if saat.get("baslangic") and saat.get("bitis") else f"{no}. ders"


def yoklama_sayi_metni(yok_sayisi: int, gec_sayisi: int, mevcut: int, gec_goster: bool = True) -> str:
    """Alt çubuk: "Yok: 2 · Geç: 1 · Derste: 32/34". Geç gelen derstedir; "Geç" yalnız geç seçilebilen derste
    (devrenin ilk dersi) ya da geç işareti varken yazılır."""
    parcalar = [f"Yok: {yok_sayisi}"]
    if gec_goster or gec_sayisi:
        parcalar.append(f"Geç: {gec_sayisi}")
    parcalar.append(f"Derste: {max(0, mevcut - yok_sayisi)}/{mevcut}")
    return " · ".join(parcalar)


def yoklama_onay_metni(yok: list[str], gec: list[str], mevcut: int, sayfa_sayisi: int = 1,
                       gec_goster: bool = True) -> tuple[str, str]:  # fmt: skip
    """Onay sayfası: (üç sayı [+ "2 sayfa · 70 öğrenci"], yok ve geç etiketleri iki öbekte)."""
    baslik = yoklama_sayi_metni(len(yok), len(gec), mevcut, gec_goster)
    if sayfa_sayisi > 1:
        baslik += f"\n{sayfa_sayisi} sayfa · {mevcut} öğrenci"
    obekler = [f"{ad} ({len(liste)}): " + ", ".join(liste) for ad, liste in (("YOK", yok), ("GEÇ", gec)) if liste]
    return baslik, "\n\n".join(obekler) if obekler else "Bütün öğrenciler derste."


def ogrenci_etiket_parcalari(etiket: str) -> tuple[str, str]:
    """Sunucunun çakışma eki adın sonundan ayrılır: "Mehmet Ali Y. (23)" → ("Mehmet Ali Y.", "(23)").

    Yalnız eski "ad + soyad baş harfi" biçiminde görülür; ek üst satıra alınır ki ad kısalsa da kesilmesin.
    """
    ana, _, ek = str(etiket).rpartition(" ")
    if ana and len(ek) >= 3 and ek[0] == "(" and ek[-1] == ")" and all(c in "0123456789" for c in ek[1:-1]):
        return ana, ek
    return str(etiket), ""


def ogrenci_dugme_metni(etiket: str) -> tuple[str, str]:
    """Etiketi (numara, ad) diye ayırır (sözleşme `etiket_ayirma`): ilk belirteç rakamla başlıyorsa VE ardından
    en az bir belirteç varsa o numaradır (üst satır, kalın), kalanı addır. Değilse numara boş, tamamı addır.
    Ajan etiketi kısaltmaz, sıralamaz, maskelemez."""
    etiket = str(etiket or "")
    ilk, _, kalan = etiket.partition(" ")
    if ilk[:1] in "0123456789" and ilk[:1] and kalan.strip():
        return ilk, kalan.strip()
    return "", etiket


def ogrenci_dugme_satirlari(etiket: str) -> tuple[str, str]:
    """Düğmenin (üst satır, alt satır) metni: numara + ad; numara yoksa eski biçimin çakışma eki üstte."""
    no, ad = ogrenci_dugme_metni(etiket)
    if not no:
        ad, no = ogrenci_etiket_parcalari(ad)
    return no, ad


def yoklama_izgara_olcusu(n: int, dikey: bool = False) -> tuple[int, int]:
    """Bir sayfadaki öğrenci ızgarası (sütun, satır): yatay ekranda sözleşme tablosu (6x7 / 6x8 / 7x8);
    portre ekranda 3 sütun (48 üstü 4), satır sayısı sayfadaki öğrenciye göre."""
    n = min(max(0, n), YOKLAMA_SAYFA_BOYU)
    if dikey:
        sutun = YOKLAMA_DIKEY_SUTUN + (1 if n > 48 else 0)  # 48 üstünde sunucu adı 13 harfe kısaltır: 4 sütun sığar
        return sutun, max(7, -(-n // sutun))
    return yoklama_yerlesim(n)


def yoklama_yogunluk(sutun: int, satir: int) -> str:
    """Izgaranın yazı boyu sınıfı: 6x7 "" (tam boy), 6x8 "orta", 7x8 ve portre "sik"."""
    if sutun >= 7 or satir > 8:
        return "sik"
    return "orta" if satir >= 8 else ""


def sube_duzeyi(sube: str) -> str:
    """Şubenin düzeyi: adın "/" öncesi ("10/A" → "10", "Hz/B" → "Hz"); "/" yoksa "Diğer"."""
    bas, ayrac, _ = str(sube).partition("/")
    return bas.strip() if ayrac and bas.strip() else "Diğer"


def sube_kisa(sube: str) -> str:
    """Üst satırdaki dar düğmeler (öneri düğmesi ve ★ şubeler) için kısa şube adı: "Hazırlık/G" → "Hz/G".
    Yalnız GÖSTERİMDİR (servise giden ad değişmez); şube ızgarasındaki düğmeler tam adı yazar. Uzun düzey adı
    kesilince iki ★ düğmesi aynı ("★ Hazırlı…") görünüyor, yanlış şubenin listesi açılabiliyordu."""
    bas, ayrac, son = str(sube).partition("/")
    if ayrac and len(bas.strip()) > 4:
        bas = "Hz" if bas.strip().casefold().startswith("haz") else bas.strip()[:3] + "."
    return f"{bas}{ayrac}{son}"


def sube_duzeyleri(subeler: list[str]) -> list[tuple[str, list[str]]]:
    """Şubeleri düzeye göre öbekler; düzeyler ve şubeler sunucunun gönderdiği sırayla kalır."""
    obekler: dict[str, list[str]] = {}
    for s in subeler:
        obekler.setdefault(sube_duzeyi(s), []).append(s)
    return list(obekler.items())


def sube_izgarasi(subeler: list[str], duzey: str | None = None) -> tuple[list[str], int, int, list[str]]:
    """Seçim görünümündeki şube ızgarası: (gösterilen şubeler, sütun, satır, düzeyler).

    15 şubeye kadar düzey sütunu yoktur (düzeyler boş), hepsi 5 sütunda görünür. Fazlasında yalnız seçili düzeyin
    şubeleri gösterilir; bir düzeyde 20'den çok şube varsa 6 sütun. Sütun ve satır sayısı en kalabalık düzeye göre
    seçilir ki düzey değişince düğmeler yer ve boy değiştirmesin. Kaydırma yoktur."""
    if len(subeler) <= YOKLAMA_DUZEY_ESIGI:
        return list(subeler), 5, max(YOKLAMA_SUBE_SATIR_EN_AZ, -(-len(subeler) // 5)), []
    obekler = sube_duzeyleri(subeler)
    en_cok = max(len(liste) for _, liste in obekler)
    sutun = 6 if en_cok > 20 else 5
    gosterilen = dict(obekler).get(duzey) or obekler[0][1]
    return list(gosterilen), sutun, max(YOKLAMA_SUBE_SATIR_EN_AZ, -(-en_cok // sutun)), [d for d, _ in obekler]


def ders_izgarasi(n: int) -> tuple[int, int]:
    """Ders saati sütunu (sütun, satır): 12 derse kadar 2 sütun (en çok 6 satır); fazlasında 3, 4 sütun."""
    sutun = 2 if n <= 12 else 3 if n <= 18 else 4
    return sutun, max(YOKLAMA_DERS_SATIR_EN_AZ, -(-n // sutun))


def ders_dugme_metni(ders: dict, simdiki_ders_no=None, adaylar=(), bitti: bool = False) -> str:
    """Ders saati düğmesi: üstte "3. ders" ("● 3. ders · şimdi", teneffüste "biten 2. ders" / "başlayacak
    3. ders"), altta saat aralığı. İşaret yazıyladır; renk tek başına anlam taşımaz. `bitti`: ön seçilen ders az
    önce bitmiş derstir (sunucunun `simdiki_bitti` bayrağı): "şimdi" yerine "bitti" yazılır."""
    no = ders.get("ders_no")
    adaylar = list(adaylar or [])
    if no in adaylar and len(adaylar) == 2:
        ust = f"{'biten' if adaylar.index(no) == 0 else 'başlayacak'} {no}. ders"
    elif no in adaylar:
        ust = f"● {no}. ders"
    elif no == simdiki_ders_no and no is not None:
        ust = f"● {no}. ders · {'bitti' if bitti else 'şimdi'}"
    else:
        ust = f"{no}. ders"
    return f"{ust}\n{ders['baslangic']}–{ders['bitis']}" if ders.get("baslangic") and ders.get("bitis") else ust


def yoklama_temizle_metni(isaret_sayisi: int, onay_bekliyor: bool) -> str:
    """[Temizle] düğmesinin yazısı: ilk dokunuştan sonra kaç işaretin (bütün sayfalarda) silineceğini sorar."""
    return f"Hepsini sil ({isaret_sayisi})" if onay_bekliyor and isaret_sayisi else "Temizle"


def yoklama_secim_bilgisi(yoklama: dict) -> str:
    """Seçim görünümünün yönerge satırı."""
    adaylar = yoklama.get("ders_adaylari") or []
    if yoklama.get("istek"):
        return "Yükleniyor…"
    if not yoklama.get("subeler"):
        return "Öğrenci listesi yüklenmemiş; okul idaresine bildirin."
    if yoklama.get("sube") and not yoklama.get("ders_no") and len(adaylar) == 2:
        return f"Teneffüs: biten {adaylar[0]}. ders mi, başlayacak {adaylar[1]}. ders mi? Ders saatine dokunun."
    if yoklama.get("sube") and not yoklama.get("ders_no"):
        return "Ders saatine dokunun; liste açılır."
    return "Şubeye dokununca liste açılır."


def yoklama_liste_bilgisi(yoklama: dict) -> str:
    """Liste görünümünün yönerge satırı (dokunulmayan öğrenci "var" sayılır)."""
    if yoklama.get("liste_ileti"):
        return str(yoklama["liste_ileti"])
    if not yoklama.get("ogrenciler"):
        return ""
    parcalar = ["Olmayan öğrenciye dokunun."]
    if yoklama.get("gec_secilebilir"):
        parcalar.append("İkinci dokunuş: geç.")
    if yoklama.get("baska_yoklama"):
        parcalar.append("Bu ders saatinin kayıtlı yoklaması işaretli geldi.")
    return " ".join(parcalar)


def yoklama_ana_dugme(yoklama: dict) -> tuple[str, str]:
    """Alt çubuktaki ana düğme: (metin, ileti türü). Bütün sayfalar görülene kadar "Sonraki sayfa ›"
    (görülmeyen sayfadaki öğrenciler bakılmadan "var" sayılmasın); sonra "KAYDET"."""
    if int(yoklama.get("sayfa_sayisi") or 1) > 1 and not yoklama.get("tum_sayfalar_goruldu"):
        return "Sonraki sayfa ›", "yoklama_sayfa"
    return "KAYDET", "yoklama_kaydet"


def telefon_tusu(kod: str, pin: str, tus: str) -> tuple[str, str, bool]:
    """Telefon kodu sayfasında bir tuş: (öğretmen kodu, telefon kodu, gönderilsin mi). Üç hane dolunca koda geçilir."""
    if tus == "Sil":
        return (kod, pin[:-1], False) if pin else (kod[:-1], "", False)
    if tus == "Tamam":
        return kod, pin, len(kod) == YOKLAMA_KOD_HANE and len(pin) == YOKLAMA_PIN_HANE
    if len(kod) < YOKLAMA_KOD_HANE:
        return kod + tus, "", False
    return kod, (pin + tus)[:YOKLAMA_PIN_HANE], False


def yoklama_pin_hatasi(yoklama: dict) -> str:
    """PIN sayfasındaki hata/bilgi satırı."""
    if yoklama.get("istek"):
        return "Doğrulanıyor…"
    bekleme = int(yoklama.get("bekleme") or 0)
    if bekleme > 0:
        return f"Çok fazla hatalı deneme. {bekleme} saniye bekleyin."
    return str(yoklama.get("hata") or "")


# ---- USB anahtar bildirimi (0.11.0; saf, test edilir) -------------------------------------------
# Ölçüler 1920x1080 içindir ve olcekli_stil() ile ölçeklenir; renkler yüzer düğmenin sabit koyu paletinden
# (koyu zemin, açık yazı; 7:1 üstü), markadan bağımsız.
USB_BILDIRIM_SN = 10
USB_BILDIRIM_BOSLUK = 18  # ekran kenarından ve yüzer düğmeden uzaklık
USB_BILDIRIM_STIL = b"""
#ub-kutu { min-width: 640px; padding: 24px; border-radius: 16px; border-width: 2px; border-style: solid; }
#ub-kutu label { font-size: 28px; }
#ub-kutu button { font-size: 28px; font-weight: 600; padding: 10px 24px; min-height: 48px; border-radius: 10px;
                  border-width: 1px; border-style: solid; background-image: none; box-shadow: none; text-shadow: none; }
"""
USB_BILDIRIM_RENK = b"""
#ub-pencere { background-color: #111827; }
#ub-kutu { background-color: #111827; border-color: #9ca3af; }
#ub-kutu label { color: #f9fafb; }
#ub-kutu button { background-color: #1f2937; border-color: #6b7280; }
#ub-kutu button label { color: #f9fafb; }
#ub-kutu #ub-yoklama { background-color: #1e40af; border-color: #93c5fd; }
#ub-kutu #ub-yoklama label { color: #ffffff; }
"""


def usb_bildirim_gosterilir(usb, ana_gorunur: bool, kilitli: bool) -> bool:
    """Bildirim yalnız tahta kilitli değilken ve tam ekran sayfa (kilit, duyuru, acil, sınav, kapatma, yoklama)
    yokken, gösterilecek metin ve yeni bir bildirim numarası varken çıkar."""
    if not isinstance(usb, dict) or ana_gorunur or kilitli:
        return False
    return bool(usb.get("bildirim_no")) and bool(usb.get("metin"))


def usb_bildirim_yoklama_dugmesi(usb) -> bool:
    """[Yoklama al] yalnız anahtar tanınmış ve yoklama izni varken."""
    return isinstance(usb, dict) and usb.get("durum") == "tanindi" and "yoklama" in (usb.get("izinler") or [])


# ---- faaliyet bildirimi (0.27.0, kural 44; saf, test edilir) ---------------------------------------
# Ders başında "9/A · 3. ders · Bu derste sınıfta olmayanlar / Görevli: 123 Ayşe Y." köşede; dersi kesmez, odak
# çalmaz. Kilitliyken ya da tam ekran sayfa açıkken bekler. 0.28.0 (kullanıcı isteği 16.12.2026): kendiliğinden
# kaybolmaz, öğretmen "Kapat"a basana ya da ders bitene kadar durur; kapatılınca yüzer düğmeden yeniden açılır.
FAALIYET_BILDIRIM_STIL = b"""
#fb-kutu { min-width: 640px; padding: 24px; border-radius: 16px; border-width: 2px; border-style: solid; }
#fb-kutu label { font-size: 28px; }
#fb-kutu #fb-baslik { font-size: 30px; font-weight: 700; }
#fb-kutu button { font-size: 28px; font-weight: 600; padding: 10px 24px; min-height: 48px; border-radius: 10px;
                  border-width: 1px; border-style: solid; background-image: none; box-shadow: none; text-shadow: none; }
"""
FAALIYET_BILDIRIM_RENK = b"""
#fb-pencere { background-color: #111827; }
#fb-kutu { background-color: #111827; border-color: #93c5fd; }
#fb-kutu label { color: #f9fafb; }
#fb-kutu button { background-color: #1f2937; border-color: #6b7280; }
#fb-kutu button label { color: #f9fafb; }
"""


def faaliyet_bildirim_gosterilir(durum, ana_gorunur: bool) -> bool:
    """Liste doluyken, tahta kilitli değilken ve tam ekran sayfa (kilit, duyuru, acil, sınav, yoklama…) yokken."""
    durum = durum or {}
    if ana_gorunur or durum.get("kilitli") or durum.get("acil") or durum.get("sinav"):
        return False
    return bool(durum.get("faaliyet"))


def video_bildirim_gosterilir(durum, ana_gorunur: bool) -> bool:
    """0.30.0 (kural 47): yeni video bildirimi; kilitli tahtada ve tam ekran sayfa açıkken bekler."""
    durum = durum or {}
    return not (ana_gorunur or durum.get("kilitli") or durum.get("acil") or durum.get("sinav"))


def yeni_video(liste, gorulen: set) -> dict | None:
    """Tahtaya inmiş ve bu oturumda henüz bildirilmemiş en yeni video."""
    for v in liste if isinstance(liste, list) else []:
        if v.get("hazir") and v.get("id") not in gorulen:
            return v
    return None


def faaliyet_bildirim_konumu(alan: tuple[int, int, int, int], en: int, boy: int, bosluk: int,
                             yuzer: tuple[int, int, int] | None = None) -> tuple[int, int]:  # fmt: skip
    """Sağ üst köşe (USB bildirimi sağ alttadır); yüzer düğme sağ kenarda ve aynı yükseklikteyse onun altına iner."""
    ax, ay, alan_en, _alan_boy = alan
    x = ax + alan_en - en - bosluk
    y = ay + bosluk
    if yuzer is not None:
        dx, dy, cap = yuzer
        if dx + cap / 2 >= ax + alan_en / 2 and dy + cap > y and dy < y + boy:
            y = dy + cap + bosluk
    return max(ax, int(x)), max(ay, int(y))


def usb_bildirim_konumu(alan: tuple[int, int, int, int], en: int, boy: int, bosluk: int,
                        yuzer: tuple[int, int, int] | None = None) -> tuple[int, int]:  # fmt: skip
    """Sağ alt köşe; yüzer düğme (x, y, çap) sağ kenarda ve bildirimin dikey aralığındaysa onun üstüne çıkar."""
    ax, ay, alan_en, alan_boy = alan
    x = ax + alan_en - en - bosluk
    y = ay + alan_boy - boy - bosluk
    if yuzer is not None:
        dx, dy, cap = yuzer
        if dx + cap / 2 >= ax + alan_en / 2 and dy + cap > y and dy < y + boy:
            y = dy - boy - bosluk
    return max(ax, int(x)), max(ay, int(y))


DUYURU_SUTUN_ESIGI = 12  # bundan çok satırlı duyuru (ör. şube oturma listesi) sütunlara bölünür
KURALLAR_EKRAN_SATIRI = 8  # sınav kuralları ekranda en çok bu kadar satır (alt satır ekranda kalsın)


def kurallar_metni(metin: str) -> str:
    """Sınav ekranındaki kurallar: en çok KURALLAR_EKRAN_SATIRI dolu satır; fazlası "…" ile kesilir.

    Pango'nun satır sınırı paragraf başınadır; toplam satır sayısı burada sınırlanır (eski sunucu
    ya da elle yazılmış uzun metin de alt satırı — Gözetmen, kural 3 "Kilidi aç" — ekrandan itmesin).
    """
    satirlar = [x.strip() for x in str(metin or "").splitlines() if x.strip()]
    if len(satirlar) <= KURALLAR_EKRAN_SATIRI:
        return "\n".join(satirlar)
    return "\n".join(satirlar[: KURALLAR_EKRAN_SATIRI - 1] + [satirlar[KURALLAR_EKRAN_SATIRI - 1] + " …"])


def duyuru_duzeni(metin: str, ekran_boyu: int, olcek: float = 1.0, ekran_eni: int = 0) -> dict:
    """Duyuru metninin ekran düzeni (saf; test edilir).

    Kısa metin: {"ust": "", "sutunlar": [], "sinif": ""|"uzun"|"cok-uzun", "punto": 0} ve metin
    tek etikette. Çok satırlı metin (şube oturma listesi gibi): baştaki ilk boş satıra kadarki
    en çok 3 satır "ust" olur, kalanlar 1–3 sütuna bölünür, yazı boyu ekran yüksekliğinden
    hesaplanır (1920x1080'de 20–40 px; sınırlar ölçeklenir). Ekran eni verilirse en uzun satır da
    sütunlara sığacak kadar küçültülür (sütun satırları kırılmaz). Uzun liste sığmazsa sayfa
    kaydırılır; Kapat düğmesi hep ekrandadır.
    """
    satirlar = (metin or "").split("\n")
    if len(satirlar) <= DUYURU_SUTUN_ESIGI:
        uzunluk = len(metin or "")
        sinif = "" if uzunluk <= 300 and len(satirlar) <= 6 else "uzun" if uzunluk <= 600 else "cok-uzun"
        return {"ust": "", "sutunlar": [], "sinif": sinif, "punto": 0}
    ust: list[str] = []
    if "" in satirlar[:4]:
        bos = satirlar.index("")
        ust, satirlar = satirlar[:bos], satirlar[bos + 1 :]
    while satirlar and not satirlar[0].strip():
        satirlar = satirlar[1:]
    n = max(1, len(satirlar))
    sutun = 1 if n <= 16 else 2 if n <= 40 else 3
    en_uzun = max(1, max((len(s) for s in satirlar), default=1))

    def serbest(sutun_sayisi: int) -> float:  # kenar boşlukları ve sütun araları dışında kalan en
        return ekran_eni - (160 + 70 * (sutun_sayisi - 1)) * olcek

    if ekran_eni > 0:
        # Dar (portre) ekranda en küçük yazıyla bile sığmayan sütun sayısı azaltılır (liste kaydırılır).
        while sutun > 1 and sutun * en_uzun * 0.6 * olcekle(20, olcek) > serbest(sutun):
            sutun -= 1
    boy = -(-n // sutun)
    kullanilir = (ekran_boyu or 1080) - 480 * olcek  # bant, başlık, üst satır ve Kapat
    punto = int(kullanilir / boy / 1.38)
    if ekran_eni > 0:
        # Sütun içi satır kırılmaz: en uzun satır (ortalama harf eni ≈ 0,6 punto) sütuna sığsın.
        punto = min(punto, int(serbest(sutun) / sutun / en_uzun / 0.6))
    punto = max(olcekle(20, olcek), min(olcekle(40, olcek), punto))
    parcalar = [satirlar[i * boy : (i + 1) * boy] for i in range(sutun)]
    return {"ust": "\n".join(ust), "sutunlar": ["\n".join(p) for p in parcalar if p], "sinif": "", "punto": punto}


def acil_metin_sinifi(metin: str) -> str:
    """Uzun acil metninde yazı küçülür (1920x1080'de 1000 karakter sığsın): "", "uzun", "cok-uzun"."""
    uzunluk = len(metin or "")
    return "" if uzunluk <= 300 else "uzun" if uzunluk <= 600 else "cok-uzun"

LOGO_BOY = 96  # piksel; genişlik oran korunarak en çok LOGO_EN
LOGO_EN = 320
LOGO_METIN_SINIRI = 400_000  # base64 karakter (256 KB logo yaklaşık 350 000)


def renk_stili(palet: dict) -> str:
    """Tahta paletinden GTK renk kurallarını üretir (ASCII; değerler doğrulanmış hex).

    "label" genel kuralı düğme içindeki etiketi de yakalar; bu yüzden "button label" ve
    "#ana-dugme label" kuralları zorunludur. Kapatma başlığı markadan bağımsız sabit renktir.
    """
    p = ayar.palet_dogrula(palet) or dict(ayar.VARSAYILAN_PALET)
    return (
        f"window {{ background-color: {p['zemin']}; }}\n"
        f"label {{ color: {p['metin']}; }}\n"
        f"#ust-bant {{ background-color: {p['serit']}; border-bottom-color: {p['vurgu']}; }}\n"
        "#logo-kutu { background-color: #ffffff; }\n"
        f"#bant-sag, #tarih, #kapatma-neden {{ color: {p['soluk']}; }}\n"
        f"#bilgi {{ color: {p['bilgi']}; }}\n"
        f"#program-bilgi {{ color: {p['metin']}; }}\n"
        # Şimdiki/sıradaki ders (0.24.0): şimdiki dersin başlığı vurgu renginde, sıradakinin ayrıntısı soluk;
        # listede şimdiki dersin satırı ana renkli şerittir (kalınlık DEĞİŞMEZ: satırın doğal eni sayfadan sayfaya oynamasın).
        f"#ders-ozet-baslik.simdi {{ color: {p['vurgu']}; }}\n"
        f"#ders-ozet-ayrinti.sonra {{ color: {p['soluk']}; }}\n"
        f"#gunluk-program-satir.simdi {{ background-color: {p['ana']}; color: {p['ana_metin']}; }}\n"
        f"#duyuru-baslik, #duran-baslik, #gorsel-baslik {{ color: {p['vurgu']}; }}\n"
        f"#duran-kutu {{ border-left-color: {p['vurgu']}; }}\n"
        f"#duran-sayfa {{ color: {p['soluk']}; }}\n"
        # 0.26.0 kilit düzeni: kartlar yüzey renginde; tuş katmanı zemini yarı saydam koyu.
        f"#kilit-kart, #kilit-alt, #ders-ozet, #gun-kart, #tus-kart {{ background-color: {p['yuzey']}; }}\n"
        f"#tus-kart {{ border: 2px solid {p['dugme_kenar']}; }}\n"
        "#gorsel-sayi { background-color: rgba(0, 0, 0, 0.65); color: #ffffff; }\n"
        "#gorsel-perde { background-color: #000000; }\n"
        "#gorsel-buyuk-baslik { color: #ffffff; }\n"
        "#video-sayfa, #video-alan { background-color: #000000; }\n"
        "#video-baslik, #video-zaman { color: #ffffff; }\n"
        "#video-cubuk trough { background-color: #4b5563; }\n"
        "#video-cubuk highlight { background-color: #ffffff; }\n"
        "#video-cubuk slider { background-color: #ffffff; }\n"
        "#video-sayfa button:disabled { opacity: 0.45; }\n"
        "#tus-perde { background-color: rgba(0, 0, 0, 0.55); }\n"
        f"#gun-sayi, #sayac-kalan.son {{ color: {p['vurgu']}; }}\n"
        f"#gun-ad, #gun-alt, #kilit-bos, #sayac-bitis {{ color: {p['soluk']}; }}\n"
        f"#ders-cubuk progress, #sayac-cubuk progress {{ background-color: {p['vurgu']}; border-color: {p['vurgu']}; }}\n"
        f"#ders-cubuk trough, #sayac-cubuk trough {{ background-color: {p['dugme']}; border-color: {p['dugme']}; }}\n"
        "#kapatma-baslik { color: #fca5a5; }\n"
        f"button {{ background-color: {p['dugme']}; border-color: {p['dugme_kenar']}; }}\n"
        f"button label {{ color: {p['metin']}; }}\n"
        f"button:active {{ background-color: {p['yuzey']}; }}\n"
        f"#ana-dugme {{ background-color: {p['ana']}; border-color: {p['ana']}; }}\n"
        f"#ana-dugme label {{ color: {p['ana_metin']}; }}\n"
        f"#sinav-salon, #sinav-bilgi, #sinav-fazla, #sinav-cevrimdisi, #gozetmen-bilgi {{ color: {p['soluk']}; }}\n"
        f"#sinav-durum {{ color: {p['bilgi']}; }}\n"
        f".liste-no {{ color: {p['vurgu']}; }}\n"
        + f"#yoklama-bilgi, #yoklama-kalan, #yoklama-ust, #yoklama-sayfa, #secim-baslik {{ color: {p['soluk']}; }}\n"
        # Seçim görünümü (0.14.0): seçili şube/ders ana renkte; teneffüsteki iki aday ders vurgu renginde kenarlı.
        + f"#secim.secili {{ background-color: {p['ana']}; border-color: {p['ana']}; }}\n"
        + f"#secim.secili label {{ color: {p['ana_metin']}; }}\n"
        + f"#secim.aday, #secim.simdi {{ border-color: {p['vurgu']}; }}\n"
        + f"#yoklama-ders {{ border-color: {p['vurgu']}; }}\n"
        + SINAV_RENKLERI
        + YOKLAMA_RENKLERI
        + ACIL_RENKLERI
        # Kaydırılabilir duyuru/sınav ortası pencere zeminini örtmesin.
        + "scrolledwindow, viewport { background-color: transparent; border-width: 0; }\n"
    )


# Saatin okunuşundaki son sözcüğün bulunma eki: 10:40 "kırk" → 'ta, 10:30 "otuz" → 'da.
# tahta_sunucu/program.py::saat_eki ile aynıdır (ajan sunucu paketini içe aktarmaz).
_BIRLER_EKI = {0: "", 1: "de", 2: "de", 3: "te", 4: "te", 5: "te", 6: "da", 7: "de", 8: "de", 9: "da"}
_ONLAR_EKI = {1: "da", 2: "de", 3: "da", 4: "ta", 5: "de"}


def kod_bekleme_metni(saniye: int) -> str:
    """Kilit ekranında art arda hatalı koddan sonraki bekleme satırı."""
    return f"{KOD_BEKLEME_ON} {saniye} saniye bekleyin."


def saat_eki(saat: str) -> str:
    """'SS:DD' saatine Türkçe bulunma ekini ekler: '10:40' → "10:40'ta", '11:00' → "11:00'de"."""
    try:
        ss, dd = (int(p) for p in saat.split(":"))
    except ValueError:
        return saat
    sayi = dd if dd else ss
    if sayi == 0:
        ek = "da"  # sıfır
    elif sayi % 10:
        ek = _BIRLER_EKI[sayi % 10]
    else:
        ek = _ONLAR_EKI.get(sayi // 10, "de")
    return f"{saat}'{ek}"


def program_bilgisi(durum: dict) -> str:
    """Program kilidinde kilit sayfasındaki satır: "Teneffüs · Tahta 10:40'ta açılır."

    Yalnız neden ve açılış saati yazılır; şube, ders, öğretmen yazılmaz (kural 6).
    """
    if durum.get("kilit_kaynak") != "program":
        return ""
    neden = str(durum.get("kilit_neden") or "Teneffüs")
    acilis = str(durum.get("kilit_acilis") or "")
    if not acilis:
        return f"{neden} · Tahta ders saatinde kendiliğinden açılır."
    return f"{neden} · Tahta {saat_eki(acilis)} açılır."


# Sınırlar ajanın gun_programi.coz'u (SATIR_EN_COK, SUBE_EN_UZUN, DERS_ADI_EN_UZUN, ILETI_EN_UZUN, DERS_NO_EN_COK) ve
# sunucunun kilit_program.EN_COK_SATIR'ı ile aynıdır (test karşılaştırır).
KILIT_PROGRAM_SATIR_SINIRI = 24
KILIT_PROGRAM_SAYFA_SATIRI = 4
KILIT_PROGRAM_SUBE_SINIRI = 16
KILIT_PROGRAM_DERS_ADI_SINIRI = 80
KILIT_PROGRAM_DERS_NO_SINIRI = 20
KILIT_PROGRAM_ILETI_SINIRI = 160  # gun_programi.coz ile aynı
KILIT_PROGRAM_OGRETMEN_SINIRI = 60  # gun_programi.OGRETMEN_EN_UZUN ile aynı (test karşılaştırır)
KILIT_PROGRAM_SATIR_ENI = 44  # liste satırının karakter eni (etiketin sabit doğal eni)
# Etiketin eni "ortalama karakter"le ölçülür; gerçek satırda dar karakterler (nokta, iki nokta, boşluk, "·") çoktur:
# 44 karakterlik ene bundan biraz uzun metin sığar. Ders adı ancak satır bu sayıyı aşınca kısaltılır.
KILIT_PROGRAM_SATIR_HARF = 48
KILIT_PROGRAM_ELLE_SN = 60  # Önceki/Sonraki ile seçilen sayfa bu kadar kalır, sonra şimdiki derse döner
KILIT_PROGRAM_BASLIK = "Bugünün ders programı"
KILIT_DERSLER_BITTI = "Bugünün dersleri bitti."
KILIT_OZET_BASLIK_ENI = 38  # şimdiki/sıradaki ders bloğunun başlık ve ayrıntı satırlarının karakter eni
KILIT_OZET_AYRINTI_ENI = 46
KOD_ALANI_EN = 440  # kilit kodu noktalarının alanı (tuş takımı kartında, sabit)
KILIT_OZET_EN = 760 - 2 * 22  # ders kartının yazı eni: sol sütun eksi kartın yatay dolgusu (#ders-ozet)
# Kilit ekranında duran duyurular (0.25.0, kural 42). Sütun sabit ölçülüdür (1920x1080 pikseli): metin ya da sayfa
# değişince tuş takımı ve saat oynamaz. Uzun metin satır sınırında "…" ile kesilir; tamamı panelde ve tam ekrandadır.
# 0.26.0 düzeni (tasarım §6.3): solda sabit enli sütun (saat, ders kartı, gün sayaçları), sağda sabit ölçülü büyük kart
# (duyuru, yoksa bugünün programı, o da yoksa kilit iletisi), altta düğme çubuğu; tuş takımı dokununca açılan katmandır.
# Bütün ölçüler 1920x1080 pikselidir ve sabittir: metin, sayfa ya da dakika değişince hiçbir şey yer değiştirmez.
# Yazıların eni karakterle değil pikselle sabitlenir (0.25.0 CI dersi: karakter eni doğal eni sınırlamadı).
KILIT_SOL_EN = 760
KILIT_ARALIK = 56
KILIT_KART_EN = 960
KILIT_KART_BOY = 600
KILIT_KART_PAY = 28  # #kilit-kart dolgusu (CSS ile aynı)
KOD_BEKLEME_ON = "Kod art arda hatalı girildi."
KILIT_TUS_BOS_SN = 30  # açılan tuş takımı bu kadar dokunulmazsa kapanır
GUN_KART_EN = 232
GUN_KART_BOY = 128
DURAN_SUTUN_EN = KILIT_KART_EN - 2 * KILIT_KART_PAY
DURAN_SUTUN_BOY = KILIT_KART_BOY - 2 * KILIT_KART_PAY
DURAN_SOL_PAY = 24  # #duran-kutu sol dolgusu (CSS ile aynı)
DURAN_CIZGI = 6  # #duran-kutu sol çizgisi (CSS ile aynı)
DURAN_YAZI_EN = DURAN_SUTUN_EN - DURAN_SOL_PAY - DURAN_CIZGI
DURAN_BASLIK_SATIRI = 2
GORSEL_BUYUK_SN = 60  # kilit ekranında büyütülen görsel bu kadar sonra karta döner (0.29.0, kural 45)
GORSEL_ISTEK_SN = 10  # servise istenen görsel gelmezse yeniden istenir
GORSEL_BUYUTME = 3.0  # küçük görsel en çok bu kadar büyütülür (4K tahtada 1920 piksellik görsel de ekranı doldurur)
GORSEL_BELLEK = 2  # çözülmüş en çok görsel (görünen ve sıradaki)
GORSEL_METIN_SINIRI = 1_500_000  # 1 MB görselin base64 hâli + pay
DURAN_ELLE_SN = 60  # Önceki/Sonraki ile seçilen duyuru bu kadar kalır, sonra en yenisine döner
# (düz metin uzunluğu sınırı, CSS sınıfı, satır sınırı); yazı boyları STIL_OLCU'da (30 / 26 / 22).
DURAN_METIN_SINIFLARI = ((260, "", 9), (460, "orta", 11), (None, "kucuk", 13))
KILIT_BOS_METNI = "Bu tahta kilitli"
_YARIM_GUN_SN = 43200


def kilit_saat_farki(veri) -> int:
    """Servisin `gun_programi.saat_farki` alanı (sunucunun saati − tahtanın saati, sn); yoksa ya da bozuksa 0."""
    fark = veri.get("saat_farki") if isinstance(veri, dict) else 0
    if isinstance(fark, bool) or not isinstance(fark, int) or not -_YARIM_GUN_SN <= fark <= _YARIM_GUN_SN:
        return 0
    return fark


def duzeltilmis_an(saat_farki: int = 0, tahta_an: float | None = None) -> tuple[str, str]:
    """(tarih "YYYY-AA-GG", saat "SS:DD"): tahtanın saati + sunucudan ölçülen fark.

    Tahtanın saati ya da saat dilimi yanlışsa "şimdiki ders" ve tarih karşılaştırması bununla doğru yapılır.
    Büyük saat (üstteki `#saat`) tahtanın kendi saatini göstermeyi sürdürür; yalnız program hesabı düzeltilir.
    """
    yerel = time.localtime((time.time() if tahta_an is None else tahta_an) + saat_farki)
    return time.strftime("%Y-%m-%d", yerel), time.strftime("%H:%M", yerel)


def _dakika(saat: str) -> int:
    return int(saat[:2]) * 60 + int(saat[3:5])


def ders_ozeti(satirlar: list[dict], an: str | None, eksik: bool = False) -> dict:
    """Şimdiki ve sıradaki ders (saf). `satirlar`: `gunluk_program_gorunumu`nun doğruladığı, saate göre sıralı
    BÜTÜN satırlar; `an`: düzeltilmiş "SS:DD" (None: tarih sunucununkinden farklı → özet yok).

    durum: "ders" (baslangic ≤ an < bitis olan ders var) · "teneffus" (önce ders bitti, sırada ders var) ·
    "once" (ilk dersten önce) · "bitti" (son ders de bitti) · "" (özet gösterilmez).
    `kalan_dk`: şimdiki dersin bitişine kalan dakika (son dakikada 1). `ek`: aynı anda süren öbür satır sayısı
    (birden çok şubesi olan tahta).

    `eksik`: tahtaya inen liste günün tamamı değil (sunucu kesti ya da bir şubenin satırlarını atladı). Bu durumda
    elde ders kalmaması "dersler bitti" demek DEĞİLDİR: durum "" kalır (blok üretilmez). Süren ders varsa "ders"
    durumu ve ŞİMDİ bloğu kalır; sıradaki bilinmiyorsa yazılmaz.
    """
    ozet = {"durum": "", "simdi": None, "siradaki": None, "kalan_dk": None, "ek": 0}
    if not satirlar or not isinstance(an, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", an):
        return ozet
    suren = [s for s in satirlar if s["baslangic"] <= an < s["bitis"]]
    ozet["siradaki"] = next((s for s in satirlar if s["baslangic"] > an), None)
    if suren:
        ozet.update(durum="ders", simdi=suren[0], ek=len(suren) - 1,
                    kalan_dk=max(1, _dakika(suren[0]["bitis"]) - _dakika(an)))
    elif ozet["siradaki"] is None:
        ozet["durum"] = "" if eksik else "bitti"
    else:
        ozet["durum"] = "teneffus" if any(s["bitis"] <= an for s in satirlar) else "once"
    return ozet


def ders_ozeti_bloklari(ozet: dict, tek_sube: bool = True) -> list[dict]:
    """Özetin ekrandaki blokları (saf): [{"tur": "simdi"|"sonra"|"bitti", "baslik", "ayrinti"}], en çok iki blok.

    "ŞİMDİ · 3. ders · Matematik" / "10:40–11:20 · 12 dk kaldı · Ayşe Yılmaz";
    "SIRADAKİ · 4. ders · Fizik" / "11:30'da · Ali Demir". Öğretmen yoksa o parça yazılmaz; tahtanın birden çok
    şubesi varsa şube başlığa girer ("ŞİMDİ · 9/A · 3. ders · …"). Son dersten sonra tek satır: KILIT_DERSLER_BITTI.
    """

    def baslik(etiket, satir):
        return " · ".join([etiket, *([] if tek_sube else [satir["sube"]]), f"{satir['ders_no']}. ders", satir["ders"]])

    bloklar = []
    simdi, siradaki = ozet.get("simdi"), ozet.get("siradaki")
    if simdi:
        ayrinti = [f"{simdi['baslangic']}–{simdi['bitis']}", f"{ozet.get('kalan_dk') or 1} dk kaldı"]
        if simdi.get("ogretmen"):
            ayrinti.append(simdi["ogretmen"])
        if ozet.get("ek"):
            ayrinti.append(f"+{ozet['ek']} ders")
        bloklar.append({"tur": "simdi", "baslik": baslik("ŞİMDİ", simdi), "ayrinti": " · ".join(ayrinti)})
    if siradaki:
        ayrinti = [saat_eki(siradaki["baslangic"]), *([siradaki["ogretmen"]] if siradaki.get("ogretmen") else [])]
        bloklar.append({"tur": "sonra", "baslik": baslik("SIRADAKİ", siradaki), "ayrinti": " · ".join(ayrinti)})
    if ozet.get("durum") == "bitti":
        bloklar.append({"tur": "bitti", "baslik": KILIT_DERSLER_BITTI, "ayrinti": ""})
    return bloklar


def ders_ilerleme(ozet: dict) -> float | None:
    """Süren dersin geçen kısmı (0–1, saf); ders sürmüyorsa None. Dakika çözünürlüğündedir (dakikada bir çizilir)."""
    simdi, kalan = (ozet or {}).get("simdi"), (ozet or {}).get("kalan_dk")
    if not simdi or not isinstance(kalan, int):
        return None
    toplam = _dakika(simdi["bitis"]) - _dakika(simdi["baslangic"])
    if toplam <= 0:
        return None
    return max(0.0, min(1.0, 1 - kalan / toplam))


def gun_sayaclari_gorunumu(durum: dict) -> list[dict]:
    """Kilit ekranındaki gün kartları (0.26.0, saf): [{"ad", "sayi", "alt"}], en çok sayac.GUN_EN_COK. Servis süzdüğü
    listeyi gönderir; ekran yine doğrular (bozuk öğe atlanır)."""
    kartlar = []
    for oge in (durum or {}).get("sayaclar") or []:
        if not isinstance(oge, dict) or not isinstance(oge.get("ad"), str) or not oge["ad"].strip():
            continue
        gun = oge.get("gun")
        if isinstance(gun, bool) or not isinstance(gun, int) or not 0 <= gun <= sayac.GUN_EN_BUYUK:
            continue
        kartlar.append({"ad": oge["ad"].strip()[: sayac.AD_EN_UZUN],
                        "sayi": "Bugün" if gun == 0 else str(gun), "alt": "" if gun == 0 else "gün kaldı"})  # fmt: skip
        if len(kartlar) >= sayac.GUN_EN_COK:
            break
    return kartlar


def sayac_gorunumu(deneme) -> dict | None:
    """Tam ekran sayaç sayfası (0.26.0, saf). `deneme`: servisin `deneme` alanı. Dönüş None ya da
    {"ad", "kalan_metni", "oran", "bitis", "son", "doldu", "dugme", "kodlu"}: `oran` geçen süre (0–1), `son` son
    10 dakika, `dugme` kapatma düğmesinin yazısı, `kodlu` kapatmak kilit kodu ister (süren panel denemesi)."""
    if not isinstance(deneme, dict) or not isinstance(deneme.get("ad"), str):
        return None
    toplam = deneme.get("toplam")
    kalan = deneme.get("kalan")
    if isinstance(toplam, bool) or not isinstance(toplam, int) or toplam <= 0:
        return None
    kalan = max(0, int(kalan)) if isinstance(kalan, int) and not isinstance(kalan, bool) else 0
    doldu = deneme.get("doldu") is True or kalan <= 0
    saat = deneme.get("bitis_saati") if isinstance(deneme.get("bitis_saati"), str) else ""
    panel = deneme.get("kaynak") == "panel"
    return {
        "ad": deneme["ad"][: sayac.AD_EN_UZUN],
        "kalan_metni": "Süre doldu" if doldu else sayac.kalan_metni(kalan),
        "oran": 1.0 if doldu else max(0.0, min(1.0, 1 - kalan / toplam)),
        "bitis": (f"Bitiş {saat}" if saat else "") if not doldu else "",
        "son": not doldu and kalan <= sayac.SON_UYARI_SN,
        "doldu": doldu,
        "dugme": "Kapat" if doldu or not panel else "Gizle",
        "kodlu": panel and not doldu and deneme.get("gizle_kodsuz") is not True,
    }


def kilit_program_satir_metni(satir: dict, tek_sube: bool, en: int = KILIT_PROGRAM_SATIR_HARF) -> str:
    """Liste satırı (saf): "3. 10:40–11:20 · Matematik · Ayşe Yılmaz"; birden çok şube varsa şube satırda kalır
    ("3. 10:40–11:20 · 9/A · Matematik · Ayşe Yılmaz"). Öğretmen yoksa o parça yazılmaz.

    Satır `en` karakteri aşıyorsa öğretmen görünür kalsın diye DERS ADI "…" ile kısaltılır (en az 8 karakter kalır);
    yine de sığmazsa etiket sondan kesilir (Pango).
    """
    on = [f"{satir['ders_no']}. {satir['baslangic']}–{satir['bitis']}", *([] if tek_sube else [satir["sube"]])]
    ders, ogretmen = satir["ders"], satir.get("ogretmen") or ""
    son = [ogretmen] if ogretmen else []
    yazi = " · ".join([*on, ders, *son])
    if ogretmen and len(yazi) > en:
        kalan = en - (len(yazi) - len(ders))
        if kalan >= 8:
            yazi = " · ".join([*on, ders[: kalan - 1].rstrip() + "…", *son])
    return yazi


def gorsel_olcusu(en: int, boy: int, alan_en: int, alan_boy: int, en_cok_kat: float = 1.0) -> tuple[int, int]:
    """Görselin alana oranı bozulmadan sığan ölçüsü; küçük görsel en çok `en_cok_kat` kadar büyütülür."""
    if en <= 0 or boy <= 0:
        return 1, 1
    oran = min(en_cok_kat, alan_en / en, alan_boy / boy)
    return max(1, int(en * oran)), max(1, int(boy * oran))


def duran_metin_sinifi(metin: str) -> tuple[str, int]:
    """Duran duyuru metninin (sınıf, satır sınırı); uzunluk biçim işaretleri atılmış metinden."""
    uzunluk = len(bicim.duz(metin))
    for sinir, sinif, satir in DURAN_METIN_SINIFLARI:
        if sinir is None or uzunluk <= sinir:
            return sinif, satir
    return DURAN_METIN_SINIFLARI[-1][1:]  # pragma: no cover


def duran_duyuru_gorunumu(durum: dict, sayfa: int | None = 0, vurgu: str = "") -> dict:
    """Kilit ekranının duyuru sütunu (saf; test edilir). `sayfa` None ise en yenisi (ilk öğe).

    Dönen: {"gorunur", "baslik", "pango", "sinif", "satir", "sayfa", "sayfa_sayisi", "sayfa_metni"}. Eski servis
    alanı göndermez ya da bozuk gönderirse sütun gizlidir. Başlık boşsa "Duyuru" yazılır."""
    ham = durum.get("duran_duyurular") if isinstance(durum, dict) else None
    liste = [d for d in ham if isinstance(d, dict) and isinstance(d.get("metin"), str)
             and (d["metin"].strip() or d.get("gorselli") is True)] if isinstance(ham, list) else []  # fmt: skip
    if not liste:
        return {"gorunur": False, "baslik": "", "pango": "", "sinif": "", "satir": DURAN_METIN_SINIFLARI[0][2], "sayfa": 0, "sayfa_sayisi": 0, "sayfa_metni": "", "oge": None}
    sayi = len(liste)
    sayfa = 0 if sayfa is None else max(0, min(int(sayfa), sayi - 1))
    oge = liste[sayfa]
    sinif, satir = duran_metin_sinifi(oge["metin"])
    baslik = oge.get("baslik") if isinstance(oge.get("baslik"), str) else ""
    return {
        "gorunur": True,
        "baslik": baslik.strip() or "Duyuru",
        "pango": bicim.pango(oge["metin"], vurgu),
        "sinif": sinif,
        "satir": satir,
        "sayfa": sayfa,
        "sayfa_sayisi": sayi,
        "sayfa_metni": f"{sayfa + 1} / {sayi}" if sayi > 1 else "",
        "oge": oge,  # görseller (0.29.0): gorsel.slaytlar bundan çıkar
    }


def gunluk_program_gorunumu(durum: dict, sayfa: int | None = 0, bugun: str | None = None,
                            simdi: str | None = None, tahta_an: float | None = None) -> dict:  # fmt: skip
    """Kilit için ders/sınıf/saat (ve varsa dersin öğretmeni) alanlarından oluşan, sınırlı ve sayfalı görünüm.

    Yalnız izinli alanlar kopyalanır (öğrenci, liste, kimlik… geçmez); `ogretmen` 0.24.0'dan beri izinlidir ve
    sunucu onu yalnız ayar açıkken gönderir. Sunucu programı göndermezse (anahtar yok: eski sunucu;
    `null`: program ya da şube yok) kutu hiç gösterilmez. Esas alınan tarih SUNUCUNUN gönderdiğidir:
    tahtanın saati yanlışsa program kaybolmaz, başlık "Bugünün" yerine o tarihi taşır. Eskimiş
    programı servis kaldırır (`gecerli_sn`, gece yarısı); burada tahtanın saatine göre gizlenmez.

    "Şimdi" tahtanın saati + `saat_farki`'dır (`duzeltilmis_an`; `bugun`/`simdi` verilirse onlar — test). Tarih
    sunucununkinden farklıysa şimdiki/sıradaki ders özeti (`ozet`, `bloklar`) ve satır vurgusu (`simdiki`) boştur.

    Program eksikse (`eksik`: sunucunun bayrağı tam `True` ise ya da gelen satır sayısı KILIT_PROGRAM_SATIR_SINIRI'na
    ulaştıysa — bayrağı bilmeyen eski sunucu da listeyi orada keser) "Bugünün dersleri bitti." bloğu ÜRETİLMEZ:
    kesilen dersler sürüyor olabilir. Tam sınır kadar dersi olan günde de yazılmaz (zararsız yöndeki hata).

    `sayfa=None`: şimdiki ya da sıradaki dersin sayfası; bütün dersler bittiyse son sayfa, tarih farklıysa ilk sayfa.
    Bütün satırlar tek şubedeyse şube başlığa taşınır (`tek_sube`) ve satır metninden çıkar.
    """
    bos = {"gorunur": False, "baslik": KILIT_PROGRAM_BASLIK, "satirlar": [], "satir_metinleri": [], "simdiki": [],
           "tek_sube": "", "ozet": ders_ozeti([], None), "bloklar": [], "eksik": False,
           "ileti": "", "sayfa": 0, "sayfa_sayisi": 1, "sayfa_metni": ""}
    veri = durum.get("gun_programi") if isinstance(durum, dict) else None
    if not isinstance(veri, dict):
        return bos
    tarih = veri.get("tarih")
    try:
        if not isinstance(tarih, str):
            return bos
        gun = date.fromisoformat(tarih)
    except ValueError:
        return bos
    duzeltilmis_tarih, duzeltilmis_saat = duzeltilmis_an(kilit_saat_farki(veri), tahta_an)
    bugun_mu = gun.isoformat() == (bugun or duzeltilmis_tarih)
    baslik = KILIT_PROGRAM_BASLIK if bugun_mu else f"{gun.day} {AYLAR[gun.month - 1]} {GUNLER[gun.weekday()]} ders programı"

    def metin(deger, en_cok):
        if not isinstance(deger, str) or any(ord(h) < 32 or ord(h) == 127 for h in deger):
            return ""
        sonuc = " ".join(deger.split())
        if len(sonuc) > en_cok or re.search(r"(?<!\d)\d{11}(?!\d)", sonuc):
            return ""
        return sonuc

    satirlar, gorulen = [], set()
    kaynak = veri.get("dersler")
    eksik = veri.get("eksik") is True or (isinstance(kaynak, list) and len(kaynak) >= KILIT_PROGRAM_SATIR_SINIRI)
    if isinstance(kaynak, list):
        for satir in kaynak[:KILIT_PROGRAM_SATIR_SINIRI]:
            if not isinstance(satir, dict):
                continue
            no = satir.get("ders_no")
            bas, bit = satir.get("baslangic"), satir.get("bitis")
            sube = metin(satir.get("sube"), KILIT_PROGRAM_SUBE_SINIRI)
            ders = metin(satir.get("ders_adi"), KILIT_PROGRAM_DERS_ADI_SINIRI)
            saat_deseni = r"(?:[01]\d|2[0-3]):[0-5]\d"
            if (isinstance(no, bool) or not isinstance(no, int) or not 1 <= no <= KILIT_PROGRAM_DERS_NO_SINIRI
                    or not isinstance(bas, str) or not re.fullmatch(saat_deseni, bas)
                    or not isinstance(bit, str) or not re.fullmatch(saat_deseni, bit)
                    or bit <= bas or not sube or not ders):
                continue
            kimlik = (bas, bit, no, sube, ders)
            if kimlik in gorulen:
                continue
            gorulen.add(kimlik)
            # Öğretmen bozuksa (uzun, denetim karakterli, 11 haneli sayı içeren) yalnız o parça atılır; ders kalır.
            satirlar.append({"ders_no": no, "baslangic": bas, "bitis": bit, "sube": sube, "ders": ders,
                             "ogretmen": metin(satir.get("ogretmen"), KILIT_PROGRAM_OGRETMEN_SINIRI)})
    satirlar.sort(key=lambda s: (s["baslangic"], s["ders_no"], s["sube"], s["ders"]))
    subeler = {s["sube"] for s in satirlar}
    tek_sube = next(iter(subeler)) if len(subeler) == 1 else ""
    if tek_sube:
        baslik = f"{baslik} · {tek_sube}"
    an = (simdi if isinstance(simdi, str) else duzeltilmis_saat) if bugun_mu else None
    ozet = ders_ozeti(satirlar, an, eksik)
    sayfa_sayisi = max(1, math.ceil(len(satirlar) / KILIT_PROGRAM_SAYFA_SATIRI))
    if sayfa is None:
        sayfa = 0
        if an is not None and satirlar:
            sira = next((i for i, s in enumerate(satirlar) if s["bitis"] > an), len(satirlar) - 1)
            sayfa = sira // KILIT_PROGRAM_SAYFA_SATIRI
    sayfa = min(max(sayfa if isinstance(sayfa, int) and not isinstance(sayfa, bool) else 0, 0), sayfa_sayisi - 1)
    bas = sayfa * KILIT_PROGRAM_SAYFA_SATIRI
    gorunen = satirlar[bas:bas + KILIT_PROGRAM_SAYFA_SATIRI]
    # Sunucunun iletisi dersler varken de gösterilir (ör. "Bugün program değişti").
    ileti = metin(veri.get("ileti"), KILIT_PROGRAM_ILETI_SINIRI)
    return {"gorunur": True, "baslik": baslik, "satirlar": gorunen,
            "satir_metinleri": [kilit_program_satir_metni(s, bool(tek_sube)) for s in gorunen],
            # Görünen sayfada şu an süren derslerin sırası (liste vurgusu).
            "simdiki": [i for i, s in enumerate(gorunen) if an is not None and s["baslangic"] <= an < s["bitis"]],
            "tek_sube": tek_sube, "ozet": ozet, "bloklar": ders_ozeti_bloklari(ozet, bool(tek_sube) or not satirlar),
            "eksik": eksik,
            "ileti": ileti or ("" if satirlar else "Bugün için ders programı yok."), "sayfa": sayfa,
            "sayfa_sayisi": sayfa_sayisi, "sayfa_metni": f"{sayfa + 1} / {sayfa_sayisi}"}


def logo_olcusu(en: int, boy: int, olcek: float = 1.0) -> tuple[int, int]:
    """Logoyu bant yüksekliğine (1920x1080'de 96 px) ölçekler; genişlik 320 px'i aşarsa ona göre
    küçültür. İki sınır da ekran ölçeğiyle çarpılır."""
    if en <= 0 or boy <= 0:
        return 0, 0
    sinir_boy, sinir_en = olcekle(LOGO_BOY, olcek), olcekle(LOGO_EN, olcek)
    yeni_en, yeni_boy = round(en * sinir_boy / boy), sinir_boy
    if yeni_en > sinir_en:
        yeni_en, yeni_boy = sinir_en, max(1, round(boy * sinir_en / en))
    return max(1, yeni_en), yeni_boy


AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


class Baglanti:
    """Servise bağlanır, kopunca yeniden dener; gelen her satırı işleve verir."""

    def __init__(self, gelen, koptu):
        self.gelen, self.koptu = gelen, koptu
        self.soket = None
        self.kilit = threading.Lock()
        self.merhaba = {}

    def gonder(self, mesaj: dict) -> bool:
        """Servise satır yollar; servis bağlı değilse ya da yazılamadıysa False."""
        with self.kilit:
            if self.soket is None:
                return False
            try:
                self.soket.sendall((json.dumps(mesaj, ensure_ascii=False) + "\n").encode("utf-8"))
                return True
            except OSError:
                return False

    def calis(self):
        while True:
            try:
                soket = socket.create_connection(("127.0.0.1", ayar.YEREL_PORT), timeout=5)
                soket.settimeout(None)
            except OSError:
                self.koptu()
                time.sleep(3)
                continue
            with self.kilit:
                self.soket = soket
            self.gonder(dict(self.merhaba, tur="merhaba"))
            try:
                with soket.makefile("rb") as akis:
                    for satir in akis:
                        try:
                            mesaj = json.loads(satir.decode("utf-8"))
                        except ValueError:
                            continue
                        self.gelen(mesaj)
            except OSError:
                pass
            with self.kilit:
                self.soket = None
            self.koptu()
            time.sleep(2)


def _ortam_bilgisi() -> dict:
    return {
        "surum": __version__,
        "oturum_turu": os.environ.get("XDG_SESSION_TYPE", ""),
        "masaustu": os.environ.get("XDG_CURRENT_DESKTOP", ""),
        "wayland": bool(os.environ.get("WAYLAND_DISPLAY")),
        # Açılışta kilit (0.9.0): yardımcının başladığı an (açılıştan saniye); servis oturumun yaşını bundan bulur.
        "oturum_baslangic": sistem.surec_baslangici(),
    }


def tek_ornek_yolu(ortam: dict | None = None) -> str | None:
    """Aynı oturumda (aynı kullanıcı + aynı ekran) tek yardımcı çalışsın diye kilit dosyasının yolu.

    Yalnız kullanıcıya özel XDG_RUNTIME_DIR kullanılır (/run/user/UID, 0700): /tmp'de başka bir hesap
    aynı adlı dosyayı önceden açıp kilit ekranını engelleyemesin. Dizin yoksa tek örnek denetimi yapılmaz.
    """
    ortam = os.environ if ortam is None else ortam
    dizin = ortam.get("XDG_RUNTIME_DIR") or ""
    if not dizin or not os.path.isdir(dizin):
        return None
    ekran_adi = re.sub(r"[^A-Za-z0-9_.-]", "_", ortam.get("WAYLAND_DISPLAY") or ortam.get("DISPLAY") or "yok")[:40]
    return os.path.join(dizin, f"tahta-ekran-{ekran_adi}.kilit")


def _tek_ornek_al():
    """Kilidi alır ve dosyayı açık tutar (süreç bitince çekirdek bırakır; eski dosya sorun değildir).
    Başka bir yardımcı tutuyorsa None döner. Denetim yapılamıyorsa (dizin yok, fcntl yok) True."""
    yol = tek_ornek_yolu()
    if yol is None:
        return True
    try:
        import fcntl

        dosya = open(yol, "a")  # noqa: SIM115 — süreç boyunca açık kalır
        fcntl.flock(dosya.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return dosya
    except BlockingIOError:
        return None
    except (OSError, ImportError):
        return True


def _uid() -> int | None:
    return os.getuid() if hasattr(os, "getuid") else None


def calistir() -> int:
    # 0.26.1: tanılama günlüğü (ekran_gunlugu.py; yalnız olay adları ve sayılar, kişi verisi yok).
    gunluk = ekran_gunlugu.Gunluk()
    yeniden = bool(os.environ.pop(ekran_gunlugu.YENIDEN_ORTAM, ""))
    tek = _tek_ornek_al()
    gunluk.yaz("basladi", surum=__version__, ppid=os.getppid() if hasattr(os, "getppid") else -1,
               yeniden=yeniden, tek=tek is not None, diger=ekran_gunlugu.diger_yardimcilar())  # fmt: skip
    if tek is None:
        # Bu oturumda yardımcı zaten çalışıyor (otomatik başlatma + elle başlatma): ikinci pencere/düğme açılmaz.
        print("Ekran yardımcısı bu oturumda zaten çalışıyor.", file=sys.stderr)
        return 0
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        gi.require_version("GdkPixbuf", "2.0")
        gi.require_version("Pango", "1.0")
        from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango
    except Exception as hata:  # kitaplık yoksa servise bildirilir, tanılamada görünür
        bilgi = dict(_ortam_bilgisi(), arayuz="yok", hata=f"{type(hata).__name__}: {hata}")
        baglanti = Baglanti(lambda m: None, lambda: None)
        baglanti.merhaba = bilgi
        print(f"Ekran kitaplığı yüklenemedi: {hata}", file=sys.stderr)
        baglanti.calis()
        return 2
    # Otomatik başlatma görüntü sunucusu hazır olmadan çalışırsa (oturum açılışında yarış) hemen
    # çökmeden bir süre beklenir; yardımcı hiç başlamazsa kilit yeni oturumda geri gelmezdi (G2).
    for _ in range(30):
        if Gdk.Screen.get_default() is not None:
            break
        sonuc = Gtk.init_check(sys.argv)
        if (sonuc[0] if isinstance(sonuc, tuple) else sonuc) and Gdk.Screen.get_default() is not None:
            break
        time.sleep(2)
    if Gdk.Screen.get_default() is None:
        print("Görüntü sunucusuna bağlanılamadı (DISPLAY).", file=sys.stderr)
        return 3

    gunluk.hata_kancasi_kur()

    class Ekran:
        def __init__(self):
            self.gunluk = gunluk
            self.durum = None
            self.girilen = ""
            self.gorunur = False
            self.klavye_kilidi = "denenmedi"
            self.kilit_modu = False
            self.kopma_zamani = None
            self.bantlar = []  # her sayfanın üst bandı: (logo_kutu, logo_resmi, okul, sag)
            self.logo_pixbuf = None
            self.logo_sha = None
            # Sınav / gözetmen (A4): kod sayfası yalnız bu yardımcıda açılır (servise kod gidene dek);
            # yoklama işaretleri ızgara açıkken yalnız burada tutulur, sayfadan çıkınca silinir.
            self.gozetmen_kod_acik = False
            self.gozetmen_girilen = ""
            self.gozetmen_dokunma = 0.0
            self.izgara_oturum = None
            self.izgara_isaret: set[int] = set()
            self.izgara_dugmeleri: dict[int, tuple] = {}
            self.liste_imza = None
            self.sinav_altlari = []  # her sınav sayfasının alt satırı: (saat, bilgi, çevrimdışı düğmesi)
            # Ders yoklaması (A5): girilen kod/PIN yalnız gönderilene dek burada; liste düğmeleri
            # yoklama kapanınca yok edilir (etiketler bellekte kalmaz).
            self.yk_oturum = None
            self.yk_adim = "kod"  # "kod" | "pin"
            self.yk_kod = ""
            self.yk_pin = ""
            self.yk_liste_imza = None
            self.yk_secim_imza = None
            self.yk_dugmeler: dict[int, dict] = {}  # id -> düğme kaydı (yalnız görünen sayfa)
            self.yk_durumlar: dict[int, str] = {}  # id -> "yok" | "gec" (bütün sayfalar; yoklama kapanınca silinir)
            self.yk_gec_secilebilir = False
            self.yk_duzey = None  # seçim görünümünde gösterilen düzey (yerel; servise gitmez)
            self.yk_duzey_sube = None
            self.yk_usb = False  # PIN sayfası USB kipinde (öğretmen kodu sorulmaz)
            self.usb_girilen = ""  # kilit açma PIN'i: yalnız gönderilene dek burada
            self.tk_kod, self.tk_pin = "", ""  # telefon koduyla açma (0.31.0): yalnız gönderilene dek burada
            self.yk_guncelleniyor = False
            self.kilit_program_sayfa = 0
            self.kilit_program_tarih = None
            self.kilit_program_elle_bitis = 0.0  # Önceki/Sonraki seçimi bu ana dek (monotonik) korunur
            self.duran_sayfa = 0
            self.duran_elle_bitis = 0.0  # Önceki/Sonraki seçimi bu ana dek (monotonik) korunur
            # Duyuru görselleri (0.29.0, kural 45): baytlar servisten özetle istenir; en çok iki çözülmüş görsel durur.
            self.gorsel_bellek = {}  # özet -> GdkPixbuf (sıra: en eski kullanılan önde)
            self.gorsel_istek = {}  # özet -> istenme anı (monotonik)
            self.gorsel_bozuk = set()  # çözülemeyen görseller: atlanır
            self.duyuru_sira = gorsel.Sira()
            self.duran_sira = gorsel.Sira()
            self.gorsel_buyuk = None  # kilit ekranında büyütülen görselin (duyuru kimliği, özet) çifti
            self.gorsel_buyuk_an = 0.0
            self.duran_kipi = False  # kilit sayfasında duyuru kartı görünüyor
            self.tus_acik = False  # kilit sayfasında tuş takımı katmanı açık (0.26.0)
            self.tus_dokunma = 0.0
            self.sayac_kod_acik = False  # sayaç sayfasında gizleme kodu görünümü (0.26.0)
            self.sayac_girilen = ""
            self.sayac_dokunma = 0.0
            self.kilit_program_cizim = None  # son çizimin (tarih, dakika, elle seçim) anahtarı: _saniye yalnız değişince çizer
            # Ekran ölçeği: pencerenin bulunduğu ekranın (monitör) boyutundan. Piksel ölçüleri
            # _olcu() ile kaydedilir; ölçek değişince (başka monitör, çözünürlük değişimi) yeniden uygulanır.
            self.pencere = None
            self.monitor = None
            self.ekran_en, self.ekran_boy = 0, 0
            self.olcek, self.dikey = None, False
            self._olcu_islevleri = []  # (işlev, 1920x1080 pikselleri)
            self._yon_kutulari = []  # dikey ekranda alt alta dizilen iki sütunlu gövdeler
            self.logo_olcekli = None  # (ölçek, pixbuf)

            # Sağlayıcılar: ölçüler ekran ölçeğiyle yüklenir; renkler tema değişince yenilenir.
            ekran = Gdk.Screen.get_default()
            self.olcu_saglayici = Gtk.CssProvider()
            self.olcu_saglayici.load_from_data(STIL_OLCU)
            Gtk.StyleContext.add_provider_for_screen(ekran, self.olcu_saglayici, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            self.palet = dict(ayar.VARSAYILAN_PALET)
            self.renk_saglayici = Gtk.CssProvider()
            self.renk_saglayici.load_from_data(renk_stili(self.palet).encode("ascii"))
            Gtk.StyleContext.add_provider_for_screen(
                ekran, self.renk_saglayici, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            # Giriş ekranı listesinin yazı boyu satır sayısına göre değişir (yalnız ölçü, ASCII).
            self.liste_saglayici = Gtk.CssProvider()
            self.liste_saglayici.load_from_data(b".liste-hucre { font-size: 32px; }")
            Gtk.StyleContext.add_provider_for_screen(
                ekran, self.liste_saglayici, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            # Çok satırlı duyurunun (şube oturma listesi) sütun yazı boyu da satır sayısına göre değişir.
            self.duyuru_saglayici = Gtk.CssProvider()
            self.duyuru_saglayici.load_from_data(b".duyuru-sutun { font-size: 32px; }")
            Gtk.StyleContext.add_provider_for_screen(
                ekran, self.duyuru_saglayici, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            self.duyuru_imza = None
            # Ölçek sayfalar kurulmadan hesaplanır: pencere henüz yokken birincil monitör esas alınır,
            # pencere o monitörde tam ekran açılır (_tam_ekran); sonra pencerenin bulunduğu monitör izlenir.
            self._ekran_denetle()
            ekran.connect("monitors-changed", lambda *_: self._ekran_degisti())
            ekran.connect("size-changed", lambda *_: self._ekran_degisti())
            self.pencere = Gtk.Window(title="Tahta Kontrol")
            self.pencere.set_decorated(False)
            self.pencere.set_keep_above(True)
            self.pencere.set_skip_taskbar_hint(True)
            self.pencere.set_skip_pager_hint(True)
            self.pencere.stick()
            self.pencere.connect("delete-event", lambda *_: True)

            self.yigin = Gtk.Stack()
            # GtkStack varsayılan olarak bütün sayfaların EN BÜYÜĞÜNE göre boyutlanır: bir sayfadaki
            # sığmayan öğe görünmediği hâlde kilit ve duyuru ekranını da taşırırdı. Yalnız görünen
            # sayfa ölçülür; ölçek de her sayfanın ekrana sığmasını sağlar (scripts/ekran_olcum.py).
            self.yigin.set_hhomogeneous(False)
            self.yigin.set_vhomogeneous(False)
            self.pencere.add(self.yigin)
            self.yigin.add_named(self._kilit_sayfasi(), "kilit")
            self.yigin.add_named(self._duyuru_sayfasi(), "duyuru")
            self.yigin.add_named(self._video_sayfasi(), "video")
            self.yigin.add_named(self._kapatma_sayfasi(), "kapatma")
            self.yigin.add_named(self._sayac_sayfasi(), "sayac")
            self.yigin.add_named(self._acil_sayfasi(), "acil")
            # Sınav ve gözetmen sayfaları da show_all()'dan ÖNCE eklenir (GtkStack tuzağı).
            self.yigin.add_named(self._sinav_giris_sayfasi(), "sinav-giris")
            self.yigin.add_named(self._sinav_sayfasi(), "sinav")
            self.yigin.add_named(self._gozetmen_kod_sayfasi(), "gozetmen-kod")
            self.yigin.add_named(self._gozetmen_menu_sayfasi(), "gozetmen-menu")
            self.yigin.add_named(self._gozetmen_yoklama_sayfasi(), "gozetmen-yoklama")
            # Ders yoklaması sayfaları (A5) da show_all()'dan ÖNCE eklenir (GtkStack tuzağı).
            self.yigin.add_named(self._yoklama_pin_sayfasi(), "yoklama-pin")
            self.yigin.add_named(self._yoklama_liste_sayfasi(), "yoklama-liste")
            self.yigin.add_named(self._yoklama_onay_sayfasi(), "yoklama-onay")
            self.yigin.add_named(self._yoklama_ileti_sayfasi(), "yoklama-ileti")
            # USB anahtar (0.11.0): kilit açma PIN sayfası da show_all()'dan ÖNCE eklenir (GtkStack tuzağı).
            self.yigin.add_named(self._usb_pin_sayfasi(), "usb-pin")
            self.yigin.add_named(self._telefon_pin_sayfasi(), "telefon-pin")
            # Fiziksel klavyeden rakam (yalnız yoklama PIN sayfasında; kilit davranışı değişmez).
            self.pencere.connect("key-press-event", self._tus_basildi)
            self.pencere_sinifi = None  # "acil" | "tatbikat" | None
            # Sayfalar pencere açılmadan görünür kılınır: GtkStack, görünür olmayan
            # bir sayfaya geçiş isteğini yok sayar ve ilk sayfada (kilit) kalır.
            self.yigin.show_all()
            # Logo gelene kadar logo kutuları gizli (pencere show() ile açılır, show_all() değil).
            for logo_kutu, *_ in self.bantlar:
                logo_kutu.set_visible(False)

            geometri = self._geometri()
            self.baglanti = Baglanti(
                lambda m: GLib.idle_add(self._mesaj, m), lambda: GLib.idle_add(self._koptu)
            )
            # Yüzer düğme (0.9.0, G3): kurulamazsa ekran düğmesiz çalışır (kilit ve duyuru etkilenmez).
            self.yuzer = None
            try:
                from . import yuzer

                self.yuzer = yuzer.kur(self)
            except Exception as hata:
                print(f"Yüzer düğme kurulamadı: {type(hata).__name__}: {hata}", file=sys.stderr)
            # Faaliyet bildirimi (0.27.0): kurulamazsa ekran bildirimsiz çalışır (yoklama listesindeki etiket yeter).
            self.faaliyet_bildirim = None
            try:
                self.faaliyet_bildirim = FaaliyetBildirimi(self)
            except Exception as hata:
                print(f"Faaliyet bildirimi kurulamadı: {type(hata).__name__}: {hata}", file=sys.stderr)
            # Yeni video bildirimi (0.30.0): kurulamazsa video yine yüzer düğmenin menüsündedir.
            self.video_bildirim = None
            try:
                self.video_bildirim = VideoBildirimi(self)
            except Exception as hata:
                print(f"Video bildirimi kurulamadı: {type(hata).__name__}: {hata}", file=sys.stderr)
            # USB anahtar bildirimi (0.11.0): kurulamazsa ekran bildirimsiz çalışır (kilit ekranındaki düğme yeter).
            self.usb_bildirim = None
            try:
                self.usb_bildirim = UsbBildirimi(self)
            except Exception as hata:
                print(f"USB bildirimi kurulamadı: {type(hata).__name__}: {hata}", file=sys.stderr)
            self.baglanti.merhaba = dict(
                _ortam_bilgisi(), arayuz="gtk3", genislik=geometri[0], yukseklik=geometri[1],
                dugme=self.yuzer is not None, bilesik=bool(ekran.is_composited()),
            )  # fmt: skip
            threading.Thread(target=self.baglanti.calis, daemon=True).start()
            self.ekran_klavyesi = ekran_klavyesi.Gizleyici(
                Gio, lambda hata: self.gunluk.yaz("ekran_klavyesi_hata", tur=type(hata).__name__)
            )
            GLib.timeout_add(1000, self._saniye)
            # 0.26.1: ana döngü 3 sn'den uzun takılırsa günlüğe nerede takıldığı yazılır.
            self.bekci = ekran_gunlugu.DonmaBekcisi(gunluk)
            GLib.timeout_add(500, self.bekci.nabiz)
            self.bekci.baslat()
            gunluk.yaz("ekran_kuruldu", yuzer=self.yuzer is not None, bilesik=bool(ekran.is_composited()),
                       genislik=geometri[0], yukseklik=geometri[1])  # fmt: skip

        def _geometri(self):
            """Pencerenin bulunduğu (ya da açılacağı) monitörün boyutu."""
            return self.ekran_en, self.ekran_boy

        # ---- ekran ölçeği ve monitör --------------------------------------------------------
        def _monitor_bul(self):
            """Pencere ekrandaysa bulunduğu monitör; değilse birincil (yoksa ilk) monitör."""
            gosterge = Gdk.Display.get_default()
            monitor = None
            gdk_pencere = self.pencere.get_window() if self.pencere is not None else None
            if gdk_pencere is not None and gdk_pencere.is_viewable():
                monitor = gosterge.get_monitor_at_window(gdk_pencere)
            if monitor is None:
                monitor = gosterge.get_primary_monitor() or gosterge.get_monitor(0)
            return monitor

        def _ekran_denetle(self) -> bool:
            """Monitörü ve ölçeği yeniden hesaplar; ölçek ya da yön değiştiyse bütün ölçüleri yeniden
            uygular ve True döner."""
            try:
                monitor = self._monitor_bul()
                alan = monitor.get_geometry()
                en, boy = alan.width, alan.height
            except Exception:
                monitor, en, boy = None, 0, 0
            self.monitor, self.ekran_en, self.ekran_boy = monitor, en, boy
            olcek, dikey = ekran_olcegi(en, boy), dikey_mi(en, boy)
            if (olcek, dikey) == (self.olcek, self.dikey):
                return False
            self.olcek, self.dikey = olcek, dikey
            self.olcu_saglayici.load_from_data(olcekli_stil(STIL_OLCU, olcek))
            for islev, pikseller in self._olcu_islevleri:
                islev(*(olcekle(p, olcek) for p in pikseller))
            yon = Gtk.Orientation.VERTICAL if dikey else Gtk.Orientation.HORIZONTAL
            for kutu in self._yon_kutulari:
                kutu.set_orientation(yon)
            # Sonradan kurulan içerik yeni ölçüyle yeniden kurulur ya da yeniden boyutlanır.
            self.liste_imza = self.duyuru_imza = self.yk_secim_imza = None
            self.logo_olcekli = None
            if getattr(self, "izgara_dugmeleri", None):
                olcu = izgara_dugme_olcusu(len(self.izgara_dugmeleri), en, boy, olcek)
                for dugme, _ in self.izgara_dugmeleri.values():
                    dugme.set_size_request(*olcu)
            self.yk_liste_imza = None  # öğrenci ızgarası yeni ölçekle (ve yönle) yeniden kurulur
            if self.durum:
                GLib.idle_add(self._yeniden_ciz)
            return True

        def _yeniden_ciz(self):
            self._ciz()
            return False

        def _ekran_degisti(self):
            """Monitör eklendi/çıkarıldı ya da çözünürlük değişti."""
            self._ekran_denetle()
            if self.gorunur:
                self._tam_ekran()
            if getattr(self, "yuzer", None) is not None:
                self.yuzer.ekran_degisti()
            if self.ekran_en:
                self.baglanti.gonder({"tur": "ekran_durumu", "genislik": self.ekran_en, "yukseklik": self.ekran_boy,
                                      "klavye_kilidi": self.klavye_kilidi})  # fmt: skip

        def _monitor_sirasi(self) -> int:
            gosterge = Gdk.Display.get_default()
            for sira in range(gosterge.get_n_monitors()):
                if gosterge.get_monitor(sira) == self.monitor:
                    return sira
            return 0

        def _tam_ekran(self):
            """Pencere ölçeğin hesaplandığı monitörde tam ekran olur (çok ekranlı kurulumda başka
            monitöre geçip yanlış boyla çizilmesin)."""
            try:
                self.pencere.fullscreen_on_monitor(self.pencere.get_screen(), self._monitor_sirasi())
            except Exception:
                self.pencere.fullscreen()

        def _o(self, piksel):
            return olcekle(piksel, self.olcek)

        def _olcu(self, islev, *pikseller):
            """1920x1080 pikselleriyle bir ölçü ayarı (boşluk, kenar, en küçük boy): şimdi ölçekli
            uygulanır, ölçek değişince yeniden uygulanır. Sabit piksel doğrudan VERİLMEZ."""
            self._olcu_islevleri.append((islev, pikseller))
            islev(*(olcekle(p, self.olcek) for p in pikseller))

        def _kutu(self, yon, aralik=0, iki_sutun=False):
            kutu = Gtk.Box(orientation=yon)
            if aralik:
                self._olcu(kutu.set_spacing, aralik)
            if iki_sutun:
                # Yan yana iki sütun (bilgi + tuş takımı): portre ekranda alt alta dizilir.
                self._yon_kutulari.append(kutu)
                if self.dikey:
                    kutu.set_orientation(Gtk.Orientation.VERTICAL)
            return kutu

        def _izgara(self, satir_araligi, sutun_araligi):
            izgara = Gtk.Grid()
            self._olcu(izgara.set_row_spacing, satir_araligi)
            self._olcu(izgara.set_column_spacing, sutun_araligi)
            return izgara

        def _kenar(self, oge, bas=0, son=0, ust=0, alt=0):
            for islev, piksel in ((oge.set_margin_start, bas), (oge.set_margin_end, son),
                                  (oge.set_margin_top, ust), (oge.set_margin_bottom, alt)):  # fmt: skip
                if piksel:
                    self._olcu(islev, piksel)

        def _ekle(self, kutu, cocuk, dolgu=0, genis=False, son=False):
            """pack_start/pack_end; dolgu (padding) 1920x1080 pikseliyle verilir ve ölçeklenir."""
            (kutu.pack_end if son else kutu.pack_start)(cocuk, genis, genis, 0)
            if dolgu:
                self._olcu(lambda p: kutu.child_set_property(cocuk, "padding", p), dolgu)

        def _kaydirma(self, icerik):
            """Uzun içerik dikey kaydırılır. Yatay kaydırma yalnız güvenlik ağıdır: ölçekli içerik
            normalde sığar; sığmazsa da pencere ekrandan taşmaz (kaydırma alanının en küçük eni
            içeriğe bağlı değildir), içerik kaydırılır. Ölçüm betiği bunu "taştı" sayar."""
            kaydirma = Gtk.ScrolledWindow()
            kaydirma.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
            kaydirma.set_shadow_type(Gtk.ShadowType.NONE)
            kaydirma.add(icerik)
            return kaydirma

        def _etiket(self, ad, metin=""):
            etiket = Gtk.Label(label=metin)
            etiket.set_name(ad)
            etiket.set_line_wrap(True)
            etiket.set_justify(Gtk.Justification.CENTER)
            return etiket

        def _ust_bant(self):
            """Okul kimliği bandı: solda logo, yanında okul adı, sağda tahta adı · derslik."""
            bant = self._kutu(Gtk.Orientation.HORIZONTAL, 28)
            bant.set_name("ust-bant")
            logo_kutu = Gtk.Box()
            logo_kutu.set_name("logo-kutu")
            logo_kutu.set_valign(Gtk.Align.CENTER)
            logo_resmi = Gtk.Image()
            logo_kutu.pack_start(logo_resmi, False, False, 0)
            okul = Gtk.Label(label="Tahta Kontrol")
            okul.set_name("okul")
            okul.set_xalign(0)
            okul.set_line_wrap(False)
            okul.set_ellipsize(Pango.EllipsizeMode.END)
            okul.set_hexpand(True)
            sag = Gtk.Label(label="")
            sag.set_name("bant-sag")
            sag.set_xalign(1)
            sag.set_ellipsize(Pango.EllipsizeMode.END)
            sag.set_max_width_chars(64)  # yer varken tahta adı · derslik kısaltılmasın (dar ekranda kısalır)
            bant.pack_start(logo_kutu, False, False, 0)
            bant.pack_start(okul, True, True, 0)
            bant.pack_end(sag, False, False, 0)
            self.bantlar.append((logo_kutu, logo_resmi, okul, sag))
            return bant

        def _sayfa(self, govde):
            """Sayfa iskeleti: üstte bant, altında ortalanmış gövde (sığmazsa kaydırılır)."""
            sayfa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            sayfa.pack_start(self._ust_bant(), False, False, 0)
            govde.set_valign(Gtk.Align.CENTER)
            govde.set_halign(Gtk.Align.CENTER)
            self._kenar(govde, 48, 48, 24, 24)
            sayfa.pack_start(self._kaydirma(govde), True, True, 0)
            return sayfa

        def _tus_takimi(self, tuslar, islev):
            """12 tuşlu takım (1920x1080'de 150x96 tuş): kilit, gözetmen kodu ve yoklama PIN'i."""
            izgara = self._izgara(10, 10)
            izgara.set_column_homogeneous(True)
            izgara.set_row_homogeneous(True)
            for sira, tus in enumerate(tuslar):
                dugme = self._dugme(tus, lambda t=tus: islev(t), ana=tus in ("Aç", "Tamam"), en=150, boy=96)
                izgara.attach(dugme, sira % 3, sira // 3, 1, 1)
            return izgara

        def _kilit_sayfasi(self):
            """Kilit sayfası (0.26.0, tasarım §6.3): üst bant; solda saat, ders kartı ve gün sayaçları; sağda sabit ölçülü
            büyük kart (duran duyuru › bugünün programı › kilit iletisi); altta durum ve düğme çubuğu. Tuş takımı
            "Kilidi aç"a dokununca açılan katmandır (Vazgeç ya da 30 sn dokunulmazsa kapanır)."""
            govde = self._kutu(Gtk.Orientation.HORIZONTAL, KILIT_ARALIK, iki_sutun=True)
            govde.set_halign(Gtk.Align.CENTER)
            govde.set_valign(Gtk.Align.CENTER)
            self.kilit_govde = govde
            sol = self._kutu(Gtk.Orientation.VERTICAL, 8)
            sol.set_valign(Gtk.Align.CENTER)
            self._olcu(sol.set_size_request, KILIT_SOL_EN, -1)
            self.saat = self._etiket("saat")
            self.tarih = self._etiket("tarih")
            for etiket in (self.saat, self.tarih):
                etiket.set_xalign(0)
                etiket.set_justify(Gtk.Justification.LEFT)
            # Program kilidinde neden ve açılış saati; idare kilidinde boş ve gizli.
            self.program_bilgi = self._etiket("program-bilgi")
            self.program_bilgi.set_max_width_chars(36)
            self.program_bilgi.set_xalign(0)
            self.program_bilgi.set_justify(Gtk.Justification.LEFT)
            # Şimdiki ve sıradaki ders (0.24.0): saatin ve tarihin hemen altında bir kart, en çok iki blok (başlık +
            # ayrıntı); süren dersin altında ilerleme çubuğu (0.26.0). Etiketlerin doğal eni sabittir (karakter eni):
            # metin dakikada bir değişse de sol sütunun eni oynamaz. Uzun metin ikinci satıra sarar, sonra kesilir.
            self.kilit_ders_kutu = self._kutu(Gtk.Orientation.VERTICAL, 2)
            self.kilit_ders_kutu.set_name("ders-ozet")
            self.kilit_ders_bloklari = []
            for i in range(2):
                blok = self._kutu(Gtk.Orientation.VERTICAL, 0)
                etiketler = []
                for ad, _en in (("ders-ozet-baslik", KILIT_OZET_BASLIK_ENI), ("ders-ozet-ayrinti", KILIT_OZET_AYRINTI_ENI)):
                    etiket = self._etiket(ad)
                    # Eni pikselle sabittir (karakter eni yazı tipine göre sütunu taşırıyordu; CI ölçümü 11.12.2026).
                    etiket.set_width_chars(1)
                    etiket.set_max_width_chars(1)
                    self._olcu(etiket.set_size_request, KILIT_OZET_EN, -1)
                    etiket.set_lines(2)
                    etiket.set_ellipsize(Pango.EllipsizeMode.END)
                    etiket.set_xalign(0)
                    etiket.set_justify(Gtk.Justification.LEFT)
                    blok.pack_start(etiket, False, False, 0)
                    etiketler.append(etiket)
                if i == 0:
                    # Çubuk her zaman yer tutar (ders yokken görünmez): dakika değişince kart boyu oynamaz.
                    self.kilit_ders_cubuk = Gtk.ProgressBar()
                    self.kilit_ders_cubuk.set_name("ders-cubuk")
                    self._ekle(blok, self.kilit_ders_cubuk, 6)
                self._ekle(self.kilit_ders_kutu, blok, 6)
                self.kilit_ders_bloklari.append((blok, *etiketler))
            for parca in (self.saat, self.tarih):
                sol.pack_start(parca, False, False, 0)
            self._ekle(sol, self.kilit_ders_kutu, 10)
            # Sınava kalan gün (0.26.0, kural 43): en çok üç sabit ölçülü kart; kart sayısı değişse de yeri sabit.
            self.gun_kutu = self._kutu(Gtk.Orientation.HORIZONTAL, 16)
            self.gun_kartlari = []
            for _ in range(sayac.GUN_EN_COK):
                kart = self._kutu(Gtk.Orientation.VERTICAL, 0)
                kart.set_name("gun-kart")
                self._olcu(kart.set_size_request, GUN_KART_EN, GUN_KART_BOY)
                etiketler = []
                for ad in ("gun-ad", "gun-sayi", "gun-alt"):
                    etiket = self._etiket(ad)
                    etiket.set_line_wrap(False)
                    etiket.set_ellipsize(Pango.EllipsizeMode.END)
                    etiket.set_width_chars(1)
                    etiket.set_max_width_chars(1)
                    self._olcu(etiket.set_size_request, GUN_KART_EN - 24, -1)
                    kart.pack_start(etiket, ad == "gun-sayi", ad == "gun-sayi", 0)
                    etiketler.append(etiket)
                self.gun_kutu.pack_start(kart, False, False, 0)
                self.gun_kartlari.append((kart, *etiketler))
            self._ekle(sol, self.gun_kutu, 10)
            sol.pack_start(self.program_bilgi, False, False, 0)
            govde.pack_start(sol, False, False, 0)

            # Sağ kart: duran duyuru (0.25.0) › bugünün ders programı (0.13.0) › kilit iletisi. Ölçüsü sabittir.
            sag = self._kutu(Gtk.Orientation.VERTICAL, 0)
            sag.set_name("kilit-kart")
            sag.set_valign(Gtk.Align.CENTER)
            self._olcu(sag.set_size_request, KILIT_KART_EN, KILIT_KART_BOY)
            self.kilit_sag = sag
            # Satır etiketlerinin doğal eni sabittir (44 karakter) ve çok sayfalı programda dört satır da yer tutar:
            # sayfa değişince Önceki/Sonraki düğmelerinin yeri değişmez.
            self.kilit_program_kutu = self._kutu(Gtk.Orientation.VERTICAL, 6)
            self.kilit_program_kutu.set_valign(Gtk.Align.CENTER)
            self.kilit_program_baslik = self._etiket("gunluk-program-baslik", "Bugünün ders programı")
            self.kilit_program_kutu.pack_start(self.kilit_program_baslik, False, False, 0)
            self.kilit_program_satirlari = []
            for _ in range(KILIT_PROGRAM_SAYFA_SATIRI):
                etiket = self._etiket("gunluk-program-satir")
                etiket.set_line_wrap(False)
                etiket.set_ellipsize(Pango.EllipsizeMode.END)
                # kilit_program_satir_metni ders adını KILIT_PROGRAM_SATIR_ENI karaktere kısaltır; etiketin eni pikselle
                # sabittir (kartın içi), sığmayan kısım "…" ile kesilir.
                etiket.set_width_chars(1)
                etiket.set_max_width_chars(1)
                self._olcu(etiket.set_size_request, DURAN_SUTUN_EN, -1)
                self.kilit_program_kutu.pack_start(etiket, False, False, 0)
                self.kilit_program_satirlari.append(etiket)
            self.kilit_program_ileti = self._etiket("gunluk-program-satir")
            self.kilit_program_ileti.set_max_width_chars(44)
            self.kilit_program_ileti.set_lines(2)  # uzun ileti iki satırda kesilir; kutunun boyu sınırlı kalır
            self.kilit_program_ileti.set_ellipsize(Pango.EllipsizeMode.END)
            self.kilit_program_kutu.pack_start(self.kilit_program_ileti, False, False, 0)
            self.kilit_program_gezgin = self._kutu(Gtk.Orientation.HORIZONTAL, 12)
            self.kilit_program_gezgin.set_name("gunluk-program-gezgin")
            self.kilit_program_gezgin.set_halign(Gtk.Align.CENTER)
            self.kilit_program_onceki = self._dugme("Önceki", lambda: self._kilit_program_gec(-1))
            self.kilit_program_sayfa_etiketi = self._etiket("gunluk-program-sayfa")
            self.kilit_program_sayfa_etiketi.set_width_chars(7)  # sayfa numarası uzayınca düğmeler kaymasın
            self.kilit_program_sonraki = self._dugme("Sonraki", lambda: self._kilit_program_gec(1))
            for parca in (self.kilit_program_onceki, self.kilit_program_sayfa_etiketi, self.kilit_program_sonraki):
                self.kilit_program_gezgin.pack_start(parca, False, False, 0)
            self._ekle(self.kilit_program_kutu, self.kilit_program_gezgin, 6)
            self.kilit_bos = self._etiket("kilit-bos", KILIT_BOS_METNI)
            sag.pack_start(self._duran_sutunu(), True, True, 0)
            sag.pack_start(self.kilit_program_kutu, True, True, 0)
            sag.pack_start(self.kilit_bos, True, True, 0)
            govde.pack_start(sag, False, False, 0)

            # Alt çubuk: solda durum (kilit yazısı, bilgi, USB anahtar), sağda düğmeler.
            alt = self._kutu(Gtk.Orientation.HORIZONTAL, 24)
            alt.set_name("kilit-alt")
            durum_kutu = self._kutu(Gtk.Orientation.VERTICAL, 2)
            durum_kutu.set_valign(Gtk.Align.CENTER)
            self.kilit_yazi = self._etiket("kilit-yazi", "Bu tahta kilitli")
            self.bilgi = self._etiket("bilgi")
            self.bilgi.set_max_width_chars(60)
            # USB anahtar (0.11.0): anahtarın durumu ("USB anahtar tanındı · A. Yılmaz (kod 112)" ya da ileti).
            self.kilit_usb_bilgi = self._etiket("usb-bilgi")
            self.kilit_usb_bilgi.set_max_width_chars(60)
            for etiket in (self.kilit_yazi, self.bilgi, self.kilit_usb_bilgi):
                etiket.set_xalign(0)
                etiket.set_justify(Gtk.Justification.LEFT)
                durum_kutu.pack_start(etiket, False, False, 0)
            alt.pack_start(durum_kutu, True, True, 0)
            dugmeler = self._kutu(Gtk.Orientation.HORIZONTAL, 16)
            dugmeler.set_valign(Gtk.Align.CENTER)
            # "Kilidi aç": kod tanımlı, beklemede değil ve çevrimiçiyken tuş takımını açar.
            self.kilit_ac_dugmesi = self._dugme("Kilidi aç", self._tus_ac, ana=True, en=260, boy=80)
            # Sunucuya ulaşılamayınca aynı yerde kodsuz açan düğme çıkar (kural 3).
            self.cevrimdisi_dugmesi = self._dugme("Kilidi aç", lambda: self.baglanti.gonder({"tur": "cevrimdisi_ac"}),
                                                  ana=True, en=260, boy=80)  # fmt: skip
            # Ders yoklaması (A5): yoklama etkin, tahta çevrimiçi ve kayıtlıysa görünür. Kilidi AÇMAZ.
            self.kilit_yoklama = self._dugme("Yoklama al", lambda: self.baglanti.gonder({"tur": "yoklama_ac"}), boy=80)
            # Anahtar tanınmış ve kilit açma izni varken.
            self.kilit_usb_dugmesi = self._dugme("USB anahtarla aç", lambda: self.baglanti.gonder({"tur": "usb_kilit_ac"}),
                                                 boy=80)  # fmt: skip
            # Telefon kodu (0.31.0): Ayarlar'da açık ve tahta çevrimiçiyken.
            self.kilit_telefon_dugmesi = self._dugme("Telefon koduyla aç", self._telefon_ac, boy=80)
            for dugme in (self.kilit_yoklama, self.kilit_usb_dugmesi, self.kilit_telefon_dugmesi, self.kilit_ac_dugmesi, self.cevrimdisi_dugmesi):
                dugmeler.pack_start(dugme, False, False, 0)
            alt.pack_end(dugmeler, False, False, 0)

            ana = self._kutu(Gtk.Orientation.VERTICAL, 24)
            self._kenar(ana, 48, 48, 24, 24)
            ana.pack_start(govde, True, True, 0)
            ana.pack_start(alt, False, False, 0)

            # Tuş takımı katmanı: yarı saydam perde + ortada kart (başlık, kod, 12 tuş, Vazgeç).
            perde = Gtk.EventBox()
            perde.set_name("tus-perde")
            perde.set_no_show_all(True)  # yigin.show_all() açmasın; _tus_ac gösterir
            perde.connect("button-press-event", self._tus_perde_basildi)
            self.kod_kutusu = self._kutu(Gtk.Orientation.VERTICAL, 14)
            self.kod_kutusu.set_name("tus-kart")
            self.kod_kutusu.set_halign(Gtk.Align.CENTER)
            self.kod_kutusu.set_valign(Gtk.Align.CENTER)
            self.kod_kutusu.pack_start(self._etiket("tus-baslik", "Kilit kodu"), False, False, 0)
            self.kod_etiketi = self._etiket("kod", "")
            # Kod girilince kart oynamasın: eni de pikselle sabit, uzun kodda baştaki noktalar kesilir (CI ölçümü
            # 11.12.2026: sekiz nokta kartı genişletiyordu).
            self._kod_alani(self.kod_etiketi)
            self.kod_kutusu.pack_start(self.kod_etiketi, False, False, 0)
            tuslar = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "Sil", "0", "Aç"]
            self.kod_kutusu.pack_start(self._tus_takimi(tuslar, lambda t: self._tus(None, t)), False, False, 0)
            self.kod_kutusu.pack_start(self._dugme("Vazgeç", self._tus_kapat, boy=80), False, False, 0)
            perde.add(self.kod_kutusu)
            self.tus_perde = perde

            sayfa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            sayfa.pack_start(self._ust_bant(), False, False, 0)
            katman = Gtk.Overlay()
            katman.add(self._kaydirma(ana))
            katman.add_overlay(perde)
            sayfa.pack_start(katman, True, True, 0)

            # Büyütülen duyuru görseli (0.29.0): bütün sayfanın üstünde siyah katman; dokununca ya da süreyle kapanır.
            self.gorsel_perde = Gtk.EventBox()
            self.gorsel_perde.set_name("gorsel-perde")
            self.gorsel_perde.set_no_show_all(True)
            self.gorsel_perde.connect("button-press-event", lambda *_: self._gorsel_kucult() or True)
            buyuk = self._kutu(Gtk.Orientation.VERTICAL, 12)
            self._kenar(buyuk, 24, 24, 24, 24)
            self.gorsel_buyuk_alan = GorselAlani(self)
            self.gorsel_buyuk_baslik = self._tek_satir("gorsel-buyuk-baslik")
            buyuk.pack_start(self.gorsel_buyuk_alan.kap, True, True, 0)
            buyuk.pack_start(self.gorsel_buyuk_baslik, False, False, 0)
            self.gorsel_perde.add(buyuk)
            self.gorsel_buyuk_kutu = buyuk
            ust_katman = Gtk.Overlay()
            ust_katman.add(sayfa)
            ust_katman.add_overlay(self.gorsel_perde)
            return ust_katman

        def _tek_satir(self, ad):
            """Tek satırlık, sığmazsa "…" ile kesilen ve doğal eni yerleşimi büyütmeyen etiket."""
            etiket = self._etiket(ad)
            etiket.set_line_wrap(False)
            etiket.set_width_chars(1)
            etiket.set_max_width_chars(1)
            etiket.set_ellipsize(Pango.EllipsizeMode.END)
            etiket.set_hexpand(True)
            return etiket

        # ---- duyuru görselleri (0.29.0, kural 45) -----------------------------------------------
        def _gorsel_al(self, sha):
            """Çözülmüş görsel ya da None (o zaman servisten istenir; gelince alanlar kendini yeniler)."""
            if sha in self.gorsel_bellek:
                self.gorsel_bellek[sha] = self.gorsel_bellek.pop(sha)  # en son kullanılan sona
                return self.gorsel_bellek[sha]
            simdi = time.monotonic()
            if sha not in self.gorsel_bozuk and simdi - self.gorsel_istek.get(sha, -GORSEL_ISTEK_SN) >= GORSEL_ISTEK_SN:
                self.gorsel_istek[sha] = simdi
                self.baglanti.gonder({"tur": "gorsel_iste", "sha256": sha})
            return None

        def _gorsel_geldi(self, mesaj):
            """Servisten gelen görseli çözer. Çözülemeyen görsel bir daha istenmez ve sıradan düşer."""
            sha, metin = mesaj.get("sha256"), mesaj.get("veri")
            if not gorsel.ozet_mi(sha) or sha not in self.gorsel_istek:
                return
            if metin is None:
                return  # servis yeniden indirecek; GORSEL_ISTEK_SN sonra yeniden istenir
            self.gorsel_istek.pop(sha)
            try:
                if not isinstance(metin, str) or len(metin) > GORSEL_METIN_SINIRI:
                    raise ValueError("boyut")
                veri = base64.b64decode(metin, validate=True)
                if not gorsel.gecerli(veri, sha):
                    raise ValueError("özet")
                pixbuf = self._gorsel_coz(veri)
            except Exception as hata:
                self.gunluk.hata("gorsel_cozulemedi", type(hata), hata.__traceback__)
                self.gorsel_bozuk.add(sha)
                return
            self.gorsel_bellek[sha] = pixbuf
            while len(self.gorsel_bellek) > GORSEL_BELLEK:
                self.gorsel_bellek.pop(next(iter(self.gorsel_bellek)))

        def _gorsel_coz(self, veri):
            """Baytları ekrandan büyük olmayan bir pixbuf'a çevirir (büyük görsel bellekte tam boy durmaz)."""
            yukleyici = GdkPixbuf.PixbufLoader()

            def _boyut(y_, en, boy):
                yeni = gorsel_olcusu(en, boy, max(1, self.ekran_en), max(1, self.ekran_boy))
                if yeni[0] < en:
                    y_.set_size(*yeni)

            yukleyici.connect("size-prepared", _boyut)
            try:
                yukleyici.write(veri)
            finally:
                yukleyici.close()
            pixbuf = yukleyici.get_pixbuf()
            if pixbuf is None:
                raise ValueError("boş")
            return pixbuf

        def _gorsel_goster(self, alan, slayt, sira, ek=""):
            """Alanda sıradaki görseli çizer ve bir sonrakini önceden ister."""
            sayi = f"{sira + 1} / {len(slayt)}" if len(slayt) > 1 else ""
            alan.goster(slayt[sira], " · ".join(p for p in (sayi, ek) if p))
            sonraki = slayt[(sira + 1) % len(slayt)]
            if slayt[sira] in self.gorsel_bellek and sonraki is not None:
                self._gorsel_al(sonraki)

        def _gorselleri_ilerlet(self):
            """Saniyede bir: görünen sayfadaki duyurunun sırası dolduysa sonraki görsele geçer; büyütme süreyle kapanır."""
            simdi = time.monotonic()
            sayfa = self.yigin.get_visible_child_name()
            if self.gorsel_buyuk is not None:
                if simdi - self.gorsel_buyuk_an >= GORSEL_BUYUK_SN:
                    self._gorsel_kucult()
                return  # büyütülen görsel elle kapatılana ya da süresi dolana dek değişmez
            if sayfa == "duyuru":
                duyuru, sira, ciz = (self.durum or {}).get("duyuru"), self.duyuru_sira, self._duyuru_gorseli_ciz
            elif sayfa == "kilit" and self.duran_oge:
                duyuru, sira, ciz = self.duran_oge, self.duran_sira, self._duran_ciz
            else:
                return
            slayt = gorsel.slaytlar(duyuru, self.gorsel_bozuk)
            if not slayt:
                return
            if sira.ilerlet(len(slayt), gorsel.donus_coz(duyuru.get("gorsel_sn")), simdi) or any(
                g is not None and g not in self.gorsel_bellek for g in slayt[sira.simdiki(len(slayt)):][:1]
            ):  # fmt: skip
                ciz()

        def _gorsel_buyut(self):
            """Kilit ekranındaki görsele dokununca tam ekran açar. Yalnız görünümdür: kilidi açmaz, girdi tutmayı bırakmaz."""
            slayt = gorsel.slaytlar(self.duran_oge, self.gorsel_bozuk)
            sha = slayt[self.duran_sira.simdiki(len(slayt))] if slayt else None
            if sha is None or sha not in self.gorsel_bellek:
                return
            self._tus_kapat()
            self.gorsel_buyuk, self.gorsel_buyuk_an = (self.duran_oge.get("id"), sha), time.monotonic()
            self.gorsel_buyuk_baslik.set_text(self.duran_baslik.get_text())
            self.gorsel_buyuk_kutu.show_all()  # perde set_no_show_all taşır: önce içi, sonra perde
            self.gorsel_perde.show()
            self.gorsel_buyuk_alan.goster(sha, "Kapatmak için dokunun")

        def _gorsel_kucult(self):
            if self.gorsel_buyuk is None:
                return
            self.gorsel_buyuk = None
            self.gorsel_perde.hide()
            self.gorsel_buyuk_alan.goster(None)
            self.duran_sira.degisme = time.monotonic()  # kartta aynı görsel tam süre kalsın

        def _kod_alani(self, etiket):
            etiket.set_line_wrap(False)
            etiket.set_width_chars(1)
            etiket.set_max_width_chars(1)
            etiket.set_ellipsize(Pango.EllipsizeMode.START)
            self._olcu(etiket.set_size_request, KOD_ALANI_EN, 72)

        def _tus_ac(self):
            self._gorsel_kucult()
            self.tus_acik = True
            self.tus_dokunma = time.monotonic()
            self.girilen = ""
            self.kod_etiketi.set_text("")
            # Perde `set_no_show_all` taşır: show_all() onda hiçbir şey yapmaz (GTK3). Önce içi, sonra perde.
            self.kod_kutusu.show_all()
            self.tus_perde.show()

        def _tus_kapat(self):
            self.tus_acik = False
            self.girilen = ""
            self.kod_etiketi.set_text("")
            self.tus_perde.hide()

        def _tus_perde_basildi(self, _w, olay):
            """Kartın dışına (perdeye) dokunmak tuş takımını kapatır; kartın içindeki boşluk kapatmaz."""
            self.tus_dokunma = time.monotonic()
            sonuc = self.tus_perde.translate_coordinates(self.kod_kutusu, int(olay.x), int(olay.y))
            if sonuc:
                x, y = sonuc
                ayr = self.kod_kutusu.get_allocation()
                if 0 <= x < ayr.width and 0 <= y < ayr.height:
                    return False
            self._tus_kapat()
            return True

        def _duran_sutunu(self):
            """Kilit ekranında duran duyurular (0.25.0, kural 42): sağ kartın içinde; başlık, biçimli metin, altta
            "1 / 3 · Önceki · Sonraki". Duyuru yokken gizlidir; kart o zaman programı ya da kilit iletisini gösterir."""
            kutu = self._kutu(Gtk.Orientation.VERTICAL, 18)
            kutu.set_name("duran-kutu")
            self.duran_baslik = self._etiket("duran-baslik")
            self.duran_baslik.set_xalign(0)
            self.duran_baslik.set_justify(Gtk.Justification.LEFT)
            self.duran_baslik.set_lines(DURAN_BASLIK_SATIRI)
            self.duran_metin = self._etiket("duran-metin")
            # Eni pikselle sabit: doğal en tek karaktere indirilir, yükseklik ayrılan ene göre hesaplanır. Boşluksuz uzun
            # sözcük de bölünür (WORD_CHAR); fazlası "…" ile kesilir. Kart metne göre büyümez, sayfa değişince oynamaz.
            for etiket in (self.duran_baslik, self.duran_metin):
                etiket.set_width_chars(1)
                etiket.set_max_width_chars(1)
                etiket.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
                etiket.set_ellipsize(Pango.EllipsizeMode.END)
                self._olcu(etiket.set_size_request, DURAN_YAZI_EN, -1)
            self.duran_metin.set_xalign(0)
            self.duran_metin.set_yalign(0)
            self.duran_metin.set_justify(Gtk.Justification.LEFT)
            self.duran_metin.set_valign(Gtk.Align.START)
            # Görselli duyuruda (0.29.0) metnin yerine görsel çizilir; alan kalan yeri kaplar, kartı büyütmez.
            self.duran_gorsel = GorselAlani(self, self._gorsel_buyut)
            kutu.pack_start(self.duran_baslik, False, False, 0)
            kutu.pack_start(self.duran_metin, True, True, 0)
            kutu.pack_start(self.duran_gorsel.kap, True, True, 0)
            self.duran_oge = None
            self.duran_gezgin = self._kutu(Gtk.Orientation.HORIZONTAL, 12)
            self.duran_gezgin.set_name("duran-gezgin")
            self.duran_gezgin.set_halign(Gtk.Align.START)
            self.duran_onceki = self._dugme("Önceki", lambda: self._duran_gec(-1))
            self.duran_sayfa_etiketi = self._etiket("duran-sayfa")
            self.duran_sayfa_etiketi.set_width_chars(5)  # "1 / 3" uzunluğu sabit: düğmeler kaymasın
            self.duran_sonraki = self._dugme("Sonraki", lambda: self._duran_gec(1))
            for parca in (self.duran_onceki, self.duran_sayfa_etiketi, self.duran_sonraki):
                self.duran_gezgin.pack_start(parca, False, False, 0)
            kutu.pack_end(self.duran_gezgin, False, False, 0)
            self.duran_kutu = kutu
            return kutu

        def _gun_sayaclari_ciz(self):
            kartlar = gun_sayaclari_gorunumu(self.durum or {})
            for i, (kart, ad, sayi, alt) in enumerate(self.gun_kartlari):
                veri_ = kartlar[i] if i < len(kartlar) else None
                ad.set_text(veri_["ad"] if veri_ else "")
                sayi.set_text(veri_["sayi"] if veri_ else "")
                alt.set_text(veri_["alt"] if veri_ else "")
                kart.set_visible(bool(veri_))
            self.gun_kutu.set_visible(bool(kartlar))

        def _duran_gec(self, fark):
            self.duran_sayfa += fark
            self.duran_elle_bitis = time.monotonic() + DURAN_ELLE_SN
            self._duran_ciz()

        def _duran_ciz(self) -> bool:
            """Duyuru sütununu çizer; sütun görünüyorsa True. Program kutusu ve sütun aralığı bu kipe göre ayarlanır."""
            elle = time.monotonic() < self.duran_elle_bitis
            gorunum = duran_duyuru_gorunumu(self.durum or {}, self.duran_sayfa if elle else None,
                                            self.palet.get("vurgu", ""))  # fmt: skip
            self.duran_sayfa = gorunum["sayfa"]
            kip = gorunum["gorunur"]
            self.duran_kipi = kip
            self.duran_oge = gorunum["oge"]
            if self.gorsel_buyuk is not None and (
                not kip or self.gorsel_buyuk[0] != self.duran_oge.get("id")
                or self.gorsel_buyuk[1] not in gorsel.coz(self.duran_oge.get("gorseller"))
            ):  # fmt: skip
                self._gorsel_kucult()  # duyuru durduruldu, değişti ya da süresi doldu
            self.duran_kutu.set_visible(kip)
            if kip:
                self.duran_baslik.set_text(gorunum["baslik"])
                for sinif in ("orta", "kucuk"):
                    self._sinif_ayarla(self.duran_metin, sinif, gorunum["sinif"] == sinif)
                self.duran_metin.set_lines(gorunum["satir"])
                self.duran_metin.set_markup(gorunum["pango"])
                self.duran_sira.ayarla(gorunum["oge"].get("id"), time.monotonic())
                slayt = gorsel.slaytlar(gorunum["oge"], self.gorsel_bozuk)
                sira = self.duran_sira.simdiki(len(slayt))
                gorselde = bool(slayt) and slayt[sira] is not None
                self.duran_gorsel.kap.set_visible(gorselde)
                self.duran_metin.set_visible(not gorselde)
                self.duran_baslik.set_lines(1 if gorselde else DURAN_BASLIK_SATIRI)
                if gorselde:
                    self._gorsel_goster(self.duran_gorsel, slayt, sira, "Büyütmek için dokunun")
                self.duran_gezgin.set_visible(gorunum["sayfa_sayisi"] > 1)
                self.duran_sayfa_etiketi.set_text(gorunum["sayfa_metni"])
                self.duran_onceki.set_sensitive(gorunum["sayfa"] > 0)
                self.duran_sonraki.set_sensitive(gorunum["sayfa"] + 1 < gorunum["sayfa_sayisi"])
            return kip

        def _kilit_program_gec(self, fark):
            self.kilit_program_sayfa += fark
            self.kilit_program_elle_bitis = time.monotonic() + KILIT_PROGRAM_ELLE_SN
            self._kilit_program_ciz()

        def _kilit_program_ciz(self):
            veri = (self.durum or {}).get("gun_programi")
            tarih = veri.get("tarih") if isinstance(veri, dict) else None
            if tarih != self.kilit_program_tarih:
                self.kilit_program_tarih = tarih
                self.kilit_program_elle_bitis = 0.0
            # Elle seçim yoksa (ya da süresi dolduysa) şimdiki/sıradaki dersin sayfası gösterilir.
            elle = time.monotonic() < self.kilit_program_elle_bitis
            self.kilit_program_cizim = self._kilit_program_anahtari(elle)
            gorunum = gunluk_program_gorunumu(self.durum or {}, self.kilit_program_sayfa if elle else None)
            self.kilit_program_sayfa = gorunum["sayfa"]
            # Duyuru sütunu varken (0.25.0) ders listesi gizlenir; şimdiki/sıradaki ders özeti sol sütunda kalır.
            self.kilit_program_kutu.set_visible(gorunum["gorunur"] and not self.duran_kipi)
            self.kilit_program_baslik.set_text(gorunum["baslik"])
            cok_sayfa = gorunum["sayfa_sayisi"] > 1
            for i, etiket in enumerate(self.kilit_program_satirlari):
                yazi = gorunum["satir_metinleri"][i] if i < len(gorunum["satir_metinleri"]) else ""
                etiket.set_text(yazi)
                etiket.set_visible(bool(yazi) or cok_sayfa)  # son sayfanın boş satırları da yer tutar
                self._sinif_ayarla(etiket, "simdi", i in gorunum["simdiki"])  # şimdiki dersin satırı vurgulu
            # Şimdiki/sıradaki ders blokları (sol sütun): tarih sunucununkinden farklıysa ya da ders yoksa boş.
            bloklar = gorunum["bloklar"]
            for i, (blok, baslik, ayrinti) in enumerate(self.kilit_ders_bloklari):
                veri_ = bloklar[i] if i < len(bloklar) else None
                baslik.set_text(veri_["baslik"] if veri_ else "")
                ayrinti.set_text(veri_["ayrinti"] if veri_ else "")
                ayrinti.set_visible(bool(veri_ and veri_["ayrinti"]))
                for sinif in ("simdi", "sonra", "bitti"):
                    self._sinif_ayarla(baslik, sinif, bool(veri_) and veri_["tur"] == sinif)
                    self._sinif_ayarla(ayrinti, sinif, bool(veri_) and veri_["tur"] == sinif)
                blok.set_visible(bool(veri_))
            self.kilit_ders_kutu.set_visible(bool(bloklar))
            self.kilit_program_ileti.set_text(gorunum["ileti"])
            self.kilit_program_ileti.set_visible(bool(gorunum["ileti"]))
            self.kilit_program_gezgin.set_visible(gorunum["sayfa_sayisi"] > 1)
            self.kilit_program_sayfa_etiketi.set_text(gorunum["sayfa_metni"])
            self.kilit_program_onceki.set_sensitive(gorunum["sayfa"] > 0)
            self.kilit_program_sonraki.set_sensitive(gorunum["sayfa"] + 1 < gorunum["sayfa_sayisi"])
            # Süren dersin ilerleme çubuğu (0.26.0): yer tutar, ders yokken görünmez (kart boyu oynamaz).
            oran = ders_ilerleme(gorunum["ozet"]) if bloklar and bloklar[0]["tur"] == "simdi" else None
            self.kilit_ders_cubuk.set_fraction(oran or 0.0)
            self.kilit_ders_cubuk.set_opacity(1.0 if oran is not None else 0.0)
            # Sağ kart: duyuru yoksa program, o da yoksa kilit iletisi.
            self.kilit_bos.set_visible(not self.duran_kipi and not self.kilit_program_kutu.get_visible())

        def _kilit_program_anahtari(self, elle):
            """Kilit programının yeniden çizilmesini gerektiren şey: düzeltilmiş tarih ve dakika, elle seçim durumu."""
            veri = (self.durum or {}).get("gun_programi")
            return (*duzeltilmis_an(kilit_saat_farki(veri)), bool(elle))

        @staticmethod
        def _sinif_ayarla(oge, sinif, var):
            baglam = oge.get_style_context()
            if var and not baglam.has_class(sinif):
                baglam.add_class(sinif)
            elif not var and baglam.has_class(sinif):
                baglam.remove_class(sinif)

        def _duyuru_sayfasi(self):
            """Bant, ortada kaydırılabilir başlık + metin (çok satırlıysa sütunlar), altta Kapat.

            Uzun metin ortayı büyütemez: Kapat düğmesi her metin uzunluğunda ekranda kalır.
            """
            kutu = self._kutu(Gtk.Orientation.VERTICAL, 30)
            self._kenar(kutu, 80, 80, 24, 24)
            kutu.set_valign(Gtk.Align.CENTER)
            kutu.set_halign(Gtk.Align.CENTER)
            self.duyuru_baslik = self._etiket("duyuru-baslik")
            self.duyuru_metin = self._etiket("duyuru-metin")
            self.duyuru_metin.set_max_width_chars(48)
            self.duyuru_ust = self._etiket("duyuru-ust")
            self.duyuru_sutunlar = self._kutu(Gtk.Orientation.HORIZONTAL, 70)
            self.duyuru_sutunlar.set_halign(Gtk.Align.CENTER)
            for parca in (self.duyuru_baslik, self.duyuru_metin, self.duyuru_ust, self.duyuru_sutunlar):
                kutu.pack_start(parca, False, False, 0)
            kaydirma = self._kaydirma(kutu)
            self.duyuru_kapat = Gtk.Button(label="Kapat")
            self.duyuru_kapat.set_halign(Gtk.Align.CENTER)
            self.duyuru_kapat.set_can_focus(False)
            self._kenar(self.duyuru_kapat, ust=16, alt=32)
            self.duyuru_kapat.connect("clicked", lambda *_: self.baglanti.gonder({"tur": "duyuru_kapat"}))
            sayfa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            sayfa.pack_start(self._ust_bant(), False, False, 0)
            sayfa.pack_start(kaydirma, True, True, 0)
            # Görselli duyuru (0.29.0): yazı sayfası ile görseller aynı yerde sırayla görünür.
            self.duyuru_kaydirma = kaydirma
            self.duyuru_gorsel_kutu = self._kutu(Gtk.Orientation.VERTICAL, 12)
            self._kenar(self.duyuru_gorsel_kutu, 48, 48, 16, 0)
            self.duyuru_gorsel_baslik = self._tek_satir("gorsel-baslik")
            self.duyuru_gorsel = GorselAlani(self)
            self.duyuru_gorsel_kutu.pack_start(self.duyuru_gorsel_baslik, False, False, 0)
            self.duyuru_gorsel_kutu.pack_start(self.duyuru_gorsel.kap, True, True, 0)
            sayfa.pack_start(self.duyuru_gorsel_kutu, True, True, 0)
            alt = self._kutu(Gtk.Orientation.HORIZONTAL, 24)
            alt.set_halign(Gtk.Align.CENTER)
            self.duyuru_onceki = self._dugme("Önceki", lambda: self._duyuru_gec(-1))
            self.duyuru_sonraki = self._dugme("Sonraki", lambda: self._duyuru_gec(1))
            for dugme in (self.duyuru_onceki, self.duyuru_sonraki):
                self._kenar(dugme, ust=16, alt=32)
            for dugme in (self.duyuru_onceki, self.duyuru_kapat, self.duyuru_sonraki):
                alt.pack_start(dugme, False, False, 0)
            sayfa.pack_end(alt, False, False, 0)
            return sayfa

        def _duyuru_slaytlari(self):
            return gorsel.slaytlar((self.durum or {}).get("duyuru"), self.gorsel_bozuk)

        def _duyuru_gec(self, fark):
            self.duyuru_sira.gec(fark, len(self._duyuru_slaytlari()), time.monotonic())
            self._duyuru_gorseli_ciz()

        def _duyuru_gorseli_ciz(self):
            """Tam ekran duyurunun o anki sayfası: yazı ya da görsel. Görsel yoksa (ya da henüz inmediyse) yalnız yazı."""
            duyuru = (self.durum or {}).get("duyuru") or {}
            self.duyuru_sira.ayarla((duyuru.get("id"), duyuru.get("baslik"), duyuru.get("metin")), time.monotonic())
            slayt = self._duyuru_slaytlari()
            sira = self.duyuru_sira.simdiki(len(slayt))
            gorselde = bool(slayt) and slayt[sira] is not None
            self.duyuru_kaydirma.set_visible(not gorselde)
            self.duyuru_gorsel_kutu.set_visible(gorselde)
            for dugme in (self.duyuru_onceki, self.duyuru_sonraki):
                dugme.set_visible(len(slayt) > 1)
            if gorselde:
                self.duyuru_gorsel_baslik.set_text(duyuru.get("baslik") or "DUYURU")
                self._gorsel_goster(self.duyuru_gorsel, slayt, sira)

        # ---- duyuru videosu (0.29.0, kural 46) --------------------------------------------------
        def _video_sayfasi(self):
            """Videonun çizildiği siyah alan ve altında başlık + Kapat. Oynatıcı ayrı süreçtir ve görüntüyü bu alanın
            içine çizer; böylece Kapat her zaman erişilir, oynatıcı pencerenin önüne geçemez."""
            self.video_kimlik = None  # oynatılan (ya da sonucu bildirilen) duyuru
            self.video_surec = None
            self.video_kalan_oynatici = []
            self.video_bas = 0.0
            self.video_denetim = None  # video.Denetim (0.30.0): duraklat, sar, ses
            self.video_sure = 0
            self.video_sarma = None  # çubuk sürüklenirken bekleyen zamanlayıcı
            self.video_alan = Gtk.DrawingArea()
            self.video_alan.set_name("video-alan")
            self.video_baslik = self._tek_satir("video-baslik")
            self.video_baslik.set_xalign(0)
            self.video_kapat = self._dugme("Kapat", lambda: self.baglanti.gonder({"tur": "duyuru_kapat"}))
            alt = self._kutu(Gtk.Orientation.HORIZONTAL, 24)
            self._kenar(alt, 48, 48, 12, 12)
            alt.pack_start(self.video_baslik, True, True, 0)
            alt.pack_end(self.video_kapat, False, False, 0)
            # 0.30.0 (kural 47): oynatma denetimi. Oynatıcı yanıt verene kadar pasiftir. Enler sabittir: düğme yazısı
            # değişince satır oynamasın.
            self.video_sessiz = self._dugme("Sesi kapat", self._video_sessiz_degis, en=230)
            self.video_dugmeler = [
                self._dugme("Duraklat", self._video_duraklat_degis, en=210),
                self._dugme("Başa al", lambda: self._video_git(0), en=180),
                self._dugme("Ses −", lambda: self._video_ses(-1), en=130),
                self._dugme("Ses +", lambda: self._video_ses(1), en=130),
                self.video_sessiz,
            ]
            self.video_duraklat = self.video_dugmeler[0]
            for dugme in reversed(self.video_dugmeler):
                alt.pack_end(dugme, False, False, 0)
            self.video_cubuk = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
            self.video_cubuk.set_name("video-cubuk")
            self.video_cubuk.set_draw_value(False)
            self.video_cubuk.set_can_focus(False)
            self.video_cubuk.connect("change-value", self._video_cubuk_degisti)
            self.video_zaman = Gtk.Label(label="0:00 / 0:00")
            self.video_zaman.set_name("video-zaman")
            self.video_zaman.set_xalign(1)
            self._olcu(self.video_zaman.set_size_request, 230, -1)
            cizgi = self._kutu(Gtk.Orientation.HORIZONTAL, 24)
            self._kenar(cizgi, 48, 48, 12, 0)
            cizgi.pack_start(self.video_cubuk, True, True, 0)
            cizgi.pack_end(self.video_zaman, False, False, 0)
            sayfa = Gtk.EventBox()
            sayfa.set_name("video-sayfa")
            kutu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            kutu.pack_start(self.video_alan, True, True, 0)
            kutu.pack_end(alt, False, False, 0)
            kutu.pack_end(cizgi, False, False, 0)
            sayfa.add(kutu)
            return sayfa

        # ---- video denetimi (0.30.0, kural 47)
        def _video_denetim_yaz(self):
            """Düğmelerin, çubuğun ve sürenin o anki durumu."""
            d = self.video_denetim
            hazir = d is not None and d.hazir
            for dugme in self.video_dugmeler:
                dugme.set_sensitive(hazir)
            self.video_cubuk.set_sensitive(hazir)
            if d is None:
                self.video_cubuk.set_value(0)
                self.video_zaman.set_text(f"0:00 / {video.sure_yaz(self.video_sure)}")
                return
            self.video_sessiz.set_sensitive(hazir and d.ses_izi is not None)
            for dugme, yazi in ((self.video_duraklat, "Oynat" if d.durdu else "Duraklat"),
                                (self.video_sessiz, "Sesi aç" if d.sessiz else "Sesi kapat")):  # fmt: skip
                if dugme.get_label() != yazi:
                    dugme.set_label(yazi)
            if self.video_sarma is None:
                konum = max(0.0, min(d.konum(), self.video_sure))
                self.video_cubuk.set_value(konum)
                self.video_zaman.set_text(f"{video.sure_yaz(konum)} / {video.sure_yaz(self.video_sure)}")

        def _video_kalan_bildir(self):
            """Duraklatma ve sarma ekranda kalma süresini değiştirir; servis bilmezse videoyu yarıda kaldırırdı."""
            d = self.video_denetim
            kalan = max(0, min(self.video_sure, math.ceil(self.video_sure - d.konum())))
            self.baglanti.gonder({"tur": "video_kalan", "id": self.video_kimlik, "kalan": kalan, "durdu": d.durdu})
            self._video_denetim_yaz()

        def _video_duraklat_degis(self):
            if self.video_denetim is not None:
                self.video_denetim.oynat(durdur=not self.video_denetim.durdu)
                self._video_kalan_bildir()

        def _video_git(self, sn):
            if self.video_denetim is not None:
                self.video_denetim.git(sn)
                self._video_kalan_bildir()

        def _video_ses(self, yon):
            if self.video_denetim is not None:
                self.video_denetim.ses_degis(yon)
                self._video_denetim_yaz()

        def _video_sessiz_degis(self):
            if self.video_denetim is not None:
                self.video_denetim.sesi_kapat(not self.video_denetim.sessiz)
                self._video_denetim_yaz()

        def _video_cubuk_degisti(self, _w, _tur, deger):
            """Parmak kayarken her adımda sarılmaz; 0,3 sn durunca bir kez sarılır."""
            deger = max(0.0, min(float(deger), self.video_sure))
            self.video_cubuk.set_value(deger)
            self.video_zaman.set_text(f"{video.sure_yaz(deger)} / {video.sure_yaz(self.video_sure)}")
            if self.video_sarma is not None:
                GLib.source_remove(self.video_sarma)

            def _sar():
                self.video_sarma = None
                self._video_git(deger)
                return False

            self.video_sarma = GLib.timeout_add(300, _sar)
            return True

        def _video_ciz(self, duyuru):
            self.video_baslik.set_text(duyuru.get("baslik") or "DUYURU")
            self.video_kapat.set_visible(bool(duyuru.get("kapatilabilir")))
            self.yigin.set_visible_child_name("video")
            self._goster(kilit=False)
            if self.video_kimlik != duyuru.get("id"):
                self._video_durdur()
                self.video_kimlik = duyuru.get("id")
                self.video_kalan_oynatici = video.oynaticilar()
                self.video_bas = time.monotonic()
                self.video_sure = duyuru["video"]["sure_sn"]
                self.video_cubuk.set_range(0, max(1, self.video_sure))
                self._video_denetim_yaz()
                if not self.video_kalan_oynatici:
                    self._video_bildir("oynatici_yok")
                    return
                GLib.timeout_add(200, self._video_turu, self.video_kimlik, duyuru["video"])

        def _video_turu(self, kimlik, v):
            """Oynatıcıyı alan ekrana yerleşince başlatır, sonra izler; False dönünce zamanlayıcı biter."""
            if kimlik != self.video_kimlik:
                return False  # sayfa kapandı ya da yeni video başladı
            gecen = time.monotonic() - self.video_bas
            if self.video_surec is None:
                alan = self.video_alan.get_window()
                if alan is None or not alan.is_viewable():
                    if gecen < 5:
                        return True
                    self._video_bildir("hata")
                    return False
                try:
                    gi.require_version("GdkX11", "3.0")
                    from gi.repository import GdkX11  # noqa: F401  (get_xid'i ekler)

                    alan.ensure_native()
                    ad, program = self.video_kalan_oynatici.pop(0)
                    yuva = video.yuva_ac() if ad == "mpv" else ""
                    self.video_surec = sistem.oynatici_baslat(
                        video.komut(ad, program, alan.get_xid(), v["yol"], yuva), denetimli=ad == "vlc"
                    )
                    self.video_denetim = video.Denetim(ad, self.video_surec, yuva, v["sure_sn"])
                    self.video_bas = time.monotonic()
                    self.gunluk.yaz("video_basladi", oynatici=ad)
                except Exception as hata:  # X11 değil ya da program başlamadı
                    self.gunluk.hata("video", type(hata), hata.__traceback__)
                    self._video_bildir("hata")
                    return False
                return True
            denetim = self.video_denetim
            denetim.tur()
            self._video_denetim_yaz()
            konum = denetim.konum()
            if self.video_surec.poll() is None:
                if konum <= v["sure_sn"] + 10:
                    return True
                self._video_bildir("oynatildi")  # oynatıcı sonda takıldı
                return False
            self.video_surec = self.video_denetim = None
            denetim.kapat()
            kod = video.bitis_kodu(konum, v["sure_sn"])
            if kod == "hata" and gecen < 3 and self.video_kalan_oynatici:
                self.video_bas = time.monotonic()
                return True  # öbür oynatıcı denenir
            self._video_bildir(kod)
            return False

        def _video_durdur(self):
            """Oynatıcıyı kapatır; 2 sn içinde kapanmazsa öldürür. Ana döngü beklemez."""
            surec, self.video_surec = self.video_surec, None
            denetim, self.video_denetim = self.video_denetim, None
            self.video_kimlik = None
            if self.video_sarma is not None:
                GLib.source_remove(self.video_sarma)
                self.video_sarma = None
            if surec is None:
                return

            def _bekle():
                surec.terminate()
                try:
                    surec.wait(2)
                except Exception:
                    surec.kill()
                    surec.wait()
                if denetim is not None:
                    denetim.kapat()

            threading.Thread(target=_bekle, daemon=True).start()

        def _video_bildir(self, kod):
            kimlik = self.video_kimlik
            self._video_durdur()
            self.video_kimlik = kimlik  # servis duyuruyu kaldırana dek yeniden başlatılmaz
            self.gunluk.yaz("video_bitti", kod=kod)
            self.baglanti.gonder({"tur": "video_sonuc", "id": kimlik, "kod": kod})

        def _video_sayfa_denetle(self):
            """Video sayfası ekrandan kalktıysa (kilit, acil, kapatma uyarısı, durdurma) oynatıcı hemen kapanır."""
            if self.video_kimlik is None or (self.gorunur and self.yigin.get_visible_child_name() == "video"):
                return
            if self.video_surec is not None:
                self._video_bildir("kesildi")
            self.video_kimlik = None

        def _duyuru_metni_yaz(self, metin, bicimli=False):
            imza = (metin, bicimli, self.palet.get("vurgu"))
            if imza == self.duyuru_imza:
                return
            self.duyuru_imza = imza
            # Biçimli duyuru (0.25.0): sütunlara bölünmez; işaretler Pango'ya çevrilir (bütün metin kaçırılır).
            duzen = duyuru_duzeni(bicim.duz(metin) if bicimli else metin, self.ekran_boy, self.olcek, self.ekran_en)
            if bicimli:
                duzen = dict(duzen, sutunlar=[], sinif=duzen["sinif"] or ("cok-uzun" if duzen["sutunlar"] else ""))
            baglam = self.duyuru_metin.get_style_context()
            for sinif in ("uzun", "cok-uzun"):
                baglam.remove_class(sinif)
            for cocuk in self.duyuru_sutunlar.get_children():
                cocuk.destroy()
            if not duzen["sutunlar"]:
                if duzen["sinif"]:
                    baglam.add_class(duzen["sinif"])
                # Madde listesi ortalanmaz (madde işaretleri alt alta dursun).
                madde = bicimli and any(b["tur"] == "madde" for b in bicim.coz(metin))
                self.duyuru_metin.set_justify(Gtk.Justification.LEFT if madde else Gtk.Justification.CENTER)
                if bicimli:
                    self.duyuru_metin.set_markup(bicim.pango(metin, self.palet.get("vurgu", "")))
                else:
                    self.duyuru_metin.set_text(metin)
                self.duyuru_metin.set_visible(bool(metin))
                self.duyuru_ust.set_visible(False)
                self.duyuru_sutunlar.set_visible(False)
                return
            self.duyuru_metin.set_visible(False)
            self.duyuru_ust.set_text(duzen["ust"])
            self.duyuru_ust.set_visible(bool(duzen["ust"]))
            self.duyuru_saglayici.load_from_data(f".duyuru-sutun {{ font-size: {duzen['punto']}px; }}".encode("ascii"))
            for parca in duzen["sutunlar"]:
                etiket = Gtk.Label(label=parca)
                etiket.get_style_context().add_class("duyuru-sutun")
                etiket.set_xalign(0)
                etiket.set_valign(Gtk.Align.START)
                self.duyuru_sutunlar.pack_start(etiket, False, False, 0)
            self.duyuru_sutunlar.show_all()  # yalnız sütun kutusu; yığın sayfaları değil

        def _sayac_sayfasi(self):
            """Tam ekran sayaç (0.26.0, kural 43): deneme sınavı (panelden) ya da süre sayacı (tahtadan). Kilidi
            değiştirmez. İki görünüm: sayaç ve (süren panel denemesini gizlemek için) kilit kodu."""
            self.sayac_yigin = Gtk.Stack()
            self.sayac_yigin.set_homogeneous(False)
            gorunum = self._kutu(Gtk.Orientation.VERTICAL, 20)
            self.sayac_ad = self._etiket("sayac-ad")
            # 40 karakterlik ad 64 px'te tek satıra sığmaz; eni pikselle sabit, en çok iki satır, sonra "…"
            # (CI görüntüsünde ad ekranın kenarında kesik kalıyordu, 11.12.2026).
            self.sayac_ad.set_width_chars(1)
            self.sayac_ad.set_max_width_chars(1)
            self._olcu(self.sayac_ad.set_size_request, 1600, -1)
            self.sayac_ad.set_lines(2)
            self.sayac_ad.set_ellipsize(Pango.EllipsizeMode.END)
            self.sayac_kalan = self._etiket("sayac-kalan")
            self.sayac_cubuk = Gtk.ProgressBar()
            self.sayac_cubuk.set_name("sayac-cubuk")
            self._olcu(self.sayac_cubuk.set_size_request, 1200, -1)
            self.sayac_cubuk.set_halign(Gtk.Align.CENTER)
            self.sayac_bitis = self._etiket("sayac-bitis")
            self.sayac_dugme = self._dugme("Gizle", self._sayac_dugmesi, en=280, boy=88)
            self.sayac_dugme.set_halign(Gtk.Align.CENTER)
            for parca in (self.sayac_ad, self.sayac_kalan, self.sayac_cubuk, self.sayac_bitis):
                gorunum.pack_start(parca, False, False, 0)
            self._ekle(gorunum, self.sayac_dugme, 16)
            kod = self._kutu(Gtk.Orientation.VERTICAL, 14)
            kod.pack_start(self._etiket("tus-baslik", "Sayacı bu tahtada gizlemek için kilit kodu"), False, False, 0)
            self.sayac_kod = self._etiket("kod", "")
            self._kod_alani(self.sayac_kod)
            kod.pack_start(self.sayac_kod, False, False, 0)
            tuslar = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "Sil", "0", "Aç"]
            kod.pack_start(self._tus_takimi(tuslar, self._sayac_tus), False, False, 0)
            kod.pack_start(self._dugme("Vazgeç", self._sayac_kod_kapat, boy=80), False, False, 0)
            self.sayac_yigin.add_named(gorunum, "sayac")
            self.sayac_yigin.add_named(kod, "kod")
            return self._sayfa(self.sayac_yigin)

        def _sayac_dugmesi(self):
            g = sayac_gorunumu((self.durum or {}).get("deneme"))
            if g and g["kodlu"]:
                self.sayac_kod_acik = True
                self.sayac_girilen = ""
                self.sayac_dokunma = time.monotonic()
                self.sayac_kod.set_text("")
                self.sayac_yigin.set_visible_child_name("kod")
            else:
                self.baglanti.gonder({"tur": "sayac_kapat"})

        def _sayac_kod_kapat(self):
            self.sayac_kod_acik = False
            self.sayac_girilen = ""
            self.sayac_kod.set_text("")
            self.sayac_yigin.set_visible_child_name("sayac")

        def _sayac_tus(self, tus):
            self.sayac_dokunma = time.monotonic()
            if tus == "Sil":
                self.sayac_girilen = self.sayac_girilen[:-1]
            elif tus == "Aç":
                if self.sayac_girilen:
                    self.baglanti.gonder({"tur": "sayac_kapat", "kod": self.sayac_girilen})
                self._sayac_kod_kapat()
                return
            elif len(self.sayac_girilen) < 8:
                self.sayac_girilen += tus
            self.sayac_kod.set_text("●" * len(self.sayac_girilen))

        def _sayac_ciz(self, g):
            self.sayac_ad.set_text(g["ad"])
            self.sayac_kalan.set_text(g["kalan_metni"])
            self._sinif_ayarla(self.sayac_kalan, "son", g["son"])
            self.sayac_cubuk.set_fraction(g["oran"])
            self.sayac_bitis.set_text(g["bitis"])
            self.sayac_bitis.set_visible(bool(g["bitis"]))
            self.sayac_dugme.set_label(g["dugme"])
            # Kod istenen gizleme yalnız kilit kodu tanımlıysa yapılabilir.
            self.sayac_dugme.set_visible(not g["kodlu"] or bool((self.durum or {}).get("kod_var")))
            if self.sayac_kod_acik and not g["kodlu"]:
                self._sayac_kod_kapat()

        def _kapatma_sayfasi(self):
            kutu = self._kutu(Gtk.Orientation.VERTICAL, 18)
            self._kenar(kutu, 80, 80)
            # Aynı sayfa oturum temizliği uyarısında da kullanılır (K7): başlık ve Vazgeç'in gönderdiği
            # ileti `kapatma_kipi`ne göre değişir.
            self.kapatma_kipi = "kapatma"
            self.kapatma_baslik = self._etiket("kapatma-baslik", "Bu tahta kapatılacak")
            self.kapatma_sayac = self._etiket("kapatma-sayac")
            self.kapatma_neden = self._etiket("kapatma-neden")
            vazgec = Gtk.Button(label="Vazgeç — tahtayı kullanıyorum")
            vazgec.set_name("ana-dugme")
            vazgec.set_halign(Gtk.Align.CENTER)
            vazgec.set_can_focus(False)
            vazgec.connect(
                "clicked",
                lambda *_: self.baglanti.gonder(
                    {"tur": "temizlik_iptal" if self.kapatma_kipi == "temizlik" else "kapatma_iptal"}
                ),
            )
            for parca in (self.kapatma_baslik, self.kapatma_sayac, self.kapatma_neden, vazgec):
                kutu.pack_start(parca, False, False, 0)
            return self._sayfa(kutu)

        def _acil_sayfasi(self):
            """Acil durum / tatbikat: tam ekran, okul bandı yok; renk pencere sınıfından gelir.

            Yerleşim üç kattır: üstte bant, ortada kaydırılabilir başlık + metin, altta okul ·
            saat satırı ve "yayını kapat" düğmesi. Uzun metin ortayı büyütemez: alt kat (kural 3
            düğmesi) her metin uzunluğunda ekranda kalır.
            """
            sayfa = self._kutu(Gtk.Orientation.VERTICAL, 24)
            self._kenar(sayfa, 80, 80, 40, 40)
            self.acil_bant = self._etiket("acil-bant")
            self.acil_baslik = self._etiket("acil-baslik")
            self.acil_baslik.set_lines(2)
            self.acil_baslik.set_ellipsize(Pango.EllipsizeMode.END)
            self.acil_metin = self._etiket("acil-metin")
            self.acil_alt = self._etiket("acil-alt")
            # Yalnız sunucuya ulaşılamıyorken görünür; tek çevrimdışı iletisini gönderir (kural 3).
            self.acil_kapat = Gtk.Button(label="Sunucuya ulaşılamıyor — yayını kapat")
            self.acil_kapat.set_name("acil-kapat")
            self.acil_kapat.set_halign(Gtk.Align.CENTER)
            self.acil_kapat.set_can_focus(False)
            self.acil_kapat.connect("clicked", lambda *_: self.baglanti.gonder({"tur": "cevrimdisi_ac"}))

            orta = self._kutu(Gtk.Orientation.VERTICAL, 30)
            orta.set_valign(Gtk.Align.CENTER)
            orta.pack_start(self.acil_baslik, False, False, 0)
            orta.pack_start(self.acil_metin, False, False, 0)
            kaydirma = self._kaydirma(orta)  # kendi Viewport'unu ekler

            alt = self._kutu(Gtk.Orientation.VERTICAL, 16)
            alt.pack_start(self.acil_alt, False, False, 0)
            alt.pack_start(self.acil_kapat, False, False, 0)

            sayfa.pack_start(self.acil_bant, False, False, 0)
            sayfa.pack_start(kaydirma, True, True, 0)
            sayfa.pack_end(alt, False, False, 0)
            return sayfa

        # ---- sınav ve gözetmen sayfaları (A4) ------------------------------------------
        def _sayfa_dolu(self, govde):
            """Bant + ekranı dolduran gövde (liste ve ızgara sayfaları için)."""
            sayfa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            sayfa.pack_start(self._ust_bant(), False, False, 0)
            self._kenar(govde, 60, 60, 24, 28)
            sayfa.pack_start(govde, True, True, 0)
            return sayfa

        def _dugme(self, metin, islev, ana=False, en=0, boy=0, gecici=False):
            """Düğme; en/boy 1920x1080 pikseliyle verilir ve ekran ölçeğiyle küçülür/büyür. Sonradan
            kurulup yok edilen (gecici) düğmenin ölçüsü kaydedilmez: ölçek değişince yeniden kurulur."""
            dugme = Gtk.Button(label=metin)
            dugme.set_can_focus(False)
            if ana:
                dugme.set_name("ana-dugme")
            if gecici and (en or boy):
                dugme.set_size_request(self._o(en or -1), self._o(boy or -1))
            elif en or boy:
                self._olcu(dugme.set_size_request, en or -1, boy or -1)
            dugme.connect("clicked", lambda *_: islev())
            return dugme

        def _sinav_alt(self):
            """Sınav sayfalarının alt satırı: solda saat, ortada çevrimdışı bilgisi ve düğmesi
            (kural 3), sağda "Gözetmen"."""
            alt = self._kutu(Gtk.Orientation.HORIZONTAL, 24)
            saat = Gtk.Label(label="")
            saat.set_name("sinav-saat")
            bilgi = Gtk.Label(label="Sunucuya ulaşılamıyor. Sınav ekranı süre bitince kendiliğinden kalkar.")
            bilgi.set_name("sinav-cevrimdisi")
            bilgi.set_line_wrap(True)
            bilgi.set_max_width_chars(48)
            cevrimdisi = self._dugme("Kilidi aç", lambda: self.baglanti.gonder({"tur": "cevrimdisi_ac"}), ana=True)
            gozetmen = self._dugme("Gözetmen", self._gozetmen_ac)
            alt.pack_start(saat, False, False, 0)
            alt.pack_start(bilgi, True, True, 0)
            alt.pack_start(cevrimdisi, False, False, 0)
            alt.pack_end(gozetmen, False, False, 0)
            self.sinav_altlari.append((saat, bilgi, cevrimdisi))
            return alt

        def _sinav_giris_sayfasi(self):
            govde = self._kutu(Gtk.Orientation.VERTICAL, 10)
            self.sg_ad = self._etiket("sinav-adi")
            self.sg_ad.set_max_width_chars(60)
            self.sg_salon = self._etiket("sinav-salon")
            self.sg_bilgi = self._etiket("sinav-bilgi")
            self.sg_liste = self._izgara(2, 22)
            self.sg_liste.set_halign(Gtk.Align.CENTER)
            self.sg_liste.set_valign(Gtk.Align.START)
            self.sg_fazla = self._etiket("sinav-fazla")
            for parca in (self.sg_ad, self.sg_salon, self.sg_bilgi):
                govde.pack_start(parca, False, False, 0)
            self._ekle(govde, self._kaydirma(self.sg_liste), 12, genis=True)
            govde.pack_start(self.sg_fazla, False, False, 0)
            govde.pack_end(self._sinav_alt(), False, False, 0)
            return self._sayfa_dolu(govde)

        def _sinav_sayfasi(self):
            govde = self._kutu(Gtk.Orientation.VERTICAL, 8)
            self.ss_ad = self._etiket("sinav-adi")
            self.ss_ad.set_max_width_chars(60)
            self.ss_salon = self._etiket("sinav-salon")
            self.ss_sayac = self._etiket("sinav-sayac")
            self.ss_bitis = self._etiket("sinav-bitis")
            self.ss_kurallar = self._etiket("sinav-kurallar")
            self.ss_kurallar.set_max_width_chars(80)
            # Uzun kurallar alt satırı (Gözetmen, kural 3 "Kilidi aç") ekrandan itmesin: satır sınırı
            # ve kaydırılabilir orta; alt satır her metin uzunluğunda ekranda kalır.
            self.ss_kurallar.set_lines(2)  # paragraf (kural) başına en çok 2 satır
            self.ss_kurallar.set_ellipsize(Pango.EllipsizeMode.END)
            self.ss_durum = self._etiket("sinav-durum")
            orta = self._kutu(Gtk.Orientation.VERTICAL, 10)
            orta.set_valign(Gtk.Align.CENTER)
            for parca in (self.ss_ad, self.ss_salon, self.ss_sayac, self.ss_bitis, self.ss_kurallar, self.ss_durum):
                orta.pack_start(parca, False, False, 0)
            govde.pack_start(self._kaydirma(orta), True, True, 0)
            govde.pack_end(self._sinav_alt(), False, False, 0)
            return self._sayfa_dolu(govde)

        def _gozetmen_kod_sayfasi(self):
            govde = self._kutu(Gtk.Orientation.HORIZONTAL, 120, iki_sutun=True)
            sol = self._kutu(Gtk.Orientation.VERTICAL, 12)
            sol.set_valign(Gtk.Align.CENTER)
            # Hata metni gelince tuş takımı kaymasın: sol sütunun eni ölçekli sabittir (1920'de 640).
            self._olcu(sol.set_size_request, 640, -1)
            sol.pack_start(self._etiket("gozetmen-baslik", "Gözetmen kodu"), False, False, 0)
            self.gk_salon = self._etiket("sinav-salon")
            self.gk_bilgi = self._etiket("gozetmen-bilgi", "Salon fişindeki 6 haneli kodu girin.")
            self.gk_bilgi.set_max_width_chars(34)
            self.gk_hata = self._etiket("gozetmen-hata")
            self.gk_hata.set_max_width_chars(34)
            for parca in (self.gk_salon, self.gk_bilgi, self.gk_hata):
                sol.pack_start(parca, False, False, 0)
            vazgec = self._dugme("Vazgeç", self._gozetmen_vazgec)
            vazgec.set_halign(Gtk.Align.CENTER)
            self._ekle(sol, vazgec, 24)
            sag = self._kutu(Gtk.Orientation.VERTICAL, 10)
            sag.set_valign(Gtk.Align.CENTER)
            self.gk_kod = self._etiket("kod", "")
            self._ekle(sag, self.gk_kod, 6)
            self.gk_tuslar = self._tus_takimi(["1", "2", "3", "4", "5", "6", "7", "8", "9", "Sil", "0", "Tamam"],
                                              self._gozetmen_tus)  # fmt: skip
            sag.pack_start(self.gk_tuslar, False, False, 0)
            govde.pack_start(sol, False, False, 0)
            govde.pack_start(sag, False, False, 0)
            return self._sayfa(govde)

        def _gozetmen_menu_sayfasi(self):
            govde = self._kutu(Gtk.Orientation.VERTICAL, 16)
            govde.pack_start(self._etiket("gozetmen-baslik", "Gözetmen"), False, False, 0)
            self.gm_salon = self._etiket("sinav-salon")
            govde.pack_start(self.gm_salon, False, False, 0)
            self.gm_yoklama = self._dugme("Yoklama al", lambda: self.baglanti.gonder({"tur": "gozetmen_yoklama"}),
                                          ana=True, en=560, boy=110)  # fmt: skip
            self.gm_yoklama.set_halign(Gtk.Align.CENTER)
            self._ekle(govde, self.gm_yoklama, 20)
            self.gm_neden = self._etiket("gozetmen-bilgi")
            self.gm_hata = self._etiket("gozetmen-hata")
            govde.pack_start(self.gm_neden, False, False, 0)
            govde.pack_start(self.gm_hata, False, False, 0)
            cik = self._dugme("Çık", lambda: self.baglanti.gonder({"tur": "gozetmen_cikis"}), en=300, boy=90)
            cik.set_halign(Gtk.Align.CENTER)
            self._ekle(govde, cik, 20)
            return self._sayfa(govde)

        def _gozetmen_yoklama_sayfasi(self):
            govde = self._kutu(Gtk.Orientation.VERTICAL, 10)
            self.gy_baslik = self._etiket("sinav-adi")
            self.gy_hata = self._etiket("gozetmen-hata")
            self.gy_izgara = self._izgara(10, 10)
            self.gy_izgara.set_row_homogeneous(True)
            self.gy_izgara.set_column_homogeneous(True)
            self.gy_izgara.set_halign(Gtk.Align.CENTER)
            self.gy_izgara.set_valign(Gtk.Align.CENTER)
            alt = self._kutu(Gtk.Orientation.HORIZONTAL, 24)
            alt.set_halign(Gtk.Align.CENTER)
            self.gy_kaydet = self._dugme("Kaydet", self._gozetmen_kaydet, ana=True, en=320, boy=90)
            self.gy_vazgec = self._dugme("Vazgeç", lambda: self.baglanti.gonder({"tur": "gozetmen_cikis"}), en=240, boy=90)
            alt.pack_start(self.gy_kaydet, False, False, 0)
            alt.pack_start(self.gy_vazgec, False, False, 0)
            govde.pack_start(self.gy_baslik, False, False, 0)
            govde.pack_start(self.gy_hata, False, False, 0)
            self._ekle(govde, self._kaydirma(self.gy_izgara), 8, genis=True)
            govde.pack_end(alt, False, False, 0)
            return self._sayfa_dolu(govde)

        # ---- ders yoklaması sayfaları (A5) -----------------------------------------------
        def _yoklama_pin_sayfasi(self):
            """Öğretmen kodu (3 hane) ve PIN (6 hane): kilit tuş takımıyla aynı ölçüde 12 tuş."""
            govde = self._kutu(Gtk.Orientation.HORIZONTAL, 120, iki_sutun=True)
            sol = self._kutu(Gtk.Orientation.VERTICAL, 12)
            sol.set_valign(Gtk.Align.CENTER)
            # Hata metni gelince tuş takımı kaymasın: sol sütunun eni ölçekli sabittir (1920'de 720).
            self._olcu(sol.set_size_request, 720, -1)
            self.yp_baslik = self._etiket("yoklama-baslik", "Ders yoklaması")
            self.yp_baslik.set_max_width_chars(28)
            sol.pack_start(self.yp_baslik, False, False, 0)
            self.yp_bilgi = self._etiket("yoklama-bilgi")
            self.yp_bilgi.set_max_width_chars(40)
            self.yp_sube = self._etiket("yoklama-bilgi")
            self.yp_adim = self._etiket("yoklama-adim")
            self.yp_adim.set_max_width_chars(36)
            self.yp_hata = self._etiket("yoklama-hata")
            self.yp_hata.set_max_width_chars(36)
            ipucu = self._etiket("yoklama-bilgi", "PIN'i girerken tuş takımını elinizle kapatın.")
            ipucu.set_max_width_chars(40)
            for parca in (self.yp_bilgi, self.yp_sube, self.yp_adim, self.yp_hata, ipucu):
                sol.pack_start(parca, False, False, 0)
            vazgec = self._dugme("Vazgeç", lambda: self.baglanti.gonder({"tur": "yoklama_kapat"}), en=300, boy=90)
            vazgec.set_halign(Gtk.Align.CENTER)
            self._ekle(sol, vazgec, 24)
            # USB kipinde: bellek takılıyken başka öğretmen kendi kodu ve PIN'iyle yoklama alabilsin.
            self.yp_kodpin = self._dugme("Başka öğretmen (kod ve PIN)", lambda: self.baglanti.gonder({"tur": "yoklama_kod_pin"}))
            self.yp_kodpin.set_halign(Gtk.Align.CENTER)
            sol.pack_start(self.yp_kodpin, False, False, 0)
            sag = self._kutu(Gtk.Orientation.VERTICAL, 10)
            sag.set_valign(Gtk.Align.CENTER)
            self.yp_kod = self._etiket("kod", "")
            self._ekle(sag, self.yp_kod, 6)
            self.yp_tuslar = self._tus_takimi(["1", "2", "3", "4", "5", "6", "7", "8", "9", "Sil", "0", "Tamam"],
                                              self._yoklama_tus)  # fmt: skip
            sag.pack_start(self.yp_tuslar, False, False, 0)
            govde.pack_start(sol, False, False, 0)
            govde.pack_start(sag, False, False, 0)
            return self._sayfa(govde)

        def _usb_pin_sayfasi(self):
            """USB anahtarla kilit açma PIN'i (0.11.0): yoklama PIN sayfasıyla aynı yerleşim, 12 tuş."""
            govde = self._kutu(Gtk.Orientation.HORIZONTAL, 120, iki_sutun=True)
            sol = self._kutu(Gtk.Orientation.VERTICAL, 12)
            sol.set_valign(Gtk.Align.CENTER)
            self._olcu(sol.set_size_request, 720, -1)
            sol.pack_start(self._etiket("yoklama-baslik", "USB anahtarla aç"), False, False, 0)
            self.up_sahip = self._etiket("yoklama-bilgi")
            self.up_sahip.set_max_width_chars(40)
            self.up_adim = self._etiket("yoklama-adim", "PIN'inizi girin")
            self.up_hata = self._etiket("yoklama-hata")
            self.up_hata.set_max_width_chars(36)
            ipucu = self._etiket("yoklama-bilgi", "PIN'i girerken tuş takımını elinizle kapatın.")
            ipucu.set_max_width_chars(40)
            for parca in (self.up_sahip, self.up_adim, self.up_hata, ipucu):
                sol.pack_start(parca, False, False, 0)
            vazgec = self._dugme("Vazgeç", self._usb_vazgec, en=300, boy=90)
            vazgec.set_halign(Gtk.Align.CENTER)
            self._ekle(sol, vazgec, 24)
            sag = self._kutu(Gtk.Orientation.VERTICAL, 10)
            sag.set_valign(Gtk.Align.CENTER)
            self.up_kod = self._etiket("kod", "")
            self._ekle(sag, self.up_kod, 6)
            self.up_tuslar = self._tus_takimi(["1", "2", "3", "4", "5", "6", "7", "8", "9", "Sil", "0", "Tamam"], self._usb_tus)
            sag.pack_start(self.up_tuslar, False, False, 0)
            govde.pack_start(sol, False, False, 0)
            govde.pack_start(sag, False, False, 0)
            return self._sayfa(govde)

        def _telefon_pin_sayfasi(self):
            """Telefon koduyla kilit açma (0.31.0): öğretmen kodu (3 hane), sonra telefondaki 6 hane; PIN sayfasıyla aynı yerleşim."""
            govde = self._kutu(Gtk.Orientation.HORIZONTAL, 120, iki_sutun=True)
            sol = self._kutu(Gtk.Orientation.VERTICAL, 12)
            sol.set_valign(Gtk.Align.CENTER)
            self._olcu(sol.set_size_request, 720, -1)
            self.tp_adim = self._etiket("yoklama-adim")
            self.tp_adim.set_max_width_chars(36)
            self.tp_hata = self._etiket("yoklama-hata")
            self.tp_hata.set_max_width_chars(36)
            ipucu = self._etiket("yoklama-bilgi", "Kod, telefonunuzdaki doğrulama uygulamasında Tahta Kontrol satırında yazar; 30 saniyede bir değişir.")
            ipucu.set_max_width_chars(40)
            sol.pack_start(self._etiket("yoklama-baslik", "Telefon koduyla aç"), False, False, 0)
            for parca in (self.tp_adim, self.tp_hata, ipucu):
                sol.pack_start(parca, False, False, 0)
            vazgec = self._dugme("Vazgeç", self._telefon_vazgec, en=300, boy=90)
            vazgec.set_halign(Gtk.Align.CENTER)
            self._ekle(sol, vazgec, 24)
            sag = self._kutu(Gtk.Orientation.VERTICAL, 10)
            sag.set_valign(Gtk.Align.CENTER)
            self.tp_kod = self._etiket("kod", "")
            self._ekle(sag, self.tp_kod, 6)
            self.tp_tuslar = self._tus_takimi(["1", "2", "3", "4", "5", "6", "7", "8", "9", "Sil", "0", "Tamam"], self._telefon_tus)
            sag.pack_start(self.tp_tuslar, False, False, 0)
            govde.pack_start(sol, False, False, 0)
            govde.pack_start(sag, False, False, 0)
            return self._sayfa(govde)

        def _telefon_ac(self):
            self.tk_kod, self.tk_pin = "", ""
            self.baglanti.gonder({"tur": "telefon_kilit_ac"})

        def _telefon_vazgec(self):
            self.tk_kod, self.tk_pin = "", ""
            self.baglanti.gonder({"tur": "telefon_vazgec"})

        def _telefon_tus(self, tus):
            self.tk_kod, self.tk_pin, gonder = telefon_tusu(self.tk_kod, self.tk_pin, tus)
            if gonder:
                self.baglanti.gonder({"tur": "telefon_pin", "kod": self.tk_kod, "pin": self.tk_pin})
                self.tk_pin = ""
            self._telefon_yaz()

        def _telefon_yaz(self):
            if len(self.tk_kod) < YOKLAMA_KOD_HANE:
                self.tp_adim.set_text("Öğretmen kodunuz (3 hane)")
                self.tp_kod.set_text(self.tk_kod + "_" * (YOKLAMA_KOD_HANE - len(self.tk_kod)))
            else:
                self.tp_adim.set_text(f"Telefondaki kod (6 hane) · öğretmen kodu {self.tk_kod}")
                # Kod bir kez geçer ve sürekli değişir: gizlemek yerine gösterilir, yanlış yazılan rakam görülsün.
                self.tp_kod.set_text(self.tk_pin + "_" * (YOKLAMA_PIN_HANE - len(self.tk_pin)))

        def _usb_tus(self, tus):
            if tus == "Sil":
                self.usb_girilen = self.usb_girilen[:-1]
            elif tus == "Tamam":
                if len(self.usb_girilen) == YOKLAMA_PIN_HANE:
                    # PIN servise iletilir ve sunucuda doğrulanır; burada saklanmaz.
                    self.baglanti.gonder({"tur": "usb_pin", "pin": self.usb_girilen})
                    self.usb_girilen = ""
            elif len(self.usb_girilen) < YOKLAMA_PIN_HANE:
                self.usb_girilen += tus
            self.up_kod.set_text("●" * len(self.usb_girilen) + "○" * (YOKLAMA_PIN_HANE - len(self.usb_girilen)))

        def _usb_vazgec(self):
            self.usb_girilen = ""
            self.baglanti.gonder({"tur": "usb_vazgec"})

        def _yoklama_izgarasi(self, aralik=8):
            """Alanı eşit paylaşan ızgara: sabit en/boy yok, yalnız sütun x satır seçilir (kaydırma yok)."""
            izgara = self._izgara(aralik, aralik)
            izgara.set_row_homogeneous(True)
            izgara.set_column_homogeneous(True)
            izgara.set_hexpand(True)
            izgara.set_vexpand(True)
            return izgara

        def _yoklama_basligi(self, metin):
            baslik = Gtk.Label(label=metin)
            baslik.set_name("secim-baslik")
            baslik.set_xalign(0)
            baslik.set_ellipsize(Pango.EllipsizeMode.END)
            return baslik

        def _yoklama_liste_sayfasi(self):
            """Liste görünümü: üstte şube + BÜYÜK ders/saat düğmesi + öğretmen + kalan süre, ortada alanı paylaşan
            öğrenci ızgarası, altta "Yok · Geç · Derste" [‹] Sayfa 1/2 [›] [Temizle] [Vazgeç] [KAYDET].
            Seçim görünümü (aynı sayfa): üstte öneri düğmesi + ★ öne alınan şubeler; solda düzey, ortada şube
            ızgarası, sağda ders saati sütunu. İki görünümde de KAYDIRMA YOKTUR."""
            def gonder(mesaj):  # bağlantı sayfalardan sonra kurulur: dokunuş anında okunur
                self.baglanti.gonder(mesaj)

            govde = self._kutu(Gtk.Orientation.VERTICAL, 10)
            ust = self._kutu(Gtk.Orientation.HORIZONTAL, 20, iki_sutun=True)  # portre ekranda iki satır
            ust_sol = self.yl_ust_sol = self._kutu(Gtk.Orientation.HORIZONTAL, 20)
            ust_sag = self._kutu(Gtk.Orientation.HORIZONTAL, 20)
            self.yl_sube = Gtk.Label(label="")
            self.yl_sube.set_name("yoklama-sube")
            self.yl_ders = self._dugme("", lambda: gonder({"tur": "yoklama_sec", "secim": True}))
            self.yl_ders.set_name("yoklama-ders")
            self.yl_ust = Gtk.Label(label="")
            self.yl_ust.set_name("yoklama-ust")
            self.yl_ust.set_xalign(0)
            self.yl_ust.set_ellipsize(Pango.EllipsizeMode.END)
            self.yl_degistir = self._dugme("Şube değiştir", lambda: gonder({"tur": "yoklama_sec", "secim": True}))
            self.yl_kalan = Gtk.Label(label="")
            self.yl_kalan.set_name("yoklama-kalan")
            ust_sol.pack_start(self.yl_sube, False, False, 0)
            ust_sol.pack_start(self.yl_ders, False, False, 0)
            ust_sag.pack_start(self.yl_ust, True, True, 0)
            ust_sag.pack_end(self.yl_kalan, False, False, 0)
            ust_sag.pack_end(self.yl_degistir, False, False, 0)
            ust.pack_start(ust_sol, False, False, 0)
            ust.pack_start(ust_sag, True, True, 0)
            self.yl_bilgi = Gtk.Label(label="")
            self.yl_bilgi.set_name("yoklama-bilgi")
            self.yl_bilgi.set_xalign(0)
            self.yl_bilgi.set_line_wrap(True)  # dar (portre) ekranda ikinci satıra iner; pencereyi genişletmez
            self.yl_bilgi.set_lines(2)
            self.yl_bilgi.set_ellipsize(Pango.EllipsizeMode.END)
            self.yl_hata = Gtk.Label(label="")
            self.yl_hata.set_name("yoklama-hata")
            self.yl_hata.set_xalign(0)
            self.yl_hata.set_line_wrap(True)
            self.yl_hata.set_lines(2)
            self.yl_hata.set_ellipsize(Pango.EllipsizeMode.END)

            self.yl_izgara = self._yoklama_izgarasi()

            self.yl_secim = self._kutu(Gtk.Orientation.VERTICAL, 14)
            self.yl_once = self._kutu(Gtk.Orientation.HORIZONTAL, 12, iki_sutun=True)  # öneri düğmesi + ★ şubeler
            self.yl_oneri_kutu = self._kutu(Gtk.Orientation.HORIZONTAL, 12)
            self.yl_yildizlar = self._kutu(Gtk.Orientation.HORIZONTAL, 12)
            self.yl_once.pack_start(self.yl_oneri_kutu, False, False, 0)
            self.yl_once.pack_start(self.yl_yildizlar, False, False, 0)
            orta = self._kutu(Gtk.Orientation.HORIZONTAL, 28, iki_sutun=True)
            self.yl_duzey_kutu = self._kutu(Gtk.Orientation.VERTICAL, 8)
            self.yl_duzeyler = self._yoklama_izgarasi()
            self.yl_duzeyler.set_hexpand(False)
            self.yl_duzey_kutu.pack_start(self._yoklama_basligi("Düzey"), False, False, 0)
            self.yl_duzey_kutu.pack_start(self.yl_duzeyler, True, True, 0)
            sube_kutu = self._kutu(Gtk.Orientation.VERTICAL, 8)
            self.yl_sube_baslik = self._yoklama_basligi("Şube")
            self.yl_subeler = self._yoklama_izgarasi()
            sube_kutu.pack_start(self.yl_sube_baslik, False, False, 0)
            sube_kutu.pack_start(self.yl_subeler, True, True, 0)
            ders_kutu = self._kutu(Gtk.Orientation.VERTICAL, 8)
            self.yl_ders_baslik = self._yoklama_basligi("Ders saati")
            self.yl_dersler = self._yoklama_izgarasi()
            self.yl_dersler.set_hexpand(False)
            self.yl_ders_bos = self._etiket("yoklama-bilgi", "Önce şubeyi seçin.")
            self.yl_ders_bos.set_valign(Gtk.Align.START)
            ders_kutu.pack_start(self.yl_ders_baslik, False, False, 0)
            ders_kutu.pack_start(self.yl_dersler, True, True, 0)
            ders_kutu.pack_start(self.yl_ders_bos, True, True, 0)
            orta.pack_start(self.yl_duzey_kutu, False, False, 0)
            orta.pack_start(sube_kutu, True, True, 0)
            orta.pack_start(ders_kutu, False, False, 0)
            self.yl_secim.pack_start(self.yl_once, False, False, 0)
            self.yl_secim.pack_start(orta, True, True, 0)

            alt = self.yl_alt = self._kutu(Gtk.Orientation.HORIZONTAL, 16, iki_sutun=True)  # portre ekranda iki satır
            alt_sol = self._kutu(Gtk.Orientation.HORIZONTAL, 16)
            alt_sag = self._kutu(Gtk.Orientation.HORIZONTAL, 16)
            self.yl_sayi = Gtk.Label(label="")
            self.yl_sayi.set_name("yoklama-sayi")
            self.yl_sayi.set_xalign(0)
            self.yl_sayi.set_ellipsize(Pango.EllipsizeMode.END)  # dar ekranda düğmeleri ekrandan itmesin
            self.yl_geri = self._dugme("‹", lambda: gonder({"tur": "yoklama_sayfa", "yon": -1}), en=90, boy=90)
            self.yl_ileri = self._dugme("›", lambda: gonder({"tur": "yoklama_sayfa", "yon": 1}), en=90, boy=90)
            self.yl_sayfa = Gtk.Label(label="")
            self.yl_sayfa.set_name("yoklama-sayfa")
            # [Temizle] bütün sayfalardaki işaretleri siler ve geri alınamaz: KAYDET/Vazgeç'ten uzakta (en solda) durur
            # ve iki dokunuş ister (ilk dokunuş "Hepsini sil (n)" diye sorar, birkaç saniyede kendiliğinden vazgeçer).
            self.yk_temizle_onay = None  # (monotonik bitiş, o andaki işaret sayısı) | None
            self.yl_temizle = self._dugme("Temizle", self._yoklama_temizle_dokun, boy=90)
            self.yl_kaydet = self._dugme("KAYDET", self._yoklama_ana_dugme, ana=True, en=300, boy=90)
            vazgec = self._dugme("Vazgeç", lambda: gonder({"tur": "yoklama_kapat"}), boy=90)
            alt_sol.pack_start(self.yl_temizle, False, False, 0)
            alt_sol.pack_start(self.yl_sayi, True, True, 0)
            for parca in (self.yl_ileri, self.yl_sayfa, self.yl_geri):
                alt_sol.pack_end(parca, False, False, 0)
            for parca in (self.yl_kaydet, vazgec):
                alt_sag.pack_end(parca, False, False, 0)
            alt.pack_start(alt_sol, True, True, 0)
            alt.pack_start(alt_sag, False, False, 0)

            govde.pack_start(ust, False, False, 0)
            govde.pack_start(self.yl_bilgi, False, False, 0)
            govde.pack_start(self.yl_hata, False, False, 0)
            govde.pack_start(self.yl_izgara, True, True, 0)
            govde.pack_start(self.yl_secim, True, True, 0)
            govde.pack_end(alt, False, False, 0)
            return self._sayfa_dolu(govde)

        def _yoklama_onay_sayfasi(self):
            govde = self._kutu(Gtk.Orientation.VERTICAL, 24)
            self.yo_ust = self._etiket("yoklama-bilgi")
            self.yo_baslik = self._etiket("yoklama-baslik")
            self.yo_liste = self._etiket("yoklama-onay-liste")
            self.yo_liste.set_max_width_chars(70)
            self.yo_hata = self._etiket("yoklama-hata")
            self.yo_hata.set_max_width_chars(50)
            dugmeler = self._kutu(Gtk.Orientation.HORIZONTAL, 24)
            dugmeler.set_halign(Gtk.Align.CENTER)
            self.yo_geri = self._dugme("Geri", lambda: self.baglanti.gonder({"tur": "yoklama_geri"}), en=300, boy=96)
            self.yo_onayla = self._dugme("Onayla", lambda: self.baglanti.gonder({"tur": "yoklama_onayla"}), ana=True, en=300, boy=96)
            dugmeler.pack_start(self.yo_geri, False, False, 0)
            dugmeler.pack_start(self.yo_onayla, False, False, 0)
            for parca in (self.yo_ust, self.yo_baslik, self.yo_liste, self.yo_hata):
                govde.pack_start(parca, False, False, 0)
            self._ekle(govde, dugmeler, 16)
            return self._sayfa(govde)

        def _yoklama_ileti_sayfasi(self):
            govde = self._kutu(Gtk.Orientation.VERTICAL, 40)
            self.yi_metin = self._etiket("yoklama-ileti")
            self.yi_metin.set_max_width_chars(40)
            self.yi_kapat = self._dugme("Kapat", lambda: self.baglanti.gonder({"tur": "yoklama_kapat"}), en=300, boy=90)
            self.yi_kapat.set_halign(Gtk.Align.CENTER)
            govde.pack_start(self.yi_metin, False, False, 0)
            govde.pack_start(self.yi_kapat, False, False, 0)
            return self._sayfa(govde)

        def _pencere_sinifi(self, sinif):
            """Acil/tatbikat rengini pencereye verir; başka sayfaya geçince kaldırır."""
            if sinif == self.pencere_sinifi:
                return
            baglam = self.pencere.get_style_context()
            if self.pencere_sinifi:
                baglam.remove_class(self.pencere_sinifi)
            if sinif:
                baglam.add_class(sinif)
            self.pencere_sinifi = sinif

        def _acil_alt_yaz(self):
            okul = (self.durum or {}).get("okul_adi") or "Tahta Kontrol"
            self.acil_alt.set_text(f"{okul} · {time.strftime('%H:%M')}")

        # ---- olaylar ---------------------------------------------------------
        def _tus(self, _dugme, tus):
            self.tus_dokunma = time.monotonic()
            if tus == "Sil":
                self.girilen = self.girilen[:-1]
            elif tus == "Aç":
                if self.girilen:
                    self.baglanti.gonder({"tur": "kod", "kod": self.girilen})
                self.girilen = ""
            elif len(self.girilen) < 8:
                self.girilen += tus
            self.kod_etiketi.set_text("●" * len(self.girilen))

        # ---- gözetmen (A4) ------------------------------------------------------------
        def _gozetmen_ac(self):
            self.gozetmen_kod_acik = True
            self.gozetmen_girilen = ""
            self.gozetmen_dokunma = time.time()
            self.gk_kod.set_text("")
            self._ciz()

        def _gozetmen_vazgec(self):
            self.gozetmen_kod_acik = False
            self.gozetmen_girilen = ""
            self.gk_kod.set_text("")
            self.baglanti.gonder({"tur": "gozetmen_cikis"})  # servis eski hata metnini de siler
            self._ciz()

        def _gozetmen_tus(self, tus):
            self.gozetmen_dokunma = time.time()
            if tus == "Sil":
                self.gozetmen_girilen = self.gozetmen_girilen[:-1]
            elif tus == "Tamam":
                if self.gozetmen_girilen:
                    # Kod servise iletilir, sunucuda doğrulanır; burada saklanmaz.
                    self.baglanti.gonder({"tur": "gozetmen_kod", "kod": self.gozetmen_girilen})
                self.gozetmen_girilen = ""
            elif len(self.gozetmen_girilen) < 6:
                self.gozetmen_girilen += tus
            self.gk_kod.set_text("●" * len(self.gozetmen_girilen))

        def _gozetmen_kaydet(self):
            self.baglanti.gonder({"tur": "gozetmen_kaydet", "gelmeyen": sorted(self.izgara_isaret)})

        def _koltuk_degisti(self, dugme, oge):
            koltuk = oge["k"]
            if dugme.get_active():
                self.izgara_isaret.add(koltuk)
            else:
                self.izgara_isaret.discard(koltuk)
            dugme.set_label(koltuk_etiketi(oge, dugme.get_active()))
            self._koltuk_etiketi_hizala(dugme)  # set_label etiketi yeniden kurar
            self._izgara_basligi()

        def _koltuk_etiketi_hizala(self, dugme):
            """Ortalı ve satır satır kısaltılabilir: uzun maskeli ad düğmeyi (ve ızgarayı) genişletmesin;
            koltuk numarası ilk satırdadır, kısalan yalnız adın sonu olur."""
            etiket = dugme.get_child()
            if isinstance(etiket, Gtk.Label):
                etiket.set_justify(Gtk.Justification.CENTER)
                etiket.set_ellipsize(Pango.EllipsizeMode.END)

        def _izgara_basligi(self):
            self.gy_baslik.set_text(f"Gelmeyenlere dokunun · Gelmeyen: {len(self.izgara_isaret)}")

        def _izgara_temizle(self):
            """Yoklama ızgarası kapanınca düğmeler ve işaretler silinir (ekranda iz kalmaz)."""
            for cocuk in self.gy_izgara.get_children():
                cocuk.destroy()
            self.izgara_dugmeleri = {}
            self.izgara_isaret = set()
            self.izgara_oturum = None

        def _izgara_kur(self, gozetmen):
            self._izgara_temizle()
            liste = gozetmen.get("liste") or []
            self.izgara_isaret = {k for k in gozetmen.get("gelmeyen") or [] if isinstance(k, int)}
            n = len(liste)
            sutun = izgara_sutun(n, self.ekran_en, self.ekran_boy)
            dugme_en, dugme_boy = izgara_dugme_olcusu(n, self.ekran_en, self.ekran_boy, self.olcek)
            for sira, oge in enumerate(liste):
                gelmedi = oge["k"] in self.izgara_isaret
                dugme = Gtk.ToggleButton(label=koltuk_etiketi(oge, gelmedi))
                dugme.set_name("koltuk")
                dugme.set_can_focus(False)
                dugme.set_size_request(dugme_en, dugme_boy)
                dugme.set_active(gelmedi)
                self._koltuk_etiketi_hizala(dugme)
                dugme.connect("toggled", self._koltuk_degisti, oge)
                self.gy_izgara.attach(dugme, sira % sutun, sira // sutun, 1, 1)
                self.izgara_dugmeleri[oge["k"]] = (dugme, oge)
            self.gy_izgara.show_all()  # yalnız ızgaranın içi (pencere değil)
            self.izgara_oturum = gozetmen.get("oturum")
            self._izgara_basligi()

        def _liste_kur(self, liste):
            imza = json.dumps(liste, ensure_ascii=False, sort_keys=True)
            if imza == self.liste_imza:
                return
            self.liste_imza = imza
            for cocuk in self.sg_liste.get_children():
                cocuk.destroy()
            if not liste:
                return
            n = len(liste)
            karakter = liste_satir_karakteri(liste)
            sutun = liste_sutun_sayisi(n, self.ekran_en, self.olcek, karakter)
            satir = -(-n // sutun)
            punto = liste_punto(satir, self.ekran_boy, self.olcek, self.ekran_en, sutun, karakter)
            self.liste_saglayici.load_from_data(f".liste-hucre {{ font-size: {punto}px; }}".encode("ascii"))
            for sira, oge in enumerate(liste):
                kolon, satir_no = divmod(sira, satir)  # koltuk sırası sütun sütun yukarıdan aşağı
                for j, metin in enumerate(liste_hucreleri(oge)):
                    etiket = Gtk.Label(label=metin)
                    baglam = etiket.get_style_context()
                    baglam.add_class("liste-hucre")
                    if j == 0:
                        baglam.add_class("liste-no")
                    etiket.set_xalign(1 if j == 0 else 0)
                    self.sg_liste.attach(etiket, kolon * 5 + j, satir_no, 1, 1)
                if satir_no == 0 and kolon < sutun - 1:
                    ara = Gtk.Label(label="")
                    ara.set_size_request(self._o(56), -1)
                    self.sg_liste.attach(ara, kolon * 5 + 4, 0, 1, 1)
            self.sg_liste.show_all()

        # ---- ders yoklaması (A5) ------------------------------------------------------------
        def _tus_basildi(self, _pencere, olay):
            """Fiziksel klavye: yalnız yoklama PIN sayfasında rakam, BackSpace (Sil), Enter (Tamam)."""
            sayfa = self.yigin.get_visible_child_name()
            if sayfa == "yoklama-pin" and self.yp_tuslar.get_sensitive():
                islev = self._yoklama_tus
            elif sayfa == "usb-pin" and self.up_tuslar.get_sensitive():
                islev = self._usb_tus
            elif sayfa == "telefon-pin" and self.tp_tuslar.get_sensitive():
                islev = self._telefon_tus
            else:
                return False
            ad = Gdk.keyval_name(olay.keyval) or ""
            ad = ad[3:] if ad.startswith("KP_") else ad
            if len(ad) == 1 and ad.isdigit():
                islev(ad)
            elif ad == "BackSpace":
                islev("Sil")
            elif ad in ("Return", "Enter"):
                islev("Tamam")
            else:
                return False
            return True

        def _yoklama_tus(self, tus):
            if tus == "Sil":
                if self.yk_adim == "pin" and not self.yk_pin and not self.yk_usb:
                    self.yk_adim = "kod"  # boş PIN'de Sil: öğretmen kodunu düzeltmeye dön
                elif self.yk_adim == "pin":
                    self.yk_pin = self.yk_pin[:-1]
                else:
                    self.yk_kod = self.yk_kod[:-1]
            elif tus == "Tamam":
                if self.yk_adim == "kod" and len(self.yk_kod) == YOKLAMA_KOD_HANE:
                    self.yk_adim = "pin"
                elif self.yk_adim == "pin" and len(self.yk_pin) == YOKLAMA_PIN_HANE:
                    # PIN servise iletilir ve sunucuda doğrulanır; burada saklanmaz. USB kipinde kod boş gider.
                    kod = "" if self.yk_usb else self.yk_kod
                    self.baglanti.gonder({"tur": "yoklama_pin", "kod": kod, "pin": self.yk_pin})
                    self.yk_pin = ""
            elif self.yk_adim == "kod":
                self.yk_kod = (self.yk_kod + tus)[:YOKLAMA_KOD_HANE]
                if len(self.yk_kod) == YOKLAMA_KOD_HANE:
                    self.yk_adim = "pin"  # üçüncü haneden sonra PIN'e geçilir
            elif len(self.yk_pin) < YOKLAMA_PIN_HANE:
                self.yk_pin += tus
            self._yoklama_pin_yaz()

        def _yoklama_pin_yaz(self):
            if self.yk_usb:
                self.yp_adim.set_text("PIN'inizi girin")
                self.yp_kod.set_text("●" * len(self.yk_pin) + "○" * (YOKLAMA_PIN_HANE - len(self.yk_pin)))
            elif self.yk_adim == "kod":
                self.yp_adim.set_text("Öğretmen kodunuz (3 hane)")
                # Öğretmen kodu gizli değildir; PIN yalnız nokta olarak görünür.
                self.yp_kod.set_text(self.yk_kod + "_" * (YOKLAMA_KOD_HANE - len(self.yk_kod)))
            else:
                telefon = isinstance((self.durum or {}).get("telefon"), dict)
                self.yp_adim.set_text(f"{'PIN ya da telefon kodu' if telefon else 'PIN'} (6 hane) · öğretmen kodu {self.yk_kod}")
                self.yp_kod.set_text("●" * len(self.yk_pin) + "○" * (YOKLAMA_PIN_HANE - len(self.yk_pin)))

        def _yoklama_liste_temizle(self):
            """Öğrenci düğmeleri yok edilir: etiketler ve işaretler pencerede ve bellekte kalmaz."""
            for cocuk in self.yl_izgara.get_children():
                cocuk.destroy()
            self.yk_dugmeler = {}
            self.yk_durumlar = {}
            self.yk_liste_imza = None

        def _yoklama_secim_temizle(self):
            for kap in (self.yl_oneri_kutu, self.yl_yildizlar, self.yl_duzeyler, self.yl_subeler, self.yl_dersler):
                for cocuk in kap.get_children():
                    cocuk.destroy()
            self.yk_secim_imza = None

        def _yoklama_temizle(self):
            self._yoklama_liste_temizle()
            self._yoklama_secim_temizle()
            self.yk_oturum = None
            self.yk_duzey = self.yk_duzey_sube = None
            self.yk_adim, self.yk_kod, self.yk_pin, self.yk_usb = "kod", "", "", False
            self.yp_kod.set_text("")
            # Onay ve liste sayfasındaki etiketler (yok/geç yazılanların maskeli adları) de bellekte kalmaz.
            for etiket in (self.yo_ust, self.yo_baslik, self.yo_liste, self.yl_ust, self.yl_bilgi, self.yl_sube, self.yl_sayi):
                etiket.set_text("")
            self.yl_ders.set_label("")

        def _izgara_doldur(self, izgara, sutun, satir, dolu):
            """Homojen ızgaranın boş hücrelerine boş etiket koyar: satır/sütun sayısı sabit kalsın (boş satır
            sıfıra inmesin), az öğeli ızgarada düğmeler bütün alanı kaplamasın."""
            for sira in range(dolu, sutun * satir):
                izgara.attach(Gtk.Label(label=""), sira % sutun, sira // sutun, 1, 1)

        def _ogrenci_etiketi(self, kayit, durum):
            """Düğmenin durum yazısı ("YOK" / "GEÇ") ve rengi. Düğmenin içi kendi etiketlerimizdir (üstte numara +
            durum, altta ad): set_label çağrılmaz, hizalama ve kısaltma ayarı değişimlerde kaybolmaz."""
            yazi, secili = ogrenci_durum_yazisi(durum, kayit.get("faaliyet"))
            kayit["durum"].set_text(yazi)
            baglam = kayit["dugme"].get_style_context()
            for sinif in ("yok", "gec", "faaliyet"):
                (baglam.add_class if secili == sinif else baglam.remove_class)(sinif)

        def _ogrenci_dugmesi(self, oge):
            ust_metin, alt_metin = ogrenci_dugme_satirlari(oge.get("etiket") or "")
            dugme = Gtk.Button()
            dugme.set_name("ogrenci")
            dugme.set_can_focus(False)
            dugme.set_size_request(-1, self._o(YOKLAMA_DOKUNMA_EN_AZ))  # geçici düğme: ölçek değişince yeniden kurulur
            ic = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            ic.set_valign(Gtk.Align.CENTER)
            ust = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            no = Gtk.Label(label=ust_metin)
            no.set_name("ogrenci-no")
            no.set_xalign(0)
            no.set_ellipsize(Pango.EllipsizeMode.END)
            durum = Gtk.Label(label="")
            durum.set_name("ogrenci-durum")
            durum.set_xalign(1)
            ust.pack_start(no, True, True, 0)
            ust.pack_end(durum, False, False, 0)
            ad = Gtk.Label(label=alt_metin)
            ad.set_name("ogrenci-ad")
            ad.set_xalign(0)
            ad.set_ellipsize(Pango.EllipsizeMode.END)  # güvenlik ağı: sunucu adı sütuna göre zaten kısaltır
            ic.pack_start(ust, False, False, 0)
            ic.pack_start(ad, False, False, 0)
            dugme.add(ic)
            kimlik = oge["id"]
            dugme.connect("clicked", lambda *_: self._ogrenci_dokunuldu(kimlik))
            return {"dugme": dugme, "no": no, "durum": durum, "ad": ad, "faaliyet": oge.get("faaliyet")}

        def _yoklama_gorunum(self):
            y = self.durum.get("yoklama") if self.durum else None
            return y if isinstance(y, dict) else None

        def _ogrenci_dokunuldu(self, kimlik):
            """Dokunuş servisle AYNI saf işlevle (sonraki_durum) hemen çizilir; soket gidiş-dönüşü beklenmez.
            Servisin görünümü gelince düğmeler onunla eşitlenir."""
            kayit = self.yk_dugmeler.get(kimlik)
            if kayit is None:
                return
            yeni = sonraki_durum(self.yk_durumlar.get(kimlik, "var"), self.yk_gec_secilebilir)
            if yeni == "var":
                self.yk_durumlar.pop(kimlik, None)
            else:
                self.yk_durumlar[kimlik] = yeni
            self._ogrenci_etiketi(kayit, yeni)
            self.baglanti.gonder({"tur": "yoklama_isaret", "id": kimlik})
            yoklama = self._yoklama_gorunum()
            if yoklama is not None:  # yerel görünüm de güncel kalsın (saniye sayacı yeniden çizerse geri dönmesin)
                yoklama["yok"] = sorted(k for k, d in self.yk_durumlar.items() if d == "yok")
                yoklama["gec"] = sorted(k for k, d in self.yk_durumlar.items() if d == "gec")
                self._yoklama_alt_ciz(yoklama)

        def _yoklama_ana_dugme(self):
            yoklama = self._yoklama_gorunum() or {}
            _, tur = yoklama_ana_dugme(yoklama)
            self.baglanti.gonder({"tur": tur, "yon": 1} if tur == "yoklama_sayfa" else {"tur": tur})

        def _yoklama_izgara_kur(self, yoklama, imza):
            """Görünen sayfanın düğmeleri, sunucunun gönderdiği sırayla (okul no), soldan sağa satır satır."""
            for cocuk in self.yl_izgara.get_children():
                cocuk.destroy()
            self.yk_dugmeler = {}
            ogrenciler = yoklama.get("ogrenciler") or []
            bas, son = yoklama_sayfa_dilimi(len(ogrenciler), int(yoklama.get("sayfa") or 0))
            sutun, satir = yoklama_izgara_olcusu(len(ogrenciler), self.dikey)
            baglam = self.yl_izgara.get_style_context()
            yogunluk = yoklama_yogunluk(sutun, satir)
            for sinif in ("orta", "sik"):
                (baglam.add_class if sinif == yogunluk else baglam.remove_class)(sinif)
            for sira, oge in enumerate(ogrenciler[bas:son]):
                kayit = self._ogrenci_dugmesi(oge)
                self._ogrenci_etiketi(kayit, self.yk_durumlar.get(oge["id"], "var"))
                self.yl_izgara.attach(kayit["dugme"], sira % sutun, sira // sutun, 1, 1)
                self.yk_dugmeler[oge["id"]] = kayit
            self._izgara_doldur(self.yl_izgara, sutun, satir, son - bas)
            self.yl_izgara.show_all()  # yalnız ızgaranın içi (yığın sayfaları değil)
            self.yk_liste_imza = imza

        def _secim_dugmesi(self, metin, mesaj, sinif="", secili=False, duyarli=True, islev=None):
            boy = YOKLAMA_ONERI_BOY if "oneri" in sinif.split() else YOKLAMA_DOKUNMA_EN_AZ
            dugme = self._dugme(metin, islev or (lambda: self.baglanti.gonder(mesaj)), boy=boy, gecici=True)
            dugme.set_name("secim")
            baglam = dugme.get_style_context()
            for ad in sinif.split():
                baglam.add_class(ad)
            if secili:
                baglam.add_class("secili")
            dugme.set_sensitive(duyarli)
            etiket = dugme.get_child()
            if isinstance(etiket, Gtk.Label):
                etiket.set_justify(Gtk.Justification.CENTER)
                etiket.set_ellipsize(Pango.EllipsizeMode.END)
            return dugme

        def _duzey_sec(self, duzey):
            self.yk_duzey = duzey
            yoklama = self._yoklama_gorunum()
            if yoklama is not None:
                self._yoklama_secim_kur(yoklama)

        def _yoklama_secim_kur(self, yoklama):
            subeler = yoklama.get("subeler") or []
            dersler = yoklama.get("ders_saatleri") or []
            once = [s for s in yoklama.get("subeler_once") or [] if not subeler or s in subeler]
            adaylar = yoklama.get("ders_adaylari") or []
            simdiki, bitti = yoklama.get("simdiki_ders_no"), bool(yoklama.get("simdiki_bitti"))
            sube, ders_no, istek = yoklama.get("sube"), yoklama.get("ders_no"), bool(yoklama.get("istek"))
            # Gösterilen düzey: seçili şube değişince onun düzeyi; yoksa öne alınan ilk şubenin düzeyi.
            if sube != self.yk_duzey_sube:
                self.yk_duzey_sube = sube
                if sube:
                    self.yk_duzey = sube_duzeyi(sube)
            if self.yk_duzey is None and once:
                self.yk_duzey = sube_duzeyi(once[0])
            gosterilen, sutun, satir, duzeyler = sube_izgarasi(subeler, self.yk_duzey)
            if duzeyler and self.yk_duzey not in duzeyler:
                self.yk_duzey = duzeyler[0]
            imza = (yoklama.get("oturum"), sube, ders_no, istek, tuple(subeler), tuple(once), tuple(adaylar), simdiki, bitti,
                    yoklama.get("devre_adi"), self.yk_duzey, self.olcek, self.dikey,
                    tuple((d.get("ders_no"), d.get("secilebilir"), d.get("baslangic"), d.get("bitis")) for d in dersler))  # fmt: skip
            if imza == self.yk_secim_imza:
                return
            self._yoklama_secim_temizle()
            self.yk_secim_imza = imza

            # Üst satır: seçim tamamsa tek dokunuşla listeyi açan düğme; yanında öne alınan şubeler (yalnız ★ işareti).
            if sube and ders_no:
                metin = f"{sube_kisa(sube)} · {yoklama_ders_basligi(yoklama)}  →  Listeyi aç"
                self.yl_oneri_kutu.pack_start(self._secim_dugmesi(metin, {"tur": "yoklama_sec", "sube": sube}, "oneri",
                                                                  secili=True, duyarli=not istek), False, False, 0)  # fmt: skip
            for s in once:
                dugme = self._secim_dugmesi(f"★ {sube_kisa(s)}", {"tur": "yoklama_sec", "sube": s}, "oneri", secili=s == sube,
                                            duyarli=not istek)  # fmt: skip
                self.yl_yildizlar.pack_start(dugme, False, False, 0)
            for kap in (self.yl_oneri_kutu, self.yl_yildizlar):
                kap.show_all()
                kap.set_visible(bool(kap.get_children()))
            self.yl_once.set_visible(bool(sube and ders_no) or bool(once))

            self.yl_duzey_kutu.set_visible(bool(duzeyler))
            duzey_sutun = 1 if len(duzeyler) <= 6 else 2
            for sira, d in enumerate(duzeyler):
                dugme = self._secim_dugmesi(d, None, secili=d == self.yk_duzey, islev=lambda d=d: self._duzey_sec(d))
                self.yl_duzeyler.attach(dugme, sira % duzey_sutun, sira // duzey_sutun, 1, 1)
            self._izgara_doldur(self.yl_duzeyler, duzey_sutun, max(YOKLAMA_SUBE_SATIR_EN_AZ, -(-len(duzeyler) // duzey_sutun)),
                                len(duzeyler))  # fmt: skip
            self.yl_duzeyler.show_all()

            self.yl_sube_baslik.set_text(f"Şube · {self.yk_duzey}" if duzeyler else "Şube")
            for sira, s in enumerate(gosterilen):
                dugme = self._secim_dugmesi(s, {"tur": "yoklama_sec", "sube": s}, secili=s == sube, duyarli=not istek)
                self.yl_subeler.attach(dugme, sira % sutun, sira // sutun, 1, 1)
            self._izgara_doldur(self.yl_subeler, sutun, max(satir, -(-len(gosterilen) // sutun)), len(gosterilen))
            self.yl_subeler.show_all()

            # Ders saati sütunu: devre bilinmiyorsa (şube yok, saat yok) "Önce şubeyi seçin"; devresi bulunamayan
            # şubede saatsiz 1–12. Başlamamış ders soluk ve dokunulamaz. Hiçbir ders programa göre kapatılmaz.
            saatli = any(d.get("baslangic") for d in dersler)
            devre_belli = bool(sube) or saatli
            devre = yoklama.get("devre_adi") or ""
            self.yl_ders_baslik.set_text(f"Ders saati · {devre}" if devre and devre_belli else "Ders saati")
            d_sutun, d_satir = ders_izgarasi(len(dersler))
            for sira, d in enumerate(dersler if devre_belli else []):
                no = d.get("ders_no")
                sinif = "ders" + (" aday" if no in adaylar else " simdi" if no == simdiki else "")
                dugme = self._secim_dugmesi(ders_dugme_metni(d, simdiki, adaylar, bitti), {"tur": "yoklama_sec", "ders_no": no}, sinif,
                                            secili=no == ders_no, duyarli=bool(d.get("secilebilir")) and not istek)  # fmt: skip
                self.yl_dersler.attach(dugme, sira % d_sutun, sira // d_sutun, 1, 1)
            if devre_belli:
                self._izgara_doldur(self.yl_dersler, d_sutun, d_satir, len(dersler))
            self.yl_dersler.show_all()
            self.yl_dersler.set_visible(devre_belli)
            self.yl_ders_bos.set_visible(not devre_belli)

        def _yoklama_temizle_dokun(self):
            """[Temizle]: ilk dokunuş yalnız sorar; ikinci dokunuş (süresi içinde) bütün sayfalardaki işaretleri siler."""
            yoklama = self._yoklama_gorunum() or {}
            n = len(yoklama.get("yok") or []) + len(yoklama.get("gec") or [])
            if not n:
                return
            onay = self.yk_temizle_onay
            if onay is not None and time.monotonic() < onay[0] and onay[1] == n:
                self.yk_temizle_onay = None
                self.baglanti.gonder({"tur": "yoklama_temizle"})
            else:
                self.yk_temizle_onay = (time.monotonic() + YOKLAMA_TEMIZLE_ONAY_SN, n)
            self._yoklama_alt_ciz(yoklama)

        def _yoklama_alt_ciz(self, yoklama):
            """Alt çubuk: sayılar, sayfa gezgini, Temizle ve ana düğme (liste görünümünde)."""
            liste_yuklu = bool(yoklama.get("liste_yuklu"))
            ogrenciler = yoklama.get("ogrenciler") or []
            istek = bool(yoklama.get("istek"))
            yok, gec = len(yoklama.get("yok") or []), len(yoklama.get("gec") or [])
            sayfa_sayisi = int(yoklama.get("sayfa_sayisi") or 1)
            sayfa = int(yoklama.get("sayfa") or 0)
            dolu = liste_yuklu and bool(ogrenciler)
            self.yl_sayi.set_text(yoklama_sayi_metni(yok, gec, len(ogrenciler), bool(yoklama.get("gec_secilebilir"))) if dolu else "")
            cok_sayfa = dolu and sayfa_sayisi > 1
            for parca in (self.yl_geri, self.yl_ileri, self.yl_sayfa):
                parca.set_visible(cok_sayfa)
            self.yl_sayfa.set_text(f"Sayfa {sayfa + 1}/{sayfa_sayisi}" if cok_sayfa else "")
            self.yl_geri.set_sensitive(sayfa > 0 and not istek)
            self.yl_ileri.set_sensitive(sayfa < sayfa_sayisi - 1 and not istek)
            self.yl_temizle.set_visible(liste_yuklu)
            self.yl_temizle.set_sensitive(bool(yok or gec) and not istek)
            # Onay yalnız süresi içinde ve işaret sayısı değişmediyse geçerlidir (durum iletisi her saniye gelir).
            onay = self.yk_temizle_onay
            if onay is not None and (not liste_yuklu or time.monotonic() >= onay[0] or onay[1] != yok + gec):
                onay = self.yk_temizle_onay = None
            temizle_metni = yoklama_temizle_metni(yok + gec, onay is not None)
            if self.yl_temizle.get_label() != temizle_metni:
                self.yl_temizle.set_label(temizle_metni)
            self.yl_kaydet.set_visible(liste_yuklu)
            metin, _ = yoklama_ana_dugme(yoklama)
            if self.yl_kaydet.get_label() != metin:
                self.yl_kaydet.set_label(metin)
            self.yl_kaydet.set_sensitive(dolu and not istek)

        def _yoklama_liste_ciz(self, yoklama):
            istek = bool(yoklama.get("istek"))
            kalan = yoklama.get("kalan")
            self.yl_kalan.set_text(f"Kalan {sayac_metni(kalan)}" if kalan is not None else "")
            hata = yoklama.get("hata") or ("Süre dolmak üzere; kaydedin." if yoklama.get("uyari") else "")
            self.yl_hata.set_text(hata)
            self.yl_hata.set_visible(bool(hata))
            liste_yuklu = bool(yoklama.get("liste_yuklu"))
            ogretmen = (yoklama.get("ogretmen") or {}).get("etiket") or ""
            if liste_yuklu:
                ogrenciler = yoklama.get("ogrenciler") or []
                self.yk_gec_secilebilir = bool(yoklama.get("gec_secilebilir"))
                self.yk_durumlar = {k: "yok" for k in yoklama.get("yok") or []}
                self.yk_durumlar.update({k: "gec" for k in yoklama.get("gec") or [] if k not in self.yk_durumlar})
                # Izgara yalnız (oturum, şube, ders, sayfa, id listesi) değişince yeniden kurulur; ara durum
                # iletilerinde yalnız işaretler eşitlenir.
                imza = (yoklama.get("oturum"), yoklama.get("sube"), yoklama.get("ders_no"), int(yoklama.get("sayfa") or 0),
                        tuple((o.get("id"), o.get("faaliyet")) for o in ogrenciler), self.olcek, self.dikey)  # fmt: skip
                if imza != self.yk_liste_imza:
                    self._yoklama_izgara_kur(yoklama, imza)
                else:
                    for kimlik, kayit in self.yk_dugmeler.items():
                        self._ogrenci_etiketi(kayit, self.yk_durumlar.get(kimlik, "var"))
                self._yoklama_secim_temizle()
                self.yl_sube.set_text(yoklama.get("sube") or "")
                self.yl_ders.set_label(yoklama_ders_basligi(yoklama) + "  ▾")
                self.yl_ust.set_text(ogretmen)
                self.yl_bilgi.set_text(yoklama_liste_bilgisi(yoklama))
            else:
                self._yoklama_liste_temizle()
                self._yoklama_secim_kur(yoklama)
                self.yl_ust.set_text(" · ".join(p for p in ("Yoklama", ogretmen, yoklama.get("tarih_yazi") or "") if p))
                self.yl_bilgi.set_text(yoklama_secim_bilgisi(yoklama))
            self._yoklama_alt_ciz(yoklama)
            self.yl_bilgi.set_visible(bool(self.yl_bilgi.get_text()))
            self.yl_izgara.set_visible(liste_yuklu)
            self.yl_secim.set_visible(not liste_yuklu)
            for parca in (self.yl_ust_sol, self.yl_sube, self.yl_ders, self.yl_degistir):
                parca.set_visible(liste_yuklu)
            self.yl_ders.set_sensitive(not istek)
            self.yl_degistir.set_sensitive(not istek)

        def _yoklama_ciz(self, yoklama):
            asama = yoklama.get("asama")
            if yoklama.get("oturum") != self.yk_oturum:
                self._yoklama_temizle()
                self.yk_oturum = yoklama.get("oturum")
            if asama in ("yukleniyor", "ileti"):
                self._yoklama_liste_temizle()
                self.yi_metin.set_text(yoklama.get("ileti") or "Yoklama açılıyor…")
                self.yi_kapat.set_label("Kapat" if asama == "ileti" else "Vazgeç")
                self.yigin.set_visible_child_name("yoklama-ileti")
            elif asama == "pin":
                self._yoklama_liste_temizle()
                bilgi = " · ".join(p for p in (yoklama.get("tarih_yazi"), yoklama.get("ders_metni")) if p)
                self.yp_bilgi.set_text(bilgi or "Ders yoklaması")
                self.yp_sube.set_text(f"Şube: {yoklama['sube']}" if yoklama.get("sube") else "Şube ve ders saati PIN'den sonra seçilir.")
                hata = yoklama_pin_hatasi(yoklama)
                self.yp_hata.set_text(hata)
                self.yp_hata.set_visible(bool(hata))
                self.yp_tuslar.set_sensitive(not yoklama.get("istek") and not int(yoklama.get("bekleme") or 0))
                # USB anahtar kipi (0.11.0): öğretmen kodu adımı yok, yalnız 6 haneli PIN.
                usb_kip = yoklama.get("pin_kipi") == "usb"
                if usb_kip != self.yk_usb:
                    self.yk_usb, self.yk_pin = usb_kip, ""
                    self.yk_adim = "pin" if usb_kip else "kod"
                # Başlık kısa kalır (52 px yazı dar sütunda iki satıra bölünmesin); sahip bilgi satırının başında.
                sahip = yoklama.get("usb_etiket") or ""
                self.yp_baslik.set_text("Yoklama · USB anahtar" if usb_kip else "Ders yoklaması")
                if usb_kip and sahip:
                    self.yp_bilgi.set_text(" · ".join(p for p in (sahip, bilgi) if p))
                self.yp_kodpin.set_visible(usb_kip)
                self.yp_kodpin.set_sensitive(not yoklama.get("istek"))
                self._yoklama_pin_yaz()
                self.yigin.set_visible_child_name("yoklama-pin")
            elif asama == "liste":
                self._yoklama_liste_ciz(yoklama)
                self.yigin.set_visible_child_name("yoklama-liste")
            else:  # onay | kaydediliyor
                yok, gec = set(yoklama.get("yok") or []), set(yoklama.get("gec") or [])
                ogrenciler = yoklama.get("ogrenciler") or []
                baslik, liste = yoklama_onay_metni(
                    [o["etiket"] for o in ogrenciler if o.get("id") in yok],
                    [o["etiket"] for o in ogrenciler if o.get("id") in gec and o.get("id") not in yok],
                    len(ogrenciler), int(yoklama.get("sayfa_sayisi") or 1), bool(yoklama.get("gec_secilebilir")),
                )  # fmt: skip
                self.yo_ust.set_text(yoklama_ust_metni(yoklama))
                self.yo_baslik.set_text(baslik)
                self.yo_liste.set_text(liste)
                self.yo_liste.set_visible(bool(liste))
                baglam = self.yo_liste.get_style_context()
                (baglam.add_class if len(yok) + len(gec) > 10 else baglam.remove_class)("uzun")
                kaydediliyor = asama == "kaydediliyor"
                hata = "Kaydediliyor…" if kaydediliyor else yoklama.get("hata") or ""
                self.yo_hata.set_text(hata)
                self.yo_hata.set_visible(bool(hata))
                self.yo_geri.set_sensitive(not kaydediliyor)
                self.yo_onayla.set_sensitive(not kaydediliyor)
                self.yigin.set_visible_child_name("yoklama-onay")

        def _sinav_alt_ciz(self):
            durum = self.durum or {}
            cevrimdisi = bool(durum.get("cevrimdisi")) or not durum.get("kayitli", True)
            for saat, bilgi, dugme in self.sinav_altlari:
                saat.set_text(time.strftime("%H:%M"))
                bilgi.set_visible(cevrimdisi)
                dugme.set_visible(cevrimdisi)

        def _sinav_sayaclari(self, sinav):
            if sinav.get("evre") == "giris":
                self.sg_bilgi.set_text(baslama_metni(sinav.get("baslangic_saat", ""), sinav.get("kalan_baslama", 0)))
            else:
                kalan = int(sinav.get("kalan_bitis", 0))
                self.ss_sayac.set_text(sayac_metni(kalan))
                baglam = self.ss_sayac.get_style_context()
                if kalan <= SINAV_SON_DAKIKALAR_SN:
                    baglam.add_class("son")
                else:
                    baglam.remove_class("son")
            self._sinav_alt_ciz()

        def _sinav_ciz(self, sinav):
            if sinav.get("evre") == "giris":
                self.sg_ad.set_text(sinav.get("sinav_adi") or "Sınav")
                self.sg_salon.set_text(sinav.get("salon_adi") or "")
                liste = sinav.get("liste") or []
                self._liste_kur(liste)
                fazla = int(sinav.get("liste_fazla") or 0)
                self.sg_fazla.set_text(f"ve {fazla} kişi daha — salon listesine bakın" if fazla else "")
                self.sg_fazla.set_visible(bool(fazla))
                self.yigin.set_visible_child_name("sinav-giris")
            else:
                self._liste_kur([])  # sınav başladı: liste ekrandan silinir
                self.ss_ad.set_text(sinav.get("sinav_adi") or "Sınav")
                self.ss_salon.set_text(sinav.get("salon_adi") or "")
                self.ss_bitis.set_text(bitis_metni(sinav))
                kurallar = kurallar_metni(sinav.get("kurallar") or "")
                self.ss_kurallar.set_text(kurallar)
                self.ss_kurallar.set_visible(bool(kurallar))
                durum_metni = sinav.get("bildirim") or ("Yoklama alındı" if sinav.get("yoklama_alindi") else "")
                self.ss_durum.set_text(durum_metni)
                self.ss_durum.set_visible(bool(durum_metni))
                self.yigin.set_visible_child_name("sinav")
            self._sinav_sayaclari(sinav)
            self._goster(kilit=True)

        def _gozetmen_ciz(self, sinav, gozetmen):
            durum = gozetmen.get("durum")
            salon = sinav.get("salon_adi") or ""
            if durum in ("yoklama", "kaydediliyor"):
                self.gozetmen_kod_acik = False
                if self.izgara_oturum != gozetmen.get("oturum"):
                    self._izgara_kur(gozetmen)
                kaydediliyor = durum == "kaydediliyor"
                self.gy_hata.set_text("Kaydediliyor…" if kaydediliyor else gozetmen.get("hata") or "")
                self.gy_kaydet.set_sensitive(not kaydediliyor)
                self.gy_vazgec.set_sensitive(not kaydediliyor)
                self.gy_izgara.set_sensitive(not kaydediliyor)
                self.yigin.set_visible_child_name("gozetmen-yoklama")
            elif durum == "menu":
                self.gozetmen_kod_acik = False
                self._izgara_temizle()
                engel = yoklama_engeli(gozetmen)
                self.gm_salon.set_text(salon)
                self.gm_yoklama.set_sensitive(not engel)
                self.gm_neden.set_text(engel)
                self.gm_neden.set_visible(bool(engel))
                self.gm_hata.set_text(gozetmen.get("hata") or "")
                self.gm_hata.set_visible(bool(gozetmen.get("hata")))
                self.yigin.set_visible_child_name("gozetmen-menu")
            else:
                self._izgara_temizle()
                dogrulaniyor = durum == "dogrulaniyor"
                bekleme = int(gozetmen.get("bekleme") or 0)
                self.gk_salon.set_text(salon)
                hata = gozetmen_kod_hatasi(gozetmen)
                self.gk_hata.set_text(hata)
                self.gk_hata.set_visible(bool(hata))
                self.gk_tuslar.set_sensitive(not dogrulaniyor and not bekleme)
                self.yigin.set_visible_child_name("gozetmen-kod")
            self._goster(kilit=True)

        def _mesaj(self, mesaj):
            if mesaj.get("tur") == "yeniden_baslat":
                # Güncellemeden sonra (servis yeni sürümde): yeni süreç bunu ortamdan okur ve günlüğe yazar.
                self.gunluk.yaz("yeniden_baslat_istendi", gorunur=self.gorunur,
                                menu=bool(self.yuzer is not None and self.yuzer.menu_acik))  # fmt: skip
                self._video_durdur()
                os.environ[ekran_gunlugu.YENIDEN_ORTAM] = "1"
                os.execv(sys.executable, [sys.executable, "-m", "tahta_ajan", "ekran"])
            if mesaj.get("tur") == "pencereleri_kapat":
                # Oturum temizliği (K7): pencere kapatma ayrı süreçte çalışır; sonuç yalnız sayılardır.
                kuru = bool(mesaj.get("kuru"))
                hedef_uid = mesaj.get("uid")

                def _kapat():
                    # İkinci güvence: istek başka oturumun kullanıcısı içinse hiçbir pencereye dokunulmaz.
                    if not isinstance(hedef_uid, int) or not hasattr(os, "getuid") or os.getuid() != hedef_uid:
                        sonuc = {"hata": "başka oturumun ekran yardımcısı"}
                    else:
                        sonuc = sistem.pencereleri_kapat(os.getpid(), kuru)
                    self.baglanti.gonder(dict(sonuc, tur="pencere_sonucu"))

                threading.Thread(target=_kapat, daemon=True).start()
            if mesaj.get("tur") == "dugme_sonuc" and self.yuzer is not None:
                self.yuzer.sonuc(mesaj)
            if mesaj.get("tur") == "gorsel":
                self._gorsel_geldi(mesaj)
                if self.durum and self.gorunur:
                    self._ciz()
            if mesaj.get("tur") == "marka":
                self._marka(mesaj)
                if self.durum:
                    self._ciz()
            if mesaj.get("tur") == "durum":
                if self.kopma_zamani is not None or self.durum is None:
                    self.gunluk.yaz("servis_baglandi", surum=mesaj.get("surum"))
                self.kopma_zamani = None
                self.durum = mesaj
                self._renkleri_uygula(mesaj.get("tema"))
                self._ciz()
            return False

        def _marka(self, mesaj):
            """Servisten gelen logoyu yükler. Her hata yutulur: ekran logosuz ama çalışır."""
            self.logo_pixbuf, self.logo_sha = None, None
            metin, sha = mesaj.get("logo"), mesaj.get("sha256")
            if not (isinstance(metin, str) and isinstance(sha, str)) or len(metin) > LOGO_METIN_SINIRI:
                return
            try:
                veri = base64.b64decode(metin, validate=True)
                if not ayar.logo_gecerli(veri):
                    return
                yukleyici = GdkPixbuf.PixbufLoader()
                yukleyici.write(veri)
                yukleyici.close()
                resim = yukleyici.get_pixbuf()
                if not logo_olcusu(resim.get_width(), resim.get_height())[0]:
                    return
                # Özgün çözünürlük saklanır; bant için ekran ölçeğine göre _logo_resmi() küçültür.
                self.logo_pixbuf, self.logo_olcekli = resim, None
                self.logo_sha = sha
            except Exception as hata:
                print(f"Logo yüklenemedi: {hata}", file=sys.stderr)
                self.logo_pixbuf, self.logo_sha = None, None

        def _renkleri_uygula(self, tema):
            palet = ayar.palet_dogrula(tema) or dict(ayar.VARSAYILAN_PALET)
            if palet != self.palet:
                self.palet = palet
                # Aynı sağlayıcıya yeniden yüklemek önceki renk kurallarının yerine geçer.
                self.renk_saglayici.load_from_data(renk_stili(palet).encode("ascii"))

        def _bantlari_ciz(self, durum):
            okul = durum.get("okul_adi") or "Tahta Kontrol"
            sag = " · ".join(p for p in (durum.get("tahta_adi"), durum.get("derslik")) if p)
            sha = durum.get("logo_sha256")
            logo_var = bool(sha) and sha == self.logo_sha and self.logo_pixbuf is not None
            resim = self._logo_resmi() if logo_var else None
            for logo_kutu, logo_resmi, okul_etiketi, sag_etiketi in self.bantlar:
                okul_etiketi.set_text(okul)
                sag_etiketi.set_text(sag)
                if resim is not None and logo_resmi.get_pixbuf() is not resim:
                    logo_resmi.set_from_pixbuf(resim)
                logo_kutu.set_visible(resim is not None)

        def _logo_resmi(self):
            """Bant logosu ekran ölçeğinde (1920x1080'de 96 px boy); ölçek değişene dek önbellekte."""
            if self.logo_olcekli and self.logo_olcekli[0] == self.olcek:
                return self.logo_olcekli[1]
            try:
                en, boy = logo_olcusu(self.logo_pixbuf.get_width(), self.logo_pixbuf.get_height(), self.olcek)
                resim = self.logo_pixbuf.scale_simple(en, boy, GdkPixbuf.InterpType.BILINEAR)
            except Exception as hata:
                print(f"Logo ölçeklenemedi: {hata}", file=sys.stderr)
                return None
            self.logo_olcekli = (self.olcek, resim)
            return resim

        def _koptu(self):
            if self.kopma_zamani is None:
                self.kopma_zamani = time.time()
                self.gunluk.yaz("servis_koptu")
            return False

        def _saniye(self):
            simdi = time.localtime()
            self.saat.set_text(time.strftime("%H:%M", simdi))
            self.tarih.set_text(f"{simdi.tm_mday} {AYLAR[simdi.tm_mon - 1]} {simdi.tm_year} {GUNLER[simdi.tm_wday]}")
            if self.tus_acik and time.monotonic() - self.tus_dokunma > KILIT_TUS_BOS_SN:
                self._tus_kapat()
            if self.gorunur and self.durum:
                self._gorselleri_ilerlet()
            if self.durum and self.durum.get("kilitli"):
                # Şimdiki/sıradaki ders ve "N dk kaldı" dakikada bir değişir: her saniye değil, yalnız (düzeltilmiş)
                # dakika değişince ya da elle sayfa seçiminin süresi dolunca yeniden çizilir.
                elle = time.monotonic() < self.kilit_program_elle_bitis
                if self._kilit_program_anahtari(elle) != self.kilit_program_cizim:
                    self._kilit_program_ciz()
                # Elle seçilen duyurunun süresi dolunca en yenisine dönülür (bir kez).
                if self.duran_elle_bitis and time.monotonic() >= self.duran_elle_bitis:
                    self.duran_elle_bitis = 0.0
                    self._duran_ciz()
                    self._kilit_program_ciz()
            # Servis 10 saniyedir yoksa pencere kapanır (kilit rehin tutmaz); masaüstündeyken de eski durum
            # silinir ki yüzer düğme gizlensin (servis yokken "Kilitle" sessizce hiçbir şey yapmasın).
            if self.kopma_zamani and time.time() - self.kopma_zamani > 10 and (self.gorunur or self.durum is not None):
                self.durum = None
                self._ciz()
            if self.durum and self.durum.get("kapatma"):
                self.durum["kapatma"]["kalan"] = max(0, self.durum["kapatma"]["kalan"] - 1)
                self.kapatma_sayac.set_text(str(self.durum["kapatma"]["kalan"]))
            elif self.durum and isinstance(self.durum.get("temizlik"), dict):
                self.durum["temizlik"]["kalan"] = max(0, int(self.durum["temizlik"].get("kalan") or 0) - 1)
                self.kapatma_sayac.set_text(str(self.durum["temizlik"]["kalan"]))
            if self.durum and self.durum.get("acil"):
                self.durum["acil"]["kalan"] -= 1
                if self.durum["acil"]["kalan"] <= 0:
                    self.durum["acil"] = None  # bir alt önceliğe düşer
                    self._ciz()
                else:
                    self._acil_alt_yaz()
            if self.durum and int(self.durum.get("bekleme") or 0) > 1:
                # Hatalı kod beklemesi yerelde azalır; 1'de durur, bittiğini servis bildirir (0.28.1).
                self.durum["bekleme"] = int(self.durum["bekleme"]) - 1
                if self.bilgi.get_text().startswith(KOD_BEKLEME_ON):  # çevrimdışı iletisinin üstüne yazılmaz
                    self.bilgi.set_text(kod_bekleme_metni(self.durum["bekleme"]))
            deneme = self.durum.get("deneme") if self.durum else None
            if isinstance(deneme, dict) and not deneme.get("doldu"):
                # Kaynak her "durum" iletisinde servisten gelen kalan süredir; arada yerelde azalır.
                deneme["kalan"] = max(0, int(deneme.get("kalan") or 0) - 1)
                if deneme["kalan"] <= 0:
                    deneme["doldu"] = True
                if self.yigin.get_visible_child_name() == "sayac":
                    self._ciz()
            if self.sayac_kod_acik and time.monotonic() - self.sayac_dokunma > KILIT_TUS_BOS_SN:
                self._sayac_kod_kapat()
            if self.durum and self.durum.get("duyuru"):
                self.durum["duyuru"]["kalan"] -= 1
                if self.durum["duyuru"]["kalan"] <= 0:
                    self.durum["duyuru"] = None
                    self._ciz()
            sinav = self.durum.get("sinav") if self.durum else None
            if sinav:
                # Sayaç saniyede bir azalır; kaynak her "durum" iletisinde servisten gelen kalan süredir.
                sinav["kalan_bitis"] = int(sinav.get("kalan_bitis", 0)) - 1
                sinav["kalan_baslama"] = max(0, int(sinav.get("kalan_baslama", 0)) - 1)
                if sinav["kalan_bitis"] <= 0:
                    self.durum["sinav"] = None  # servisten bağımsız: süre bitince ekran kalkar
                    self._ciz()
                elif sinav.get("evre") == "giris" and sinav["kalan_baslama"] <= 0:
                    sinav["evre"], sinav["liste"] = "suruyor", []  # başlangıç: liste kalkar, sayaç gelir
                    self._ciz()
                else:
                    self._sinav_sayaclari(sinav)
                    # Gözetmen kodu beklemesi de yerelde azalır; bitince tuş takımı açılır.
                    gozetmen = sinav.get("gozetmen") or {}
                    if int(gozetmen.get("bekleme") or 0) > 0:
                        gozetmen["bekleme"] = int(gozetmen["bekleme"]) - 1
                        if self.gozetmen_kod_acik and gozetmen["bekleme"] % 60 in (0, 59):
                            self._ciz()
            yoklama = self.durum.get("yoklama") if self.durum and isinstance(self.durum.get("yoklama"), dict) else None
            if yoklama:
                # Kalan süre ve PIN beklemesi yerelde azalır; kaynak her durum iletisinde servisten gelir.
                if yoklama.get("kalan") is not None:
                    yoklama["kalan"] = max(0, int(yoklama["kalan"]) - 1)
                    self.yl_kalan.set_text(f"Kalan {sayac_metni(yoklama['kalan'])}")
                    if yoklama["kalan"] <= 60 and not yoklama.get("uyari"):
                        yoklama["uyari"] = True
                        self._ciz()
                if int(yoklama.get("bekleme") or 0) > 0:
                    yoklama["bekleme"] = int(yoklama["bekleme"]) - 1
                    self._ciz()
            if getattr(self, "usb_bildirim", None) is not None:
                self.usb_bildirim.saniye()
            if self.gozetmen_kod_acik and time.time() - self.gozetmen_dokunma > GOZETMEN_KOD_ZAMAN_ASIMI_SN:
                self._gozetmen_vazgec()
            if self.gorunur:
                # Pencere başka monitöre geçtiyse ölçü o monitörün boyutuna uyarlanır.
                self._ekran_denetle()
                self.pencere.present()
                self._tam_ekran()
                # Pencere ekrana yerleşmeden yapılan ilk deneme "not-viewable" ile
                # düşer; kilit sürdükçe klavye kilidi alınana kadar yeniden denenir.
                if self.kilit_modu and self.klavye_kilidi != "alındı":
                    self._klavye_kilitle()
                if self.kilit_modu:
                    self.ekran_klavyesi.gizle()  # kilit sürerken yeniden açılırsa en çok 1 sn görünür
            return True

        def _ciz(self):
            self._sayfayi_ciz()
            self._video_sayfa_denetle()
            # Yüzer düğme yalnız tam ekran sayfa yokken (ana pencere gizliyken) görünür.
            if self.yuzer is not None:
                self.yuzer.guncelle(self.durum, self.gorunur)
            if self.usb_bildirim is not None:
                self.usb_bildirim.guncelle(self.durum, self.gorunur)
            if getattr(self, "faaliyet_bildirim", None) is not None:
                self.faaliyet_bildirim.guncelle(self.durum, self.gorunur)
            if getattr(self, "video_bildirim", None) is not None:
                self.video_bildirim.guncelle(self.durum, self.gorunur)

        def _sayfayi_ciz(self):
            durum = self.durum or {}
            duyuru = durum.get("duyuru")
            if duyuru and isinstance(duyuru.get("video"), dict) and duyuru["video"].get("uid") not in (None, _uid()):
                duyuru = None  # video yalnız ekrandaki oturumda oynar (arka plandaki oturumdan ikinci ses gelmesin)
            kapatma = durum.get("kapatma")
            # Eski servis "temizlik" alanını göndermez: uyarı yok sayılır.
            temizlik = durum.get("temizlik") if isinstance(durum.get("temizlik"), dict) else None
            acil = durum.get("acil")
            # 0.23.0: güncelleme bitince uygulanacak kapatma. Eski servis alanı göndermez.
            guncelleme = durum.get("guncelleme_bekliyor") if isinstance(durum.get("guncelleme_bekliyor"), dict) else None
            # Eski servis "sinav" alanını göndermez: sınav yok sayılır (eski davranış sürer).
            sinav = durum.get("sinav") if isinstance(durum.get("sinav"), dict) else None
            gozetmen = (sinav or {}).get("gozetmen") or {}
            if sinav and duyuru and duyuru.get("video"):
                duyuru = None  # sınav başlarsa video sınavın önünde kalmaz
            if not sinav:
                self.gozetmen_kod_acik = False
                self._izgara_temizle()
                self._liste_kur([])
            gozetmen_sayfasi = bool(sinav) and (bool(gozetmen.get("durum")) or self.gozetmen_kod_acik)
            if not gozetmen_sayfasi and self.izgara_oturum is not None:
                self._izgara_temizle()
            # Ders yoklaması (A5). Eski servis "yoklama" alanını göndermez: yoklama yok sayılır.
            yoklama = durum.get("yoklama") if isinstance(durum.get("yoklama"), dict) else None
            if not yoklama and self.yk_oturum is not None:
                self._yoklama_temizle()
            # USB anahtar (0.11.0). Eski servis "usb" alanını göndermez: düğme ve satır gizli kalır.
            usb = durum.get("usb") if isinstance(durum.get("usb"), dict) else None
            usb_pin = usb.get("pin") if usb and isinstance(usb.get("pin"), dict) else None
            if usb_pin is None:
                self.usb_girilen = ""
            # Telefon kodu (0.31.0). Eski servis "telefon" alanını göndermez.
            telefon = durum.get("telefon") if isinstance(durum.get("telefon"), dict) else None
            telefon_pin = telefon.get("pin") if telefon and isinstance(telefon.get("pin"), dict) else None
            if telefon_pin is None:
                self.tk_kod, self.tk_pin = "", ""
            # Sayaç (0.26.0). Eski servis "deneme" alanını göndermez.
            sayac_g = sayac_gorunumu(durum.get("deneme"))
            if sayac_g is None and self.sayac_kod_acik:
                self._sayac_kod_kapat()
            self._bantlari_ciz(durum)
            # Öncelik (ortak sözlük §5.5; K7 temizlik uyarısı kapatmanın hemen altında): acil > kapatma > temizlik > güncelleme bekleyişi (0.23.0, kilitsizken ya da yoklama açıkken) > gozetmen-* > yoklama-* > usb-pin, telefon-pin (0.31.0) > sayaç (0.26.0, sınav yokken) > duyuru > sinav-giris/sinav > kilit > gizli.
            if acil:
                tatbikat = acil.get("tur") == "tatbikat"
                self.acil_bant.set_text(ACIL_BANT["tatbikat" if tatbikat else "acil"])
                baslik = acil_basligi(acil.get("baslik"), tatbikat)
                self.acil_baslik.set_text(baslik)
                self.acil_baslik.set_visible(bool(baslik))
                metin = acil.get("metin") or ""
                self.acil_metin.set_text(metin)
                metin_baglam = self.acil_metin.get_style_context()
                for sinif in ("uzun", "cok-uzun"):
                    metin_baglam.remove_class(sinif)
                if acil_metin_sinifi(metin):
                    metin_baglam.add_class(acil_metin_sinifi(metin))
                self._acil_alt_yaz()
                self.acil_kapat.set_visible(bool(acil.get("kapatilabilir")))
                self._pencere_sinifi("tatbikat" if tatbikat else "acil")
                self.yigin.set_visible_child_name("acil")
                # Kilitli tahtada klavye kilidi sürer: acil ekranı kilidi atlatma yolu olmasın.
                self._goster(kilit=bool(durum.get("kilitli")))
                return
            self._pencere_sinifi(None)
            self.kapatma_sayac.set_visible(not (guncelleme and not kapatma and not temizlik))
            if kapatma:
                self.kapatma_kipi = "kapatma"
                self.kapatma_baslik.set_text("Bu tahta kapatılacak")
                self.kapatma_sayac.set_text(str(kapatma.get("kalan", 0)))
                self.kapatma_neden.set_text(
                    (kapatma.get("neden") or "Otomatik kapatma")
                    + "\nTahtayı kullanıyorsanız Vazgeç düğmesine dokunun; yoksa süre sonunda kapanır."
                )
                self.yigin.set_visible_child_name("kapatma")
                self._goster(kilit=False)
            elif temizlik:
                # Oturum temizliği uyarısı (K7): kapatma uyarısıyla aynı sayfa ve dil.
                self.kapatma_kipi = "temizlik"
                self.kapatma_baslik.set_text("Açık pencereler kapatılacak")
                self.kapatma_sayac.set_text(str(temizlik.get("kalan", 0)))
                self.kapatma_neden.set_text(TEMIZLIK_UYARI_METNI)
                self.yigin.set_visible_child_name("kapatma")
                self._goster(kilit=False)
            elif guncelleme and (not durum.get("kilitli") or yoklama):
                # 0.23.0 (kural 40): kapatma/yeniden başlatma ETAP güncellemesi bitene dek bekletiliyor. Aynı sayfa;
                # Vazgeç `kapatma_iptal` gönderir (servis bekleyen kapatmayı düşürür, güncellemeye dokunmaz).
                # Kapatma uyarısıyla aynı kural: yoklama açıkken kilitli tahta da kullanılıyordur (Vazgeç görünsün);
                # kilitliyse klavye kilidi sürer (sayfa kilidi atlatma yolu olmasın).
                self.kapatma_kipi = "guncelleme"
                self.kapatma_baslik.set_text("Güncelleme kuruluyor")
                self.kapatma_neden.set_text(
                    GUNCELLEME_BEKLEME_METNI.get(guncelleme.get("eylem"), GUNCELLEME_BEKLEME_METNI["kapat"])
                    + GUNCELLEME_BEKLEME_EK
                )
                self.yigin.set_visible_child_name("kapatma")
                self._goster(kilit=bool(durum.get("kilitli")))
            elif gozetmen_sayfasi:
                self._gozetmen_ciz(sinav, gozetmen)
            elif yoklama:
                # Öğretmenin başlattığı kısa etkileşim: duyuru serviste bekler, yoklama kapanınca görünür.
                # Klavye kilidi yalnız tahta kilitliyse (yoklama kilidi açmaz).
                self._yoklama_ciz(yoklama)
                self._goster(kilit=bool(durum.get("kilitli")))
            elif usb_pin is not None and durum.get("kilitli"):
                # USB anahtarla kilit açma PIN'i (0.11.0): yoklama-* ile aynı basamak; tahta kilitli kalır.
                self.up_sahip.set_text(usb_anahtar.sahip_metni(usb))
                hata = yoklama_pin_hatasi(usb_pin)
                self.up_hata.set_text(hata)
                self.up_hata.set_visible(bool(hata))
                self.up_tuslar.set_sensitive(not usb_pin.get("istek") and not int(usb_pin.get("bekleme") or 0))
                self.up_kod.set_text("●" * len(self.usb_girilen) + "○" * (YOKLAMA_PIN_HANE - len(self.usb_girilen)))
                self.yigin.set_visible_child_name("usb-pin")
                self._goster(kilit=True)
            elif telefon_pin is not None and durum.get("kilitli"):
                hata = yoklama_pin_hatasi(telefon_pin)
                self.tp_hata.set_text(hata)
                self.tp_hata.set_visible(bool(hata))
                self.tp_tuslar.set_sensitive(not telefon_pin.get("istek") and not int(telefon_pin.get("bekleme") or 0))
                self._telefon_yaz()
                self.yigin.set_visible_child_name("telefon-pin")
                self._goster(kilit=True)
            elif sayac_g is not None and not sinav:
                # Deneme/süre sayacı kilidi değiştirmez: kilitliyse klavye kilidi sürer.
                self._sayac_ciz(sayac_g)
                self.yigin.set_visible_child_name("sayac")
                self._goster(kilit=bool(durum.get("kilitli")))
            elif duyuru and isinstance(duyuru.get("video"), dict):
                self._video_ciz(duyuru)
            elif duyuru:
                self.duyuru_baslik.set_text(duyuru.get("baslik") or "DUYURU")
                self._duyuru_metni_yaz(duyuru.get("metin") or "", duyuru.get("bicim") is True)
                self.duyuru_kapat.set_visible(bool(duyuru.get("kapatilabilir")))
                self._duyuru_gorseli_ciz()
                self.yigin.set_visible_child_name("duyuru")
                # Sınav sürerken üstte görünen duyuru da klavyeyi bağlar (alttaki sınav ekranı aşılmasın).
                self._goster(kilit=bool(sinav))
            elif sinav:
                self._sinav_ciz(sinav)
            elif durum.get("kilitli"):
                kod_var = bool(durum.get("kod_var"))
                bekleme = int(durum.get("bekleme") or 0)
                cevrimdisi = bool(durum.get("cevrimdisi")) or not durum.get("kayitli", True)
                if cevrimdisi:
                    self.bilgi.set_text("Sunucuya ulaşılamıyor. Kilidi yandaki düğmeyle açabilirsiniz.")
                elif bekleme:
                    self.bilgi.set_text(kod_bekleme_metni(bekleme))
                elif kod_var:
                    self.bilgi.set_text("Açmak için Kilidi aç'a dokunup kilit kodunu girin.")
                elif durum.get("kilit_kaynak") == "program":
                    self.bilgi.set_text("Okul idaresi de açabilir.")
                elif telefon and telefon.get("kilit_ac"):
                    self.bilgi.set_text("Kilidi telefon koduyla açabilirsiniz.")
                elif usb and usb.get("kilit_ac"):
                    self.bilgi.set_text("Kilidi USB anahtarla açabilirsiniz.")
                else:
                    self.bilgi.set_text("Kilit okul idaresince açılır.")
                program = program_bilgisi(durum)
                # Uzun neden ("Bu saatte bu derslikte ders yok") saatin ortasından bölünmesin: iki satır.
                self.program_bilgi.set_text(program.replace(" · ", "\n", 1) if len(program) > 40 else program)
                self.program_bilgi.set_visible(bool(program))
                self._duran_ciz()  # önce: program kutusu duyuru kipine göre gizlenir
                self._kilit_program_ciz()
                self._gun_sayaclari_ciz()
                kod_acilir = kod_var and not bekleme and not cevrimdisi
                self.kilit_ac_dugmesi.set_visible(kod_acilir)
                if self.tus_acik and not kod_acilir:
                    self._tus_kapat()
                self.cevrimdisi_dugmesi.set_visible(cevrimdisi)
                usb_metin = (usb or {}).get("metin") or ""
                self.kilit_usb_bilgi.set_text(usb_metin)
                self.kilit_usb_bilgi.set_visible(bool(usb_metin))
                usb_ac = bool(usb and usb.get("kilit_ac")) and not cevrimdisi
                self.kilit_usb_dugmesi.set_visible(usb_ac)
                telefon_ac = bool(telefon and telefon.get("kilit_ac")) and not cevrimdisi
                self.kilit_telefon_dugmesi.set_visible(telefon_ac)
                # İkisi birlikteyken kısa ad: uzun adlarla soldaki durum yazısı kırılıp sayfayı taşırıyordu (ölçüm 28.12.2026).
                for dugme, uzun, kisa in ((self.kilit_usb_dugmesi, "USB anahtarla aç", "USB ile aç"),
                                          (self.kilit_telefon_dugmesi, "Telefon koduyla aç", "Telefonla aç")):  # fmt: skip
                    ad = kisa if usb_ac and telefon_ac else uzun
                    if dugme.get_label() != ad:
                        dugme.set_label(ad)
                self.kilit_yoklama.set_visible(bool(durum.get("yoklama_etkin")) and not cevrimdisi)
                self.yigin.set_visible_child_name("kilit")
                self._goster(kilit=True)
            else:
                self._gizle()

        def _goster(self, kilit: bool):
            # Tam ekran görünmeden önce yüzer düğme ve menü gizlenir.
            if self.yuzer is not None:
                self.yuzer.gizle()
            ilk = not self.gorunur
            self.gorunur = True
            self._ekran_denetle()
            self._tam_ekran()  # show()'dan önce: pencere ölçeğin hesaplandığı monitörde açılır
            self.pencere.show()
            self.pencere.present()
            self.kilit_modu = kilit
            if kilit:
                self._klavye_kilitle()
                self.ekran_klavyesi.gizle()
            else:
                self._klavye_birak()
                self.ekran_klavyesi.birak()
            if ilk:
                self.gunluk.yaz("tam_ekran_acildi", kilit=kilit, sayfa=self.yigin.get_visible_child_name())
                self._durum_bildir()

        def _durum_bildir(self):
            genislik, yukseklik = self._geometri()
            self.baglanti.gonder(
                {
                    "tur": "ekran_durumu",
                    "genislik": genislik,
                    "yukseklik": yukseklik,
                    "klavye_kilidi": self.klavye_kilidi,
                }
            )

        def _gizle(self):
            if self.gorunur:
                self.gunluk.yaz("tam_ekran_kapandi")
                self._klavye_birak()
                self.ekran_klavyesi.birak()
                self.pencere.hide()
            self.gorunur = False
            self.kilit_modu = False
            self._tus_kapat()
            self._gorsel_kucult()
            self._video_sayfa_denetle()
            self.gorsel_bellek.clear()  # ekranda tam ekran sayfa yokken görsel bellekte durmaz
            self.gozetmen_kod_acik = False
            self.gozetmen_girilen = ""
            self.gk_kod.set_text("")
            self._izgara_temizle()
            self._liste_kur([])
            self._yoklama_temizle()

        def _klavye_kilitle(self):
            """Klavye ve fareyi bu pencereye bağlar (X11'de Alt+Tab'ı keser)."""
            onceki = self.klavye_kilidi
            try:
                koltuk = Gdk.Display.get_default().get_default_seat()
                pencere = self.pencere.get_window()
                if pencere is None:
                    return
                if not pencere.is_viewable():
                    self.klavye_kilidi = "bekliyor (pencere henüz görünür değil)"
                    return
                sonuc = koltuk.grab(pencere, Gdk.SeatCapabilities.ALL, True, None, None, None)
                self.klavye_kilidi = "alındı" if sonuc == Gdk.GrabStatus.SUCCESS else f"alınamadı ({sonuc.value_nick})"
            except Exception as hata:
                self.klavye_kilidi = f"hata: {hata}"
            if self.klavye_kilidi != onceki:
                self._durum_bildir()

        def _klavye_birak(self):
            try:
                Gdk.Display.get_default().get_default_seat().ungrab()
            except Exception:
                pass

    class GorselAlani:
        """Kendisine ayrılan yeri dolduran görsel (0.29.0): oranı bozulmadan sığdırılır, kırpılmaz.

        Yer, kaydırma kabının payından gelir: kap içeriğine göre boyutlanmadığı için görselin ölçüsü ne olursa olsun
        çevresindeki yerleşim oynamaz ve sayfa ekrandan taşmaz. Sağ altta "2 / 5" yazısı görselin üstündedir."""

        def __init__(self, ekran, basildi=None):
            self.ekran, self.sha, self.yer, self.cizim = ekran, None, (0, 0), None
            self.resim = Gtk.Image()
            olay = Gtk.EventBox()
            olay.add(self.resim)
            if basildi is not None:
                olay.connect("button-press-event", lambda *_: basildi() or True)
            kaydirma = Gtk.ScrolledWindow()
            kaydirma.set_policy(Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.EXTERNAL)
            kaydirma.set_kinetic_scrolling(False)
            kaydirma.set_shadow_type(Gtk.ShadowType.NONE)
            kaydirma.add(olay)
            kaydirma.connect("size-allocate", self._yer_degisti)
            self.yazi = Gtk.Label(label="")
            self.yazi.set_name("gorsel-sayi")
            self.yazi.set_halign(Gtk.Align.END)
            self.yazi.set_valign(Gtk.Align.END)
            self.kap = Gtk.Overlay()
            self.kap.add(kaydirma)
            self.kap.add_overlay(self.yazi)
            self.kap.set_overlay_pass_through(self.yazi, True)  # yazının üstüne dokunmak da görsele dokunmaktır

        def _yer_degisti(self, _w, pay):
            if (pay.width, pay.height) != self.yer:
                self.yer = (pay.width, pay.height)
                GLib.idle_add(lambda: self._ciz() and False)  # ölçü verilirken yeniden boyutlandırılmaz

        def goster(self, sha, yazi=""):
            self.sha = sha
            self.yazi.set_text(yazi)
            self.yazi.set_visible(bool(yazi))
            self._ciz()

        def _ciz(self):
            if self.sha is None:
                self.resim.clear()
                self.cizim = None
                return
            if min(self.yer) < 2:
                return  # henüz yer ayrılmadı; ayrılınca çizilir
            pixbuf = self.ekran._gorsel_al(self.sha)
            if pixbuf is None:
                return  # gelene dek önceki görsel durur (boş kare yanıp sönmesin)
            if self.cizim == (self.sha, self.yer):
                return
            en, boy = gorsel_olcusu(pixbuf.get_width(), pixbuf.get_height(), *self.yer, GORSEL_BUYUTME)
            if (en, boy) != (pixbuf.get_width(), pixbuf.get_height()):
                pixbuf = pixbuf.scale_simple(en, boy, GdkPixbuf.InterpType.BILINEAR)
            self.resim.set_from_pixbuf(pixbuf)
            self.cizim = (self.sha, self.yer)

    class UsbBildirimi:
        """Köşedeki USB anahtar bildirimi: odak çalmayan (override-redirect) küçük pencere, klavye almaz.

        "USB anahtar tanındı · A. Yılmaz (kod 112)" [Yoklama al] [Kapat]; 10 sn sonra ya da Kapat ile kapanır;
        tahta kilitlenince, tam ekran sayfa ya da yoklama açılınca hemen kapanır. Yeni bildirim numarası
        gelmedikçe yeniden açılmaz. Ölçüler 1920x1080 içindir ve ekran ölçeğiyle büyür/küçülür.
        """

        def __init__(self, ekran):
            self.ekran = ekran
            self.gosterilen_no = 0
            self.bitis = 0.0
            self.acik = False
            self.olcek = None
            gdk_ekran = Gdk.Screen.get_default()
            self.olcu = Gtk.CssProvider()
            self.olcu.load_from_data(USB_BILDIRIM_STIL)
            renk = Gtk.CssProvider()
            renk.load_from_data(USB_BILDIRIM_RENK)
            for saglayici in (self.olcu, renk):
                Gtk.StyleContext.add_provider_for_screen(gdk_ekran, saglayici, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
            self.pencere = Gtk.Window(type=Gtk.WindowType.POPUP)
            self.pencere.set_name("ub-pencere")
            self.pencere.set_accept_focus(False)
            self.pencere.set_focus_on_map(False)
            self.pencere.set_skip_taskbar_hint(True)
            self.pencere.set_skip_pager_hint(True)
            self.pencere.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
            self.kutu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.kutu.set_name("ub-kutu")
            self.metin = Gtk.Label(label="")
            self.metin.set_line_wrap(True)
            self.metin.set_xalign(0)
            self.metin.set_max_width_chars(36)
            self.dugmeler = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            self.dugmeler.set_halign(Gtk.Align.END)
            self.yoklama = Gtk.Button(label="Yoklama al")
            self.yoklama.set_name("ub-yoklama")
            self.kapat = Gtk.Button(label="Kapat")
            for dugme in (self.yoklama, self.kapat):
                dugme.set_can_focus(False)
                dugme.set_focus_on_click(False)
            self.yoklama.connect("clicked", lambda *_: self._yoklama())
            self.kapat.connect("clicked", lambda *_: self._kapat())
            self.dugmeler.pack_start(self.yoklama, False, False, 0)
            self.dugmeler.pack_start(self.kapat, False, False, 0)
            self.kutu.pack_start(self.metin, False, False, 0)
            self.kutu.pack_start(self.dugmeler, False, False, 0)
            self.pencere.add(self.kutu)
            self._olcek_uygula()

        def _alan(self):
            gosterge = Gdk.Display.get_default()
            monitor = gosterge.get_primary_monitor() or gosterge.get_monitor(0)
            alan, geo = monitor.get_workarea(), monitor.get_geometry()
            return (alan.x, alan.y, alan.width, alan.height), (geo.width, geo.height)

        def _olcek_uygula(self):
            try:
                alan, (en, boy) = self._alan()
            except Exception:
                alan, (en, boy) = (0, 0, 1920, 1080), (1920, 1080)
            olcek = ekran_olcegi(en, boy)
            if olcek != self.olcek:
                self.olcek = olcek
                self.olcu.load_from_data(olcekli_stil(USB_BILDIRIM_STIL, olcek))
                self.kutu.set_spacing(olcekle(16, olcek))
                self.dugmeler.set_spacing(olcekle(16, olcek))
            return alan

        def _yerlestir(self):
            alan = self._olcek_uygula()
            _, dogal = self.pencere.get_preferred_size()
            yuzer = None
            y_ = getattr(self.ekran, "yuzer", None)
            if y_ is not None and getattr(y_, "istenen", False):
                try:
                    dx, dy = y_.pencere.get_position()
                    yuzer = (dx, dy, int(y_.cap))
                except Exception:
                    yuzer = None
            x, y = usb_bildirim_konumu(alan, dogal.width, dogal.height, olcekle(USB_BILDIRIM_BOSLUK, self.olcek), yuzer)
            self.pencere.move(x, y)

        def guncelle(self, durum, ana_gorunur):
            usb = (durum or {}).get("usb")
            if not usb_bildirim_gosterilir(usb, ana_gorunur, bool((durum or {}).get("kilitli"))):
                if isinstance(usb, dict) and (ana_gorunur or (durum or {}).get("kilitli")):
                    # Tam ekran sayfa ya da kilit açıktı: bu numaralı bildirim tüketildi, sonra yeniden açılmaz.
                    self.gosterilen_no, self.bitis = int(usb.get("bildirim_no") or 0), 0.0
                self.gizle()
                return
            no = int(usb.get("bildirim_no") or 0)
            if no != self.gosterilen_no:
                self.gosterilen_no, self.bitis = no, time.monotonic() + USB_BILDIRIM_SN
            if time.monotonic() >= self.bitis:
                self.gizle()
                return
            self.metin.set_text(str(usb.get("metin") or ""))
            self.yoklama.set_visible(usb_bildirim_yoklama_dugmesi(usb))
            if not self.acik:
                self.kutu.show_all()
                self.yoklama.set_visible(usb_bildirim_yoklama_dugmesi(usb))
                self.pencere.show()
                self.acik = True
            self.pencere.resize(1, 1)
            self._yerlestir()

        def saniye(self):
            if self.acik and time.monotonic() >= self.bitis:
                self.gizle()

        def gizle(self):
            if self.acik:
                self.pencere.hide()
            self.acik = False

        def _yoklama(self):
            self.bitis = 0.0
            self.gizle()
            self.ekran.baglanti.gonder({"tur": "yoklama_ac"})

        def _kapat(self):
            self.bitis = 0.0
            self.gizle()
            self.ekran.baglanti.gonder({"tur": "usb_bildirim_kapat", "bildirim_no": self.gosterilen_no})

    class FaaliyetBildirimi:
        """Görevli/izinli öğrenciler (0.27.0): odak çalmayan küçük pencere, sağ üst köşe, [Kapat].

        0.28.0: aynı ders saatleri (imza) için ders başında (`bildir`) bir kez KENDİLİĞİNDEN açılır ve "Kapat"a
        basılana kadar durur; yüzer düğmenin "Görevli/izinli" öğesi `ac()` ile yeniden açar. Gösterilemiyorsa (kilit,
        tam ekran sayfa) bekler; liste boşalınca (ders bitti) kapanır ve istek düşer."""

        def __init__(self, ekran):
            self.ekran = ekran
            self.gosterilen = ""  # kendiliğinden açılışı tüketilmiş imza
            self.istenen = False  # görünmeli mi (kendiliğinden ya da yüzer düğmeden açıldı, Kapat'a basılmadı)
            self.son_durum, self.son_ana = None, True
            self.acik = False
            self.olcek = None
            gdk_ekran = Gdk.Screen.get_default()
            self.olcu = Gtk.CssProvider()
            self.olcu.load_from_data(FAALIYET_BILDIRIM_STIL)
            renk = Gtk.CssProvider()
            renk.load_from_data(FAALIYET_BILDIRIM_RENK)
            for saglayici in (self.olcu, renk):
                Gtk.StyleContext.add_provider_for_screen(gdk_ekran, saglayici, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
            self.pencere = Gtk.Window(type=Gtk.WindowType.POPUP)
            self.pencere.set_name("fb-pencere")
            self.pencere.set_accept_focus(False)
            self.pencere.set_focus_on_map(False)
            self.pencere.set_skip_taskbar_hint(True)
            self.pencere.set_skip_pager_hint(True)
            self.pencere.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
            self.kutu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.kutu.set_name("fb-kutu")
            self.baslik = Gtk.Label(label="")
            self.baslik.set_name("fb-baslik")
            self.baslik.set_xalign(0)
            self.metin = Gtk.Label(label="")
            self.metin.set_line_wrap(True)
            self.metin.set_xalign(0)
            self.metin.set_max_width_chars(40)
            self.kapat = Gtk.Button(label="Kapat")
            self.kapat.set_can_focus(False)
            self.kapat.set_focus_on_click(False)
            self.kapat.set_halign(Gtk.Align.END)
            self.kapat.connect("clicked", lambda *_: self.gizle(tuket=True))
            self.kutu.pack_start(self.baslik, False, False, 0)
            self.kutu.pack_start(self.metin, False, False, 0)
            self.kutu.pack_start(self.kapat, False, False, 0)
            self.pencere.add(self.kutu)
            self._olcek_uygula()

        def _olcek_uygula(self):
            try:
                gosterge = Gdk.Display.get_default()
                monitor = gosterge.get_primary_monitor() or gosterge.get_monitor(0)
                a, g = monitor.get_workarea(), monitor.get_geometry()
                alan, (en, boy) = (a.x, a.y, a.width, a.height), (g.width, g.height)
            except Exception:
                alan, (en, boy) = (0, 0, 1920, 1080), (1920, 1080)
            olcek = ekran_olcegi(en, boy)
            if olcek != self.olcek:
                self.olcek = olcek
                self.olcu.load_from_data(olcekli_stil(FAALIYET_BILDIRIM_STIL, olcek))
                self.kutu.set_spacing(olcekle(12, olcek))
            return alan

        def _yerlestir(self):
            alan = self._olcek_uygula()
            _, dogal = self.pencere.get_preferred_size()
            yuzer = None
            y_ = getattr(self.ekran, "yuzer", None)
            if y_ is not None and getattr(y_, "istenen", False):
                try:
                    dx, dy = y_.pencere.get_position()
                    yuzer = (dx, dy, int(y_.cap))
                except Exception:
                    yuzer = None
            x, y = faaliyet_bildirim_konumu(alan, dogal.width, dogal.height, olcekle(USB_BILDIRIM_BOSLUK, self.olcek), yuzer)
            self.pencere.move(x, y)

        def guncelle(self, durum, ana_gorunur):
            self.son_durum, self.son_ana = durum, ana_gorunur
            dersler = (durum or {}).get("faaliyet") or []
            if not dersler:
                self.istenen = False
                self.gizle()
                return
            if not faaliyet_bildirim_gosterilir(durum, ana_gorunur):
                self.gizle()  # tüketilmez: kilit açılınca ya da sayfa kapanınca (ders başındaysa) gösterilir
                return
            imza = faaliyet_imzasi(dersler)
            if imza != self.gosterilen:
                self.gosterilen = imza
                self.istenen = faaliyet_kendiliginden(dersler)  # ders ortasında açılan tahtada kendiliğinden açılmaz
            if not self.istenen:
                self.gizle()
                return
            self.baslik.set_text("Bu derste sınıfta olmayanlar")
            self.metin.set_text(faaliyet_bildirim_metni(dersler))
            if not self.acik:
                self.kutu.show_all()
                self.pencere.show()
                self.acik = True
            self.pencere.resize(1, 1)
            self._yerlestir()

        def ac(self):
            """Yüzer düğmeden: liste varsa bildirimi yeniden açar (Kapat'a basılana kadar)."""
            if (self.son_durum or {}).get("faaliyet"):
                self.gosterilen = faaliyet_imzasi(self.son_durum["faaliyet"])
                self.istenen = True
                self.guncelle(self.son_durum, self.son_ana)

        def gizle(self, tuket=False):
            if tuket:
                self.istenen = False
            if self.acik:
                self.pencere.hide()
            self.acik = False

    class VideoBildirimi(FaaliyetBildirimi):
        """0.30.0 (kural 47): tahtaya inen yeni video için köşe bildirimi (sol üst) — [Şimdi oynat] [Sonra]. Her video için
        oturumda bir kez çıkar; "Sonra" denince video yüzer düğmenin menüsünde durur. Odak çalmaz, dersi kesmez."""

        def __init__(self, ekran):
            super().__init__(ekran)
            self.gorulen = set()
            self.sunulan = None
            self.kapat.set_label("Sonra")
            self.kutu.remove(self.kapat)
            self.oynat = Gtk.Button(label="Şimdi oynat")
            self.oynat.set_can_focus(False)
            self.oynat.set_focus_on_click(False)
            self.oynat.connect("clicked", lambda *_: self._oynat())
            satir = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=olcekle(12, self.olcek))
            satir.set_halign(Gtk.Align.END)
            satir.pack_start(self.oynat, False, False, 0)
            satir.pack_start(self.kapat, False, False, 0)
            self.kutu.pack_start(satir, False, False, 0)

        def _yerlestir(self):
            ax, ay, _en, _boy = self._olcek_uygula()
            bosluk = olcekle(USB_BILDIRIM_BOSLUK, self.olcek)
            y = ay + bosluk
            yuzer = getattr(self.ekran, "yuzer", None)
            if yuzer is not None and getattr(yuzer, "istenen", False):
                dx, dy = yuzer.pencere.get_position()
                _, dogal = self.pencere.get_preferred_size()
                if dx < ax + bosluk + dogal.width and dy < y + dogal.height:  # düğme sol üstteyse altına in
                    y = dy + int(yuzer.cap) + bosluk
            self.pencere.move(ax + bosluk, y)

        def _oynat(self):
            kimlik = (self.sunulan or {}).get("id")
            self.gizle(tuket=True)
            if kimlik is not None and self.ekran.yuzer is not None:
                self.ekran.yuzer.video_baslat(kimlik)

        def guncelle(self, durum, ana_gorunur):
            liste = (durum or {}).get("video_liste") or []
            if self.sunulan is not None and self.sunulan["id"] not in {v.get("id") for v in liste}:
                self.sunulan = None  # durduruldu ya da süresi doldu
            if self.sunulan is None:
                self.sunulan = yeni_video(liste, self.gorulen)
            # Düğme kapalıysa "Sonra" denen videoya ulaşılamaz: bildirim de çıkmaz.
            dugme = (durum or {}).get("dugme") or {}
            if self.sunulan is None or dugme.get("acik") is not True or not video_bildirim_gosterilir(durum, ana_gorunur):
                self.gizle()
                return
            self.baslik.set_text("Yeni video")
            self.metin.set_text(f"{self.sunulan['baslik'][:80]} ({video.sure_yaz(self.sunulan['sure_sn'])})\n"
                                "Sonra izletmek için yüzer düğmeden Videolar'ı açın.")  # fmt: skip
            if not self.acik:
                self.kutu.show_all()
                self.pencere.show()
                self.acik = True
            self.pencere.resize(1, 1)
            self._yerlestir()

        def gizle(self, tuket=False):
            if tuket and self.sunulan is not None:
                self.gorulen.add(self.sunulan["id"])
                self.sunulan = None
            super().gizle()

    Ekran()
    Gtk.main()
    return 0
