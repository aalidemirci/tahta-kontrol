# 0.24.0 — Kilit ekranında şimdiki ve sıradaki ders, öğretmen adı, aSc'de "kendi dersliğinde de say"

4 Aralık 2026. GitHub'da v0.24.0 olarak yayımlandı (0.23.0'ı da içerir); okuldaki kurulu sunucu ve tahtalar
değiştirilmedi. Denemeler
uydurma veriyle yapıldı. Kilit ekranının yeni düzeni yayım sırasında ölçülmedi; 06.12.2026'da otomatik denetimde sanal ekranda ölçüldü ve
sığdı (aşağıda "Bilinen sınırlar");
gerçek bir ETAP tahtasında denenmedi.

## Neden

Kullanıcı 04.12.2026'da kilit ekranı için şunları istedi: ders programı, o an işlenen ders, sıradaki ders ve
dersin öğretmeni görünsün; ayrıca "sınıfın bütün programı derslikteymiş gibi ele alma seçeneği" olsun. Aynı
konuşmada kilit ekranında duran duyurular, biçimli metin, görsel ve video da konuşuldu; onlar bu sürümde YOK
(sonraki adımlar, ayrı onay ister). Kullanıcı ilk adım için "Kilit ekranı dersi" dedi.

Bu sürüm üç parçadır:

