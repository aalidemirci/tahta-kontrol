"""Duyuru yayını ve planları: tek yayın yolu, plan zamanlayıcısı, yayın durdurma.

Her duyuru gösterimi (panodan hemen, plandan, "yeniden gönder") `duyuru_yayimla` ile
çıkar. İşlevler veritabanı işlemi içinde çağrılır ve uyandırılacak tahta kimliklerini
döndürür; uyandırmayı çağıran işlem bittikten sonra yapar.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from tahta_ajan import bicim as bicim_mod

from . import acil, gorsel, vt, zamanlama
from . import hedef as hedef_mod
from . import video as video_mod
from .komut import komut_ekle

KACIRMA_GERIYE_GUN = 7
YAYIN_DURUMU = {
    "gonderildi": "Gönderildi",
    "durduruldu": "Durduruldu",
    "kacirildi": "Kaçırıldı — sunucu kapalıydı",
    "hedefsiz": "Hedefsiz",
}
PLAN_DURUMU = {"etkin": "Etkin", "duraklatildi": "Duraklatıldı", "bitti": "Bitti", "silindi": "Silindi"}
# 0.25.0 (kural 42): yetenekler ve tahtadaki sınırlar (ajanla eşlenir; test eder).
BICIM_YETENEGI = "duyuru_bicim"
DURAN_YETENEGI = "duran_duyuru"
DURAN_EN_COK = 3  # bir tahtaya aynı anda giden en çok duran duyuru (en yenisi önde)
KIP_ADI = {"tam": "Tam ekran", "duran": "Kilit ekranında kalır", "liste": "Yüzer düğmede"}
KALICI_KIPLER = ("duran", "liste")  # süresi `kalis_sn` olan, durum tabanlı kipler
UZUN_KESINTI = "Sunucu 7 günden uzun kapalı kaldı; daha eski zamanlanmış duyurular raporlanmadı."


def duyuru_yayimla(
    b,
    *,
    baslik: str,
    metin: str,
    sure_sn: int,
    kapatilabilir: bool,
    hedef: dict,
    olusturan: str,
    an: int,
    plan_id: int | None = None,
    simdi: int | None = None,
    ip: str = "",
    kayit_ayrintisi: str = "",
    komut_metni: str | None = None,
    sinav_id: int | None = None,
    kip: str = "tam",
    kalis_sn: int = 0,
    bicim: bool = False,
    gorseller=(),
    gorsel_sn: int = gorsel.DONUS_VARSAYILAN,
    video: str = "",
) -> tuple[int | None, list[int]]:
    """Yayın satırını yazar, hedefi çözer, her tahtaya 'duyuru' komutu ekler.

    komut_metni: tahtaya giden metin `duyuru.metin`'den farklıysa (A4 şube sınav duyurusu:
    tabloya yalnız özet yazılır, maskeli liste yalnız komut verisindedir). sinav_id: A4.

    Döndürür: (duyuru_id, tahta_idleri). Planlı yayın aynı an için ikinci kez yazılmaz
    (benzersiz dizin); o durumda (None, []) döner. Komut çevrimdışı tahtalara da yazılır:
    süre içinde açılan tahta kalan süreyle alır.

    0.25.0 (kural 42): kip="duran" yayın `an + kalis_sn`'ye kadar kilit ekranında durur (`duran_gorunumu`; hedef
    tahtalar `duyuru_tahta`'ya yazılır); tam ekran komutu yalnız `an + sure_sn`'ye kadar geçerlidir (kilitli tahta onu
    göstermez). bicim=True metnin işaret taşıdığını söyler; `duyuru_bicim` bildirmeyen ajana işaretsiz metin gider.
    Sınav duyurusu (komut_metni) biçimli DEĞİLDİR: maskeli adlardaki yıldızlar işaret sayılmasın.

    0.29.0 (kural 45): gorseller görsel özetleridir (sırayla). Silinmiş görsel atlanır, duyuru yazısıyla çıkar. Komuta
    yalnız özet listesi ve dönüş süresi, yalnız `duyuru_gorsel` bildiren ajana girer; görselli yayında hedef tahtalar
    tam ekranda da `duyuru_tahta`'ya yazılır (`gorsel.tahta_gorebilir`).

    Kural 46: video tek özettir ve yalnız tam ekran yayındadır. `sure_sn` videonun BAŞLAYABİLECEĞİ süredir; başlayan
    video sonuna dek oynadığı için yayının bitişi video süresi kadar uzar (panelden durdurulabilsin).

    Kural 47 (0.30.0): kip="liste" yalnız videoludur. Video `an + kalis_sn`'ye kadar tahtanın yüzer düğme menüsünde durur
    (`video.liste_gorunumu`, durum); öğretmen başlatır. Komut yalnız ulaştığını bildirmek içindir ve yalnız
    `video_liste` bildiren ajana gider.
    """
    simdi = vt.simdi() if simdi is None else int(simdi)
    if kip == "liste" and not (video and video_mod.bilgisi(b, video)):
        raise ValueError(video_mod.ILETI_LISTE)
    listede = kip == "liste"
    duran = kip == "duran"
    bicim = bool(bicim) and komut_metni is None
    tam_bitis = int(an) + int(sure_sn)
    bitis = int(an) + int(kalis_sn) if duran or listede else tam_bitis
    if bitis <= simdi:
        raise ValueError("Yayının süresi geçmiş.")
    vid = video_mod.bilgisi(b, video) if video and not duran else None
    if vid and not listede:
        bitis += vid["sure_sn"] + video_mod.YAYIN_PAYI_SN
    tahtalar = hedef_mod.coz(b, hedef)
    ozet = hedef_mod.ozet(b, hedef)
    gorseller = gorsel.var_olanlar(b, gorseller)[: gorsel.EN_COK]
    imlec = b.execute(
        f"INSERT {'OR IGNORE ' if plan_id else ''}INTO duyuru "
        "(baslik, metin, sure_sn, kapatilabilir, hedef, olusturan, olusturma, plan_id, an, bitis, durum, "
        "hedef_json, tahta_sayisi, sinav_id, kip, kalis_sn, bicim, gorsel_sn, video) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            baslik,
            metin,
            int(sure_sn),
            int(bool(kapatilabilir)),
            ozet,
            olusturan,
            simdi,
            plan_id,
            int(an),
            bitis,
            "gonderildi" if tahtalar else "hedefsiz",
            json.dumps(hedef, ensure_ascii=False),
            len(tahtalar),
            sinav_id,
            kip if kip in KALICI_KIPLER else "tam",
            int(kalis_sn) if duran or listede else 0,
            int(bicim),
            int(gorsel_sn),
            vid["sha256"] if vid else "",
        ),
    )
    if imlec.rowcount == 0:
        return None, []
    duyuru_id = imlec.lastrowid
    if gorseller:
        gorsel.bagla(b, "duyuru", duyuru_id, gorseller)
    veri = {
        "duyuru_id": duyuru_id,
        "baslik": baslik,
        "metin": metin if komut_metni is None else komut_metni,
        "sure_sn": int(sure_sn),
        "kapatilabilir": bool(kapatilabilir),
        "bitis_sunucu": tam_bitis,
    }
    duz_metin = bicim_mod.duz(metin) if bicim else None
    for t in tahtalar:
        if duran or gorseller or vid:
            b.execute("INSERT OR IGNORE INTO duyuru_tahta (duyuru_id, tahta_id) VALUES (?, ?)", (duyuru_id, t["id"]))
        if listede:
            if video_mod.LISTE_YETENEGI in acil.yetenekler(t):
                komut_ekle(b, t["id"], "duyuru", {"duyuru_id": duyuru_id, "liste": True}, olusturan,
                           omur=bitis - simdi, duyuru_id=duyuru_id, simdi=simdi)  # fmt: skip
            continue
        if tam_bitis <= simdi:
            continue  # duran yayının tam ekran süresi geçti (geç işlenen plan): yalnız kilit ekranında durur
        yetenek = acil.yetenekler(t)
        tahta_veri = dict(veri)
        if bicim and BICIM_YETENEGI in yetenek:
            tahta_veri["bicim"] = True
        elif bicim:
            tahta_veri["metin"] = duz_metin
        if duran and DURAN_YETENEGI in yetenek:
            tahta_veri["duran"] = True
        if gorseller and gorsel.YETENEK in yetenek:
            tahta_veri.update(gorseller=gorseller, gorsel_sn=int(gorsel_sn))
        if vid and video_mod.YETENEK in yetenek:
            tahta_veri["video"] = vid
        komut_ekle(b, t["id"], "duyuru", tahta_veri, olusturan, omur=tam_bitis - simdi, duyuru_id=duyuru_id, simdi=simdi)
    islem = "Zamanlanmış duyuru" if plan_id else "Duyuru"
    ayrinti = f"{len(tahtalar)} tahta: {ozet}" if tahtalar else f"Hedefsiz (şu an hiçbir tahtaya ulaşmıyor): {ozet}"
    if gorseller:
        ayrinti = f"{len(gorseller)} görsel · {ayrinti}"
    if vid:
        ayrinti = f"video ({video_mod.sure_yaz(vid['sure_sn'])}) · {ayrinti}"
    if listede:
        ayrinti = f"yüzer düğmede {zamanlama.an_yaz(bitis)}'e dek · {ayrinti}"
    if duran:
        ayrinti = f"kilit ekranında {zamanlama.an_yaz(bitis)}'e dek · {ayrinti}"
    if kayit_ayrintisi:
        ayrinti = f"{kayit_ayrintisi} · {ayrinti}"
    vt.kayit_dus(b, olusturan, islem, ayrinti, ip)
    return duyuru_id, [t["id"] for t in tahtalar]


def kacirildi_yaz(b, plan, an: int, simdi: int) -> None:
    imlec = b.execute(
        "INSERT OR IGNORE INTO duyuru (baslik, metin, sure_sn, kapatilabilir, hedef, olusturan, olusturma, "
        "plan_id, an, bitis, durum, hedef_json, tahta_sayisi, kip, kalis_sn, bicim, gorsel_sn, video) "
        "VALUES (?, ?, ?, ?, ?, 'sistem', ?, ?, ?, ?, 'kacirildi', ?, 0, ?, ?, ?, ?, ?)",
        (
            plan["baslik"],
            plan["metin"],
            plan["sure_sn"],
            plan["kapatilabilir"],
            hedef_mod.ozet(b, _hedef(plan)),
            simdi,
            plan["id"],
            an,
            an + _kalis(plan),
            plan["hedef_json"],
            # "Yeniden gönder" planın aynısını yayımlasın.
            plan["kip"],
            plan["kalis_sn"],
            plan["bicim"],
            plan["gorsel_sn"],
            plan["video"],
        ),
    )
    if imlec.rowcount:
        gorsel.bagla(b, "duyuru", imlec.lastrowid, gorsel.listesi(b, "plan", plan["id"]))
        vt.kayit_dus(
            b,
            "sistem",
            "Zamanlanmış duyuru kaçırıldı",
            f"{plan['baslik'] or plan['metin'][:60]} · {zamanlama.an_yaz(an)} · sunucu o saatte çalışmıyordu",
        )


def _kalis(plan) -> int:
    """Planın bir gösteriminin süresi: duran duyuruda ve listedeki videoda kalış, değilse tam ekran süresi."""
    return plan["kalis_sn"] if plan["kip"] in KALICI_KIPLER else plan["sure_sn"]


def _hedef(plan) -> dict:
    try:
        return hedef_mod.dogrula(plan["hedef_json"])
    except ValueError:
        return {"tahtalar": []}


def planlari_isle(b, simdi_yerel: datetime) -> tuple[int, set[int]]:
    """Plan zamanlayıcısının bir turu (tek veritabanı işlemi içinde çağrılır).

    Son 7 günün henüz işlenmemiş anları: süresi içindeyse kalan süreyle yayımlanır,
    geçmişse "kaçırıldı" yazılır. gecerlilik'ten önceki anlar hiç işlenmez. Kalan
    gösterimi olmayan plan "bitti" olur. Döndürür: (yayın sayısı, uyandırılacak tahtalar).
    """
    simdi = int(simdi_yerel.timestamp())
    son_tur = vt.ayar_al(b, "duyuru_son_tur")
    if isinstance(son_tur, int) and simdi - son_tur > KACIRMA_GERIYE_GUN * 86400:
        vt.kayit_dus(b, "sistem", "Zamanlanmış duyurular: uzun kesinti", UZUN_KESINTI)
    alt_sinir = simdi_yerel - timedelta(days=KACIRMA_GERIYE_GUN)
    yayin, uyandir = 0, set()
    for plan in b.execute("SELECT * FROM duyuru_plani WHERE durum = 'etkin' ORDER BY id").fetchall():
        hedef = _hedef(plan)
        for an in zamanlama.anlar(plan, alt_sinir, simdi_yerel):
            if an < plan["gecerlilik"]:
                continue
            if b.execute("SELECT 1 FROM duyuru WHERE plan_id = ? AND an = ?", (plan["id"], an)).fetchone():
                continue
            if simdi < an + _kalis(plan):
                duyuru_id, idler = duyuru_yayimla(
                    b,
                    baslik=plan["baslik"],
                    metin=plan["metin"],
                    sure_sn=plan["sure_sn"],
                    kapatilabilir=bool(plan["kapatilabilir"]),
                    hedef=hedef,
                    olusturan="sistem",
                    an=an,
                    plan_id=plan["id"],
                    simdi=simdi,
                    kayit_ayrintisi=f"plan #{plan['id']} ({plan['olusturan']})",
                    kip=plan["kip"],
                    kalis_sn=plan["kalis_sn"],
                    bicim=bool(plan["bicim"]),
                    gorseller=gorsel.listesi(b, "plan", plan["id"]),
                    gorsel_sn=plan["gorsel_sn"],
                    video=plan["video"],
                )
                if duyuru_id:
                    yayin += 1
                    uyandir.update(idler)
            else:
                kacirildi_yaz(b, plan, an, simdi)
        if not zamanlama.sonraki(plan, simdi, 1):
            b.execute("UPDATE duyuru_plani SET durum = 'bitti' WHERE id = ?", (plan["id"],))
    vt.ayar_yaz(b, "duyuru_son_tur", simdi)
    return yayin, uyandir


def sahip(b, yayin) -> str:
    """Yayını durdurma yetkisi için sahibi: plandan doğduysa planı oluşturan."""
    if yayin["plan_id"]:
        plan = b.execute("SELECT olusturan FROM duyuru_plani WHERE id = ?", (yayin["plan_id"],)).fetchone()
        if plan:
            return plan["olusturan"]
    return yayin["olusturan"]


def yayin_durdur(b, duyuru_id: int, kullanici_ad: str, simdi: int | None = None) -> list[int]:
    """Yayındaki gösterimi durdurur; uyandırılacak tahtaları döndürür.

    Bekleyen komutlar iptal edilir (sonradan açılan tahta almaz); tahtaya ulaşmış olanlara
    kimlikli `duyuru_kaldir` gider (ekrandaki başka duyuruya dokunulmaz).
    """
    simdi = vt.simdi() if simdi is None else simdi
    yayin = b.execute("SELECT * FROM duyuru WHERE id = ?", (duyuru_id,)).fetchone()
    if not yayin or yayin["durum"] != "gonderildi" or (yayin["bitis"] or 0) <= simdi:
        raise ValueError("Bu duyuru şu an yayında değil.")
    b.execute("UPDATE duyuru SET durum = 'durduruldu', durduran = ? WHERE id = ?", (kullanici_ad, duyuru_id))
    b.execute(
        "UPDATE komut SET durum = 'iptal', tamamlanma = ?, sonuc = 'Yayın durduruldu.' "
        "WHERE duyuru_id = ? AND durum = 'bekliyor'",
        (simdi, duyuru_id),
    )
    ulasan = [
        s["tahta_id"]
        for s in b.execute(
            "SELECT DISTINCT tahta_id FROM komut WHERE duyuru_id = ? AND tur = 'duyuru' AND durum IN ('gonderildi', 'tamam')",
            (duyuru_id,),
        )
    ]
    for tahta_id in ulasan:
        komut_ekle(b, tahta_id, "duyuru_kaldir", {"duyuru_id": duyuru_id}, kullanici_ad)
    uyandir = set(ulasan)
    if yayin["kip"] in KALICI_KIPLER:
        # Kilit ekranındaki ve yüzer düğmedeki liste durumdur: hedef tahtalar uyandırılınca listeden düşer (komut gerekmez).
        uyandir.update(s["tahta_id"] for s in b.execute("SELECT tahta_id FROM duyuru_tahta WHERE duyuru_id = ?", (duyuru_id,)))
    vt.kayit_dus(
        b, kullanici_ad, "Duyuru durduruldu", f"#{duyuru_id} {yayin['baslik'] or yayin['metin'][:60]} · {len(uyandir)} tahtadan kaldırılıyor"
    )
    return sorted(uyandir)


def duran_gorunumu(b, tahta_id: int, simdi: int, gorselli: bool = False) -> list[dict]:
    """`ayar.duran_duyurular` (0.25.0, kural 42): o tahtanın şu an yayında olan duran duyuruları, en yenisi önde,
    en çok DURAN_EN_COK. Durum tabanlıdır: durdurulan ya da süresi dolan yayın sonraki yanıtta listeden düşer.
    gorselli (0.29.0): ajan `duyuru_gorsel` bildirdiyse görselli öğe özet listesini ve dönüş süresini de taşır."""
    sonuc = []
    for s in b.execute(
        "SELECT d.id, d.baslik, d.metin, d.bicim, d.bitis, d.gorsel_sn FROM duyuru d "
        "JOIN duyuru_tahta dt ON dt.duyuru_id = d.id "
        "WHERE dt.tahta_id = ? AND d.kip = 'duran' AND d.durum = 'gonderildi' AND d.an <= ? AND d.bitis > ? "
        "ORDER BY d.an DESC, d.id DESC LIMIT ?",
        (tahta_id, simdi, simdi, DURAN_EN_COK),
    ).fetchall():
        oge = {"id": s["id"], "baslik": s["baslik"][: zamanlama.DURAN_BASLIK_EN_UZUN],
               "metin": s["metin"] if s["bicim"] else bicim_mod.kacir(s["metin"]),
               "kalan_sn": s["bitis"] - simdi}  # fmt: skip
        gorseller = gorsel.listesi(b, "duyuru", s["id"]) if gorselli else []
        if gorseller:
            oge.update(gorseller=gorseller, gorsel_sn=s["gorsel_sn"])
        sonuc.append(oge)
    return sonuc


def teslimler(b, duyuru_idler) -> dict[int, tuple[int, int]]:
    """Yayın → (tahtaya ulaşan komut sayısı, toplam komut sayısı)."""
    idler = [int(i) for i in duyuru_idler]
    if not idler:
        return {}
    isaret = ",".join("?" * len(idler))
    return {
        s["duyuru_id"]: (s["ulasan"] or 0, s["toplam"])
        for s in b.execute(
            "SELECT duyuru_id, COUNT(*) AS toplam, SUM(durum IN ('gonderildi', 'tamam')) AS ulasan FROM komut "
            f"WHERE tur = 'duyuru' AND duyuru_id IN ({isaret}) GROUP BY duyuru_id",
            idler,
        )
    }
