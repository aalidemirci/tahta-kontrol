"""Panel: duyurular, duyuru planları ve hedef önizlemesi.

Uçlar `web.uygulama_olustur` içinde `kaydet(uygulama, y)` ile eklenir; `y` ortak
yardımcıları taşır (kullanici, sayfa, yonlendir, uyandir_hepsi, istemci_ip …).
İş mantığı `duyuru.py`, `zamanlama.py`, `hedef.py`'dedir.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.requests import ClientDisconnect

from tahta_ajan import bicim

from . import acil, dugme, duyuru, gorsel, guvenlik, hedef, metin, program, sinav, video, vt, zamanlama
from .zamanlama import ISTANBUL

GECMIS_EN_COK = 100
YETKI_ILETISI = "Bu {tur} {sahip} kullanıcısına ait; yalnız oluşturan ya da yönetici değiştirebilir."


FORM_EN_COK = 12 * 1024 * 1024  # duyuru formunun gövdesi: en çok 10 görsel x 1 MB + alanlar
FORM_BUYUK = "Gönderilen dosyalar çok büyük ya da okunamadı. Görsel başına en çok 1 MB, en çok 10 görsel ekleyin."
ON_SECIM_EN_COK = 500  # /duyurular/yeni?tahta=… ön seçiminde okunan en çok değer


def yetkili_mi(k, sahip: str) -> bool:
    return k["rol"] == "yonetici" or k["ad"] == sahip


def _bugun() -> str:
    return datetime.now(ISTANBUL).date().isoformat()


def bos_form() -> dict:
    """Yeni duyuru formunun varsayılan değerleri (şablon `form` bağlamı)."""
    return {
        "baslik": "",
        "metin": "",
        "sure_dk": 5,
        "kapatilabilir": True,
        # 0.25.0 (kural 42): tam ekran | duran (kilit ekranında kalır); kalış süresi saat ya da gün.
        "kip": "tam",
        "kalis": 1,
        "kalis_birim": "gun",
        "zaman": "hemen",
        "bir_tarih": "",
        "bir_saat": "",
        "siklik": "gunluk",
        "hafta_sonu": False,
        "gunler": [0, 1, 2, 3, 4],
        "tekrar_saat": "",
        "baslangic": _bugun(),
        "bitis": "",
        "kime": "tumu",
        "hedef": {},
        # 0.29.0 (kural 45): görsel özetleri (sırayla) ve dönüş süresi.
        "gorseller": [],
        "gorsel_sn": gorsel.DONUS_VARSAYILAN,
        # Kural 46: video özeti ('' = yok).
        "video": "",
    }


def _hedef_formu(ham: dict) -> dict:
    """Hedef sözlüğünü formun "Kime" alanlarına çevirir (işaretli kutular için)."""
    if ham.get("tumu"):
        return {"kime": "tumu", "hedef": {}}
    return {"kime": "secim", "hedef": {a: list(d) for a, d in ham.items() if isinstance(d, list)}}


def _kalis_formu(kip: str, kalis_sn: int) -> dict:
    """Kalış süresini formun iki alanına çevirir: tam gün ise gün, değilse saat."""
    if kip not in duyuru.KALICI_KIPLER or kalis_sn <= 0:
        return {"kip": "tam"}
    if kalis_sn % 86400 == 0:
        return {"kip": kip, "kalis": kalis_sn // 86400, "kalis_birim": "gun"}
    return {"kip": kip, "kalis": max(1, kalis_sn // 3600), "kalis_birim": "saat"}


def plandan_form(plan) -> dict:
    form = bos_form()
    form.update(
        baslik=plan["baslik"],
        metin=plan["metin"],
        sure_dk=plan["sure_sn"] // 60,
        kapatilabilir=bool(plan["kapatilabilir"]),
        gorsel_sn=plan["gorsel_sn"],
        **_kalis_formu(plan["kip"], plan["kalis_sn"]),
    )
    if plan["tekrar"] == "tek":
        form.update(zaman="bir_kez", bir_tarih=plan["baslangic"], bir_saat=plan["saat"])
    else:
        form.update(
            zaman="tekrarli",
            siklik=plan["tekrar"],
            hafta_sonu=plan["gunler"] == zamanlama.HER_GUN,
            gunler=sorted(zamanlama.gunler_kumesi(plan)),
            tekrar_saat=plan["saat"],
            baslangic=plan["baslangic"],
            bitis=plan["bitis"],
        )
    try:
        form.update(_hedef_formu(hedef.dogrula(plan["hedef_json"])))
    except ValueError:
        form.update(kime="secim", hedef={})
    return form


def yayindan_form(yayin) -> dict:
    form = bos_form()
    form.update(
        baslik=yayin["baslik"],
        metin=yayin["metin"],
        sure_dk=max(1, yayin["sure_sn"] // 60),
        kapatilabilir=bool(yayin["kapatilabilir"]),
        gorsel_sn=yayin["gorsel_sn"],
        **_kalis_formu(yayin["kip"], yayin["kalis_sn"]),
    )
    try:
        form.update(_hedef_formu(hedef.dogrula(yayin["hedef_json"])))
    except ValueError:
        pass
    return form


def gonderilen_form(form, gorseller=(), video_ozeti: str = "") -> dict:
    """Hatalı gönderimde formu kullanıcının yazdıklarıyla yeniden doldurmak için (yüklenen görseller kaybolmaz)."""
    sonuc = bos_form()
    sonuc["gorseller"] = list(gorseller)
    sonuc["video"] = video_ozeti
    if str(form.get("gorsel_sn")) in {str(s) for s in gorsel.DONUS_SN}:
        sonuc["gorsel_sn"] = int(str(form.get("gorsel_sn")))
    for ad in ("baslik", "metin", "zaman", "bir_tarih", "bir_saat", "siklik", "tekrar_saat", "baslangic", "bitis",
               "kip", "kalis", "kalis_birim"):
        if form.get(ad) is not None:
            sonuc[ad] = str(form.get(ad))
    try:
        sonuc["sure_dk"] = int(str(form.get("sure_dk", "5")))
    except ValueError:
        sonuc["sure_dk"] = str(form.get("sure_dk", ""))
    sonuc["kapatilabilir"] = form.get("kapatilabilir") == "1"
    sonuc["hafta_sonu"] = form.get("hafta_sonu") == "1"
    sonuc["gunler"] = sorted({int(g) for g in form.getlist("gun") if str(g) in ("0", "1", "2", "3", "4", "5", "6")})
    sonuc["kime"] = "tumu" if form.get("kime") == "tumu" else "secim"
    sonuc["hedef"] = hedef.formdan(form) if sonuc["kime"] == "secim" else {}
    return sonuc


def secenekler(b) -> dict:
    """"Kime" bölümünün seçenekleri: yalnız kayıtlı (onaylı) tahtalarda geçen değerler."""
    tahtalar = b.execute("SELECT * FROM tahta WHERE durum = 'onayli'").fetchall()
    binalar: dict[str, str] = {}
    katlar, duzeyler, devreler = set(), set(), set()
    turetilen = program.tahta_devreleri(b)  # ikili eğitimde "devre" alanı boş tahtalar için
    for t in tahtalar:
        if t["bina"]:
            binalar.setdefault(hedef.bina_anahtari(t["bina"]), t["bina"].strip())
        if t["kat"] is not None:
            katlar.add(t["kat"])
        duzeyler.update(hedef.kume(t["duzeyler"]))
        if t["devre"] or turetilen.get(t["id"]):
            devreler.add(t["devre"] or turetilen[t["id"]])
    if "her_ikisi" in devreler:
        devreler.update(("sabah", "ogle"))
    gruplar = b.execute(
        "SELECT g.id, g.ad, g.aciklama, COUNT(u.tahta_id) AS uye_sayisi FROM tahta_grubu g "
        "LEFT JOIN tahta_grubu_uye u ON u.grup_id = g.id LEFT JOIN tahta t ON t.id = u.tahta_id AND t.durum = 'onayli' "
        "GROUP BY g.id ORDER BY g.ad COLLATE NOCASE"
    ).fetchall()
    return {
        "binalar": sorted(binalar.values(), key=metin.tr_sirala_anahtari),
        "katlar": [(k, hedef.kat_adi(k)) for k in sorted(katlar)],
        "duzeyler": [(d, hedef.DUZEYLER[d]) for d in hedef.DUZEYLER if d in duzeyler],
        "devreler": [(d, hedef.DEVRELER[d]) for d in ("sabah", "ogle") if d in devreler],
        "gruplar": [{"id": g["id"], "ad": g["ad"], "aciklama": g["aciklama"], "uye_sayisi": g["uye_sayisi"]} for g in gruplar],
        "tahtalar": [
            {"id": t["id"], "ad": t["ad"], "derslik": t["derslik"], "alanlar": hedef.alanlar_metni(t)}
            for t in sorted(tahtalar, key=lambda t: metin.tr_sirala_anahtari(t["ad"]))
        ],
    }


# Duyuru metni/süre iletileri (zamanlama.form_coz bunları zaman alanlarından ÖNCE denetler).
_ICERIK_HATALARI = ("Duyuru metni ", "Duyuru başlığı", "Görsel", "Video", "Duyuruya ya görsel", "Yüzer düğme", "Süre ", "Kilit ekranında ", "Duyurunun nerede ")


def hata_yeri(hata: Exception) -> str:
    """Doğrulama iletisinin tek sayfalık formda çizileceği bölüm: icerik | kime | zaman (0.19.0; yalnız görünüm)."""
    yer = getattr(hata, "yer", "")
    if yer:
        return yer
    ileti = str(hata)
    if ileti == guvenlik.TC_KIMLIK_ILETISI or ileti.startswith(_ICERIK_HATALARI):
        return "icerik"
    return "zaman"


async def formu_oku(istek: Request):
    """Duyuru formunu okur (JS'siz gönderimde görsel dosyaları da taşır). Çok büyük ya da bozuk gövdede None."""
    try:
        if int(istek.headers.get("content-length") or 0) > FORM_EN_COK:
            return None
        return await istek.form(max_files=gorsel.EN_COK + 1)
    except Exception:
        return None


async def gorselleri_al(form, simdi: int) -> tuple[list[str], str]:
    """(görsel özetleri, hata iletisi). Gizli `gorsel` alanları (daha önce yüklenenler, sırayla), `gorsel_cikar` ile
    çıkarılanlar düşülür, `gorsel_dosya` dosyaları (JS'siz) sona eklenir. Hatada da geçerli olanlar döner ki form
    yeniden çizilince kaybolmasın."""
    cikar = {str(d) for d in form.getlist("gorsel_cikar")}
    istenen = [o for o in dict.fromkeys(str(d) for d in form.getlist("gorsel")) if o not in cikar]
    dosyalar = [d for d in form.getlist("gorsel_dosya") if isinstance(d, UploadFile) and d.filename]
    if not istenen and not dosyalar:
        return [], ""
    icerikler = [await d.read(gorsel.BOYUT_EN_COK + 1) for d in dosyalar]
    hata = ""
    with vt.islem() as b:
        liste = gorsel.var_olanlar(b, istenen)
        if len(liste) != len(istenen):
            hata = gorsel.ILETI_YOK
        for veri in icerikler:
            if len(liste) >= gorsel.EN_COK:
                hata = gorsel.ILETI_COK
                break
            try:
                sha = gorsel.ekle(b, veri, simdi)["sha256"]
            except ValueError as sorun:
                hata = str(sorun)
                continue
            if sha not in liste:
                liste.append(sha)
    if len(liste) > gorsel.EN_COK:
        liste, hata = liste[: gorsel.EN_COK], gorsel.ILETI_COK
    return liste, hata


def videoyu_al(form, gorseller) -> tuple[str, str]:
    """(video özeti, hata iletisi). Video formda yalnız gizli `video` alanıdır (yükleme /api/duyuru-video ile yapılır)."""
    sha = "" if form.get("video_cikar") == "1" else str(form.get("video") or "")
    listede = form.get("kip") == "liste"
    if not sha:
        return "", video.ILETI_LISTE if listede else ""
    with vt.islem() as b:
        if not video.bilgisi(b, sha):
            return "", video.ILETI_YOK
        dugme_acik = dugme.ayar_al(b)["acik"]
    if gorseller:
        return sha, video.ILETI_IKISI
    if listede and not dugme_acik:
        return sha, video.ILETI_DUGME
    return sha, video.ILETI_KIP if form.get("kip") == "duran" else ""


def kaydet(uygulama, y) -> None:  # noqa: C901 (uç tanımları)
    def form_sayfasi(istek: Request, k, form: dict, *, plan=None, hata: str = "", durum_kodu: int = 200, on_secim=None,
                     hata_yeri: str = ""):
        with vt.islem() as b:
            sec = secenekler(b)
            vid = video.bilgisi(b, form.get("video"))
            onizleme = None
            if form.get("kime") == "tumu" or form.get("hedef"):
                try:
                    temiz = hedef.dogrula({"tumu": True} if form.get("kime") == "tumu" else form["hedef"])
                    onizleme = {"sayi": len(hedef.coz(b, temiz)), "ozet": hedef.ozet(b, temiz)}
                except ValueError:
                    onizleme = None
        return y.sayfa(
            istek,
            "duyuru_form.html",
            k,
            durum_kodu=durum_kodu,
            form=form,
            plan=plan,
            duzenlenebilir=plan is None or yetkili_mi(k, plan["olusturan"]),
            hata=hata,
            hata_yeri=hata_yeri if hata else "",
            secenekler=sec,
            onizleme=onizleme,
            on_secim=on_secim,
            bugun=_bugun(),
            sure_siniri=zamanlama.DUYURU_SURE_DK,
            oniz_bloklar=bicim.coz(str(form.get("metin") or "")),
            gorsel_en_cok=gorsel.EN_COK,
            gorsel_sureleri=gorsel.DONUS_SN,
            video=dict(vid, sure=video.sure_yaz(vid["sure_sn"])) if vid else None,
            video_mb=video.BOYUT_EN_COK // 1024 // 1024,
            video_dk=video.SURE_EN_COK // 60,
        )

    # ---- liste -------------------------------------------------------------------------
    @uygulama.get("/duyurular", response_class=HTMLResponse)
    async def duyurular(istek: Request):
        k = y.kullanici(istek)
        if not k:
            return y.yonlendir("/giris")
        simdi = vt.simdi()
        with vt.islem() as b:
            yayindaki = b.execute(
                "SELECT * FROM duyuru WHERE durum = 'gonderildi' AND bitis > ? ORDER BY an DESC", (simdi,)
            ).fetchall()
            planlar = b.execute(
                "SELECT * FROM duyuru_plani WHERE durum != 'silindi' "
                "ORDER BY CASE durum WHEN 'etkin' THEN 0 WHEN 'duraklatildi' THEN 1 ELSE 2 END, id DESC"
            ).fetchall()
            gecmis = b.execute(f"SELECT * FROM duyuru ORDER BY an DESC, id DESC LIMIT {GECMIS_EN_COK}").fetchall()
            teslim = duyuru.teslimler(b, [d["id"] for d in [*yayindaki, *gecmis]])
            gorsel_sayisi = gorsel.sayilari(b, "duyuru", {d["id"] for d in [*yayindaki, *gecmis]})
            plan_gorselleri = gorsel.sayilari(b, "plan", [p["id"] for p in planlar])
            video_sonuc = video.sonuclar(b, {d["id"] for d in [*yayindaki, *gecmis] if d["video"]}, vt.simdi())
            sahipler = {d["id"]: duyuru.sahip(b, d) for d in [*yayindaki, *gecmis]}
            plan_satirlari = []
            for p in planlar:
                try:
                    hedef_ozet = hedef.ozet(b, hedef.dogrula(p["hedef_json"]))
                except ValueError:
                    hedef_ozet = "—"
                sonraki = zamanlama.sonraki(p, simdi, 1) if p["durum"] == "etkin" else []
                plan_satirlari.append(
                    {
                        "id": p["id"],
                        "baslik": p["baslik"],
                        "metin": p["metin"][:120],
                        "gorsel": plan_gorselleri.get(p["id"], 0),
                        "video": bool(p["video"]),
                        "zamanlama": zamanlama.ozet(p),
                        "hedef": hedef_ozet,
                        "sonraki": sonraki[0] if sonraki else None,
                        "durum": p["durum"],
                        "olusturan": p["olusturan"],
                        "yetkili": yetkili_mi(k, p["olusturan"]),
                    }
                )

        def yayin_satiri(d) -> dict:
            ulasan, toplam = teslim.get(d["id"], (0, 0))
            return {
                "id": d["id"],
                "an": d["an"],
                "bitis": d["bitis"],
                "baslik": d["baslik"],
                "metin": bicim.duz(d["metin"])[:120] if d["bicim"] else d["metin"][:120],
                "sure_dk": d["sure_sn"] // 60,
                "duran": d["kip"] == "duran",
                "listede": d["kip"] == "liste",
                "gorsel": gorsel_sayisi.get(d["id"], 0),
                "video": bool(d["video"]),
                "video_sonuc": video_sonuc.get(d["id"], ""),
                "kapatilabilir": bool(d["kapatilabilir"]),
                "hedef": d["hedef"],
                "teslim": {"ulasan": ulasan, "toplam": toplam},
                "durum": d["durum"],
                "gonderen": f"sistem (plan #{d['plan_id']})" if d["plan_id"] else d["olusturan"],
                "plan_id": d["plan_id"],
                "durdurabilir": d["durum"] == "gonderildi" and (d["bitis"] or 0) > simdi and yetkili_mi(k, sahipler[d["id"]]),
                "yeniden": d["durum"] in ("kacirildi", "durduruldu"),
            }

        return y.sayfa(
            istek,
            "duyurular.html",
            k,
            yayinda=[yayin_satiri(d) for d in yayindaki],
            planlar=plan_satirlari,
            gecmis=[yayin_satiri(d) for d in gecmis],
        )

    # ---- form ---------------------------------------------------------------------------
    @uygulama.get("/duyurular/yeni", response_class=HTMLResponse)
    async def yeni_duyuru(istek: Request):
        k = y.kullanici(istek)
        if not k:
            return y.yonlendir("/giris")
        form = bos_form()
        on_secim = None
        kopya, yayin_id = istek.query_params.get("kopya", ""), istek.query_params.get("yayin", "")
        with vt.islem() as b:
            kaynak = None  # kopyalanan plan ya da yayın; bulunamazsa ön seçime (?tahta=) bakılır
            if kopya.isdigit() and hedef.kimlik_mi(kopya):
                kaynak = b.execute("SELECT * FROM duyuru_plani WHERE id = ? AND durum != 'silindi'", (int(kopya),)).fetchone()
                if kaynak:
                    form = plandan_form(kaynak)
                    form["gorseller"] = gorsel.var_olanlar(b, gorsel.listesi(b, "plan", kaynak["id"]))
                    form["video"] = kaynak["video"] if video.bilgisi(b, kaynak["video"]) else ""
            elif yayin_id.isdigit() and hedef.kimlik_mi(yayin_id):
                kaynak = b.execute("SELECT * FROM duyuru WHERE id = ?", (int(yayin_id),)).fetchone()
                if kaynak:
                    form = yayindan_form(kaynak)
                    form["gorseller"] = gorsel.var_olanlar(b, gorsel.listesi(b, "duyuru", kaynak["id"]))
                    form["video"] = kaynak["video"] if video.bilgisi(b, kaynak["video"]) else ""
            if not kaynak:
                on_secim = _on_secim(b, istek.query_params)
                if on_secim is not None:
                    form.update(_hedef_formu({"tahtalar": on_secim["idler"]}))
        return form_sayfasi(istek, k, form, on_secim=on_secim)

    def _on_secim(b, sorgu) -> dict | None:
        """Tahtalar sayfasından gelen ön seçim (0.17.0): `?tahta=1&tahta=2` ya da `secimden=1`.

        Yalnız onaylı tahtalar kalır; geçerli tahta kalmasa da `kime` "secim" olur (boş hedef): form "Tüm tahtalar"a
        DÜŞMEZ, gönderilirse var olan doğrulama boş hedefi reddeder. Sorguda yalnız tahta kimliği vardır.
        {"idler": [...], "istenen": n, "atlanan": n, "sinavda": n} ya da ön seçim yoksa None. `sinavda`: seçilenlerden
        sınav penceresinde olanların sayısı (form bandında uyarı; satır içi duyuru formunun eski ek onayının yerine).
        """
        hamlar = sorgu.getlist("tahta")[:ON_SECIM_EN_COK]
        if not hamlar and "secimden" not in sorgu:
            return None
        adaylar = list(dict.fromkeys(int(d) for d in hamlar if str(d).isdigit() and hedef.kimlik_mi(d)))
        idler: list[int] = []
        if adaylar:
            isaret = ",".join("?" * len(adaylar))
            gecerli = {
                s["id"] for s in b.execute(f"SELECT id FROM tahta WHERE durum = 'onayli' AND id IN ({isaret})", adaylar)
            }
            idler = [d for d in adaylar if d in gecerli]
        sinavda = len(set(idler) & set(sinav.pencere_haritasi(b, vt.simdi()))) if idler else 0
        return {"idler": idler, "istenen": len(hamlar), "atlanan": len(set(hamlar)) - len(idler), "sinavda": sinavda}

    @uygulama.get("/duyurular/plan/{plan_id}", response_class=HTMLResponse)
    async def plan_sayfasi(istek: Request, plan_id: int):
        k = y.kullanici(istek)
        if not k:
            return y.yonlendir("/giris")
        with vt.islem() as b:
            plan = b.execute("SELECT * FROM duyuru_plani WHERE id = ? AND durum != 'silindi'", (plan_id,)).fetchone()
            gorseller = gorsel.var_olanlar(b, gorsel.listesi(b, "plan", plan_id))
            vid = plan["video"] if plan and video.bilgisi(b, plan["video"]) else ""
        if not plan:
            return y.yonlendir("/duyurular", "Plan bulunamadı.", hata=True)
        return form_sayfasi(istek, k, dict(plandan_form(plan), gorseller=gorseller, video=vid), plan=plan)

    def gorsel_notu(b, idler, gorseller) -> str:
        """Görseli gösteremeyen (yeteneği bildirmeyen) hedef tahtaların sayısı; hepsi gösterebiliyorsa boş."""
        if not gorseller or not idler:
            return ""
        isaret = ",".join("?" * len(idler))
        eski = sum(gorsel.YETENEK not in acil.yetenekler(t)
                   for t in b.execute(f"SELECT * FROM tahta WHERE id IN ({isaret})", list(idler)))  # fmt: skip
        return f" {eski} tahtanın ajanı eski: orada yalnız yazı görünür." if eski else ""

    def video_notu(b, idler, vid: str, hemen: bool, kip: str = "tam") -> str:
        """Videoyu oynatamayacak hedef tahtalar, sayıyla: eski ajan, oynatıcısı yok, (hemen gönderimde) kilitli."""
        if not vid or not idler:
            return ""
        isaret = ",".join("?" * len(idler))
        eski = oynaticisiz = kilitli = 0
        for t in b.execute(f"SELECT * FROM tahta WHERE id IN ({isaret})", list(idler)):
            durum = acil.durum_oku(t)
            if (video.LISTE_YETENEGI if kip == "liste" else video.YETENEK) not in acil.yetenekler(t):
                eski += 1
            elif durum.get("video_oynatici") == "":
                oynaticisiz += 1
            elif durum.get("kilitli"):
                kilitli += 1
        if kip == "liste":
            ek = f" {eski} tahtanın ajanı eski: orada video görünmez." if eski else ""
            return ek + (f" {oynaticisiz} tahtada video oynatıcı (VLC ya da mpv) yok." if oynaticisiz else "")
        ek = f" {eski} tahtanın ajanı eski: orada yalnız yazı görünür." if eski else ""
        if oynaticisiz:
            ek += f" {oynaticisiz} tahtada video oynatıcı (VLC ya da mpv) yok: orada varsa yazı görünür."
        if kilitli and hemen:
            ek += f" {kilitli} tahta kilitli: orada video oynatılmaz."
        return ek

    def formu_coz(form, simdi: int, gorseller=(), gorsel_hatasi: str = "", vid: str = "") -> tuple[dict, dict]:
        """(zamanlama sözlüğü, temiz hedef); hatada ValueError."""
        if gorsel_hatasi:
            hata = ValueError(gorsel_hatasi)
            hata.yer = "icerik"
            raise hata
        bilgi = zamanlama.form_coz(form, simdi, gorselli=bool(gorseller or vid))
        try:
            return bilgi, hedef.dogrula(hedef.formdan(form))
        except ValueError as hata:
            hata.yer = "kime"  # yalnız iletinin formda çizileceği bölüm (hata_yeri); doğrulama aynı
            raise

    @uygulama.post("/duyurular")
    async def duyuru_kaydet(istek: Request):
        k = y.kullanici(istek)
        if not k:
            return y.yonlendir("/giris")
        form = await formu_oku(istek)
        if form is None:
            return y.yonlendir("/duyurular/yeni", FORM_BUYUK, hata=True)
        simdi = vt.simdi()
        ip = y.istemci_ip(istek)
        gorseller, gorsel_hatasi = await gorselleri_al(form, simdi)
        vid, video_hatasi = videoyu_al(form, gorseller)
        try:
            bilgi, temiz = formu_coz(form, simdi, gorseller, gorsel_hatasi or video_hatasi, vid)
        except ValueError as hata:
            if str(hata) == guvenlik.TC_KIMLIK_ILETISI:
                with vt.islem() as b:
                    vt.kayit_dus(b, k["ad"], "Duyuru reddedildi", "T.C. kimlik numarasına benzeyen sayı", ip)
            return form_sayfasi(istek, k, gonderilen_form(form, gorseller, vid), hata=str(hata), durum_kodu=400,
                                hata_yeri=hata_yeri(hata))
        if bilgi["zaman"] == "hemen":
            with vt.islem() as b:
                if not hedef.coz(b, temiz):
                    hata = "Bu seçim şu an hiçbir tahtaya ulaşmıyor; duyuru gönderilmedi."
                    sonuc = None
                else:
                    hata = ""
                    sonuc = duyuru.duyuru_yayimla(
                        b,
                        baslik=bilgi["baslik"],
                        metin=bilgi["metin"],
                        sure_sn=bilgi["sure_sn"],
                        kapatilabilir=bool(bilgi["kapatilabilir"]),
                        hedef=temiz,
                        olusturan=k["ad"],
                        an=simdi,
                        simdi=simdi,
                        ip=ip,
                        kip=bilgi["kip"],
                        kalis_sn=bilgi["kalis_sn"],
                        bicim=True,
                        gorseller=gorseller,
                        gorsel_sn=bilgi["gorsel_sn"],
                        video=vid,
                    )
                    ek = gorsel_notu(b, sonuc[1], gorseller) + video_notu(b, sonuc[1], vid, True, bilgi["kip"])
            if not sonuc:
                return form_sayfasi(istek, k, gonderilen_form(form, gorseller, vid), hata=hata, durum_kodu=400, hata_yeri="kime")
            y.uyandir_hepsi(sonuc[1])
            return y.yonlendir("/duyurular", f"Duyuru {len(sonuc[1])} tahtaya gönderildi.{ek}")
        with vt.islem() as b:
            plan_id = b.execute(
                "INSERT INTO duyuru_plani (baslik, metin, sure_sn, kapatilabilir, hedef_json, tekrar, saat, baslangic, "
                "bitis, gunler, durum, gecerlilik, olusturan, olusturma, kip, kalis_sn, gorsel_sn, video, bicim) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'etkin', ?, ?, ?, ?, ?, ?, ?, 1)",
                (
                    bilgi["baslik"],
                    bilgi["metin"],
                    bilgi["sure_sn"],
                    bilgi["kapatilabilir"],
                    json.dumps(temiz, ensure_ascii=False),
                    bilgi["tekrar"],
                    bilgi["saat"],
                    bilgi["baslangic"],
                    bilgi["bitis"],
                    bilgi["gunler"],
                    simdi,
                    k["ad"],
                    simdi,
                    bilgi["kip"],
                    bilgi["kalis_sn"],
                    bilgi["gorsel_sn"],
                    vid,
                ),
            ).lastrowid
            gorsel.bagla(b, "plan", plan_id, gorseller)
            plan = b.execute("SELECT * FROM duyuru_plani WHERE id = ?", (plan_id,)).fetchone()
            hedefler = [t["id"] for t in hedef.coz(b, temiz)]
            ek = gorsel_notu(b, hedefler, gorseller) + video_notu(b, hedefler, vid, False, bilgi["kip"])
            ozet = hedef.ozet(b, temiz) + (f" · {len(gorseller)} görsel" if gorseller else "") + (" · video" if vid else "")
            vt.kayit_dus(b, k["ad"], "Duyuru planı oluşturuldu", f"#{plan_id} {zamanlama.ozet(plan)} · {ozet}", ip)
        return y.yonlendir("/duyurular", plan_iletisi(plan, simdi, len(hedefler)) + ek)

    def plan_iletisi(plan, simdi: int, sayi: int) -> str:
        sonraki = zamanlama.sonraki(plan, simdi, 1)
        ileti = "Plan kaydedildi."
        ileti += f" Sonraki gösterim: {zamanlama.an_yaz(sonraki[0])}." if sonraki else " Planın ileride gösterimi yok."
        if not sayi:
            ileti += " Bu seçim şu an hiçbir tahtaya ulaşmıyor."
        return ileti

    @uygulama.post("/duyurular/plan/{plan_id}")
    async def plan_islem(istek: Request, plan_id: int):
        k = y.kullanici(istek)
        if not k:
            return y.yonlendir("/giris")
        form = await formu_oku(istek)
        if form is None:
            return y.yonlendir(f"/duyurular/plan/{plan_id}", FORM_BUYUK, hata=True)
        eylem = str(form.get("eylem", ""))
        simdi = vt.simdi()
        ip = y.istemci_ip(istek)
        with vt.islem() as b:
            plan = b.execute("SELECT * FROM duyuru_plani WHERE id = ? AND durum != 'silindi'", (plan_id,)).fetchone()
            if not plan:
                return y.yonlendir("/duyurular", "Plan bulunamadı.", hata=True)
            if not yetkili_mi(k, plan["olusturan"]):
                vt.kayit_dus(b, k["ad"], "Yetkisiz işlem reddedildi", f"Duyuru planı #{plan_id}: {eylem}", ip)
                return y.yonlendir(
                    "/duyurular", YETKI_ILETISI.format(tur="plan", sahip=plan["olusturan"]), hata=True
                )
            if eylem == "duraklat":
                if plan["durum"] != "etkin":
                    return y.yonlendir("/duyurular", "Yalnız etkin plan duraklatılabilir.", hata=True)
                b.execute(
                    "UPDATE duyuru_plani SET durum = 'duraklatildi', guncelleyen = ?, guncelleme = ? WHERE id = ?",
                    (k["ad"], simdi, plan_id),
                )
                vt.kayit_dus(b, k["ad"], "Duyuru planı duraklatıldı", f"#{plan_id} {zamanlama.ozet(plan)}", ip)
                return y.yonlendir("/duyurular", "Plan duraklatıldı. Yayındaki gösterim varsa ayrıca durdurun.")
            if eylem == "surdur":
                if plan["durum"] != "duraklatildi":
                    return y.yonlendir("/duyurular", "Yalnız duraklatılmış plan sürdürülebilir.", hata=True)
                # Duraklatma süresince geçen anlar ne yayımlanır ne kaçırıldı sayılır.
                b.execute(
                    "UPDATE duyuru_plani SET durum = 'etkin', gecerlilik = ?, guncelleyen = ?, guncelleme = ? WHERE id = ?",
                    (simdi, k["ad"], simdi, plan_id),
                )
                vt.kayit_dus(b, k["ad"], "Duyuru planı sürdürüldü", f"#{plan_id} {zamanlama.ozet(plan)}", ip)
                return y.yonlendir("/duyurular", "Plan sürdürüldü.")
            if eylem == "sil":
                b.execute(
                    "UPDATE duyuru_plani SET durum = 'silindi', guncelleyen = ?, guncelleme = ? WHERE id = ?",
                    (k["ad"], simdi, plan_id),
                )
                vt.kayit_dus(b, k["ad"], "Duyuru planı silindi", f"#{plan_id} {zamanlama.ozet(plan)}", ip)
                return y.yonlendir("/duyurular", "Plan silindi. Yayındaki gösterim varsa ayrıca durdurun.")
            if eylem != "kaydet":
                return y.yonlendir("/duyurular", "Bilinmeyen işlem.", hata=True)
        gorseller, gorsel_hatasi = await gorselleri_al(form, simdi)
        vid, video_hatasi = videoyu_al(form, gorseller)
        try:
            bilgi, temiz = formu_coz(form, simdi, gorseller, gorsel_hatasi or video_hatasi, vid)
            if bilgi["zaman"] == "hemen":
                raise ValueError("Kayıtlı plan 'Hemen' olarak değiştirilemez; yeni duyuru oluşturun.")
        except ValueError as hata:
            if str(hata) == guvenlik.TC_KIMLIK_ILETISI:  # POST /duyurular ile aynı iz (numara yazılmaz)
                with vt.islem() as b:
                    vt.kayit_dus(b, k["ad"], "Duyuru reddedildi", f"Plan #{plan_id}: T.C. kimlik numarasına benzeyen sayı", ip)
            return form_sayfasi(istek, k, gonderilen_form(form, gorseller, vid), plan=plan, hata=str(hata), durum_kodu=400,
                                hata_yeri=hata_yeri(hata))
        with vt.islem() as b:
            b.execute(
                "UPDATE duyuru_plani SET baslik = ?, metin = ?, sure_sn = ?, kapatilabilir = ?, hedef_json = ?, tekrar = ?, "
                "saat = ?, baslangic = ?, bitis = ?, gunler = ?, gecerlilik = ?, guncelleyen = ?, guncelleme = ?, "
                "kip = ?, kalis_sn = ?, gorsel_sn = ?, video = ?, bicim = 1, durum = CASE durum WHEN 'bitti' THEN 'etkin' ELSE durum END WHERE id = ?",
                (
                    bilgi["baslik"],
                    bilgi["metin"],
                    bilgi["sure_sn"],
                    bilgi["kapatilabilir"],
                    json.dumps(temiz, ensure_ascii=False),
                    bilgi["tekrar"],
                    bilgi["saat"],
                    bilgi["baslangic"],
                    bilgi["bitis"],
                    bilgi["gunler"],
                    simdi,
                    k["ad"],
                    simdi,
                    bilgi["kip"],
                    bilgi["kalis_sn"],
                    bilgi["gorsel_sn"],
                    vid,
                    plan_id,
                ),
            )
            gorsel.bagla(b, "plan", plan_id, gorseller)
            guncel = b.execute("SELECT * FROM duyuru_plani WHERE id = ?", (plan_id,)).fetchone()
            hedefler = [t["id"] for t in hedef.coz(b, temiz)]
            ek = gorsel_notu(b, hedefler, gorseller) + video_notu(b, hedefler, vid, False, bilgi["kip"])
            vt.kayit_dus(
                b, k["ad"], "Duyuru planı düzenlendi", f"#{plan_id} {zamanlama.ozet(guncel)} · {hedef.ozet(b, temiz)}", ip
            )
        return y.yonlendir("/duyurular", plan_iletisi(guncel, simdi, len(hedefler)) + ek)

    # ---- yayınlar ------------------------------------------------------------------------
    @uygulama.post("/duyurular/yayin/{duyuru_id}/durdur")
    async def yayin_durdur(istek: Request, duyuru_id: int):
        k = y.kullanici(istek)
        if not k:
            return y.yonlendir("/giris")
        ip = y.istemci_ip(istek)
        with vt.islem() as b:
            yayin = b.execute("SELECT * FROM duyuru WHERE id = ?", (duyuru_id,)).fetchone()
            if not yayin:
                return y.yonlendir("/duyurular", "Duyuru bulunamadı.", hata=True)
            sahip = duyuru.sahip(b, yayin)
            if not yetkili_mi(k, sahip):
                vt.kayit_dus(b, k["ad"], "Yetkisiz işlem reddedildi", f"Duyuru #{duyuru_id} durdurma", ip)
                return y.yonlendir("/duyurular", YETKI_ILETISI.format(tur="duyuru", sahip=sahip), hata=True)
            try:
                idler = duyuru.yayin_durdur(b, duyuru_id, k["ad"])
            except ValueError as hata:
                return y.yonlendir("/duyurular", str(hata), hata=True)
        y.uyandir_hepsi(idler)
        return y.yonlendir("/duyurular", "Duyuru durduruldu.")

    @uygulama.post("/duyurular/yayin/{duyuru_id}/yeniden")
    async def yayin_yeniden(istek: Request, duyuru_id: int):
        k = y.kullanici(istek)
        if not k:
            return y.yonlendir("/giris")
        simdi = vt.simdi()
        with vt.islem() as b:
            yayin = b.execute("SELECT * FROM duyuru WHERE id = ?", (duyuru_id,)).fetchone()
            if not yayin or yayin["durum"] not in ("kacirildi", "durduruldu"):
                return y.yonlendir("/duyurular", "Yalnız kaçırılan ya da durdurulan duyuru yeniden gönderilir.", hata=True)
            try:
                temiz = hedef.dogrula(yayin["hedef_json"])
            except ValueError:
                return y.yonlendir("/duyurular", "Bu duyurunun hedefi okunamadı; yeni duyuru oluşturun.", hata=True)
            if not hedef.coz(b, temiz):
                return y.yonlendir("/duyurular", "Bu seçim şu an hiçbir tahtaya ulaşmıyor; duyuru gönderilmedi.", hata=True)
            _, idler = duyuru.duyuru_yayimla(
                b,
                baslik=yayin["baslik"],
                metin=yayin["metin"],
                sure_sn=yayin["sure_sn"],
                kapatilabilir=bool(yayin["kapatilabilir"]),
                hedef=temiz,
                olusturan=k["ad"],
                an=simdi,
                simdi=simdi,
                ip=y.istemci_ip(istek),
                kayit_ayrintisi=f"#{duyuru_id} yeniden gönderildi",
                kip=yayin["kip"],
                kalis_sn=yayin["kalis_sn"],
                bicim=bool(yayin["bicim"]),
                gorseller=gorsel.listesi(b, "duyuru", duyuru_id),
                gorsel_sn=yayin["gorsel_sn"],
                video=yayin["video"],
            )
        y.uyandir_hepsi(idler)
        return y.yonlendir("/duyurular", f"Duyuru yeniden gönderildi: {len(idler)} tahta.")

    # ---- biçim önizlemesi (0.25.0) -------------------------------------------------------
    @uygulama.post("/api/duyuru-bicim")
    async def duyuru_bicim(istek: Request):
        """Formdaki metnin blokları (önizleme; TEK çözücü `tahta_ajan.bicim`). Metin hiçbir yere yazılmaz."""
        if not y.kullanici(istek):
            return JSONResponse({"hata": "Oturum gerekli."}, status_code=401)
        form = await istek.form()
        metin_ = str(form.get("metin") or "")[: zamanlama.METIN_EN_UZUN]
        return JSONResponse({"bloklar": bicim.coz(metin_)}, headers={"Cache-Control": "no-store"})

    # ---- görseller (0.29.0, kural 45) ----------------------------------------------------
    @uygulama.post("/api/duyuru-gorsel")
    async def gorsel_yukle(istek: Request):
        """Formdaki tek görseli yükler (panel.js; küçültülmüş). Yanıt yalnız özet ve ölçü; işlem kaydına yazılmaz."""
        if not y.kullanici(istek):
            return JSONResponse({"hata": "Oturum gerekli."}, status_code=401)
        try:
            if int(istek.headers.get("content-length") or 0) > gorsel.BOYUT_EN_COK + 64 * 1024:
                return JSONResponse({"hata": gorsel.ILETI_BOYUT}, status_code=413)
            form = await istek.form(max_files=1, max_fields=1)
        except Exception:
            return JSONResponse({"hata": gorsel.ILETI_BOZUK}, status_code=400)
        dosya = form.get("gorsel_dosya")
        if not isinstance(dosya, UploadFile):
            return JSONResponse({"hata": gorsel.ILETI_BOZUK}, status_code=400)
        veri = await dosya.read(gorsel.BOYUT_EN_COK + 1)
        try:
            with vt.islem() as b:
                return JSONResponse(gorsel.ekle(b, veri, vt.simdi()))
        except ValueError as hata:
            return JSONResponse({"hata": str(hata)}, status_code=400)

    @uygulama.get("/duyurular/gorsel/{sha}")
    async def gorsel_goster(istek: Request, sha: str):
        """Formdaki küçük önizleme; oturum ister, dosya adı ya da başka bilgi taşımaz."""
        if not y.kullanici(istek):
            return Response(status_code=401)
        with vt.islem() as b:
            bulunan = gorsel.oku(b, sha)
        if not bulunan:
            return Response(status_code=404)
        return Response(bulunan[0], media_type=gorsel.TURLER[bulunan[1]],
                        headers={"Content-Security-Policy": "default-src 'none'; sandbox"})  # fmt: skip

    # ---- video (kural 46) -----------------------------------------------------------------
    @uygulama.post("/api/duyuru-video")
    async def video_yukle(istek: Request):
        """Videoyu istek gövdesinden parça parça diske yazar (belleğe alınmaz); dosya adı gönderilmez, işlem kaydına
        yazılmaz. Yanıt: özet, süre, boyut."""
        if not y.kullanici(istek):
            return JSONResponse({"hata": "Oturum gerekli."}, status_code=401)
        boyut = istek.headers.get("content-length", "")
        if not boyut.isdigit() or int(boyut) > video.BOYUT_EN_COK:
            return JSONResponse({"hata": video.ILETI_BOYUT}, status_code=413)
        with vt.islem() as b:
            if not video.yer_var_mi(b, int(boyut)):
                return JSONResponse({"hata": video.ILETI_YER}, status_code=507)
        dosya = video.gecici_ac()
        gecici = Path(dosya.name)
        try:
            with dosya:
                yazilan = 0
                async for parca in istek.stream():
                    yazilan += len(parca)
                    if yazilan > video.BOYUT_EN_COK:
                        return JSONResponse({"hata": video.ILETI_BOYUT}, status_code=413)
                    dosya.write(parca)
            bilgi = await run_in_threadpool(video.denetle_ve_ozetle, gecici)
            with vt.islem() as b:
                sonuc = video.ekle(b, gecici, bilgi, vt.simdi())
            return JSONResponse(dict(sonuc, sure=video.sure_yaz(sonuc["sure_sn"])))
        except ClientDisconnect:
            return Response(status_code=400)
        except ValueError as hata:
            return JSONResponse({"hata": str(hata)}, status_code=400)
        finally:
            dosya.close()
            if gecici.exists():
                os.unlink(gecici)

    @uygulama.get("/duyurular/video/{sha}")
    async def video_goster(istek: Request, sha: str):
        """Formdaki önizleme oynatıcısı; oturum ister."""
        if not y.kullanici(istek):
            return Response(status_code=401)
        with vt.islem() as b:
            if not video.bilgisi(b, sha):
                return Response(status_code=404)
        return FileResponse(video.yol(sha), media_type="video/mp4",
                            headers={"Content-Security-Policy": "default-src 'none'; sandbox"})  # fmt: skip

    # ---- hedef önizlemesi ---------------------------------------------------------------
    @uygulama.get("/api/hedef-onizleme")
    async def hedef_onizleme(istek: Request):
        if not y.kullanici(istek):
            return JSONResponse({"hata": "Oturum gerekli."}, status_code=401)
        ham = istek.query_params.get("hedef", "")
        if len(ham) > 20000:
            return JSONResponse({"hata": "Hedef çok uzun."}, status_code=400)
        try:
            temiz = hedef.dogrula(ham)
        except ValueError as hata:
            return JSONResponse({"hata": str(hata)}, status_code=400)
        with vt.islem() as b:
            tahtalar = hedef.coz(b, temiz)
            ozet = hedef.ozet(b, temiz)
            gorunum = [y.tahta_gorunumu(t) for t in tahtalar]
        return {
            "sayi": len(tahtalar),
            "ozet": ozet,
            "tahtalar": [{"id": t["id"], "ad": t["ad"], "derslik": t["derslik"], "cevrimici": t["cevrimici"]} for t in gorunum],
        }
