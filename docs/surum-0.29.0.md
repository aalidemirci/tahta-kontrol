# 0.29.0 — Duyuruya görsel ve video ekleme

26 Aralık 2026. GitHub'da yayımlandı. Aynı gün bir ETAP tahtasında denendi: video ve görsel sorunsuz çalıştı.

## Neden

Tahtalara afiş, resim olarak kaydedilmiş sunum ve okula dosya olarak gelen videolar gönderilebilsin istendi. Tasarım ve
gerekçeler: `docs/tasarim.md` §6.4 (görsel, kural 45) ve §6.5 (video, kural 46).

## Ne değişti: görseller

- **Duyuru formu:** "Ne yazılsın?" bölümünde en çok 10 PNG/JPEG eklenir, sıralanır, çıkarılır. Büyük görsel tarayıcıda
  1920x1080'e küçültülür. Görsel varsa başlık zorunlu, metin isteğe bağlıdır. Her görselin ekranda kalma süresi 5, 10, 20
  ya da 30 saniyedir. Plan, kopya, düzenleme ve yeniden gönderme görselleri taşır.
- **Kilitli tahta** ("Kilit ekranında kalsın"): görsel sağdaki kartta durur; saat, ders ve düğmeler yerinde kalır.
  Dokununca tam ekran büyür; yeniden dokununca ya da 60 saniye sonra karta döner. Kilit açılmaz.
- **Açık tahta** ("Tam ekran"): yazı sayfası ve görseller sırayla döner; Önceki, Sonraki ve izin verilmişse Kapat vardır.
- **Gizlilik:** fotoğraftaki konum ve cihaz bilgisi ile dosya adı saklanmaz. İşlem kaydına yalnız görsel sayısı yazılır.
  Tahta yalnız kendisine gönderilmiş, süren duyurunun görselini alabilir; duyuru bitince ya da durdurulunca siler.
- **Temizlik:** kullanılmayan görsel sunucudan son yayından 30 gün sonra, hiç kullanılmayan bir gün sonra silinir.

## Ne değişti: video

- **Duyuru formu:** duyuruya bir MP4 (H.264) eklenir: en çok 200 MB, 20 dakika, 1920x1080. Yükleme ilerlemesi ve önizleme
  vardır. Görselle birlikte kullanılmaz; başlık zorunludur.
- **Yalnız kilidi açık tahtada oynar.** Kilitli tahta atlanır; oynarken tahta kilitlenirse video durur.
- Tahta videoyu okul ağından önceden indirir (planlı gösterimde bir gün öncesinden); kesilen indirme kaldığı yerden
  sürer. "Süre" videonun başlayabileceği süredir; başlayan video sonuna kadar, sesiyle oynar.
- Video tahtada kurulu VLC ya da mpv ile, programın kendi tam ekran penceresinin içinde oynar. "Kapat" düğmesi altta durur.
  Acil yayın, sınav, kapatma uyarısı videoyu keser.
- **Panelde sonuç:** kaç tahtada oynatıldığı, yarıda kaldığı, kilitli olduğu ya da oynatılamadığı yazar. Gönderirken eski
  ajanlı, kilitli ve oynatıcısı olmayan tahta sayısı söylenir. Oynatılamayan tahtada duyurunun yazısı (varsa) görünür.
- **Gizlilik:** videodaki konum, cihaz ve başlık bilgisi silinir, dosya adı saklanmaz. Tahta yalnız kendisine gönderilen
  videoyu alabilir ve iş bitince siler. YouTube bağlantısı ve indirme yoktur; internet gerekmez.

## Düzeltme

- **Kaçırılan plan:** kaçırılan bir plan "Yeniden gönder" ile yollanınca "kilit ekranında kalsın" ve biçim ayarı kayboluyor,
  duyuru tam ekran düz yazı çıkıyordu (0.25.0'dan beri). Artık planın aynısı gider.

## Bilinen sınırlar

- Program görselin içindekini tanıyamaz; tanınabilir öğrenci fotoğrafı yüklememek yükleyenin sorumluluğundadır.
- JavaScript kapalıyken yüklenen telefon fotoğrafı yan görünebilir (yön bilgisi de atılır) ve 1 MB'ı aşamaz.
- Görseller ve videolar şifreli yedeğe girmez; geri yüklemeden sonra duyurunun yalnız yazısı kalır.
- Program video dönüştürmez; H.264 olmayan (ör. telefonun HEVC kaydı) ya da 4K dosya açıklayıcı iletiyle reddedilir.
- Video sesini tahtanın o anki ses düzeyi belirler; program sesi açmaz ya da kısmaz.
- Video eklemek için tarayıcıda JavaScript açık olmalıdır.
- 200 MB'lık videonun 24 tahtaya inmesi 100 Mbit/s ağda yaklaşık 7 dakika sürer (hesap; ölçülmedi). Büyük videoyu
  planlayarak gönderin ya da süreyi uzun seçin.

## Uyumluluk

Ajan değişti (yetenekler `duyuru_gorsel`, `duyuru_video`), göç var (`gorsel`, `duyuru_gorsel`, `plan_gorsel`, `video`; iki
tabloya `gorsel_sn` ve `video`).
Güncellenmemiş tahtada yalnız yazı görünür; panel kaç tahtanın böyle olduğunu söyler.

## Denendi / denenmedi

- `tests/test_duyuru_gorsel.py`, `tests/test_duyuru_video.py`; bütün test takımı ve ruff.
- Ekran ölçümü (Debian 12 kabı, Xvfb + openbox): 71 senaryo, dört çözünürlük, hepsi sığdı; `kilit-gorsel*` ve
  `duyuru-gorsel*` yatay, dikey, çok geniş ve küçük görselle, büyütme dahil.
- Deneme sunucusunda gerçek ajan servisiyle HTTPS üzerinden indirme ve silme; başsız Edge ile form (JS açık ve kapalı,
  1366 ve 390 px). Hepsi uydurma veriyle.
- Video, Debian 12 kabında gerçek ajan servisi, ekran yardımcısı ve VLC ile uçtan uca: oynatma, Kapat, oynarken
  kilitleme, kilitliyken gönderme, tatbikat, ekran yardımcısının ölmesi, oynatıcısız tahta, yarım indirmenin sürmesi;
  bir kez de mpv ile. Kapta ses aygıtı ve ekran kartı yoktu: **ses ve akıcılık denenmedi**.
- Gerçek ETAP'ta, gerçek dokunmatikte ve 24 tahtayla aynı anda denenmedi (saha denemesi §4.9, I1–I8 ve V1–V9). ETAP'taki
  oynatıcının bu yöntemle çalıştığı doğrulanmadı: videoyu önce tek tahtada deneyin (V1).
