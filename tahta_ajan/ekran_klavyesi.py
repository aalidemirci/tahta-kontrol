"""Kilit sırasında ETAP'ın ekran klavyesini gizler (0.31.1).

ETA Klavye'nin penceresi pencere yöneticisini atlar (override-redirect): tam ekran ve "hep üstte" kilit ekranının da
üstünde kalır. Kilit bütün dokunuşları kendine bağladığı için klavye dokunuşu almaz, kendi düğmesiyle kapatılamaz ve tuş
takımını örter (30.12.2026, bir ETAP tahtası). Bu yüzden kilit açılırken ve sürdükçe klavyeye oturum veri yolundan
"hide" yollanır. Klavye kapatılmaz, ayarına dokunulmaz; kilit açılınca her zamanki gibi kullanılır.

Çağrı eşzamansızdır ve yanıt beklenmez: klavye yoksa, donmuşsa ya da veri yolu yoksa kilit ekranı bundan etkilenmez.
"""

from __future__ import annotations

AD = "org.eta.virtualkeyboard"
YOL = "/VirtualKeyboard"
ARAYUZ = "org.eta.virtualkeyboard"
YONTEM = "hide"
ZAMAN_ASIMI_MS = 1000


class Gizleyici:
    """`gio`: gi.repository.Gio (ekran.py verir; testte sahtesi)."""

    def __init__(self, gio, hata_yaz=None):
        self.gio = gio
        self.hata_yaz = hata_yaz or (lambda hata: None)
        self.yol = None
        self.istendi = False  # bağlantı kurulmadan kilit geldiyse kurulunca hemen gizlenir
        try:
            gio.bus_get(gio.BusType.SESSION, None, self._baglandi)
        except Exception as hata:
            self.hata_yaz(hata)

    def _baglandi(self, _kaynak, sonuc, *_):
        try:
            self.yol = self.gio.bus_get_finish(sonuc)
            # Varsayılanı "yol kapanınca süreçten çık"tır; kilit ekranı bu yüzden ölmesin.
            self.yol.set_exit_on_close(False)
        except Exception as hata:
            self.hata_yaz(hata)
            return
        if self.istendi:
            self.gizle()

    def birak(self):
        """Kilit kalktı: geç kurulan bağlantı, öğretmenin açtığı klavyeyi gizlemesin."""
        self.istendi = False

    def gizle(self):
        self.istendi = True
        if self.yol is None:
            return
        try:
            # NO_AUTO_START: klavye çalışmıyorsa çalıştırılmaz. Geri çağrı yok: yanıt ve hata beklenmez.
            self.yol.call(AD, YOL, ARAYUZ, YONTEM, None, None, self.gio.DBusCallFlags.NO_AUTO_START,
                          ZAMAN_ASIMI_MS, None, None)  # fmt: skip
        except Exception as hata:
            self.yol = None  # bozuk bağlantı her saniye yeniden denenmez
            self.hata_yaz(hata)
