# <img src="tahta_sunucu/statik/isaret.svg" width="36" height="36" alt=""> Tahta Kontrol

Kilit, duyuru, yoklama, sınav: okulun tahtaları tek panelde.

Okul ağında çalışan etkileşimli tahta kontrol ve duyuru sistemi. İnternet
gerektirmez; veri okulda kalır, dışarıya hiçbir şey gönderilmez.

> **Durum: 0.32.0 yayımlandı; deneme aşamasında.** Bir okulda 24 Pardus ETAP tahtasında kullanılıyor: kilit, duyuru,
> görsel ve video, yoklama, yeni kilit ekranı, sayaçlar, USB anahtar, otomatik giriş ve gerçek e-Okul/aSc dosyalarıyla
> aktarım çalıştı (28.12.2026). Denenmeyenler: panelin gerçek telefonda kullanımı, duran duyuru, gerçek sınavda sınav
> kipi, gün sonu oturum temizliği, ETAP güncellemesi sırasında bekletme; başka bir okul. Okul genelinde
> kullanmadan önce tek tahtada deneyin (`docs/saha-denemesi.md`). Tanıtım ve kılavuz:
> [okulapp.org/tahta-kontrol](https://okulapp.org/tahta-kontrol/).
>
> 0.31.0, 28.12.2026'da **ön sürüm** olarak yayımlandı; 30.12.2026'da okulda bazı tahtalarda telefon koduyla açma sorunsuz
> çalıştı. 0.31.1 (30.12.2026) onu ve kilitliyken açık kalan ekran klavyesinin gizlenmesini içerir; klavye düzeltmesi ETAP'ta
> denenmedi. 0.32.0 (31.12.2026) yalnız sunucuyu değiştirir (mazeret ve icmal); okulda denenmedi.

Sürüm sürüm neyin değiştiği `docs/surum-*.md` dosyalarındadır (son: [0.32.0](docs/surum-0.32.0.md)); geliştirme planı:
[`docs/gelistirme-plani.md`](docs/gelistirme-plani.md).

## Ne yapar

- **Sunucu:** idaredeki bir Windows bilgisayarına kurulan masaüstü programı.
- **Panel:** idari bilgisayarlardan tarayıcıyla, kullanıcı adı ve parolayla açılır;
  başka bilgisayara kurulum gerekmez.
- **Ajan:** Pardus ETAP tahtalara kurulan küçük bir paket (`.deb`). Yalnız Python
  standart kitaplığını kullanır; tahtada internet ya da paket deposu gerekmez.

Bu sürümde: tahtaların durumunu izleme, kilitleme ve açma, tam ekran duyuru,
kapatma ve yeniden başlatma, saatli otomatik kapatma (enerji tasarrufu), saha tanılaması, ajanın
sunucudan güncellenmesi, kullanıcı yetkileri ve işlem kaydı. Panel ve tahta
ekranı okulun logosu ve renkleriyle biçimlendirilebilir; renkler hangi seçimde
olursa olsun okunur kalacak biçimde sunucuda hesaplanır.

0.3.0 ile:

- **Zamanlanmış duyuru:** hemen, ileri tarihte bir kez, günlük ya da haftalık;
  planlar duraklatılır, düzenlenir, çoğaltılır. Sunucu kapalıyken saati gelen
  gösterim süresi dolmadıysa kalan süreyle yayımlanır, dolduysa "kaçırıldı" diye
  bildirilir ve tek tıkla yeniden gönderilir.
- **Hedef grupları:** tahtalara bina, kat, düzey, devre ve şube bilgisi; elle
  seçilen gruplar; duyurunun kaç tahtaya ulaşacağı canlı önizlenir. Nitelikler
  CSV ile dışa ve içe aktarılır (Türkçe Excel uyumlu).
- **Acil durum ve tatbikat yayını:** ayrı yetkiyle, parola ve açık onayla
  başlatılır; bütün tahtalarda (kilitli olanlarda da) kırmızı ya da tatbikatta
  kehribar tam ekran görünür, tahtadan kapatılamaz (sunucuya ulaşılamıyorsa
  kapatılabilir). Panelin her sayfasında bant görünür; hangi tahtada ne zaman
  göründüğünü gösteren yazdırılabilir rapor üretilir. Bu yayın binanın yangın
  alarmı ya da anons sisteminin yerine geçmez.
- Duyuru ve acil metninde T.C. kimlik numarasına benzeyen sayı reddedilir
  (tahta herkese açık ekrandır).

0.4.0 ile:

- **Zil saatleri ve ders programı:** ders saatleri ve takvim Okul Zili'nin
  yapılandırmasından ya da yedeğinden alınır (Okul Zili'ne hiçbir şey yazılmaz);
  Okul Zili'si olmayan okul elle girer. Hangi derslikte hangi saatte ders olduğu CSV
  ile ya da tahta sayfasındaki haftalık tabloyla girilir; öğretmen ve ders adı
  alınmaz.
- **Programa bağlı kilit** (varsayılan kapalı): teneffüste ve dersliğin boş olduğu
  saatlerde tahta kilitlenir, derse girilecek saatte sunucu kapalı olsa bile
  kendiliğinden açılır; ekranda yalnız neden ve açılış saati yazar. Tahta bazında
  muafiyet, tarih aralıklı istisna ve "1 saat / bugün durdur" vardır.
- **Boş ders uyarısı** (0.8.0'dan beri varsayılan açık): programında ders olan tahta ders
  başladıktan sonra kapalı ya da kilitli kalırsa panelde uyarı; uyarılar dışa
  aktarılmaz, öğretim yılı sonunda silinir.

0.5.0 ile:

- **Sınav kipi:** Kelebek Sınav'ın Toplu Dağıtım Çizelgesi (Excel) yüklenir; salonlar
  tahtalarla eşleştirilir (önceki eşleşmeler ve derslik adları kendiliğinden önerilir).
  Salon tahtası başlangıçtan 10 dakika önce maskeli oturma listesini (ör. "Ah*** Yı**** …47"),
  başlangıçta büyük bir geri sayımı ve okulun sınav kurallarını gösterir; süre bitince
  kendiliğinden eski durumuna döner. Süre uzatma, erken bitirme ve salonda sınav kipini
  kaldırma panelden yapılır.
- **Sınav yoklaması:** gözetmen tahtada salon fişindeki 6 haneli kodu girip gelmeyen
  koltukları işaretler; idare aynı işi panelden yapabilir. Gözetmen kodu fişleri ve
  yazdırılabilir "Sınav Yoklama İcmali" panelden alınır.
- **Şube duyurusu:** sınavdan önce şube dersliklerinde "kim hangi salonda, hangi koltukta"
  listesi maskeli olarak gösterilir.
- Öğrencinin adı sunucuda saklanmaz (yalnız maske); tahtaya tam okul numarası gitmez;
  öğrenci listesi öğretim yılı sonunda kendiliğinden silinir.

0.6.0 ile:

- **Ders yoklaması:** öğretmen tahtada "Yoklama Al" kısayoluna ya da kilit ekranındaki
  "Yoklama al" düğmesine dokunur, 3 haneli öğretmen kodunu ve 6 haneli PIN'ini girer; şube ve
  ders saati programdan önerilir. Liste maskeli adlarla ("Ayşe Y.") gelir; öğretmen yalnız
  gelmeyenlere dokunur, onaylayıp kaydeder. Liste tahtaya yazılmaz, birkaç dakika dokunulmazsa
  kapanır.
- **Öğrenci listesi:** e-Okul'un sınıf listesi Excel çıktısı (ya da düz tablo) önizlenip
  aktarılır; yalnız şube, okul no, ad ve soyad saklanır.
- **Panel:** günün şube × ders saati ızgarası ("alınmadı" uyarısı programdan), kayıt düzeltme
  (gerekçeyle), tahta bozukken panelden yoklama, öğretmen kodları ve yazdırılabilir PIN pusulası,
  e-Okul girişine yardımcı icmal (yazdırma, kopyalanabilir metin, CSV) ve "e-Okul'a işlendi"
  işareti. e-Okul'a giriş idarece elle yapılır; Tahta Kontrol e-Okul'a bağlanmaz.
- Tahtadan alınan yoklama kâğıt yoklamanın yanında yardımcı kayıttır. Yoklama kayıtları öğretim
  yılı sonunda kendiliğinden silinir; bütün öğrenci ve yoklama verisi tek işlemle de silinebilir.

0.14.0 ile (yoklama yeniden tasarımı):

- **Tahtada tek ekranlık seçim:** şube ve ders saati kaydırmasız tek ekrandadır; saate göre o anın
  dersi seçili gelir, şubeye tek dokunuşla liste açılır. Teneffüste hangi dersin kastedildiği belli
  değilse "biten / başlayacak" ders tek dokunuşla sorulur. Öğretmen programı yalnız ön seçimdir;
  hiçbir şube ya da ders kapatılmaz.
- **Numara sırasıyla liste:** öğrenciler okul numarası sırasıyla, "123 Ayşe Y." biçiminde (numara +
  ad + soyadın baş harfi) ve kaydırmasız görünür; 56'dan kalabalık şube sayfalanır. Tam soyad tahtaya
  gitmez; eski maskeli biçimler Ayarlar'dan seçilebilir.
- **Geç:** her devrenin ilk dersinde ikinci dokunuş "geç" işaretler; geç, yok sayılmaz ve ayrı
  sayılır.
- **Şube defteri:** panelde öğrenci × ders tablosu; varsayılan görünüm son beş öğretim günüdür
  (hafta sonu ve tatil atlanır), art arda günlerdir derste görülmeyen öğrenci rozetle öne çıkar. Gün
  görünümünde idare yok / geç / var düzeltmesi yapar; düzeltme öğretmenin kaydını silmez, ayrı
  katmanda izlenir.
- **Mazeret/izin:** okul numarasıyla, tarih ya da ders aralığı için izinli, mazeretli ya da
  görevli kaydı girilir (serbest açıklama yoktur); defterde ve icmalde mazeretli yokluk tek "Ö" ile
  görünür; icmal ve CSV yalnız görevliyi ayrı sayar ("F"). Mazeret ve geçmiş günler tahtaya gönderilmez; tek istisna, varsayılan kapalı olan
  "Görevli ve izinli öğrenciler" ayarıdır (aşağıda, 0.27.0).

0.7.0 ile:

- **Şifreli yedek:** veritabanı ve sunucu sertifikası her gün bir kez, yedek parolasıyla
  şifrelenmiş tek dosya (`.tkyedek`) olarak yedeklenir; parola sunucuda saklanmaz (sunucu yalnız
  şifreleyebilir, açamaz). Saklama sayısı, ikinci kopya klasörü (başka disk ya da USB), elle yedek
  ve indirme vardır. Geri yükleme yalnız sunucu bilgisayarından, önizleme ve onayla yapılır; yeni
  bir bilgisayarda ilk kurulum sayfasından da başlatılabilir.
- **Sunucu adres listesi:** tahtalara en çok 5 adres (IP ya da okul DNS'indeki ad) bildirilir;
  tahta birincil adrese ulaşamazsa sıradakini dener ve ulaştığını kalıcı yapar. Sunucunun adresi
  değişecekse yeni adres önceden eklenir. Tahtada elle düzeltme: `sudo tahta-ajan sunucu ADRES`.
- **Tahta envanteri:** üretici, model, seri no, işlemci, bellek, disk, ekran, dokunmatik aygıt,
  işletim sistemi ve ajan sürümü tahtadan kendiliğinden gelir; demirbaş numarası panelden girilir;
  sıralanabilir tablo ve CSV. Seri numarası değişen ya da iki tahtada aynı görünen cihaz işaretlenir.
- **Arıza bildirimi:** öğretmen tahtanın menüsündeki "Arıza bildir" penceresinden türü seçip kısa
  açıklama yazar; sunucuya ulaşılamıyorsa kayıt tahtada bekler. İdare kaydı panelden de açar,
  "İnceleniyor / Çözüldü" diye izler; her değişiklik geçmişe düşer, kayıt silinmez.

0.8.0 ile:

- **İkili eğitim:** sabahçı ve öğlenci devrenin ayrı zil çizelgeleri; aynı tahtada sabah bir şube,
  öğle başka şube. Program kilidi, boş ders uyarısı, yoklama önerisi ve icmal devreyi gözetir
  (sabahın 3. dersi ile öğlenin 3. dersi karışmaz); duyuruda "Sabahçılar/Öğlenciler" süzgeci
  derslik programından da çalışır.
- **Öğretim yılı sonuna kadar saklama:** ders yoklaması, sınav listesi ve boş ders uyarıları,
  Ayarlar'da girilen öğretim yılı bitiş tarihi geçince silinir; tarih girilmemişse silinmez ve
  Ayarlar uyarır. Şifreli yedekler bu veriyi yedek saklama süresi kadar daha taşır.
- **Acil durum yayını** bütün idare kullanıcılarınca başlatılabilir (parola ve açık onayla).
- **Boş ders raporu:** tarih aralığı, tahta/derslik ve ders saatine göre; kişi adı içermez.
- **Gün sonu oturum temizliği** (varsayılan kapalı): ortak öğretmen/öğrenci hesabında açık
  pencerelere kapatma isteği gider, tarayıcılar kapatılır, yalnız çerez ve oturum dosyaları
  silinir; dosyalara, geçmişe ve kayıtlı parolalara dokunulmaz. Kullanılan tahtada 60 saniyelik
  uyarı ve "Vazgeç" çıkar. Gerçek tahtada henüz denenmedi.
- **Sunucu Windows hizmeti olarak çalışır:** bilgisayar açılınca, kimse oturum açmadan başlar;
  çökerse kendiliğinden yeniden başlar. Hizmet en az yetkili Yerel Hizmet hesabıyla çalışır;
  veri `C:\ProgramData\TahtaKontrol` klasöründedir ve sıradan kullanıcılar okuyamaz. Masaüstü
  kısayolu yalnız durum penceresini açar. Önceki sürümden yükseltirken veri ve sunucu
  sertifikası kurulumda kopyalanır; tahtalara ajan yeniden kurulmaz (`docs/saha-denemesi.md`
  §1.1). Okul bilgisayarında kuruldu ve çalıştı (28.12.2026).

0.9.0 ile (ilk gerçek tahta denemesinin bulguları):

- **Tahtadaki yüzer düğme:** köşede küçük, soluk, parmakla taşınabilen bir düğme; dokununca
  Kilitle, Kapat, Yeniden başlat, Arıza bildir ve Yoklama al. Kapatma ve yeniden başlatma
  10 saniyelik onay ister; tahtadan kilitleme sunucu kapalıyken de çalışır. Hangi işlemlerin
  görüneceği Ayarlar'dan seçilir; her işlem işlem kaydına düşer (kullanıcı adı gönderilmez).
- **Kurulum öğretmen oturumunda da yapılabilir:** kurulum betiği yönetici yetkisini kendisi
  alır ve yönetici hesabının parolasını sorar (başına `sudo` yazılmaz).
- **Açılışta kilit:** tahta açılınca ya da oturum açılınca, sunucuya ulaşabiliyorsa tahta
  kendiliğinden kilitlenir ve öğretmen kilit koduyla açar; sunucuya ulaşılamıyorsa açık başlar
  (ders bölünmez). Yönetici (etapadmin) oturumu ve program kilidinin yönettiği ders saatleri
  hariçtir; program kilidi açıksa ders dışında (ilk dersten önce, teneffüste) verilen kilit bir
  sonraki dersin başında kendiliğinden açılır. Kilit kodu belirlenmemişse uygulanmaz. Ayarlar'dan
  kapatılabilir.
- Kilitli tahtanın kilidi yeniden başlatmada ve oturum değişince korunur.

0.10.0 ile:

- **Zil saatleri düzenleyicisi (Okul Zili gerekmez):** adlandırılmış zil çizelgeleri ("Normal gün",
  "Cuma", "Kısa gün"…), tek devre ya da ikili eğitim; "Hızlı oluştur" ilk ders, ders sayısı ve
  sürelerden satırları üretir, sonra satır satır düzeltilir, araya ders eklenir ya da silinir;
  ders numaraları kendiliğinden verilir. Haftalık düzende her güne bir çizelge (ya da "Ders yok")
  atanır. Sınav haftası, kısa gün, tatil ya da "şu tarihten itibaren yeni saatler" için tarihe özel
  çizelge eklenir; Okul Zili takvimindeki tatiller her zaman önce gelir. Günün ders akışı zaman
  çizgisiyle ve metin listesiyle önizlenir, herhangi bir tarih "Günü önizle" ile denetlenir.
  Çizelgeler CSV olarak dışa ve içe aktarılır. Okul Zili'nden alma sürer ve aynı yapıya yazar;
  mevcut zil saatleri yükseltmede kendiliğinden çizelgelere taşınır. Değişiklik kaydedildiği anda
  yürürlüğe girer; ders numarası kayan çizelgede derslik programları için ayrıca onay istenir.
- **Ders programını içe aktarma sihirbazı:** aSc Timetables XML (bir okulun
  dosyasıyla denendi; ilk kullanımda önizlemeyi denetleyin), Tahta Kontrol şablonu (CSV, XLSX, XLS) ve "yapay zekâ ile dönüştür"
  (hazır istem; Tahta Kontrol hiçbir yapay zekâ hizmetine bağlanmaz, yapay zekâ aracını kullanıcı kendisi
  çalıştırır ve çıktıyı yapıştırır). Derslik, sınıf ve ders saati eşlemesi hatırlanır; önizleme
  eklenecek, silinecek ve değişecek ders saatlerini tahta tahta gösterir. Öğretmen ve ders adı
  okunmaz, saklanmaz. Her içe aktarmadan önce bütün derslik programı saklanır; son 10 sürüm
  "Önceki programlar"dan geri yüklenir.

0.11.0 ile:

- **USB anahtar (isteğe bağlı, varsayılan kapalı):** idareciler bellekteki küçük bir anahtar dosyasıyla
  her tahtada, her şubenin yoklamasını öğretmen kodu ve PIN yazmadan alır; isteyen öğretmenlere de
  anahtar üretilir. Ayar açıksa anahtar kilitli tahtayı da açar. Bellek biçimlendirilmez, anahtar olarak
  işgal edilmez: dosya belleğin en üst klasöründe öteki dosyaların yanında durur. Takılınca tahtada
  yalnız köşede küçük bir bildirim çıkar; yoklama ve kilit açma dokunuşla başlar. İdare anahtarlarında
  PIN de sorulur (Ayarlar'dan değiştirilir). Kaybolan anahtar panelden hemen iptal edilir. Sunucuya
  ulaşılamayan tahtada ve sınav ekranında çalışmaz.

0.12.0 ile:

- **e-Okul'dan ders programı:** sihirbaz e-Okul'un "Haftalık Ders Programları" raporunu (Excel olarak
  kaydedilmiş .XLS) okur. Raporda şube adı olmadığı için şubeleri siz eşlersiniz (PDF'teki şube sırasını
  yapıştırabilirsiniz); her şubenin dersi şubenin kendi tahtasına yazılır, ikili eğitimde aynı tahtaya
  sabahçı ve öğlenci şube düşer. Zil saatleri tanımlı değilse ya da uymuyorsa zil çizelgesi de rapordaki
  saatlerden oluşturulabilir. Öğretmen adları okunmaz ve saklanmaz; Tahta Kontrol e-Okul'a bağlanmaz.

0.13.1 ile:

- **Yeni sürüm denetimi:** sunucu günde en çok bir kez GitHub'daki son sürüme bakar; yeni sürüm varsa
  Bugün sayfasında yalnız yöneticiye haber verir. Kendiliğinden indirme ya da kurma yapmaz; Ayarlar'dan kapatılır.

0.13.0 ile:

- **Öğretmen programı ve kilit ekranında gün programı:** e-Okul raporundan (XLS + PDF) öğretmenlerin programı
  aktarılır; kilit ekranında tahtanın şubesinin o günkü dersleri görünür. 0.24.0'dan beri şimdiki ve sıradaki ders
  ayrıca yazar; dersin öğretmeni ancak ayar açılırsa görünür (varsayılan kapalı).

0.20.0 ile:

- **Genel arama:** panelde sayfa, ayar, tahta ve şube adı aranır. Öğrenci ve öğretmen adı bilerek aranmaz; aranan
  sözcük kaydedilmez.

0.21.0 ile:

- **Toplu öğretmen yükleme** (aSc ya da e-Okul listesi), **tahta numarası** ve toplu adlandırma, Windows bildirim
  alanında **durum simgesi**, sınıf başkanı USB anahtarı (deneme; varsayılan kapalı).

0.22.0 ile:

- **Açılışta otomatik giriş:** tahta açılınca ortak öğretmen hesabıyla kendiliğinden oturum açar. Panelden ayarlanır,
  parola istenmez; yalnız kilit kodu ve açılışta kilit varken çalışır.

0.23.0 ile:

- **ETAP güncellemesinde koruma:** tahtada güncelleme kurulurken kapatma ve yeniden başlatma bekletilir (en çok 30
  dakika). Program ETAP'ı kendisi güncellemez.

0.25.0 ve 0.26.0 ile:

- **Kilit ekranında duran duyuru:** duyuru kilitli tahtada 1 saat – 30 gün durabilir; metin kalın, italik, vurgulu,
  ara başlıklı ya da maddeli yazılabilir.
- **Sayaçlar:** sınava ya da özel bir tarihe kalan gün kilit ekranında görünür; deneme sınavı sayacı panelden, süre
  sayacı tahtadan başlatılır.

0.27.0 ve 0.28.0 ile:

- **Görevli ve izinli öğrenciler (varsayılan kapalı):** ayar açılırsa o derste mazeret kaydı olan öğrenci, sınıfının
  tahtasında ve yoklama listesinde yalnız "Görevli" ya da "İzinli" etiketiyle görünür. Raporlu öğrenci "izinli"
  girilir; dayanak, tarih aralığı ve kaydı giren tahtaya gitmez.

0.29.0 ve 0.30.0 ile:

- **Duyuruda görsel ve video:** duyuruya en çok 10 görsel ya da bir MP4 video (en çok 200 MB, 20 dakika) eklenir.
  Video yalnız kilidi açık tahtada oynar; öğretmen yüzer düğmeden başlatabilir, duraklatabilir ve sesini ayarlayabilir.

0.32.0 ile:

- **Mazeret ve icmal:** mazeret 31 gün geriye girilebilir; icmal ve CSV görevli öğrenciyi özürlüden ayrı sayar; "raporlu"
  türü kalktı, "izinli" girilir. Belgelerdeki mevzuat atıfları resmî metinle denetlenir.
  [Sürüm notları](docs/surum-0.32.0.md).

0.31.1 ile:

- **Telefon kodu (isteğe bağlı, varsayılan kapalı):** öğretmen, telefonundaki doğrulama uygulamasının (Google
  Authenticator gibi) 30 saniyede bir değişen 6 haneli koduyla kilitli tahtayı açar ve yoklama alır. Telefonun
  internete ya da okul ağına bağlı olması gerekmez. Telefonu yönetici, karekod okutarak tanımlar; telefonu tanımlı
  öğretmenin PIN'i geçmez. Her kod bir kez geçer. Sunucuya ulaşılamayan tahtada ve sınav ekranında çalışmaz.
  [Sürüm notları](docs/surum-0.31.0.md).

## Çalıştırma (geliştirme)

Bu bilgisayar için hazırlanan yerel geliştirme komutları ve editör ayarları:
[`docs/gelistirme.md`](docs/gelistirme.md). Proje incelemesi ve öncelikli öneriler:
[`docs/inceleme-2026-11-17.md`](docs/inceleme-2026-11-17.md).

Python 3.12 ve [uv](https://docs.astral.sh/uv/) gerekir.

```
uv sync
uv run python -m tahta_sunucu
uv run pytest -q
```

Panel `http://127.0.0.1:8787` adresinde açılır. Windows kurulum dosyası
`packaging\windows\build.ps1` ile derlenir (PyInstaller ve Inno Setup 6). Kurucu sunucuyu
Windows hizmeti olarak kaydeder (pywin32; ayrı bir hizmet aracı kullanılmaz).

## Güvenlik ve gizlilik

- Sunucu ile tahta arasındaki bağlantı şifrelidir; tahta, sunucuyu kurulumda
  kaydedilen sertifika parmak iziyle tanır.
- Tahta sunucuya kullanıcı adı göndermez; tanılama raporu kişisel hesap adı,
  dosya adı ya da ev dizini içermez.
- Sunucu arızası dersi engellemez: sunucuya ulaşılamazsa kilit (ve sınav ekranı) tahtadan
  açılabilir.
- Sınav listesinde ad soyad saklanmaz; tahtada yalnız maskeli ad, numaranın son iki hanesi,
  şube ve koltuk görünür. Liste tahtada diske yazılmaz ve öğretim yılı sonunda sunucudan silinir.
- Ders yoklamasında tahtada öğrenci okul numarası, adı ve soyadının baş harfiyle görünür (0.14.0; tam
  soyad ve T.C. kimlik no tahtaya gitmez, eski maskeli biçimler seçilebilir); liste tahtada diske yazılmaz.
  Mazeret kaydında serbest metin tutulmaz; mazeret türü işlem kaydına girmez, icmalde yalnız görevli ayrılır.
  Tahtaya da gitmez; yalnız "Görevli ve izinli öğrenciler" ayarı açılırsa (varsayılan kapalı) "Görevli" ya da
  "İzinli" etiketi gider. Raporlu öğrenci için ayrı tür yoktur (sağlık bilgisi tutulmaz), "izinli" girilir.
  Öğretmen PIN'i sunucuda yalnız geri çevrilemez özet olarak durur ve tahtaya gitmez. Yoklama
  kayıtları öğretim yılı sonunda silinir; öğrenci listesi dışa verilmez.
- Telefon kodunun gizli değeri, kodu hesaplamak için sunucuda özetlenmeden durur; tahtaya ve işlem kaydına gitmez.
  Karekodda okul ve öğretmen adı yoktur. Doğrulama uygulaması hesaplarını kendi bulutuna yedekleyebilir.
- USB anahtar dosyasında ad, kod ya da okul adı yoktur; sunucu anahtarın gizli değerini değil, yalnız
  geri çevrilemez özetini saklar. Dosya kopyalanabilir (bellek tahtada takılıyken tahtadaki oturumdan
  görülebilir); bu yüzden PIN, iptal, kısa tanıma süresi (10 dk) ve "iki tahtada kısa arayla kullanıldı"
  uyarısı vardır. Anahtar yalnız yoklama ve kilit açmaya yetkilidir; panel, ayar, duyuru, kapatma, sınav yok.
- Programın kendiliğinden internete çıkan tek işi sunucudaki yeni sürüm denetimidir: istekle okul adı, tahta sayısı,
  kurulu sürüm ya da başka bir bilgi gönderilmez (GitHub yalnız isteğin geldiği internet adresini görür);
  denetim Ayarlar'dan kapatılabilir ve internet yokken program etkilenmez.
- Tahtalar kendiliğinden internete çıkmaz. Yalnız tanılama çalıştırılınca tahta, internetin olup olmadığını görmek
  için paket deposuna ve `1.1.1.1:443` adresine bağlantı açıp kapatır; istek ya da veri göndermez.
- Panel dış kaynak (font, CDN, analitik) yüklemez; satır içi betik ve stil
  içermez, içerik güvenliği politikası (CSP) bunu zorlar. Logo yalnız PNG ya da
  JPEG olarak kabul edilir.
- Yedekler şifrelidir ve parola sunucuda durmaz; parola unutulursa yedek açılamaz. Yedekler,
  süresi dolunca silinen kişisel verinin kopyasını yedek saklama süresi kadar daha taşır.
- Envanter yalnız cihaz bilgisidir (hesap adı, dosya adı, makine adı girmez). Tahtadan gelen arıza
  kaydında kişi kimliği yoktur, yalnız hesap türü (öğretmen/öğrenci); tahtada hiçbir arıza metni
  gösterilmez.
- Sunucu hizmeti en az yetkili hesapla (Yerel Hizmet) çalışır; veritabanı, sertifika anahtarı ve
  yedekler yalnız yöneticilerin ve hizmetin erişebildiği klasördedir. Program kaldırılınca bu
  klasör silinmez.
- Ajan paketi henüz imzalı değildir; sunucu bilgisayarını yetkisiz erişime karşı koruyun.
- Güvenlik açığı bildirimi için herkese açık kayıt açmak yerine depo sahibine
  GitHub üzerinden özel olarak ulaşın.

## Sorumluluk

Bu yazılım Millî Eğitim Bakanlığı, TÜBİTAK ya da Pardus projesiyle bağlantılı
değildir ve onlarca onaylanmamıştır. Tahtalara yönetici yetkili yazılım kurmadan
önce kurumunuzun bilgi işlem kurallarını gözetin. Yazılım olduğu gibi sunulur.

## Lisans

[PolyForm Noncommercial 1.0.0](LICENSE): ticari olmayan kullanım serbesttir.
