"""Tahtanın bugünkü programı: şube, ders ve saat; ayar açıksa dersin öğretmeninin adı.

Kilit ekranında öğretmen adı (kullanıcı isteği 04.12.2026; 17.11.2026 kararının "öğretmen adı tahtaya gitmez"
hükmünü yalnız bu yol için ve yalnız ayarla değiştirir). Ayarın TEK yeri bu modüldür:

- `kilit_ogretmen_adi` = `kapali` (VARSAYILAN) | `tam` ("Ayşe Yılmaz") | `kisa` ("A. Yılmaz"). Kapalıyken yanıtta
  öğretmenle ilgili hiçbir alan olmaz ve öğretmen tablosu hiç okunmaz.
- Ad YALNIZ `ogretmen` tablosundan gelir (`ogretmen_program.ogretmen_id` üzerinden, yalnız `aktif = 1`); rapordaki
  ham metinden ya da ders başlığından alınmaz. Eşleşmemiş (kimliği boş) ya da pasif öğretmenin adı gitmez.
- Tahtaya yalnız o tahtanın şubelerinin BUGÜNKÜ derslerindeki ad gider; öğretmenin bütün programı, kodu, PIN
  bilgisi gitmez. Alan yalnız `gun_programi_ogretmen` yeteneğini bildiren ajana eklenir.
- Aynı ders saatinde birden çok öğretmen (seçmeli gruplar): ayrık adlar sıralı, ", " ile; birleşik metin
  `OGRETMEN_EN_UZUN` karakteri aşarsa "N öğretmen". Öğretmenler ders saati başına KİMLİKLE tutulur: N ayrık kimlik
  sayısıdır. `kisa` kipte farklı öğretmenler aynı kısa etikete düşüyorsa ("A. Yapay") o ders saatinin adları tam
  biçimde yazılır; birebir adaş iki öğretmen tek ad olarak görünür (`ogretmenleri_yaz`).
- Program eksik gönderildiyse (EN_COK_SATIR'da kesildi ya da devresi belirsiz şubenin satırları atlandı) sözlükte
  `"eksik": true` olur (yalnız doğruyken; yoksa alan hiç yoktur): kilit ekranı eksik programda "Bugünün dersleri
  bitti." demez.
- İşlem kaydına yalnız ayar değişikliği yazılır (ad yazılmaz).
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from . import acil, metin, program, vt, yoklama

ISTANBUL = ZoneInfo("Europe/Istanbul")
EN_COK_SATIR = 24  # ajandaki gun_programi.SATIR_EN_COK ve ekran.KILIT_PROGRAM_SATIR_SINIRI ile aynı (test karşılaştırır)
DERS_ADI_EN_UZUN = 80  # ajandaki gun_programi.DERS_ADI_EN_UZUN ile aynı (test karşılaştırır)

YETENEK = "gun_programi"
OGRETMEN_YETENEGI = "gun_programi_ogretmen"  # ajandaki YETENEKLER ile aynı ad (test karşılaştırır)
AYAR_ANAHTARI = "kilit_ogretmen_adi"
VARSAYILAN = "kapali"
SECENEKLER = {
    "kapali": "Gösterme",
    "tam": "Ad ve soyad (Ayşe Yılmaz)",
    "kisa": "Adın baş harfi ve soyad (A. Yılmaz)",
}
ISLEM_ADI = "Kilit ekranında öğretmen adı ayarı kaydedildi"
OGRETMEN_EN_UZUN = 60  # ajandaki gun_programi.OGRETMEN_EN_UZUN ile aynı (test karşılaştırır)


def ayar_al(b) -> str:
    deger = vt.ayar_al(b, AYAR_ANAHTARI)
    return deger if isinstance(deger, str) and deger in SECENEKLER else VARSAYILAN


def ayar_coz(form) -> str | None:
    """Ayarlar › Kilit ve güvenlik › Kilit ekranında öğretmen adı (bolum=kilit_ogretmen_adi): tek radyo `ko_kip`.

    Radyo aynı zamanda formun nöbetçisidir: alan yoksa ya da değeri bilinmiyorsa None (hiçbir şey yazılmaz)."""
    deger = str(form.get("ko_kip") or "")
    return deger if deger in SECENEKLER else None


def ozet(kip: str) -> str:
    """İşlem kaydına ve Ayarlar özetine giren kısa ad (kişi adı taşımaz)."""
    return {"kapali": "kapalı", "tam": "ad ve soyad", "kisa": "baş harf ve soyad"}.get(kip, "kapalı")


def yetenekli(tahta) -> bool:
    """Tahtanın ajanı kilit ekranında öğretmen adını gösterebiliyor mu (0.24.0 ve sonrası)."""
    return OGRETMEN_YETENEGI in acil.yetenekler(tahta)


def tahta_kipi(b, tahta) -> str:
    """Bu tahtaya uygulanacak kip: ayar açık olsa da yeteneği bildirmeyen (eski) ajana `kapali`."""
    kip = ayar_al(b)
    return kip if kip != "kapali" and yetenekli(tahta) else "kapali"


def ogretmen_etiketi(ad, soyad, kip: str) -> str:
    """`tam`: "Ayşe Yılmaz" · `kisa`: "A. Yılmaz" (adın baş harfi Türkçe büyütülür: "İ. Çelik") · `kapali`: "".

    `kisa` kipte soyad boşsa (soyad isteğe bağlıdır; tam ad "Ad" alanına yazılmış olabilir): ad birden çok sözcükse
    son sözcük soyad sayılır ("Ayşe Yılmaz" + "" → "A. Yılmaz"; toplu yüklemenin kuralı), tek sözcükse ad olduğu gibi
    gider ("Yapay"; yalnız "Y." bilgi taşımaz). Ortak `yoklama.ogretmen_etiketi` (yoklama ve USB etiketi) değişmez.
    """
    ad = " ".join(str(ad or "").split())
    soyad = " ".join(str(soyad or "").split())
    if kip == "tam":
        return " ".join(p for p in (ad, soyad) if p)
    if kip == "kisa":
        if not soyad:
            sozcukler = ad.split()
            if len(sozcukler) < 2:
                return ad
            ad, soyad = " ".join(sozcukler[:-1]), sozcukler[-1]
        return yoklama.ogretmen_etiketi(ad, soyad)
    return ""


def ogretmenleri_birlestir(etiketler, sayi: int | None = None) -> str:
    """Aynı ders saatindeki ayrık adlar: Türkçe sıralı, ", " ile; `OGRETMEN_EN_UZUN`'u aşarsa "N öğretmen".

    `sayi`: o ders saatindeki ayrık öğretmen KİMLİĞİ sayısı (verilmezse ayrık etiket sayısı); taşmada yazılan N budur.
    """
    ayrik = sorted({e for e in etiketler if e}, key=metin.tr_sirala_anahtari)
    birlesik = ", ".join(ayrik)
    if len(birlesik) <= OGRETMEN_EN_UZUN:
        return birlesik
    return f"{sayi if sayi is not None else len(ayrik)} öğretmen"


def ogretmenleri_yaz(kisiler: dict, kip: str) -> str:
    """Bir ders saatinin öğretmenleri → tahtaya gidecek metin. `kisiler`: {öğretmen kimliği: (ad, soyad)}.

    Kimlikle sayılır: aynı öğretmenin iki satırı tek kişidir, "N öğretmen" sayısı ayrık kimlik sayısıdır. `kisa`
    kipte farklı öğretmenler aynı kısa etikete düşüyor VE tam biçim onları ayırıyorsa (tam biçimde ayrık ad sayısı
    kısadakinden çok) o ders saatinin adları TAM biçimde yazılır; sonra `OGRETMEN_EN_UZUN` kuralı uygulanır. Tam biçim
    ayırmıyorsa (birebir adaşlar; harf büyüklüğü sayılmaz) kısa biçim kalır: ayırmayan tam ad, ayarın istemediği bilgiyi açmaz. `tam` kipte
    birebir adaş iki öğretmen tek ad olarak yazılır, taşmada sayı yine kimlikten gelir. Etiketi boş çıkan kayıt (adı
    ve soyadı boş) sayılmaz.
    """

    def etiketler(bicim):
        return {kimlik: e for kimlik, (ad, soyad) in kisiler.items() if (e := ogretmen_etiketi(ad, soyad, bicim))}

    yazilan = etiketler(kip)
    if kip == "kisa" and len(set(yazilan.values())) < len(yazilan):
        tam = etiketler("tam")
        # Yalnız büyük/küçük harfi ya da Türkçe harf biçimi ayrılan iki kayıt ("Ali Yapay", "ali Yapay") birebir
        # adaştır: katlanmış tam ad kısadakinden çok ayrık değer vermiyorsa tam ad açılmaz.
        if len({metin.katla(e) for e in tam.values()}) > len({metin.katla(e) for e in yazilan.values()}):
            yazilan = tam
    return ogretmenleri_birlestir(yazilan.values(), len(yazilan))


def saat_sn(an: int) -> int:
    """Sunucunun Europe/Istanbul yerel saatinin gece yarısından beri saniyesi (0..86399)."""
    simdi = datetime.fromtimestamp(an, ISTANBUL)
    return simdi.hour * 3600 + simdi.minute * 60 + simdi.second


def ajan_gorunumu(b, tahta, an: int, ogretmen_kipi: str = "kapali") -> dict | None:
    """Öğretmen programı hiç aktarılmamışsa ya da tahtanın şubesi yoksa None: kilit ekranında kutu çıkmaz.

    Anahtar yine gönderilir (değeri null); ajan None görünce elindeki programı da kaldırır.

    `saat_sn` her zaman eklenir: tahtanın saati ya da saat dilimi yanlışsa ajan "şimdiki ders"i bununla düzeltir.
    `ogretmen_kipi` `tam`/`kisa` ise ders sözlüğüne "ogretmen" eklenir (yalnız adı bulunan derste); `kapali`da
    öğretmen tablosu okunmaz ve alan hiç olmaz. Sorgu sayısı tahta ve öğretmen sayısından bağımsızdır (tek JOIN).
    """
    if ogretmen_kipi not in ("tam", "kisa"):
        ogretmen_kipi = "kapali"
    subeler = {s for ham in str(tahta["subeler"] or "").split(",") if (s := metin.sube_duzelt(ham))}
    if not subeler or not b.execute("SELECT 1 FROM ogretmen_program LIMIT 1").fetchone():
        return None
    simdi = datetime.fromtimestamp(an, ISTANBUL)
    gun = simdi.date()
    bitis = datetime.combine(gun + timedelta(days=1), time.min, ISTANBUL)
    sonuc = {"tarih": gun.isoformat(), "dersler": [], "ileti": "", "gecerli_sn": int(bitis.timestamp()) - an,
             "saat_sn": saat_sn(an)}
    plan = program.gun_plani(b, gun)
    if plan.get("tatil"):
        sonuc["ileti"] = "Bugün tatil; ders programı yok."
        return sonuc
    if not plan.get("dersler") and program.ders_saatleri_oku(b):
        sonuc["ileti"] = "Bugün için ders saati tanımlı değil."
        return sonuc
    if ogretmen_kipi == "kapali":
        sorgu = "SELECT sube, ders_no, baslangic, bitis, ders_adi FROM ogretmen_program WHERE gun = ?"
    else:
        # Ad yalnız etkin öğretmen kaydından: kimliği boş (eşleşmemiş) ya da pasif öğretmende o_ad NULL kalır.
        # Kimlik yalnız ders saati içinde ayrık kişiyi saymak içindir; yanıta girmez.
        sorgu = ("SELECT p.sube, p.ders_no, p.baslangic, p.bitis, p.ders_adi, p.ogretmen_id, o.ad AS o_ad, "
                 "o.soyad AS o_soyad "
                 "FROM ogretmen_program p LEFT JOIN ogretmen o ON o.id = p.ogretmen_id AND o.aktif = 1 WHERE p.gun = ?")
    satirlar = [dict(s) for s in b.execute(sorgu, (plan["program_gunu"],)) if s["sube"] in subeler]
    saatler = {s: {d["ders_no"]: d for d in yoklama.program_ders_saatleri(b, gun, s, plan)} for s in subeler}
    belirsiz = set()
    if plan.get("dersler"):
        for sube in subeler:
            if saatler[sube]:
                continue
            kaynak = sorted((s for s in satirlar if s["sube"] == sube), key=lambda s: s["baslangic"])
            if not kaynak:
                continue
            ilk = kaynak[0]
            adaylar = {d[0] for d in plan["dersler"] if d[2] == ilk["ders_no"]
                       and abs(program.dk(f"{d[3]:%H:%M}") - program.dk(ilk["baslangic"])) <= 5}
            if len(adaylar) != 1:
                belirsiz.add(sube)
                continue
            devre = next(iter(adaylar))
            saatler[sube] = {d[2]: {"baslangic": f"{d[3]:%H:%M}", "bitis": f"{d[4]:%H:%M}"}
                            for d in plan["dersler"] if d[0] == devre}
    birlesik: dict[tuple, set[str]] = {}
    ogretmenler: dict[tuple, dict[int, tuple]] = {}  # ders saati → {öğretmen kimliği: (ad, soyad)}
    for satir in satirlar:
        sube = satir["sube"]
        if sube in belirsiz:
            continue
        ders_no = satir["ders_no"]
        saat = saatler[sube].get(ders_no)
        # Tanımlı bir çizelgede o ders yoksa eski rapor satırını gösterme.
        if saatler[sube] and saat is None:
            continue
        bas = saat["baslangic"] if saat else satir["baslangic"]
        bit = saat["bitis"] if saat else satir["bitis"]
        anahtar = (bas, bit, sube, ders_no)
        birlesik.setdefault(anahtar, set()).add(str(satir["ders_adi"])[:100])
        if ogretmen_kipi != "kapali" and satir.get("o_ad") is not None:
            ogretmenler.setdefault(anahtar, {})[satir["ogretmen_id"]] = (satir["o_ad"], satir["o_soyad"])
    for anahtar, adlar in sorted(birlesik.items()):
        bas, bit, sube, no = anahtar
        ders = {"sube": sube, "ders_no": no, "baslangic": bas, "bitis": bit, "ders_adi": " / ".join(sorted(adlar))[:DERS_ADI_EN_UZUN]}
        ogretmen = ogretmenleri_yaz(ogretmenler.get(anahtar, {}), ogretmen_kipi)
        if ogretmen:  # adı bulunmayan derste alan hiç olmaz
            ders["ogretmen"] = ogretmen
        sonuc["dersler"].append(ders)
    if not sonuc["dersler"]:
        sonuc["ileti"] = "Bugün için aktarılmış ders programı yok."
    # `eksik`: tahtaya inen liste günün tamamı değil (ekran "Bugünün dersleri bitti." demesin). Yalnız doğruyken eklenir.
    if belirsiz:  # bu şubelerin satırları yukarıda atlandı
        sonuc["ileti"] = "Şube devresi günün çizelgesiyle eşleştirilemedi; idare derslik programını kontrol etsin."
        sonuc["eksik"] = True
    if len(sonuc["dersler"]) > EN_COK_SATIR:
        sonuc["dersler"] = sonuc["dersler"][:EN_COK_SATIR]
        sonuc["ileti"] = f"Programın ilk {EN_COK_SATIR} dersi gösteriliyor."
        sonuc["eksik"] = True
    return sonuc
