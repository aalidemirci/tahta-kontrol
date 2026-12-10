"""Panel: kilit ekranı sayaçları (0.26.0, kural 43; tasarım §6.2). Duyurular bölümünün "Sayaçlar" sekmesi.

Uçlar `web.uygulama_olustur` içinde `kaydet(uygulama, y)` ile eklenir. İş mantığı `sayac.py`'dedir. Yönetici ve idareci
kullanır (duyuru gibi). İşlem kaydına ad, tür, tahta sayısı yazılır; tarih/süre ayrıntısı da kişi verisi değildir.
"""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from . import hedef, sayac, vt
from .panel_duyuru import secenekler

YOL = "/sayaclar"


def bos_form() -> dict:
    return {"tur": "gun", "ad_secim": "TYT", "ad_serbest": "", "tarih": "", "sure_dk": 40, "baslangic": "hemen",
            "bas_saat": "", "kime": "tumu", "hedef": {}}  # fmt: skip


def _form_oku(form) -> dict:
    return {
        "tur": "deneme" if form.get("tur") == "deneme" else "gun",
        "ad_secim": str(form.get("ad_secim") or ""),
        "ad_serbest": str(form.get("ad_serbest") or "")[:200],
        "tarih": str(form.get("tarih") or "")[:20],
        "sure_dk": str(form.get("sure_dk") or "")[:5],
        "baslangic": "saat" if form.get("baslangic") == "saat" else "hemen",
        "bas_saat": str(form.get("bas_saat") or "")[:8],
        "kime": "tumu" if form.get("kime") == "tumu" else "secim",
        "hedef": hedef.formdan(form),
    }


