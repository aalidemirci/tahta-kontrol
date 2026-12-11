# 0.26.0 — Kilit ekranının yeni düzeni ve sayaçlar

10 Aralık 2026. Yerel geliştirme; GitHub'da yayımlanmadı. **0.25.0 ile birlikte yayımlanır** (kullanıcı kararı: 0.25.0'ın
kilit ekranı düzeni tek başına çıkmaz). Okuldaki kurulu sunucu ve tahtalar değiştirilmedi. Gerçek bir ETAP tahtasında
denenmedi; kilit ekranının yeni düzeni bu sürüm yazılırken ölçülmedi (Docker kapalıydı), ölçüm GitHub'daki otomatik
denetime (`kilit-*`, `sayac-*` senaryoları) bırakıldı.

## Neden

Kullanıcı 10.12.2026'da iki şey istedi: "kilit ekranı arayüzü içime sinmiyor; göze hoş gelen ve daha işlevsel olsun" ve
"TYT, AYT, LGS gibi sınavlar için geri sayım; süresi ayarlanabilir geri sayım da olsun" (asıl kastettiği deneme sınavı
sayacıydı). Kullanıcının kararları:

| Soru | Karar |
|---|---|
| Tuş takımı | Her zaman görünmez; "Kilidi aç"a dokununca açılır |
| Sayaç türleri | Üçü de: sınava kalan gün, özel tarihe kalan gün, tahtada süre sayacı; her biri kapatılabilir |
| Kapsam | Hedef seçilerek (duyurudaki hedef) |
| Deneme sayacını kim başlatır | Hem panelden (seçili tahtalarda aynı anda) hem tahtada öğretmen |
| Görünüm | Tam ekran büyük sayaç |
| Sürüm | 0.26.0; 0.25.0 ile birlikte yayımlanır |

## Ne değişti

### Tahta: kilit ekranı (tasarım §6.3)

- Solda saat ve tarih, ders kartı (ŞİMDİ, kalan süre, ilerleme çubuğu; SIRADAKİ), en çok üç gün sayacı kartı ve
  program kilidinin nedeni.
- Sağda sabit ölçülü büyük kart: duran duyuru (0.25.0) varsa duyuru, yoksa bugünün ders programı, o da yoksa
  "Bu tahta kilitli".
- Altta çubuk: durum metni ve düğmeler (Yoklama al, USB anahtarla aç, Kilidi aç; sunucuya ulaşılamıyorken kodsuz
  Kilidi aç).
- Tuş takımı sayfanın üstünde açılan bir kattır: Kilit kodu, 12 tuş, Vazgeç; perdeye dokununca ya da 30 sn dokunulmazsa
  kapanır. Açılınca alttaki hiçbir şey yer değiştirmez.
- Program satırlarının üstünde fareyle beliren ipucu kutusu (0.13.0'dan beri) kaldırıldı (kullanıcı isteği 11.12.2026).
- 0.25.0'ın 440x720 duyuru sütunu kalktı; duyuru sağ kartın içindedir (1920x1080'de yazı alanı 904x544). Yazı boyu
  sınıfları yeni alana göre: ≤ 260 karakter 30 px / 9 satır, ≤ 460 26 px / 11 satır, üstü 22 px / 13 satır.

### Sayaçlar (tasarım §6.2, kural 43)

- **Panel:** Duyurular › **Sayaçlar** (`/sayaclar`, yeni sekme). Yeni sayaç formu: tür (gün sayacı · deneme sınavı),
  ad (TYT, AYT, YDT, LGS, MSÜ ya da en çok 40 karakter serbest; T.C. kimlik numarasına benzeyen sayı reddedilir),
  gün sayacında tarih (bugünden en çok üç yıl sonrası), denemede süre (1–300 dk) ve başlangıç (hemen ya da saat; geçmiş
  saat yarına kayar), hedef (duyurudaki "Kime" bölümü, `_hedef.html` makrosu). Gün sayaçlarında Gizle/Göster ve Sil,
  denemelerde Bitir. En altta yalnız yöneticinin değiştirdiği ayar: gün sayaçları ve panel denemeleri açık/kapalı.
- **Sunucu:** göç (`GOCLER`'e tek öğe): `sayac`, `sayac_tahta`. `/ajan/bekle` yanıtında yalnız `sayac` yetenekli ajana
  `ayar.sayaclar` (`{liste: [{id, ad, gun}], gecerli_sn}`; en yakın önde, en çok 3; gün sunucu tarihinden) ve
  `ayar.deneme` (`{id, ad, kalan_sn, toplam_sn, bitis_saati}` ya da null). İkisi de durumdur. Saatli denemenin başladığı
  an zamanlayıcı hedef tahtaları bir kez uyandırır. İşlem kaydına sayaç kimliği, adı ve tahta sayısı yazılır.
- **Tahta:** tam ekran sayaç sayfası: ad, büyük kalan süre, ilerleme çubuğu, bitiş saati; son 10 dakikada vurgu rengi;
  bitince "Süre doldu" 2 dk. Öncelik: acil > kapatma uyarıları > yoklama > sayaç (sınav kipi yokken) > duyuru > sınav
  > kilit. Sayaç kilidi değiştirmez. Panel denemesinde "Gizle" kilit kodu ister (yalnız o tahtada; sunucuya
  ulaşılamıyorken kodsuz). Yüzer düğmede yeni işlem **Süre sayacı** (10, 20, 30, 40, 60, 90 dk; yalnız kilit açıkken;
  "Kapat" kod istemez). Bütün sayaç durumu yalnız servis belleğindedir.
- **Ayar:** Tahtadaki yüzer düğme işlemlerine "Süre sayacı" eklendi (varsayılan açık).

## Uyumluluk

- Ajan DEĞİŞTİ (yetenek `sayac`; kilit ekranı yeniden yazıldı). Göç VAR (`sayac`, `sayac_tahta`).
- Eski ajana sayaç alanı gitmez; eski ajan yüzer düğmede bilmediği "sayac" işlemini göstermez.
- 0.25.0'ın uçları, alanları ve duran duyuru davranışı aynı.

## Denendi / denenmedi

- Testlerle (sunucu `tests/test_sayac.py`, ajan ve ekranın saf işlevleri `tests/test_sayac_ajan.py`, kaynak yerleşim
  sözleşmeleri) ve deneme sunucusunda tarayıcıyla (Sayaçlar sayfası, koşullu alanlar, hata çizimi; uydurma veri) denendi.
- Kilit ekranı ve sayaç sayfası 11.12.2026'da CI'ın `ekran` işinde (Xvfb, 1024x768 · 1366x768 · 1920x1080 · 3840x2160)
  ölçüldü. İlk ölçümün bulguları düzeltildi: sol sütun 34 px taşıyordu (karakter enli etiketler pikselle sabitlendi),
  en dolu ekran 1080 px'i 6 px aşıyordu (gün kartı 150 → 128 px), tuş takımı açılmıyordu (`set_no_show_all` taşıyan
  perdede `show_all()` etkisiz), kod girilince tuş takımı kartı genişliyordu (kod alanı sabit en). Üçüncü ölçümde
  bütün `kilit-*` ve `sayac-*` senaryoları dört çözünürlükte sığdı. Ölçüm ETAP'ın yazı tipini ve pencere yöneticisini
  bilmez.
- Gerçek ETAP'ta denenmedi (saha denemesi §4.4, S1–S10).
- Ayrıntılar VARSAYILDI (tasarım §17 soru 185–191).
