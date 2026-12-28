"""Telefon kodu (0.31.0, kural 48; FastAPI'siz): öğretmen, telefonundaki doğrulama uygulamasının (Google
Authenticator, Microsoft Authenticator, Aegis…) ürettiği 6 haneli kodla kilidi açar ve yoklama alır.

Kod RFC 6238'dir (TOTP; SHA-1, 30 sn, 6 hane: uygulamaların hepsinin desteklediği biçim). Telefon ağa BAĞLANMAZ:
kodu kendi saatinden hesaplar, öğretmen tahtaya yazar, tahta sunucuya sorar. Gizli anahtar yalnız sunucudadır ve
telefona bir kez karekodla geçer; tahtaya, işlem kaydına, günlüğe gitmez. PIN'in tersine özetlenemez (kodu yeniden
hesaplamak için kendisi gerekir): veritabanı dosyasını okuyan kod üretebilir. Yedekler şifrelidir (§15).

- Bir kod bir kez geçer: kabul edilen zaman adımı `son_adim`'a yazılır, ondan büyük olmayan adım reddedilir.
- Özellik açıkken telefonu tanımlı öğretmenin PIN'i GEÇMEZ (`yoklama.pin_dogrula`); telefon kaldırılınca ya da
  özellik kapatılınca PIN yeniden geçerlidir.
- Karekoddaki ad yalnız öğretmen kodudur: doğrulama uygulamaları kayıtlarını kişinin kendi bulut hesabına
  yedekleyebilir; kişi adı ve okul adı oraya gitmesin.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from urllib.parse import quote, urlencode

import segno

from . import acil, guvenlik, metin, vt

AYAR_ANAHTARI = "telefon_kodu"
VARSAYILAN_AYAR = {"etkin": False, "kilit_acar": True}
NOBETCI = "tk_formu"
YETENEK = "telefon_kodu"

ADIM_SN = 30
HANE = 6
PAY_ADIM = 1  # önceki ve sonraki kod da geçer: girerken değişen kod ve ±30 sn saat farkı
SAPMA_ADIM = 40  # tanımlarken saat farkını söylemek için bakılan aralık (±20 dk); giriş yetkisi VERMEZ
GIZLI_BAYT = 20  # RFC 4226 önerisi (160 bit)
TANIM_OMRU_SN = 600
DEVAM_SN = 300  # kilidi telefonla açan öğretmen bu sürede aynı tahtada yoklamayı yeniden kod girmeden başlatır
UYGULAMA_ADI = "Tahta Kontrol"

ILETI_KAPALI = "Telefon koduyla açma bu okulda etkin değil."
ILETI_HATALI = "Öğretmen kodu ya da telefon kodu hatalı."
ILETI_KULLANILDI = "Bu kod bir kez kullanıldı. Telefonda yeni kod çıkınca onu girin."
ILETI_SINAV = "Sınav sürüyor; kilit telefon koduyla açılamaz."
ILETI_ACIL = "Acil durum yayını sürüyor; kilit telefon koduyla açılamaz."
ILETI_IPUCU = "Telefonunuz tanımlıysa PIN yerine uygulamadaki kodu girin."
ILETI_USB_PIN = "USB anahtarla kendi PIN'inizi girin; telefon kodu burada geçmez."
ILETI_USB_KOD = "PIN'iniz yok; telefonunuzdaki uygulamanın kodunu girin."
ILETI_TAHTA_KAPALI = "Bu tahtada çok fazla hatalı deneme yapıldı. Kod girişi 10 dakika kapalı."


# ---- ayar ---------------------------------------------------------------------------------------
def ayar_al(b) -> dict:
    ham = vt.ayar_al(b, AYAR_ANAHTARI)
    ham = ham if isinstance(ham, dict) else {}
    return {a: ham[a] if isinstance(ham.get(a), bool) else v for a, v in VARSAYILAN_AYAR.items()}


def ayar_coz(form) -> dict:
    """Ayarlar › Kilit ve güvenlik › Telefon kodu. Nöbetçi yoksa ValueError (eksik gövde ayarı kapatmasın)."""
    if form.get(NOBETCI) != "1":
        raise ValueError("Telefon kodu ayarı kaydedilmedi: form eksik geldi. Sayfayı yenileyip yeniden deneyin.")
    return {a: form.get(f"tk_{a}") == "1" for a in VARSAYILAN_AYAR}


def ayar_ozeti(a: dict) -> str:
    return ("açık" if a["etkin"] else "kapalı") + (" · kilit açar" if a["kilit_acar"] else " · yalnız yoklama")


def etkin(b) -> bool:
    return ayar_al(b)["etkin"]


def kilit_acar(b) -> bool:
    a = ayar_al(b)
    return a["etkin"] and a["kilit_acar"]


def ajan_gorunumu(b) -> dict:
    """`ayar.telefon_kodu`: tahtaya yalnız iki bayrak iner (kimin telefonu tanımlı, tahtaya gitmez)."""
    return {"etkin": etkin(b), "kilit_acar": kilit_acar(b)}


def yetenekli(tahta) -> bool:
    return YETENEK in acil.yetenekler(tahta)


# ---- TOTP ---------------------------------------------------------------------------------------
def gizli_uret() -> str:
    return base64.b32encode(secrets.token_bytes(GIZLI_BAYT)).decode("ascii")


def kod_hesapla(gizli: str, adim: int) -> str:
    """RFC 4226/6238: HMAC-SHA1(gizli, adım) → dinamik kesme → 6 hane."""
    ozet = hmac.new(base64.b32decode(gizli), adim.to_bytes(8, "big"), hashlib.sha1).digest()  # noqa: S324 (RFC 6238)
    yer = ozet[-1] & 0x0F
    sayi = int.from_bytes(ozet[yer : yer + 4], "big") & 0x7FFFFFFF
    return f"{sayi % 10**HANE:0{HANE}d}"


def adim_bul(gizli: str, kod, an: int, pay: int = PAY_ADIM) -> int | None:
    """Kodun denk geldiği zaman adımı (en yakını) ya da None. Biçimsiz kod hiç hesaplanmaz."""
    kod = str(kod or "")
    if len(kod) != HANE or not metin.rakam_mi(kod):
        return None
    simdiki, bulunan = an // ADIM_SN, None
    for fark in sorted(range(-pay, pay + 1), key=abs):
        if hmac.compare_digest(kod_hesapla(gizli, simdiki + fark), kod) and bulunan is None:
            bulunan = simdiki + fark
    return bulunan


# ---- kayıt --------------------------------------------------------------------------------------
def tanimlilar(b) -> dict[int, dict]:
    """{ogretmen_id: {"zaman"}} — panel sütunu için (gizli SELECT edilmez)."""
    return {s["ogretmen_id"]: {"zaman": s["olusturma"]} for s in b.execute("SELECT ogretmen_id, olusturma FROM ogretmen_telefon")}


def kullanir(b, ogretmen_id: int) -> bool:
    """Bu öğretmen girişte telefon kodu mu kullanıyor (özellik açık ve telefonu tanımlı)?"""
    return etkin(b) and bool(b.execute("SELECT 1 FROM ogretmen_telefon WHERE ogretmen_id = ?", (ogretmen_id,)).fetchone())


def dogrula(b, ogretmen_id: int, kod, an: int) -> str:
    """'tamam' (adım tüketildi) | 'kullanildi' | 'hatali'."""
    satir = b.execute("SELECT gizli, son_adim FROM ogretmen_telefon WHERE ogretmen_id = ?", (ogretmen_id,)).fetchone()
    adim = adim_bul(satir["gizli"], kod, an) if satir else None
    if adim is None:
        return "hatali"
    # Koşul UPDATE'in içinde: aynı kod iki tahtadan aynı anda gelse de yalnız biri geçer.
    yazilan = b.execute("UPDATE ogretmen_telefon SET son_adim = ? WHERE ogretmen_id = ? AND son_adim < ?", (adim, ogretmen_id, adim))
    return "tamam" if yazilan.rowcount == 1 else "kullanildi"


def kaldir(b, ogretmen_id: int) -> bool:
    """Telefon tanımını siler; öğretmenin açık yoklama oturumları da düşer (telefon kaybolmuş olabilir)."""
    silindi = b.execute("DELETE FROM ogretmen_telefon WHERE ogretmen_id = ?", (ogretmen_id,)).rowcount == 1
    if silindi:
        b.execute("DELETE FROM yoklama_belirtec WHERE ogretmen_id = ?", (ogretmen_id,))
    return silindi


# ---- tanımlama (karekod) ------------------------------------------------------------------------
@dataclass
class Tanim:
    ogretmen_id: int
    kod: str
    gizli: str
    kullanici_id: int
    bitis: int


class TanimDeposu:
    """Karekodu gösterilen ama henüz doğrulanmayan telefonlar: yalnız bellekte, 10 dk. Veritabanına ancak telefonun
    ürettiği kod girilince yazılır (karekodu okutamayan öğretmenin PIN'i kapanmasın)."""

    def __init__(self):
        self._kayitlar: dict[str, Tanim] = {}

    def temizle(self, an: int | None = None) -> None:
        an = vt.simdi() if an is None else an
        for k, t in list(self._kayitlar.items()):  # yerinde siler: zamanlayıcı ayrı iş parçacığından çağırır
            if t.bitis <= an:
                self._kayitlar.pop(k, None)

    def baslat(self, ogretmen_id: int, kod: str, kullanici_id: int, an: int) -> tuple[str, Tanim]:
        self.temizle(an)
        self._kayitlar = {k: t for k, t in self._kayitlar.items() if t.ogretmen_id != ogretmen_id}
        belirtec = guvenlik.belirtec()
        self._kayitlar[belirtec] = tanim = Tanim(ogretmen_id, kod, gizli_uret(), kullanici_id, an + TANIM_OMRU_SN)
        return belirtec, tanim

    def bul(self, belirtec, kullanici_id: int, an: int) -> Tanim | None:
        self.temizle(an)
        tanim = self._kayitlar.get(str(belirtec or ""))
        return tanim if tanim and tanim.kullanici_id == kullanici_id else None

    def sil(self, belirtec) -> None:
        self._kayitlar.pop(str(belirtec or ""), None)


def tanimla(b, tanim: Tanim, kod, an: int) -> None:
    """Telefonun ürettiği kod doğruysa tanımı yazar; değilse nedenini söyleyen ValueError."""
    kod = "".join(str(kod or "").split())
    adim = adim_bul(tanim.gizli, kod, an)
    if adim is None:
        uzak = adim_bul(tanim.gizli, kod, an, SAPMA_ADIM)
        if uzak is not None:
            fark = uzak - an // ADIM_SN
            dakika = max(1, round(abs(fark) * ADIM_SN / 60))
            raise ValueError(
                f"Telefon doğru tanımlandı ama saatler tutmuyor: sunucu bilgisayarının saati telefondan yaklaşık {dakika} dakika "
                f"{'geri' if fark > 0 else 'ileri'}. Saati düzeltip yeni kodu girin; düzelmezse kodlar tahtada da kabul edilmez."
            )
        raise ValueError("Kod doğrulanamadı. Telefonda o an görünen 6 haneli kodu girin.")
    b.execute(
        "INSERT INTO ogretmen_telefon (ogretmen_id, gizli, olusturma, son_adim) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(ogretmen_id) DO UPDATE SET gizli = excluded.gizli, olusturma = excluded.olusturma, son_adim = excluded.son_adim",
        (tanim.ogretmen_id, tanim.gizli, an, adim),
    )


def adres(kod: str, gizli: str) -> str:
    """otpauth:// adresi. Kişi ve okul adı YOK (yukarıdaki not)."""
    etiket = quote(f"{UYGULAMA_ADI}:Öğretmen kodu {kod}", safe=":")
    return f"otpauth://totp/{etiket}?" + urlencode({"secret": gizli, "issuer": UYGULAMA_ADI}, quote_via=quote)


def karekod(icerik: str) -> dict:
    """Şablonun çizeceği karekod: {"kenar": modül sayısı (4 modül boşlukla), "yol": SVG path}. Satır içi stil yok (CSP)."""
    matris = [list(satir) for satir in segno.make(icerik, error="m", micro=False).matrix]
    parcalar = []
    for y, satir in enumerate(matris):
        x = 0
        while x < len(satir):
            if satir[x]:
                bas = x
                while x < len(satir) and satir[x]:
                    x += 1
                parcalar.append(f"M{bas + 4} {y + 4}h{x - bas}v1h-{x - bas}z")
            else:
                x += 1
    return {"kenar": len(matris) + 8, "yol": "".join(parcalar)}


def gizli_yazi(gizli: str) -> str:
    """Karekod okutulamazsa elle yazılacak anahtar, dörderli."""
    return " ".join(gizli[i : i + 4] for i in range(0, len(gizli), 4))


# ---- kilitten yoklamaya geçiş --------------------------------------------------------------------
class DevamDeposu:
    """Kilidi telefon koduyla açan öğretmenin aynı tahtada yoklamayı yeniden kod girmeden başlatma hakkı.
    Yalnız bellekte ve özetiyle; tek kullanımlık, tahtaya bağlı, DEVAM_SN. Tahta başına bir tane."""

    def __init__(self):
        self._kayitlar: dict[int, tuple[str, int, int]] = {}  # tahta_id -> (özet, ogretmen_id, bitis)

    def ver(self, tahta_id: int, ogretmen_id: int, an: int) -> str:
        belirtec = guvenlik.belirtec()
        self._kayitlar[tahta_id] = (guvenlik.ozet(belirtec), ogretmen_id, an + DEVAM_SN)
        return belirtec

    def ogretmen_sil(self, ogretmen_id: int) -> None:
        """Telefonu değişen ya da kaldırılan öğretmenin eski telefonla kazandığı haklar düşer."""
        self._kayitlar = {t: k for t, k in self._kayitlar.items() if k[1] != ogretmen_id}

    def al(self, tahta_id: int, belirtec, an: int) -> int | None:
        kayit = self._kayitlar.get(tahta_id)
        if not kayit or not isinstance(belirtec, str) or not hmac.compare_digest(kayit[0], guvenlik.ozet(belirtec[:200])):
            return None
        del self._kayitlar[tahta_id]
        return kayit[1] if kayit[2] > an else None
