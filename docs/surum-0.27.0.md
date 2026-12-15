# 0.27.0 — Görevli ve izinli öğrenciler tahtada

15 Aralık 2026. GitHub'da v0.27.0 olarak yayımlandı (dosyalar indir.okulapp.org'da). Gerçek bir ETAP tahtasında denenmedi. 0.26.1'i (ekran
yardımcısının tanılama günlüğü) de içerir.

## Neden

Kullanıcı sordu: faaliyet için izin verilen öğrenciler sınıfın tahtasında görünüyor mu? Görünmüyordu (kural 35: mazeret
tahtaya gitmez). Kullanıcının isteği: "öğretmenlerin bu öğrencileri merak etmemesi için sınıfa bir duyuru olarak ders
başında düşse güzel olur." Kararları:

- öğrencinin hangi sürede faaliyette olduğu özel nitelikli kişisel veri değildir, yoklamada adlar zaten okunur;
- hangi mazeretle ayrılırsa ayrılsın tahtada yalnız **Görevli** ya da **İzinli** görünsün;
- ders başında köşe bildirimi + yoklama listesinde etiket;
- ayar olsun, varsayılanı kapalı.

## Ne değişti

- **Ayar:** Ayarlar › Ders yoklaması › "Görevli ve izinli öğrenciler" (`faaliyet_bildirimi`, varsayılan kapalı; ayrı
  form, nöbetçi `fb_formu`). Kaydedilince tahtalar uyandırılır; işlem kaydına yalnız "açık/kapalı" yazılır.
- **Ders başı bildirimi:** sunucu her `/ajan/bekle` yanıtında, `faaliyet` yeteneğini bildiren tahtaya
  `ayar.faaliyet`'i yollar: tahtanın şubelerinin o anki dersinin ilk 10 dakikasında, o ders saatini kapsayan mazeret
  kaydı olan öğrenciler (en çok 12, ders başına; en çok 4 ders). Tahtada sağ üst köşede 2 dk, Kapat düğmeli, odak
  çalmayan küçük pencere: "Bu derste sınıfta olmayanlar · 10/A · 3. ders · Görevli: … · İzinli: …".
- **Yoklama listesi:** `/ajan/yoklama/liste` yanıtına `faaliyet: [{id, tur}]` eklendi (sözleşme dosyası güncel).
  Öğrenci düğmesinde "GÖREVLİ" / "İZİNLİ" (mavi zemin); "yok" işaretlenirse "YOK" yazar.
- **Tür eşlemesi:** `gorevli` → Görevli; `izinli`, `raporlu`, `mazeretli` → İzinli. Rapor tahtada ayırt edilmez.

## Gizlilik

- Ayar kapalıyken iki yolda da mazeret tablosu okunmaz (test eder).
- Tahtaya giden: maskeli ad (yoklama listesinin biçimi), şube, ders no, "gorevli" | "izinli". Gitmeyen: mazeret türü,
  dayanak, tarih aralığı, kaydı giren, geçmiş gün, başka şube.
- Ajanda yalnız servis belleğinde; `durum.json`, günlük, tanılama yok. Sunucuya ulaşılamayan (90 sn) ya da kaydı
  geçersiz tahtada ekrana gitmez; 401/403'te bellekten silinir. Ajan çözücüsü 11 haneli sayı taşıyan etiketi atar.

## Uyumluluk

Ajan değişti (yetenek `faaliyet`); göç yok. Güncellenmeyen tahtaya alan gitmez, eski ajan `/liste` yanıtındaki yeni
alanı yok sayar. Ayarlar kartı güncellenmesi gereken tahta sayısını gösterir.

## Denendi / denenmedi

- Birim ve uç testleri (`tests/test_faaliyet.py`), bütün test takımı, ruff.
- Ekran ölçümüne `yk-liste-faaliyet` senaryosu eklendi; CI'da dört çözünürlükte sığdı (en küçük düğme 1024x768'de 156x76).
- Köşe bildirimi penceresi Xvfb'de ölçülmedi ve gerçek ETAP'ta denenmedi (saha denemesi §4.6, F1–F7).
- Varsayımlar: tasarım §17 soru 192–198.
