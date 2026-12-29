# 0.31.0 — Öğretmen telefonundaki kodla kilidi açar ve yoklama alır

28 Aralık 2026. GitHub'da **ön sürüm** olarak yayımlandı.

## Neden

Ortak kilit kodu öğrenciler arasında kolayca yayılıyor, PIN de omuz üstünden görülebiliyor. Öğretmenin zaten yanında
olan telefonla, internet ve okul ağı gerekmeden kilit açabilmesi istendi.

## Ne değişti

- **Telefon kodu (varsayılan kapalı):** Ayarlar › Kilit ve güvenlik › Telefon kodu. Google Authenticator, Microsoft
  Authenticator gibi bir doğrulama uygulaması 30 saniyede bir değişen 6 haneli kod gösterir.
- **Tanımlama:** Öğretmenler ve PIN sayfasında yönetici "Tanımla" der, öğretmen karekodu okutur ve telefonda çıkan kod
  yazılır. Doğru kod girilmeden telefon tanımlanmaz. Telefon değişince "Değiştir", kaybolunca "Kaldır…".
- **Kilit ekranı:** "Telefon koduyla aç" düğmesi; öğretmen kodu (3 hane) ve telefondaki kod (6 hane). Ayrıca PIN sorulmaz.
- **Yoklama:** ekran aynıdır; telefonu tanımlı öğretmen PIN yerine telefondaki kodu yazar. Kilidi telefonla açan
  öğretmen 5 dakika içinde aynı tahtada "Yoklama al" derse yeniden kod girmez (bir kez).
- **PIN:** telefonu tanımlı öğretmenin PIN'i geçmez; telefon kaldırılınca ya da özellik kapatılınca yeniden geçer. Telefonu
  olmayan öğretmen PIN'iyle devam eder. PIN hiçbir zaman kilit açmaz.
- Her kod bir kez geçer. Yanlış kod öğretmeni kalıcı kilitlemez: bütün tahtalarda toplam 10 yanlış denemede o öğretmenin
  telefon girişi 10 dakika bekler, sonra kendiliğinden açılır.
- **USB anahtar telefonun yedeğidir:** "Öğretmen anahtarında PIN sorulsun" açıksa anahtar takılıyken öğretmenin kendi PIN'i
  geçer (telefonu tanımlı olsa da). Yanlış telefon kodları USB anahtarı bekletmez.
- **PIN'de küçük düzeltme:** doğru PIN girilince hata sayacı sıfırlanır; günlere yayılan yazım hataları birikmez.
- **Düzeltme:** Duyurular'daki "Şu an yayında" tablosu ve Bugün, günlerce duran duyurunun bitişini tarihiyle yazar.

## Bilinen sınırlar

- Ortak kilit kodu, USB anahtar ve sunucuya ulaşılamayınca kodsuz açma aynen durur. Kodun yayılması sorun oluyorsa ortak
  kod ayrıca değiştirilir.
- Ortak kilit kodu tamamen KALDIRILIRSA açılışta kilit, otomatik giriş ve yüzer düğmedeki "Kilitle" çalışmaz (telefon kodu
  onun yerini tutmaz). Kaldırmak yerine yalnız idarenin bildiği yeni bir kod belirleyin.
- Öğretmen kodunu bilen biri telefon girişini 10 dakika bekletebilir; öğretmen o sürede USB anahtar ya da ortak kodla açar.
- Kod sunucuda doğrulanır: sunucuya ulaşılamıyorsa, sınav ekranında ve acil yayında telefon kodu çalışmaz.
- Sunucu bilgisayarının ya da telefonun saati 30 saniyeden çok kayarsa kod geçmez. Tanımlarken fark görülürse sayfa söyler.
- Telefonun gizli anahtarı, kodu hesaplamak gerektiği için sunucuda özetlenmeden durur; veritabanına erişen kişi kod
  üretebilir. Yedekler zaten şifrelidir.
- Doğrulama uygulaması hesapları kendi bulutuna yedekleyebilir; bu öğretmenin telefon ayarıdır. Karekodda okul ve
  öğretmen adı yoktur (yalnız "Tahta Kontrol" ve öğretmen kodu).
- Telefonunu unutan öğretmen USB anahtar ya da ortak kilit kodu kullanır; yoklamayı idare panelden girer.

## Bağımsız inceleme (28.12.2026)

Kod başka bir yapay zekâ aracına (Antigravity) inceletildi; dokuz bulgunun hepsi kodda doğrulandı ve giderildi (dokuzuncusu
belge notu). Yukarıdakilere ek: USB anahtar takılıyken yoklama anahtar sahibinin adına açılır; telefon değişince eski telefonun
geçiş hakkı düşer; önceki kilide ait geç yanıt yeni kilidi açmaz; bekleme bitmeden kod sayfası kapanmaz (USB PIN sayfasında da);
doğrulanmayan tanımın gizli anahtarı 10 dakikada bellekten silinir.

## Deneme durumu

Testlerle ve deneme sunucusunda tarayıcıyla (uydurma veri) denendi; karekod bağımsız bir çözücüyle okundu. Gerçek
telefonla ve ETAP tahtasında denenmedi. Kilit ekranı ve kod sayfası Debian 12 kabında (Xvfb) dört çözünürlükte ölçüldü;
bütün senaryolar sığdı. İlk ölçümde dört düğme birlikteyken sayfa taşmıştı: USB ve telefon düğmesi birlikte görünürken
adları kısalır ("USB ile aç", "Telefonla aç").

## Yükseltme

Ajan değişti (yetenek `telefon_kodu`): kilidi telefonla açmak için tahtalar panelden güncellenir. Yoklamada telefon kodu eski
ajanla da çalışır. Veritabanı göçü vardır (`ogretmen_telefon`); göç öncesi kopya kendiliğinden alınır.
Yeni bağımlılık: `segno` (karekod; sunucuda, saf Python).
