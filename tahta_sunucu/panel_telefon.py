"""Telefon kodu uçları (0.31.0, kural 48). `panel_yoklama.kaydet` içinden çağrılır (PIN kapısı ve oturum yanıtı ortaktır).

Panel (yalnız yönetici; hepsi no-store):
  POST /ogretmenler/telefon {id}                → karekod sayfası (gizli anahtar yalnız bu yanıtta; yönlendirme yok)
  POST /ogretmenler/telefon/dogrula {belirtec, kod} → kod doğruysa tanımı yazar
  POST /ogretmenler/telefon/kaldir {id}         → tanımı siler, PIN yeniden geçerli olur
Tahta (X-Tahta-Id/X-Tahta-Anahtar, onaylı tahta):
  POST /ajan/telefon/kilit_ac {kod, pin}  → 200 {"tamam": true, "devam": belirteç | null, "devam_sn": 300}
      403 hatalı · 409 kapalı/sınav/acil · 423 kilitli · 429 bekleme ({"hata", "bekleme_sn"})
  POST /ajan/telefon/yoklama {devam}      → /ajan/yoklama/baslat ile AYNI yanıt; 401 süresi dolmuş (ajan PIN sayfasını açar)
Sunucu kilidi AÇMAZ (kilit tahtadadır): onay verir, kayda yazar; kilidi ajan servisi açar.
"""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

from . import acil, metin, telefon_kod, vt
from . import yoklama as yk

DONUS = "/ogretmenler"