1. Kilit ekranında **ŞİMDİ / SIRADAKİ** ders özeti.
2. Kilit ekranında **dersin öğretmeni** (ayar; varsayılan kapalı). 17.11.2026 kararı ("öğretmen adı tahtaya
   gitmez") kullanıcının bu isteğiyle ve yalnız bu ayar açıkken değişti (kural 41).
3. aSc içe aktarmada **"Dersleri sınıfın kendi dersliğinde de say"** seçeneği (varsayılan kapalı).

## Ne değişti

### Kilit ekranı: şimdiki ve sıradaki ders

Öğretmen programı aktarılmış ve tahtanın şubesi tanımlıysa kilit ekranında bugünün ders listesi 0.13.0'dan beri
vardı. Artık saatin ve tarihin altında bir özet de var:

| Durum | Özet |
|---|---|
| Ders sürüyor | "ŞİMDİ · 3. ders · Matematik" + "10:40–11:20 · 12 dk kaldı" ve altında "SIRADAKİ · 4. ders · Fizik" + "11:30'da" |
| Teneffüs, ilk dersten önce | yalnız "SIRADAKİ · …" + başlangıç saati ("N dk sonra" sayacı yoktur) |
| Son ders sürüyor | yalnız "ŞİMDİ · …" |
| Dersler bitti | "Bugünün dersleri bitti." |
| Tahtanın tarihi sunucununkinden farklı | özet gösterilmez (liste eski kuralla durur) |
| Program eksik (sunucu 24 satırda kesti ya da devresi belirsiz şubeyi atladı) | "Bugünün dersleri bitti." yazılmaz; süren ders varsa ŞİMDİ kalır, elde sıradaki yoksa SIRADAKİ yazılmaz |

Program eksikse sunucu gün programına `eksik: true` ekler. Bayrak göndermeyen eski sunucuda ekran, 24 satıra ulaşan
listeyi eksik sayar; bu yüzden tam 24 satırlı günde (ör. 3 şube × 8 ders) de "bitti" yazılmaz (bilinçli sınır).

- Listede süren dersin satırı arka plan şeridiyle vurgulanır (kalın yazıyla değil: satır eni değişmesin).
- Tek şubeli tahtada şube adı liste başlığına taşındı ("Bugünün ders programı · 9/A"); çok şubeli tahtada özet
  başlığı şubeyi taşır, aynı anda süren öbür dersler "+N ders" diye yazılır.
- **Tahtanın saati yanlış olabilir.** Sunucu her yanıtta kendi saatini (İstanbul, gece yarısından beri saniye)
  gün programının içinde yollar; tahta farkı hesaplar ve "şimdiki ders"i sunucu saatine göre bulur. 90 saniyeden
  küçük fark yok sayılır; fark 30 saniyeden az değişirse eski değer kalır (özet titremesin). Ekrandaki büyük saat
  tahtanın kendi saatini göstermeyi sürdürür. Fark yalnız ajan belleğindedir.
- Özet dakikada bir (ve sayfa elle değişince) yeniden çizilir; her saniye değil.

### Kilit ekranında öğretmen adı (Ayarlar › Kilit ve güvenlik)

Yeni kart **"Kilit ekranında öğretmen adı"**: Kapalı (varsayılan) · Ad ve soyad ("Ayşe Yılmaz") · Baş harf ve
soyad ("A. Yılmaz"). Açıkken özetin ayrıntı satırında ve listede dersin öğretmeni de yazar.

- Ad yalnız **Öğretmenler listesindeki etkin öğretmenden** gelir (öğretmen programı aktarımında eşlenen kimlik).
  Eşlenmemiş ders ve pasif öğretmenin dersi adsız görünür. e-Okul raporundaki ham ad okunmaz.
- Tahtaya yalnız kendi şubelerinin **bugünkü** derslerindeki ad gider; öğretmenin bütün programı, kodu, PIN
  bilgisi gitmez. Ad tahtada diske yazılmaz, gece yarısında kalkar.
- Aynı ders saatinde birden çok öğretmen varsa (seçmeli gruplar) adlar Türkçe sırayla virgülle yazılır; 60
  karakteri aşarsa "3 öğretmen" gibi sayı yazılır. Sayı öğretmen sayısıdır (aynı öğretmenin iki satırı bir sayılır).
- "Baş harf ve soyad" seçiliyken aynı ders saatinde iki ayrı öğretmen aynı kısa ada düşerse ("A. Yapay": Ayşe ve
  Ali) o ders saatinin adları tam yazılır; yoksa üç öğretmen iki ad gibi görünürdü. Tam ad onları ayırmıyorsa
  (birebir adaşlar) kısa ad kalır.
- Soyad alanı boş öğretmende kısa biçim adın son sözcüğünü soyad sayar ("Ayşe Yılmaz" → "A. Yılmaz"); tek sözcüklü
  ad olduğu gibi yazılır. Yoklama ve USB etiketleri değişmedi.
- Ad **programa göre** gösterilir: o an sınıfta kimin olduğunu göstermez (nöbetçi ya da yerine giren öğretmen
  görünmez). Kart bunu söyler.
- Kapalıyken tahtalara öğretmenle ilgili **hiçbir** alan gönderilmez ve öğretmen tablosu bu yoldan okunmaz.
- Ad yalnız `gun_programi_ogretmen` yeteneğini bildiren ajana gider: **ajan güncellenmeden ad görünmez.** Kart,
  güncellenmesi gereken tahta sayısını gösterir.
- Ayar değişince tahtalar uyandırılır; ad bir sonraki yanıtta (en çok ~25 sn) iner ya da kalkar. İşlem kaydına
  yalnız seçilen biçim yazılır; kişi adı yazılmaz.
- **Sunucuya ulaşamayan tahtada ad kalkar.** Tahta 90 sn sunucuya ulaşamazsa (çevrimdışı) ya da kayıtlı değilse
  kilit ekranında adlar gizlenir; ders ve saat kalır. Sunucu tahtayı tanımıyorsa (kaldırılmış tahta) adlar bellekten
  de silinir. Böylece ağı kesik tahtada, ayar kapatıldığında ya da öğretmen pasifleştirildiğinde ad gece yarısına
  kadar kalmaz. Bedeli: sunucu 90 sn'den uzun kesilirse adlar bağlantı dönene kadar görünmez.
- Ayarlar giriş sayfasındaki "Kilit ve güvenlik" özeti, kilit kodu tanımsızken de "kilit ekranında öğretmen adı"
  yazar. Kartta "Tahta herkese açık ekrandır: ad sınıfta ve koridordan görülebilir." uyarısı katlanmadan durur.

### aSc içe aktarma: "Dersleri sınıfın kendi dersliğinde de say"

aSc'de bir ders başka bir dersliğe (laboratuvar, spor salonu) yazılmışsa o ders yalnız o dersliğin tahtasına
yazılıyordu; sınıfın kendi dersliğindeki tahta o saatte "derssiz" sayılıyordu (program kilidi kilitleyebiliyor,
yoklama o şubeyi önermiyordu). Eşleme adımındaki yeni kutu işaretlenirse ders, kartın dersliğine **ek olarak**
derse giren her sınıfın kendi dersliğindeki tahtaya da yazılır.

- "Kendi derslik" aSc'de sınıfa atanmış **tek** dersliktir (`class@classroomids`); dersliği olmayan ya da birden
  çok dersliği olan sınıf için davranış değişmez.
- Ek satır yalnız o sınıfın şubesini taşır. O saatte kendi dersliğinde gerçekten başka bir sınıfın dersi varsa
  **o kalır**, ezilmez; önizleme bunu ayrı sayar.
- Önizleme sayıyı gösterir: "N ders saati sınıfın kendi dersliğinde de sayıldı · M ders saatinde o derslikte
  başka bir sınıfın dersi var (o yazılı kaldı) · B ders saatinde birleşik dersin ilk şubesi yazılı (değişmedi) · K ders
  saati yazılamadı (kendi dersliği bir tahtaya eşlenmedi)". Sayılar tekil ders saatidir (aynı saatin bölünmüş grupları
  bir sayılır).
