# 0.28.1 — Kilit ekranı takılması ve dayanıklılık düzeltmeleri

22 Aralık 2026. GitHub'da v0.28.1 olarak yayımlandı (dosyalar indir.okulapp.org'da). Gerçek bir ETAP tahtasında denenmedi.

## Neden

Kullanıcı bir aylık saha kullanımından sonra projenin baştan sona taranmasını istedi. Tarama aşağıdaki beş sorunu
buldu; kullanıcı düzeltilmelerini onayladı ("Evet, düzelt").

## Ne değişti

- **Kilit ekranı (tahta):** beş hatalı koddan sonraki 60 sn'lik bekleme bitince ekrana haber gitmiyor, "Kilidi aç"
  düğmesi geri gelmiyordu; doğru kodu bilen de giremiyordu. Artık bekleme ekranda geri sayar, bitince düğme döner.
  Bekleme tahtanın saatine bağlı değildir.
- **Yüzer düğme (tahta):** bitişi kaybolan bir dokunuştan sonra düğmeye bastıkça 10 sn'lik düzelme süresi (0.26.1)
  baştan başlıyordu. Artık 1,5 sn'dir sessiz kalan eski dokunuşun yerini yeni basış alır. 11.12.2026'daki donmanın
  nedeninin bu olduğu kanıtlanmadı.
- **Yazılamayan disk (tahta):** `durum.json` yazılamazsa (disk dolu ya da salt okunur) servis düşmüyor; kilit
  bellekte açılıp kapanıyor, ekran yenileniyor, yazma dakikada bir yeniden deneniyor. Sunucu turundaki
  beklenmeyen hata döngüyü durdurmaz.
- **Panelden gir (sunucu):** form açıkken ders saatinin yoklaması değiştiyse kayıt yapılmaz; ileti gösterilir ve form
  güncel durumla açılır. Sayfadaki "birleştirilir" ifadeleri düzeltildi (yoklamalar birleştirilmez, son kayıt
  geçerlidir; kural 34).
- **Aşırı uzun tahta durumu (iki taraf):** sunucu uzun durumu ortadan kesip bozuk kayıt saklıyordu; Bugün, Tahtalar ve
  otomatik kapatma düşebiliyordu. Artık uzun alanlar bütünüyle atılır, bozuk kayıt boş sayılır. Ajan ekran
  yardımcısından yalnız bilinen, kısa alanları alır.
- **Test:** `test_ajan_durum_ozeti_yalniz_yoklama_acik_bilgisini_tasir` rastgele düşüyordu (15.12.2026 CI); düzeltildi.

## Bilinen sınır

Tahtada açılmış yoklama listesi beklerken idare aynı ders saatinde düzeltme yaparsa, öğretmenin kaydı yine düzeltmenin
üstüne geçer (kural 34, "en son işlem geçerlidir"; pencere tahtadaki yoklama oturumu kadardır). Bu sürümde
değiştirilmedi: tahtada kaydı reddetmek öğretmenin işaretlerini kaybettirir, karar kullanıcınındır.

## Uyumluluk

Ajan değişti; göç yok, yeni yetenek yok. Kilit ekranı, yüzer düğme ve disk düzeltmeleri için tahtalarda ajan
güncellenmelidir. Eski ajan yeni sunucuyla çalışmayı sürdürür.

## Denendi / denenmedi

- `tests/test_ajan_dayaniklilik.py`, `tests/test_uzun_durum.py`, `tests/test_yuzer_gtk.py`, `tests/test_yoklama_defter.py`;
  yeni testlerin eski kodda düştüğü görüldü. Bütün test takımı, ruff.
- Gerçek ETAP'ta, gerçek dokunmatikte ve gerçekten dolu diskte denenmedi (saha denemesi §4.8, H1–H4).