def kaydet(uygulama, y) -> None:  # noqa: C901 (uç tanımları)
    def sayfa(istek: Request, k, *, form=None, hata: str = "", durum_kodu: int = 200, duzenle=None):
        simdi = vt.simdi()
        with vt.islem() as b:
            veri = sayac.liste(b, simdi)
            ayar = sayac.ayar_al(b)
            sec = secenekler(b)
        return y.sayfa(
            istek, "sayaclar.html", k, durum_kodu=durum_kodu, form=form or bos_form(), hata=hata, sayac_ayari=ayar,
            hazir_adlar=sayac.HAZIR_ADLAR, ad_en_uzun=sayac.AD_EN_UZUN, sure_siniri=sayac.DENEME_SURE_DK,
            secenekler=sec, duzenle=duzenle, **veri,
        )  # fmt: skip

    @uygulama.get(YOL, response_class=HTMLResponse)
    async def sayaclar(istek: Request):
        k = y.kullanici(istek)
        if not k:
            return y.yonlendir("/giris")
        return sayfa(istek, k)

    @uygulama.post(YOL)
    async def sayac_ekle(istek: Request):
        k = y.kullanici(istek)
        if not k:
            return y.yonlendir("/giris")
        form = await istek.form()
        girdi = _form_oku(form)
        simdi = vt.simdi()
        try:
            ad = sayac.ad_coz(form)
            temiz = hedef.dogrula({"tumu": True} if girdi["kime"] == "tumu" else girdi["hedef"])
            tarih = bas = bit = None
            if girdi["tur"] == "gun":
                tarih = sayac.gun_tarihi_coz(form, simdi)
            else:
                bas, bit = sayac.deneme_coz(form, simdi)
        except ValueError as hata:
            return sayfa(istek, k, form=girdi, hata=str(hata), durum_kodu=400)
        with vt.islem() as b:
            if not hedef.coz(b, temiz):
                hata = "Bu seçim şu an hiçbir tahtaya ulaşmıyor; sayaç kaydedilmedi."
            else:
                hata = ""
                sayac_id, idler = sayac.ekle(b, tur=girdi["tur"], ad=ad, temiz_hedef=temiz, kullanici_id=k["id"],
                                             simdi=simdi, tarih=tarih, baslangic=bas, bitis=bit)  # fmt: skip
                tur_adi = "Gün sayacı eklendi" if girdi["tur"] == "gun" else "Deneme sayacı başlatıldı"
                vt.kayit_dus(b, k["ad"], tur_adi, f"#{sayac_id} {ad} · {len(idler)} tahta", y.istemci_ip(istek))
        if hata:
            return sayfa(istek, k, form=girdi, hata=hata, durum_kodu=400)
        if girdi["tur"] == "deneme" and bas <= simdi:
            y.uyandir_hepsi(idler)
            return y.yonlendir(YOL, f"Deneme sayacı {len(idler)} tahtada başladı.")
        if girdi["tur"] == "deneme":
            return y.yonlendir(YOL, f"Deneme sayacı kaydedildi; saatinde {len(idler)} tahtada başlar.")
        y.uyandir_hepsi(idler)
        return y.yonlendir(YOL, f"Gün sayacı {len(idler)} tahtaya eklendi.")

    @uygulama.post(YOL + "/{sayac_id}/gorunur")
    async def sayac_gorunur(istek: Request, sayac_id: int):
        k = y.kullanici(istek)
        if not k:
            return y.yonlendir("/giris")
        form = await istek.form()
        acik = form.get("gorunur") == "1"
        with vt.islem() as b:
            s = b.execute("SELECT * FROM sayac WHERE id = ? AND tur = 'gun' AND durum = 'etkin'", (sayac_id,)).fetchone()
            if not s:
                return y.yonlendir(YOL, "Sayaç bulunamadı.", hata=True)
            b.execute("UPDATE sayac SET gorunur = ? WHERE id = ?", (int(acik), sayac_id))
            idler = sayac.tahtalari(b, sayac_id)
            vt.kayit_dus(b, k["ad"], "Gün sayacı " + ("gösteriliyor" if acik else "gizlendi"), f"#{sayac_id} {s['ad']}",
                         y.istemci_ip(istek))  # fmt: skip
        y.uyandir_hepsi(idler)
        return y.yonlendir(YOL, "Sayaç tahtalarda gösteriliyor." if acik else "Sayaç tahtalarda gizlendi.")

    @uygulama.post(YOL + "/{sayac_id}/sil")
    async def sayac_sil(istek: Request, sayac_id: int):
        k = y.kullanici(istek)
        if not k:
            return y.yonlendir("/giris")
        with vt.islem() as b:
            s = b.execute("SELECT * FROM sayac WHERE id = ? AND tur = 'gun'", (sayac_id,)).fetchone()
            if not s:
                return y.yonlendir(YOL, "Sayaç bulunamadı.", hata=True)
            idler = sayac.tahtalari(b, sayac_id)
            b.execute("DELETE FROM sayac WHERE id = ?", (sayac_id,))
            vt.kayit_dus(b, k["ad"], "Gün sayacı silindi", f"#{sayac_id} {s['ad']}", y.istemci_ip(istek))
        y.uyandir_hepsi(idler)
        return y.yonlendir(YOL, "Sayaç silindi.")

    @uygulama.post(YOL + "/{sayac_id}/bitir")
    async def deneme_bitir(istek: Request, sayac_id: int):
        k = y.kullanici(istek)
        if not k:
            return y.yonlendir("/giris")
        simdi = vt.simdi()
        with vt.islem() as b:
            s = b.execute("SELECT * FROM sayac WHERE id = ? AND tur = 'deneme'", (sayac_id,)).fetchone()
            if not s or s["durum"] != "etkin" or s["bitis"] <= simdi:
                return y.yonlendir(YOL, "Bu deneme sayacı zaten bitmiş.", hata=True)
            b.execute("UPDATE sayac SET durum = 'bitirildi' WHERE id = ?", (sayac_id,))
            idler = sayac.tahtalari(b, sayac_id)
            vt.kayit_dus(b, k["ad"], "Deneme sayacı bitirildi", f"#{sayac_id} {s['ad']}", y.istemci_ip(istek))
        y.uyandir_hepsi(idler)
        return y.yonlendir(YOL, "Deneme sayacı bitirildi.")

    @uygulama.post(YOL + "/ayar")
    async def sayac_ayar(istek: Request):
        k = y.kullanici(istek)
        if not k:
            return y.yonlendir("/giris")
        if k["rol"] != "yonetici":
            return y.yonlendir(YOL, "Sayaç ayarlarını yalnız yönetici değiştirir.", hata=True)
        form = await istek.form()
        try:
            yeni = sayac.ayar_coz(form)
        except ValueError as hata:
            return y.yonlendir(YOL, str(hata), hata=True)
        with vt.islem() as b:
            vt.ayar_yaz(b, sayac.AYAR, yeni)
            vt.kayit_dus(b, k["ad"], "Sayaç ayarı değişti",
                         f"gün sayaçları {'açık' if yeni['gun'] else 'kapalı'}, deneme {'açık' if yeni['deneme'] else 'kapalı'}",
                         y.istemci_ip(istek))  # fmt: skip
            idler = [t[0] for t in b.execute("SELECT id FROM tahta WHERE durum = 'onayli'")]
        y.uyandir_hepsi(idler)
        return y.yonlendir(YOL, "Sayaç ayarı kaydedildi.")