- **Birleşik ders:** 9/A ile 9/B'nin ortak dersi (ya da seçmeli havuz) 9/B'nin kendi dersliğinde yapılıyorsa o
  tahtada eskisi gibi ilk şube (9/A) yazılı kalır; seçenek bunu değiştirmez ("dolu saat ezilmez"). Önizleme bunu
  "başka bir sınıfın dersi" diye değil, ayrı cümleyle sayar.
- Seçim onayda hatırlanır; kutuyu kaldırıp onaylamak ya da "Hatırlanan eşleşmeleri unut" hatırlananı siler. Unut,
  hatırlanan seçimle birlikte bu aktarımda işaretlenmiş kutuyu da kaldırır (öbür eşleme seçimleri durur).
- Kapalıyken çıktı önceki sürümle birebir aynıdır (eski kodla karşılaştırılarak doğrulandı). Yalnız aSc
  kaynağında vardır. aSc'den yeni bir öznitelik okunmaz; öğretmen ve ders adı yine okunmaz (kural 30).

**Yan etkileri** (seçenek `tahta_ders`'e satır eklediği için; kutunun açıklaması program kilidini, boş ders
uyarısını, yoklama ön seçimini ve günlük yoklamadaki "alınmadı" sayısını söyler, öbürleri yalnız burada yazılıdır):

- Program kilidi: sınıf laboratuvardayken kendi tahtası "dersli" sayılır, "dersi olmayan saatte kilitle" kuralı
  o tahtayı kilitlemez.
- Boş ders uyarısı: sınıf laboratuvardayken kendi tahtası kapalı, kilitli ya da oturumsuzsa o saat için de
  uyarı üretilir. Laboratuvar dersi çok olan okulda uyarı sayısı artar.
- Yoklama önerisi: sınıfın kendi tahtası laboratuvar saatinde de o şubeyi önerir.
- Günlük yoklama: laboratuvarın tahtası eşlenmemişse ya da birleşik derste ilk olmayan sınıfta o saat önceden
  şubenin programında yoktu; seçenek açılınca var olur ve yoklama alınmazsa "alınmadı" sayılır. Olağan durumda
  (laboratuvarın tahtası var) sayı değişmez.
- **Sınıf başkanı anahtarı** (0.21.0, kural 37): başkanın "yalnız o şubenin tahtası" kısıtı tahtanın şube
  bilgisine ya da derslik programına bakar. Şube bilgisi dolu olan kendi derslik tahtasında başkan laboratuvar
  saatinde zaten yoklama yazabiliyordu; seçenek açıkken şube bilgisi boş olan kendi derslik tahtasında da
  yazabilir. Başka şubenin tahtası açılmaz; kural metni ve kodu değişmedi (soru 172).
- Açılışta kilit ve sınav eşleşme önerisi o saati dersli sayar.
- Kilit ekranındaki gün programı bu seçenekten ETKİLENMEZ (o, tahtanın şubelerine ve öğretmen programına bakar).

## Ajan ve güncelleme

**Ajan değişti** (yeni ekran, yetenek `gun_programi_ogretmen`). Güncellemek isteğe bağlıdır:

- Güncellenmeyen tahtada kilit ekranı 0.23.0'daki gibi kalır (liste var, ŞİMDİ/SIRADAKİ özeti ve öğretmen adı
  yok).
- aSc seçeneği yalnız sunucudadır; ajan güncellemesi gerektirmez.

