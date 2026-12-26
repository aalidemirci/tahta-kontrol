"""Sunucuyla konuşan istemci.

Sunucu kendi ürettiği sertifikayı kullanır; ajan sertifika zincirine değil,
kurulumda kaydedilen parmak izine (SHA-256) güvenir. Parmak izi tutmayan
sunucuya tek bayt gönderilmez.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import ssl
from urllib.parse import urlsplit

# JSON içinde sınav/yoklama listeleri de taşınır. Paket sınırı mevcut paketin
# büyümesine pay bırakır; logo sınırı sunucudaki kabul sınırıyla aynıdır.
JSON_SINIRI = 4 * 1024 * 1024
PAKET_SINIRI = 16 * 1024 * 1024
LOGO_SINIRI = 256 * 1024
GORSEL_SINIRI = 1024 * 1024  # duyuru görseli (0.29.0; tahta_ajan.gorsel.BOYUT_EN_COK ile aynı)


class BaglantiHatasi(Exception):
    pass


class ParmakIziHatasi(BaglantiHatasi):
    pass


def _yanit_oku(yanit, sinir: int) -> bytes:
    """Başlığa güvenmeden en çok sınır + 1 bayt okur; kesik gövdeyi reddeder."""
    # HTTPResponse.length, chunked yanıtta None'dır; Content-Length yerine
    # HTTP ayrıştırıcısının seçtiği çerçevelemeyi izleriz.
    uzunluk = yanit.length
    if uzunluk is not None and uzunluk > sinir:
        raise BaglantiHatasi("Sunucu yanıtı izin verilen boyutu aşıyor.")
    icerik = bytearray()
    while len(icerik) <= sinir:
        parca = yanit.read(min(64 * 1024, sinir + 1 - len(icerik)))
        if not parca:
            break
        icerik.extend(parca)
    if len(icerik) > sinir:
        raise BaglantiHatasi("Sunucu yanıtı izin verilen boyutu aşıyor.")
    if uzunluk is not None and len(icerik) != uzunluk:
        raise BaglantiHatasi("Sunucu yanıtı tamamlanmadan bağlantı kapandı.")
    return bytes(icerik)


class Istemci:
    def __init__(self, sunucu: str, parmak_izi: str = "", tahta_id=None, anahtar: str = ""):
        self.sunucu = sunucu.rstrip("/")
        self.parmak_izi = (parmak_izi or "").lower().replace(":", "")
        self.tahta_id = tahta_id
        self.anahtar = anahtar
        parca = urlsplit(self.sunucu)
        self.guvenli = parca.scheme == "https"
        self.ana_makine = parca.hostname or ""
        self.port = parca.port or (443 if self.guvenli else 80)

    def _baglan(self, zaman_asimi: float):
        if not self.guvenli:
            return http.client.HTTPConnection(self.ana_makine, self.port, timeout=zaman_asimi)
        if not self.parmak_izi:
            raise ParmakIziHatasi("Sunucu parmak izi tanımlı değil.")
        baglam = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        baglam.check_hostname = False
        baglam.verify_mode = ssl.CERT_NONE
        baglanti = http.client.HTTPSConnection(
            self.ana_makine, self.port, timeout=zaman_asimi, context=baglam
        )
        baglanti.connect()
        sertifika = baglanti.sock.getpeercert(binary_form=True)
        if not sertifika or hashlib.sha256(sertifika).hexdigest() != self.parmak_izi:
            baglanti.close()
            raise ParmakIziHatasi("Sunucu sertifikası kayıtlı parmak iziyle uyuşmuyor.")
        return baglanti

    def _kimlik_basliklari(self) -> dict:
        basliklar = {"User-Agent": "tahta-ajan"}
        if self.tahta_id is not None:
            basliklar["X-Tahta-Id"] = str(self.tahta_id)
            basliklar["X-Tahta-Anahtar"] = self.anahtar
        return basliklar

    def indir(self, yol: str, dosya, boyut: int, devam=lambda: True, zaman_asimi: float = 30) -> int:
        """Büyük dosyayı (duyuru videosu) belleğe almadan `dosya`nın sonuna yazar; HTTP kodunu döndürür.

        Dosyada duran baytlar yeniden istenmez (`Range`); sunucu aralığı tanımazsa baştan yazılır. `boyut`tan fazlası
        kabul edilmez. `devam()` yanlış dönünce durur: yazılan kısım kalır, sonraki çağrı oradan sürer."""
        bas = dosya.tell()
        basliklar = self._kimlik_basliklari()
        if bas:
            basliklar["Range"] = f"bytes={bas}-"
        baglanti = None
        try:
            baglanti = self._baglan(zaman_asimi)
            baglanti.request("GET", yol, headers=basliklar)
            yanit = baglanti.getresponse()
            if yanit.status not in (200, 206):
                return yanit.status
            if yanit.status == 200 or not (yanit.getheader("Content-Range") or "").startswith(f"bytes {bas}-"):
                if yanit.status == 206:
                    raise BaglantiHatasi("Sunucu istenen aralığı göndermedi.")
                dosya.seek(0)
                dosya.truncate()
                bas = 0
            while devam():
                parca = yanit.read(256 * 1024)
                if not parca:
                    break
                bas += len(parca)
                if bas > boyut:
                    raise BaglantiHatasi("Sunucu yanıtı izin verilen boyutu aşıyor.")
                dosya.write(parca)
            return yanit.status
        except BaglantiHatasi:
            raise
        except (http.client.HTTPException, ssl.SSLError, OSError) as hata:
            raise BaglantiHatasi(f"{type(hata).__name__}: {hata}") from hata
        finally:
            if baglanti is not None:
                try:
                    baglanti.close()
                except OSError:
                    pass

    def istek(self, yontem: str, yol: str, govde=None, zaman_asimi: float = 15, ham: bool = False):
        """(durum kodu, veri, başlıklar) döndürür. ham=True ise veri bayttır."""
        basliklar = {"Accept": "application/json", **self._kimlik_basliklari()}
        veri = None
        if govde is not None:
            veri = json.dumps(govde, ensure_ascii=False).encode("utf-8")
            basliklar["Content-Type"] = "application/json; charset=utf-8"
        baglanti = None
        try:
            baglanti = self._baglan(zaman_asimi)
            baglanti.request(yontem, yol, body=veri, headers=basliklar)
            yanit = baglanti.getresponse()
            sinir = PAKET_SINIRI if ham and yol == "/ajan/paket" else JSON_SINIRI
            if ham and yol == "/ajan/logo":
                sinir = LOGO_SINIRI
            if ham and yol.startswith("/ajan/gorsel/"):
                sinir = GORSEL_SINIRI
            icerik = _yanit_oku(yanit, sinir)
            yanit_basliklari = {k.lower(): v for k, v in yanit.getheaders()}
            if ham:
                return yanit.status, icerik, yanit_basliklari
            try:
                cozulmus = json.loads(icerik.decode("utf-8")) if icerik else {}
            except ValueError:
                cozulmus = {"hata": icerik[:200].decode("utf-8", "replace")}
            return yanit.status, cozulmus, yanit_basliklari
        except BaglantiHatasi:
            raise
        except (OSError, http.client.HTTPException, ssl.SSLError) as hata:
            raise BaglantiHatasi(f"{type(hata).__name__}: {hata}") from hata
        finally:
            if baglanti is not None:
                try:
                    baglanti.close()
                except OSError:
                    pass