def kaydet(uygulama, y, *, kapi, yonetici_gerek, ajan_govdesi, sinavda, oturum_yaniti) -> None:
    tanimlar = telefon_kod.TanimDeposu()
    devamlar = telefon_kod.DevamDeposu()
    uygulama.state.telefon_tanimlari = tanimlar

    def ip(istek: Request) -> str:
        return y.istemci_ip(istek)

    def ogretmen(b, ham):
        ham = str(ham or "").strip()
        return b.execute(
            "SELECT o.*, p.kod, p.kilitli FROM ogretmen o JOIN ogretmen_pin p ON p.ogretmen_id = o.id WHERE o.id = ?",
            (int(ham) if metin.rakam_mi(ham) and len(ham) <= 9 else -1,),
        ).fetchone()

    def sayfa(istek: Request, k, belirtec: str, tanim, ad_soyad: str, degisiyor: bool, hata: str = "", durum: int = 200):
        return y.sayfa(
            istek, "ogretmen_telefon.html", k, belirtec=belirtec, ad_soyad=ad_soyad, kod=tanim.kod, degisiyor=degisiyor,
            karekod=telefon_kod.karekod(telefon_kod.adres(tanim.kod, tanim.gizli)), gizli=telefon_kod.gizli_yazi(tanim.gizli),
            omur_dk=telefon_kod.TANIM_OMRU_SN // 60, tanim_hatasi=hata, durum_kodu=durum,
        )  # fmt: skip

    async def yonetici_formu(istek: Request, islem: str):
        """(kullanıcı, form, None) ya da (None, None, yanıt)."""
        k = y.kullanici(istek)
        if not k:
            return None, None, y.yonlendir("/giris")
        red = yonetici_gerek(istek, k, islem, DONUS)
        return (None, None, red) if red else (k, await istek.form(), None)

    @uygulama.post("/ogretmenler/telefon", response_class=HTMLResponse)
    async def telefon_baslat(istek: Request):
        k, form, yanit = await yonetici_formu(istek, "Öğretmen telefonu tanımlama")
        if yanit:
            return yanit
        with vt.islem() as b:
            o = ogretmen(b, form.get("id"))
            if not telefon_kod.etkin(b):
                return y.yonlendir(DONUS, "Telefon kodu kapalı; önce Ayarlar › Kilit ve güvenlik bölümünden açın.", hata=True)
            if not o or not o["aktif"]:
                return y.yonlendir(DONUS, "Etkin öğretmen bulunamadı.", hata=True)
            degisiyor = o["id"] in telefon_kod.tanimlilar(b)
            ad_soyad = yk.ogretmen_tam_ad(o)
        belirtec, tanim = tanimlar.baslat(o["id"], o["kod"], k["id"], vt.simdi())
        return sayfa(istek, k, belirtec, tanim, ad_soyad, degisiyor)

    @uygulama.post("/ogretmenler/telefon/dogrula", response_class=HTMLResponse)
    async def telefon_dogrula(istek: Request):
        k, form, yanit = await yonetici_formu(istek, "Öğretmen telefonu tanımlama")
        if yanit:
            return yanit
        an, belirtec = vt.simdi(), str(form.get("belirtec", ""))
        tanim = tanimlar.bul(belirtec, k["id"], an)
        if not tanim:
            return y.yonlendir(DONUS, "Tanımlama süresi doldu; karekodu yeniden oluşturun.", hata=True)
        with vt.islem() as b:
            o = ogretmen(b, tanim.ogretmen_id)
            if not o or not o["aktif"] or not telefon_kod.etkin(b):
                tanimlar.sil(belirtec)
                return y.yonlendir(DONUS, "Telefon tanımlanamadı: öğretmen etkin değil ya da telefon kodu kapatılmış.", hata=True)
            degisiyor = o["id"] in telefon_kod.tanimlilar(b)
            try:
                telefon_kod.tanimla(b, tanim, form.get("kod"), an)
            except ValueError as hata:
                return sayfa(istek, k, belirtec, tanim, yk.ogretmen_tam_ad(o), degisiyor, str(hata), 400)
            yk.oturumlari_dusur(b, o["id"])
            vt.kayit_dus(b, k["ad"], "Öğretmen telefonu değiştirildi" if degisiyor else "Öğretmen telefonu tanımlandı",
                         f"kod {o['kod']}", ip(istek))  # fmt: skip
        tanimlar.sil(belirtec)
        return y.yonlendir(DONUS, f"Kod {o['kod']}: telefon tanımlandı. Bu öğretmen artık PIN yerine telefon kodu girer.")

    @uygulama.post("/ogretmenler/telefon/kaldir")
    async def telefon_kaldir(istek: Request):
        k, form, yanit = await yonetici_formu(istek, "Öğretmen telefonu kaldırma")
        if yanit:
            return yanit
        with vt.islem() as b:
            o = ogretmen(b, form.get("id"))
            if not o or not telefon_kod.kaldir(b, o["id"]):
                return y.yonlendir(DONUS, "Bu öğretmende tanımlı telefon yok.", hata=True)
            vt.kayit_dus(b, k["ad"], "Öğretmen telefonu kaldırıldı", f"kod {o['kod']}", ip(istek))
        return y.yonlendir(DONUS, f"Kod {o['kod']}: telefon kaldırıldı; öğretmen yeniden PIN'iyle girer.")

    # ---- tahta ---------------------------------------------------------------------------------------
    @uygulama.post("/ajan/telefon/kilit_ac")
    async def ajan_kilit_ac(istek: Request):
        cozulen, hata = await ajan_govdesi(istek, etkinlik_gerek=False)
        if hata:
            return hata
        tahta, govde = cozulen
        an = vt.simdi()
        kod = str(govde.get("kod", ""))[:8]
        kayit_kodu = f"öğretmen kodu {kod if yk.kod_gecerli(kod) else '?'}"
        kim = f"tahta:{tahta['ad']}"

        def red(ileti: str, durum: int, bekleme: int = 0):
            return JSONResponse({"hata": ileti, "bekleme_sn": bekleme}, status_code=durum)

        with vt.islem() as b:
            if not telefon_kod.kilit_acar(b):
                return red(telefon_kod.ILETI_KAPALI, 409)
            if acil.aktif(b, an):
                return red(telefon_kod.ILETI_ACIL, 409)
            if sinavda(b, tahta, an):
                return red(telefon_kod.ILETI_SINAV, 409)
            durum, ogr, bekleme = yk.pin_dogrula(b, kapi, kod, govde.get("pin", ""), tahta["id"], an, yalniz_telefon=True)
            if durum == "bekle":
                kapali = kapi.bekleme(tahta["id"], kod, an)[1] == yk.ILETI_TAHTA_KAPALI
                vt.kayit_dus(b, kim, "Telefon kodu girişi bekletildi", f"{kayit_kodu}, {bekleme} sn", ip(istek))
                return red(telefon_kod.ILETI_TAHTA_KAPALI if kapali else yk.ILETI_BEKLE, 429, bekleme)
            if durum == "kilitli":
                vt.kayit_dus(b, kim, "Kilitli girişle telefon kodu denemesi", kayit_kodu, ip(istek))
                return red(telefon_kod.ILETI_KILITLI, 423)
            if durum == "kullanildi":
                return red(telefon_kod.ILETI_KULLANILDI, 403)
            if durum != "tamam":
                vt.kayit_dus(b, kim, "Hatalı telefon kodu", kayit_kodu, ip(istek))
                return red(telefon_kod.ILETI_HATALI, 403)
            vt.kayit_dus(b, kim, "Kilit telefon koduyla açıldı", kayit_kodu, ip(istek))
            devam = devamlar.ver(tahta["id"], ogr["id"], an) if yk.etkin(b) else None
        return {"tamam": True, "devam": devam, "devam_sn": telefon_kod.DEVAM_SN}

    @uygulama.post("/ajan/telefon/yoklama")
    async def ajan_yoklama(istek: Request):
        cozulen, hata = await ajan_govdesi(istek)
        if hata:
            return hata
        tahta, govde = cozulen
        an = vt.simdi()
        with vt.islem() as b:
            if sinavda(b, tahta, an):
                return JSONResponse({"hata": yk.ILETI_SINAV}, status_code=409)
            oid = devamlar.al(tahta["id"], govde.get("devam"), an)
            o = ogretmen(b, oid) if oid is not None else None
            # Arada telefon kaldırılmış, öğretmen pasifleşmiş ya da girişi kilitlenmiş olabilir.
            if not o or not o["aktif"] or o["kilitli"] or not telefon_kod.kullanir(b, o["id"]):
                return JSONResponse({"hata": yk.ILETI_OTURUM_BITTI}, status_code=401)
            return oturum_yaniti(b, istek, tahta, o, an, "telefon koduyla açılan kilitten")