Veritabanına göç eklenmedi (ayar `ayar` tablosunda, seçenek `program_eslesme`'de `tur='secenek'` satırı).

## Bilinen sınırlar

- **Kilit ekranının yeni düzeni yayım sırasında ölçülmedi** (geliştirme bilgisayarında Docker açılmadı). 06.12.2026'da
  GitHub'daki otomatik denetime ekran ölçümü eklendi (Ubuntu, Xvfb + openbox, sistem GTK3): 1024x768, 1366x768,
  1920x1080 ve 3840x2160'ta 11 yeni senaryonun hepsi sığdı, dakika değişince hiçbir şey oynamadı. Pay az: en dar
  durum (program kilidi gerekçesi + USB satırı + ileti) 1366x768'de 767/768 px. Uzun ders ve öğretmen adları sağdaki
  listede "…" ile kısalır, soldaki özette tam görünür (bilerek). Gerçek ETAP'ın yazı tipi ve pencere yöneticisiyle
  bakılmadı: dağıtmadan önce tek tahtada bakılmalıdır (`docs/saha-denemesi.md` §4.2).
- Öğretmen adı programdaki öğretmendir; değişiklik (nöbet, yerine giren) yansımaz.
- Saat düzeltmesi yalnız "şimdiki ders" hesabındadır; program kilidi ve sınav zaten sunucu süreleriyle çalışır.
- aSc seçeneği gerçek aSc dosyasıyla denenmedi (yalnız uydurma XML); okuldaki gerçek etkisi (N) görülmedi.
- Ayarlar kartı ve aSc kutusu tarayıcıda görsel olarak denenmedi (yalnız HTML çıktısı testlerle okundu).

## Varsayılan kararlar

Kullanıcı ayrıca yanıtlamadı; `docs/tasarim.md` §17 soru 154–176. Başlıcaları:

- öğretmen adı bir AYARDIR ve varsayılanı kapalıdır; biçim "ad ve soyad" ya da "baş harf ve soyad";
- özet sol sütunda, saatin altındadır; teneffüste "N dk sonra" sayacı yoktur;
- süren ders arka plan şeridiyle vurgulanır;
- "sınıfın bütün programı derslikteymiş gibi" = aSc'de başka dersliğe yazılan ders sınıfın kendi dersliğinde
  **de** sayılır (yerine değil, ek olarak);
- kendi derslikte başka sınıfın gerçek dersi varsa o kalır;
- laboratuvar saatinde kendi tahtası için de boş ders uyarısı üretilmesi (soru 171) ve başkan anahtarının oda
  kısıtının şube bilgisi boş tahtada da tutması (soru 172) kabul sayıldı.

## Denendi

- Birim testleri: sunucu görünümü (kapalıyken hiçbir alan yok ve öğretmen tablosu okunmuyor; eski ajana ad
  gitmiyor; pasif ve eşleşmemiş öğretmen; yalnız tahtanın şubesi ve bugün; sorgu sayısı sabit), Ayarlar kartı
  (eksik form, başka bölümün formu, idareci), ajan çözücüsü (60 karakter, 11 haneli sayı), saat farkı (gün
  sarması, ölü bölge, oynama payı), servis belleği ve disk, ders özeti durumları, aSc seçeneği (kapalıyken aynı
  çıktı, çok sınıflı ders, dolu saat ezilmez, hatırlama, unutma, nöbetçi alan, yalnız aSc, idareci).
- Sunucu → ajan → ekran zincir testi (`tests/test_gun_programi_zincir.py`): gerçek sunucu çıktısı JSON'dan geçirilip
  ajanın çözücüsüne, servisin görünümüne ve ekranın hesabına verilir (üç kip, çok öğretmen, çevrimdışı, saat farkı,
  tatil, 4 şube × 8 ders). Satır, ders adı, ileti, şube ve öğretmen sınırları üç yerde adlandırılmış sabittir ve
  testle eşlenir.
- Bağımsız çok ajanlı inceleme (beş mercek: gizlilik, ajan doğruluğu, sunucu ve ayar, aSc seçeneği, sözleşme ve
  test). 14 bulgu doğrulandı, hepsi düşük önemli; hepsi düzeltildi ve teste bağlandı: kesilen programda yanlış
  "Bugünün dersleri bitti.", ulaşılamayan ya da kaldırılan tahtada adların gece yarısına kadar kalması, 60 karaktere
  kesilen metinde 11 haneli sayı denetiminin atlatılması, kodsuz özet, katlı KVKK cümlesi, kısa kipte boş soyad ve
  aynı kısa ada düşen öğretmenler, "N öğretmen" sayısının etiket sayması, ölçüm betiğinde akşam saatinde yanlış
  alarm, aSc önizlemesinde şişen sayılar ve birleşik dersin "başka sınıfın dersi" sayılması, eksik ipucu ve "unut"un
  bu oturumdaki seçimi bırakması. Düzeltmeler ayrıca bağımsız ajanlarla doğrulandı.
- Bütün test takımı: 2138 geçti, 11 atlandı (04.12.2026); `ruff check` temiz.
