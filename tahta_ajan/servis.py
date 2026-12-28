"""Ajan servisi: sunucuyla konuşur, komutları uygular, ekran yardımcılarını besler.

Yönetici (root) yetkisiyle sistem servisi olarak çalışır. Ekrandaki pencereyi
kendisi çizmez; her oturumda başlayan ekran yardımcısı (ekran.py) yerel bir
sokete bağlanır ve ne göstereceğini buradan öğrenir. Sır (tahta anahtarı,
kilit kodu özeti) ekran yardımcısına hiç gitmez.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import math
import os
import secrets
import select
import socket
import socketserver
import threading
import time
import unicodedata
from collections import deque
from urllib.parse import urlsplit

from . import (
    __version__,
    ayar,
    duran_duyuru,
    envanter,
    etap_guncelleme,
    faaliyet,
    gorsel,
    gun_programi,
    otomatik_giris,
    sayac,
    sistem,
    tani,
    usb_anahtar,
    video,
)
from .baglanti import BaglantiHatasi, Istemci
from .yoklama import sayfa_sayisi, sonraki_durum

gunluk = logging.getLogger("tahta-ajan")

KOD_DENEME_SINIRI = 5
RAKAMLAR = "0123456789"  # str.isdigit() "²" gibi karakterleri de kabul eder
KOD_BEKLEME_SN = 60
LOGO_YENIDEN_DENEME_SN = 60
# Sunucunun bu ajana uygulayabileceği yetenekler (sürüm karşılaştırması yerine).
YETENEKLER = [
    "acil", "duyuru_id", "program_kilidi", "sinav", "yoklama", "adres_listesi", "envanter", "ariza", "temizlik",
    "dugme", "acilis_kilidi", "usb_anahtar", "gun_programi", "yoklama_gec", "otomatik_giris", "etap_guncelleme",
    "gun_programi_ogretmen", "duyuru_bicim", "duran_duyuru", "sayac", "faaliyet", "faaliyet_ders",
    "duyuru_gorsel", "duyuru_video", "video_liste", "telefon_kodu",
]  # fmt: skip
# Otomatik giriş (0.22.0, kural 39): sunucu `ayar.otomatik_giris = {"hesap": "ogretmen" | None}` gönderir; alan yoksa
# tahtadaki ayara dokunulmaz. İstek değişince hemen, değişmese de en geç bu kadar saniyede bir yeniden uygulanır
# (elle silinen dosya geri gelsin); durum özeti de bu kadar süre bellekte tutulur.
OTOMATIK_GIRIS_YENILE_SN = 600
# ETAP güncellemesi (0.23.0, kural 40). Ajan ETAP'ı GÜNCELLEMEZ; yalnız (1) apt/dpkg sürerken kapatmayı ve yeniden
# başlatmayı bekletir (yarıda kesilen kurulum tahtayı açılmaz bırakabilir), (2) ağsız durum raporu verir.
ETAP_DURUM_YENILE_SN = 6 * 3600  # rapor (apt benzetimi dahil) en çok bu sıklıkta yeniden okunur
# Son rapor "yarım kurulum" diyorsa: onarım panelde çabuk görünsün. Bu aralıkta YALNIZ yarım denetimi (updates/ +
# dpkg-query) okunur; apt benzetimi ve geçmiş 6 saatte birde kalır (yarım günlerce sürebilir, tahta zayıftır).
ETAP_DURUM_YARIM_YENILE_SN = 600
ETAP_DURUM_ILK_SN = 300  # servis başladıktan bu kadar sonra ilk okuma (açılışta tahta zaten meşgul)
GUC_ERTELEME_EN_UZUN_SN = 1800  # bekletilen kapatma bu kadar sürede uygulanamazsa düşer (uygulanmaz)
GUC_ERTELEME_BOS_SN = 10  # kurulum bittikten sonra bu kadar kesintisiz "sürmüyor" görülünce uygulanır
GUC_ADLARI = {"kapat": "kapatma", "yeniden_baslat": "yeniden başlatma"}
# Söz verilmez: bekletilen eylem 30 dk dolarsa, acil yayın ya da sınav başlarsa, tahtadan Vazgeç'e basılırsa
# uygulanmaz (sonuç bir "Tahta olayı" olarak işlem kaydına düşer).
ILETI_GUC_ERTELENDI = {
    "kapat": "Tahtada paket kuruluyor (ETAP güncellemesi); kapatma kurulum bitince uygulanacak. 30 dk içinde "
             "bitmezse ya da acil yayın/sınav başlarsa uygulanmaz.",
    "yeniden_baslat": "Tahtada paket kuruluyor (ETAP güncellemesi); yeniden başlatma kurulum bitince uygulanacak. "
                      "30 dk içinde bitmezse ya da acil yayın/sınav başlarsa uygulanmaz.",
}  # fmt: skip
ILETI_GUNCELLEME_SURUYOR = "ETAP güncellemesi kuruluyor; ajan güncellemesi kurulmadı. Güncelleme bitince yeniden deneyin."
# Yüzer düğme (0.9.0, G3). Ayar sunucudan (`ayar.dugme`) gelir ve durum.json'da saklanır (sır değil): sunucu
# kapalıyken servis yeniden başlasa da düğme görünür ve tahtadan kilitlenebilir. Ekrandan gelen her işlem
# burada ayara göre yeniden doğrulanır (yerel soketi herhangi bir yerel süreç açabilir).
DUGME_ISLEMLERI = ("kilitle", "kapat", "yeniden_baslat", "ariza", "yoklama", "sayac")
# Olay metinleri sunucudaki tahta_sunucu/dugme.py OLAY_* ile aynıdır (ajan sunucu paketini içe aktarmaz).
DUGME_OLAYLARI = {
    "kilitle": "Tahtadan kilitlendi",
    "kapat": "Tahtadan kapatıldı",
    "yeniden_baslat": "Tahtadan yeniden başlatıldı",
}
DUGME_GUC_GECIKME_SN = 3  # olay sunucuya gitsin diye kapatma/yeniden başlatma bu kadar sonra uygulanır
VIDEO_YENIDEN_SN = 15  # kesilen video indirmesi bu kadar sonra kaldığı yerden sürer (0.29.0)
GORSEL_YENIDEN_SN = 60  # inmeyen duyuru görseli bu kadar sonra yeniden denenir (0.29.0)
ILETI_DUGME_AYAR = "Bu işlem tahtadan yapılamıyor (okul ayarı)."
ILETI_DUGME_KOD_YOK = "Kilit kodu belirlenmemiş; tahta yalnız panelden kilitlenir."
ILETI_DUGME_SINAV = "Sınav sürüyor; işlem yapılamaz."
ILETI_DUGME_ACIL = "Acil yayın sürüyor; işlem yapılamaz."
ILETI_DUGME_KILITLI = "Tahta kilitliyken bu işlem yapılamaz."
ILETI_DUGME_YETKI = "Bu istek ekrandaki oturumdan gelmedi; işlem yapılmadı."
# Oturum temizliği (K7, 0.8.0): kullanılan tahtada uyarı süresi ve ekran yardımcısının pencere yanıtı.
TEMIZLIK_UYARI_SN = 60
TEMIZLIK_PENCERE_BEKLEME_SN = 15
ACIL_TURLERI = {"acil": "acil durum", "tatbikat": "tatbikat"}
ACIL_EN_UZUN_SN = 7200  # sunucu ne derse desin acil yayın tahtada en çok 2 saat kalır (kural 3)
# Program kilidi (teneffüs / boş ders saati) tahtada SÜRELİ tutulur ve süresi tahtanın kendi
# monotonic saatiyle sayılır: sunucu çökse de derse girilecek saatte tahta kendiliğinden açılır.
PROGRAM_KILIDI_EN_UZUN_SN = 8 * 3600
PROGRAM_NEDENLERI = ("Teneffüs", "Öğle arası", "Bu saatte bu derslikte ders yok")
# Sınav kipi (Aşama 4). Sınav ekranı tahtada en çok bu kadar kalır (sunucu ne derse desin; kural 3):
# en uzun ders 300 dk + 120 dk uzatma + 10 dk giriş penceresi 7 saati geçmez.
SINAV_EN_UZUN_SN = 8 * 3600
SINAV_LISTE_SINIRI = 60  # tahtaya en çok 60 kişilik maskeli liste iner (sunucuyla aynı)
GOZETMEN_OTURUM_EN_UZUN_SN = 900  # gözetmen belirteci (sunucu 15 dk verir)
GOZETMEN_KOD_UZUNLUK = 6
GOZETMEN_BILDIRIM_SN = 5  # "Yoklama kaydedildi: n öğrenci gelmedi" ekranda kalma süresi
# Ders yoklaması (Aşama 5). Öğrenci listesi ve yoklama belirteci YALNIZ bu süreçte, bellekte durur:
# durum.json'a, günlüğe, tanılama raporuna yazılmaz; belirteç ekran yardımcısına hiç gitmez (kural 5).
YOKLAMA_OTURUM_EN_UZUN_SN = 15 * 60  # sunucu en çok 15 dk verir (ayar 3–15 dk)
YOKLAMA_BOSTA_VARSAYILAN_SN = 180
YOKLAMA_PIN_BOSTA_SN = 90  # PIN sayfası (liste yok) dokunulmazsa kapanır
YOKLAMA_UYARI_SN = 60  # süre bitimine bu kadar kala "Süre dolmak üzere; kaydedin."
YOKLAMA_ILETI_SN = 5
YOKLAMA_KAYDEDILDI_SN = 3
YOKLAMA_ISTEK_SN = 10  # ağ isteklerinin zaman aşımı (uzun bekleme döngüsünü durdurmaz)
YOKLAMA_LISTE_SINIRI = 300
YOKLAMA_DERS_NO_EN_COK = 20
YOKLAMA_SUBELER_ONCE_SINIRI = 6  # ★ satırı: tahtanın şubeleri + (PIN/USB sonrası) öğretmenin bugünkü şubeleri
YOKLAMA_DERS_ADAYI_SINIRI = 2  # teneffüs: [biten, başlayacak]
# K5: tahtadaki yoklama kâğıdın yanında yardımcı kayıttır; sunucu yoksa asıl dayanak kâğıt yoklamadır.
ILETI_YOKLAMA_SUNUCU_YOK = "Sunucuya ulaşılamıyor. Bu dersin yoklamasını kâğıda alın."
ILETI_YOKLAMA_SINAV = "Sınav sürüyor; ders yoklaması açılamaz."
ILETI_YOKLAMA_ACIL = "Acil yayın sürüyor; ders yoklaması açılamaz."
ILETI_YOKLAMA_KAPALI = "Ders yoklaması bu okulda etkin değil."
ILETI_YOKLAMA_DESTEK_YOK = "Sunucu ders yoklamasını desteklemiyor; okul idaresine bildirin."
# Altyapı (A6). Adres listesi: aynı adrese art arda bu kadar BAĞLANTI hatası (parmak izi hatası dahil;
# HTTP 401/403/5xx dahil değil) olunca sıradaki adres denenir.
ADRES_HATA_ESIGI = 3
ENVANTER_YENILEME_SN = 6 * 3600  # donanım okumaları (dpkg-query dahil) en çok bu sıklıkta yenilenir
ENVANTER_YENIDEN_SN = 3600  # sunucu aynı özeti hâlâ istiyorsa en erken bu kadar sonra yeniden gönderilir
# Arıza bildirimi: tahtadan bildirilebilen türler ("acilis" yalnız panelden), kuyruk ve hız sınırları.
ARIZA_KATEGORILERI = ("dokunmatik", "goruntu", "ses", "kalem", "ag", "yazilim", "fiziksel", "diger")
ARIZA_KUYRUK_EN_COK = 10
ARIZA_SAATLIK_EN_COK = 3
ARIZA_OMUR_SN = 7 * 86400
ARIZA_ACIKLAMA_EN_UZUN = 300
ARIZA_ONAY_BEKLEME_SN = 5  # pencere "iletildi" demeden önce sunucunun ariza_alindi yanıtını bu kadar bekler
ILETI_ARIZA_ILETILDI = "Arıza kaydı iletildi."
ILETI_ARIZA_BEKLIYOR = "Kayıt tahtada bekletiliyor; sunucuya ulaşınca iletilecek."
ILETI_ARIZA_KAYITSIZ = "Bu tahta henüz sunucuya kayıtlı değil."
ILETI_ARIZA_KATEGORI = "Geçersiz kategori."
ILETI_ARIZA_SINIR = "Bu tahtadan son bir saatte çok bildirim yapıldı; idareye başvurun."
ILETI_ARIZA_KUYRUK = "Bekleyen bildirim çok; sunucuya ulaşılınca yeniden deneyin."
# USB anahtar (0.11.0): "çıkarıldı" iletisi ekranda bu kadar kalır; kilit açma PIN sayfası dokunulmazsa kapanır.
USB_CIKARILDI_SN = 4
USB_ILETI_SN = 8
USB_PIN_BOSTA_SN = 90
TELEFON_PIN_BOSTA_SN = 90
TELEFON_DEVAM_EN_UZUN_SN = 300  # kilidi telefonla açan öğretmen bu sürede yoklamayı yeniden kod girmeden başlatır
# Ekran sayılmayan yerel bağlantılar: kitaplığı olmayan yardımcı ("yok") ve kısa ömürlü komut istemcisi.
GORUNMEZ_ARAYUZ = (None, "yok", "komut")
# Yerel soket sınırları (0.24.1): ekran yardımcısının en büyük iletisi birkaç KB'tır (arıza açıklaması 300
# karakter, gözetmen listesi). Sınırı aşan satır ya da 3 sn'de tamamlanmayan ilk satır bağlantıyı kapatır;
# eşzamanlı bağlantı sayısı sınırlıdır (root servis bellek ya da dosya tanıtıcısı tüketilerek düşürülmesin).
YEREL_SATIR_EN_COK = 64 * 1024
YEREL_BAGLANTI_EN_COK = 32
YEREL_ILK_SATIR_SN = 3
KAYIT_YENILE_SN = 60  # yazılamayan durum.json bu aralıkla yeniden denenir (0.28.1)
TUR_HATA_SN = 5  # sunucu turunda beklenmeyen hatadan sonra bekleme (0.28.1)
# Ekran yardımcısının kendini tanıtırken yollayabildiği alanlar (0.28.1). Yerel soket tahtadaki her hesaba açıktır; bilinmeyen
# ya da uzun alan sunucuya giden durumu şişirmesin.
EKRAN_BILGI_ALANLARI = (
    "arayuz", "surum", "genislik", "yukseklik", "klavye_kilidi", "dugme", "bilesik", "masaustu", "oturum_turu",
    "wayland", "hata",
)  # fmt: skip
EKRAN_BILGI_EN_UZUN = 200
# Kısa ömürlü komut istemcisinin (`arayuz: komut`: "Yoklama Al" kısayolu, arıza penceresi) gönderebileceği
# iletiler. Kilit kodu, duyuru/kapatma/temizlik iptali, çevrimdışı açma, gözetmen ve yoklama adımları yalnız
# ekran yardımcısından gelir.
KOMUT_ILETILERI = ("merhaba", "ekran_durumu", "yoklama_ac", "ariza")


def _ekran_bilgisi(mesaj: dict) -> dict:
    """Ekran yardımcısının iletisinden yalnız bilinen, kısa ve düz (metin, sayı, evet/hayır) alanlar."""
    bilgi = {}
    for alan in EKRAN_BILGI_ALANLARI:
        deger = mesaj.get(alan)
        if isinstance(deger, str):
            bilgi[alan] = deger[:EKRAN_BILGI_EN_UZUN]
        elif isinstance(deger, bool) or (isinstance(deger, int) and abs(deger) < 1_000_000):
            bilgi[alan] = deger
    return bilgi


class Servis:
    def __init__(self):
        self.kilit = threading.RLock()
        self.dur = threading.Event()
        kayitli = ayar.durum_oku()
        self.kilitli = bool(kayitli.get("kilitli", False))
        # Kilidin kaynağı: "idare" (panelden, süresiz) ya da "program" (süreli). Kaynaksız eski
        # kayıt idare kilidi sayılır. Program kilidi yeniden başlatmada GERİ YÜKLENMEZ: monotonic
        # saat sıfırlandığı için süresi bilinmez; tahta açık kalır (kural 3).
        self.kilit_kaynak = None
        self.kilit_bitis = None  # time.monotonic() zamanı; yalnız program kilidinde
        self.kilit_neden = ""
        self.kilit_acilis = ""
        if self.kilitli:
            if kayitli.get("kilit_kaynak") == "program":
                self.kilitli = False
            else:
                self.kilit_kaynak = "idare"
        self.duyuru = None  # {"id","baslik","metin","bitis","kapatilabilir","bicim"}; id = sunucudaki duyuru_id ya da None
        # Kilit ekranında duran duyurular (0.25.0, kural 42): sunucunun her yanıtta verdiği DURUM
        # (ayar.duran_duyurular). Yalnız bellekte; durum.json'a, günlüğe, tanılamaya yazılmaz. Öğe:
        # {"id","baslik","metin","bitis"} (bitis: time.monotonic(); sunucuya ulaşılamasa da süresinde kalkar).
        self.duran = []
        # Duyuru görselleri (0.29.0, kural 45): diskteki depoda duran özetler. İndirme ayrı iş parçacığındadır
        # (`_gorsel_denetle`, bekçiden); uzun beklemeyi, kilidi ve komutları bekletmez.
        self.gorsel_hazir: set[str] = gorsel.mevcut()
        self._gorsel_is = None  # süren indirme iş parçacığı
        self._gorsel_hatali: dict[str, float] = {}  # özet -> yeniden denenebileceği an (monotonic)
        self._gorsel_ayar_geldi = False  # ilk sunucu yanıtından önce depo boşaltılmaz (açılışta yeniden inmesin)
        # Duyuru videosu (0.29.0, kural 46): `ayar.videolar` (özet -> boyut) diskte durması gerekenlerdir.
        self.videolar: dict[str, int] = {}
        self.video_hazir: set[str] = video.mevcut()
        # 0.30.0 (kural 47): yüzer düğmeden başlatılacak videolar (`ayar.video_listesi`, DURUM; yalnız bellekte). Öğe:
        # {"id", "baslik", "video", "bitis" (monotonik)}.
        self.video_liste: list[dict] = []
        self._video_is = None
        self._video_hatali: dict[str, float] = {}
        self._video_ayar_geldi = False
        # Faaliyet bildirimi (0.27.0, kural 44): sunucunun ders başında verdiği DURUM (ayar.faaliyet). Yalnız bellekte;
        # durum.json'a, günlüğe, tanılamaya yazılmaz. Öğe: faaliyet.coz() çıktısı + "bitis" (time.monotonic()).
        self.faaliyet = []
        # Sayaçlar (0.26.0, kural 43): yalnız bellekte. Gün sayaçları {"liste", "bitis"(monotonic)} ya da None;
        # deneme {"id","ad","toplam","bitis"(monotonic),"bitis_saati","kaynak": panel|tahta} ya da None; süresi biten
        # deneme "Süre doldu" için {"ad","kaynak","bitis"} olarak DOLDU_SN kalır. Tahtada gizlenen panel denemeleri.
        self.sayac_gun = None
        self.deneme = None
        self.deneme_doldu = None
        self.deneme_gizlenen: set[int] = set()
        self.kapatma = None  # {"bitis","neden"}: uyarılı kapatma geri sayımı
        # Oturum temizliği (K7): geri sayım {"komut_id","bitis"}; sürerken True; ekran yardımcısının
        # pencere yanıtı için olay. Komutun sonucu temizlik bitince (ertelenmiş) sonuçlara eklenir.
        self.temizlik = None
        self._temizlik_suruyor = False
        self._pencere_olayi = None
        self._pencere_sonucu = None
        # Acil yayın: sunucunun her yanıtta verdiği DURUM (ayar.acil). Yalnız bellekte tutulur;
        # ajan yeniden başlarsa ilk turda sunucudan yeniden alır. Sır değildir.
        self.acil = None  # {"id","tur","baslik","metin","bitis"}
        # Sınav kipi (Aşama 4): sunucunun her yanıtta verdiği DURUM (ayar.sinav). Yalnız bellekte;
        # durum.json'a ve günlüğe YAZILMAZ (maskeli liste kişisel veridir; sunucu her bağlantıda
        # yeniden gönderir). Süreler tahtanın monotonic saatiyle sayılır: sunucuya ulaşılamasa da
        # sınav ekranı süresinde kalkar (kural 3).
        self.sinav = None  # _sinav_coz() çıktısı + basla_mono, bitis_mono
        self.sinav_yerel_kapali = None  # çevrimdışı düğmesiyle tahtadan kapatılan sınavın kimliği
        # Gözetmen oturumu: belirteç YALNIZ burada durur, ekran yardımcısına gitmez (kural 5).
        self.gozetmen = None  # {"durum","belirtec","bitis_mono","oturum","liste","liste_fazla","gelmeyen",...}
        self.gozetmen_hata = ""
        self.gozetmen_bekleme_bitis = 0.0  # time.monotonic(); sunucunun 429 bekleme süresi
        self.gozetmen_bildirim = None  # (metin, bitis_mono)
        self._gozetmen_oturum_no = 0
        self._sinav_evre_son = None
        # Ders yoklaması (A5): None ya da _yoklama_yeni() sözlüğü. Belirteç sözlükte DEĞİL, ayrı alanda
        # durur; gorunum() sözlüğü kopyalarken belirteci yanlışlıkla taşıyamaz.
        self.yoklama = None
        self._yoklama_belirtec = None
        self._yoklama_oturum_no = 0
        # Sunucunun durum tabanlı `ayar.yoklama_etkin` bayrağı; None = sunucu bildirmedi (eski sunucu).
        self.yoklama_etkin = None
        # Yalnız bellekte: günlük program disk/günlük/tanılamaya yazılmaz.
        self.gun_programi = None
        self.gun_programi_bitis = 0.0
        # 0.24.0: sunucunun saati − tahtanın saati (sn; `gun_programi.saat_farki`). None = ölçülmedi (program yok ya da
        # eski sunucu). Yalnız bellekte; ekrana `gun_programi.saat_farki` olarak gider ("şimdiki ders" doğru hesaplansın).
        self.gun_programi_saat_farki = None
        # USB anahtar (0.11.0): sunucunun durum tabanlı `ayar.usb_anahtar.etkin` bayrağı (None = bildirmedi:
        # eski sunucu → izleme kapalı). Gizli değer YALNIZ `_usb_gizli`de, tanındıktan sonra en çok
        # TANI_OMRU_SN durur; görünüme, durum dosyasına, günlüğe, tanılamaya ve sunucuya giden duruma girmez.
        # Bağlama yolu da yalnız bu bellekte, okunurken kullanılır (kişisel hesap adı taşıyabilir).
        self.usb_etkin = None
        self.usb = _usb_bos()
        self._usb_gizli = None  # (kimlik, gizli)
        self._usb_baglama = None  # anahtarın okunduğu bağlamanın mountinfo kimliği
        self._usb_gorulen: set[int] = set()  # bir kez okunmuş bağlamalar (çıkarılıp takılan yeni kimlik alır)
        self._usb_izleme = None  # {"dur": Event} — izleme iş parçacığı yalnız özellik açıkken çalışır
        self._usb_izleme_durumu = "kapali"  # "kapali" | "izleniyor" | "desteklenmiyor"
        self._usb_pin = None  # kilit açma PIN sayfası: {"hata","istek","bekleme_bitis","son_dokunma"}
        self._usb_kilit_suruyor = False
        self._usb_istek_no = 0  # tanıma isteğinin sırası: geç gelen eski yanıt yeni durumu ezmesin
        self._usb_bildirim_no = 0
        self._usb_bildirim_kapali = 0
        self._usb_tani = {"takili": 0, "elenen": {}, "son_okuma": "", "son_dogrulama": "yok"}
        self.usb_izleyici_kur = sistem.baglama_izleyici  # testler değiştirir
        # Telefon kodu (0.31.0, kural 48): sunucunun `ayar.telefon_kodu`'su. Kod saklanmaz; `_telefon_devam`
        # (belirteç, monotonik bitiş) yalnız buradadır: durum.json'a, günlüğe, ekran yardımcısına gitmez.
        self.telefon = {"etkin": False, "kilit_acar": False}
        self._telefon_pin = None  # açık kod sayfası: {"hata","istek","bekleme_bitis","son_dokunma"}
        self._telefon_devam = None
        # Ağ isteği atan işler ayrı iş parçacığında çalışır (ekran beklemez); testler eşzamanlı yapar.
        self.arka_plan = lambda is_: threading.Thread(target=is_, daemon=True).start()
        self.zamanla = lambda sn, is_: threading.Timer(sn, is_).start()
        # Yüzer düğme ayarı: None = sunucu hiç bildirmedi (eski sunucu) → düğme yok.
        self.dugme = _dugme_coz(kayitli.get("dugme"))
        # Otomatik giriş (0.22.0): son uygulanan istek, zamanı ve durum özeti (diske yazılmaz; her yanıtta yeniden gelir).
        self.otomatik_giris_kok = "/"  # testler geçici klasör verir
        self.otomatik_giris_calistir = sistem.calistir  # grup üyeliği (usermod); testler None verir
        self._og_istek = _OG_YOK
        self._og_zaman = None
        self._og_hata = ""
        self._og_durum = None
        self._og_durum_zaman = None
        # ETAP güncellemesi (0.23.0): kök ve /proc (testler geçici klasör verir), komut çalıştırıcı, rapor önbelleği
        # (bellekte; diske yazılmaz), bekletilen kapatma {"eylem","baslangic","bos"} (time.monotonic()).
        self.etap_kok = "/"
        self.etap_proc = "/proc"
        self.etap_calistir = sistem.calistir_tam
        self._etap_durum = None
        self._etap_durum_zaman = None
        self._etap_okunuyor = False
        self._baslangic_mono = time.monotonic()
        self._etap_son_suruyor = False
        # Okuma nesli: özet kurulumu "sürüyor" görünce artar; okuma başlarken alınan nesil değiştiyse sonuç atılır
        # (okuma sürerken başlayıp BİTEN kurulum, okunan bekleyen sayısını bayatlatır).
        self._etap_nesil = 0
        self._etap_yarim_zaman = None  # son hafif (yalnız yarım) denetim
        self.guc_bekleyen = None  # aşağıda, açılış kimliği okunduktan sonra durum.json'dan geri yüklenir
        # Açılışta kilit (0.9.0): oturumun kimliği ve başlangıcı (açılıştan saniye). Kararı SUNUCU verir:
        # yeni oturum_no görünce ve oturum genç ise "kilitle" komutu iner; sunucuya ulaşılamazsa tahta açık
        # kalır (kural 3). Hesap adı değil, rastgele kimlik. Aynı açılışta servis yeniden başlarsa korunur.
        self.acilis = sistem.acilis_kimligi()
        self.oturum = _oturum_coz(kayitli.get("oturum"), self.acilis)
        # 0.23.0: bekletilen kapatma servis yeniden başlasa da (ör. ajanın kendi güncellemesi dpkg ile kurulurken
        # postinst servisi yeniden başlatır) aynı açılışta ve 30 dk dolmadıysa sürer.
        self.guc_bekleyen = _guc_bekleyen_coz(kayitli.get("guc_bekleyen"), self.acilis)
        if self.guc_bekleyen is not None:
            ilk_olaylar = [f"Servis yeniden başladı; bekletilen {GUC_ADLARI[self.guc_bekleyen['eylem']]} sürüyor."]
        else:
            ilk_olaylar = []
        self.okul_adi = kayitli.get("okul_adi", "")
        self.kilit_kodu = kayitli.get("kilit_kodu")  # {"tuz","ozet","tur"} ya da None
        # Açılışta sunucuya ulaşmak için süre tanınır; yoksa kilit ilk saniyede kodsuz açılabilirdi.
        self.son_temas = time.time()
        self.sunucu_saat = None
        self.sonuclar: list[dict] = []
        self.olaylar: list[str] = ilk_olaylar
        self.ekranlar: dict[int, dict] = {}  # istemci no -> {"gonder": işlev, "bilgi": {...}}
        self._ekran_no = 0
        self._yerel_baglanti = 0  # yerel sokette o an açık bağlantı sayısı (YEREL_BAGLANTI_EN_COK)
        self.hatali_deneme = 0
        self._kayit_bekliyor: float | None = None  # yazılamayan durum.json'un son denemesi (monotonik); None = sorun yok
        self.bekleme_bitis = 0.0  # time.monotonic(); hatalı kilit kodu beklemesi (0.28.1: tahtanın saatinden bağımsız)
        self._son_cevrimdisi = None
        self.yapi = {}
        self.istemci = None
        # ---- altyapı (A6) ----
        # Arıza kuyruğu durum.json'da (root, 0600) en çok 7 gün bekler; tahtada hiçbir arıza metni gösterilmez.
        self.ariza_kuyrugu = _ariza_kuyrugu_coz(kayitli.get("ariza_kuyrugu"))
        self._ariza_zamanlari: deque = deque()  # kabul edilen bildirimlerin time.monotonic() zamanları
        self._ariza_olaylari: dict[str, threading.Event] = {}  # yerel_id → sunucu aldı olayı
        self.onay_bekliyor = False  # sunucu "bekliyor" dedi (onaylanmamış tahta arıza bildiremez)
        # Adres listesi: etkin adres (bağlanılan) ve ardışık bağlantı hatası sayısı. Bellekte.
        self._etkin_adres = None
        self._birincil_son = None
        self._adres_hata = 0
        self._gecikme = 2
        # Envanter: ham donanım okumaları önbellekte; gönderim yalnız sunucu isteyince (envanter_iste).
        self._donanim = None
        self._donanim_zamani = 0.0
        self._donanim_kilidi = threading.Lock()
        self._envanter_iste = False
        # Aynı özet hemen ikinci kez gönderilmez (sunucu reddetse de döngü olmasın); sunucu aynı özeti
        # ENVANTER_YENIDEN_SN sonra hâlâ istiyorsa (ör. yedekten geri yüklendi, envanter kayboldu) yeniden gider.
        self._envanter_gonderilen = None
        self._envanter_gonderim_zamani = 0.0
        # Okul kimliği: sunucunun hesapladığı tahta paleti, logo ve tahtanın adı/dersliği.
        # Logo yalnız bu serviste (root) durur; ekran yardımcısına soketle gider.
        self.tema = ayar.palet_dogrula(kayitli.get("tema"))
        tahta = kayitli.get("tahta") if isinstance(kayitli.get("tahta"), dict) else {}
        self.tahta_bilgi = {"ad": _kisa(tahta.get("ad")), "derslik": _kisa(tahta.get("derslik"))}
        self.logo, self.logo_sha = None, None
        sha = kayitli.get("logo_sha256")
        veri = ayar.logo_oku() if _sha_gecerli(sha) else None
        if veri and ayar.logo_gecerli(veri) and hashlib.sha256(veri).hexdigest() == sha:
            self.logo, self.logo_sha = veri, sha
        # Son başarısız denemenin time.monotonic() zamanı; None = bekleme yok. Duvar saati değil:
        # tahta saati geri alınırsa (bozuk RTC, NTP düzeltmesi) logo uzun süre indirilmez olurdu.
        self._logo_son_deneme = None

    # ---- durum -----------------------------------------------------------
    def cevrimdisi(self) -> bool:
        return (time.time() - self.son_temas) > ayar.CEVRIMDISI_SN

    def kayitli(self) -> bool:
        return bool(self.yapi.get("tahta_id"))

    def _kaydet(self):
        """Durumu diske yazar. Yazılamazsa (disk dolu ya da salt okunur) servis DÜŞMEZ (0.28.1): bellekteki durum geçerli
        kalır, ekran yenilenir, bekçi `KAYIT_YENILE_SN`'de bir yeniden dener."""
        try:
            self._durum_yaz()
        except OSError as hata:
            if self._kayit_bekliyor is None:  # günlüğe yalnız ilk hata yazılır
                gunluk.error("durum.json yazılamadı; durum yalnız bellekte: %s", hata)
            self._kayit_bekliyor = time.monotonic()
        else:
            if self._kayit_bekliyor is not None:
                gunluk.info("durum.json yeniden yazılabildi.")
            self._kayit_bekliyor = None

    def _durum_yaz(self):
        ayar.durum_yaz(
            {
                "kilitli": self.kilitli,
                "kilit_kaynak": self.kilit_kaynak if self.kilitli else None,
                "okul_adi": self.okul_adi,
                "kilit_kodu": self.kilit_kodu,
                "tema": self.tema,
                "logo_sha256": self.logo_sha,
                "tahta": self.tahta_bilgi,
                "ariza_kuyrugu": self.ariza_kuyrugu,
                "dugme": self.dugme,
                "oturum": dict(self.oturum, acilis=self.acilis) if self.oturum else None,
                "guc_bekleyen": _guc_bekleyen_kaydi(self.guc_bekleyen, self.acilis),
            }
        )

    def _kilit_birak(self):
        """Kilidi ve kaynak bilgisini temizler (çağıran self.kilit'i tutar)."""
        self.kilitli = False
        self.kilit_kaynak = None
        self.kilit_bitis = None
        self.kilit_neden = ""
        self.kilit_acilis = ""
        self._telefon_pin = None  # yoldaki telefon kodu yanıtı SONRAKİ kilidi açmasın

    def _program_kilidi(self) -> bool:
        return self.kilitli and self.kilit_kaynak == "program"

    def kilit_kalan(self) -> int | None:
        """Program kilidinin kalan saniyesi; program kilidi yoksa None."""
        with self.kilit:
            if not self._program_kilidi() or self.kilit_bitis is None:
                return None
            return max(0, int(self.kilit_bitis - time.monotonic()))

    # ---- sınav kipi ---------------------------------------------------------
    def _sinav_aktif(self) -> dict | None:
        """Ekranda olması gereken sınav (çağıran self.kilit'i tutar): süresi dolmamış ve tahtadan
        kapatılmamış. Değilse None."""
        s = self.sinav
        if s is None or s["kimlik"] == self.sinav_yerel_kapali or time.monotonic() >= s["bitis_mono"]:
            return None
        return s

    def sinav_ekrani_acik(self) -> bool:
        with self.kilit:
            return self._sinav_aktif() is not None

    def _gozetmen_kapat(self):
        """Gözetmen oturumunu kapatır; belirteç, liste ve işaretler bellekten atılır (çağıran kilidi tutar)."""
        self.gozetmen = None

    def _sinav_durumu(self) -> dict | None:
        """Sunucuya giden `durum.sinav`: yalnız kimlik ve evre bayrakları (ad, liste, kod YOK)."""
        with self.kilit:
            s = self.sinav
            if s is None or time.monotonic() >= s["bitis_mono"]:
                return None
            yerel_kapali = s["kimlik"] == self.sinav_yerel_kapali
            if self.gozetmen is not None and not yerel_kapali:
                evre = "yoklama"
            else:
                evre = "giris" if time.monotonic() < s["basla_mono"] else "suruyor"
            return {"kimlik": s["kimlik"], "evre": evre, "yerel_kapali": yerel_kapali}

    def sinav_tani_metni(self) -> str:
        """Tanılama satırı "Sınav kipi": yok / giris / suruyor (kimlikle). Liste, ad, kod girmez."""
        durum = self._sinav_durumu()
        if not durum:
            return "yok"
        ek = " · tahtadan kapatıldı" if durum["yerel_kapali"] else ""
        return f"{durum['evre']} ({durum['kimlik']}){ek}"

    def _sinav_gorunumu(self) -> dict | None:
        """Ekran yardımcısına giden sınav görünümü (çağıran kilidi tutar). Belirteç GİRMEZ.

        Liste yalnız giriş evresinde ya da gözetmen yoklama ızgarası açıkken doludur (M3).
        """
        s = self._sinav_aktif()
        if s is None:
            return None
        simdi = time.monotonic()
        giris = simdi < s["basla_mono"]
        g = self.gozetmen
        izgara = bool(g) and g["durum"] in ("yoklama", "kaydediliyor")
        bildirim = self.gozetmen_bildirim
        return {
            "kimlik": s["kimlik"],
            "evre": "giris" if giris else "suruyor",
            "sinav_adi": s["sinav_adi"],
            "salon_adi": s["salon_adi"],
            "baslangic_saat": s["baslangic_saat"],
            "bitis_saat": s["bitis_saat"],
            "dersler": [dict(d) for d in s["dersler"]],
            "kurallar": s["kurallar"],
            "kalan_baslama": max(0, int(s["basla_mono"] - simdi)),
            "kalan_bitis": max(0, int(s["bitis_mono"] - simdi)),
            "liste": [dict(o) for o in s["liste"]] if giris and s["liste"] else [],
            "liste_fazla": s["liste_fazla"] if giris and s["liste"] else 0,
            "yoklama_alindi": s["yoklama_alindi"],
            "bildirim": bildirim[0] if bildirim and bildirim[1] > simdi else "",
            "gozetmen": {
                "durum": g["durum"] if g else None,
                "hata": self.gozetmen_hata,
                "oturum": g["oturum"] if g else 0,
                # Kod sınav başlamadan girildiyse "Yoklama al" sınav başlayınca kendiliğinden açılır.
                "basladi": bool(g) and (g["basladi"] or not giris),
                "tahtadan_yoklama": bool(g) and g["tahtadan_yoklama"],
                "liste": [dict(o) for o in g["liste"]] if izgara else [],
                "gelmeyen": list(g["gelmeyen"]) if izgara else [],
                "bekleme": max(0, int(self.gozetmen_bekleme_bitis - simdi)),
            },
        }

    def _sinav_isle(self, deger) -> bool:
        """Sunucunun verdiği sınav durumunu uygular; ekrana yansıyan bir değişiklik olduysa True."""
        yeni = _sinav_coz(deger, time.monotonic())
        with self.kilit:
            eski = self.sinav
            if yeni is None:
                if eski is None:
                    return False
                self.sinav = None
                self._gozetmen_kapat()
                self.olaylar.append("Sınav ekranı kalktı (sunucu).")
                return True
            if eski is None or eski["kimlik"] != yeni["kimlik"]:
                self._gozetmen_kapat()
                self.gozetmen_hata = ""
                self.sinav = yeni
                if self.kapatma is not None:
                    self.kapatma = None
                    self.olaylar.append("Kapatma geri sayımı sınav nedeniyle iptal edildi.")
                self.olaylar.append(f"Sınav kipi alındı ({yeni['kimlik']}).")
                return True
            # Aynı sınav: kalan süre sunucuyla eşitlenir (tahta saatine güvenilmez). Giriş evresi
            # bittiyse bekçinin kaldırdığı liste geri gelmez (sunucu da artık göndermez).
            if eski["liste"] is None and yeni["liste"] is not None and time.monotonic() >= eski["basla_mono"] - 2:
                yeni["liste"], yeni["liste_fazla"] = None, 0
            degisti = any(eski[k] != yeni[k] for k in _SINAV_ALANLARI) or any(
                abs(eski[k] - yeni[k]) > 2 for k in ("basla_mono", "bitis_mono")
            )
            self.sinav = yeni
            return degisti

    def _sinav_denetle(self):
        """Bekçi (1 sn): süre dolunca sınav ekranını, giriş bitince listeyi, süresi dolan gözetmen
        oturumunu kaldırır — sunucuya ulaşılamasa da. Evre değişince sunucuya hemen bildirir."""
        yayinla = False
        with self.kilit:
            simdi = time.monotonic()
            s = self.sinav
            if s is not None and simdi >= s["bitis_mono"]:
                self.sinav = None
                self.sinav_yerel_kapali = None
                self._gozetmen_kapat()
                self.olaylar.append("Sınav süresi doldu; sınav ekranı kalktı.")
                yayinla = True
            elif s is not None and s["liste"] is not None and simdi >= s["basla_mono"]:
                s["liste"], s["liste_fazla"] = None, 0  # sınav başladı: liste bellekten de silinir
                yayinla = True
            g = self.gozetmen
            if g is not None and simdi >= g["bitis_mono"]:
                self._gozetmen_kapat()
                if g["durum"] != "dogrulaniyor":
                    self.gozetmen_bildirim = ("Gözetmen oturumu sona erdi.", simdi + GOZETMEN_BILDIRIM_SN)
                yayinla = True
            if self.gozetmen_bildirim and simdi >= self.gozetmen_bildirim[1]:
                self.gozetmen_bildirim = None
                yayinla = True
            if self.gozetmen_bekleme_bitis and simdi >= self.gozetmen_bekleme_bitis:
                # Kod beklemesi bitti: ekran tuş takımını açsın, eski bekleme iletisi kalmasın.
                self.gozetmen_bekleme_bitis = 0.0
                if self.gozetmen_hata.startswith("Çok fazla hatalı deneme"):
                    self.gozetmen_hata = ""
                yayinla = True
        evre = self._sinav_durumu()
        evre_degisti = evre != self._sinav_evre_son
        self._sinav_evre_son = evre
        if yayinla or evre_degisti:
            self.yayinla()
        if evre_degisti:
            self.bildir()

    def _gozetmen_kod(self, kod: str):
        """Ekrandan gelen gözetmen kodu: sunucuda doğrulanır (tahtada özet yok, kod saklanmaz)."""
        kod = "".join(c for c in str(kod) if c in RAKAMLAR)[: GOZETMEN_KOD_UZUNLUK + 2]
        istek = None
        with self.kilit:
            s = self._sinav_aktif()
            simdi = time.monotonic()
            if s is None or self.gozetmen is not None:
                return
            if self.acil is not None and self.acil["bitis"] > time.time():
                self.gozetmen_hata = "Acil yayın sürüyor."
            elif self.istemci is None or self.cevrimdisi() or not self.kayitli():
                self.gozetmen_hata = "Sunucuya ulaşılamıyor; yoklamayı kâğıda alın."
            elif simdi < self.gozetmen_bekleme_bitis:
                dk = max(1, -int(-(self.gozetmen_bekleme_bitis - simdi) // 60))  # yukarı yuvarla
                self.gozetmen_hata = f"Çok fazla hatalı deneme. {dk} dakika sonra yeniden deneyin."
            elif len(kod) != GOZETMEN_KOD_UZUNLUK:
                self.gozetmen_hata = "Gözetmen kodu 6 hanelidir."
            else:
                self.gozetmen_hata = ""
                # Doğrulanırken oturum yer tutucusu (belirteç yok); istek zaman aşımından sonra düşer.
                self.gozetmen = {"durum": "dogrulaniyor", "bitis_mono": simdi + 30, "oturum": 0, "liste": [],
                                 "liste_fazla": 0, "gelmeyen": [], "basladi": False, "tahtadan_yoklama": False}  # fmt: skip
                istek = (s["kimlik"], s["salon"], kod)
        self.yayinla()
        if istek:
            self.arka_plan(lambda: self._gozetmen_kod_gonder(*istek))

    def _gozetmen_kod_gonder(self, kimlik: str, salon: int, kod: str):
        try:
            durum_kodu, yanit, _ = self.istemci.istek("POST", "/ajan/sinav/kod", {"salon": salon, "kod": kod}, zaman_asimi=15)
        except (BaglantiHatasi, AttributeError):
            durum_kodu, yanit = None, {}
        yanit = yanit if isinstance(yanit, dict) else {}
        with self.kilit:
            g, s = self.gozetmen, self._sinav_aktif()
            if g is None or g["durum"] != "dogrulaniyor" or s is None or s["kimlik"] != kimlik:
                pass  # bu arada vazgeçildi ya da sınav değişti
            elif durum_kodu == 200 and isinstance(yanit.get("belirtec"), str) and yanit["belirtec"]:
                liste = _liste_coz(yanit.get("liste"))
                koltuklar = {o["k"] for o in liste}
                try:
                    sure = min(GOZETMEN_OTURUM_EN_UZUN_SN, max(60, int(yanit.get("sure_sn") or GOZETMEN_OTURUM_EN_UZUN_SN)))
                except (TypeError, ValueError):
                    sure = GOZETMEN_OTURUM_EN_UZUN_SN
                fazla = _sayi(yanit.get("liste_fazla"))
                self._gozetmen_oturum_no += 1
                self.gozetmen = {
                    "durum": "menu",
                    "belirtec": yanit["belirtec"][:200],
                    "bitis_mono": time.monotonic() + sure,
                    "oturum": self._gozetmen_oturum_no,
                    "liste": liste,
                    "liste_fazla": fazla,
                    "gelmeyen": sorted({k for k in (yanit.get("gelmeyen") or []) if _tamsayi_mi(k) and k in koltuklar}),
                    "basladi": bool(yanit.get("basladi")),
                    # 60'tan kalabalık salonun yoklaması panelden alınır (tahtada sayfalı ızgara sonraya).
                    "tahtadan_yoklama": bool(yanit.get("tahtadan_yoklama", fazla == 0)) and bool(liste),
                }
                self.gozetmen_hata = ""
                self.olaylar.append("Gözetmen kodu tahtada doğrulandı.")
            else:
                self._gozetmen_kapat()
                if durum_kodu == 429:
                    bekleme = min(3600, max(1, _sayi(yanit.get("bekleme_sn")) or 300))
                    self.gozetmen_bekleme_bitis = time.monotonic() + bekleme
                    self.gozetmen_hata = f"Çok fazla hatalı deneme. {(bekleme + 59) // 60} dakika sonra yeniden deneyin."
                elif durum_kodu == 403:
                    kalan = yanit.get("kalan_deneme")
                    self.gozetmen_hata = "Kod geçersiz." + (f" {kalan} deneme hakkı kaldı." if _tamsayi_mi(kalan) else "")
                elif durum_kodu is None:
                    self.gozetmen_hata = "Sunucuya ulaşılamadı; yoklamayı kâğıda alın."
                else:
                    self.gozetmen_hata = f"Kod doğrulanamadı (HTTP {durum_kodu}); yoklamayı kâğıda alın."
        self.yayinla()
        self.bildir()

    def _gozetmen_yoklama_ac(self):
        with self.kilit:
            g, s = self.gozetmen, self._sinav_aktif()
            if g is None or s is None or g["durum"] != "menu" or not g["tahtadan_yoklama"]:
                return
            if not (g["basladi"] or time.monotonic() >= s["basla_mono"]):
                return  # "Sınav başlayınca açılır"
            g["durum"] = "yoklama"
            self.gozetmen_hata = ""
        self.yayinla()

    def _gozetmen_kaydet(self, gelmeyen):
        with self.kilit:
            g = self.gozetmen
            if g is None or g["durum"] != "yoklama" or not isinstance(gelmeyen, list):
                return
            koltuklar = {o["k"] for o in g["liste"]}
            secilen = sorted({k for k in gelmeyen if _tamsayi_mi(k) and k in koltuklar})
            g["durum"], g["gelmeyen"] = "kaydediliyor", secilen
            self.gozetmen_hata = ""
            istek = (g["oturum"], g["belirtec"], secilen)
        self.yayinla()
        self.arka_plan(lambda: self._gozetmen_kaydet_gonder(*istek))

    def _gozetmen_kaydet_gonder(self, oturum: int, belirtec: str, secilen: list[int]):
        try:
            durum_kodu, yanit, _ = self.istemci.istek(
                "POST", "/ajan/sinav/yoklama", {"belirtec": belirtec, "gelmeyen": secilen}, zaman_asimi=15
            )
        except (BaglantiHatasi, AttributeError):
            durum_kodu, yanit = None, {}
        yanit = yanit if isinstance(yanit, dict) else {}
        with self.kilit:
            g = self.gozetmen
            if g is None or g["oturum"] != oturum:
                pass
            elif durum_kodu == 200:
                n = _sayi(yanit.get("gelmeyen_sayisi")) if "gelmeyen_sayisi" in yanit else len(secilen)
                # İşaretler ve liste kaydedilince ekrandan ve bellekten silinir (M3).
                self._gozetmen_kapat()
                self.gozetmen_bildirim = (f"Yoklama kaydedildi: {n} öğrenci gelmedi.", time.monotonic() + GOZETMEN_BILDIRIM_SN)
                if self.sinav is not None:
                    self.sinav["yoklama_alindi"] = True
                self.olaylar.append(f"Sınav yoklaması tahtadan kaydedildi ({n} gelmedi).")
            elif durum_kodu in (401, 409):
                # Oturum ya da sınav kipi bitti: işaretler tutulamaz; gözetmen kâğıda alır.
                self._gozetmen_kapat()
                metin = str(yanit.get("hata") or "Gözetmen oturumu sona erdi; kodu yeniden girin.")[:200]
                self.gozetmen_bildirim = (metin, time.monotonic() + 3 * GOZETMEN_BILDIRIM_SN)
            else:
                g["durum"] = "yoklama"  # işaretler korunur, yeniden denenebilir
                self.gozetmen_hata = (
                    str(yanit.get("hata") or f"Kaydedilemedi (HTTP {durum_kodu}).")[:200]
                    if durum_kodu is not None
                    else "Sunucuya ulaşılamadı; yeniden deneyin ya da yoklamayı kâğıda alın."
                )
        self.yayinla()
        self.bildir()

    # ---- ders yoklaması (A5) --------------------------------------------------------------
    # Akış: yoklama_ac → /oneri (şube, ders saatleri; öğrenci verisi yok) → PIN sayfası → /baslat
    # (belirteç) → /liste → işaretler → onay → /kaydet. Belirteç ve liste yalnız bu süreçte, bellekte.
    def _gorunur_ekran_var(self) -> bool:
        with self.kilit:
            return any(e["bilgi"].get("arayuz") not in GORUNMEZ_ARAYUZ for e in self.ekranlar.values())

    def _yoklama_yeni(self, asama: str) -> dict:
        self._yoklama_oturum_no += 1
        return {
            "asama": asama,  # yukleniyor | pin | liste | onay | kaydediliyor | ileti
            "oturum": self._yoklama_oturum_no,
            "oneri": None,  # _oneri_coz() çıktısı
            "ogretmen": None,
            "sube": None,
            "ders_no": None,
            "ders_adi": "",
            "ogrenciler": [],  # [{"id","etiket"}] yalnız bellekte
            "yok": set(),
            # 0.14.0 (hepsi yalnız bellekte; durum.json, günlük, tanılama yok):
            "gec": set(),
            "gec_secilebilir": False,  # seçilen ders devrenin ilk dersi mi (sunucu söyler)
            "gec_destek": False,  # sunucu geç'i biliyor (liste yanıtında gec_secilebilir var): /kaydet'e gec gider
            "subeler_once": [],  # tahtanın şubeleri (PIN'siz /oneri)
            "subeler_once_ogretmen": [],  # öğretmenin bugünkü şubeleri (yalnız PIN/USB sonrası)
            "ogretmen_oneri": None,  # /baslat ve /ajan/usb/yoklama yanıtındaki öneri
            "ders_adaylari": [],
            "ders_elle": False,  # ders saatine kullanıcı dokundu (şube değişince §2.2 kuralıyla korunur)
            "elle_saat": "",  # elle seçilen dersin başlangıç saati ("" = saatsiz görünüm)
            "secim_acik": False,  # liste bellekteyken seçim görünümüne dönüldü (işaretler korunur)
            "sayfa": 0,
            "gorulen_sayfalar": set(),
            "mevcut": 0,
            "baska_yoklama": False,
            "liste_ileti": "",
            "liste_yuklu": False,
            "bitis": None,  # time.monotonic(); sunucunun kalan_sn'sinden
            "bosta_sn": YOKLAMA_BOSTA_VARSAYILAN_SN,
            "son_dokunma": time.monotonic(),
            "ileti": "",
            "ileti_bitis": None,
            "hata": "",
            "bekleme_bitis": 0.0,
            "istek": False,  # sunucuya giden istek sürüyor
            "kaydet_denendi": False,
            "uyari_son": False,
            "usb": False,  # 0.11.0: oturum USB anahtarla açılacak (öğretmen kodu sorulmaz)
            "usb_not": "",  # PIN sayfasında gösterilecek USB bilgisi ("çok uzun süredir takılı")
        }

    def _yoklama_ileti_ver(self, metin: str, sure: int = YOKLAMA_ILETI_SN):
        """Yoklamayı yalnız bir iletiye indirir (çağıran kilidi tutar): liste, işaretler ve belirteç
        bellekten atılır. Sunucuda kapatılması gereken belirteci döndürür (/bitir kilit dışında gider)."""
        y = self.yoklama
        if y is None:
            y = self.yoklama = self._yoklama_yeni("ileti")
        belirtec, self._yoklama_belirtec = self._yoklama_belirtec, None
        y.update(asama="ileti", ogrenciler=[], yok=set(), gec=set(), liste_yuklu=False, ileti=str(metin)[:300],
                 ileti_bitis=time.monotonic() + sure, hata="", istek=False, bitis=None, oneri=None, sube=None,
                 ders_no=None, subeler_once=[], subeler_once_ogretmen=[], ogretmen_oneri=None, ders_adaylari=[],
                 secim_acik=False, sayfa=0, gorulen_sayfalar=set())  # fmt: skip
        return belirtec

    def _yoklama_kapat(self):
        """Yoklamayı tamamen kapatır (çağıran kilidi tutar); belirteci döndürür."""
        belirtec, self._yoklama_belirtec = self._yoklama_belirtec, None
        self.yoklama = None
        return belirtec

    def yoklama_acik(self) -> bool:
        with self.kilit:
            return self.yoklama is not None and self.yoklama["asama"] != "ileti"

    def _yoklama_istek(self, yol: str, govde: dict) -> tuple[int | None, dict]:
        try:
            kod, yanit, _ = self.istemci.istek("POST", yol, govde, zaman_asimi=YOKLAMA_ISTEK_SN)
        except (BaglantiHatasi, AttributeError):
            return None, {}
        return kod, yanit if isinstance(yanit, dict) else {}

    def _yoklama_bitir_gonder(self, belirtec):
        """Sunucudaki oturumu kapatır (arka planda; yanıt beklenmez)."""
        if not belirtec or self.istemci is None:
            return
        self.arka_plan(lambda: self._yoklama_istek("/ajan/yoklama/bitir", {"belirtec": belirtec}))

    def _yoklama_ac(self):
        oturum = None
        with self.kilit:
            y = self.yoklama
            if y is not None and y["asama"] != "ileti":
                y["son_dokunma"] = time.monotonic()  # zaten açık: yeniden açılmaz
            elif not any(e["bilgi"].get("arayuz") not in GORUNMEZ_ARAYUZ for e in self.ekranlar.values()):
                # Gösterecek pencere yoksa yoklama açılmaz (kısayol oturum dışından çağrılmış olabilir).
                self.olaylar.append("Yoklama açılamadı: ekran yardımcısı bağlı değil.")
                return
            else:
                self.yoklama = None
                if self._sinav_aktif() is not None:
                    self._yoklama_ileti_ver(ILETI_YOKLAMA_SINAV)
                elif self.acil is not None and self.acil["bitis"] > time.time():
                    self._yoklama_ileti_ver(ILETI_YOKLAMA_ACIL)  # acil üsttedir; iletiyi acil bitince görür
                elif self.istemci is None or not self.kayitli() or self.cevrimdisi():
                    self._yoklama_ileti_ver(ILETI_YOKLAMA_SUNUCU_YOK)
                elif self.yoklama_etkin is False:
                    self._yoklama_ileti_ver(ILETI_YOKLAMA_KAPALI)
                else:
                    self.yoklama = self._yoklama_yeni("yukleniyor")
                    self.yoklama["istek"] = True
                    oturum = self.yoklama["oturum"]
                    # USB anahtar (0.11.0): tanınmış ve yoklama izinli anahtar kod + PIN adımını atlatır.
                    if self._usb_gizli is not None and self.usb["durum"] == "tanindi" and "yoklama" in self.usb["izinler"]:
                        self.yoklama["usb"] = True
                    elif self.usb_etkin and self.usb["durum"] == "suresi_doldu":
                        self.yoklama["usb_not"] = usb_anahtar.ILETI_SURESI_DOLDU
        self.yayinla()
        self.bildir()
        if oturum is not None:
            self.arka_plan(lambda: self._yoklama_oneri_al(oturum))

    def _yoklama_oneri_al(self, oturum: int, sube: str | None = None):
        """İlk açılışta öneri (sube=None) ya da şube seçilince o şubenin ders saatleri VE ders önerisi."""
        kod, yanit = self._yoklama_istek("/ajan/yoklama/oneri", {"sube": sube} if sube else {})
        belirtec, usb_baslat, liste, telefon_baslat = None, None, None, None
        with self.kilit:
            y = self.yoklama
            if y is None or y["oturum"] != oturum or (sube is not None and y["sube"] != sube):
                return
            y["istek"] = False
            if kod == 200:
                oneri = _oneri_coz(yanit)
                if sube is None:
                    # Şubesiz açılışta ders sütunundaki ön seçim: tahtanın şubesinin dersi, yoksa "şimdiki" ders.
                    ders_no = oneri["ders_no"] if oneri["sube"] else oneri["simdiki_ders_no"]
                    y.update(oneri=oneri, sube=oneri["sube"], ders_no=ders_no, hata="", ders_elle=False, elle_saat="",
                             subeler_once=list(oneri["subeler_once"]),
                             ders_adaylari=list(oneri["ders_adaylari"]) if oneri["sube"] else [])  # fmt: skip
                    y["son_dokunma"] = time.monotonic()
                    if y["usb"]:
                        self._telefon_devam = None  # tahtada artık anahtarın sahibi var: yoklama onun adına açılır
                    if self._telefon_devam_gecerli():
                        # Kilidi az önce telefon koduyla açan öğretmen: PIN sayfası açılmadan oturum istenir.
                        y["istek"] = True
                        telefon_baslat, self._telefon_devam = self._telefon_devam[0], None
                    elif y["usb"] and not self.usb["pin_gerek"]:
                        # USB anahtar, PIN sorulmuyor: PIN sayfası hiç açılmadan oturum istenir.
                        y["istek"] = True
                        usb_baslat = oturum
                    else:
                        y.update(asama="pin", hata=y["usb_not"])
                elif y["oneri"] is not None:
                    for alan in ("ders_saatleri", "ders_no_en_cok", "devre_adi", "simdiki_ders_no", "simdiki_bitti"):
                        y["oneri"][alan] = oneri[alan]
                    liste = self._yoklama_ders_uygula(y, oneri)
            elif kod == 409:
                belirtec = self._yoklama_ileti_ver(str(yanit.get("hata") or ILETI_YOKLAMA_KAPALI))
            elif kod in (404, 405):
                belirtec = self._yoklama_ileti_ver(ILETI_YOKLAMA_DESTEK_YOK)
            elif sube is None or kod in (401, 403):
                belirtec = self._yoklama_ileti_ver(ILETI_YOKLAMA_SUNUCU_YOK)
            else:
                # Şubenin ders saatleri gelmedi: eski ders saatleri başka devrenin olabilir; şube seçimi geri alınır.
                y.update(hata="Ders saatleri alınamadı; şubeye yeniden dokunun.", sube=None, ders_adaylari=[])
                if not y["ders_elle"]:
                    y["ders_no"] = None
        self._yoklama_bitir_gonder(belirtec)
        self.yayinla()
        self.bildir()
        if usb_baslat is not None:
            self._usb_yoklama_baslat(usb_baslat, None)
        if telefon_baslat is not None:
            self._telefon_yoklama_baslat(oturum, telefon_baslat)
        if liste:
            self._yoklama_liste_al(*liste)

    def _yoklama_ders_uygula(self, y: dict, oneri: dict):
        """Şube seçildi, o şubenin ders saatleri geldi (çağıran kilidi tutar): dersi belirler; ders tekse liste
        isteğini (oturum, şube, ders) döndürür (şubeye TEK dokunuş). Sıra: (1) kullanıcının elle seçtiği ders —
        yalnız yeni şubede AYNI numara ve AYNI başlangıç saati varsa (kural 25: sabahın 3. dersi öğlenin 3. dersi
        değildir; saatsiz görünümden hiç korunmaz); (2) sunucunun o şube için ders önerisi; (3) teneffüste iki
        aday varsa ve şube öğretmenin program önerisiyle aynıysa onun dersi. Yoksa ders seçilmez, adaylar vurgulanır."""
        saatler = {s["ders_no"]: s for s in oneri["ders_saatleri"]}
        secenekler = {s["ders_no"] for s in _ders_secenekleri(oneri) if s["secilebilir"]}
        ders_no, adaylar = None, []
        elle_korunur = (y["ders_elle"] and y["ders_no"] in secenekler and bool(y["elle_saat"])
                        and saatler.get(y["ders_no"], {}).get("baslangic") == y["elle_saat"])  # fmt: skip
        if elle_korunur:
            ders_no = y["ders_no"]
        else:
            y["ders_elle"], y["elle_saat"] = False, ""
            adaylar = [d for d in oneri["ders_adaylari"] if d in secenekler]
            ogretmen = y["ogretmen_oneri"] if self._yoklama_belirtec else None
            if oneri["ders_no"] in secenekler:
                ders_no, adaylar = oneri["ders_no"], []
            elif ogretmen and ogretmen["sube"] == y["sube"] and ogretmen["ders_no"] in secenekler:
                ders_no, adaylar = ogretmen["ders_no"], []
            elif not adaylar and ogretmen and ogretmen["sube"] == y["sube"]:
                adaylar = [d for d in ogretmen["ders_adaylari"] if d in secenekler]
        y.update(ders_no=ders_no, ders_adaylari=adaylar, hata="")
        if ders_no and self._yoklama_belirtec:
            y["istek"] = True
            return (y["oturum"], y["sube"], ders_no)
        return None

    def _yoklama_pin(self, kod, pin):
        """Ekrandan gelen öğretmen kodu + PIN: sunucuda doğrulanır. PIN saklanmaz, günlüğe yazılmaz."""
        kod = "".join(c for c in str(kod) if c in RAKAMLAR)[:4]
        pin = "".join(c for c in str(pin) if c in RAKAMLAR)[:7]
        istek = None
        with self.kilit:
            y = self.yoklama
            if y is None or y["asama"] != "pin" or y["istek"]:
                return
            simdi = time.monotonic()
            y["son_dokunma"] = simdi
            if simdi < y["bekleme_bitis"]:
                y["hata"] = f"Çok fazla hatalı deneme. {int(y['bekleme_bitis'] - simdi) + 1} saniye bekleyin."
            elif len(kod) != 3 and not y["usb"]:  # USB kipinde öğretmen kodu sorulmaz (gelirse yok sayılır)
                y["hata"] = "Öğretmen kodu 3 hanelidir."
            elif len(pin) != 6:
                y["hata"] = "PIN 6 hanelidir."
            else:
                y["hata"], y["istek"] = "", True
                istek = (y["oturum"], kod, pin, y["usb"])
        self.yayinla()
        if istek and istek[3]:
            self.arka_plan(lambda: self._usb_yoklama_baslat(istek[0], istek[2]))
        elif istek:
            self.arka_plan(lambda: self._yoklama_baslat(*istek[:3]))

    def _yoklama_baslat(self, oturum: int, kod: str, pin: str):
        durum_kodu, yanit = self._yoklama_istek("/ajan/yoklama/baslat", {"kod": kod, "pin": pin})
        del pin
        kapatilacak, liste = None, None
        with self.kilit:
            y = self.yoklama
            belirtec = yanit.get("belirtec") if durum_kodu == 200 and isinstance(yanit.get("belirtec"), str) else None
            if y is None or y["oturum"] != oturum or y["asama"] != "pin":
                kapatilacak = belirtec  # bu arada vazgeçildi: açılan oturum boşa kalmasın
            elif belirtec:
                liste = self._yoklama_oturum_acildi(y, yanit, oturum, belirtec)
                self.olaylar.append("Ders yoklaması oturumu açıldı.")
            else:
                y["istek"] = False
                hata = _kes(yanit.get("hata"), 200)
                if durum_kodu == 429:
                    y["bekleme_bitis"] = time.monotonic() + min(3600, max(1, _sayi(yanit.get("bekleme_sn")) or 120))
                    y["hata"] = hata or "Çok fazla hatalı deneme. Biraz bekleyip yeniden deneyin."
                elif durum_kodu == 403 and "bekleme_sn" in yanit:
                    y["hata"] = hata or "Öğretmen kodu ya da PIN hatalı."
                elif durum_kodu == 423:
                    kapatilacak = self._yoklama_ileti_ver(hata or "PIN'iniz kilitlendi. Okul idaresine başvurun.", 8)
                elif durum_kodu == 409:
                    kapatilacak = self._yoklama_ileti_ver(hata or ILETI_YOKLAMA_KAPALI)
                elif durum_kodu in (401, 403):
                    kapatilacak = self._yoklama_ileti_ver("Bu tahta sunucuda tanınmıyor; okul idaresine bildirin.")
                elif durum_kodu in (404, 405):
                    kapatilacak = self._yoklama_ileti_ver(ILETI_YOKLAMA_DESTEK_YOK)
                elif durum_kodu is None:
                    y["hata"] = "Sunucuya ulaşılamadı; yeniden deneyin."
                else:
                    y["hata"] = f"PIN doğrulanamadı (HTTP {durum_kodu})."
        self._yoklama_bitir_gonder(kapatilacak)
        self.yayinla()
        self.bildir()
        self._yoklama_sonraki(liste)

    def _yoklama_sonraki(self, is_):
        """_yoklama_oturum_acildi'nin döndürdüğü işi kilit DIŞINDA yürütür: ("liste", oturum, şube, ders) ya da
        ("oneri", oturum, şube)."""
        if is_ and is_[0] == "liste":
            self._yoklama_liste_al(*is_[1:])
        elif is_:
            self._yoklama_oneri_al(*is_[1:])

    def _yoklama_oturum_acildi(self, y: dict, yanit: dict, oturum: int, belirtec: str):
        """Sunucu oturumu açtı (kod + PIN ya da USB anahtar; çağıran kilidi tutar). Liste isteğini döndürür."""
        self._yoklama_belirtec = belirtec[:200]
        kalan = min(YOKLAMA_OTURUM_EN_UZUN_SN, max(30, _sayi(yanit.get("kalan_sn")) or 480))
        ogretmen = yanit.get("ogretmen") if isinstance(yanit.get("ogretmen"), dict) else {}
        y.update(
            asama="liste", hata="", istek=False, bitis=time.monotonic() + kalan, son_dokunma=time.monotonic(),
            bosta_sn=min(600, max(30, _sayi(yanit.get("bosta_sn")) or YOKLAMA_BOSTA_VARSAYILAN_SN)),
            ogretmen={"kod": _kes(ogretmen.get("kod"), 4), "etiket": _kes(ogretmen.get("etiket"), 60)},
        )  # fmt: skip
        # §2.3 karar tablosu, liste isteğinden ÖNCE (kod + PIN, USB + PIN ve USB PIN'siz akışta aynı yer).
        # Tahtanın önerisi (PIN'siz /oneri) ile öğretmenin program önerisi (bu yanıt) karşılaştırılır:
        #   aynı şube / yalnız biri var ve ders tek → liste doğrudan;
        #   iki farklı şube                          → liste AÇILMAZ: tahtanın şubesi seçili, öğretmeninki ★ satırında;
        #   hiçbiri                                  → seçim görünümü.
        # Eski sunucuda yanıtta öneri yoktur: bugünkü davranış (tahtanın önerisi tamsa liste).
        subeler = (y["oneri"] or {}).get("subeler") or []
        ogretmen_oneri, once = _baslat_oneri_coz(yanit, subeler)
        y["ogretmen_oneri"], y["subeler_once_ogretmen"] = ogretmen_oneri, once
        if y["sube"] and ogretmen_oneri and ogretmen_oneri["sube"] != y["sube"]:
            return None
        if y["sube"]:
            if not y["ders_no"] and ogretmen_oneri and self._ders_secilebilir(y, ogretmen_oneri["ders_no"]):
                y["ders_no"], y["ders_adaylari"] = ogretmen_oneri["ders_no"], []  # teneffüste kimlik dersi belirler
            if y["ders_no"]:
                y["istek"] = True
                return ("liste", oturum, y["sube"], y["ders_no"])
            return None
        if ogretmen_oneri:
            # Tahtanın şubesi yok: öğretmenin şubesi seçilir; ders saatleri (devresi) o şube için istenir.
            y.update(sube=ogretmen_oneri["sube"], ders_no=None, ders_adaylari=[], ders_elle=False, elle_saat="", istek=True)
            return ("oneri", oturum, y["sube"])
        return None

    @staticmethod
    def _ders_secilebilir(y: dict, ders_no) -> bool:
        return any(s["ders_no"] == ders_no and s["secilebilir"] for s in _ders_secenekleri(y["oneri"] or {}))

    def _yoklama_liste_al(self, oturum: int, sube: str, ders_no: int):
        with self.kilit:
            belirtec = self._yoklama_belirtec
        durum_kodu, yanit = self._yoklama_istek("/ajan/yoklama/liste", {"belirtec": belirtec, "sube": sube, "ders_no": ders_no})
        kapatilacak = None
        with self.kilit:
            y = self.yoklama
            if y is None or y["oturum"] != oturum or (y["sube"], y["ders_no"]) != (sube, ders_no):
                return
            y["istek"] = False
            hata = _kes(yanit.get("hata"), 200)
            if durum_kodu == 200:
                ogrenciler = _yoklama_listesi_coz(yanit.get("ogrenciler"))
                kimlikler = {o["id"] for o in ogrenciler}
                # 0.27.0 (kural 44): görevli/izinli etiketi öğrencinin kendi öğesine eklenir (yalnız bellekte).
                turler = faaliyet.liste_coz(yanit.get("faaliyet"), kimlikler)
                for o in ogrenciler:
                    if o["id"] in turler:
                        o["faaliyet"] = turler[o["id"]]
                yok = _kimlik_kumesi(yanit.get("yok"), kimlikler)
                # Geç (0.14.0): yalnız sunucu "bu ders devrenin ilk dersi" derse sunulur. Eski sunucuda anahtar
                # yoktur: geç sunulmaz, /kaydet'e gec gönderilmez.
                gec_destek = "gec_secilebilir" in yanit
                gec_secilebilir = gec_destek and yanit.get("gec_secilebilir") is True
                gec = _kimlik_kumesi(yanit.get("gec"), kimlikler) - yok if gec_secilebilir else set()
                y.update(gec=gec, gec_secilebilir=gec_secilebilir, gec_destek=gec_destek, secim_acik=False, sayfa=0,
                         gorulen_sayfalar={0}, ders_adaylari=[])  # fmt: skip
                y.update(ogrenciler=ogrenciler, yok=yok, mevcut=len(ogrenciler), liste_yuklu=True, hata="",
                         baska_yoklama=bool(yanit.get("baska_yoklama")), liste_ileti=_kes(yanit.get("ileti"), 200),
                         ders_adi=_kes(yanit.get("ders_adi"), 60), kaydet_denendi=False)  # fmt: skip
                if _sayi(yanit.get("kalan_sn")):
                    y["bitis"] = time.monotonic() + min(YOKLAMA_OTURUM_EN_UZUN_SN, _sayi(yanit.get("kalan_sn")))
            elif durum_kodu == 400:
                y["ders_no"], y["hata"] = None, hata or "Ders saatini yeniden seçin."  # seçime dön
                y["ders_elle"], y["elle_saat"] = False, ""
            elif durum_kodu in (401, 403, 409):
                kapatilacak = self._yoklama_ileti_ver(hata or "Yoklama oturumu sona erdi; PIN'i yeniden girin.")
            elif durum_kodu is None:
                y["hata"] = "Liste alınamadı: sunucuya ulaşılamadı. Ders saatine yeniden dokunun."
                y["ders_no"] = None
            else:
                y["hata"] = f"Liste alınamadı (HTTP {durum_kodu})."
                y["ders_no"] = None
        self._yoklama_bitir_gonder(kapatilacak)
        self.yayinla()

    def _yoklama_liste_birak(self, y: dict):
        y.update(ogrenciler=[], yok=set(), gec=set(), gec_secilebilir=False, gec_destek=False, mevcut=0,
                 liste_yuklu=False, liste_ileti="", baska_yoklama=False, secim_acik=False, sayfa=0,
                 gorulen_sayfalar=set())  # fmt: skip

    def _yoklama_sec(self, mesaj: dict):
        """Şube ve/veya ders saati seçimi (ekran → servis `yoklama_sec`):

        - {"secim": true}: listeden seçim görünümüne dönüş; şube, ders VE işaretler bellekte kalır.
        - {"sube": s}: yeni şube → /oneri {sube}: ders saatleri ve ders önerisi uygulanır, ders tekse liste hemen
          istenir. Seçili şubeye yeniden dokunmak (ders de seçiliyse) listeyi açar.
        - {"ders_no": n}: elle ders seçimi; şube seçiliyse liste istenir. {"ders_no": null}: ders seçimi kalkar.
        Hiçbir şube ya da ders programa göre kapatılmaz (program yalnız ön seçimdir)."""
        oneri_iste, liste_iste = None, None
        with self.kilit:
            y = self.yoklama
            if y is None or y["asama"] != "liste" or y["istek"] or not self._yoklama_belirtec:
                return
            y["son_dokunma"] = time.monotonic()
            oneri = y["oneri"] or {}
            onceki = (y["sube"], y["ders_no"])
            sube_degisti, dokunuldu = False, False
            if mesaj.get("secim") is True:
                if y["liste_yuklu"]:
                    y["secim_acik"] = True
                y["hata"] = ""
            if "sube" in mesaj:
                s = mesaj.get("sube")
                if isinstance(s, str) and s and (not oneri.get("subeler") or s in oneri["subeler"]):
                    dokunuldu = True
                    if s[:16] != y["sube"]:
                        y["sube"], sube_degisti = s[:16], True
            if "ders_no" in mesaj and not sube_degisti:
                d = mesaj.get("ders_no")
                secenek = next((x for x in _ders_secenekleri(oneri) if x["ders_no"] == d and x["secilebilir"]), None)
                if d is None:
                    self._yoklama_liste_birak(y)
                    y.update(ders_no=None, ders_elle=False, elle_saat="", hata="")
                    dokunuldu = False
                elif _tamsayi_mi(d) and secenek:
                    y.update(ders_no=d, ders_elle=True, elle_saat=secenek["baslangic"], ders_adaylari=[])
                    dokunuldu = True
                else:
                    dokunuldu = False
            if sube_degisti:
                self._yoklama_liste_birak(y)
                y.update(hata="", istek=True, ders_adaylari=[])
                if not y["ders_elle"]:
                    y["ders_no"] = None
                oneri_iste = (y["oturum"], y["sube"])
            elif dokunuldu and y["sube"] and y["ders_no"]:
                if y["liste_yuklu"] and onceki == (y["sube"], y["ders_no"]):
                    y["secim_acik"] = False  # aynı şube ve ders: bellekteki liste işaretleriyle geri gelir
                else:
                    self._yoklama_liste_birak(y)
                    y.update(hata="", istek=True)
                    liste_iste = (y["oturum"], y["sube"], y["ders_no"])
        self.yayinla()
        if oneri_iste:
            self.arka_plan(lambda: self._yoklama_oneri_al(*oneri_iste))
        if liste_iste:
            self.arka_plan(lambda: self._yoklama_liste_al(*liste_iste))

    @staticmethod
    def _yoklama_liste_acik(y) -> bool:
        return y is not None and y["asama"] == "liste" and y["liste_yuklu"] and not y["secim_acik"]

    def _yoklama_isaret(self, kimlik):
        """Öğrenciye dokunuş: var → yok → (yalnız devrenin ilk dersinde) geç → var. Ekran aynı saf işlevle
        (`yoklama.sonraki_durum`) hemen çizer; burası doğrunun kaynağıdır."""
        with self.kilit:
            y = self.yoklama
            if not self._yoklama_liste_acik(y) or not _tamsayi_mi(kimlik):
                return
            if not any(o["id"] == kimlik for o in y["ogrenciler"]):
                return
            y["son_dokunma"] = time.monotonic()
            durum = "yok" if kimlik in y["yok"] else "gec" if kimlik in y["gec"] else "var"
            yeni = sonraki_durum(durum, y["gec_secilebilir"])
            y["yok"].discard(kimlik)
            y["gec"].discard(kimlik)
            if yeni != "var":
                y[yeni].add(kimlik)
        self.yayinla()

    def _yoklama_temizle(self):
        """[Temizle]: bütün sayfalardaki yok ve geç işaretleri kalkar (liste ve görülen sayfalar kalır)."""
        with self.kilit:
            y = self.yoklama
            if not self._yoklama_liste_acik(y):
                return
            y.update(yok=set(), gec=set(), son_dokunma=time.monotonic())
        self.yayinla()

    def _yoklama_sayfa(self, yon):
        """56'dan kalabalık listede sayfa değiştirir; işaretler korunur, görülen sayfalar tutulur."""
        with self.kilit:
            y = self.yoklama
            if not self._yoklama_liste_acik(y) or not _tamsayi_mi(yon) or yon not in (-1, 1):
                return
            y["son_dokunma"] = time.monotonic()
            y["sayfa"] = max(0, min(sayfa_sayisi(len(y["ogrenciler"])) - 1, y["sayfa"] + yon))
            y["gorulen_sayfalar"].add(y["sayfa"])
        self.yayinla()

    @staticmethod
    def _yoklama_tum_sayfalar_goruldu(y: dict) -> bool:
        return len(y["gorulen_sayfalar"]) >= sayfa_sayisi(len(y["ogrenciler"]))

    def _yoklama_asama(self, eski: str, yeni: str):
        """Kaydet (liste → onay) ve Geri (onay → liste). Görülmeyen sayfa varken onaya geçilmez: o sayfadaki
        öğrenciler bakılmadan "var" sayılmasın."""
        with self.kilit:
            y = self.yoklama
            if y is None or y["asama"] != eski or y["istek"]:
                return
            if yeni == "onay" and not (y["liste_yuklu"] and y["ogrenciler"] and not y["secim_acik"]
                                       and self._yoklama_tum_sayfalar_goruldu(y)):  # fmt: skip
                return
            y.update(asama=yeni, son_dokunma=time.monotonic(), hata="")
        self.yayinla()

    def _yoklama_onayla(self):
        with self.kilit:
            y = self.yoklama
            if y is None or y["asama"] != "onay" or y["istek"] or not self._yoklama_belirtec:
                return
            y.update(asama="kaydediliyor", istek=True, hata="", son_dokunma=time.monotonic())
            # Eski sunucuya (geç'i bilmiyor) gec anahtarı HİÇ gitmez; yenisine boş liste dahil her zaman gider.
            gec = sorted(y["gec"] - y["yok"]) if y["gec_destek"] else None
            istek = (y["oturum"], self._yoklama_belirtec, y["sube"], y["ders_no"], sorted(y["yok"]), gec)
        self.yayinla()
        self.arka_plan(lambda: self._yoklama_kaydet_gonder(*istek))

    def _yoklama_kaydet_gonder(self, oturum: int, belirtec: str, sube: str, ders_no: int, yok: list[int],
                               gec: list[int] | None = None):  # fmt: skip
        govde = {"belirtec": belirtec, "sube": sube, "ders_no": ders_no, "yok": yok}
        if gec is not None:
            govde["gec"] = gec
        durum_kodu, yanit = self._yoklama_istek("/ajan/yoklama/kaydet", govde)
        kapatilacak = None
        with self.kilit:
            y = self.yoklama
            if y is None or y["oturum"] != oturum:
                return
            y["istek"] = False
            hata = _kes(yanit.get("hata"), 200)
            if durum_kodu == 200:
                n = _sayi(yanit.get("yok_sayisi")) if "yok_sayisi" in yanit else len(yok)
                self._yoklama_belirtec = None  # sunucu kaydet sonrası oturumu kapattı (tek seferlik)
                m = (_sayi(yanit.get("gec_sayisi")) if "gec_sayisi" in yanit else len(gec)) if gec is not None else 0
                if gec is None:  # eski sunucu: eski ileti
                    ileti = f"Kaydedildi: {n} öğrenci yok." if n else "Kaydedildi: bütün öğrenciler derste."
                else:
                    ileti = f"Kaydedildi: {n} yok, {m} geç." if n or m else "Kaydedildi: bütün öğrenciler derste."
                self._yoklama_ileti_ver(ileti, YOKLAMA_KAYDEDILDI_SN)
                # Günlüğe yalnız sayı: ad, numara, şube yok.
                self.olaylar.append(f"Ders yoklaması tahtadan kaydedildi ({n} yok, {m} geç)." if gec is not None
                                    else f"Ders yoklaması tahtadan kaydedildi ({n} yok).")  # fmt: skip
            elif durum_kodu == 401 and y["kaydet_denendi"]:
                # Önceki deneme sunucuya ulaşıp yanıtı yitirmiş olabilir; belirteç o anda silinmişti.
                kapatilacak = self._yoklama_ileti_ver("Yoklama kaydedilmiş olabilir; panelde kontrol edilir.", 8)
            elif durum_kodu in (400, 401, 403, 409):
                kapatilacak = self._yoklama_ileti_ver(hata or "Yoklama kaydedilemedi; PIN'i yeniden girin.", 8)
            else:
                # Ağ hatası: liste ve işaretler bellekte kalır, süre işlemeye devam eder.
                y.update(asama="onay", hata="Kaydedilemedi; yeniden deneyin.", kaydet_denendi=True)
        self._yoklama_bitir_gonder(kapatilacak)
        self.yayinla()
        self.bildir()

    def _yoklama_denetle(self):
        """Bekçi (1 sn): süre, dokunulmama, ileti süresi, sınav ve ayar değişikliği."""
        kapatilacak, degisti = None, False
        with self.kilit:
            y = self.yoklama
            if y is None:
                return
            simdi = time.monotonic()
            if y["asama"] == "ileti":
                if y["ileti_bitis"] is None or simdi >= y["ileti_bitis"]:
                    self.yoklama, degisti = None, True
            elif self._sinav_aktif() is not None:
                kapatilacak, degisti = self._yoklama_ileti_ver(ILETI_YOKLAMA_SINAV), True
            elif self.yoklama_etkin is False:
                kapatilacak, degisti = self._yoklama_ileti_ver(ILETI_YOKLAMA_KAPALI), True
            elif y["bitis"] is not None and simdi >= y["bitis"]:
                kapatilacak, degisti = self._yoklama_kapat(), True  # sessizce kapanır
            elif not y["istek"] and y["asama"] in ("pin", "liste", "onay") and simdi - y["son_dokunma"] >= (
                y["bosta_sn"] if self._yoklama_belirtec else YOKLAMA_PIN_BOSTA_SN
            ):
                kapatilacak, degisti = self._yoklama_kapat(), True
            else:
                uyari = y["bitis"] is not None and y["bitis"] - simdi <= YOKLAMA_UYARI_SN
                if uyari != y["uyari_son"]:
                    y["uyari_son"], degisti = uyari, True
                if y["bekleme_bitis"] and simdi >= y["bekleme_bitis"]:
                    y["bekleme_bitis"], degisti = 0.0, True
                    if y["hata"].startswith("Çok fazla hatalı deneme"):
                        y["hata"] = ""
        self._yoklama_bitir_gonder(kapatilacak)
        if degisti:
            self.yayinla()
            self.bildir()

    def _yoklama_gorunumu(self) -> dict | None:
        """Ekran yardımcısına giden yoklama görünümü (çağıran kilidi tutar). Belirteç GİRMEZ.
        Liste ve işaretler yalnız PIN sonrası ve liste sayfalarında doludur (M3)."""
        y = self.yoklama
        if y is None:
            return None
        simdi = time.monotonic()
        oneri = y["oneri"] or {}
        oturumlu = self._yoklama_belirtec is not None
        liste = y["asama"] in ("liste", "onay", "kaydediliyor") and y["liste_yuklu"] and oturumlu and not y["secim_acik"]
        secenekler = _ders_secenekleri(oneri)
        # ★ satırı: tahtanın şubeleri önce; öğretmenin bugünkü şubeleri YALNIZ belirteç varken (PIN/USB sonrası).
        once = list(y["subeler_once"])
        for s in y["subeler_once_ogretmen"] if oturumlu and y["asama"] not in ("yukleniyor", "pin") else []:
            if s not in once:
                once.append(s)
        n = len(y["ogrenciler"]) if liste else 0
        saat = next((s for s in secenekler if s["ders_no"] == y["ders_no"]), None)
        return {
            "asama": y["asama"],
            "oturum": y["oturum"],
            "tarih_yazi": oneri.get("tarih_yazi", ""),
            "ogretmen": dict(y["ogretmen"]) if y["ogretmen"] else None,
            "sube": y["sube"],
            "ders_no": y["ders_no"],
            "ders_adi": y["ders_adi"],
            "ders_metni": saat["metin"] if saat else (f"{y['ders_no']}. ders" if y["ders_no"] else ""),
            "ders_saatleri": secenekler,
            "subeler": list(oneri.get("subeler") or []),
            "liste_yuklu": liste,
            "ogrenciler": [dict(o) for o in y["ogrenciler"]] if liste else [],
            "yok": sorted(y["yok"]) if liste else [],
            "gec": sorted(y["gec"]) if liste else [],
            "gec_secilebilir": y["gec_secilebilir"] if liste else False,
            "subeler_once": once[:YOKLAMA_SUBELER_ONCE_SINIRI],
            "ders_adaylari": list(y["ders_adaylari"]),
            "devre_adi": oneri.get("devre_adi", ""),
            "simdiki_ders_no": oneri.get("simdiki_ders_no"),
            "simdiki_bitti": bool(oneri.get("simdiki_bitti")),
            "sayfa": y["sayfa"] if liste else 0,
            "sayfa_sayisi": sayfa_sayisi(n),
            "tum_sayfalar_goruldu": self._yoklama_tum_sayfalar_goruldu(y) if liste else False,
            "mevcut": y["mevcut"] if liste else 0,
            "baska_yoklama": y["baska_yoklama"] if liste else False,
            "liste_ileti": y["liste_ileti"] if liste else "",
            "kalan": max(0, int(y["bitis"] - simdi)) if y["bitis"] is not None else None,
            "uyari": y["bitis"] is not None and y["bitis"] - simdi <= YOKLAMA_UYARI_SN,
            "ileti": y["ileti"] if y["asama"] == "ileti" else "",
            "hata": y["hata"],
            "bekleme": max(0, int(y["bekleme_bitis"] - simdi + 0.999)) if y["bekleme_bitis"] else 0,
            "istek": y["istek"],
            # USB anahtar (0.11.0): "usb" ise PIN sayfasında öğretmen kodu sorulmaz (yalnız PIN).
            "pin_kipi": "usb" if y.get("usb") else "",
            "usb_etiket": usb_anahtar.sahip_metni(self.usb) if y.get("usb") else "",
        }

    # ---- USB anahtar (0.11.0) -------------------------------------------------------------
    # Akış: izleme (yalnız ayar açıkken) → yeni bağlamanın kökünde anahtar dosyası → parmak izi denetimi →
    # /ajan/usb/tani → "tanındı" (gizli bellekte, en çok TANI_OMRU_SN). Yoklama ve kilit açma DOKUNUŞLA başlar;
    # takılınca yalnız küçük bir bildirim çıkar. Bellek çıkarılınca gizli silinir, açık yoklama listesi kalır.
    def _usb_izlemeyi_ayarla(self, etkin) -> bool:
        """Sunucunun `ayar.usb_anahtar.etkin` bayrağı (None: alan yok = eski sunucu). Değiştiyse True."""
        baslat = None
        with self.kilit:
            if etkin == self.usb_etkin:
                return False
            self.usb_etkin = etkin
            if etkin and self._usb_izleme is None:
                baslat = threading.Event()
                self._usb_izleme = {"dur": baslat}
            elif not etkin and self._usb_izleme is not None:
                self._usb_izleme["dur"].set()
                self._usb_izleme = None
                self._usb_izleme_durumu = "kapali"
                self._usb_gorulen.clear()
                self._usb_baglama = None
                self._usb_istek_no += 1
                self._usb_sifirla()  # açık yoklama oturumu sürer (belirteç ayrı yetkidir)
        if baslat is not None:
            self.arka_plan_surekli(lambda: self._usb_izle(baslat))
        return True

    def arka_plan_surekli(self, is_):
        """Uzun süren iş (izleme döngüsü) her zaman ayrı iş parçacığında çalışır (testler `_usb_tara` çağırır)."""
        threading.Thread(target=is_, daemon=True).start()

    def _usb_izle(self, dur: threading.Event):
        izleyici = self.usb_izleyici_kur()
        with self.kilit:
            if self._usb_izleme is None or self._usb_izleme["dur"] is not dur:
                if izleyici is not None:
                    izleyici.kapat()
                return
            self._usb_izleme_durumu = "izleniyor" if izleyici is not None else "desteklenmiyor"
        if izleyici is None:
            gunluk.info("USB anahtar: bağlama noktaları izlenemiyor (desteklenmiyor).")
            return
        gunluk.info("USB anahtar: bağlama noktaları izleniyor.")
        try:
            while not dur.is_set() and not self.dur.is_set():
                try:
                    self._usb_tara(izleyici.oku())
                except Exception as hata:  # izleme hiçbir koşulda servisi düşürmez; yol/içerik günlüğe yazılmaz
                    gunluk.warning("USB anahtar izleme turu başarısız: %s", type(hata).__name__)
                izleyici.bekle(usb_anahtar.IZLEME_ZAMAN_ASIMI_SN)
        finally:
            izleyici.kapat()

    def _usb_sifirla(self, durum: str = "yok", ileti: str = "", ileti_sn: float | None = None):
        """Anahtar durumunu sıfırlar ve gizli değeri bellekten atar (çağıran kilidi tutar)."""
        self._usb_gizli = None
        self._usb_pin = None
        self.usb = _usb_bos(durum, ileti, time.monotonic() + ileti_sn if ileti_sn else None)

    def _usb_bildirim(self):
        """Ekranda küçük bildirim (tanındı/reddedildi). Yeni numara gelmedikçe kapanan bildirim yeniden açılmaz."""
        self._usb_bildirim_no += 1

    def _usb_tara(self, mountinfo: str):
        """Bir izleme turu: takılı bellekleri bulur, çıkarılanı düşürür, yeni bağlamanın kökündeki anahtarı okur."""
        adaylar, elenen = sistem.cikarilabilir_baglamalar(mountinfo)
        kimlikler = {a["kimlik"] for a in adaylar}
        kapatilacak, degisti = None, False
        with self.kilit:
            if self._usb_izleme is None:
                return
            self._usb_tani.update(takili=len(adaylar), elenen=dict(elenen))
            self._usb_gorulen &= kimlikler
            if self._usb_baglama is not None and self._usb_baglama not in kimlikler:
                kapatilacak, degisti = self._usb_cikarildi(), True
            yeniler = [a for a in adaylar if a["kimlik"] not in self._usb_gorulen]
            self._usb_gorulen |= {a["kimlik"] for a in yeniler}
        bulunan = []
        for baglama in yeniler:
            veri = sistem.anahtar_oku(baglama)
            if isinstance(veri, sistem.Red):
                with self.kilit:
                    self._usb_tani["son_okuma"] = veri.neden
                continue
            try:
                bulunan.append((baglama["kimlik"], usb_anahtar.dosya_coz(veri)))
                sonuc = "bulundu"
            except usb_anahtar.DosyaHatasi as hata:
                sonuc = "surum" if hata.neden == "surum" else "bicim"
            del veri
            with self.kilit:
                self._usb_tani["son_okuma"] = sonuc
                if sonuc == "surum" and self.usb["durum"] in ("yok", "cikarildi", "suresi_doldu"):
                    self._usb_baglama = baglama["kimlik"]
                    self._usb_sifirla("reddedildi", usb_anahtar.ILETI_SURUM)
                    self._usb_bildirim()
                    degisti = True
        tani_iste = False
        for baglama_kimlik, dosya in bulunan:
            with self.kilit:
                if self.usb["durum"] in ("okunuyor", "tanindi", "cevrimdisi") and self._usb_baglama is not None:
                    # İlk tanınan geçerlidir; ötekiler yok sayılır (gizli değerleri hiç saklanmaz).
                    self.usb.update(ileti=usb_anahtar.ILETI_BIRDEN_COK, ileti_bitis=time.monotonic() + USB_ILETI_SN)
                    self._usb_bildirim()
                    degisti = True
                    continue
                self._usb_baglama = baglama_kimlik
                self._usb_istek_no += 1
                if not usb_anahtar.sunucu_uyar_mi(dosya["sunucu"], self.yapi.get("parmak_izi", "")):
                    # Başka bir sunucunun anahtarı: gizli değer hiçbir yere gönderilmez.
                    self._usb_sifirla("yabanci", usb_anahtar.ILETI_YABANCI)
                    self._usb_tani["son_dogrulama"] = "başka sunucunun anahtarı"
                    self._usb_bildirim()
                    degisti = True
                    continue
                self._usb_sifirla("okunuyor")
                self._usb_gizli = (dosya["kimlik"], dosya["gizli"])
                tani_iste = True
            del dosya
        self._yoklama_bitir_gonder(kapatilacak)
        if tani_iste:
            self._usb_tani_iste()
        elif degisti:
            self.yayinla()

    def _usb_cikarildi(self):
        """Bellek çıkarıldı (çağıran kilidi tutar): gizli silinir; PIN bekleyen USB'li yoklama ve kilit açma
        PIN sayfası kapanır (PIN bellek olmadan girilmesin). Açık yoklama listesi KALIR. Kapatılacak belirteci döndürür."""
        kapatilacak = None
        y = self.yoklama
        if y is not None and y.get("usb") and y["asama"] in ("yukleniyor", "pin"):
            kapatilacak = self._yoklama_ileti_ver(usb_anahtar.ILETI_CIKARILDI)
        self._usb_baglama = None
        self._usb_istek_no += 1
        self._usb_kilit_suruyor = False
        self._usb_sifirla("cikarildi", usb_anahtar.ILETI_CIKARILDI, USB_CIKARILDI_SN)
        return kapatilacak

    def _usb_tani_iste(self):
        """Okunan anahtarı sunucuda doğrular (arka planda). Sunucuya ulaşılamıyorsa "cevrimdisi"."""
        istek = None
        with self.kilit:
            gizli = self._usb_gizli
            if gizli is None:
                return
            if self.istemci is None or not self.kayitli() or self.cevrimdisi():
                ileti = usb_anahtar.ILETI_KAYITSIZ if not self.kayitli() else usb_anahtar.ILETI_CEVRIMDISI
                if self.usb["durum"] != "cevrimdisi":
                    self._usb_bildirim()
                self.usb.update(durum="cevrimdisi", ileti=ileti)
                self._usb_tani["son_dogrulama"] = "sunucuya ulaşılamadı"
            else:
                self._usb_istek_no += 1
                self.usb["durum"] = "okunuyor"
                istek = (self._usb_istek_no, gizli)
        self.yayinla()
        if istek:
            self.arka_plan(lambda: self._usb_tani_gonder(*istek))

    def _usb_tani_gonder(self, no: int, gizli: tuple[str, str]):
        kod, yanit = self._yoklama_istek("/ajan/usb/tani", {"kimlik": gizli[0], "gizli": gizli[1]})
        with self.kilit:
            if no != self._usb_istek_no or self._usb_gizli != gizli:
                return  # bu arada bellek çıkarıldı ya da başka anahtar geldi
            anahtar = yanit.get("anahtar")
            if kod == 200 and isinstance(anahtar, dict):
                tur = "idare" if anahtar.get("tur") == "idare" else "ogretmen"
                omur = min(usb_anahtar.TANI_OMRU_SN, max(10, _sayi(yanit.get("omur_sn")) or usb_anahtar.TANI_OMRU_SN))
                izinler = yanit.get("izinler") if isinstance(yanit.get("izinler"), list) else []
                if self.usb["ileti_bitis"] is None:
                    self.usb["ileti"] = ""  # "sunucuya ulaşılamıyor" gibi durum iletisi kalkar; süreli ileti kalır
                self.usb.update(
                    durum="tanindi", tur=tur, etiket=_kes(anahtar.get("etiket"), 60),
                    kod=_kes(anahtar.get("kod"), 4) if tur == "ogretmen" else "", pin_gerek=bool(yanit.get("pin_gerek")),
                    izinler=[i for i in ("yoklama", "kilit_ac") if i in izinler], omur_bitis=time.monotonic() + omur,
                )  # fmt: skip
                self._usb_tani["son_dogrulama"] = f"tanındı ({'idare' if tur == 'idare' else 'öğretmen'} anahtarı)"
                self._usb_bildirim()
            elif kod is None:
                if self.usb.get("yeniden"):
                    self._usb_gizli = None  # bir kez yeniden denendi; çıkarıp takınca yeniden okunur
                self.usb.update(durum="cevrimdisi", ileti=usb_anahtar.ILETI_CEVRIMDISI)
                self._usb_tani["son_dogrulama"] = "sunucuya ulaşılamadı"
                self._usb_bildirim()
            else:
                self._usb_reddet(kod, yanit)
        self.yayinla()

    def _usb_reddet(self, kod, yanit: dict) -> str:
        """Sunucu anahtarı reddetti (çağıran kilidi tutar): gizli silinir, ileti verilir. İletiyi döndürür."""
        neden = yanit.get("neden") if isinstance(yanit.get("neden"), str) else ""
        if kod == 401:
            ileti = usb_anahtar.ILETI_TANINMIYOR
        else:
            ileti = _kes(yanit.get("hata"), 200) or usb_anahtar.NEDEN_ILETISI.get(neden) or f"USB anahtar doğrulanamadı (HTTP {kod})."
        self._usb_tani["son_dogrulama"] = {"iptal": "iptal edilmiş", "kilitli": "kilitli"}.get(neden, "geçersiz")
        self._usb_sifirla("reddedildi", ileti)
        self._usb_bildirim()
        return ileti

    def _usb_denetle(self):
        """Bekçi (1 sn): tanıma ömrü, ileti süresi, kilit açma PIN sayfasının durumu, çevrimdışı tanımanın yeniden denenmesi."""
        degisti, yeniden = False, False
        with self.kilit:
            u, simdi = self.usb, time.monotonic()
            if u["durum"] == "tanindi" and u["omur_bitis"] is not None and simdi >= u["omur_bitis"]:
                # Unutulan bellek kalıcı yetki bırakmaz; ileti yalnız bir dokunuşta gösterilir.
                self._usb_sifirla("suresi_doldu")
                self._usb_tani["son_dogrulama"] = "süresi doldu"
                degisti = True
            if u["ileti_bitis"] is not None and simdi >= u["ileti_bitis"]:
                u.update(ileti="", ileti_bitis=None)
                if u["durum"] == "cikarildi":
                    u["durum"] = "yok"
                degisti = True
            p = self._usb_pin
            if p is not None:
                bosta = not p["istek"] and not p["bekleme_bitis"] and simdi - p["son_dokunma"] >= USB_PIN_BOSTA_SN
                if not self._usb_kilit_acilabilir() or bosta:
                    self._usb_pin, degisti = None, True
                elif p["bekleme_bitis"]:
                    degisti = True  # kalan süre ekranda sayar
                    if simdi >= p["bekleme_bitis"]:
                        p.update(bekleme_bitis=0.0, hata="", son_dokunma=simdi)
            if (u["durum"] == "cevrimdisi" and self._usb_gizli is not None and not u.get("yeniden")
                    and self.istemci is not None and self.kayitli() and not self.cevrimdisi()):  # fmt: skip
                u["yeniden"], yeniden = True, True
        if yeniden:
            self._usb_tani_iste()
        elif degisti:
            self.yayinla()

    def _usb_kilit_acilabilir(self) -> bool:
        """"USB anahtarla aç" geçerli mi (çağıran kilidi tutar): tahta kilitli, sınav ve acil yok, anahtar tanınmış ve izinli."""
        return (
            self.kilitli and self._usb_gizli is not None and self.usb["durum"] == "tanindi"
            and "kilit_ac" in self.usb["izinler"] and self._sinav_aktif() is None
            and not (self.acil is not None and self.acil["bitis"] > time.time())
        )  # fmt: skip

    def _usb_kilit_iste(self):
        """Kilit ekranındaki "USB anahtarla aç": PIN gerekiyorsa PIN sayfası, değilse sunucuya onay isteği."""
        gonder = None
        with self.kilit:
            if self._usb_kilit_acilabilir() and not self._usb_kilit_suruyor and self._usb_pin is None:
                if self.usb["pin_gerek"]:
                    self._usb_pin = {"hata": "", "istek": False, "bekleme_bitis": 0.0, "son_dokunma": time.monotonic()}
                else:
                    self._usb_kilit_suruyor = True
                    gonder = self._usb_gizli
        self.yayinla()
        if gonder:
            self.arka_plan(lambda: self._usb_kilit_gonder(gonder, None))

    def _usb_pin_gir(self, pin):
        """usb-pin sayfasından PIN (yalnız sayfa açıkken). PIN saklanmaz, günlüğe yazılmaz."""
        pin = "".join(c for c in str(pin) if c in RAKAMLAR)[:7]
        gonder = None
        with self.kilit:
            p = self._usb_pin
            if p is None or p["istek"] or not self._usb_kilit_acilabilir():
                return
            simdi = time.monotonic()
            p["son_dokunma"] = simdi
            if simdi < p["bekleme_bitis"]:
                p["hata"] = f"Çok fazla hatalı deneme. {int(p['bekleme_bitis'] - simdi) + 1} saniye bekleyin."
            elif len(pin) != 6:
                p["hata"] = "PIN 6 hanelidir."
            else:
                p.update(istek=True, hata="")
                gonder = self._usb_gizli
        self.yayinla()
        if gonder:
            self.arka_plan(lambda: self._usb_kilit_gonder(gonder, pin))

    def _usb_kilit_gonder(self, gizli: tuple[str, str], pin):
        govde = {"kimlik": gizli[0], "gizli": gizli[1]}
        if pin:
            govde["pin"] = pin
        kod, yanit = self._yoklama_istek("/ajan/usb/kilit_ac", govde)
        del govde, pin
        with self.kilit:
            self._usb_kilit_suruyor = False
            p = self._usb_pin
            if p is not None:
                p["istek"] = False
            neden = yanit.get("neden") if isinstance(yanit.get("neden"), str) else ""
            hata = _kes(yanit.get("hata"), 200)
            if self._usb_gizli != gizli:
                pass  # bu arada bellek çıkarıldı: kilit açılmaz
            elif kod == 200 and yanit.get("tamam") is True:
                self._usb_pin = None
                if self._usb_kilit_acilabilir():
                    program = self._program_kilidi()
                    self._kilit_birak()
                    self.hatali_deneme = 0
                    self.olaylar.append(
                        "Program kilidi tahtadan USB anahtarla açıldı." if program else "Kilit tahtadan USB anahtarla açıldı."
                    )
                    self._kaydet()
            elif kod == 403 and neden == "pin_gerek":
                self.usb["pin_gerek"] = True  # ayar bu arada değişti
                self._usb_pin = {"hata": "", "istek": False, "bekleme_bitis": 0.0, "son_dokunma": time.monotonic()}
            elif kod == 403 and neden == "pin" and p is not None:
                p["hata"] = hata or usb_anahtar.ILETI_PIN_HATALI
            elif kod == 429 and neden == "bekle" and p is not None:
                p["bekleme_bitis"] = time.monotonic() + min(3600, max(1, _sayi(yanit.get("bekleme_sn")) or 120))
                p["hata"] = hata or "Çok fazla hatalı deneme. Biraz bekleyip yeniden deneyin."
            elif kod is None:
                if p is not None:
                    p["hata"] = "Sunucuya ulaşılamadı; yeniden deneyin."
                else:
                    self.usb.update(ileti=usb_anahtar.ILETI_CEVRIMDISI, ileti_bitis=time.monotonic() + USB_ILETI_SN)
            elif kod in (401, 403, 410, 423):
                self._usb_reddet(kod, yanit)
            else:  # 409 (kilit açma kapalı, sınav, özellik kapalı), 429 (tahta sınırı)
                self._usb_pin = None
                if neden == "kilit_kapali":
                    self.usb["izinler"] = [i for i in self.usb["izinler"] if i != "kilit_ac"]
                self.usb.update(ileti=hata or usb_anahtar.NEDEN_ILETISI.get(neden, ""), ileti_bitis=time.monotonic() + USB_ILETI_SN)
        self.yayinla()
        self.bildir()

    # ---- telefon kodu (0.31.0, kural 48) -----------------------------------------------------
    def _telefon_isle(self, veri) -> bool:
        """`ayar.telefon_kodu` (durum tabanlı; alan yoksa kapalı). Değiştiyse True."""
        veri = veri if isinstance(veri, dict) else {}
        etkin = veri.get("etkin") is True
        yeni = {"etkin": etkin, "kilit_acar": etkin and veri.get("kilit_acar") is True}
        with self.kilit:
            if yeni == self.telefon:
                return False
            self.telefon = yeni
            if not etkin:
                self._telefon_devam = None
            if not yeni["kilit_acar"]:
                self._telefon_pin = None
        return True

    def _telefon_acilabilir(self) -> bool:
        """Kilit telefon koduyla açılabilir mi (çağıran kilidi tutar)? Kod sunucuda doğrulanır: çevrimdışıyken hayır."""
        return (
            self.kilitli and self.telefon["kilit_acar"] and self._sinav_aktif() is None
            and not (self.acil is not None and self.acil["bitis"] > time.time())
            and self.istemci is not None and self.kayitli() and not self.cevrimdisi()
        )  # fmt: skip

    def _telefon_devam_gecerli(self) -> bool:
        return self._telefon_devam is not None and not self.kilitli and time.monotonic() < self._telefon_devam[1]

    def _telefon_iste(self):
        """Kilit ekranındaki "Telefon koduyla aç": kod sayfasını açar."""
        with self.kilit:
            if self._telefon_acilabilir() and self._telefon_pin is None:
                self._usb_pin = None
                self._telefon_pin = {"hata": "", "istek": False, "bekleme_bitis": 0.0, "son_dokunma": time.monotonic()}
        self.yayinla()

    def _telefon_kod_gir(self, kod, pin):
        """Kod sayfasından öğretmen kodu + telefon kodu (yalnız sayfa açıkken). Saklanmaz, günlüğe yazılmaz."""
        kod = "".join(c for c in str(kod) if c in RAKAMLAR)[:4]
        pin = "".join(c for c in str(pin) if c in RAKAMLAR)[:7]
        gonder = False
        with self.kilit:
            p = self._telefon_pin
            if p is None or p["istek"] or not self._telefon_acilabilir():
                return
            simdi = time.monotonic()
            p["son_dokunma"] = simdi
            if simdi < p["bekleme_bitis"]:
                p["hata"] = f"Çok fazla hatalı deneme. {int(p['bekleme_bitis'] - simdi) + 1} saniye bekleyin."
            elif len(kod) != 3:
                p["hata"] = "Öğretmen kodu 3 hanelidir."
            elif len(pin) != 6:
                p["hata"] = "Telefon kodu 6 hanelidir."
            else:
                p.update(istek=True, hata="")
                gonder = True
        self.yayinla()
        if gonder:
            self.arka_plan(lambda: self._telefon_kilit_gonder(p, kod, pin))

    def _telefon_kilit_gonder(self, sayfa: dict, kod: str, pin: str):
        durum_kodu, yanit = self._yoklama_istek("/ajan/telefon/kilit_ac", {"kod": kod, "pin": pin})
        del pin
        with self.kilit:
            sayfa["istek"] = False
            hata = _kes(yanit.get("hata"), 200)
            if self._telefon_pin is not sayfa:
                pass  # bu arada vazgeçildi ya da kilit başka yoldan değişti: kilit açılmaz
            elif durum_kodu == 200 and yanit.get("tamam") is True:
                self._telefon_pin = None
                if self._telefon_acilabilir():
                    program = self._program_kilidi()
                    self._kilit_birak()
                    self.hatali_deneme = 0
                    self.olaylar.append(
                        "Program kilidi tahtadan telefon koduyla açıldı." if program else "Kilit tahtadan telefon koduyla açıldı."
                    )
                    devam = yanit.get("devam")
                    if isinstance(devam, str) and devam:
                        sure = min(TELEFON_DEVAM_EN_UZUN_SN, max(0, _sayi(yanit.get("devam_sn"))))
                        self._telefon_devam = (devam[:200], time.monotonic() + sure)
                    self._kaydet()
            elif durum_kodu is None:
                sayfa["hata"] = "Sunucuya ulaşılamadı; yeniden deneyin."
            elif durum_kodu == 429:
                sayfa["bekleme_bitis"] = time.monotonic() + min(3600, max(1, _sayi(yanit.get("bekleme_sn")) or 120))
                sayfa["hata"] = hata or "Çok fazla hatalı deneme. Biraz bekleyip yeniden deneyin."
            elif durum_kodu in (404, 405):
                sayfa["hata"] = "Sunucu telefon kodunu desteklemiyor; okul idaresine bildirin."
            else:
                sayfa["hata"] = hata or f"Kod doğrulanamadı (HTTP {durum_kodu})."
        self.yayinla()
        self.bildir()

    def _telefon_yoklama_baslat(self, oturum: int, devam: str):
        """Kilidi telefonla açan öğretmenin yoklama oturumu; süresi dolmuşsa olağan PIN sayfasına düşer."""
        durum_kodu, yanit = self._yoklama_istek("/ajan/telefon/yoklama", {"devam": devam})
        kapatilacak, liste = None, None
        with self.kilit:
            y = self.yoklama
            belirtec = yanit.get("belirtec") if durum_kodu == 200 and isinstance(yanit.get("belirtec"), str) else None
            if y is None or y["oturum"] != oturum or y["asama"] != "yukleniyor":
                kapatilacak = belirtec
            elif belirtec:
                liste = self._yoklama_oturum_acildi(y, yanit, oturum, belirtec)
                self.olaylar.append("Ders yoklaması oturumu açıldı.")
            elif durum_kodu == 409:
                kapatilacak = self._yoklama_ileti_ver(_kes(yanit.get("hata"), 200) or ILETI_YOKLAMA_KAPALI)
            else:
                y.update(asama="pin", istek=False, hata="", son_dokunma=time.monotonic())
        self._yoklama_bitir_gonder(kapatilacak)
        self.yayinla()
        self.bildir()
        self._yoklama_sonraki(liste)

    def _telefon_denetle(self):
        """Bekçi (1 sn): kod sayfası boşta kalınca kapanır, bekleme biter; yoklamaya geçiş hakkı kilitlenince düşer."""
        degisti = False
        with self.kilit:
            simdi, p = time.monotonic(), self._telefon_pin
            if self._telefon_devam is not None and not self._telefon_devam_gecerli():
                self._telefon_devam = None
            if p is not None:
                bosta = not p["istek"] and not p["bekleme_bitis"] and simdi - p["son_dokunma"] >= TELEFON_PIN_BOSTA_SN
                if not self._telefon_acilabilir() or bosta:
                    self._telefon_pin, degisti = None, True
                elif p["bekleme_bitis"]:
                    # Bekleme boyunca sayfa açık kalır ve kalan süre ekranda sayar; bitince boşta süresi yeniden başlar.
                    degisti = True
                    if simdi >= p["bekleme_bitis"]:
                        p.update(bekleme_bitis=0.0, hata="", son_dokunma=simdi)
        if degisti:
            self.yayinla()

    def _telefon_gorunumu(self) -> dict | None:
        """Ekrana giden görünüm (çağıran kilidi tutar): kod ve geçiş belirteci GİRMEZ."""
        if not self.telefon["etkin"]:
            return None
        p = self._telefon_pin
        return {
            "kilit_ac": self._telefon_acilabilir(),
            "pin": (
                {"hata": p["hata"], "istek": p["istek"],
                 "bekleme": max(0, int(p["bekleme_bitis"] - time.monotonic() + 0.999)) if p["bekleme_bitis"] else 0}
                if p is not None else None
            ),
        }  # fmt: skip

    def _usb_yoklama_baslat(self, oturum: int, pin):
        """USB anahtarla yoklama oturumu: /ajan/usb/yoklama (yanıt /ajan/yoklama/baslat biçiminde)."""
        with self.kilit:
            y = self.yoklama
            if y is None or y["oturum"] != oturum:
                return
            gizli = self._usb_gizli if self.usb["durum"] == "tanindi" else None
            if gizli is None:
                metin = usb_anahtar.ILETI_SURESI_DOLDU if self.usb["durum"] == "suresi_doldu" else usb_anahtar.ILETI_CIKARILDI
                self._yoklama_ileti_ver(metin)
        if gizli is None:
            self.yayinla()
            return
        govde = {"kimlik": gizli[0], "gizli": gizli[1]}
        if pin:
            govde["pin"] = pin
        durum_kodu, yanit = self._yoklama_istek("/ajan/usb/yoklama", govde)
        del govde, pin
        kapatilacak, liste = None, None
        with self.kilit:
            y = self.yoklama
            belirtec = yanit.get("belirtec") if durum_kodu == 200 and isinstance(yanit.get("belirtec"), str) else None
            if y is None or y["oturum"] != oturum or y["asama"] not in ("yukleniyor", "pin"):
                kapatilacak = belirtec
            elif belirtec:
                liste = self._yoklama_oturum_acildi(y, yanit, oturum, belirtec)
                self.olaylar.append("Ders yoklaması oturumu USB anahtarla açıldı.")
            else:
                y["istek"] = False
                neden = yanit.get("neden") if isinstance(yanit.get("neden"), str) else ""
                hata = _kes(yanit.get("hata"), 200)
                if durum_kodu == 403 and neden == "pin_gerek":
                    self.usb["pin_gerek"] = True  # ayar bu arada değişti: PIN sorulur
                    y.update(asama="pin", hata="", son_dokunma=time.monotonic())
                elif durum_kodu == 403 and neden == "pin":
                    y.update(asama="pin", hata=hata or usb_anahtar.ILETI_PIN_HATALI)
                elif durum_kodu == 429 and neden == "bekle":
                    y["bekleme_bitis"] = time.monotonic() + min(3600, max(1, _sayi(yanit.get("bekleme_sn")) or 120))
                    y.update(asama="pin", hata=hata or "Çok fazla hatalı deneme. Biraz bekleyip yeniden deneyin.")
                elif durum_kodu in (401, 403, 410, 423):
                    kapatilacak = self._yoklama_ileti_ver(self._usb_reddet(durum_kodu, yanit), 8)
                elif durum_kodu == 409:
                    kapatilacak = self._yoklama_ileti_ver(hata or ILETI_YOKLAMA_KAPALI)
                elif durum_kodu is None and y["asama"] == "pin":
                    y["hata"] = "Sunucuya ulaşılamadı; yeniden deneyin."
                elif durum_kodu is None:
                    kapatilacak = self._yoklama_ileti_ver(ILETI_YOKLAMA_SUNUCU_YOK)
                else:
                    kapatilacak = self._yoklama_ileti_ver(hata or f"USB anahtar doğrulanamadı (HTTP {durum_kodu}).")
        self._yoklama_bitir_gonder(kapatilacak)
        self.yayinla()
        self.bildir()
        self._yoklama_sonraki(liste)

    def _usb_gorunumu(self) -> dict | None:
        """Ekrana giden USB görünümü (çağıran kilidi tutar): gizli, kimlik, bağlama yolu, bellek etiketi GİRMEZ."""
        if not self.usb_etkin:
            return None
        u, p = self.usb, self._usb_pin
        simdi = time.monotonic()
        return {
            "durum": u["durum"],
            "tur": u["tur"],
            "etiket": u["etiket"],
            "kod": u["kod"],
            "pin_gerek": u["pin_gerek"],
            "izinler": list(u["izinler"]),
            "metin": usb_anahtar.ekran_metni(u),
            "kilit_ac": self._usb_kilit_acilabilir(),
            "bildirim_no": self._usb_bildirim_no if self._usb_bildirim_no != self._usb_bildirim_kapali else 0,
            "pin": (
                {"hata": p["hata"], "istek": p["istek"],
                 "bekleme": max(0, int(p["bekleme_bitis"] - simdi + 0.999)) if p["bekleme_bitis"] else 0}
                if p is not None else None
            ),  # fmt: skip
        }

    def usb_tani_bilgisi(self) -> dict:
        """Tanılama "USB anahtar" satırları için yalnız sayı ve evet/hayır (yol, etiket, hesap adı, kimlik YOK)."""
        with self.kilit:
            ozellik = "bildirmedi" if self.usb_etkin is None else ("acik" if self.usb_etkin else "kapali")
            return {"ozellik": ozellik, "izleme": self._usb_izleme_durumu, **{k: (dict(v) if isinstance(v, dict) else v)
                    for k, v in self._usb_tani.items()}}  # fmt: skip

    def gorunum(self) -> dict:
        with self.kilit:
            duyuru = self.duyuru
            if duyuru and duyuru["bitis"] <= time.time():
                self._duyuru_dolmasi()
                duyuru = self.duyuru
            if duyuru and duyuru.get("video") and (duyuru["video_durum"] != "oynuyor" or self.kilitli):
                duyuru = None  # inmeyi ya da uygun anı bekliyor: ekranda bir şey görünmez; kilitli tahtada oynatılmaz
            acil = self.acil
            if acil and acil["bitis"] <= time.time():
                self.acil = acil = None
            program = self._program_kilidi()
            return {
                "tur": "durum",
                "surum": __version__,
                "kilitli": self.kilitli,
                # Program kilidinde ekranda yalnız neden ve açılış saati görünür (şube, ders,
                # öğretmen yazılmaz; tahta herkese açık ekrandır).
                "kilit_kaynak": self.kilit_kaynak if self.kilitli else None,
                "kilit_neden": self.kilit_neden if program else "",
                "kilit_acilis": self.kilit_acilis if program else "",
                "duyuru": (
                    {
                        "baslik": duyuru["baslik"],
                        "metin": duyuru["metin"],
                        "kalan": max(0, int(duyuru["bitis"] - time.time())),
                        "kapatilabilir": duyuru["kapatilabilir"],
                        # 0.25.0: metin biçim işaretleri taşır (tahta_ajan.bicim); yoksa düz metin.
                        "bicim": bool(duyuru.get("bicim")),
                        "id": duyuru.get("id"),
                        **self._gorsel_gorunumu(duyuru),
                        **self._video_gorunumu(duyuru),
                    }
                    if duyuru
                    else None
                ),
                "kapatma": (
                    {"kalan": max(0, int(self.kapatma["bitis"] - time.time())), "neden": self.kapatma["neden"]}
                    if self.kapatma
                    else None
                ),
                # 0.23.0: ETAP güncellemesi bitince uygulanacak kapatma ("kapat" | "yeniden_baslat").
                "guncelleme_bekliyor": {"eylem": self.guc_bekleyen["eylem"]} if self.guc_bekleyen else None,
                # Oturum temizliği geri sayımı (K7): yalnız kalan süre; hesap ve dosya bilgisi yok.
                "temizlik": (
                    {"kalan": max(0, int(self.temizlik["bitis"] - time.time()))} if self.temizlik else None
                ),
                # Acil yayın yalnız gösterilecek metni taşır; tahtadan yalnız sunucuya
                # ulaşılamıyorken kapatılabilir (kural 3).
                "acil": (
                    {
                        "id": acil["id"],
                        "tur": acil["tur"],
                        "baslik": acil["baslik"],
                        "metin": acil["metin"],
                        "kalan": max(0, int(acil["bitis"] - time.time())),
                        "kapatilabilir": self.cevrimdisi(),
                    }
                    if acil
                    else None
                ),
                # Sınav kipi (A4): None ya da giriş/sınav ekranı görünümü. Gözetmen belirteci girmez.
                "sinav": self._sinav_gorunumu(),
                # Ders yoklaması (A5): None ya da yoklama sayfalarının görünümü. Belirteç girmez.
                "yoklama": self._yoklama_gorunumu(),
                "yoklama_etkin": bool(self.yoklama_etkin),
                "gun_programi": self._gun_programi_gorunumu(),
                # 0.25.0: kilit ekranında duran duyurular (en yenisi önde, en çok 3). Ekran yalnız kilit sayfasında çizer.
                "duran_duyurular": self._duran_gorunumu(),
                # 0.27.0: ders başında görevli/izinli öğrenciler (köşe bildirimi). Çevrimdışıyken gönderilmez.
                "faaliyet": self._faaliyet_gorunumu(),
                "video_liste": self._video_liste_gorunumu(),
                # 0.26.0: kilit ekranında gün sayaçları ve tam ekran deneme/süre sayacı.
                "sayaclar": self._sayac_gun_gorunumu(),
                "deneme": self._deneme_gorunumu(),
                "okul_adi": self.okul_adi,
                "kod_var": bool(self.kilit_kodu),
                "cevrimdisi": self.cevrimdisi(),
                "kayitli": self.kayitli(),
                "bekleme": max(0, math.ceil(self.bekleme_bitis - time.monotonic())) if self.bekleme_bitis else 0,
                # Görünüm: sır içermez (kilit kodu özeti, tahta anahtarı buraya girmez).
                "tema": self.tema or dict(ayar.VARSAYILAN_PALET),
                "logo_sha256": self.logo_sha,
                "tahta_adi": self.tahta_bilgi["ad"],
                "derslik": self.tahta_bilgi["derslik"],
                # Yüzer düğme (G3): görünecek işlemler; kilit kodu özeti GİTMEZ, yalnız var/yok sonucu.
                "dugme": self._dugme_gorunumu(),
                # USB anahtar (0.11.0): None (özellik kapalı) ya da durum, kısa ad/kod, izinler. Gizli değer GİRMEZ.
                "usb": self._usb_gorunumu(),
                # Telefon kodu (0.31.0): None (kapalı) ya da düğme ve kod sayfasının durumu.
                "telefon": self._telefon_gorunumu(),
            }

    def _gun_programi_gorunumu(self):
        """Ekrana giden gün programı (kopya). Sunucuya ulaşılamıyorken (CEVRIMDISI_SN) ya da tahta kayıtlı değilken
        derslerin KOPYASINDAN `ogretmen` alanı çıkarılır; ders ve saat kalır.

        Öğretmen adı yalnız sunucunun o an geçerli saydığı ayarla görünür: ayar kapatılır, öğretmen pasifleşir ya da
        tahta panelden kaldırılırsa (kalıcı 401) ulaşılamayan tahtada ad en geç CEVRIMDISI_SN sonra ekrandan kalkar.
        Bellekteki program değişmez: sunucu dönünce ilk yanıtta (bekçinin çevrimdışı geçişi yayınıyla) ad geri gelir.
        """
        if self.gun_programi is None or time.monotonic() >= self.gun_programi_bitis:
            return None
        # Kopya: saat farkı programın parçası değildir (program karşılaştırması onsuz yapılır).
        gorunum = dict(self.gun_programi, saat_farki=self.gun_programi_saat_farki or 0)
        if self.cevrimdisi() or not self.kayitli():
            gorunum["dersler"] = [_ogretmensiz(d) for d in gorunum["dersler"]]
        return gorunum

    def _gun_programi_ogretmenlerini_sil(self) -> bool:
        """Sunucu tahtayı tanımıyor (401/403): bellekteki programın `ogretmen` alanlarını siler; sildiyse True.

        Kaldırılan tahtaya programı temizleyen yanıt gitmez; adlar gece yarısını beklemesin. Ders ve saat kalır.
        Sunucu tahtayı yeniden tanırsa (200) program adlarıyla yeniden gelir ("değişti" sayılır, yayınlanır).
        """
        with self.kilit:
            program = self.gun_programi
            if program is None or not any("ogretmen" in d for d in program["dersler"]):
                return False
            self.gun_programi = dict(program, dersler=[_ogretmensiz(d) for d in program["dersler"]])
            return True

    def _duran_gorunumu(self) -> list[dict]:
        """Ekrana giden duran duyurular (kopya): süresi dolan atlanır; kalan süre saniye."""
        simdi = time.monotonic()
        return [{"id": d["id"], "baslik": d["baslik"], "metin": d["metin"], "kalan": int(d["bitis"] - simdi),
                 **self._gorsel_gorunumu(d)}
                for d in self.duran if d["bitis"] > simdi]  # fmt: skip

    def _duran_isle(self, ham) -> bool:
        """`ayar.duran_duyurular`'ı uygular (anahtar varken çağrılır; None/boş liste temizler). Değiştiyse True.

        Kalan süre her yanıtta yenilenir; görünen içerik (kimlik, başlık, metin, sıra) değişmedikçe yayın yapılmaz."""
        liste = duran_duyuru.coz(ham)
        simdi = time.monotonic()

        def icerik(ogeler):
            return [(d["id"], d["baslik"], d["metin"], d["gorseller"], d["gorsel_sn"]) for d in ogeler]

        with self.kilit:
            onceki = icerik(d for d in self.duran if d["bitis"] > simdi)
            self.duran = [{"id": d["id"], "baslik": d["baslik"], "metin": d["metin"], "bitis": simdi + d["kalan_sn"],
                           "gorseller": d["gorseller"], "gorsel_sn": d["gorsel_sn"]} for d in liste]  # fmt: skip
            self._gorsel_ayar_geldi = True
            return onceki != icerik(self.duran)

    # ---- duyuru görselleri (0.29.0, kural 45) -----------------------------------------------
    def _gorsel_gorunumu(self, duyuru: dict) -> dict:
        """Ekrana giden görsel alanları: yalnız İNMİŞ görsellerin özetleri (baytlar istenince gider). Görselsiz
        duyuruda alan yoktur."""
        if not duyuru.get("gorseller"):
            return {}
        return {
            "gorselli": True,
            "gorseller": [g for g in duyuru["gorseller"] if g in self.gorsel_hazir],
            "gorsel_sn": duyuru["gorsel_sn"],
        }

    def _gorsel_istenenler(self) -> list[str]:
        """Süren duyuruların görselleri; önce tam ekrandaki, sonra kilit ekranındakiler (en yenisi önde)."""
        with self.kilit:
            ogeler = [self.duyuru] if self.duyuru and self.duyuru["bitis"] > time.time() else []
            ogeler += [d for d in self.duran if d["bitis"] > time.monotonic()]
            return list(dict.fromkeys(g for d in ogeler for g in d.get("gorseller") or []))

    def _gorsel_denetle(self):
        """Bekçiden saniyede bir: gerekmeyen dosyayı siler, eksik varsa indirme iş parçacığını başlatır."""
        istenen = self._gorsel_istenenler()
        with self.kilit:
            fazla = self.gorsel_hazir - set(istenen) if self._gorsel_ayar_geldi else set()
            self.gorsel_hazir -= fazla
            suruyor = self._gorsel_is is not None and self._gorsel_is.is_alive()
        gorsel.sil(fazla)
        simdi = time.monotonic()
        with self.kilit:  # indirme iş parçacığı da yazar
            self._gorsel_hatali = {g: an for g, an in self._gorsel_hatali.items() if g in istenen}
            eksik = [g for g in istenen if g not in self.gorsel_hazir and self._gorsel_hatali.get(g, 0) <= simdi]
        if eksik and not suruyor and self.istemci is not None and self.kayitli() and not self.cevrimdisi():
            self._gorsel_is = threading.Thread(target=self._gorselleri_indir, args=(eksik,), daemon=True)
            self._gorsel_is.start()

    def _gorselleri_indir(self, eksik: list[str]):
        """Görselleri sırayla indirir; her biri inince ekran yenilenir. Hatalı görsel GORSEL_YENIDEN_SN sonra denenir."""
        for sha in eksik:
            if self.dur.is_set():
                return
            if sha not in self._gorsel_istenenler():
                continue  # indirme sürerken duyuru durduruldu
            try:
                tamam = self._gorsel_indir(sha)
            except Exception:
                gunluk.exception("Duyuru görseli indirilemedi")
                tamam = False
            if not tamam:
                with self.kilit:
                    self._gorsel_hatali[sha] = time.monotonic() + GORSEL_YENIDEN_SN
                continue
            with self.kilit:
                self.gorsel_hazir.add(sha)
            self.yayinla()

    def _gorsel_indir(self, sha: str) -> bool:
        istemci = self.istemci
        if istemci is None:
            return False
        try:
            kod, veri, _ = istemci.istek("GET", f"/ajan/gorsel/{sha}", zaman_asimi=30, ham=True)
        except BaglantiHatasi as hata:
            gunluk.warning("Duyuru görseli indirilemedi: %s", hata)
            return False
        if kod != 200 or not gorsel.gecerli(veri, sha):
            gunluk.warning("Duyuru görseli kabul edilmedi (HTTP %s, %s bayt).", kod, len(veri or b""))
            return False
        if gorsel.toplam() + len(veri) > gorsel.TOPLAM_EN_COK:
            gunluk.warning("Duyuru görseli saklanmadı: tahtadaki görsel payı dolu.")
            return False
        try:
            gorsel.yaz(sha, bytes(veri))
        except OSError as hata:
            gunluk.warning("Duyuru görseli yazılamadı: %s", type(hata).__name__)
            return False
        return True

    def _gorsel_gonder(self, no: int, sha):
        """Ekran yardımcısının istediği görseli yollar; yalnız süren bir duyurunun görseli. Bulunamazsa `veri` None."""
        if not gorsel.ozet_mi(sha):
            return
        veri = gorsel.oku(sha) if sha in self._gorsel_istenenler() else None
        with self.kilit:
            if veri is None:
                self.gorsel_hazir.discard(sha)  # bozulmuş dosya yeniden inecek
            hedef = self.ekranlar.get(no)
        if hedef:
            hedef["gonder"]({"tur": "gorsel", "sha256": sha,
                             "veri": base64.b64encode(veri).decode("ascii") if veri else None})  # fmt: skip

    # ---- duyuru videosu (0.29.0, kural 46) --------------------------------------------------
    @staticmethod
    def _video_gorunumu(duyuru: dict) -> dict:
        """Ekrana giden video: dosyanın yolu, süresi ve oynatacak oturumun kullanıcı kimliği. Videosuz duyuruda alan yok."""
        v = duyuru.get("video")
        if not v:
            return {}
        return {"video": {"yol": str(video.yol(v["sha256"])), "sure_sn": v["sure_sn"], "uid": duyuru.get("uid")}}

    # 0.30.0 (kural 47): yüzer düğmeden başlatılan videolar
    def _video_liste_gorunumu(self) -> list[dict]:
        simdi = time.monotonic()
        return [{"id": d["id"], "baslik": d["baslik"], "sure_sn": d["video"]["sure_sn"],
                 "hazir": d["video"]["sha256"] in self.video_hazir} for d in self.video_liste if d["bitis"] > simdi]  # fmt: skip

    def _video_liste_isle(self, ham) -> bool:
        """`ayar.video_listesi`'ni uygular (anahtar varken çağrılır); menüde görünen değiştiyse True."""
        simdi = time.monotonic()
        with self.kilit:
            onceki = self._video_liste_gorunumu()
            self.video_liste = [{"id": d["id"], "baslik": d["baslik"], "video": d["video"], "bitis": simdi + d["kalan_sn"]}
                                for d in video.secilenler_coz(ham)]  # fmt: skip
            return onceki != self._video_liste_gorunumu()

    def _video_liste_suresi_denetle(self) -> bool:
        simdi = time.monotonic()
        with self.kilit:
            kalan = [d for d in self.video_liste if d["bitis"] > simdi]
            degisti = len(kalan) != len(self.video_liste)
            self.video_liste = kalan
            return degisti

    def video_ac(self, kimlik) -> tuple[bool, str]:
        """Öğretmen yüzer düğmeden video başlattı: tam ekran videolu duyuru gibi oynar, komut sonucu yazılmaz."""
        uid = sistem.etkin_oturum_uid()  # dış komut: kilit dışında
        with self.kilit:
            d = next((d for d in self.video_liste if d["id"] == kimlik and d["bitis"] > time.monotonic()), None)
            if d is None:
                return False, "Bu video artık listede değil."
            if d["video"]["sha256"] not in self.video_hazir:
                return False, "Video tahtaya iniyor; biraz sonra yeniden deneyin."
            if self.kilitli or self.duyuru is not None or not self._video_uygun():
                return False, "Video şu an başlatılamıyor."
            self.duyuru = {
                "id": d["id"], "baslik": d["baslik"], "metin": "", "kapatilabilir": True, "bicim": False,
                "gorseller": [], "gorsel_sn": gorsel.DONUS_VARSAYILAN, "video": d["video"], "video_durum": "oynuyor",
                "komut_id": None, "uid": uid, "pencere": 0,
                "bitis": time.time() + d["video"]["sure_sn"] + video.BITIS_PAYI_SN,
            }  # fmt: skip
        self.yayinla()
        return True, ""

    def _video_kalan(self, mesaj: dict):
        """Ekran yardımcısı duraklatma/sarma bildirdi: videonun ekranda kalacağı süre yeniden hesaplanır."""
        kalan = mesaj.get("kalan")
        with self.kilit:
            d = self.duyuru
            if not (d and d.get("video") and d["video_durum"] == "oynuyor" and d["id"] == mesaj.get("id")):
                return
            if type(kalan) is not int or not 0 <= kalan <= d["video"]["sure_sn"]:
                return
            d["durdu"] = mesaj.get("durdu") is True
            d["bitis"] = time.time() + kalan + video.BITIS_PAYI_SN + (video.DURAKLAMA_EN_COK_SN if d["durdu"] else 0)

    def _video_sonucla(self, kod: str):
        """Süren videolu duyuruyu bitirir ve ertelenmiş komut sonucunu yazar (çağıran kilidi tutar). Video
        oynatılamadıysa ve duyurunun yazısı varsa, kalan sürede yazı gösterilir."""
        d = self.duyuru
        if not d or not d.get("video"):
            return
        if d["komut_id"] is not None:  # yüzer düğmeden başlatılanın komutu yoktur
            self.sonuclar.append({"komut_id": d["komut_id"], "basarili": kod not in video.BASARISIZ, "cikti": video.SONUC[kod]})
        if kod in video.BASARISIZ and d["metin"].strip() and d["pencere"] > time.time() + 5 and not self.kilitli:
            d.update(video=None, bitis=d["pencere"])
        else:
            self.duyuru = None

    def _duyuru_dolmasi(self):
        """Süresi dolan duyuruyu kaldırır (çağıran kilidi tutar)."""
        d = self.duyuru
        if d.get("video"):
            if d["video_durum"] == "oynuyor":
                self._video_sonucla("kesildi" if d.get("durdu") else "oynatildi")  # duraklatılıp unutuldu ya da ekran yardımcısı bitişi bildirmedi; süre doldu
            else:
                self._video_sonucla("uygun_degil" if d["video"]["sha256"] in self.video_hazir else "inmedi")
        self.duyuru = None

    def _video_uygun(self) -> bool:
        """Video şimdi başlayabilir mi (çağıran kilidi tutar)? Üst öncelikli bir sayfa açıkken beklenir."""
        return (
            any(e["bilgi"].get("arayuz") not in GORUNMEZ_ARAYUZ for e in self.ekranlar.values())
            and self.acil is None and self._sinav_aktif() is None and self.yoklama is None and self.kapatma is None
            and self.temizlik is None and self.guc_bekleyen is None and self._deneme_gorunumu() is None
        )  # fmt: skip

    def _video_denetle(self) -> bool:
        """Bekçiden saniyede bir: videolu duyuruyu ilerletir, dosyaları sunucunun listesine uydurur, eksikse indirme iş
        parçacığını başlatır. Ekranda görünen değiştiyse True."""
        degisti = False
        etkin_uid = None
        with self.kilit:
            d = self.duyuru
            basla = bool(d and d.get("video") and d["video_durum"] == "bekliyor" and not self.kilitli
                         and d["bitis"] > time.time() and d["video"]["sha256"] in self.video_hazir and self._video_uygun())
        if basla:
            etkin_uid = sistem.etkin_oturum_uid()  # dış komut: kilit dışında
        with self.kilit:
            if d is not None and d is self.duyuru and d.get("video"):
                if d["bitis"] <= time.time():
                    self._duyuru_dolmasi()
                    degisti = True
                elif self.kilitli:
                    self._video_sonucla("kilitli" if d["video_durum"] == "bekliyor" else "kesildi")
                    degisti = True
                elif basla:
                    d.update(video_durum="oynuyor", uid=etkin_uid,
                             bitis=time.time() + d["video"]["sure_sn"] + video.BITIS_PAYI_SN)  # fmt: skip
                    degisti = True
        self._video_dosyalari()
        return degisti

    def _video_istenenler(self) -> dict[str, int]:
        with self.kilit:
            istenen = dict(self.videolar)
            d = self.duyuru
            if d and d.get("video"):
                istenen = {d["video"]["sha256"]: d["video"]["boyut"], **istenen}  # önce ekranda beklenen
            return istenen

    def _video_dosyalari(self):
        istenen = self._video_istenenler()
        with self.kilit:
            suruyor = self._video_is is not None and self._video_is.is_alive()
            fazla = self.video_hazir - set(istenen) if self._video_ayar_geldi else set()
            self.video_hazir -= fazla
            ayikla = self._video_ayar_geldi and not suruyor
            simdi = time.monotonic()
            self._video_hatali = {s: an for s, an in self._video_hatali.items() if s in istenen}
            eksik = [s for s in istenen if s not in self.video_hazir and self._video_hatali.get(s, 0) <= simdi]
        if ayikla:
            video.ayikla(istenen)
        if eksik and not suruyor and self.istemci is not None and self.kayitli() and not self.cevrimdisi():
            self._video_is = threading.Thread(target=self._videolari_indir, args=(eksik,), daemon=True)
            self._video_is.start()

    def _videolari_indir(self, eksik: list[str]):
        for sha in eksik:
            boyut = self._video_istenenler().get(sha)
            if boyut is None or self.dur.is_set():
                continue
            try:
                tamam = self._video_indir(sha, boyut)
            except Exception as hata:
                gunluk.warning("Duyuru videosu indirilemedi: %s", type(hata).__name__)
                tamam = False
            with self.kilit:
                if tamam:
                    self.video_hazir.add(sha)
                else:
                    self._video_hatali[sha] = time.monotonic() + VIDEO_YENIDEN_SN
                listede = tamam and any(d["video"]["sha256"] == sha for d in self.video_liste)
            if listede:
                self.yayinla()  # yüzer düğmenin menüsünde "iniyor" yazısı kalksın

    def _video_indir(self, sha: str, boyut: int) -> bool:
        """Tek videoyu indirir; kesilirse yarım dosya kalır ve sonraki denemede oradan sürer."""
        istemci = self.istemci
        if istemci is None:
            return False
        if not video.yer_var_mi(sha, boyut):
            gunluk.warning("Duyuru videosu indirilmedi: tahtanın diskinde yer yok.")
            return False
        with video.yarim_ac(sha) as dosya:
            if dosya.tell() > boyut:
                dosya.seek(0)
                dosya.truncate()
            if dosya.tell() < boyut:
                try:
                    kod = istemci.indir(f"/ajan/video/{sha}", dosya, boyut,
                                        lambda: not self.dur.is_set() and sha in self._video_istenenler())  # fmt: skip
                except BaglantiHatasi as hata:
                    gunluk.warning("Duyuru videosu yarım kaldı: %s", hata)
                    return False
                if kod not in (200, 206):
                    gunluk.warning("Duyuru videosu kabul edilmedi (HTTP %s).", kod)
                    return False
            dosya.flush()
            os.fsync(dosya.fileno())
            if dosya.tell() < boyut:
                return False
        return video.tamamla(sha, boyut)

    # ---- faaliyet bildirimi (0.27.0, kural 44) ----------------------------------------------
    def _faaliyet_gorunumu(self) -> list[dict]:
        """Ekrana giden ders başı listesi (kopya). Süresi dolan atlanır; sunucuya ulaşılamıyorken ya da kayıt geçersizken
        boştur (ad bayat bilgiyle ekranda kalmasın)."""
        if self.cevrimdisi() or not self.kayitli():
            return []
        simdi = time.monotonic()
        return [{"anahtar": d["anahtar"], "sube": d["sube"], "ders_no": d["ders_no"], "fazla": d["fazla"],
                 "bildir": d["bildir"], "ogrenciler": [dict(o) for o in d["ogrenciler"]]}
                for d in self.faaliyet if d["bitis"] > simdi]  # fmt: skip

    def _faaliyet_isle(self, ham) -> bool:
        """`ayar.faaliyet`'i uygular (anahtar varken çağrılır; boş liste temizler). Görünen içerik değiştiyse True."""
        liste = faaliyet.coz(ham)
        simdi = time.monotonic()
        with self.kilit:
            onceki = [(d["anahtar"], d["ogrenciler"]) for d in self.faaliyet if d["bitis"] > simdi]
            self.faaliyet = [{**d, "bitis": simdi + d["kalan_sn"]} for d in liste]
            return onceki != [(d["anahtar"], d["ogrenciler"]) for d in self.faaliyet]

    def _faaliyet_suresi_denetle(self) -> bool:
        simdi = time.monotonic()
        with self.kilit:
            kalan = [d for d in self.faaliyet if d["bitis"] > simdi]
            if len(kalan) == len(self.faaliyet):
                return False
            self.faaliyet = kalan
            return True

    # ---- sayaçlar (0.26.0, kural 43) -------------------------------------------------------
    def _sayac_gun_gorunumu(self) -> list[dict]:
        g = self.sayac_gun
        if not g or time.monotonic() >= g["bitis"]:
            return []
        return [dict(o) for o in g["liste"]]

    def _deneme_gorunumu(self) -> dict | None:
        """Tam ekran sayaç sayfası: sürüyorsa kalan; bittiyse 2 dk "doldu"; tahtada gizlenen panel denemesi None.
        `gizle_kodsuz`: panel denemesi sunucuya ulaşılamıyorken kodsuz gizlenir (kural 3); tahtadakini başlatan durdurur."""
        simdi = time.monotonic()
        d = self.deneme
        if d and d["bitis"] > simdi:
            if d["kaynak"] == "panel" and d["id"] in self.deneme_gizlenen:
                return None
            return {"ad": d["ad"], "kalan": max(0, int(d["bitis"] - simdi + 0.999)), "toplam": d["toplam"],
                    "bitis_saati": d["bitis_saati"], "kaynak": d["kaynak"], "doldu": False,
                    "gizle_kodsuz": d["kaynak"] == "tahta" or self.cevrimdisi()}  # fmt: skip
        b = self.deneme_doldu
        if b and b["bitis"] > simdi and not (b["kaynak"] == "panel" and b.get("id") in self.deneme_gizlenen):
            return {"ad": b["ad"], "kalan": 0, "toplam": b["toplam"], "bitis_saati": b["bitis_saati"],
                    "kaynak": b["kaynak"], "doldu": True, "gizle_kodsuz": True}  # fmt: skip
        return None

    def _sayac_isle(self, ayarlar: dict) -> bool:
        """`ayar.sayaclar` ve `ayar.deneme`'yi uygular; ekran yenilenmeliyse True. Anahtar yoksa (eski sunucu) dokunmaz."""
        degisti = False
        simdi = time.monotonic()
        with self.kilit:
            if "sayaclar" in ayarlar:
                g = sayac.gun_coz(ayarlar["sayaclar"])
                yeni = {"liste": g["liste"], "bitis": simdi + g["gecerli_sn"]} if g["liste"] else None
                if (yeni or {}).get("liste") != (self.sayac_gun or {}).get("liste"):
                    degisti = True
                self.sayac_gun = yeni
            if "deneme" in ayarlar:
                d = sayac.deneme_coz(ayarlar["deneme"])
                eski = self.deneme
                if d is None:
                    if eski and eski["kaynak"] == "panel":
                        # Sunucu artık göndermiyor: süresi doğal olarak bittiyse "doldu", bitirildiyse kalkar.
                        if eski["bitis"] - simdi <= 5:
                            self._deneme_bitti(eski, simdi)
                        self.deneme = None
                        degisti = True
                else:
                    ayni = eski is not None and eski["kaynak"] == "panel" and eski["id"] == d["id"]
                    bitis = simdi + d["kalan_sn"]
                    if not ayni or abs(eski["bitis"] - bitis) > 2:
                        self.deneme = {"id": d["id"], "ad": d["ad"], "toplam": d["toplam_sn"], "bitis": bitis,
                                       "bitis_saati": d["bitis_saati"], "kaynak": "panel"}  # fmt: skip
                        if not ayni:
                            self.deneme_doldu = None
                        degisti = True
        return degisti

    def _deneme_bitti(self, d: dict, simdi: float):
        self.deneme_doldu = {"id": d.get("id"), "ad": d["ad"], "toplam": d["toplam"], "bitis_saati": d["bitis_saati"],
                             "kaynak": d["kaynak"], "bitis": simdi + sayac.DOLDU_SN}  # fmt: skip

    def _sayac_suresi_denetle(self) -> bool:
        """Bekçi: süresi dolan deneme "doldu"ya, "doldu"nun ve gün sayaçlarının süresi bitince bellekten atılır."""
        simdi = time.monotonic()
        degisti = False
        with self.kilit:
            if self.deneme and self.deneme["bitis"] <= simdi:
                self._deneme_bitti(self.deneme, simdi)
                self.deneme = None
                degisti = True
            if self.deneme_doldu and self.deneme_doldu["bitis"] <= simdi:
                self.deneme_doldu = None
                degisti = True
            if self.sayac_gun and self.sayac_gun["bitis"] <= simdi:
                self.sayac_gun = None
                degisti = True
        return degisti

    def sayac_baslat(self, dk) -> tuple[bool, str]:
        """Yüzer düğmeden süre sayacı (öğretmen): yalnız ayarda açıkken, kilit açıkken; sınav ve acil yokken."""
        sure = sayac.tahta_suresi(dk)
        if sure is None:
            return False, "Süre geçersiz."
        with self.kilit:
            d = self.dugme
            if not d or not d["acik"] or "sayac" not in d["islemler"]:
                return False, ILETI_DUGME_AYAR
            if self._sinav_aktif() is not None:
                return False, ILETI_DUGME_SINAV
            if self.acil is not None and self.acil["bitis"] > time.time():
                return False, ILETI_DUGME_ACIL
            if self.kilitli:
                return False, ILETI_DUGME_KILITLI
            if self.deneme and self.deneme["kaynak"] == "panel" and self.deneme["id"] not in self.deneme_gizlenen:
                return False, "Panelden başlatılan deneme sayacı sürüyor."
            bitis_duvar = time.time() + sure
            self.deneme = {"id": None, "ad": "Süre sayacı", "toplam": sure, "bitis": time.monotonic() + sure,
                           "bitis_saati": time.strftime("%H:%M", time.localtime(bitis_duvar)), "kaynak": "tahta"}  # fmt: skip
            self.deneme_doldu = None
        self.yayinla()
        return True, f"Süre sayacı başladı ({sure // 60} dk)."

    def sayac_kapat(self, kod: str | None) -> None:
        """Tam ekran sayacı kapatır: tahtada başlatılan ve "doldu" kodsuz; süren panel denemesi kilit kodu ister
        (sunucuya ulaşılamıyorken kodsuz, kural 3). Gizlenen panel denemesi yalnız bu tahtada kalkar."""
        with self.kilit:
            d = self.deneme
            if d and d["bitis"] > time.monotonic():
                if d["kaynak"] == "tahta":
                    self.deneme = None
                elif self.cevrimdisi() or (kod is not None and self._kod_dogru(kod)):
                    self.deneme_gizlenen.add(d["id"])
                    self.olaylar.append("Deneme sayacı tahtada gizlendi.")
            elif self.deneme_doldu:
                self.deneme_doldu = None
        self.yayinla()

    def _kod_dogru(self, kod: str) -> bool:
        """Kilit kodu denetimi (kilit altında çağrılır); hatalı deneme sayacı ve bekleme `_kod_dene` ile ortaktır."""
        if time.monotonic() < self.bekleme_bitis or not self.kilit_kodu:
            return False
        beklenen = self.kilit_kodu
        ozet = hashlib.pbkdf2_hmac("sha256", kod.encode("utf-8"), bytes.fromhex(beklenen["tuz"]), int(beklenen["tur"])).hex()
        if hmac.compare_digest(ozet, beklenen["ozet"]):
            self.hatali_deneme = 0
            return True
        self.hatali_deneme += 1
        if self.hatali_deneme >= KOD_DENEME_SINIRI:
            self.hatali_deneme = 0
            self.bekleme_bitis = time.monotonic() + KOD_BEKLEME_SN
            self.olaylar.append("Kilit kodu art arda hatalı girildi; giriş bir dakika durduruldu.")
        return False

    def _duran_suresi_denetle(self) -> bool:
        """Süresi dolan duran duyuruyu bellekten atar (sunucuya ulaşılamasa da); attıysa True (yayınlanmalı)."""
        simdi = time.monotonic()
        with self.kilit:
            kalan = [d for d in self.duran if d["bitis"] > simdi]
            if len(kalan) == len(self.duran):
                return False
            self.duran = kalan
            return True

    def _gun_programi_suresi_denetle(self) -> bool:
        """Günün programının ömrü (gecerli_sn; gece yarısı) dolduysa bellekten atar; True ise yayınlanmalı.

        Sunucuya ulaşılamazken yeni yanıt gelmez; ekran yardımcısı elindeki son durumu çizmeyi sürdürür.
        Bu yüzden süre dolduğunda bekçi bir kez yayın yapar (dünün programı kilit ekranında kalmasın).
        """
        with self.kilit:
            if self.gun_programi is None or time.monotonic() < self.gun_programi_bitis:
                return False
            self.gun_programi, self.gun_programi_bitis = None, 0.0
            self.gun_programi_saat_farki = None
            return True

    def _oturum_gor(self, baslangic):
        """Ekran yardımcısı bağlandı: başlangıcı bilinen oturumdan yeniyse yeni oturum kimliği üretilir.

        Aynı yardımcının yeniden bağlanması (servis yeniden başladı, soket koptu) ya da güncellemede execv ile
        kendini yeniden başlatması aynı başlangıcı bildirir: oturum değişmez. Eski yardımcı alanı göndermez:
        oturum açılmaz (açılışta kilit uygulanmaz)."""
        if isinstance(baslangic, bool) or not isinstance(baslangic, (int, float)) or not 0 <= baslangic < 10**9:
            return
        baslangic = round(float(baslangic), 2)
        # Gelecekteki bir başlangıç kabul edilmez: büyük bir değer sonraki gerçek oturumları "eski" gösterip
        # açılışta kilidi o açılış boyunca kapatırdı (0.9.0 incelemesi).
        simdi = sistem.acik_sure_tam()
        if simdi is not None and baslangic > simdi + 2:
            gunluk.warning("Oturum başlangıcı reddedildi: açılış sayacından ileride.")
            return
        with self.kilit:
            if self.oturum is not None and baslangic <= self.oturum["baslangic"] + 1:
                return
            self.oturum = {"no": secrets.token_hex(6), "baslangic": baslangic}
            self._kaydet()
        gunluk.info("Yeni oturum (açılıştan %s sn sonra başladı).", int(baslangic))

    def oturum_ozeti(self) -> dict:
        with self.kilit:
            oturum = self.oturum
        if oturum is None:
            return {"oturum_no": None, "oturum_yasi_sn": None}
        simdi = sistem.acik_sure_tam()
        yas = None if simdi is None else max(0, int(simdi - oturum["baslangic"]))
        return {"oturum_no": oturum["no"], "oturum_yasi_sn": yas}

    def _dugme_gorunumu(self) -> dict:
        """Ekrana giden düğme görünümü (çağıran kilidi tutar ya da yalnız okur)."""
        d = self.dugme
        if not d or not d["acik"]:
            return {"acik": False, "islemler": [], "kilitle_kullanilabilir": False}
        return {"acik": True, "islemler": list(d["islemler"]), "kilitle_kullanilabilir": bool(self.kilit_kodu)}

    def dugme_tani_metni(self) -> str:
        """Tanılama satırı "Yüzer düğme": ayar ve bağlı yardımcıların desteği (hesap adı yok)."""
        with self.kilit:
            d = self.dugme
            yardimcilar = [e["bilgi"] for e in self.ekranlar.values() if e["bilgi"].get("arayuz") not in GORUNMEZ_ARAYUZ]
            kod = bool(self.kilit_kodu)
        if d is None:
            ayar_metni = "sunucu ayar göndermedi (eski sunucu ya da henüz bağlanmadı); düğme gösterilmez"
        elif not d["acik"]:
            ayar_metni = "kapalı (Ayarlar)"
        else:
            ayar_metni = "açık · " + ", ".join(d["islemler"])
            if "kilitle" in d["islemler"] and not kod:
                ayar_metni += " · Kilitle soluk (kilit kodu yok)"
        destek = sum(1 for b in yardimcilar if b.get("dugme"))
        bilesik = sum(1 for b in yardimcilar if b.get("bilesik"))
        return f"{ayar_metni} · ekran yardımcısı: {len(yardimcilar)} bağlı, {destek} düğmeli, {bilesik} bileşikli masaüstü"

    def kilit_tani_metni(self) -> str:
        """Tanılama satırı "Kilit durumu kalıcılığı" için servisin bellekteki kilit durumu."""
        with self.kilit:
            metin = "kilitli (" + ("program" if self._program_kilidi() else "idare") + ")" if self.kilitli else "açık"
        # Açılışta kilit (0.9.0): sunucu yeni oturumu bu yaşla görür; 120 sn'den yaşlıysa kilitlemez.
        yas = self.oturum_ozeti()["oturum_yasi_sn"]
        return metin + (" · oturum yok (yardımcı bu açılışta bağlanmadı)" if yas is None else f" · oturum {yas} sn önce başladı")

    def _etkin_oturumdan(self, no: int) -> bool:
        """Bağlantı ekrandaki oturumun görünür ekran yardımcısı mı? Kısa ömürlü komut istemcisi (`arayuz: komut`)
        ve arka plandaki başka bir hesabın süreci değildir. Kullanıcı kimliği çekirdekten okunur; etkin oturumun
        ya da bağlantının kimliği bilinemiyorsa (loginctl yok) denetim gevşer, düğme yine çalışır."""
        with self.kilit:
            ekran = self.ekranlar.get(no)
            if ekran is None or ekran["bilgi"].get("arayuz") in GORUNMEZ_ARAYUZ:
                return False
            uid = ekran.get("uid")
        etkin = sistem.etkin_oturum_uid()
        return uid is None or etkin is None or uid == etkin

    def dugme_islemi(self, islem: str) -> tuple[bool, str]:
        """Tahtadaki yüzer düğmeden gelen işlem (G3). Ayara ve tahtanın durumuna göre burada doğrulanır.

        Kilitle: idare kilidinin aynısıdır (süresiz, panelde "Kilitli"); kodla, panelden ya da sunucuya
        CEVRIMDISI_SN ulaşılamazsa kodsuz açılır. Kilit kodu yoksa kilitlemez: tahta panelden açılana dek
        kilitli kalırdı. Kapat / Yeniden başlat: ekrandaki 10 sn onaydan sonra gelir; olay önce bildirilir.
        Sunucuya hesap adı gitmez, yalnız hesap sınıfı (kural 6).
        """
        if islem not in DUGME_OLAYLARI:
            return False, ILETI_DUGME_AYAR
        sinif = sistem.etkin_oturum().get("sinif", "") or "bilinmiyor"
        with self.kilit:
            d = self.dugme
            if not d or not d["acik"] or islem not in d["islemler"]:
                return False, ILETI_DUGME_AYAR
            if self._sinav_aktif() is not None:
                return False, ILETI_DUGME_SINAV
            if self.acil is not None and self.acil["bitis"] > time.time():
                return False, ILETI_DUGME_ACIL
            olay = f"{DUGME_OLAYLARI[islem]} (oturum: {sinif})."
            if self.kilitli:
                # Düğme kilit ekranında gizlidir; buraya gelen istek ekrandan gelmemiştir. Süreli program
                # kilidi süresiz idare kilidine çevrilmez, kilitli tahta onaysız kapatılmaz.
                return (True, "Tahta zaten kilitli.") if islem == "kilitle" else (False, ILETI_DUGME_KILITLI)
            if islem == "kilitle":
                if not self.kilit_kodu:
                    return False, ILETI_DUGME_KOD_YOK
                self._kilit_birak()
                self.kilitli = True
                self.kilit_kaynak = "idare"
                self._telefon_devam = None
                self._kaydet()
            self.olaylar.append(olay)
        gunluk.info("Yüzer düğme: %s", olay)
        self.yayinla()
        self.bildir()
        if islem == "kilitle":
            return True, "Kilitlendi."
        if self.etap_suruyor():
            engel = self._guc_engeli()
            if engel:
                return False, f"Tahtada paket kuruluyor ve {engel}; {GUC_ADLARI[islem]} uygulanmadı."
            self._guc_ertele(islem)
            return True, ILETI_GUC_ERTELENDI[islem]
        self.zamanla(DUGME_GUC_GECIKME_SN, lambda: self._guc_uygula(islem, "tahtadan"))
        return True, "Komut alındı; üç saniye içinde uygulanacak."

    def marka_mesaji(self) -> dict:
        """Logo baytlarını ekran yardımcısına taşıyan satır (yardımcı root dosyasını okuyamaz)."""
        with self.kilit:
            logo, sha = self.logo, self.logo_sha
        if not logo:
            return {"tur": "marka", "sha256": None, "logo": None}
        return {"tur": "marka", "sha256": sha, "logo": base64.b64encode(logo).decode("ascii")}

    def _hedefler(self) -> list:
        """Yayın alacak ekran yardımcıları: kısa ömürlü komut istemcisine (`arayuz: komut`) yayın gitmez."""
        with self.kilit:
            return [e for e in self.ekranlar.values() if e["bilgi"].get("arayuz") != "komut"]

    def marka_yayinla(self):
        mesaj = self.marka_mesaji()
        for hedef in self._hedefler():
            hedef["gonder"](mesaj)

    def yayinla(self):
        mesaj = self.gorunum()
        for hedef in self._hedefler():
            hedef["gonder"](mesaj)

    def durum_ozeti(self, env: dict | None = None) -> dict:
        """Sunucuya giden durum. `env`: aynı istekte gönderilen envanter (özeti aynı olsun); verilmezse hesaplanır."""
        if env is None:
            env = self.envanter_al()
        with self.kilit:
            ekranlar = [dict(e["bilgi"]) for e in self.ekranlar.values() if e["bilgi"].get("arayuz") != "komut"]
            olaylar, self.olaylar = self.olaylar, []
        oturum = sistem.etkin_oturum()
        parca = urlsplit(self.yapi.get("sunucu", ""))
        ag = sistem.ag_bilgisi(parca.hostname or "", parca.port or 443) if parca.hostname else {}
        with self.kilit:
            acil = self.acil
            acil_id = acil["id"] if acil and acil["bitis"] > time.time() else None
        with self.kilit:
            kaynak = self.kilit_kaynak if self.kilitli else None
            neden = self.kilit_neden if self._program_kilidi() else ""
        return {
            "kilitli": self.kilitli,
            "kilit_kaynak": kaynak,
            "kilit_kalan": self.kilit_kalan(),
            "kilit_neden": neden,  # bilgi: "Teneffüs" | "Öğle arası" | "Bu saatte bu derslikte ders yok" | ""
            "duyuru_var": self.duyuru is not None,
            "kapatma_bekliyor": self.kapatma is not None,
            "temizlik_bekliyor": self.temizlik is not None or self._temizlik_suruyor,
            "yetenekler": list(YETENEKLER),
            # Kural 46: duyuru videosunu oynatacak program ("vlc" | "mpv" | ""); panel oynatamayacak tahtayı sayar.
            "video_oynatici": next((ad for ad, _ in video.oynaticilar()), ""),
            "acil_id": acil_id,
            "sinav": self._sinav_durumu(),  # {kimlik, evre, yerel_kapali} | None — ad ve liste yok
            "yoklama_acik": self.yoklama_acik(),  # yalnız bayrak: şube, öğretmen, öğrenci yok (M4)
            # USB anahtar (0.11.0): yalnız izlemenin durumu; takılı bellek, etiket, kimlik GÖNDERİLMEZ.
            "usb_izleme": self._usb_izleme_durumu,
            # 0.22.0: LightDM otomatik giriş özeti (hesap SINIFI; hesap adı, dosya yolu, içerik yok).
            "otomatik_giris": self._otomatik_giris_durumu(),
            # 0.23.0: ETAP güncellemesinin durumu (sayılar ve tarih; paket adı, yol, hata metni yok).
            "etap_guncelleme": self._etap_guncelleme_ozeti(),
            "ekranlar": ekranlar,
            "oturum": oturum,
            "acik_sure": sistem.acik_sure(),
            "makine_adi": socket.gethostname(),
            "ip": ag.get("ip", ""),
            "mac": ag.get("mac", ""),
            "platform": sistem.platform_adi(),
            "olaylar": olaylar,
            # Açılışta kilit (0.9.0): oturum kimliği ve yaşı (açılış sayacıyla; tahta saatine dayanmaz).
            **self.oturum_ozeti(),
            # A6: bağlanılan adres, kayıtlı adres listesinin özeti, envanter özeti (envanter ancak istenince gider).
            "sunucu_adresi": self._etkin_adres or self.yapi.get("sunucu", ""),
            "adres_listesi_ozet": ayar.adres_listesi_ozet(self.yapi.get("sunucular") or []),
            "envanter_ozet": envanter.ozet(env) if env else "",
        }

    # ---- ekran yardımcısından gelenler -------------------------------------
    def _komut_istemcisi(self, no: int) -> bool:
        """Bağlantı kendini kısa ömürlü komut istemcisi olarak tanıttı mı (ilk satırda `arayuz: komut`)?"""
        with self.kilit:
            ekran = self.ekranlar.get(no)
            return ekran is not None and (bool(ekran.get("komut")) or ekran["bilgi"].get("arayuz") == "komut")

    def ekran_mesaji(self, no: int, mesaj: dict):
        tur = mesaj.get("tur")
        if (
            isinstance(tur, str) and tur not in KOMUT_ILETILERI
            and not tur.startswith(("yerel_", "usb_kilit_ac", "usb_pin", "telefon_"))  # bunlar kendi reddini yanıtlar
            and self._komut_istemcisi(no)
        ):  # fmt: skip
            gunluk.warning("Yerel ileti reddedildi (no %s): komut istemcisi bu iletiyi gönderemez.", no)
            return
        if tur in ("merhaba", "ekran_durumu"):
            with self.kilit:
                if no in self.ekranlar:
                    bilgi = _ekran_bilgisi(mesaj)
                    if self.ekranlar[no].get("komut"):
                        bilgi["arayuz"] = "komut"  # komut istemcisi sonradan kendini ekran diye tanıtamaz
                    self.ekranlar[no]["bilgi"].update(bilgi)
            if tur == "merhaba" and mesaj.get("arayuz") not in GORUNMEZ_ARAYUZ and self._etkin_oturumdan(no):
                self._oturum_gor(mesaj.get("oturum_baslangic"))
            if tur == "merhaba" and mesaj.get("arayuz") != "komut" and mesaj.get("surum") not in (None, __version__):
                # Güncellemeden sonra eski sürümlü yardımcı kendini yeniden başlatır.
                self.ekranlar[no]["gonder"]({"tur": "yeniden_baslat"})
            self.bildir()
        elif tur == "kod":
            self._kod_dene(str(mesaj.get("kod", "")))
        elif tur == "video_sonuc":
            # Kural 46: ekran yardımcısı oynatıcının sonucunu bildirir; yalnız oynayan duyuru için geçerlidir.
            if mesaj.get("kod") in video.EKRAN_KODLARI and self._etkin_oturumdan(no):
                bildirilecek = None
                with self.kilit:
                    d = self.duyuru
                    if d and d.get("video") and d["video_durum"] == "oynuyor" and d["id"] == mesaj.get("id"):
                        if d["komut_id"] is None and mesaj["kod"] in video.BASARISIZ:
                            bildirilecek = self.ekranlar.get(no)  # öğretmen başlattı: neden açılmadığını görsün
                        self._video_sonucla(mesaj["kod"])
                self.yayinla()  # önce: video sayfası kalkmadan yüzer düğme gizlidir, ileti görünmezdi
                if bildirilecek:
                    bildirilecek["gonder"]({"tur": "dugme_sonuc", "islem": "video", "basarili": False,
                                            "mesaj": video.SONUC[mesaj["kod"]]})  # fmt: skip
        elif tur == "video_kalan":
            if self._etkin_oturumdan(no):
                self._video_kalan(mesaj)
        elif tur == "video_ac":
            # 0.30.0 (kural 47): yüzer düğmenin menüsünden; yalnız ekrandaki oturumun yardımcısından.
            basarili, metin = self.video_ac(mesaj.get("id")) if self._etkin_oturumdan(no) else (False, ILETI_DUGME_YETKI)
            with self.kilit:
                hedef = self.ekranlar.get(no)
            if hedef and not basarili:
                hedef["gonder"]({"tur": "dugme_sonuc", "islem": "video", "basarili": False, "mesaj": metin})
        elif tur == "gorsel_iste":
            self._gorsel_gonder(no, mesaj.get("sha256"))
        elif tur == "sayac_baslat":
            # 0.26.0: yüzer düğmeden süre sayacı; yalnız ekrandaki oturumun yardımcısından.
            if self._etkin_oturumdan(no):
                basarili, metin = self.sayac_baslat(mesaj.get("dk"))
            else:
                basarili, metin = False, ILETI_DUGME_YETKI
            with self.kilit:
                hedef = self.ekranlar.get(no)
            if hedef:
                hedef["gonder"]({"tur": "dugme_sonuc", "islem": "sayac", "basarili": basarili, "mesaj": metin})
        elif tur == "sayac_kapat":
            if self._etkin_oturumdan(no):
                kod = mesaj.get("kod")
                self.sayac_kapat(str(kod) if isinstance(kod, str) else None)
        elif tur in ("yerel_kilitle", "yerel_kapat", "yerel_yeniden_baslat"):
            # Yüzer düğme (G3): ekran yalnız ister; ayar, durum ve isteğin kaynağı burada denetlenir.
            if self._etkin_oturumdan(no):
                basarili, metin = self.dugme_islemi(tur[len("yerel_"):])
            else:
                basarili, metin = False, ILETI_DUGME_YETKI
                gunluk.warning("Yüzer düğme isteği reddedildi (no %s): ekrandaki oturumun yardımcısı değil.", no)
            with self.kilit:
                hedef = self.ekranlar.get(no)
            if hedef:
                hedef["gonder"]({"tur": "dugme_sonuc", "islem": tur[len("yerel_"):], "basarili": basarili, "mesaj": metin})
        elif tur == "cevrimdisi_ac":
            # Tek çevrimdışı düğmesi: yalnız sunucuya ulaşılamıyorken kilidi açar ve acil
            # yayını kapatır (kural 3). Sunucu dönünce yayın sürüyorsa yeniden gelir.
            if self.cevrimdisi() or not self.kayitli():
                with self.kilit:
                    if self.kilitli:
                        self.olaylar.append("Kilit sunucuya ulaşılamadığı için tahtadan açıldı.")
                    if self.acil:
                        self.olaylar.append("Acil yayın sunucuya ulaşılamadığı için tahtadan kapatıldı.")
                    sinav = self._sinav_aktif()
                    if sinav is not None:
                        # Yalnız çevrimdışılık sürdükçe geçerli: ilk başarılı yanıtta sıfırlanır ve sınav
                        # hâlâ sürüyorsa ekran geri gelir.
                        self.sinav_yerel_kapali = sinav["kimlik"]
                        self._gozetmen_kapat()
                        self.olaylar.append("Sınav ekranı sunucuya ulaşılamadığı için tahtadan kapatıldı.")
                    self._kilit_birak()
                    self.acil = None
                    self._kaydet()
                self.yayinla()
        elif tur == "kapatma_iptal":
            with self.kilit:
                iptal = self.kapatma is not None
                self.kapatma = None
                if iptal:
                    self.olaylar.append("Otomatik kapatma tahtadan iptal edildi (tahta kullanılıyor).")
                guc, self.guc_bekleyen = self.guc_bekleyen, None
                if guc is not None:
                    self.olaylar.append(
                        f"Güncelleme sonrası {GUC_ADLARI[guc['eylem']]} tahtadan iptal edildi (tahta kullanılıyor)."
                    )
                    self._kaydet()
                # Kapatma uyarısı bekleyen temizliğin geri sayımını örtüyordu: "tahta kullanılıyor" kararı onu da
                # kapsar (temizlik uyarısı hiç görülmeden çalışmasın).
                bekleyen, self.temizlik = self.temizlik, None
                if bekleyen:
                    self.sonuclar.append({
                        "komut_id": bekleyen["komut_id"], "basarili": True,
                        "cikti": "Vazgeçildi: tahtayı kullanan kişi kapatma uyarısında Vazgeç'e dokundu (tahta kullanılıyor).",
                    })  # fmt: skip
            self.yayinla()
            self.bildir()
        elif tur == "temizlik_iptal":
            with self.kilit:
                bekleyen, self.temizlik = self.temizlik, None
                if bekleyen:
                    self.sonuclar.append({
                        "komut_id": bekleyen["komut_id"], "basarili": True,
                        "cikti": "Vazgeçildi: tahtayı kullanan kişi temizliği iptal etti (tahta kullanılıyor).",
                    })  # fmt: skip
            self.yayinla()
            self.bildir()
        elif tur == "pencere_sonucu":
            # Ekran yardımcısının pencere kapatma yanıtı (yalnız sayılar); bekleyen temizlik yoksa yok sayılır.
            with self.kilit:
                olay = self._pencere_olayi
                if olay is not None:
                    self._pencere_sonucu = {
                        k: (str(mesaj[k])[:80] if k == "hata" else _sayi(mesaj[k]))
                        for k in ("istenen", "atlanan", "hata") if k in mesaj
                    }  # fmt: skip
            if olay is not None:
                olay.set()
        elif tur == "duyuru_kapat":
            with self.kilit:
                if self.duyuru and self.duyuru["kapatilabilir"]:
                    self._video_sonucla("kapatildi")
                    self.duyuru = None
                    self.olaylar.append("Duyuru tahtadan kapatıldı.")
            self.yayinla()
            self.bildir()
        # ---- gözetmen (A4): yalnız sınav ekranı açıkken anlamlıdır --------------------------
        elif tur == "gozetmen_kod":
            self._gozetmen_kod(str(mesaj.get("kod", "")))
        elif tur == "gozetmen_yoklama":
            self._gozetmen_yoklama_ac()
        elif tur == "gozetmen_kaydet":
            self._gozetmen_kaydet(mesaj.get("gelmeyen"))
        elif tur == "gozetmen_cikis":
            with self.kilit:
                self._gozetmen_kapat()
                self.gozetmen_hata = ""
            self.yayinla()
        # "gozetmen_sinavi_kapat" sonraya bırakıldı (açık soru): bilinmeyen ileti yok sayılır.
        # ---- ders yoklaması (A5): ekran yardımcısı ve `tahta-ajan yoklama` kısayolu --------------
        elif tur == "yoklama_ac":
            self._yoklama_ac()
        elif tur == "yoklama_pin":
            self._yoklama_pin(mesaj.get("kod", ""), mesaj.get("pin", ""))
        elif tur == "yoklama_sec":
            self._yoklama_sec(mesaj)
        elif tur == "yoklama_isaret":
            self._yoklama_isaret(mesaj.get("id"))
        elif tur == "yoklama_temizle":
            self._yoklama_temizle()
        elif tur == "yoklama_sayfa":
            self._yoklama_sayfa(mesaj.get("yon"))
        elif tur == "yoklama_kaydet":
            self._yoklama_asama("liste", "onay")
        elif tur == "yoklama_geri":
            self._yoklama_asama("onay", "liste")
        elif tur == "yoklama_onayla":
            self._yoklama_onayla()
        elif tur == "yoklama_kod_pin":
            # "Başka öğretmen (kod ve PIN)": takılı anahtar bu yoklamada yok sayılır.
            with self.kilit:
                y = self.yoklama
                if y is not None and y["usb"] and y["asama"] == "pin" and not y["istek"]:
                    y.update(usb=False, hata="", son_dokunma=time.monotonic())
            self.yayinla()
        # ---- USB anahtar (0.11.0): yetki bellekten gelir, iletiden değil (bellek takılı ve tanınmışken etkili) ----
        elif tur in ("usb_kilit_ac", "usb_pin"):
            # Kilit açma yalnız ekrandaki oturumun görünür yardımcısından (yüzer düğmeyle aynı daraltma, 0.9.0):
            # anahtar tanınmışken arka plandaki başka bir hesabın süreci ya da komut istemcisi kilidi açamasın.
            if not self._etkin_oturumdan(no):
                gunluk.warning("USB kilit açma isteği reddedildi (no %s): ekrandaki oturumun yardımcısı değil.", no)
            elif tur == "usb_kilit_ac":
                self._usb_kilit_iste()
            else:
                self._usb_pin_gir(mesaj.get("pin", ""))
        # ---- telefon kodu (0.31.0): yalnız ekrandaki oturumun görünür yardımcısından ----
        elif tur in ("telefon_kilit_ac", "telefon_pin", "telefon_vazgec"):
            if not self._etkin_oturumdan(no):
                gunluk.warning("Telefon kodu isteği reddedildi (no %s): ekrandaki oturumun yardımcısı değil.", no)
            elif tur == "telefon_kilit_ac":
                self._telefon_iste()
            elif tur == "telefon_pin":
                self._telefon_kod_gir(mesaj.get("kod", ""), mesaj.get("pin", ""))
            else:
                with self.kilit:
                    self._telefon_pin = None
                self.yayinla()
        elif tur == "usb_vazgec":
            with self.kilit:
                self._usb_pin = None
            self.yayinla()
        elif tur == "usb_bildirim_kapat":
            with self.kilit:
                no = mesaj.get("bildirim_no")
                if _tamsayi_mi(no) and no == self._usb_bildirim_no:
                    self._usb_bildirim_kapali = no
            self.yayinla()
        elif tur == "yoklama_kapat":
            with self.kilit:
                belirtec = self._yoklama_kapat()
            self._yoklama_bitir_gonder(belirtec)
            self.yayinla()
            self.bildir()
        # ---- arıza bildirimi (A6): kısa ömürlü arıza penceresi (`arayuz: komut`) ----------------
        elif tur == "ariza":
            basarili, metin = self.ariza_bildir(mesaj.get("kategori"), mesaj.get("aciklama"))
            with self.kilit:
                hedef = self.ekranlar.get(no)
            if hedef:
                # Pencereye yalnız sonuç iletisi gider (sır ve kuyruk içeriği gitmez; kural 5).
                hedef["gonder"]({"tur": "ariza_sonuc", "basarili": basarili, "mesaj": metin})

    # ---- arıza bildirimi (A6) ----------------------------------------------------------
    def ariza_bildir(self, kategori, aciklama) -> tuple[bool, str]:
        """Tahtadan arıza kaydı: denetler, kuyruğa yazar, sunucuya hemen iletmeyi dener.

        Sunucu en çok ARIZA_ONAY_BEKLEME_SN içinde `ariza_alindi` ile aldığını söylerse "iletildi",
        demezse "tahtada bekletiliyor" denir; kayıt kuyrukta kalır ve sonraki bağlantıda iletilir.
        """
        kategori = str(kategori or "")
        if kategori not in ARIZA_KATEGORILERI:
            return False, ILETI_ARIZA_KATEGORI
        if not self.kayitli() or self.onay_bekliyor:
            return False, ILETI_ARIZA_KAYITSIZ
        aciklama = ariza_aciklamasi(aciklama)
        sinif = sistem.etkin_oturum().get("sinif", "")  # yalnız hesap SINIFI (kural 6)
        with self.kilit:
            simdi = time.monotonic()
            while self._ariza_zamanlari and simdi - self._ariza_zamanlari[0] >= 3600:
                self._ariza_zamanlari.popleft()
            if len(self._ariza_zamanlari) >= ARIZA_SAATLIK_EN_COK:
                return False, ILETI_ARIZA_SINIR
            self._ariza_kuyrugu_buda()
            if len(self.ariza_kuyrugu) >= ARIZA_KUYRUK_EN_COK:
                return False, ILETI_ARIZA_KUYRUK
            yerel_id = secrets.token_hex(8)
            self.ariza_kuyrugu.append({
                "yerel_id": yerel_id, "kategori": kategori, "aciklama": aciklama,
                "oturum_sinifi": sinif, "tahta_zamani": int(time.time()),
            })  # fmt: skip
            self._ariza_zamanlari.append(simdi)
            olay = threading.Event()
            self._ariza_olaylari[yerel_id] = olay
            self._kaydet()
        self.bildir()
        iletildi = olay.wait(ARIZA_ONAY_BEKLEME_SN)
        with self.kilit:
            self._ariza_olaylari.pop(yerel_id, None)
        return True, ILETI_ARIZA_ILETILDI if iletildi else ILETI_ARIZA_BEKLIYOR

    def _ariza_kuyrugu_buda(self):
        """7 günden eski bekleyen bildirimleri atar (çağıran self.kilit'i tutar)."""
        sinir = time.time() - ARIZA_OMUR_SN
        eski = [a for a in self.ariza_kuyrugu if a["tahta_zamani"] < sinir]
        if eski:
            self.ariza_kuyrugu = [a for a in self.ariza_kuyrugu if a["tahta_zamani"] >= sinir]
            self.olaylar.append(f"{len(eski)} arıza bildirimi 7 gün içinde sunucuya iletilemediği için silindi.")
            self._kaydet()

    def _gonderilecek_arizalar(self) -> list[dict]:
        with self.kilit:
            self._ariza_kuyrugu_buda()
            return [dict(a) for a in self.ariza_kuyrugu[:ARIZA_KUYRUK_EN_COK]]

    # ---- envanter (A6) ---------------------------------------------------------------
    def donanim_tazele(self, zorla: bool = False):
        """Ham donanım okumalarını açılışta ve 6 saatte bir (ya da `envanter` komutunda) yeniler."""
        with self._donanim_kilidi:
            if not zorla and self._donanim is not None and time.monotonic() - self._donanim_zamani < ENVANTER_YENILEME_SN:
                return
            try:
                ham = sistem.donanim_bilgisi()
            except Exception:  # envanter hiçbir koşulda ajanı düşürmez
                gunluk.exception("Donanım bilgisi okunamadı")
                ham = {}
            self._donanim, self._donanim_zamani = ham, time.monotonic()

    def envanter_al(self) -> dict | None:
        """Gönderilecek envanter (§5.4); donanım henüz okunmadıysa None."""
        if self._donanim is None:
            return None
        with self.kilit:
            ekranlar = [dict(e["bilgi"]) for e in self.ekranlar.values() if e["bilgi"].get("arayuz") not in GORUNMEZ_ARAYUZ]
        return envanter.topla(self._donanim, envanter.ekran_cozunurlugu(ekranlar))

    def _istek_govdesi(self, sonuclar: list, bekle: int, komut_al: bool = True) -> dict:
        """`/ajan/bekle` gövdesi: durum + (varsa) bekleyen arızalar + (istendiyse) envanter."""
        env = self.envanter_al()
        govde = {"surum": __version__, "durum": self.durum_ozeti(env), "sonuclar": sonuclar, "bekle": bekle}
        if not komut_al:
            govde["komut_al"] = False
        arizalar = self._gonderilecek_arizalar()
        if arizalar:
            govde["arizalar"] = arizalar
        ozet = govde["durum"]["envanter_ozet"]
        if komut_al and env is not None and self._envanter_iste and (
            ozet != self._envanter_gonderilen
            or time.monotonic() - self._envanter_gonderim_zamani >= ENVANTER_YENIDEN_SN
        ):
            govde["envanter"] = env
        return govde

    def _altyapi_yanit(self, yanit: dict, govde: dict):
        """Yanıttaki `ariza_alindi` (kuyruktan sil) ve `envanter_iste` alanlarını işler (eski sunucuda yoklar)."""
        alinan = yanit.get("ariza_alindi")
        if isinstance(alinan, list):
            alinan = {str(a) for a in alinan}
            with self.kilit:
                once = len(self.ariza_kuyrugu)
                self.ariza_kuyrugu = [a for a in self.ariza_kuyrugu if a["yerel_id"] not in alinan]
                if len(self.ariza_kuyrugu) != once:
                    self._kaydet()
                for yerel_id in alinan:
                    olay = self._ariza_olaylari.get(yerel_id)
                    if olay:
                        olay.set()
        if "envanter" in govde:
            self._envanter_gonderilen = govde["durum"].get("envanter_ozet")
            self._envanter_gonderim_zamani = time.monotonic()
        if "envanter_iste" in yanit:
            self._envanter_iste = bool(yanit["envanter_iste"])

    def _kod_dene(self, kod: str):
        if self.sinav_ekrani_acik():
            # Sınav ekranında ortak kilit kodu kabul edilmez (kod öğrencilerce görülebilir); deneme
            # sayılmaz. Sınav ekranı panelden, gözetmen koduyla değil, süre bitince ya da kural 3 ile kalkar.
            self.yayinla()
            return
        with self.kilit:
            if self._kod_dogru(kod):
                program = self._program_kilidi()
                self._kilit_birak()
                self.olaylar.append("Program kilidi tahtadan kodla açıldı." if program else "Kilit tahtadan kodla açıldı.")
                self._kaydet()
        self.yayinla()
        self.bildir()

    # ---- komutlar ----------------------------------------------------------
    def komut_uygula(self, komut: dict) -> tuple[bool, str] | None:
        """Komutu uygular: (başarılı, çıktı). None: sonuç sonra gelecek (oturum temizliği)."""
        tur = komut.get("tur")
        veri = komut.get("veri") or {}
        if tur == "kilitle":
            if veri.get("kaynak") == "program":
                return self._program_kilitle(veri)
            with self.kilit:
                # İdare kilidi süresizdir; program kilidinin üstüne gelirse onu ezer.
                self._kilit_birak()
                self.kilitli = True
                self.kilit_kaynak = "idare"
                self._telefon_devam = None
                self._kaydet()
            self.yayinla()
            return True, self._ekran_notu("Kilitlendi.")
        if tur == "kilit_ac":
            with self.kilit:
                if veri.get("kaynak") == "program" and not self._program_kilidi():
                    # Program açması idarenin elle koyduğu kilide dokunmaz.
                    neden = "İdare kilidi var" if self.kilitli else "Program kilidi yok"
                    return True, f"{neden}; uygulanmadı."
                self._kilit_birak()
                self._kaydet()
            self.yayinla()
            return True, "Kilit açıldı."
        if tur == "duyuru":
            kimlik = veri.get("duyuru_id")
            if veri.get("liste") is True:
                return True, video.SONUC["listede"]  # liste `ayar.video_listesi` durumuyla gelir
            with self.kilit:
                # 0.25.0: duran duyurunun tam ekranı yalnız kilidi AÇIK tahtada bir kez görünür; kilitli tahtada
                # duyuru kilit ekranında durur (ayar.duran_duyurular), ekranın üstüne tam ekran açılmaz.
                if veri.get("duran") is True and self.kilitli:
                    return True, "Tahta kilitli; duyuru kilit ekranında duruyor."
                vid = video.coz(veri.get("video"))
                if vid and self.kilitli:
                    return True, video.SONUC["kilitli"]
                self._video_sonucla("kesildi")  # yerine yeni duyuru geldi
                # Tek duyuru tutulur: sonra gelen öncekinin yerine geçer.
                self.duyuru = {
                    "id": kimlik if isinstance(kimlik, int) and not isinstance(kimlik, bool) else None,
                    "baslik": str(veri.get("baslik", ""))[:200],
                    "metin": str(veri.get("metin", ""))[:4000],
                    "bitis": time.time() + max(5, int(veri.get("sure_sn", 60))),
                    "kapatilabilir": bool(veri.get("kapatilabilir", True)),
                    "bicim": veri.get("bicim") is True,
                    "gorseller": gorsel.coz(veri.get("gorseller")),
                    "gorsel_sn": gorsel.donus_coz(veri.get("gorsel_sn")),
                }
                if vid:
                    # Video inince ve ekran uygun olunca başlar (`_video_denetle`); sonuç o zaman bildirilir.
                    self.duyuru.update(video=vid, video_durum="bekliyor", komut_id=komut.get("id"),
                                       pencere=self.duyuru["bitis"])  # fmt: skip
                acil_suruyor = self.acil is not None
            self.yayinla()
            if vid:
                return None
            if acil_suruyor:
                return True, "Duyuru alındı; acil yayın bitince kalan süresiyle görünecek."
            return True, self._ekran_notu("Duyuru gösterildi.")
        if tur == "duyuru_kaldir":
            kimlik = veri.get("duyuru_id")
            with self.kilit:
                if kimlik is not None and (self.duyuru is None or self.duyuru.get("id") != kimlik):
                    # Panelde durdurulan yayın artık ekranda değil (yerine başka duyuru geçti).
                    return True, "Ekrandaki duyuru başka; dokunulmadı."
                self._video_sonucla("durduruldu")
                self.duyuru = None
            self.yayinla()
            return True, "Duyuru kaldırıldı."
        if tur == "tani":
            parca = urlsplit(self.yapi.get("sunucu", ""))
            with self.kilit:
                ekranlar = [dict(e["bilgi"]) for e in self.ekranlar.values()]
            rapor = tani.topla(
                parca.hostname or "", parca.port or 443, self.sunucu_saat, ekranlar, self.sinav_tani_metni(),
                sunucular=ayar.adres_sirasi(self.yapi), kilit=self.kilit_tani_metni(), dugme=self.dugme_tani_metni(),
                usb=self.usb_tani_bilgisi(), etap=self._etap_guncelleme_ozeti(),
            )
            return True, json.dumps(rapor, ensure_ascii=False)
        if tur == "guncelle":
            return self._guncelle(veri)
        if tur == "envanter":
            # Çıktı envanterin kendisidir; sunucu onu saklar ("Envanter alındı."). Özet aynı önbellekten.
            self.donanim_tazele(zorla=True)
            env = self.envanter_al() or envanter.topla({})
            self._envanter_gonderilen = envanter.ozet(env)
            self._envanter_gonderim_zamani = time.monotonic()
            return True, json.dumps(env, ensure_ascii=False)
        if tur == "temizlik":
            return self._temizlik_baslat(komut.get("id"), veri)
        if tur == "kapat" and int(veri.get("uyari_sn", 0) or 0) > 0:
            # Uyarılı (otomatik) kapatma acil yayın sürerken uygulanmaz: bilinçli atlama,
            # hata değildir. Panelden verilen uyarısız kapatma ise her durumda uygulanır; yalnız tahtada paket
            # kuruluyorsa kural 40 geçerlidir (aşağıda).
            if self.acil is not None and self.acil["bitis"] > time.time():
                return True, "Acil yayın sürüyor; otomatik kapatma uygulanmadı."
            if self.sinav_ekrani_acik():
                return True, "Sınav sürüyor; otomatik kapatma uygulanmadı."
            # Uyarılı kapatma: tahta kullanılıyorsa (kilitli değil ve ekranı varsa)
            # önce geri sayım gösterilir; kullanan kişi vazgeçebilir. Kilitli ya da
            # oturumsuz tahtada uyaracak kimse yoktur, doğrudan kapanır. Yoklama açıkken tahta
            # kilitli olsa da kullanılıyordur (A5): önce uyarı gösterilir.
            with self.kilit:
                gorunur = any(e["bilgi"].get("arayuz") not in GORUNMEZ_ARAYUZ for e in self.ekranlar.values())
                if gorunur and (not self.kilitli or self.yoklama_acik()):
                    self.kapatma = {
                        "bitis": time.time() + min(600, int(veri["uyari_sn"])),
                        "neden": str(veri.get("neden", ""))[:200],
                    }
            if self.kapatma:
                self.yayinla()
                return True, "Kapatma uyarısı gösterildi; vazgeçilmezse süre sonunda kapanacak."
        if tur in ("kapat", "yeniden_baslat"):
            # 0.23.0 (kural 40): ETAP güncellemesi kuruluyorsa beklenir; kurulum yarıda kesilmez. Acil yayın ya da
            # sınav sürüyorsa bekletilen eylem zaten düşeceği için baştan "uygulanmadı" denir (panel yanılmasın).
            if self.etap_suruyor():
                engel = self._guc_engeli()
                if engel:
                    metin = f"Tahtada paket kuruluyor ve {engel}; {GUC_ADLARI[tur]} uygulanmadı."
                    with self.kilit:
                        self.olaylar.append(metin)
                    return True, metin
                self._guc_ertele(tur)
                return True, ILETI_GUC_ERTELENDI[tur]
            # Sonuç önce bildirilir; makine kapanınca bildirecek kimse kalmaz. Uygulanırken yeniden denetlenir.
            self.zamanla(3.0, lambda: self._guc_uygula(tur, "sunucu"))
            return True, "Komut alındı; üç saniye içinde uygulanacak."
        return False, f"Bilinmeyen komut: {tur}"

    def _program_kilitle(self, veri: dict) -> tuple[bool, str]:
        """Süreli program kilidi. İdare kilidinin üstüne uygulanmaz (bilinçli atlama)."""
        try:
            sure = int(veri.get("sure_sn") or 0)
        except (TypeError, ValueError):
            sure = 0
        if sure <= 0:
            return True, "Kilit süresi geçmiş; uygulanmadı."
        sure = min(sure, PROGRAM_KILIDI_EN_UZUN_SN)
        neden = str(veri.get("neden") or "")
        neden = neden if neden in PROGRAM_NEDENLERI else "Teneffüs"
        acilis = str(veri.get("acilis") or "")
        acilis = acilis if _saat_gecerli(acilis) else ""
        with self.kilit:
            if self.kilitli and self.kilit_kaynak != "program":
                return True, "Zaten idare kilidinde; uygulanmadı."
            self.kilitli = True
            self.kilit_kaynak = "program"
            self._telefon_devam = None
            self.kilit_bitis = time.monotonic() + sure
            self.kilit_neden = neden
            self.kilit_acilis = acilis
            self._kaydet()
        self.yayinla()
        return True, self._ekran_notu(f"Program kilidi: {neden}, {sure // 60} dk.")

    # ---- oturum temizliği (K7) ---------------------------------------------------------------
    def _temizlik_baslat(self, komut_id, veri: dict) -> tuple[bool, str] | None:
        """Temizliği başlatır. Hemen sonuçlanan durumlarda (atlama) sonuç döner; temizlik başladıysa None
        döner ve sonuç temizlik bitince (ya da vazgeçilince) `sonuclar`a eklenir (komut "iletildi" kalır).

        Yalnız ORTAK hesapta (ogretmen/ogrenci) çalışır; etapadmin ve kişisel hesapta asla. Kullanılan
        tahtada (ekran var, kilitli değil) önce 60 sn geri sayım ve Vazgeç gösterilir; kilitli ya da
        ekransız tahtada uyarısız çalışır (kapatma uyarısıyla aynı kural).
        """
        if self.acil is not None and self.acil["bitis"] > time.time():
            return True, "Atlandı: acil yayın sürüyor."
        if self.sinav_ekrani_acik():
            return True, "Atlandı: sınav sürüyor."
        if self.yoklama_acik():
            return True, "Atlandı: ders yoklaması açık (tahta kullanılıyor)."
        hesaplar = veri.get("hesaplar")
        izinli = [str(h) for h in hesaplar] if isinstance(hesaplar, list) else None
        if sistem.ortak_oturum(izinli) is None:
            return True, "Atlandı: oturum ortak hesap değil (yalnız öğretmen/öğrenci hesabı temizlenir)."
        with self.kilit:
            if self.temizlik is not None or self._temizlik_suruyor:
                return True, "Atlandı: temizlik zaten sürüyor."
            gorunur = any(e["bilgi"].get("arayuz") not in GORUNMEZ_ARAYUZ for e in self.ekranlar.values())
            if gorunur and not self.kilitli:
                self.temizlik = {"komut_id": komut_id, "bitis": time.time() + TEMIZLIK_UYARI_SN, "izinli": izinli}
                uyarili = True
            else:
                self._temizlik_suruyor = True
                uyarili = False
        if uyarili:
            self.yayinla()
            self.bildir()
        else:
            self.arka_plan(lambda: self._temizlik_yap(komut_id, izinli))
        return None

    def _temizlik_suresi_denetle(self) -> bool:
        """Geri sayımı biten temizliği başlatır (bekçi çağırır); başlattıysa True."""
        with self.kilit:
            if self.temizlik is not None and self.kapatma is not None:
                # Kapatma uyarısı ekrandayken temizlik geri sayımı görünmez: süre durur; kapatma kalkınca temizlik
                # uyarısı baştan (60 sn) gösterilir.
                self.temizlik["bitis"] = max(self.temizlik["bitis"], time.time() + TEMIZLIK_UYARI_SN)
                return False
            if self.temizlik is None or self.temizlik["bitis"] > time.time():
                return False
            bekleyen, self.temizlik = self.temizlik, None
            self._temizlik_suruyor = True
        self.yayinla()
        self.arka_plan(lambda: self._temizlik_yap(bekleyen["komut_id"], bekleyen.get("izinli")))
        return True

    def _temizlik_yap(self, komut_id, izinli=None):
        """Adımları sırayla yapar ve sonucu ekler. Hiçbir adımın hatası diğerini durdurmaz."""
        try:
            basarili, cikti = self._temizlik_adimlari(izinli)
        except Exception as hata:  # rapor her durumda gider
            gunluk.exception("Oturum temizliği başarısız")
            basarili, cikti = False, f"Hata: {type(hata).__name__}"
        with self.kilit:
            self._temizlik_suruyor = False
            self.sonuclar.append({"komut_id": komut_id, "basarili": basarili, "cikti": cikti[:600]})
        self.bildir()

    def _temizlik_adimlari(self, izinli=None) -> tuple[bool, str]:
        from . import temizlik

        kuru = os.environ.get("TAHTA_AJAN_BENZETIM") == "1"
        # Oturum geri sayım sırasında değişmiş olabilir: yeniden denetlenir.
        oturum = sistem.ortak_oturum(izinli)
        if oturum is None:
            return True, "Atlandı: oturum ortak hesap değil (yalnız öğretmen/öğrenci hesabı temizlenir)."
        parcalar = []
        if oturum.get("tur") != "x11":
            parcalar.append("Pencereler: atlandı (yalnız X11 oturumunda yapılır)")
        else:
            parcalar.append(temizlik.pencere_ozeti(self._pencereleri_kapat(kuru, oturum.get("uid")), kuru))
        sonuc = sistem.tarayici_temizligi(oturum, kuru)
        parcalar.append(temizlik.tarayici_ozeti(sonuc))
        if kuru:
            parcalar.append("BENZETİM: hiçbir şey kapatılmadı ve silinmedi")
        hatali = bool(sonuc.get("hata_metni")) or bool(sonuc.get("hata")) \
            or bool((sonuc.get("surecler") or {}).get("kalan_aileler"))  # fmt: skip
        return not hatali, ("Tamamlandı" if not hatali else "Kısmen yapıldı") + " · " + " · ".join(parcalar)

    def _pencereleri_kapat(self, kuru: bool, uid=None) -> dict | None:
        """Temizlenen oturumun (kullanıcı kimliği `uid`) görünür ekran yardımcısından pencere kapatmayı ister
        ve yanıtını en çok 15 sn bekler. Kullanıcı değiştirmede arka planda açık kalan etapadmin ya da
        kişisel oturumun yardımcısı da bağlı olabilir: kimliği eşleşmeyen yardımcıya istek GİTMEZ."""
        if uid is None:
            return {"hata": "oturumun kullanıcı kimliği bilinmiyor"}
        with self.kilit:
            hedef = next(
                (e for e in self.ekranlar.values()
                 if e["bilgi"].get("arayuz") not in GORUNMEZ_ARAYUZ and e.get("uid") == uid), None
            )  # fmt: skip
            if hedef is None:
                return {"hata": "oturumun ekran yardımcısı bağlı değil"}
            olay = self._pencere_olayi = threading.Event()
            self._pencere_sonucu = None
        hedef["gonder"]({"tur": "pencereleri_kapat", "kuru": kuru, "uid": uid})
        olay.wait(TEMIZLIK_PENCERE_BEKLEME_SN)
        with self.kilit:
            sonuc, self._pencere_sonucu, self._pencere_olayi = self._pencere_sonucu, None, None
        return sonuc

    def _ekran_notu(self, metin: str) -> str:
        if not self._gorunur_ekran_var():
            return metin + " (Uyarı: bağlı ekran yardımcısı yok; ekranda görünmüyor olabilir.)"
        return metin

    def _guncelle(self, veri: dict) -> tuple[bool, str]:
        beklenen = str(veri.get("sha256", ""))
        if veri.get("surum") == __version__:
            return True, "Zaten güncel."
        if self.etap_suruyor():
            return False, ILETI_GUNCELLEME_SURUYOR
        try:
            kod, icerik, _ = self.istemci.istek("GET", "/ajan/paket", zaman_asimi=60, ham=True)
        except BaglantiHatasi as hata:
            return False, f"Paket indirilemedi: {hata}"
        if kod != 200:
            return False, f"Paket indirilemedi: HTTP {kod}"
        if not beklenen or hashlib.sha256(icerik).hexdigest() != beklenen:
            return False, "Paket özeti tutmuyor; kurulmadı."
        hedef = ayar.durum_dizini() / "tahta-ajan.deb"
        hedef.parent.mkdir(parents=True, exist_ok=True)
        hedef.write_bytes(icerik)
        return sistem.paket_kur(str(hedef))

    # ---- sunucu döngüsü ------------------------------------------------------
    def _istemci_kur(self):
        """ajan.json'u okur ve etkin adrese istemci kurar.

        Etkin adres önce birincildir ("sunucu"); art arda 3 bağlantı hatasında listedeki sıradakine
        geçilir (_adres_hatasi). Birincil dışarıdan değişirse (`tahta-ajan sunucu ADRES`) ona dönülür.
        """
        self.yapi = ayar.oku()
        sira = ayar.adres_sirasi(self.yapi)
        if not sira:
            self.istemci = None
            return
        if sira[0] != self._birincil_son or self._etkin_adres not in sira:
            self._birincil_son, self._etkin_adres, self._adres_hata = sira[0], sira[0], 0
        self.istemci = Istemci(
            self._etkin_adres, self.yapi.get("parmak_izi", ""), self.yapi.get("tahta_id"), self.yapi.get("anahtar", "")
        )

    def _adres_hatasi(self):
        """Bağlantı hatası (parmak izi dahil) sayar; eşikte listedeki sıradaki adrese geçer."""
        sira = ayar.adres_sirasi(self.yapi)
        self._adres_hata += 1
        if self._adres_hata < ADRES_HATA_ESIGI or len(sira) < 2:
            return
        konum = sira.index(self._etkin_adres) if self._etkin_adres in sira else -1
        self._etkin_adres = sira[(konum + 1) % len(sira)]
        self._adres_hata = 0
        gunluk.warning("Sunucuya %s kez ulaşılamadı; sıradaki adres denenecek: %s", ADRES_HATA_ESIGI, self._etkin_adres)

    def _adres_basarili(self):
        """Birincil olmayan adreste ilk başarılı yanıt: o adres kalıcı olarak birincil olur."""
        self._adres_hata = 0
        if not self._etkin_adres or self._etkin_adres == self.yapi.get("sunucu"):
            return
        yapi = ayar.oku()
        if not yapi.get("sunucu"):
            return
        yapi["sunucu"] = self._etkin_adres
        try:
            ayar.yaz(yapi)
        except OSError as hata:
            gunluk.warning("ajan.json yazılamadı: %s", hata)
            return
        self.yapi = yapi
        self._birincil_son = self._etkin_adres
        with self.kilit:
            self.olaylar.append(f"Sunucuya yeni adresten ulaşıldı: {self._etkin_adres}")

    def _adres_listesi_isle(self, deger):
        """Sunucunun bildirdiği adres listesi (durum tabanlı; anahtar yoksa dokunulmaz, boşsa silinmez)."""
        liste = ayar.adresler_dogrula(deger)
        if not liste or liste == self.yapi.get("sunucular"):
            return
        yapi = ayar.oku()
        if not yapi.get("sunucu"):
            return
        yapi["sunucular"] = liste
        try:
            ayar.yaz(yapi)
        except OSError as hata:
            gunluk.warning("ajan.json yazılamadı: %s", hata)
            return
        self.yapi = yapi
        gunluk.info("Sunucu adres listesi güncellendi (%s adres).", len(liste))

    def _yanit_isle(self, yanit: dict):
        ayarlar = yanit.get("ayar") or {}
        degisti = False
        with self.kilit:
            # Tahtadan (çevrimdışıyken) kapatılan sınav yalnız çevrimdışılık sürdükçe kapalı kalır.
            yerel_sifirlandi = self.sinav_yerel_kapali is not None
            self.sinav_yerel_kapali = None
            self.sunucu_saat = ayarlar.get("sunucu_saat", self.sunucu_saat)
            program = gun_programi.coz(ayarlar.get("gun_programi"))
            ham_program = ayarlar.get("gun_programi")
            omur = ham_program.get("gecerli_sn") if isinstance(ham_program, dict) else 0
            omur = min(86400, max(0, omur)) if type(omur) is int else 0
            if not omur:
                program = None
            if program != self.gun_programi:
                self.gun_programi, degisti = program, True
            self.gun_programi_bitis = time.monotonic() + omur if program is not None else 0.0
            # Saat farkı (0.24.0): sunucunun `saat_sn`'si ile tahtanın yerel saati. Ölü bölge ve oynama payı
            # `gun_programi.saat_farki`'ndadır; küçük oynama `degisti` yapmaz (her yanıtta yayın tetiklenmesin).
            sunucu_sn = gun_programi.saat_sn_coz(ham_program.get("saat_sn")) if isinstance(ham_program, dict) else None
            if program is None or sunucu_sn is None:
                fark = None
            else:
                yerel = time.localtime()
                fark = gun_programi.saat_farki(sunucu_sn, yerel.tm_hour * 3600 + yerel.tm_min * 60 + yerel.tm_sec,
                                               self.gun_programi_saat_farki)
            if (fark or 0) != (self.gun_programi_saat_farki or 0):
                degisti = True
            self.gun_programi_saat_farki = fark
            if "okul_adi" in ayarlar and ayarlar["okul_adi"] != self.okul_adi:
                self.okul_adi, degisti = ayarlar["okul_adi"], True
            if "kilit_kodu" in ayarlar and ayarlar["kilit_kodu"] != self.kilit_kodu:
                self.kilit_kodu, degisti = ayarlar["kilit_kodu"], True
            # Okul kimliği: anahtar yoksa (0.1.x sunucu) mevcut görünüme dokunulmaz.
            if "tema" in ayarlar:
                tema = ayar.palet_dogrula(ayarlar["tema"])
                if tema != self.tema:
                    self.tema, degisti = tema, True
            if isinstance(ayarlar.get("tahta"), dict):
                bilgi = {"ad": _kisa(ayarlar["tahta"].get("ad")), "derslik": _kisa(ayarlar["tahta"].get("derslik"))}
                if bilgi != self.tahta_bilgi:
                    self.tahta_bilgi, degisti = bilgi, True
            # Yüzer düğme (G3): durum tabanlı. Alan yoksa (eski sunucu) düğme kalkar; yanıt hiç gelmezse
            # (sunucu kapalı) durum.json'daki son ayar geçerli kalır.
            dugme = _dugme_coz(ayarlar.get("dugme")) if "dugme" in ayarlar else None
            if dugme != self.dugme:
                self.dugme, degisti = dugme, True
        # Otomatik giriş (0.22.0): durum tabanlı; anahtar yoksa ("dokunma" ya da eski sunucu) dokunulmaz.
        if "otomatik_giris" in ayarlar:
            self._otomatik_giris_isle(ayarlar["otomatik_giris"])
        # Adres listesi (A6): durum tabanlı; anahtar yoksa (eski sunucu ya da boş liste) dokunulmaz.
        if "sunucu_adresleri" in ayarlar:
            self._adres_listesi_isle(ayarlar["sunucu_adresleri"])
        # Acil yayın durumu: anahtar hiç yoksa (eski sunucu) dokunulmaz; null gelirse temizlenir.
        acil_degisti = "acil" in ayarlar and self._acil_isle(ayarlar["acil"])
        # Duran duyurular (0.25.0): anahtar hiç yoksa (eski sunucu) dokunulmaz; null ya da boş liste temizler.
        # Ayrı bayrak: acil_degisti sunucuya erken bildirim de yapar; duran duyuru yalnız ekranı yeniler.
        duran_degisti = "duran_duyurular" in ayarlar and self._duran_isle(ayarlar["duran_duyurular"])
        if "videolar" in ayarlar:
            with self.kilit:
                self.videolar = video.liste_coz(ayarlar["videolar"])
                self._video_ayar_geldi = True
        # Faaliyet bildirimi (0.27.0): anahtar yoksa (eski sunucu ya da yetenek bildirilmedi) dokunulmaz.
        if "video_listesi" in ayarlar:
            duran_degisti = self._video_liste_isle(ayarlar["video_listesi"]) or duran_degisti
        if "faaliyet" in ayarlar:
            duran_degisti = self._faaliyet_isle(ayarlar["faaliyet"]) or duran_degisti
        # Sayaçlar (0.26.0): anahtar yoksa (eski sunucu) dokunulmaz.
        duran_degisti = self._sayac_isle(ayarlar) or duran_degisti
        # Sınav durumu (A4): anahtar hiç yoksa (eski sunucu) dokunulmaz; null gelirse temizlenir.
        sinav_degisti = ("sinav" in ayarlar and self._sinav_isle(ayarlar["sinav"])) or yerel_sifirlandi
        acil_degisti = acil_degisti or sinav_degisti
        # Ders yoklaması (A5): durum tabanlı, yalnız açık/kapalı. Anahtar yoksa (eski sunucu) dokunulmaz.
        # durum.json'a yazılmaz; ilk yanıtta yeniden gelir.
        if "yoklama_etkin" in ayarlar:
            etkin = bool(ayarlar["yoklama_etkin"])
            with self.kilit:
                if etkin != self.yoklama_etkin:
                    self.yoklama_etkin, acil_degisti = etkin, True
        # USB anahtar (0.11.0): durum tabanlı, yalnız açık/kapalı. Alan yoksa (eski sunucu) izleme kapalı kalır.
        usb = ayarlar.get("usb_anahtar")
        usb_etkin = (isinstance(usb, dict) and usb.get("etkin") is True) if "usb_anahtar" in ayarlar else None
        if self._usb_izlemeyi_ayarla(usb_etkin):
            acil_degisti = True
        if self._telefon_isle(ayarlar.get("telefon_kodu")):
            acil_degisti = True
        logo_degisti = False
        if "logo_sha256" in ayarlar:
            sha = ayarlar["logo_sha256"]
            if sha is None and self.logo_sha is not None:
                ayar.logo_sil()
                with self.kilit:
                    self.logo, self.logo_sha = None, None
                logo_degisti = True
            elif _sha_gecerli(sha) and sha != self.logo_sha:
                # İndirme kilit tutulmadan yapılır: ekran ve komutlar beklemez.
                logo_degisti = self._logo_indir(sha)
        if degisti or logo_degisti:
            with self.kilit:
                self._kaydet()
        if logo_degisti:
            self.marka_yayinla()
        if degisti or logo_degisti or acil_degisti or duran_degisti:
            self.yayinla()
        if acil_degisti:
            self.bildir()  # acil_id sunucuya beklemeden gitsin (teslim kaydı)

    def _otomatik_giris_isle(self, deger):
        """`ayar.otomatik_giris`'i uygular (kural 39). Bozuk değer ve listede olmayan hesap uygulanmaz.

        Giriş ekranı yeniden başlatılmaz; ayar bir sonraki açılışta geçerlidir. Olay metni hesap sınıfı taşır."""
        if not isinstance(deger, dict) or "hesap" not in deger:
            return
        hesap = deger["hesap"]
        if hesap is not None and not isinstance(hesap, str):
            return
        simdi = time.monotonic()
        if (hesap == self._og_istek and self._og_zaman is not None
                and simdi - self._og_zaman < OTOMATIK_GIRIS_YENILE_SN):  # fmt: skip
            return
        self._og_istek, self._og_zaman = hesap, simdi
        try:
            degisti, hata = otomatik_giris.uygula(hesap, self.otomatik_giris_kok, self.otomatik_giris_calistir)
        except OSError as h:
            degisti, hata = False, f"Otomatik giriş ayarlanamadı: {h.strerror or h.__class__.__name__}."
        self._og_hata = hata
        self._og_durum_zaman = None  # özet yeniden okunsun
        if hata:
            gunluk.warning("%s", hata)
        elif degisti:
            metin = ("Otomatik giriş ayarlandı (ogretmen); bir sonraki açılışta geçerli." if hesap is not None
                     else "Tahta Kontrol'ün otomatik giriş ayarı kaldırıldı; bir sonraki açılışta geçerli.")  # fmt: skip
            gunluk.info("%s", metin)
            with self.kilit:
                self.olaylar.append(metin)

    def _otomatik_giris_durumu(self) -> dict | None:
        """Durum özeti; dosyalar en çok OTOMATIK_GIRIS_YENILE_SN'de bir okunur. Okunamazsa None."""
        simdi = time.monotonic()
        if self._og_durum_zaman is None or simdi - self._og_durum_zaman >= OTOMATIK_GIRIS_YENILE_SN:
            try:
                self._og_durum = otomatik_giris.durum(self.otomatik_giris_kok, self._og_hata)
            except OSError:
                self._og_durum = None
            self._og_durum_zaman = simdi
        return self._og_durum

    # ---- ETAP güncellemesi (0.23.0, kural 40) -------------------------------------------------------------
    def etap_suruyor(self) -> bool:
        """Tahtada şu an paket kuruluyor mu (dpkg kilidi ya da dpkg süreci)? Okunamazsa False."""
        return etap_guncelleme.suruyor(self.etap_kok, self.etap_proc)

    def _guc_engeli(self) -> str | None:
        """Bekletilen güç eylemini düşüren durum: acil yayın ya da sınav sürüyorsa nedeni, yoksa None."""
        with self.kilit:
            acil = self.acil
        if acil is not None and acil["bitis"] > time.time():
            return "acil yayın sürüyor"
        if self.sinav_ekrani_acik():
            return "sınav sürüyor"
        return None

    def _guc_uygula(self, eylem: str, kaynak: str, baslangic: float | None = None):
        """Kapatır ya da yeniden başlatır; o an ETAP güncellemesi kuruluyorsa bekletir. Bütün güç yolları buradan
        geçer (panel, yüzer düğme, uyarı süresi, güncelleme sonrası): kurulum yarıda kesilmesin. `baslangic`: daha
        önce bekletilmiş eylemin ilk bekletilme anı (yeniden bekletilirse 30 dk sınırı baştan başlamasın)."""
        if self.etap_suruyor():
            self._guc_ertele(eylem, baslangic)
            return
        islev = sistem.kapat if eylem == "kapat" else sistem.yeniden_baslat
        gunluk.info("%s (%s): %s", eylem, kaynak, islev())

    def _guc_ertele(self, eylem: str, baslangic: float | None = None):
        """Kapatmayı güncelleme bitene dek bekletir. Bekleyen varsa kapatma yeniden başlatmayı ezer; süre uzamaz.
        Bekleyen durum.json'a da yazılır (servis yeniden başlarsa aynı açılışta sürer)."""
        with self.kilit:
            eski = self.guc_bekleyen
            if eski is None:
                self.guc_bekleyen = {
                    "eylem": eylem, "baslangic": time.monotonic() if baslangic is None else baslangic, "bos": None,
                }  # fmt: skip
                self.olaylar.append(f"ETAP güncellemesi kuruluyor; {GUC_ADLARI[eylem]} güncelleme bitince uygulanacak.")
            elif eylem == "kapat" and eski["eylem"] != "kapat":
                eski["eylem"] = "kapat"
            self._kaydet()
        gunluk.info("ETAP güncellemesi kuruluyor; %s bekletiliyor.", GUC_ADLARI[eylem])
        self.yayinla()
        self.bildir()

    def _guc_bekleyen_denetle(self):
        """Bekçi her saniye çağırır. Güncelleme GUC_ERTELEME_BOS_SN boyunca kesintisiz sürmüyorsa bekletilen eylemi
        uygular; acil yayın, sınav ya da GUC_ERTELEME_EN_UZUN_SN dolarsa eylemi düşürür (uygulamaz)."""
        with self.kilit:
            bekleyen = self.guc_bekleyen
        if bekleyen is None:
            return
        simdi = time.monotonic()
        neden = self._guc_engeli()
        if neden is None and simdi - bekleyen["baslangic"] >= GUC_ERTELEME_EN_UZUN_SN:
            neden = "ETAP güncellemesi 30 dakikada bitmedi"
        uygula = False
        if neden is None:
            if self.etap_suruyor():
                bekleyen["bos"] = None
                return
            if bekleyen["bos"] is None:
                bekleyen["bos"] = simdi
                return
            if simdi - bekleyen["bos"] < GUC_ERTELEME_BOS_SN:
                return
            uygula = True
        with self.kilit:
            if self.guc_bekleyen is not bekleyen:
                return  # bu arada iptal edildi
            self.guc_bekleyen = None
            eylem, baslangic = bekleyen["eylem"], bekleyen["baslangic"]
            if uygula:
                self.olaylar.append(f"ETAP güncellemesi bitti; {GUC_ADLARI[eylem]} uygulanıyor.")
            else:
                self.olaylar.append(f"Güncelleme sonrası {GUC_ADLARI[eylem]} uygulanmadı: {neden}.")
            self._kaydet()
        self.yayinla()
        self.bildir()
        if uygula:
            # Olay sunucuya gitsin diye kısa bekleme; uygulanırken yeniden denetlenir (yeni kurulum başladıysa ÖZGÜN
            # başlangıçla yeniden bekler: toplam bekleme 30 dakikayı aşmaz).
            self.zamanla(DUGME_GUC_GECIKME_SN, lambda: self._guc_uygula(eylem, "güncelleme sonrası", baslangic))

    def _etap_guncelleme_ozeti(self) -> dict:
        """Sunucuya giden özet. Rapor arka planda en çok ETAP_DURUM_YENILE_SN'de bir okunur (kurulum sürerken okunmaz:
        sayılar geçiş halindedir). Okunmadıysa yalnız `suruyor` ve `guc_bekliyor` gider."""
        suruyor = self.etap_suruyor()
        simdi = time.monotonic()
        with self.kilit:
            if suruyor:
                self._etap_nesil += 1
            if self._etap_son_suruyor and not suruyor:
                # Kurulum (ya da `dpkg --configure -a` onarımı) bitti: sayılar ve "yarım" bayatladı, yeniden okunsun.
                self._etap_durum_zaman = None
            self._etap_son_suruyor = suruyor
            bekleyen = self.guc_bekleyen
            durum = self._etap_durum
            zaman = self._etap_durum_zaman
            tam = zaman is None or simdi - zaman >= ETAP_DURUM_YENILE_SN
            son_hafif = max(zaman, self._etap_yarim_zaman or zaman) if zaman is not None else None
            hafif = (not tam and durum is not None and durum.get("yarim") is True
                     and simdi - son_hafif >= ETAP_DURUM_YARIM_YENILE_SN)  # fmt: skip
            oku = (not suruyor and not self._etap_okunuyor and simdi - self._baslangic_mono >= ETAP_DURUM_ILK_SN
                   and (tam or hafif))  # fmt: skip
            nesil = self._etap_nesil
            if oku:
                self._etap_okunuyor = True
        if oku:
            self.arka_plan(lambda: self._etap_durum_oku(nesil, tam))
        ozet = {"suruyor": suruyor, "guc_bekliyor": bekleyen["eylem"] if bekleyen else None, "okundu": durum is not None}
        if durum is not None:
            ozet.update(durum)
            # Kurulum bitince zaman sıfırlanır ama eski rapor yeni okuma gelene dek gösterilir.
            ozet["okuma_yasi_sn"] = max(0, int(simdi - zaman)) if zaman is not None else None
        return ozet

    def _etap_durum_oku(self, nesil: int | None = None, tam: bool = True):
        """Raporu okur (arka planda). `tam` değilse yalnız yarım denetimi yapılır (son rapor "yarım" iken); yarım
        kalkmışsa (onarıldı) hemen tam okumaya geçilir. `nesil` değiştiyse (okuma sırasında kurulum görüldü) sonuç
        atılır, zaman tazelenmez: sonraki turda yeniden okunur."""
        durum = yarim = None
        try:
            if not tam:
                yarim = etap_guncelleme.yarim_mi(self.etap_kok, self.etap_calistir)
                tam = yarim is False
            if tam:
                durum = etap_guncelleme.durum(self.etap_kok, self.etap_calistir)
            # Okuma (apt benzetimi onlarca saniye sürebilir) sırasında kurulum başladıysa sonuç geçiş halindedir:
            # çalışan dpkg'nin updates/ dosyaları "yarım kurulum" sayılırdı. Atılır; kurulum bitince yeniden okunur.
            if self.etap_suruyor():
                durum = yarim = None
                tam = True
        except Exception:  # rapor hiçbir koşulda ajanı düşürmez
            gunluk.exception("ETAP güncelleme durumu okunamadı")
            durum = None
            tam = True
        with self.kilit:
            self._etap_okunuyor = False
            if nesil is not None and nesil != self._etap_nesil:
                return  # okuma sürerken kurulum görüldü
            if durum is not None:
                self._etap_durum, self._etap_durum_zaman = durum, time.monotonic()
                self._etap_yarim_zaman = None
            elif not tam:
                # Hafif denetim: yarım sürüyor (ya da okunamadı); 10 dk sonra yeniden bakılır.
                self._etap_yarim_zaman = time.monotonic()

    def _acil_isle(self, deger) -> bool:
        """Sunucunun verdiği acil durumunu uygular; ekrana yansıyan bir değişiklik olduysa True."""
        yeni = _acil_coz(deger)
        with self.kilit:
            eski = self.acil
            if yeni is None:
                if eski is None:
                    return False
                self.acil = None
                self.olaylar.append("Acil yayın sona erdi (sunucu).")
                return True
            bitis = time.time() + min(ACIL_EN_UZUN_SN, max(5, yeni["kalan_sn"]))
            if eski is not None and eski["id"] == yeni["id"]:
                # Aynı yayın: yalnız kalan süre sunucuyla eşitlenir (tahta saatine güvenilmez).
                degisti = abs(eski["bitis"] - bitis) > 2 or eski["baslik"] != yeni["baslik"] or eski["metin"] != yeni["metin"]
                self.acil = dict(eski, bitis=bitis, baslik=yeni["baslik"], metin=yeni["metin"])
                return degisti
            self.acil = {k: yeni[k] for k in ("id", "tur", "baslik", "metin")}
            self.acil["bitis"] = bitis
            if self.kapatma is not None:
                self.kapatma = None
                self.olaylar.append("Kapatma geri sayımı acil yayın nedeniyle iptal edildi.")
            if self.guc_bekleyen is not None:
                self.guc_bekleyen = None
                self.olaylar.append("Güncelleme sonrası kapatma acil yayın nedeniyle iptal edildi.")
                self._kaydet()
            if self.temizlik is not None:
                self.sonuclar.append({"komut_id": self.temizlik["komut_id"], "basarili": True,
                                      "cikti": "Atlandı: acil yayın başladı; temizlik geri sayımı iptal edildi."})  # fmt: skip
                self.temizlik = None
            self.olaylar.append(f"Acil yayın alındı (#{yeni['id']}, {ACIL_TURLERI[yeni['tur']]}).")
            return True

    def _logo_indir(self, sha: str) -> bool:
        """Logoyu indirir, denetler ve saklar; başarılıysa True. Bozuk logo saklanmaz, eskisi kalır."""
        if self.istemci is None:
            return False
        if self._logo_son_deneme is not None and time.monotonic() - self._logo_son_deneme < LOGO_YENIDEN_DENEME_SN:
            return False
        self._logo_son_deneme = time.monotonic()
        try:
            kod, veri, _ = self.istemci.istek("GET", "/ajan/logo", zaman_asimi=30, ham=True)
        except BaglantiHatasi as hata:
            gunluk.warning("Logo indirilemedi: %s", hata)
            return False
        if kod != 200 or not ayar.logo_gecerli(veri) or hashlib.sha256(veri).hexdigest() != sha:
            gunluk.warning("Logo kabul edilmedi (HTTP %s, %s bayt).", kod, len(veri or b""))
            return False
        try:
            ayar.logo_yaz(bytes(veri))
        except OSError as hata:
            gunluk.warning("Logo yazılamadı: %s", hata)
            return False
        with self.kilit:
            self.logo, self.logo_sha = bytes(veri), sha
        self._logo_son_deneme = None
        return True

    def bildir(self):
        """Durum değişikliğini uzun beklemeyi beklemeden sunucuya iletir."""
        if not (self.istemci and self.kayitli()):
            return

        istemci = self.istemci

        def _gonder():
            try:
                govde = self._istek_govdesi([], 0, komut_al=False)
                kod, yanit, _ = istemci.istek("POST", "/ajan/bekle", govde, zaman_asimi=8)
            except BaglantiHatasi:
                return
            if kod == 200 and isinstance(yanit, dict):
                self._altyapi_yanit(yanit, govde)

        threading.Thread(target=_gonder, daemon=True).start()

    def _dongu(self):
        """Bir turun beklenmeyen hatası döngüyü düşürmez (0.28.1; bekçideki korumanın aynısı)."""
        while not self.dur.is_set():
            try:
                bekle = self._tur()
            except Exception:
                gunluk.exception("Sunucu turu hata verdi")
                bekle = TUR_HATA_SN
            if bekle:
                self.dur.wait(bekle)

    def _tur(self) -> float:
        """Uzun beklemenin bir turu; sonraki turdan önce beklenecek saniyeyi döndürür (0 = hemen)."""
        self._istemci_kur()
        if not (self.istemci and self.kayitli()):
            return 5
        self.donanim_tazele()  # açılışta ve 6 saatte bir; arada önbellekten
        with self.kilit:
            gonderilen = list(self.sonuclar)
        govde = self._istek_govdesi(gonderilen, 25)
        try:
            kod, yanit, _ = self.istemci.istek("POST", "/ajan/bekle", govde, zaman_asimi=45)
        except BaglantiHatasi as hata:
            gunluk.warning("Sunucuya ulaşılamadı (%s): %s", self._etkin_adres, hata)
            self._adres_hatasi()
            bekle, self._gecikme = self._gecikme, min(self._gecikme * 2, 30)
            return bekle
        # Sunucuya ulaşıldı (parmak izi tuttu): HTTP hatası adres değiştirme sebebi değildir.
        self._adres_hata = 0
        if kod in (401, 403):
            gunluk.warning("Sunucu bu tahtayı tanımıyor (HTTP %s); kayıt yenilenmeli.", kod)
            silindi = self._gun_programi_ogretmenlerini_sil()  # öğretmen adı tanınmayan tahtada kalmaz
            with self.kilit:  # 0.27.0: öğrenci adı da (faaliyet bildirimi)
                if self.faaliyet:
                    self.faaliyet, silindi = [], True
            if silindi:  # bir kez yayınlanır
                self.yayinla()
            return 30
        if kod != 200:
            gunluk.warning("Sunucu yanıtı: HTTP %s %s", kod, str(yanit)[:200])
            bekle, self._gecikme = self._gecikme, min(self._gecikme * 2, 30)
            return bekle
        self._gecikme = 2
        self.son_temas = time.time()
        self._adres_basarili()
        with self.kilit:
            self.sonuclar = [s for s in self.sonuclar if s not in gonderilen]
        self.onay_bekliyor = yanit.get("durum") == "bekliyor"
        self._altyapi_yanit(yanit, govde)
        self._yanit_isle(yanit)
        if self.onay_bekliyor:
            return 8
        for komut in yanit.get("komutlar") or []:
            try:
                sonuc = self.komut_uygula(komut)
            except Exception as hata:  # tek komutun hatası döngüyü düşürmez
                gunluk.exception("Komut uygulanamadı")
                sonuc = (False, f"{type(hata).__name__}: {hata}")
            if sonuc is None:
                continue  # ertelenmiş sonuç (oturum temizliği): iş bitince sonuçlara eklenir
            basarili, cikti = sonuc
            with self.kilit:
                self.sonuclar.append({"komut_id": komut.get("id"), "basarili": basarili, "cikti": cikti})
        return 0

    def _program_suresi_denetle(self) -> bool:
        """Süresi dolan program kilidini SUNUCUDAN BAĞIMSIZ açar; açtıysa True."""
        with self.kilit:
            doldu = (
                self._program_kilidi() and self.kilit_bitis is not None and time.monotonic() >= self.kilit_bitis
            )
            if doldu:
                self._kilit_birak()
                self.olaylar.append("Program kilidi süresi doldu; tahta açıldı.")
                self._kaydet()
        if doldu:
            self.yayinla()
            self.bildir()
        return doldu

    def _bekci(self):
        """Çevrimdışı geçişini ve duyuru süresinin dolmasını ekranlara yansıtır. Bir turun hatası bekçiyi düşürmez
        (0.23.0): uyarı süresi, program kilidinin süreyle açılması (kural 12) ve acil süresi buna bağlıdır."""
        while not self.dur.wait(1):
            try:
                self._bekci_turu()
            except Exception:
                gunluk.exception("Bekçi turu hata verdi")

    def _bekci_turu(self):
        with self.kilit:
            suresi_doldu = self.kapatma is not None and self.kapatma["bitis"] <= time.time()
            if suresi_doldu:
                self.kapatma = None
        if suresi_doldu:
            gunluk.info("Uyarı süresi doldu, kapatılıyor.")
            self._guc_uygula("kapat", "uyarı süresi doldu")
            self.yayinla()
        self._guc_bekleyen_denetle()
        self._temizlik_suresi_denetle()
        self._program_suresi_denetle()
        with self.kilit:
            # Acil yayın süresi dolunca (sunucuya ulaşılamasa da) tahta kendiliğinden bırakır.
            acil_bitti = self.acil is not None and self.acil["bitis"] <= time.time()
            if acil_bitti:
                self.acil = None
                self.olaylar.append("Acil yayının süresi doldu.")
        self._sinav_denetle()
        self._yoklama_denetle()
        self._usb_denetle()
        self._telefon_denetle()
        self._gorsel_denetle()
        video_degisti = self._video_denetle()
        program_bitti = self._gun_programi_suresi_denetle()
        duran_bitti = self._duran_suresi_denetle()
        duran_bitti = self._sayac_suresi_denetle() or duran_bitti
        duran_bitti = self._faaliyet_suresi_denetle() or duran_bitti
        duran_bitti = self._video_liste_suresi_denetle() or duran_bitti
        with self.kilit:
            # Hatalı kod beklemesi doldu: ekran "Kilidi aç" düğmesini geri getirsin (0.28.1; eskiden kimse haber vermiyordu).
            kod_acildi = bool(self.bekleme_bitis) and time.monotonic() >= self.bekleme_bitis
            if kod_acildi:
                self.bekleme_bitis = 0.0
            if self._kayit_bekliyor is not None and time.monotonic() - self._kayit_bekliyor >= KAYIT_YENILE_SN:
                self._kaydet()
        durum =(self.cevrimdisi(), self.duyuru is not None and self.duyuru["bitis"] <= time.time())
        if durum != self._son_cevrimdisi or durum[1] or acil_bitti or program_bitti or duran_bitti or kod_acildi or video_degisti:
            self._son_cevrimdisi = durum
            self.yayinla()

    # ---- yerel soket ----------------------------------------------------------
    def _yerel_sunucu(self):
        servis = self

        class Isleyici(socketserver.StreamRequestHandler):
            def handle(self):
                yazma_kilidi = threading.Lock()

                def gonder(mesaj: dict):
                    try:
                        with yazma_kilidi:
                            self.wfile.write((json.dumps(mesaj, ensure_ascii=False) + "\n").encode("utf-8"))
                            self.wfile.flush()
                    except OSError:
                        pass

                with servis.kilit:
                    if servis._yerel_baglanti >= YEREL_BAGLANTI_EN_COK:
                        dolu = True
                    else:
                        dolu = False
                        servis._yerel_baglanti += 1
                if dolu:
                    gunluk.warning("Yerel bağlantı reddedildi: en çok %s eşzamanlı bağlantı.", YEREL_BAGLANTI_EN_COK)
                    return
                try:
                    self._isle(gonder)
                finally:
                    with servis.kilit:
                        servis._yerel_baglanti -= 1

            def _satir(self) -> bytes | None:
                """Bir satır okur; YEREL_SATIR_EN_COK'u aşan satırda None (bağlantı kapatılır)."""
                satir = self.rfile.readline(YEREL_SATIR_EN_COK + 1)
                if len(satir) > YEREL_SATIR_EN_COK:
                    gunluk.warning("Yerel bağlantı kapatıldı: satır %s baytı aşıyor.", YEREL_SATIR_EN_COK)
                    return None
                return satir

            def _isle(self, gonder):
                # İlk satır beklenir (yardımcılar bağlanır bağlanmaz "merhaba" yollar): kısa ömürlü komut
                # istemcisi (`arayuz: komut`, A5) kendini tanıtır ve ona durum yayını hiç gitmez. 3 sn
                # içinde satır gelmezse bağlantı ekran yardımcısı sayılır (eski davranış).
                ilk = None
                try:
                    if select.select([self.request], [], [], YEREL_ILK_SATIR_SN)[0]:
                        # Gelen ilk satır 3 sn içinde tamamlanmalı: yarım satırla bağlantıyı tutan süreç iş parçacığını
                        # sonsuza dek bekletmesin. Yardımcılar "merhaba"yı tek parça hemen yollar.
                        self.request.settimeout(YEREL_ILK_SATIR_SN)
                        try:
                            satir = self._satir()
                        finally:
                            self.request.settimeout(None)
                        if satir is None:
                            return
                        ilk = json.loads(satir.decode("utf-8") or "null")
                except TimeoutError:
                    gunluk.warning("Yerel bağlantı kapatıldı: ilk satır 3 sn'de tamamlanmadı.")
                    return
                except (OSError, ValueError):
                    ilk = None
                komut =isinstance(ilk, dict) and ilk.get("tur") == "merhaba" and ilk.get("arayuz") == "komut"
                # Bağlananın kullanıcı kimliği çekirdekten okunur (yardımcının kendi beyanına güvenilmez):
                # oturum temizliği pencere adımını yalnız temizlenen oturumun yardımcısına yollar.
                try:
                    uid = sistem.yerel_baglanti_uid(self.client_address[1], ayar.YEREL_PORT)
                except Exception:  # bulunamazsa pencere adımı atlanır; bağlantı yine kurulur
                    uid = None
                with servis.kilit:
                    servis._ekran_no += 1
                    no = servis._ekran_no
                    servis.ekranlar[no] = {
                        "gonder": gonder, "bilgi": {"arayuz": "komut"} if komut else {}, "uid": uid, "komut": komut,
                    }  # fmt: skip
                    kilit_metni = "kilitli" if servis.kilitli else "açık"
                if not komut:
                    # Saha tanılaması (G2): oturum açılınca yardımcının bağlanıp bağlanmadığı ve o anki kilit
                    # durumu günlükte görünsün. Yalnız sayısal kullanıcı kimliği yazılır, hesap adı yazılmaz.
                    arayuz = ilk.get("arayuz") if isinstance(ilk, dict) else None
                    gunluk.info("Ekran yardımcısı bağlandı (no %s, uid %s, arayüz %s); tahta %s.", no, uid, arayuz, kilit_metni)
                try:
                    if not komut:
                        # Logo önce gider: yardımcı ilk durumu çizerken logoyu zaten tanır.
                        if servis.logo_sha:
                            gonder(servis.marka_mesaji())
                        gonder(servis.gorunum())
                    if isinstance(ilk, dict):
                        servis.ekran_mesaji(no, ilk)
                    while True:
                        satir = self._satir()
                        if not satir:  # bağlantı kapandı ya da satır sınırı aşıldı
                            break
                        try:
                            mesaj = json.loads(satir.decode("utf-8"))
                        except ValueError:
                            continue
                        if isinstance(mesaj, dict):
                            servis.ekran_mesaji(no, mesaj)
                except OSError:
                    pass
                finally:
                    with servis.kilit:
                        servis.ekranlar.pop(no, None)
                    if not komut:
                        gunluk.info("Ekran yardımcısı ayrıldı (no %s).", no)
                    servis.bildir()

        class Sunucu(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        sunucu = Sunucu(("127.0.0.1", ayar.YEREL_PORT), Isleyici)
        threading.Thread(target=sunucu.serve_forever, daemon=True).start()
        return sunucu

    def calistir(self):
        gunluk.info("Tahta ajanı %s başlıyor (süreç %s).", __version__, os.getpid())
        yerel = self._yerel_sunucu()
        threading.Thread(target=self._bekci, daemon=True).start()
        try:
            self._dongu()
        finally:
            yerel.shutdown()


def _usb_bos(durum: str = "yok", ileti: str = "", ileti_bitis: float | None = None) -> dict:
    """USB anahtarın ekranda gösterilebilen durumu (gizli değer burada DEĞİL, `Servis._usb_gizli`de)."""
    return {"durum": durum, "tur": "", "etiket": "", "kod": "", "pin_gerek": False, "izinler": [], "ileti": ileti,
            "ileti_bitis": ileti_bitis, "omur_bitis": None, "yeniden": False}  # fmt: skip


def _kisa(deger) -> str:
    return str(deger or "").strip()[:60]


def _ogretmensiz(ders: dict) -> dict:
    """Gün programı dersinin `ogretmen` alanı olmayan kopyası (ders, şube ve saat kalır)."""
    return {alan: deger for alan, deger in ders.items() if alan != "ogretmen"}


def ariza_aciklamasi(metin) -> str:
    """Arıza açıklaması: denetim karakterleri atılır (satır sonu boşluğa döner), en çok 300 karakter."""
    duz = "".join(" " if c in "\r\n\t" else c for c in str(metin or "") if unicodedata.category(c)[0] != "C" or c in "\r\n\t")
    return " ".join(duz.split())[:ARIZA_ACIKLAMA_EN_UZUN]


def _ariza_kuyrugu_coz(deger) -> list[dict]:
    """durum.json'daki kuyruğu doğrular (bozuk öğe atılır, en çok 10)."""
    sonuc: list[dict] = []
    for oge in deger if isinstance(deger, list) else []:
        if not isinstance(oge, dict):
            continue
        yerel_id = str(oge.get("yerel_id") or "")
        if not (8 <= len(yerel_id) <= 32 and all(c in "0123456789abcdef" for c in yerel_id)):
            continue
        sonuc.append({
            "yerel_id": yerel_id,
            "kategori": str(oge.get("kategori") or "diger")[:40],
            "aciklama": ariza_aciklamasi(oge.get("aciklama")),
            "oturum_sinifi": str(oge.get("oturum_sinifi") or "")[:20],
            "tahta_zamani": _sayi(oge.get("tahta_zamani")),
        })  # fmt: skip
    return sonuc[:ARIZA_KUYRUK_EN_COK]


def _guc_bekleyen_kaydi(bekleyen, acilis: str):
    """Bekletilen güç eyleminin durum.json kaydı: eylem, ilk bekletilme anı (duvar saati) ve açılış kimliği."""
    if bekleyen is None or not acilis:
        return None
    return {"eylem": bekleyen["eylem"], "duvar": time.time() - (time.monotonic() - bekleyen["baslangic"]),
            "acilis": acilis}  # fmt: skip


def _guc_bekleyen_coz(deger, acilis: str):
    """durum.json'daki bekletilen güç eylemi yalnız AYNI açılışta ve GUC_ERTELEME_EN_UZUN_SN dolmadıysa geçerlidir
    (yeniden açılmış tahta eski kapatmayla kapanmasın); monotonik başlangıç kalan süreden yeniden kurulur."""
    if not isinstance(deger, dict) or not acilis or deger.get("acilis") != acilis:
        return None
    eylem, duvar = deger.get("eylem"), deger.get("duvar")
    if eylem not in GUC_ADLARI or isinstance(duvar, bool) or not isinstance(duvar, (int, float)):
        return None
    gecen = time.time() - duvar
    if not 0 <= gecen < GUC_ERTELEME_EN_UZUN_SN:
        return None
    return {"eylem": eylem, "baslangic": time.monotonic() - gecen, "bos": None}


def _oturum_coz(deger, acilis: str) -> dict | None:
    """durum.json'daki oturum: yalnız aynı açılışa aitse geçerlidir (yeniden başlatmada sayaç sıfırlanır)."""
    if not isinstance(deger, dict) or not acilis or deger.get("acilis") != acilis:
        return None
    no, baslangic = deger.get("no"), deger.get("baslangic")
    if not isinstance(no, str) or not 1 <= len(no) <= 32 or isinstance(baslangic, bool) or not isinstance(baslangic, (int, float)):
        return None
    return {"no": no, "baslangic": float(baslangic)}


_OG_YOK = object()  # otomatik giriş: sunucu henüz istek göndermedi


def _dugme_coz(deger) -> dict | None:
    """`ayar.dugme` (ya da durum.json'daki kopyası): {"acik", "islemler"} — işlemler bilinenlerin sıralı
    alt kümesi. None → None (ayar yok). Bozuk değer ya da boş liste kapalı sayılır."""
    if deger is None:
        return None
    if not isinstance(deger, dict) or deger.get("acik") is not True or not isinstance(deger.get("islemler"), list):
        return {"acik": False, "islemler": []}
    istenen = {str(i) for i in deger["islemler"]}
    islemler = [i for i in DUGME_ISLEMLERI if i in istenen]
    return {"acik": bool(islemler), "islemler": islemler}


def _saat_gecerli(deger: str) -> bool:
    """'SS:DD' (00:00–23:59) biçimini doğrular."""
    if len(deger) != 5 or deger[2] != ":" or not (deger[:2].isdigit() and deger[3:].isdigit()):
        return False
    return int(deger[:2]) < 24 and int(deger[3:]) < 60


def _acil_coz(deger) -> dict | None:
    """`ayar.acil` değerini doğrular: {"id","tur","baslik","metin","kalan_sn"} ya da None.

    Biçimi bozuk değer yok sayılır (None): tahtada belirsiz bir acil ekranı açılmaz.
    """
    if not isinstance(deger, dict):
        return None
    kimlik, tur = deger.get("id"), deger.get("tur")
    if not isinstance(kimlik, int) or isinstance(kimlik, bool) or tur not in ACIL_TURLERI:
        return None
    try:
        kalan = int(deger.get("kalan_sn") or 0)
    except (TypeError, ValueError):
        return None
    if kalan <= 0:
        return None
    return {
        "id": kimlik,
        "tur": tur,
        "baslik": str(deger.get("baslik") or "")[:120],
        "metin": str(deger.get("metin") or "")[:1000],
        "kalan_sn": kalan,
    }


_SINAV_ALANLARI = ("salon", "sinav_adi", "salon_adi", "baslangic_saat", "bitis_saat", "dersler", "kurallar",
                   "yoklama_alindi", "liste", "liste_fazla")  # fmt: skip


def _tamsayi_mi(deger) -> bool:
    return isinstance(deger, int) and not isinstance(deger, bool)


def _sayi(deger) -> int:
    """Negatif olmayan tam sayı; okunamazsa 0."""
    try:
        return max(0, int(deger))
    except (TypeError, ValueError):
        return 0


def _kes(deger, sinir: int) -> str:
    return str(deger or "")[:sinir]


def _liste_coz(deger) -> list[dict]:
    """Maskeli oturma listesi: [{"k": koltuk, "a": maske, "n": no son 2 hane, "s": şube}], en çok 60.

    Yalnız bu dört alan alınır; tam okul no ya da ad gelse bile tutulmaz.
    """
    liste = []
    for oge in deger if isinstance(deger, list) else []:
        if len(liste) >= SINAV_LISTE_SINIRI:
            break
        if isinstance(oge, dict) and _tamsayi_mi(oge.get("k")) and 0 < oge["k"] < 10000:
            liste.append({"k": oge["k"], "a": _kes(oge.get("a"), 60), "n": _kes(oge.get("n"), 4), "s": _kes(oge.get("s"), 16)})
    return liste


def _sinav_coz(deger, simdi_mono: float) -> dict | None:
    """`ayar.sinav` değerini doğrular ve monotonic saate çapalar; geçersiz ya da bitmişse None.

    Biçimi bozuk değer yok sayılır: tahtada belirsiz bir sınav ekranı açılmaz.
    """
    if not isinstance(deger, dict):
        return None
    kimlik, salon = deger.get("kimlik"), deger.get("salon")
    if not isinstance(kimlik, str) or not kimlik or not _tamsayi_mi(salon):
        return None
    try:
        basla, bitis = int(deger.get("basla_sn")), int(deger.get("bitis_sn"))
    except (TypeError, ValueError):
        return None
    if bitis <= 0:
        return None
    bitis = min(bitis, SINAV_EN_UZUN_SN)
    basla = min(basla, bitis)
    dersler = []
    for d in deger.get("dersler") if isinstance(deger.get("dersler"), list) else []:
        if isinstance(d, dict) and len(dersler) < 20:
            saat = _kes(d.get("bitis_saat"), 5)
            dersler.append({"ad": _kes(d.get("ad"), 120), "bitis_saat": saat if _saat_gecerli(saat) else ""})
    liste = _liste_coz(deger.get("liste")) if basla > 0 and isinstance(deger.get("liste"), list) else None
    baslangic, bitis_saat = _kes(deger.get("baslangic_saat"), 5), _kes(deger.get("bitis_saat"), 5)
    return {
        "kimlik": kimlik[:80],
        "salon": salon,
        "sinav_adi": _kes(deger.get("sinav_adi"), 200),
        "salon_adi": _kes(deger.get("salon_adi"), 60),
        "baslangic_saat": baslangic if _saat_gecerli(baslangic) else "",
        "bitis_saat": bitis_saat if _saat_gecerli(bitis_saat) else "",
        "dersler": dersler,
        "kurallar": _kes(deger.get("kurallar"), 1500),
        "yoklama_alindi": bool(deger.get("yoklama_alindi")),
        "liste": liste,
        "liste_fazla": _sayi(deger.get("liste_fazla")) if liste is not None else 0,
        "basla_mono": simdi_mono + basla,
        "bitis_mono": simdi_mono + bitis,
    }


def _oneri_coz(deger) -> dict:
    """/ajan/yoklama/oneri yanıtını doğrular. Öğrenci verisi içermez; bozuk alan boş sayılır."""
    deger = deger if isinstance(deger, dict) else {}
    saatler = []
    for s in deger.get("ders_saatleri") if isinstance(deger.get("ders_saatleri"), list) else []:
        no = s.get("ders_no") if isinstance(s, dict) else None
        if _tamsayi_mi(no) and 1 <= no <= YOKLAMA_DERS_NO_EN_COK and len(saatler) < YOKLAMA_DERS_NO_EN_COK:
            bas, bit = _kes(s.get("baslangic"), 5), _kes(s.get("bitis"), 5)
            saatler.append({"ders_no": no, "baslangic": bas if _saat_gecerli(bas) else "", "bitis": bit if _saat_gecerli(bit) else "",
                            "secilebilir": bool(s.get("secilebilir", True))})  # fmt: skip
    en_cok = deger.get("ders_no_en_cok")
    if not (_tamsayi_mi(en_cok) and 1 <= en_cok <= YOKLAMA_DERS_NO_EN_COK):
        en_cok = max((s["ders_no"] for s in saatler), default=12)
    subeler = [s[:16] for s in deger.get("subeler") or [] if isinstance(s, str) and s.strip()][:200]
    oneri = deger.get("oneri") if isinstance(deger.get("oneri"), dict) else {}
    sube = oneri.get("sube") if isinstance(oneri.get("sube"), str) and oneri.get("sube") else None
    ders_no = oneri.get("ders_no") if _tamsayi_mi(oneri.get("ders_no")) and 1 <= oneri["ders_no"] <= en_cok else None
    # 0.14.0 alanları sınırlı okunur; eski sunucuda yoktur (boş sayılır, bugünkü davranış).
    simdiki = deger.get("simdiki_ders_no")
    simdiki = simdiki if _tamsayi_mi(simdiki) and any(s["ders_no"] == simdiki for s in saatler) else None
    return {"tarih_yazi": _kes(deger.get("tarih_yazi"), 40), "ders_saatleri": saatler, "ders_no_en_cok": en_cok,
            "subeler": subeler, "sube": sube[:16] if sube else None, "ders_no": ders_no,
            "ders_adaylari": _ders_adaylari_coz(oneri.get("ders_adaylari"), en_cok),
            "subeler_once": _subeler_once_coz(deger.get("subeler_once"), subeler),
            "devre_adi": _kes(deger.get("devre_adi"), 20) if isinstance(deger.get("devre_adi"), str) else "",
            "simdiki_ders_no": simdiki, "simdiki_bitti": simdiki is not None and deger.get("simdiki_bitti") is True}  # fmt: skip


def _ders_adaylari_coz(deger, en_cok: int = YOKLAMA_DERS_NO_EN_COK) -> list[int]:
    """Teneffüs adayları [biten, başlayacak]: en çok 2 farklı ders numarası."""
    adaylar = []
    for d in deger if isinstance(deger, list) else []:
        if _tamsayi_mi(d) and 1 <= d <= en_cok and d not in adaylar and len(adaylar) < YOKLAMA_DERS_ADAYI_SINIRI:
            adaylar.append(d)
    return adaylar


def _subeler_once_coz(deger, subeler: list[str]) -> list[str]:
    """Öne alınan şubeler: en çok 6, yinelenmez; şube listesi biliniyorsa yalnız listedekiler."""
    once = []
    for s in deger if isinstance(deger, list) else []:
        if isinstance(s, str) and s.strip() and len(once) < YOKLAMA_SUBELER_ONCE_SINIRI:
            s = s[:16]
            if s not in once and (not subeler or s in subeler):
                once.append(s)
    return once


def _baslat_oneri_coz(yanit, subeler: list[str]) -> tuple[dict | None, list[str]]:
    """/ajan/yoklama/baslat ve /ajan/usb/yoklama yanıtındaki öğretmen önerisi ve öğretmenin bugünkü şubeleri.

    Yalnız şube, ders numarası ve adaylar alınır (ad, ders adı gelse de tutulmaz). Eski sunucuda ikisi de yoktur:
    (None, []). Önerinin şubesi öne alınanların başına konur."""
    yanit = yanit if isinstance(yanit, dict) else {}
    ham = yanit.get("oneri") if isinstance(yanit.get("oneri"), dict) else {}
    sube = ham.get("sube") if isinstance(ham.get("sube"), str) and ham.get("sube").strip() else None
    oneri = None
    if sube and (not subeler or sube[:16] in subeler):
        ders_no = ham.get("ders_no")
        oneri = {"sube": sube[:16], "ders_no": ders_no if _tamsayi_mi(ders_no) and 1 <= ders_no <= YOKLAMA_DERS_NO_EN_COK else None,
                 "ders_adaylari": _ders_adaylari_coz(ham.get("ders_adaylari"))}  # fmt: skip
    gelen = yanit.get("subeler_once") if isinstance(yanit.get("subeler_once"), list) else []
    return oneri, _subeler_once_coz(([oneri["sube"]] if oneri else []) + gelen, subeler)


def _kimlik_kumesi(deger, kimlikler: set) -> set:
    """Yanıttaki id listesi (yok / geç): yalnız listedeki öğrenciler, en çok liste sınırı kadar."""
    return {i for i in (deger if isinstance(deger, list) else [])[:YOKLAMA_LISTE_SINIRI] if _tamsayi_mi(i) and i in kimlikler}


def _ders_secenekleri(oneri: dict) -> list[dict]:
    """Seçilebilecek ders saatleri: zil saatleri biliniyorsa onlar (başlamamışlar seçilemez), yoksa 1..en_cok."""
    saatler = oneri.get("ders_saatleri") or []
    if saatler:
        return [{"ders_no": s["ders_no"], "secilebilir": s["secilebilir"], "baslangic": s["baslangic"], "bitis": s["bitis"],
                 "metin": f"{s['ders_no']}. ders ({s['baslangic']}–{s['bitis']})" if s["baslangic"] and s["bitis"] else f"{s['ders_no']}. ders"}
                for s in saatler]  # fmt: skip
    return [{"ders_no": n, "secilebilir": True, "baslangic": "", "bitis": "", "metin": f"{n}. ders"}
            for n in range(1, int(oneri.get("ders_no_en_cok") or 12) + 1)]  # fmt: skip


def _yoklama_listesi_coz(deger) -> list[dict]:
    """Sınıf listesi: [{"id", "etiket"}] (etiket sunucuda maskelenmiştir). Başka alan tutulmaz."""
    liste, gorulen = [], set()
    for oge in deger if isinstance(deger, list) else []:
        if len(liste) >= YOKLAMA_LISTE_SINIRI:
            break
        if isinstance(oge, dict) and _tamsayi_mi(oge.get("id")) and oge["id"] not in gorulen:
            gorulen.add(oge["id"])
            liste.append({"id": oge["id"], "etiket": _kes(oge.get("etiket"), 40)})
    return liste


def _sha_gecerli(deger) -> bool:
    return isinstance(deger, str) and len(deger) == 64 and all(c in "0123456789abcdef" for c in deger)


def calistir() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    servis = Servis()
    try:
        servis.calistir()
    except KeyboardInterrupt:
        pass
    return 0
