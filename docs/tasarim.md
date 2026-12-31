# Tahta Kontrol — tasarım

İlk sürüm 0.5.0 · 16.11.2026 · 0.31.0'a kadar güncel (28.12.2026). Her bölüm, ilgili özelliğin geldiği sürümü
başlığında ya da metninde yazar; sürüm notları `docs/surum-*.md`'dedir.

## 1. Amaç ve kapsam

Okul idaresinin etkileşimli tahtaları tek panelden yönetmesi: durum izleme,
kilitleme, duyuru, kapatma; orta vadede kelebek sınav duyurusu, sınav yoklaması
ve ders yoklaması. Veri okulda kalır, internet gerekmez
(internete çıkan tek iş, kapatılabilen yeni sürüm denetimidir: §9.1).

Benzer amaçlı bir kiosk tarayıcı denemesinden çıkan dersler tasarıma işlendi:
sunucudan tahtaya komut kanalı, işletim sistemi oturumunun üstünde duran kilit,
cihaz anahtarının yalnız özetinin saklanması ve internete muhtaç olmayan kurulum.

## 2. Bileşenler

| Bileşen | Nerede | Teknoloji |
|---|---|---|
| Sunucu | İdaredeki bir Windows bilgisayarı; Windows hizmeti (0.8.0, §15.6) | Python 3.12, FastAPI, SQLite, Jinja2, pywin32 (yalnız hizmet kabuğu) |
| Panel | Herhangi bir idari bilgisayarın tarayıcısı | Sunucunun sunduğu web sayfaları |
| Ajan servisi | Her tahta, yönetici yetkisiyle | Python standart kitaplığı, systemd |
| Ekran yardımcısı | Her tahta, oturumdaki kullanıcıyla | PyGObject / GTK3 |

Sunucu iki kapı açar: `127.0.0.1:8787` (şifresiz, yalnız sunucu bilgisayarı) ve
`0.0.0.0:8788` (HTTPS, okul ağı ve tahtalar).

## 3. Sunucu–tahta iletişimi

- Bağlantıyı her zaman tahta açar. Ajan `/ajan/bekle` isteğini atar; sunucu
  komut gelene kadar en çok 25 saniye bekletir, komut gelince hemen yanıtlar.
  Böylece komutlar anında iner ve tahtada açık kapı gerekmez.
- Ajan her istekte durumunu (kilitli mi, duyuru var mı, oturum sınıfı, ekran
  yardımcısı bağlı mı) ve bekleyen komut sonuçlarını gönderir.
- Tahtadaki değişiklik (kodla kilit açma gibi) beklemeden ayrı bir istekle bildirilir.
- Tahtalar ve idari bilgisayarlar çoğu okulda farklı alt ağlardadır; otomatik
  keşif (mDNS/yayın) alt ağlar arasında çalışmaz. Bu yüzden sunucu adresi
  kurulum betiğine gömülür; iki ağ arasında yönlendirmenin açık olması yeterlidir.

## 4. Güven modeli

- **Sunucunun kimliği:** sunucu ilk açılışta 20 yıllık bir sertifika üretir.
  Kurulum betiği sertifikanın SHA-256 parmak izini taşır; ajan zincire değil bu
  parmak izine güvenir. Parmak izi tutmayan sunucuya veri gönderilmez.
- **Tahtanın kimliği:** kayıt sırasında üretilen rastgele anahtar. Sunucuda yalnız
  özeti saklanır. Tahta panelden kaldırılınca anahtar geçersizleşir.
- **Kayıt:** panelde "tahta ekleme" 60 dakikalığına açılır ve 8 haneli kod üretilir.
  Kodla kaydolan tahta **onay bekler**; yönetici ad ve derslik verip onaylamadan
  komut almaz. Adres başına 10 dakikada 10 kayıt denemesi sınırı vardır.
- **Panel:** oturum çerezi (HttpOnly, SameSite=Strict), parolalar scrypt ile,
  POST isteklerinde kaynak denetimi, adres başına giriş denemesi sınırı. İki yetki:
  yönetici ve idareci. Her işlem silinemeyen işlem kaydına düşer.
- **İlk kurulum** yalnız sunucu bilgisayarından (127.0.0.1) yapılabilir.
- **Bilinen sınır:** ajan paketi imzalı değildir; güncellemenin güvenliği sunucu
  bilgisayarının güvenliğine eşittir. Paket imzası (sürüm anahtarı sunucuda değil, derleyenin
  bilgisayarında; tahtada saf Python Ed25519 doğrulaması) sonraya bırakıldı; 0.8.0'da yoktur (K8, §15).
- **Sunucu adres listesi** (§15.2) bu modeli değiştirmez: tahta listedeki her adreste aynı
  parmak izini arar; parmak izi tutmayan adrese tek bayt veri gitmez.

**Tahta numarası ve varsayılan ad (0.21.0).** Okulda 0.20.0 ile kurulan 24 tahtanın hepsi panelde aynı adla
("etap") göründü. Bunun nedeni şuydu: kayıt, tahtanın adını makine adından alıyordu ve Pardus ETAP'ta bütün
tahtaların makine adı aynıdır. Bu yüzden ders programı eşlemesi körlemesine yapıldı. 0.21.0'da şöyle değişti:

- **Numara:** her tahtanın tek numarası veritabanı kimliğidir (`tahta.id`; ayrı bir sütun yoktur, sıfırla
  doldurulmaz, yeniden sıralanmaz). Kaldırılan tahtanın numarası yeniden kullanılmaz.
- **Kurulum betiği:** `kur.sh` kayıt başarılı olunca `ajan.json`'daki `tahta_id`'yi okur ve çerçeveli bir
  "TAHTA NO: 7" satırı basar (ASCII; okunamazsa hiçbir şey basmaz). Kurulumu yapan kişiden numarayı dersliğin
  adıyla not etmesi istenir; tahta ekleme sayfası da bunu söyler.
- **Varsayılan ad:** yeni kaydın adı "Tahta <no>"dur (`tahta_liste.varsayilan_ad`). Makine adı ad olarak
  kullanılmaz; kendi sütununda durur ve yalnız Bakım › Bağlantı ve ajan'da görünür.
- **Numaranın göründüğü yerler:** "ad · No 7" biçiminde onay bekleyen bandında, tahta listesinde, tahta
  sayfasının başlığında, Bakım sekmesinde, arıza sayfalarında, onay pencerelerinde ve ders programı eşleme
  seçeneklerinde (§12.3) yazar. Bugün çipinde yalnız adı başka bir onaylı tahtayla aynı olan tahtada yazar.
  Genel aramaya girmez (kural 36).
- **Aynı ad:** engellenmez, kayıttan sonra çakışan numaralarla uyarılır. Karşılaştırma `metin.katla` iledir:
  büyük/küçük harf, Türkçe harf ve boşluk farkı sayılmaz.
- **Toplu adlandırma:** Tahtalar sayfasındaki bant (yalnız yönetici) onayla `POST /tahtalar/adlandir`'i
  çağırır. Bu uç, adını kurulumdan almış (makine adı ya da "Yeni tahta") ve adı başka bir tahtayla aynı olan
  her tahtaya "Tahta <no>" adını verir. Liste sunucuda yeniden hesaplanır; formdan kimlik okunmaz. Elle
  verilmiş adlar, derslik ve öbür nitelikler değişmez. İşlem kaydına yalnız sayı yazılır.

Kuralın tek yeri `tahta_liste.ayni_adlilar`/`adlandirilacaklar`'dır. Varsayılan kararlar §17 soru
102–105'tedir.

## 5. Kilit

- Kilit, oturumun üstünde duran tam ekran bir penceredir; X11'de klavye ve fare
  pencereye bağlanır. İşletim sisteminin giriş ekranı değildir ve ETAP'ın EBA
  karekod/USB girişine dokunmaz.
- **Ekran klavyesi (0.31.1):** ETA Klavye'nin penceresi override-redirect'tir, tam ekran kilidin üstünde kalır; kilit
  bütün dokunuşları bağladığı için de kapatılamaz ve tuş takımını örter (30.12.2026, ETAP). Kilit gelince ve sürdükçe
  saniyede bir oturum veri yolundan `hide` yollanır (`tahta_ajan/ekran_klavyesi.py`): eşzamansız, yanıt beklenmez,
  klavye başlatılmaz ve kapatılmaz. Girdi tutma (grab) gevşetilmez.
- Öngörülen kullanım: tahta `ogretmen` ortak hesabına otomatik açılır, kontrolü
  bu katman sağlar. 0.21.0'a kadar otomatik giriş bu yazılımca ayarlanmıyordu. 0.22.0'dan beri yönetici
  isterse sunucudan ayarlanır (kullanıcı isteği 27.11.2026; §5.2). Varsayılan "dokunma"dır: tahtadaki
  ayara karışılmaz.
- Açma yolları: panelden; tahtada okul genelinde ortak kilit koduyla (özeti
  tahtada durur, sunucu kapalıyken de çalışır; 5 hatalı denemede 60 sn bekleme);
  sunucuya ulaşılamıyorsa kodsuz düğmeyle; ayarı açıksa USB anahtarla (0.11.0, §14.1) ve
  öğretmenin telefon koduyla (0.31.0, §14.5). Öğretmen PIN'i tek başına kilit açmaz.
- Ortak kod sınıfın önünde girilir ve görülebilir; 0.4.0'dan beri teneffüs kilidi
  derse girilecek saatte kendiliğinden açılır (§12), böylece kod daha az girilir.
  Öğretmen PIN'i yoklama içindir (§14).
- **Kilidin kaynağı:** panelden verilen kilit "idare" kilididir ve süresizdir; ders
  programından gelen kilit "program" kilididir ve süresi tahtada sayılır (§12).
  İdare kilidi program kilidini ezer; program kilidi ve program açması idare kilidine
  dokunmaz.

### 5.1 Tahtadaki yüzer düğme ve tahtadan kilitleme (0.9.0)

İlk gerçek ETAP denemesinin (16.11.2026) üç bulgusu:

| # | Bulgu | Karar |
|---|---|---|
| G1 | Kurulum ve otomatik giriş betikleri `sudo` ile yönetici parolası istiyor; `ogretmen` oturumunda uçbirim **öğretmen** parolasını soruyor (`sudo` çağıran hesabın parolasını sorar; `ogretmen` sudo yetkili değildir). | Betikler yetkiyi kendileri alır (aşağıda). Yönergede `sudo` yazılmaz. |
| G2 | "Tahta açıkken oturumu kapatıp açınca da yeniden başlatınca da otomatik kilitlenmiyor." Kusur değil, istenen yeni davranış: sunucuya ulaşılabiliyorsa açılışta kilitlensin, ulaşılamıyorsa açık kalsın. | **Açılışta kilit** (aşağıda). Kilitli tahtanın kilidi zaten kalıcıdır: servis yeniden başlasa ya da tahta yeniden açılsa da idare kilidi korunur (`durum.json`), yardımcı bağlanır bağlanmaz kilit ekranı gelir (Docker'da doğrulandı). Giriş ekranında kilit olmaması bilinen sınırdır (kilit oturumun üstündedir, §5). |
| G3 | Tahtadan kilitlemenin yolu yok; "ekranda bir yüzer düğme olsa: kilitlemek, bilgisayarı kapatmak vb." | Yüzer düğme (aşağıda). |

**Açılışta kilit (G2)** — tahta açılınca ya da tahtada oturum açılınca, sunucuya ulaşılabiliyorsa
tahta kendiliğinden kilitlenir; öğretmen kilit koduyla açar. Kararı **sunucu** verir; böylece "sunucuya
ulaşılamıyorsa açık kalır" (kural 3) ayrıca kodlanmaz:

- Ekran yardımcısı `merhaba` iletisinde kendi sürecinin başlangıcını bildirir (`oturum_baslangic`:
  açılıştan saniye, `/proc/self/stat`). Servis, bilinen oturumdan daha geç başlamış bir yardımcı
  görünce yeni bir **rastgele** oturum kimliği üretir (kullanıcı adı değil) ve durumda `oturum_no` ile
  `oturum_yasi_sn`'yi (açılış sayacıyla; tahta saatine dayanmaz) bildirir. Aynı yardımcının yeniden
  bağlanması ya da güncellemede `execv` ile kendini yeniden başlatması aynı başlangıcı bildirir:
  oturum değişmez (güncelleme ders ortasında kilitlemez). Oturum `durum.json`'da açılış kimliğiyle
  (`boot_id`) saklanır: aynı açılışta servis yeniden başlasa da aynı oturum sürer.
- Sunucu (`tahta_sunucu/acilis_kilidi.py`) bir tahtada önceki durumdakinden farklı `oturum_no` görünce
  **bir kez** değerlendirir (eşzamanlı iki istekte de bir kez: `program_isaret` tablosuna `oturum|<no>`
  işareti tek yazılır); uygunsa `kilitle {}` komutu verir (ömür 120 sn) ve işlem kaydına kullanıcı
  "sistem", "Açılışta kilit" düşer. Aynı oturum yeniden kilitlenmez (kodla ya da panelden açılan tahta
  açık kalır).
- Uygulanmaz: Ayarlar › **Açılışta kilit** kapalı (varsayılan açık); kilit kodu belirlenmemiş (kodsuz
  kilit tahtayı panelden açılana kadar rehin alırdı; Ayarlar'da uyarı çıkar); oturum 120 sn'den
  yaşlı (ağ geç geldi, ders başlamış olabilir); oturum sınıfı `etapadmin` (bakım) ya da oturum yok;
  tahta zaten kilitli; acil yayın sürüyor; tahta sınav penceresinde (ya da program kilidi uygulanırken
  pencereye 10 dk'dan az var); program kilidi bu tahtayı yönetiyor ve tahta şu an derste ya da dersi
  3 dk içinde başlıyor (derste açık kararı program kilidinindir).
- **Program kilidiyle birlikte:** program kilidi bu tahtayı yönetiyorsa (kural etkin, tahta yetenekli ve
  muaf değil, istisna yok, ders günü, son dersin bitişinden önce) ve tahta derste değilse (ilk dersten
  önce, teneffüs, öğle arası, dersi olmayan saat) açılışta kilit **süreli program kilidi** olarak verilir:
  tahtanın bir sonraki dersinin başında kendiliğinden açılır (kayıtta "…'de açılır"). Süresiz idare kilidi
  verilmez: program açması idare kilidine dokunmadığı için sabah açılan tahta 1. derste kilitli kalırdı;
  ajan yeniden açılınca program kilidini bilerek geri yüklemediği için de teneffüste yeniden başlayan tahta
  aralık sonuna dek açık kalırdı (0.9.0 incelemesi). Program turu aynı aralık için ikinci kez kilit vermez
  (aralık işareti yazılır). Son dersten sonra, hafta sonu ve tatilde program yönetmez: idare kilidi.
- Eski ajan alanları göndermez: davranış yok (Ayarlar'da güncellenmesi gereken tahta sayısı yazar).
  Yetenek: `acilis_kilidi`.
- Docker denemesinde bulunan ve düzeltilen yarış: ajan yeniden başlayınca eski (ölü) bağlantının uzun
  beklemesi sunucuda 25 sn'ye kadar açık kalır ve süresi dolunca bekleyen komutu "gönderildi" diye
  alıp kaybediyordu. Yerini daha yeni bir uzun bekleme alan bağlantı artık komut almaz; açılış
  komutu verilince tahtanın güncel uzun beklemesi uyandırılır.

**Yetki alma sırası (G1)** — `tahta_sunucu/ajan_paket/kur.sh` ve `araclar/otomatik-giris.sh` (depoda
izlenmeyen yardımcı betik) aynı sırayı izler: (a) zaten root ise devam; (b) çağıran hesap sudo yetkiliyse
(`sudo -n true` ya da `sudo`/`admin`/`wheel` grubu) `sudo` — o hesabın kendi parolası; (c) değilse ve
grafik oturum + `pkexec` varsa `pkexec` — polkit yönetici hesabını (`etapadmin`) seçtirip onun parolasını
pencerede sorar; pencere kapatılır ya da doğrulama olmazsa (126/127) (d)'ye geçer; (d) `su` ile yönetici
hesabı (`etapadmin` varsa o, yoksa `root`) ve ekrana **hangi hesabın** parolasının istendiği yazılır;
`su etapadmin` içinden `sudo` aynı parolayı bir kez daha sorabilir. `su -c` komutu denetim uçbirimi
olmadan çalıştırdığı için `su --pty` kullanılır (eski `su`'da `sudo -S`). (e) Hiçbiri olmazsa "Bu
işlemi etapadmin oturumunda yapın". Parolayı `sudo`/`pkexec`/`su` sorar; betik görmez, saklamaz.
Eşleştirme kodu denetimi yetkiden önce yapılır (kodsuz çağrıda parola sorulmaz).

**Yüzer düğme (G3)** — ekran yardımcısında (GTK3) küçük, yuvarlak, yarı saydam, hep üstte, görev
çubuğunda görünmeyen ve odak çalmayan (klavye girişini kesmez) bir düğme; parmakla sürüklenir, kenara
yapışır, konumu oturum boyunca hatırlanır; varsayılan sağ alt köşe. Ölçüleri ekran ölçeğinden türetilir
(sabit piksel yok). Tam ekran video/sunumda rahatsız etmemesi için küçük ve soluktur, dokununca belirginleşir.
Dokununca yanında ekrana sığan yönde küçük bir menü açılır. 0.12.2 geliştirmesinde
ETAP girdisi için POPUP yerine çerçevesiz, odak almayan TOPLEVEL/UTILITY pencereler
kullanılır; yüzer düğme ve menü seat grab yapmaz. Menü düğmeye yeniden dokunarak,
"Menüyü kapat" ile veya 12 saniyelik zaman aşımıyla kapanır; masaüstünün dış
dokunuşlarını yakalamaz. Dokunma dizisi doğrudan işlenir; fare öykünmesi şart değildir.
Bu değişiklik GTK taklidiyle doğrulandı, gerçek ETAP kabul denemesi bekliyor:

| İşlem | Davranış |
|---|---|
| Kilitle | Hemen kilitler; **yerelde** çalışır (sunucu kapalıyken de). Bu kilit idare kilidiyle aynıdır (ayrı tür değil): panelde "Kilitli", açma yolları aynı (panel, kilit kodu, sunucuya 90 sn ulaşılamazsa kodsuz). Kilit kodu belirlenmemişse tahtadan kilitlenen tahta yalnız panelden açılabileceği için menüde soluk "Kilitle (kilit kodu belirlenmemiş)" görünür ve kilitlemez. |
| Kapat, Yeniden başlat | 10 sn geri sayımlı, Vazgeç düğmeli onay (yanlış dokunuşa karşı); servis mevcut kapatma yolunu uygular (benzetim kipine saygı). |
| Arıza bildir, Yoklama al | Özellik açıksa; mevcut arıza penceresi ve yoklama akışı. |

Kilit, duyuru, acil, sınav, gözetmen, yoklama ve kapatma uyarısı gibi tam ekran sayfalar varken
düğme gizlenir. `etapadmin` ve kişisel hesap oturumlarında da aynı işlemlerle görünür. Program
kilidi, sınav kipi ve acil yayının önceliği değişmez (yerel kilit program kilidini ezer, tıpkı
panelden verilen idare kilidi gibi).

Sunucu tarafı: Ayarlar › **Tahtadaki yüzer düğme** (`bolum=dugme`, anahtar `tahta_dugmesi`): düğme
açık/kapalı (varsayılan açık) ve işlem kutuları — Kilitle (açık), Kapat (açık), Yeniden başlat
(**kapalı**), Arıza bildir (açık), Yoklama al (açık), Süre sayacı (açık; 0.26.0, §6.2). Ayar her `/ajan/bekle` yanıtında durum tabanlı
iner: `ayar.dugme = {"acik": bool, "islemler": [...]}` — `islemler` menü sırasıyla **etkin** listedir
(ders yoklaması kapalıysa `yoklama` çıkarılır; hiçbir işlem kalmazsa `acik: false`). Alan hiç yoksa
(eski sunucu) ajan düğmeyi göstermez; eski ajan alanı yok sayar. Yetenek: `durum.yetenekler` içinde
`dugme`; tahta sayfasında "Yüzer düğme için ajan güncellenmeli" notu buradan çıkar.

Tahtadan yapılan işlemler sunucuya mevcut olay yoluyla (`durum.olaylar`, düz metin) bildirilir ve
işlem kaydına "Tahta olayı" olarak düşer: "Tahtadan kilitlendi.", "Tahtadan kapatıldı.", "Tahtadan
yeniden başlatıldı." (ardına yalnız hesap sınıfı eklenebilir: "(oturum: ogretmen)"); kullanıcı adı
gönderilmez. Sunucu olay başına en çok 300 karakter, istek başına en çok 20 olay yazar. Kilit durumu
ayrıca bir alan gerektirmez: ajanın bildirdiği `durum.kilitli`/`kilit_kaynak: "idare"` panele yansır.

### 5.2 Açılışta otomatik giriş (0.22.0)

**Sorun.** ETAP tahtası uzaktan ya da düğmeyle açılınca giriş ekranında bekler. Oturum açılmadığı için ekran
yardımcısı başlamaz; panelde tahta "Ekran yardımcısı yok" görünür, kilit, duyuru ve acil yayın ekrana gelmez.
Kullanıcı, tahtanın açılınca `ogretmen` hesabına kendiliğinden girmesini sunucudan ayarlamayı istedi
(27.11.2026); etapadmin parolasının panele girilmesini önerdi.

**Parola istenmez.** Ajan servisi kurulumdan beri yönetici (root) yetkisiyle çalışır; LightDM ayarını kendisi
yazabilir. etapadmin parolası panele, sunucuya, ajana gitmez ve hiçbir yerde saklanmaz. Bu parola çoğu okulda
il ya da ilçe genelinde ortaktır; sunucuda tutulması kural 5'e aykırıdır ve sızıntısı başka okulları da açar.

**Ayar.** Ayarlar › Kilit ve güvenlik › Otomatik giriş (`bolum=otomatik_giris`, tek radyo `og_kip`; anahtar
`otomatik_giris`). Üç değer:

| Değer | Tahtaya inen | Ajan ne yapar |
|---|---|---|
| `dokunma` (varsayılan) | alan **gönderilmez** | hiçbir şey; elle yapılmış ayar olduğu gibi kalır |
| `ogretmen` | `ayar.otomatik_giris = {"hesap": "ogretmen"}` | Tahta Kontrol dosyasını yazar |
| `kapali` | `ayar.otomatik_giris = {"hesap": null}` | YALNIZ kendi dosyasını siler |

Alan yalnız `otomatik_giris` yeteneğini bildiren ajana gider (`web.py::ajan_ayari`). Eski ajan ayarı
uygulamaz; Ayarlar kartı güncellenmesi gereken tahta sayısını gösterir.

**Kilitsiz açılma koruması.** Otomatik girişle tahta öğretmen oturumunda açılır; kilidi açılışta kilit (§5.1,
0.9.0) getirir. Bu yüzden `ogretmen` yalnız kilit kodu TANIMLI ve açılışta kilit AÇIKKEN kaydedilir
(`otomatik_giris.engel`). Koşul sonradan bozulursa (kod kaldırılır ya da açılışta kilit kapatılır) ayar
kendiliğinden değişmez. Bunun yerine üç uyarı çıkar: Bugün › Sizi bekleyenler'de yöneticiye satır
(`bugun._otomatik_giris`), Ayarlar kartında bant, kaydetme iletisinde not. Sunucuya ulaşılamıyorsa tahta yine
kilitsiz açılır (kural 3).

Uyarılar yalnız ayara değil tahtaların bildirdiğine de bakar (`otomatik_giris.kilitsiz_risk`,
`ogretmenle_acilan_sayisi`). Ayar "dokunma"ya alınınca Tahta Kontrol dosyası tahtada kalır. Sonra açılışta kilit
kapatılırsa, ayar "ogretmen" olmasa da tahtalar kilitsiz açılır. Bu durumda da uyarı çıkar: "N tahtada otomatik
giriş ayarı duruyor ama …" (bütünleşik inceleme bulgusu). Bugün'ün olağan yolu tek sorgudur.

**Tahtada ne yazılır.**
- Dosya `/etc/lightdm/lightdm.conf.d/50-tahta-otomatik-giris.conf`'tur. Elle deneme betiği
  `araclar/otomatik-giris.sh` aynı adı ve içeriği yazar:
  ```
  # Tahta Kontrol tarafindan yazildi. Geri almak icin: …
  [Seat:*]
  autologin-user=ogretmen
  autologin-user-timeout=0
  ```
- Yazım atomiktir: aynı dizinde `O_EXCL | O_NOFOLLOW` geçici dosya → fsync → `os.replace`; izin 0644. İçerik
  aynıysa dosyaya yazılmaz. Hedef düz dosya değilse (dizin, sembolik bağ) yazılmaz ve silinmez.
- Hesap listesi ajanda da sabittir (`tahta_ajan/otomatik_giris.HESAPLAR = ("ogretmen",)`); sunucu daraltır,
  genişletemez. Hesap tahtada yoksa ya da kimliği 1000'den küçükse (root, sistem hesabı) yazılmaz.
- Silme yalnız ilk satırı imzalı kendi dosyasını siler. Başka dosyadaki ayara dokunulmaz, yalnız bildirilir.
- `autologin` grubu varsa hesap gruba eklenir (betikle aynı).
- Giriş ekranı (lightdm) yeniden başlatılmaz: ayar bir sonraki açılışta geçerli olur, açık ders bölünmez.
- İstek değişince hemen uygulanır. Değişmese de en geç 10 dakikada bir yeniden uygulanır, böylece elle silinen
  dosya geri gelir (`OTOMATIK_GIRIS_YENILE_SN`). Değişiklik "Tahta olayı" olarak işlem kaydına düşer.
- Paket kaldırılırsa (`prerm remove|purge`) imzalı dosya silinir. Ajan kalkınca açılışta kilit de kalkar; tahta
  kilitsiz öğretmen oturumunda açılmasın.

**Durum bildirimi.** Ajan durumunda `otomatik_giris = {"lightdm", "etkin", "bizim", "ezilmis", "hata"}` gider:
- `etkin`, LightDM'in birleşik ayarındaki seat0 hesabının SINIFIDIR: `etapadmin`, `ogretmen`, `ogrenci` ya da
  `kisisel`. Hesap adı, dosya yolu ve içerik gitmez.
- Okuma sırası LightDM'inkidir: `/usr/share/lightdm/lightdm.conf.d` → `/etc/xdg/lightdm/lightdm.conf.d` →
  `/etc/lightdm/lightdm.conf.d` → `/etc/lightdm/lightdm.conf`. Sonraki değer öncekini ezer.
- `[Seat:seat0]` (ya da seat0'a uyan desen) `[Seat:*]`'ın önüne geçer; `[SeatDefaults]` eski addır. Boş değer
  otomatik girişi kapatır.
- `ezilmis`: kendi dosyamız var ama etkin değer başka bir dosyadan geliyor.

Panelde tahta sayfası › Bakım › Bağlantı ve ajan "Otomatik giriş" satırı bu özeti gösterir. Ayarlar kartı
"Uygulandı / bekliyor" sayılarını verir. Tanılamanın "Giriş ekranı" satırı da etkin sınıfı ve
`/etc/xdg/lightdm` dizinini okur.

**Bilinen sınırlar** (gerçek ETAP'ta denenmedi; `docs/saha-denemesi.md` §4):
- Giriş ekranı atlandığından EBA karekodu ve USB girişi ilk açılışta görünmez; oturum kapatılınca ("Çık")
  giriş ekranı gelir ve otomatik giriş yinelenmez.
- Kablosuz ağ ETAP'ta giriş ekranı modülüyle açılıyor olabilir; otomatik girişte ağ gelmeyebilir.
- Giriş ekranının PAM adımı atlandığı için ETAP'ın USB yardımcısı etkilenebilir (çıkarım).
- LiderAhenk oturumu sonlandırabilir.

Varsayılan kararlar §17 soru 136–145'tedir.

## 6. Duyuru

Tahtada tam ekran başlık + metin; süre dolunca kalkar; istenirse öğretmen
tahtadan kapatabilir. Kalan süre sunucuda hesaplanır (tahta saatine güvenilmez).

- **Tek yayın yolu.** Panodan hemen gönderilen, plandan doğan ve "yeniden
  gönder"ilen her gösterim `duyuru.duyuru_yayimla` ile çıkar: bir `duyuru` satırı
  (yayın) yazılır, hedef o anda çözülür, her tahtaya ömrü yayının bitişine eşit bir
  `duyuru` komutu eklenir. Komut çevrimdışı tahtaya da yazılır: süre içinde açılan
  tahta kalan süreyle alır, süre geçerse komut düşer. Ajan tek duyuru tutar; sonra
  gelen öncekinin yerine geçer (yığın tutulmaz).
- **Planlar.** Bir kez (tarih + saat), günlük (isteğe bağlı hafta sonu) ya da haftalık
  (seçili günler); başlangıç ve bitiş tarihi, en çok bir yıl. Plan tarihleri ve saati
  yerel saattir (Europe/Istanbul); her gösterim anı epoch'a o an çevrilir. Planlar
  duraklatılır, sürdürülür, düzenlenir, çoğaltılır, silinir (silinen plan kayıtta kalır,
  listelenmez). Başkasının planını yalnız yönetici değiştirir.
- **Zamanlayıcı** 20 saniyede bir ve sunucu açılırken çalışır; en çok 7 gün geriye
  bakar. Gösterim en çok ~20 sn geç başlar.
- **Kaçırma kuralı = duyurunun kendi süresi.** Sunucu kapalıyken (ya da uykudayken)
  saati gelen gösterim, süresi dolmadıysa kalan süreyle yayımlanır; dolduysa
  yayımlanmaz, "Kaçırıldı — sunucu kapalıydı" diye kaydedilir, panoda 24 saat not
  görünür ve tek tıkla yeniden gönderilir. Gerekçe: süresi geçmiş duyurunun geç
  gösterilmesi yanlış bilgi verir ("teneffüste toplanınız" öğleden sonra çıkmamalı).
  7 günden uzun kesintide tek "uzun kesinti" kaydı düşer.
- **`gecerlilik`:** plan oluşturulunca, düzenlenince ve sürdürülünce o an yazılır;
  daha önceki anlar ne yayımlanır ne kaçırıldı sayılır (10:05'te kurulan "her gün
  10:00" planı bugün yarım gösterim yapmaz; duraklatma süresi kaçırma sayılmaz).
  Aynı plan-an çifti benzersizdir: sunucu saati geri alınsa da iki kez yayımlanmaz.
- **Durdurma:** yayındaki gösterim panelden durdurulur; bekleyen komutlar iptal edilir,
  gösteren tahtalara kimlikli `duyuru_kaldir` gider. Ajan yalnız ekrandaki duyuru o
  kimlikteyse kaldırır (yerine başka duyuru geçtiyse dokunmaz). Plan duraklatma ya da
  silme o an yayındaki gösterimi durdurmaz.

### 6.0 Biçimli metin ve kilit ekranında duran duyuru (0.25.0, kural 42)

Kullanıcı isteği (10.12.2026): duyuru kilitli tahtada da görünsün ve metin biçimlenebilsin. Kullanıcı kararları:
büyük duyuru alanı (kilit ekranının sağında; ders listesi gizlenir, saat ve şimdiki/sıradaki ders özeti solda kalır),
kilidi açık tahtada başlangıçta bir kez tam ekran, biçim olarak kalın/italik + madde + ara başlık + vurgu rengi (tek
renk: okulun vurgu rengi), aynı anda en çok 3 duyuru (en yenisi önde, Önceki/Sonraki, kendiliğinden dönmez).

- **Biçim dili** küçük ve kapalıdır: `**kalın**`, `*italik*`, `==vurgu==`; satır başında `## ` ara başlık, `- ` ya da
  `• ` madde; ters bölü işareti düz yazdırır. İşaret yalnız aynı satırda açılıp kapanırsa sayılır; içi boşlukla
  başlayan/biten işaret düz yazıdır ("2 * 3 * 4"). HTML, bağlantı, resim, serbest renk YOKTUR.
- **Tek çözücü** `tahta_ajan/bicim.py`'dir (standart kitaplık). Sunucu da onu içe aktarır: panel önizlemesi
  (`POST /api/duyuru-bicim`, `_bicim.html`), eski ajana giden düz metin (`duz`) ve tahtadaki Pango işaretlemesi
  (`pango`; bütün metin kaçırılır) aynı koddan çıkar. JS'te ikinci çözücü yoktur; panel yalnız sunucunun bloklarını
  `textContent` ile çizer.
- **Hangi metin biçimlidir:** panel formundan çıkan bütün yeni yayın ve planlar (`bicim = 1`). Eski kayıtlar, acil
  yayın ve sınav şube duyurusu biçimsizdir (maskeli adlardaki yıldızlar işaret sayılmasın).
- **Duran duyuru** (`kip = 'duran'`, `kalis_sn` 1 saat – 30 gün; metin ≤ 600, başlık ≤ 80) DURUMDUR: her `/ajan/bekle`
  yanıtında `ayar.duran_duyurular` yeniden hesaplanır (`duyuru.duran_gorunumu`): yayımlandığı andaki hedef tahtalar
  (`duyuru_tahta`), yayında (`gonderildi`, `an ≤ şimdi < bitis`), en yenisi önde, en çok 3. Durdurulan ya da süresi
  dolan yayın sonraki yanıtta düşer; durdurmada hedef tahtalar uyandırılır.
- **Tam ekran bir kez:** duran yayının `duyuru` komutu yalnız `an + sure_sn`'ye kadar geçerlidir ve `duran: true`
  taşır. Ajan kilitliyse onu tam ekran göstermez ("Tahta kilitli; duyuru kilit ekranında duruyor."); kilidi açıksa
  bir kez tam ekran gösterir, süre ya da Kapat sonunda yalnız kilit ekranında kalır. Geç işlenen planda tam ekran
  süresi geçmişse komut yazılmaz, duyuru yalnız kilit ekranında durur. Kaçırma kuralı duran duyuruda kalış süresidir.
- **Yetenekler:** `duyuru_bicim` (bildirmeyen ajana işaretsiz metin), `duran_duyuru` (bildirmeyen ajana alan gitmez,
  yalnız tam ekran komutu). Ajan listeyi YALNIZ bellekte tutar; her öğe kendi kalan süresiyle (monotonik) kalkar,
  sunucuya ulaşılamasa da.
- **Ekran:** kilit sayfası duyuru varken üç sütundur (sol aynı · tuş takımı · duyuru sütunu); sütun SABİT ölçülüdür
  (0.26.0'dan beri kilit ekranının sağ kartının içi: 1920x1080'de 904x544, `ekran.DURAN_*`), yazı boyu düz metin uzunluğundan üç sınıftan biridir, fazlası "…" ile
  kesilir. Ders listesi o sürede gizlidir. Düzen CI'daki `kilit-duran-*` senaryolarıyla ölçülür.
- **KVKK:** duran duyuru da herkese açık ekrandadır; T.C. denetimi ve formdaki not aynıdır. Metin kilitli tahtada
  günlerce durabilir: kişisel bilgi yazmama notu daha da önemlidir.

### 6.1 Hedef

Tahtaya dört yapısal nitelik verilir — **bina** (serbest metin), **kat** (2. bodrum …
20. kat), **düzey** (hazırlık, 9–12; birden çok), **devre** (sabah, öğle, sabah ve
öğle) — ve dersliğin şube(ler)i (sonraki aşamalar için). Ayrıca adlandırılmış,
üyeleri elle seçilen **gruplar** vardır ("Fen laboratuvarları"). Ayrı bir etiket
kavramı yoktur: iki benzer kavram kullanıcıyı şaşırtır.

Hedef "tüm onaylı tahtalar" ya da şu birleşimdir: **tek tek seçilen tahtalar ∪
grup üyeleri ∪ süzgeç**. Süzgeçte dolu satırların hepsi sağlanmalı (VE), bir satırın
değerlerinden biri yeter (VEYA); "sabah ve öğle" devreli tahta sabaha da öğleye de
uyar; niteliği boş tahta o ölçüte hiçbir zaman uymaz — bir istisnayla (0.8.0): ikili eğitimde
"devre" alanı boş tahtanın devresi derslik programından türetilir (`program.tahta_devreleri`:
sabah ve öğle devresinde dersi olan tahta ikisine de uyar; ders saati devreleri adlarından,
adlar söylemiyorsa erken başlayan sabah sayılarak eşlenir). Elle girilen alan programdan önce
gelir; tek devreli okulda türetme yapılmaz. Hedef plan kaydında değil
**gösterim anında** çözülür: gruba sonradan eklenen tahta sonraki gösterimi alır.
Formda kaç tahtaya ulaşılacağı canlı önizlenir; hemen gönderimde 0 tahta reddedilir,
planda kaydedilir ve uyarılır.

Nitelikler tahta sayfasından tek tek ya da CSV ile toplu doldurulur. Dışa aktarma
UTF-8 BOM'lu, `;` ayraçlı (Türkçe Excel); içe aktarma önce `utf-8-sig`, olmazsa
`cp1254` dener, önce önizler, "Uygula"da yeniden ayrıştırır ve tek işlemde uygular.
Dosyada olmayan sütuna dokunulmaz, boş hücre alanı temizler. CSV'ye IP/MAC yazılmaz;
formül gibi başlayan hücreler kaçışlanır.

**Kişisel veri:** duyuru metnine yazılımca ayırt edilebilen tek kişisel veri olan T.C.
kimlik numarası (denetim haneleri tutan 11 hane) reddedilir; formda kalıcı "öğrenci adı,
numarası ya da kişisel bilgi yazmayın" notu vardır.

### 6.2 Sayaçlar: sınava kalan gün ve deneme sınavı süresi (0.26.0, kural 43)

Kullanıcı isteği (10.12.2026): kilit ekranında TYT, AYT, LGS gibi sınavlara geri sayım ve süresi ayarlanabilir deneme
sınavı sayacı. Kullanıcı kararları: üç tür de olsun ve her biri kapatılabilsin; sayaçlar hedef seçilerek (duyurudaki
hedef) gösterilsin; deneme sayacını hem panel (okul geneli, seçili tahtalarda aynı anda) hem tahtada öğretmen başlatsın;
deneme sürerken tahtada TAM EKRAN büyük sayaç.

- **Gün sayacı** (`sayac.tur = 'gun'`): ad hazır listeden (TYT, AYT, YDT, LGS, MSÜ) ya da serbest (≤ 40 karakter,
  "Karne", "Bilim fuarı"); tarih panelden girilir. **Sınav tarihleri program içinde YAZILI
  DEĞİLDİR ve kendiliğinden güncellenmez** (tahtalar internete çıkmaz, kural 32; tarih ÖSYM/MEB duyurusundan idarece
  girilir). Tahtada kart: ad, büyük sayı, "gün kaldı" (ek almaz: "TYT'ye"/"Karneye" ekini yazılım doğru seçemez); sınav günü "Bugün";
  tarih geçince tahtadan kendiliğinden kalkar, panelde "geçti" olarak durur. Gün sayısı SUNUCU tarihine göre hesaplanır
  (Europe/Istanbul; tahtanın saati yanlış olabilir). En çok 3 sayaç gösterilir, en yakın tarih önde.
- **Deneme sayacı (panelden)** (`sayac.tur = 'deneme'`): ad (≤ 40), süre (1–300 dk), başlangıç "hemen" ya da bir
  saat (bugün geçmiş saat yarına sayılır; en çok 24 saat sonrası), hedef tahtalar. DURUMDUR (acil ve sınav gibi): `ayar.deneme` her `/ajan/bekle`'de yeniden hesaplanır;
  komut tablosuna taşınmaz. Ajan kalan süreyi monotonik saatle sayar: sunucuya ulaşılamasa da süresinde biter. Panel
  "Bitir" ile durdurulur. Aynı tahtada aynı anda tek deneme (yeni başlayan eskisinin yerine geçer).
- **Süre sayacı (tahtada)**: yüzer düğmenin menüsünde "Süre sayacı" (Ayarlar › Tahtadaki yüzer düğme işlemleri; kilit
  açıkken). Öğretmen hazır sürelerden birini seçer (10, 20, 30, 40, 60, 90 dk; servis 10–180 dk ve 5'in katını kabul
  eder), sayaç başlar; "Kapat" ile biter. Yalnız o tahtada ve yalnız servis belleğindedir; sunucuya hiçbir şey gitmez.
  Panelden başlatılan deneme o tahtada sürerken başlatılamaz.
- **Tam ekran sayaç sayfası:** büyük "kalan" (s:dd:ss), ad, bitiş saati, ilerleme çubuğu; son 10 dakikada vurgu rengi.
  Süre dolunca "Süre doldu" 2 dk görünür, sonra kalkar. Öncelik (tam sıra; `ekran.py` ile aynı): acil >
  kapatma uyarısı > oturum temizliği > güncelleme bekleyişi > gözetmen > yoklama > USB/telefon PIN'i > **sayaç** (sınav
  yokken) > duyuru > sınav > kilit. Sayaç kilit durumunu DEĞİŞTİRMEZ. Panelden başlatılan sayfada "Gizle" vardır: kilit kodu ister
  (açılır tuş takımı), yalnız o tahtada o sayacı gizler; sunucuya ulaşılamıyorsa (kural 3) kodsuz gizlenir. Tahtada
  başlatılanda ve "Süre doldu"da "Kapat" kod istemez. Gizlenen deneme sunucudan yeniden gelse de o tahtada gizli kalır
  (kimliği servis belleğinde; servis yeniden başlarsa yeniden görünür).
- **Kapatma:** Duyurular › Sayaçlar sayfasının altındaki ayar (yalnız yönetici; nöbetçi alanlı form): gün sayaçları
  açık/kapalı, panelden deneme açık/kapalı. Tahtada süre sayacı Ayarlar › Tahtadaki yüzer düğme'de "Süre sayacı"
  işaretiyle kapatılır. Her gün sayacı ayrıca "Gizle" ile tahtalardan kaldırılır, "Sil" ile silinir.
- **Yetenek:** `sayac` bildirmeyen eski ajana hiçbir alan gitmez.

### 6.3 Kilit ekranının düzeni (0.26.0)

Kullanıcı isteği (10.12.2026): "kilit ekranı arayüzü içime sinmiyor; göze hoş gelen ve daha işlevsel olsun".
Kullanıcı kararı: tuş takımı her zaman görünmez, "Kilidi aç"a dokununca açılır.

- **Üst bant** aynı (logo, okul adı, tahta adı · derslik).
- **Sol sütun** (1920x1080'de 760 px): saat ve tarih; ders kartı (ŞİMDİ: ders, saat aralığı, kalan süre, varsa öğretmen,
  ilerleme çubuğu; SIRADAKİ); altında en çok 3 gün sayacı kartı (232x128); en altta program kilidinin nedeni ve açılış
  saati.
- **Sağ kart** (960x600): duran duyuru varsa duyuru (Önceki/Sonraki); yoksa bugünün ders programı; ikisi de yoksa
  "Bu tahta kilitli" iletisi.
- **Alt çubuk:** solda durum ("Bu tahta kilitli", nasıl açılacağı, USB anahtar bilgisi),
  sağda düğmeler: Kilidi aç (kod varsa; sunucuya ulaşılamıyorken kodsuz "Kilidi aç") · Yoklama al · USB anahtarla aç ·
  Telefon koduyla aç (son ikisi birlikteyken "USB ile aç" ve "Telefonla aç").
- **Tuş takımı** sayfanın üstünde açılan bir kattır (Gtk.Overlay): kod göstergesi, tuşlar, Vazgeç; 30 sn dokunulmazsa
  kapanır; perdeye (kartın dışına) dokununca da kapanır; yanlış kodda açık kalır. Kod yoksa (idare tanımlamadıysa)
  düğme çizilmez.
- Bütün ölçüler sabittir ve `_olcu` ile ölçeklenir: hiçbir kartın eni metne göre değişmez (0.25.0 CI dersi: karakter
  eni doğal eni sınırlamaz, eni pikselle sabitle). Düzen CI'da dört çözünürlükte `kilit-*` senaryolarıyla ölçülür.

### 6.4 Duyuruya görsel ekleme (0.29.0, 25.12.2026)

Kullanıcı isteği (25.12.2026): tahtaya görsel gönderilsin. Video §6.5'tedir. **Kullanıcı kararları:**
kilit ekranında görsel sağdaki kartta durur (saat, ders ve düğmeler görünür kalır), dokununca tam ekran büyür · kilidi
açık tahtada ne olacağı gönderirken seçilir (bugünkü duyuru gibi) · bir duyuruya birden çok görsel eklenir ve
dönüşümlü gösterilir (en çok 10). Aşağıdaki öbür ayrıntılar VARSAYILDI (§17 soru 203–210).

- **Görsel, duyurunun ekidir; ayrı yayın yolu değildir** (kural 11). Hedef, plan, süre, Kapatılabilir, "Kilit
  ekranında kalsın", durdurma ve yeniden gönderme aynen kullanılır. Biçim diline resim işareti EKLENMEZ (kural 42).
  Görselli duyuruda başlık zorunlu, metin isteğe bağlıdır (eski ajan ve ekran okuyucu için yazı kalsın).
- **Yükleme:** duyuru formunun "Ne yazılsın?" bölümünde dosya seçimi, küçük önizleme, sıra değiştirme, çıkarma.
  Yalnız PNG ve JPEG; tür sihirli bayttan, ölçü başlıktan okunur (`marka.py` denetimi ortak modüle alınır). Dosya adı
  saklanmaz. PDF ve PowerPoint kabul edilmez; formda "sunumu resim olarak kaydedip yükleyin" notu durur.
- **Küçültme tarayıcıda:** `panel.js` görseli en çok 1920x1080'e indirip yeniden kodlar (sunucuya Pillow eklenmez).
  Bu, telefonun fotoğrafa yazdığı konum ve cihaz bilgisini de atar. JS'siz yükleme de çalışır; sunucu JPEG/PNG'nin
  üst veri bölümlerini kendisi atar (yön bilgisi de gider: JS'siz yüklenen telefon fotoğrafı yan durabilir). Sunucu sınırı: görsel başına 1 MB, kenar 64–4096 px, duyuru başına 10 görsel.
- **Saklama (sunucu):** `veri_dizini/gorseller/<sha256>`; aynı görsel bir kez durur. Göç: `gorsel`, `duyuru_gorsel`,
  `plan_gorsel` (sıra numaralı). Hiçbir etkin plan ya da süren yayında geçmeyen görsel, son yayın bitince 30 gün
  sonra silinir. Şifreli yedeğe GİRMEZ (yedek büyümesin); geri yüklemeden sonra duyuru yalnız yazısıyla çıkar.
- **Tahtaya iniş:** yeni yetenek `duyuru_gorsel`. Komut ve `ayar.duran_duyurular` öğesi yalnız `{"sha256"}` listesi ile
  dönüş süresini taşır; dosya `GET /ajan/gorsel/<sha256>` ile iner (tahta anahtarı ister; yalnız o tahtaya giden ve süren
  yayının görseli verilir). Ajan sırayla, uzun beklemeyi durdurmayan ayrı iş parçacığında indirir, özeti ve boyutu
  denetler. 24 tahtaya 10 görsel en çok 240 MB'tır; bu okul içi ağdadır, internet gerekmez. Yeteneği
  bildirmeyen ajana yalnız yazı gider; panel bunu sayıyla söyler.
- **Saklama (tahta):** servis dosyaları kendi durum dizininde tutar (0600, atomik yazım, en çok 60 MB); listeden
  düşen, durdurulan ya da süresi dolan duyurunun görseli silinir. `durum.json`, günlük ve tanılamaya görsel ya da özeti
  girmez. Ekran yardımcısı dosyayı okuyamaz: özetle ister, servis yerel soketten teker teker yollar (logo gibi).
- **Kilit ekranı:** sağ kartın ölçüsü DEĞİŞMEZ (960x600). Görsel oranı bozulmadan sığdırılır, kırpılmaz; altında başlık
  ve "2 / 5". Dokununca aynı görsel tam ekran açılır; yeniden dokununca ya da 60 sn sonra kart görünümüne döner. Bu
  yalnız görünümdür, kilidi açmaz (klavye ve fare tutma sürer). Birden çok duran duyuru yine kendiliğinden dönmez;
  dönen, bir duyurunun kendi görselleridir.
- **Açık tahta:** formda tam ekran seçilmişse seçilen süre boyunca görseller döner, altta Kapat (izin verilmişse) ve
  Önceki/Sonraki vardır. Görsel henüz inmediyse başlık ve metin görünür, görsel indikçe yerini alır.
- **Dönüş süresi:** 5, 10 (varsayılan), 20 ya da 30 sn. Geçiş animasyonu ve yanıp sönme yoktur.
- **Bellek ve hata:** ekranda en çok iki çözülmüş görsel tutulur (görünen ve sıradaki). Bozuk ya da inmemiş görsel
  atlanır; hiçbiri yoksa duyuru yazısıyla görünür. Görsel hiçbir koşulda kilidi, acil yayını, sınavı geciktirmez;
  acil ve sınav ekranında görsel çıkmaz.
- **KVKK:** tahta herkese açık ekrandır ve program görselin içindekini tanıyamaz. Yükleme alanında kalıcı not:
  "Tanınabilir öğrenci fotoğrafı, liste, not ya da kişisel bilgi içeren görsel yüklemeyin." İşlem kaydına yalnız görsel
  sayısı yazılır. Görsel ve başlık aramaya girmez (kural 36).
- **İş sırası:** (1) sunucu: göç, yükleme, form, önizleme, temizlik; (2) ajan: indirme ve saklama; (3) ekran: tam
  ekran sayfası, kilit kartı, büyütme; (4) CI ekran ölçümü (`kilit-gorsel-*`, `duyuru-gorsel-*`; yatay, dikey ve çok geniş
  görselle) ve saha adımları. Ajan DEĞİŞİR, göç VAR.

### 6.5 Duyuruya video ekleme (0.29.0, 26.12.2026)

**Kullanıcı kararları (04.12.2026):** içerik MP4 dosyasıdır; kilitli tahtada video oynatılmaz, tahta atlanır ve panelde
sayılır; YouTube'dan indirme ve bağlantı yoktur. Öbür ayrıntılar VARSAYILDI (§17 soru 211–218).

- **Video, duyurunun ekidir** (kural 11); duyuruda en çok bir video, görselle birlikte değil. "Kilit ekranında kalsın" ile
  kullanılmaz. Başlık zorunlu, metin isteğe bağlıdır (eski ajanda ve oynatılamayan tahtada görünür).
- **Kabul:** yalnız H.264 MP4; ≤ 200 MB, ≤ 20 dk, ≤ 1920x1080. Sunucu dosyanın kutularını kendisi okur (`video.py`;
  ffmpeg yok), dönüştürme yapmaz. Üst veri kutuları ve görüntü/ses olmayan izler yerinde sıfırlanır; boyları değişmediği
  için görüntü verisinin yeri kaymaz.
- **Yükleme** formdan ayrı, ham gövdeyle diske akar (200 MB belleğe alınmaz); dosya adı gönderilmez. JS ister.
- **Süre anlamı:** formdaki süre videonun BAŞLAYABİLECEĞİ penceredir. Tahtalar farklı hızda indirir; süre "ekranda kalma"
  sayılsaydı geç inen tahtada video yarıda kesilirdi. Yayının bitişi video süresi + 60 sn uzar ki durdurulabilsin.
- **Dağıtım durumdur** (`ayar.videolar`): süren yayınlar ile bir gün içinde gösterilecek planların videosu. Ajan ayrı iş
  parçacığında, tek tek, parça parça indirir; kesilirse `Range` ile sürer; özeti denetler. Tahtada en çok 1 GB durur ve
  diskte 1 GB boş bırakılır; listeden düşen silinir.
- **Oynatıcı ayrı süreçtir, pencere bizimdir.** VLC (`--drawable-xid`) ya da mpv (`--wid`) görüntüyü ekran yardımcısının
  penceresindeki siyah alana çizer. Kendi penceresinde açılsaydı bizim pencereyle öne geçme yarışına girer, Kapat düğmesi
  altta kalırdı. GStreamer (GTK içinde) seçilmedi: H.264 eklentisi ETAP'ta kurulu sayılamaz. Oynatıcıyı root değil, oturum
  sahibinin süreci başlatır; bu yüzden inen dosya herkesçe okunur (0644), dizin listelenemez (0711).
- **Ne zaman başlar:** dosya inmiş, tahta kilitsiz, ekranda acil, sınav, yoklama, kapatma, temizlik ya da deneme sayacı
  yokken. O ana kadar ekranda hiçbir şey görünmez. Üst öncelikli bir sayfa gelirse oynatıcı hemen kapanır, sonradan sürmez.
- **Sonuç ertelenir:** komut "gösterildi" demez; oynatma bitince, kesilince ya da pencere dolunca gerçek sonuç gider.
  Metinler `tahta_ajan.video.SONUC`'tadır, panel aynı sabitlerden sayar.
- **Doğrulanmadı:** ETAP 23'te VLC ya da mpv'nin kurulu olduğu, ekran kartı hızlandırmasıyla akıcı ve sesli oynadığı,
  Muffin'in pencereye karışmadığı. Tanılamada "Video oynatıcı" satırı vardır; saha denemesi §4.9 V1. (26.12.2026: bir
  ETAP tahtasında video ve görsel sorunsuz oynadı; oynatıcının adı ve öbür adımlar bildirilmedi.)

### 6.6 Videoyu öğretmenin başlatması ve yönetmesi (0.30.0, 26.12.2026)

**Kullanıcı isteği (26.12.2026):** duraklatma, başa alma, ses düğmeleri; videonun yüzer düğmeden görülüp istenince
başlatılması. Kural 47. Ayrıntılar VARSAYILDI (§17 soru 219–224).

- **Üçüncü kip `liste`:** `duyuru.kip` = `tam` | `duran` | `liste`. Süresi `kalis_sn`'dir, hedefi `duyuru_tahta`'dadır (duran
  duyuruyla aynı altyapı). `ayar.video_listesi` durumdur; dosya yine `ayar.videolar` ile iner. Komut yalnız "eklendi"
  sonucunu almak içindir.
- **Başlatma tahtada olur:** ekran yardımcısı `video_ac` yollar; servis 0.29.0'ın videolu duyurusunu komutsuz kurar. Böylece
  kilit, acil, sınav ve kapatma öncelikleri tek yerde kalır.
- **Denetim (`video.Denetim`):** VLC'nin `oldrc` modülü standart girdi/çıktıdan, mpv yerel IPC soketinden (0700 dizin)
  yönetilir. Ağ kapısı açılmaz. Konum saniyede bir sorulur; yanıt gelmezse duvar saatiyle ilerler.
- **Süre:** duraklatma ve sarma `video_kalan` ile servise bildirilir; yoksa servis videoyu ilk hesapladığı anda kaldırırdı.
- **VLC'de susturma ses kanalını kapatır** (`atrack -1`), düzeyi 0 yapmaz: PulseAudio/PipeWire düzeyi saklıyor, sonraki
  bütün VLC videoları sessiz açılıyordu (kapta ölçüldü).
- **Denendi:** Debian 12 kabında VLC 3.0.24 ve mpv 0.35.1 ile bütün düğmeler, menü, bildirim, kilit ve panelden durdurma.

## 7. Acil durum ve tatbikat yayını

Bütün yönetici ve idareciler (16.11.2026 kararı; 0.8.0'a kadar ayrı `acil_yetki` vardı,
göçle herkese verildi ve sütun artık okunmaz, yalnız eski sürüme dönüşte aynı davranış sürsün
diye yazılır) parolanın yeniden girilmesi ve türe göre değişen açık onayla başlatır. Tür (gerçek acil durum /
tatbikat) varsayılansızdır. Yayın bütün onaylı tahtalara gider, en çok 120 dakika
sürer, panelden bitirilir (parola istenmez: bitirmek güvenli yöndür) ya da süresi
dolunca kendiliğinden kalkar. Yeni yayın, süren yayını bitirir. Kayıtlar silinmez.

- **Komut değil durum.** Süren yayın her `/ajan/bekle` yanıtında `ayar.acil` olarak
  yeniden hesaplanır (`null` ya da `{id, tur, baslik, metin, kalan_sn}`). Gerekçe:
  çevrimdışıyken kaçıran, ajanı yeniden başlayan ya da bitişi duymayan tahta bir sonraki
  turda kendiliğinden doğru duruma gelir; komut tablosu şişmez; bitiş bütün tahtalarda
  tek turda etkili olur. Ajan anahtarı hiç görmezse (eski sunucu) dokunmaz.
- **Teslim kaydı.** Ajan ekrana aldığı yayının kimliğini `durum.acil_id` ile bildirir;
  sunucu ilk görülme anını ve o an ekran yardımcısı bağlı mıydı bilgisini yazar.
  Rapor sayfası tahta tahta görüntülenmeyi, gecikmeyi ve görüntülenmediyse nedenini
  ("Çevrimdışıydı", "Ekran yardımcısı yok", "Görüntülendiği kaydedilmedi") verir;
  yazdırılabilir. Hedef tahtalar ve her birinin o anki durumu yayın başlarken
  dondurulur (`acil_yayin.hedef_durum_json`): sonradan açılan ya da eklenen tahta eski
  raporu değiştirmez. Rapor tahta ekranlarında görüntülenmeyi gösterir, tahliyenin
  kendisini değil.
- **Tahta ekranı yerleşimi.** Acil sayfası üç kattır: bant, kaydırılabilir başlık + metin,
  altta okul · saat ve "yayını kapat" düğmesi. 1000 karakterlik metin ve 120 karakterlik
  başlıkta da düğme ekranda kalır (kural 3); uzun metinde yazı küçülür, başlık en çok iki
  satırdır. Bant sözcüğünü ("ACİL DURUM", "TATBİKAT") tekrarlayan başlık gösterilmez.
- **Yetenekler.** Ajan `durum.yetenekler` (`acil`, `duyuru_id`) bildirir; sunucu sürüm
  karşılaştırmaz. `acil` bildirmeyen eski ajana yedek yol olarak kapatılamaz bir
  `duyuru` komutu ("ACİL DURUM — …" / "TATBİKAT — …") gider; eski ekran yardımcısı
  duyuruyu kilidin üstünde gösterir. Panel o tahtayı "Eski ajan (yedek duyuru)" diye
  işaretler; ajan güncellenince bekleyen yedek komut iptal edilir.
- **Tahta ekranı.** Öncelik: acil > kapatma > duyuru > kilit. Acil kırmızı, tatbikat
  kehribar zeminde, okulun renginden bağımsız sabit renklerle, tam ekran; yanıp sönme ve
  animasyon yoktur (ışığa duyarlılık; yüzlerce kişinin baktığı ekran). Kilitli tahtada
  acil görünür ve klavye kilidi sürer (acil ekranı kilidi atlatma yolu olmasın); bitince
  önceki hâl (kilit ya da kalan süreli duyuru) döner. Acil gelince süren kapatma geri
  sayımı iptal edilir; acil sürerken otomatik kapatma ne sunucuda komut üretir ne
  ajanda uygulanır. Panelden verilen uyarısız "Kapat" idarenin açık kararıdır, uygulanır.
- **Kural 3 uyarlaması.** Sunucu sürdükçe yayın tahtadan kapatılamaz. Sunucuya 90 sn
  ulaşılamazsa ekranda "Sunucuya ulaşılamıyor — yayını kapat" düğmesi çıkar; bu, kilit
  ekranındaki ile aynı tek çevrimdışı iletisidir (`cevrimdisi_ac`) ve kilidi de açar.
  Sunucu dönünce yayın sürüyorsa tahta yeniden alır. Tahta yayını en çok 2 saat tutar;
  servis 10 sn görülmezse ekran yardımcısı kapanır.
- **Panel.** Acil sürerken her sayfada kırmızı (tatbikatta kehribar) bant ve yetkiliye
  "Yayını bitir"; menünün en sağında herkese görünen "Acil durum" bağlantısı. Pano
  kartında "Acil yayın ekranda" rozeti.
- **Bilinen sınırlar.** Sunucu bilgisayarı kapalıyken acil yayın yapılamaz. Yayın yalnız
  ekran yardımcısının çalıştığı (oturumu açık) tahtada görünür; giriş ekranındaki tahtada
  görünmez. Tahta ekranı sessizdir; sesli uyarı binanın alarm sisteminin işidir. Yazılım
  bir "uyarı sistemi" olduğunu iddia etmez; şablon metinler örnektir, mevzuat metni değildir.

## 8. Otomatik kapatma

Enerji tasarrufu için sunucu, ayarlanan saatlerde (hafta içi) o an açık olan
tahtalara kapatma komutu verir; hafta sonunda belirlenen süreden uzun açık kalan
tahtaya da aynı komut gider. Acil yayın sürerken hiç komut verilmez (§7). Kullanılan tahtada 60 saniyelik geri sayım ve
"Vazgeç" düğmesi çıkar; kilitli ya da oturumsuz tahta uyarısız kapanır. Saatinden
sonra açılan tahtaya dokunulmaz. Resmî tatil takvimi yoktur. Uzaktan açma
(Wake-on-LAN) güvenilir olmadığı için akışın parçası değildir; tahta gerektiğinde
cihazdan açılır.

## 9. Güncelleme

0.12.1 geliştirmesinde ajan indirmeleri sınırlıdır: JSON yanıtı 4 MiB,
`.deb` paketi 16 MiB, logo 256 KiB. Başlıkta boyut bulunmasa veya yanıt chunked
olsa da sınır uygulanır. Boyutu aşan ve Content-Length'e göre kesik kalan yanıt
bağlantı hatası sayılır; paket kurulmaz. Sertifika ve özet denetimi değişmez.

Sunucu, ajan `.deb` paketini kendi içindeki ajan kaynağından üretir. Sunucu
güncellenince paket de yenilenir; panelde sürümü eski tahtalar "Güncelleme var"
diye görünür ve "Ajanı güncelle" komutuyla paketi sunucudan indirip kurar
(özet denetimiyle). Kurulum servisten bağımsız bir birimde koşar. Otomatik ve
kademeli yayma ile başarısız güncellemede geri dönüş henüz yoktur.

### 9.0 ETAP (işletim sistemi) güncellemesi (0.23.0)

**Program ETAP'ı güncellemez.** Kullanıcı 02.12.2026'da ajanın ETAP güncellemelerini indirip kurmasını sordu.
Fizibilite sonucunda bu YAPILMADI: tahta internete çıkardı (kural 1, 32), yarıda kalan kurulum tahtayı açılmaz
bırakabilir ve onarımı etapadmin işidir. ETAP'ın kendi düzeni vardır: Pardus Güncelleyici (oturumda günlük liste
tazeleme, kurulum etapadmin parolasıyla) ve Ekim 2026'dan beri ETAP deposundaki `eta-unattended-upgrade`
(unattended-upgrades). Kendi kurucumuz ancak üreticinin düzeni okulda çalışmazsa ve İlçe MEM'e sorulduktan sonra
yeniden ele alınır; önkoşulları: açılışta onarım birimi, kapanışta oturumsuz kurulum, eski çekirdek temizliği,
kurulum sonrası öz denetim.

0.23.0'ın yaptığı (kural 40; `tahta_ajan/etap_guncelleme.py`, `tahta_sunucu/etap_guncelleme.py`):

1. **Kurulum sürerken güç eylemi bekletilir.** `etap_guncelleme.suruyor`: dpkg kilitlerinden biri
   (`/var/lib/dpkg/lock-frontend`, `/var/lib/dpkg/lock`) `/proc/locks`'ta tutuluyor ya da kurulum yapan `dpkg`
   süreci var. Kilit, dosyanın aygıt ve inode numarasıyla eşlenir (`/proc/locks` aygıtı onaltılık, inode'u onluk
   yazar; kilit dosyası root'a aittir, yetkisiz kullanıcı tutamaz). Süreç ancak adı tam `dpkg`, gerçek ve etkin
   uid'i 0, durumu Z/X değil ve komut satırı salt okur değilse (`_DPKG_SALT_OKUR`: `-l`, `-s`, `--audit`,
   `--print-architecture`…; apt'nin eklediği `DPkg::Options` değiştiricileri — `--force-*`, `--root` … —
   yok sayılır; okunamayan komut satırı ya da eylemsiz çağrı "kuruluyor" sayılır) sayılır: yoksa herhangi bir kullanıcı
   `dpkg` adlı bir süreçle bütün kapatmaları engelleyebilirdi. Okunamayan her şey "sürmüyor" sayılır. Bütün güç yolları `servis._guc_uygula`'dan geçer: panel
   kapatma/yeniden başlatma, uyarılı (otomatik) kapatmanın süre sonu, yüzer düğme, güncelleme sonrası uygulama.
   Sürüyorsa `_guc_ertele` eylemi `guc_bekleyen`'e koyar (kapatma yeniden başlatmayı ezer; süre uzamaz).
   Bekçi her saniye `_guc_bekleyen_denetle`'yi çağırır (bekçi turu `_bekci_turu`'dur; istisna günlüğe yazılır,
   bekçi durmaz):
   - `GUC_ERTELEME_BOS_SN` (10 sn) kesintisiz "sürmüyor" → olay + 3 sn sonra `_guc_uygula(…, baslangic)`; araya
     yeni kurulum girerse yeniden bekletilir ama ilk bekletmenin başlangıcı korunur (30 dk sıfırlanmaz);
   - `GUC_ERTELEME_EN_UZUN_SN` (30 dk) doldu, acil yayın ya da sınav (`_guc_engeli`, acil kilit altında okunur)
     → eylem düşer, olay "uygulanmadı".
   Kurulum sürerken acil ya da sınav ZATEN varsa `komut_uygula` ve `dugme_islemi` eylemi bekletmez, baştan
   reddeder ("Tahtada paket kuruluyor ve …; kapatma uygulanmadı."); panele "kapanacak" denip sonra sessizce
   düşmesin. Sonuç iletisi (`ILETI_GUC_ERTELENDI`) söz vermez: 30 dk ve acil/sınav koşulunu söyler.
   `guc_bekleyen` `durum.json`'a `{eylem, duvar, acilis}` olarak yazılır ve yalnız aynı (boş olmayan) açılış
   kimliğinde, 30 dk dolmamışsa geri yüklenir (ajan güncellemesiyle servis yeniden başlarsa bekletme kaybolmasın;
   tahta yeniden açıldıysa eski kapatma uygulanmasın).
   Ekranda kapatma sayfası "Güncelleme kuruluyor" kipinde çizilir (tahta kilitliyse yalnız yoklama açıkken,
   kilit kipinde; kilitli ve yoklamasızken kilit ekranı kalır); sayaç yoktur, Vazgeç `kapatma_iptal` gönderir ve
   bekleyen eylemi düşürür. Kurulum sürerken ajan güncellemesi (`_guncelle`) reddedilir.
2. **Ağsız durum raporu.** `etap_guncelleme.durum` (servis açıldıktan `ETAP_DURUM_ILK_SN` = 5 dk sonra, sonra
   `ETAP_DURUM_YENILE_SN` = 6 saatte bir, arka planda; kurulum sürerken okunmaz; okuma bitince kurulum
   sürüyorsa ya da okuma sürerken özet kurulumu bir kez bile gördüyse (`_etap_nesil` değişti) sonuç atılır;
   kurulum bitince — `suruyor` True'dan False'a — hemen yeniden okunur; yarım kurulum varken
   `ETAP_DURUM_YARIM_YENILE_SN` = 10 dk'da bir YALNIZ yarım denetimi (`yarim_mi`) yapılır, yarım kalkınca tam
   okumaya geçilir; apt benzetimi ve geçmiş 6 saatlik aralıkta kalır):
   `{"oto": "acik"|"kapali"|"yok"|None, "eta_oto", "son_guncelleme": "YYYY-AA-GG", "liste_yasi_saat",
   "liste_kaynak": "damga"|"depo", "bekleyen", "yarim", "base_files"}`. Bütün komutlar `sistem.calistir_tam`
   ile çalışır (çıktı 8 MB'a kadar kesilmez; 6000 karakterlik `calistir` sayıyı düşürüyordu). Kaynaklar:
   `dpkg-query` (base-files, unattended-upgrades, eta-unattended-upgrade; kurulu = `db:Status-Abbrev`'in İKİNCİ
   karakteri `i`/`W`/`t`, birincisi istenen durumdur), `apt-config dump` (`APT::Periodic::Unattended-Upgrade`,
   `Enable`; unattended-upgrades kurulu değilse "yok", komut hatasında None = okunamadı),
   `/var/log/apt/history.log*` (`Upgrade:` içeren en yeni kayıt; bozuk gz atlanır), liste yaşı
   (`liste_yasi`: apt'nin başarılı tazeleme damgası `var/lib/apt/periodic/update-success-stamp` → "damga";
   `update-stamp` KULLANILMAZ, apt.systemd.daily onu ağsız ve başarısız tazelemede de yazar;
   `lists/*Release|*InRelease` zamanı → "depo", bu dosyaların zamanı sunucunun Last-Modified'ıdır, yani yalnız
   üst sınır; en yenisi alınır, eşitlikte damga), `apt-get -s full-upgrade` benzetimi (`Debug::NoLocking=1`,
   `Dir::Cache::pkgcache=`: kilit almaz, önbellek yazmaz, ağa çıkmaz; "Inst" satırları), yarım kurulum
   (`/var/lib/dpkg/updates`'te sayısal dosya ya da `dpkg-query -W -f '${db:Status-Abbrev}'` ikinci karakteri
   `H U F W t` ya da üçüncüsü `R`; `dpkg --audit` KULLANILMAZ: kendisi `dpkg` sürecidir ve okumayı "kuruluyor"
   saydırırdı). Durumda `etap_guncelleme = {suruyor, guc_bekliyor, okundu, …}`
   gider; paket adı, yol, hata metni gitmez. Sunucu `tahta_durumu` ile her alanı yeniden doğrular; sürüm
   base-files dizesinden okunur ("…+etap23.4.3" → "ETAP 23.4.3"). "Paket listesi eski" uyarısı yalnız
   `liste_kaynak == "damga"`da verilir; kaynağı bilinmeyen yaş gösterilmez. `suruyor` ve `guc_bekliyor` "şu an"
   bilgisidir: tahta çevrimdışıysa (`cevrimici_mi`, `ayar.CEVRIMICI_ESIK_SN`) gösterilmez.
3. **Gösterim.** Tahta sayfası › Bakım › Bağlantı ve ajan › "ETAP güncellemesi"; Envanter sütunu ve CSV'nin
   sonundaki beş sütun; Bugün yalnız yarım kurulumu ve yalnız yöneticiye (`bugun._etap_yarim`, tek sorgu, LIKE
   ön süzgeci).
4. **Envanter paket listesi** öncelikli adlar (`sistem.ETAP_ONCELIKLI`) + 60 sınırı; üç yerde aynı sabit.
5. **Tanılama** depo denetimi tahtanın apt kaynaklarından (`depo_adresleri`; yalnız `etap.org.tr` ve
   `pardus.org.tr`), yoksa `depo.etap.org.tr:80`. Yalnız TCP bağlantısı; istek gönderilmez. "ETAP güncellemesi"
   satırı servisten çağrılınca servisin bellekteki raporunu kullanır (`tani.topla(…, etap=…)`; apt benzetimi
   sunucu döngüsünü durdurmasın), komut satırında raporu kendisi okur. `tani._erisim` ad çözümlemesini de
   süreyle sınırlar (kısa ömürlü daemon iş parçacığı; soket zaman aşımı getaddrinfo'ya uygulanmaz).

### 9.1 Yeni sürüm denetimi (sunucu, GitHub)

Sunucu, yeni bir Tahta Kontrol sürümü yayımlanıp yayımlanmadığını öğrenmek için günde en çok bir kez
GitHub'daki deponun "son sürüm" kaydına bakar (`tahta_sunucu/guncelleme.py`). Programın internete çıkan
tek işi budur; ayar (`guncelleme_denetimi`, varsayılan açık) Ayarlar › Güncelleme denetimi'nden kapatılır
ve kapalıyken hiç istek çıkmaz ("Şimdi denetle" de çalışmaz, düğmesi çizilmez).

- **Yalnız sunucu sorar.** Tahtalar kendiliğinden internete çıkmaz (elle çalıştırılan tanılama paket deposuna ve
  `1.1.1.1:443`'e veri göndermeden bağlantı dener), ajan değişmedi; tarayıcı da dış kaynağa istek atmaz
  (CSP aynı kalır). İnternet yoksa program hiçbir şekilde etkilenmez.
- **Giden veri yok.** Tek bir GET (`https://api.github.com/repos/aalidemirci/tahta-kontrol/releases/latest`);
  istekte yalnız genel `User-Agent: tahta-kontrol` ve `Accept` başlığı vardır. Okul adı, tahta sayısı,
  kimlik, kurulu sürüm numarası gönderilmez; sorgu parametresi, çerez, telemetri yoktur. Karşılaştırma
  sunucuda yapılır. GitHub, her internet isteğinde olduğu gibi, isteğin geldiği internet adresini görür.
- **Gelen veri güvenilmez girdidir.** TLS doğrulaması açıktır (Windows'ta sistem sertifika deposu), yanıt
  en çok 256 KiB, yönlendirme izlenmez. Bir denetimin TOPLAM süresi 5 sn ile sınırlıdır (ad çözümlemesi,
  bağlantı, başlıklar ve gövde birlikte): soket zaman aşımı her okumada yeniden başladığı için yanıtı bayt
  bayt damlatan bir ağ aygıtı tek başına onunla durdurulamaz; ağ çağrısı kısa ömürlü bir iş parçacığında
  yürür ve süre dolunca bırakılır. Yanıttan yalnız `tag_name`, `draft`, `prerelease`
  okunur; etiket yalnız `^v?\d+(\.\d+){1,3}$` ise kabul edilir, taslak ve ön sürüm yok sayılır. Sürüm
  sayfası bağlantısı yanıttaki `html_url`'den değil, doğrulanmış sürümden sabit kalıpla kurulur; sürüm
  notu metni hiçbir yere basılmaz. Saklanan durum (sürüm ve denetim zamanı) okunurken de yeniden doğrulanır;
  bozuk ya da başka yerden geri yüklenmiş kayıt panoyu ve Ayarlar'ı düşüremez.
- **Yalnız haber verir.** Yeni sürüm varsa (sayısal karşılaştırma: 0.13.10 > 0.13.9) panoda yalnız
  yöneticiye kısa not ve sürüm sayfası bağlantısı çıkar. Kendiliğinden indirme ya da kurma yoktur.
- **Zamanlama.** İş zamanlayıcı listesindedir ama ağ çağrısını kendi (daemon) iş parçacığında yapar: olay
  döngüsünü, 20 sn'lik zamanlayıcıyı ve `vt.KILIT`'i tutmaz; ağ çağrısı sırasında veritabanı bağlantısı
  açık değildir; kapanış onu beklemez (16 sn bütçesi değişmez; süren "Şimdi denetle" de kapanışta hemen
  bırakılır ve kapanıştan sonra ağ çağrısına başlanmaz). "Denetlensin mi" kararı ile işin başlatılması
  tek kilit bloğundadır; istek kilidi alındıktan sonra karar yeniden verilir, bu yüzden süren bir denetim
  varken basılan "Şimdi denetle" ikinci isteği çıkarmaz, onun sonucunu gösterir. Son denemenin zamanı ve sonucu
  `ayar.guncelleme_durumu`'ndadır (şema değişmedi); başarısız deneme de günlük hakkı tüketir, sonraki
  deneme ertesi gündür. Başarısızlık panoda görünmez, yalnız Ayarlar'da "GitHub'a ulaşılamadı" yazar;
  bilinen son sürüm korunur.
- **İşlem kaydı.** Yalnız elle "Şimdi denetle" ve ayar değişikliği yazılır; kendiliğinden denetim yazılmaz.
  "Şimdi denetle" 60 sn içinde yeniden basılırsa yeni istek çıkmaz.
- **Testler ağa çıkmaz.** `tests/conftest.py::ag_kapali` her testte ağ kapısını sahtesiyle değiştirir;
  getirici `uygulama_olustur(..., guncelleme_getirici=...)` ile verilir.

## 10. Platforma taşınabilirlik

- Sunucu saf Python'dır; Windows'a özgü tek parça paketleme ve denetim
  penceresidir. Pardus sürümü için `.deb` + systemd birimi yazmak yeter.
- Ajanın işletim sistemine dokunan bütün işlevleri `tahta_ajan/sistem.py`
  içindedir. Windows'lu tahta desteği bu dosyanın ve bir ekran arka ucunun
  (ör. tkinter) yazılmasıdır.

## 11. Görünüm ve okul kimliği

Panel ve tahta ekranı okulun logosu ve renkleriyle biçimlendirilir (Ayarlar >
Okul kimliği). Amaç kimliktir, süs değil: renk anlam taşımaz, okunurluk her
seçimde korunur.

- **İki renk girdisi:** ana renk ve isteğe bağlı vurgu (ikinci okul rengi). Bütün
  tonlar sunucuda (`tahta_sunucu/tema.py`, yalnız standart kitaplık) OKLCH
  uzayında üretilir ve sRGB'ye sığdırılır; her metin/zemin çifti için kontrast
  eşiği orada tutturulur (metin 4.5:1, tahtada uzaktan okuma 7:1, kenar ve simge
  3:1). Kullanıcının seçimi reddedilmez; gerekirse ton açılır/koyulaştırılır ve
  Ayarlar bunu söyler (kontrast raporu). Türetilmiş tonlar saklanmaz.
- **Durum renkleri sabittir:** açık yeşil, kilitli çivit, duyuru kehribar,
  çevrimdışı gri, sorun kırmızı, güncelleme var camgöbeği. Okulun rengi bunlara karışmaz; her durum
  renk + simge + metinle verilir. Çevrimdışı alarm sayılmaz (akşam olağandır).
- **Panel:** açık/koyu görünüm işletim sisteminin tercihine uyar. Renkler
  `/marka/tema.css` ile gelir; satır içi betik ve stil yoktur (CSP
  `style-src 'self'; script-src 'self'`). Tarayıcının yeni renk özellikleri
  (`light-dark()`, göreli renk, `contrast-color()`) yalnız aşamalı iyileştirme
  ve kayıt öncesi önizlemedir; doğruluk onlara bağlı değildir. Dış font, CDN ve
  derleme adımı yoktur.
- **Logo:** yalnız PNG ya da JPEG (sihirli baytlarla denetlenir; SVG ve WebP
  reddedilir), en çok 256 KB, kenarlar 64–2048 px, en-boy oranı 1:4–4:1. Kullanıcı
  dosya adı hiçbir yerde kullanılmaz. Logo yokken panelde okul adının baş
  harfleri, o da yoksa nötr ürün işareti görünür.
- **Tahta ekranı her zaman koyudur** (projeksiyon parlamasında okunur). Her
  sayfanın (kilit, duyuru, kapatma) üstünde bant durur: logo, okul adı, sağda
  tahta adı · derslik; altında vurgu çizgisi. Duyuru başlığı vurgu renginde,
  "Aç" tuşu ana renktedir; kapatma uyarısı markadan bağımsız sabit renktir.
- **Tahtaya iniş:** onaylı tahtaya her `/ajan/bekle` yanıtında sunucunun
  hesapladığı 11 tonluk tahta paleti, logonun SHA-256 özeti ve tahtanın adı/
  dersliği iner; logo baytları ayrı uçtan (`/ajan/logo`, tahta kimliğiyle)
  yalnız özet değişince indirilir, özeti ve türü denetlenir, servis dizininde
  (root, 0600) saklanır. Ekran yardımcısı root dosyalarını okuyamaz; logo ona
  yerel soketle ("marka" satırı, base64) gider. Tahta ton hesaplamaz; palet
  doğrulanır, geçersiz değer varsayılanla değişir. Logo inmezse ya da bozuksa
  ekran logosuz çalışır; eski sunucuya bağlı tahta varsayılan temayla çizilir.
- **GTK'da iki stil sağlayıcısı:** ölçüler bir kez yüklenir, renkler tema
  değişince aynı sağlayıcıya yeniden yüklenir (pencere yeniden açılmaz).

### 11.1 Panel kabuğu ve arayüzün yeniden düzeni (0.15.0, 0.16.0, 0.17.0, 0.18.0, 0.19.0, 0.20.0)

Kullanıcı (18.11.2026) paneli "ilkel ve karışık" buldu. Bütün panel için bir arayüz taslağı hazırlandı
(tıklanabilir prototip ve ölçümler; **taslak depo dışında tutulur**), kullanıcı taslağı gördü ve aynı gün
"Evet, başla" diyerek 1. aşamaya, 0.15.0'ı gördükten sonra 19.11.2026'da "Ayarlar'a geç" diyerek 2. aşamaya,
0.16.0'ı gördükten sonra aynı gün "Önce Tahtalar'a geç" diyerek 3. aşamaya, 0.17.0'ı gördükten sonra yine
19.11.2026'da "Bugün'e geç" diyerek 4. aşamaya, 0.18.0'ı gördükten sonra aynı gün "Sekmelere geç" diyerek
5. aşamaya, 0.19.0'ı gördükten sonra yine 19.11.2026'da "Aramaya geç" diyerek 6. aşamaya onay verdi. **Altı
aşamanın hepsi yerelde uygulandı;** taslağın planında başka aşama yoktur. Dağıtım, saha denemesi ve açık
sorular (§17 soru 69–101) ayrı kararlardır.

| Aşama | Sürüm | İçerik | Durum |
|---|---|---|---|
| 1. Kabuk | 0.15.0 | Sol menü, çekmece, telefon alt çubuğu, Acil en üstte, ölçek belirteçleri, şekilli rozet, 44 px dokunma hedefi, görünür odak, menüde rol | Uygulandı (yerel) |
| 2. Ayarlar | 0.16.0 | Ayarlar giriş sayfası (bölüm kartları, değer özetleri, kurulum listesi, Ayarlar içi arama), 11 bölüm sayfası, her kartın kendi Kaydet'i, Kullanıcılar bir bölüm, acil şablonları Acil'de | Uygulandı (yerel) |
| 3. Tahtalar | 0.17.0 | `/tahtalar` listesi (konuma göre gruplu satırlar, satırda duruma göre tek düğme + "⋯" menüsü, seçim çubuğu, `?durum=` süzgeci), `/islem`'e `tek` ve `kapsam=hepsi`, duyuru formunda tahta ön seçimi, tahta sayfası dört sekme, Tahtalar bölümünün sekme şeridi | Uygulandı (yerel) |
| 4. Bugün | 0.18.0 | `/` "Bugün" sayfası: şu an (ders/teneffüs, program kilidi ve "Durdur"), "Sizi bekleyenler" (tek işlev, role göre), tahtalar özeti (durum sayıları + konum çipleri), "Hepsini kilitle…", bugünün yoklama özeti ve duyurular; `/tahtalar` yalnız liste; menüde ve alt çubukta "Bugün" | Uygulandı (yerel) |
| 5. Sekmeler | 0.19.0 | Bölüm sekme şeritlerinin tek tanımı (`bolum_serit.py`): Yoklama (beş sekme + yöneticiye ayarlar bağlantısı), Kişiler ve anahtarlar (kendi şeridi), Program (üç küme, dokuz sekme), Duyurular, Acil durum (Geçmiş ve raporlar ayrı sekme); tek sayfalık duyuru formu (Ne · Kime · Ne zaman, gönder çubuğu); adresler ve uçlar aynı | Uygulandı (yerel) |
| 6. Arama | 0.20.0 | Genel arama: yan menüde kutu ve yazarken öneri, `/ara` sonuç sayfası (JS'siz), üst çubukta büyüteç, `/` kısayolu; dizin tek yerde ve var olan tanımlardan türer (`arama.py`), rolle süzülür, dizinde kişi adı yok, sorgu hiçbir yere yazılmaz | Uygulandı (yerel) |

Birinci aşamanın kuralları:

- **Yalnız çerçeve değişir.** Menü yalnız var olan adreslere bağlanır; sayfa içerikleri, adresler, POST
  uçları, veritabanı ve ajan değişmez. Ajan kodu değişmediği halde sürüm yükselir (statik dosya önbelleği).
- **Menü:** `web.py::MENU` üç kümedir (Her gün, Dönemlik, Yönetim), en çok on üst öğe; açılır grup yoktur.
  "Acil durum" kümelerin dışında, en üsttedir ve iki role de çizilir (K4). `rol` taşıyan öğe öbür role hiç
  çizilmez; bu görünümdür, yetki denetimi uçlarda kalır. Etkin öğe öğenin kendi `esler`'inden, üst öğenin
  "içinde" işareti alt öğelerinden gelir (rolle gizlenen alt öğe de sayılır).
- **İki kip, tek kural kümesi:** çekmece (varsayılan) ve sabit menü (≥ 64rem). Kip `stil.css`'te `--kb-*`
  özellikleriyle durur; `panel.js` kipi `--kb-kip`'ten okur, genişlik eşiği JS'te yinelenmez. Çekmece
  kipinde üst çubuk yapışkandır (Menü, okul adı, Acil); 40rem altında alt çubuk gelir. Şube defteri
  (`genis-sayfa`, yalnız tablo çizilince) 100rem altında çekmece kipindedir.
- **JS'siz çalışır:** çekmece `#menu` (`:target`) ile açılır, `#icerik` ile kapanır. JS varken sınıfla açılır
  (adrese parça yazılmaz), arkadaki sayfa `inert` olur, Esc kapatır, odak açan düğmeye döner.
- **Kabuksuz sayfalar:** giriş, ilk kurulum ve ilk kurulum çerçevesindeki geri yükleme.
- **Renk:** menü okulun şerit rengindedir (`tema.py`; motor değişmedi). Durum yalnız renkle anlatılmaz.
- Taslağın sorularına ayrıca cevap verilmedi; önerilen seçenekler varsayıldı (§17, soru 69–79).
- Ölçüm: `scripts/panel_olcum.mjs` (uydurma veriyle deneme sunucusu; çıktı depo dışına). Sonuçlar ve
  denenmeyenler `docs/surum-0.15.0.md`'dedir.

İkinci aşamanın kuralları (0.16.0; sonuçlar ve denenmeyenler `docs/surum-0.16.0.md`'dedir):

- **Tek liste:** bölümler, giriş kartları, değer özetleri, kurulum listesi, arama dizini ve eski adres
  eşlemeleri yalnız `ayar_bolumleri.py`'den (FastAPI'siz) üretilir; şablon ya da `web.py` kopyasını tutmaz.
  Adresler: `GET /ayarlar` (giriş; `?ara=` JS'siz arama) ve `GET /ayarlar/{bölüm}` — `okul`, `kilit`,
  `gunsonu`, `yuzer`, `yoklama`, `usb`, `sinav`, `veri`, `sunucu`, `guncelleme`, `kullanicilar`. Yalnız yönetici;
  bilinmeyen bölüm giriş sayfasına döner.
- **Bir form bir uca gider ve yalnız kendi anahtarını yazar.** Eski birleşik formun yerine üç yeni gönderim
  bölümü: `bolum=okul` (yalnız `okul_adi`), `bolum=kapatma` (yalnız `ok_*`), `bolum=kilit_kodu`. Üçü de önce
  doğrular, formun o form olduğunu gösteren alanı ister (işaretsiz onay kutusu gönderilmediği için eksik gövde
  "kapalı" sayılıp ayarı ezmesin) ve boş kilit kodu kodu silmez. `bolum=genel` uyumluluk için eski
  davranışıyla durur, hiçbir şablonda kullanılmaz. Öbür uçlar, alan adları, ayar anahtarları, şema ve ajan
  değişmedi.
- **Kayıttan sonra aynı bölüme dönülür** (`/ayarlar/<bölüm>?yer=<kart>#ileti`; ileti o kartın başında çizilir
  ve odaklanır). Doğrulama hatasında bölüm 400 ile, gönderilen değerlerle yeniden çizilir (parola ve kilit
  kodu geri yazılmaz). Eski `/ayarlar?yer=…` adresi bölüme yönlenir; eski `#parça` bağlantısını giriş
  sayfasındaki veri bloğundan `panel.js` taşır.
- **Özet ve arama dizini sır taşımaz:** kilit kodu (kendisi, özeti, uzunluğu), parola, PIN, kişi adı, ağ
  adresi, klasör yolu, tahta ve şube adı girmez. Giriş sayfası ağ çağrısı yapmaz (güncelleme özeti saklanan
  durumdan; kural 32).
- **Kaydet çubuğu ilerlemeli iyileştirmedir:** formlar JS'siz kaydedilir; JS varken değişiklik izlenir, çubuk
  alta yapışır, çıkışta uyarılır. Parola formları izlenmez. Onay isteyen iki iş ("Kodu kaldır…", "Logoyu
  kaldır…") `type="button"` + `data-onay`'dır ve JS'siz **gönderilmez** (bilerek); sayfa `<noscript>` notuyla
  söyler.
- **Yedek formları iki yerde:** Ayarlar › Veri saklama ve yedek ve Yedekler sayfası aynı uçlara
  (`/yedekler/parola`, `/yedekler/ayar`) gönderir; isteğe bağlı, beyaz listeli `donus=ayarlar` yalnız dönüş
  adresini seçer.
- **Kullanıcılar** Ayarlar'ın bölümüdür (soru 69, öneri); menü dokuz öğedir, `GET /kullanicilar` bölüme
  yönlenir, `POST /kullanicilar` aynı uçtur. **Acil şablonları** `/acil?sekme=sablonlar` görünümündedir (yalnız
  yöneticiye çizilir; uç ve alanlar aynı).

Üçüncü aşamanın kuralları (0.17.0; sonuçlar, bilinen sınırlar ve denenmeyenler `docs/surum-0.17.0.md`'dedir):

- **Tek liste uygulaması** (0.18.0'da değişti: `/` artık Bugün'dür, aşağıdaki dördüncü aşama kurallarına
  bakın): 0.17.0'da `GET /` ve `GET /tahtalar` aynı işleyici, aynı şablon (`tahtalar.html`), aynı
  bağlamdır; `/` yönlendirme yapmaz (iletili eski dönüşler bozulmasın). Menü, kırıntı ve tahta işlerinin
  dönüşleri `/tahtalar`'ı kullanır. 4. aşamada `/` "Bugün" olur, `/tahtalar` yerinde kalır. Pano bantları
  (program şeridi, "Program kilidini durdur", altyapı uyarıları, yeni sürüm notu) o zamana kadar listenin
  üstünde aynen durur (`_pano_bantlar.html`).
- **Durum kuralı tek yerde, sunucuda:** satırın durumu, rozetleri, tek düğmesi ve menü pasiflikleri
  `tahta_liste.durum_ozeti` ile hesaplanır; şablon ve `/api/durum` aynı `liste` sözlüğünü kullanır,
  `panel.js` kuralı yeniden hesaplamaz (yalnız yazar). `/api/durum`'un var olan anahtarları değişmedi; tek ek
  `tahtalar[].liste`'dir. `?durum=` süzgeci bu yüzden JS'siz çalışır: sunucu bütün satırları çizer, süzgeç
  dışı satır `hidden`, kutusu `disabled` olur (devre dışı kutu forma girmez).
- **Durum → tek düğme (ilk uyan):** acil sürüyor → yok; sınav penceresinde → "Sınavı aç" bağlantısı
  (komut değil); çevrimdışı → yok; ekran yardımcısı yok → Tanıla; duyuru var → Duyuruyu kaldır; kilitli →
  Kilidi aç; diğer → Kilitle. Satırın tek düğmesi hiçbir durumda yıkıcı komut olmaz. Öbür bütün komutlar
  "⋯" menüsünde ve seçim çubuğundadır; menüde yalnız kesin etkisiz komut pasiftir ve gerekçesini yazar,
  seçim çubuğunda hiçbir komut pasifleşmez (bayat durum komutu engellemesin).
- **`/islem` hedef seçimi sıralıdır ve dallar arasında düşme yoktur** (`tahta_liste.islem_hedefi`):
  nöbetçi → `tek` → `kapsam` → işaretli liste. `tek=<tür>:<kimlik>` gelince yalnız o tahta işlenir; formdaki
  `tur` ve `tahta` okunmaz. `tek` bozuk, çift, bilinmeyen türde ya da onaysız tahtaya ise hiçbir komut
  yazılmaz. `kapsam=hepsi` yalnız `kilitle` ile, yalnız başına (tek ya da listeyle birlikte reddedilir) ve
  yalnız onaylı + çevrimiçi tahtalara gider (taslak Karar 10, soru 78); bu sürümde onu gönderen arayüz yoktur.
  Komut yazımı, ömürler, yetki, duyuru yolu ve işaretli liste yolu değişmedi.
- **Enter komut vermez:** liste formunun ağaç sırasındaki ilk gönder düğmesi görünmez, ETKİN bir nöbetçidir
  (`nobetci=1`); bu alanı gören `/islem` hiçbir komut yazmaz. Seçim kutusunda Enter'ın örtük gönderimi ilk
  etkin gönder düğmesini tıklar; nöbetçi olmasa bu ilk satırın `tek=` düğmesi olurdu. Devre dışı nöbetçi işe
  yaramaz (Chromium atlayıp sıradaki etkin düğmeyi tıklar). `panel.js` ayrıca seçim kutusunda Enter'ı yutar.
- **Yıkıcı komut JS'siz gönderilmez:** Kapat…, Yeniden başlat…, Oturumu şimdi temizle…, Tahtayı kaldır…
  `type="button"` + `data-onay`'dır (0.16.0 kalıbı); JS'siz ayrı onay sayfası yoktur, sayfa `<noscript>`
  notuyla söyler. Satırdan açılan onay `data-tek` taşır: liste ve sayı yalnız o tahtadır, onay düğmesi `tek`
  gönderir; `data-tek` taşıyan tetik hiçbir koşulda işaretli tahtalara gönderilmez.
- **Canlı tazeleme düğmeyi parmağın altında değiştirmez:** imleç ya da odak düğmenin hücresindeyken tek
  düğme yeniden yazılmaz; değişen düğme 700 ms tıklama almaz. Açık menü yeniden çizilmez.
- **Satır komutunun dönüşü:** `tek` dalı liste adresine dönerken `s=<kimlik>` ve `#t-<kimlik>` ekler; ileti
  sayfa başına ek olarak o satırda çizilir (JS'siz de) ve sayfa satırda kalır. Dönüş adresi
  `tahta_liste.guvenli_donus`'tan geçer (`//…` reddedilir); bütün hata dönüşleri de `donus`'a gider.
- **Duyuru ön seçimi:** `GET /duyurular/yeni?tahta=…` (seçim çubuğu, satır menüsü, tahta sayfası) formu
  `kime=secim` ve o tahtalar işaretli açar. Geçerli tahta kalmasa da form "Tüm tahtalar"a düşmez
  (`secimden=1`). Panodaki satır içi duyuru kutusu kalktı; `/islem`'in `tur=duyuru` dalı sunucuda durur.
  `POST /duyurular` ve formun düzeni değişmedi.
- **Tahta sayfası:** `?sekme=` genel · program · bakim · bilgiler (`tahta_liste.sekme_coz`; yönlendirme yok,
  bilinmeyen değer Genel). Bilgiler yalnız yöneticiye çizilir; bekleyen tahtada Program yoktur ve yönetici
  doğrudan Bilgiler'i görür. Formların uçları ve alan adları aynıdır; her biri kendi sekmesine döner. Bölüm
  kimlikleri korunur, eski `#parça` adreslerini `panel.js` sekmeye taşır. Sayfaya ders başlığı ve öğretmen
  bilgisi eklenmedi (soru 75 onaylanmadı; kural 12).
- **Bölüm şeridi:** Tahtalar · Arızalar · Envanter | yöneticiye Gruplar · CSV ile içe/dışa aktar · Ajan
  kurulum paketi (`_tahtalar_bas.html`; yalnız var olan sayfalara bağlanır). Yan menüde Tahtalar'ın alt
  listesi kalktı; şeridi çizen her sayfa menü öğesinin `esler`'indedir. Şerit ve menü yalnız görünümdür;
  yönetici öğeleri idareci HTML'inde çizilmez, yetki denetimi uçlarda kalır.
- **Liste kabı kaydırma kabı değildir** (satır menüsü kırpılmasın, çift dikey kaydırma olmasın); dar ekranda
  satır karta döner. Seçim çubuğu alta yapışır, telefonda alt çubuğun üstünde durur, sarmaz ve taşmaz.

Dördüncü aşamanın kuralları (0.18.0; "hangi uyarı nereye gitti" çizelgesi, varsayılan iki karar ve
denenmeyenler `docs/surum-0.18.0.md`'dedir):

- **`/` Bugün'dür, `/tahtalar` listedir.** İki ayrı işleyici (`web.py::bugun_sayfasi`, `tahtalar_sayfasi`)
  ve `/api/durum` tahtaları aynı yardımcıdan (`tahta_baglami` → `tahta_gorunumu`) yükler; durum kuralı
  yine yalnız `tahta_liste.durum_ozeti`'ndedir. 0.17.0'da listeye giden `/?durum=…` ve `/?s=…` adresleri
  `/tahtalar`'a yönlenir (ileti de taşınır); `/#t-<no>` parçasını `panel.js` listeye taşır.
  `tahta_liste.liste_yolu_mu` yalnız `/tahtalar`'ı liste sayar. Öbür bölümlerin "yetkiniz yok" dönüşleri
  `/`'de kalır (her rolün açabildiği sayfa); Bugün `?m=` iletisini sayfa başında çizer ve odaklar.
- **Bekleyen işler tek işlevden çıkar:** `bugun.bekleyenler(b, kullanici)`. 0.17.0'da listenin üstündeki
  bantlara dağılmış her koşul (yedek parolası, başarısız/eski yedek, ikinci kopya, adres, kaçırılan duyuru,
  kilit kodu, onay bekleyen tahta, süren arıza, yeni sürüm) ve panoda hiç görünmeyen üç koşul (öğretim yılı
  bitişi, bekleyen geri yükleme, eksik kurulum adımı) birer satırdır. **Rol süzmesi işlevin içindedir**
  (şablonda rol koşulu yoktur): yöneticiye özel satır ve adres idarecinin listesine hiç girmez; idareciye
  gerekiyorsa bağlantısız bilgi satırı çıkar. Sıra tehlike → uyarı → bilgi; üst sınır yoktur (0.17.0'daki
  "en çok üç bant" kuralı kalktı), tehlike ve uyarı satırı katlanmaz, yalnız bilgi satırları "Diğer N iş"
  içine girebilir. Koşullar var olan işlevlerden okunur (`yedek`, `adresler`, `guncelleme.gorunum`,
  `saklama.durum`, `ariza.suren_toplam`, `ayar_bolumleri.kurulum`); `web.altyapi_uyarilari` silindi.
- **Menü rozeti aynı listedendir:** `sayfa()` her sayfada `bekleyenler(…, yalniz_rozet=True)` çağırır
  (yalnız rozet taşıyabilen üreticiler: yedek, onay, arıza); Tahtalar rozeti = süren arıza + (yöneticide)
  onay bekleyen tahta, Yedekler rozeti = yedek uyarısı satırları. Bugün sayfası tam listeyi zaten
  hesapladığı için rozeti ondan çizer. Menü 4 + 3 + 3 = on üst öğedir (üst sınır dolu: yeni öğe eklenirse
  biri çıkar); telefon alt çubuğu Bugün · Tahtalar · Duyurular · Yoklama · Menü.
- **Bugün omuz üstünden görülen ekrandır.** `bugun.py`'nin ürettiği hiçbir sözlükte öğrenci ya da öğretmen
  adı, okul numarası, mazeret türü, ders başlığı, arıza açıklaması/kategorisi, duyuru metni/oluşturanı,
  onay bekleyen tahtanın adı ve adresi yoktur. Yedek hatasının ham metni (istisna metni klasör yolu
  taşıyabilir) Bugün'e yazılmaz; ayrıntı yalnız Yedekler sayfasındadır. Tek ağ bilgisi 0.17.0'daki adres
  uyarısının kendi metnidir (bu bilgisayarın adresi). Yoklama kutusu yalnız sayıdır ve her durumda
  "kâğıdın yanında yardımcı kayıttır; burada görünmemesi dersin işlenmediği anlamına gelmez" notunu taşır
  (K5, kural 24, 35); "yoklama alınmadı" uyarısı, alınmayan dersin listesi, geçmiş gün ve mazeret ayrımı
  yoktur. Boş ders uyarısı bekleyenler listesine girmez; Şu an kartında yalnız sayılı rozet ve "Dersin
  işlenmediği anlamına gelmez." notu vardır (kural 13). Bugün'ün görüntülenmesi işlem kaydına yazılmaz.
  Ders başlığı ve öğretmen bilgisi eklenmedi (soru 75 onaylanmadı).
- **Yeni sürüm satırı kural 32'yle:** yalnız yönetici; bağlantı doğrulanmış sürümden sabit kalıpla; sürüm
  notu basılmaz; ulaşılamadı / denetlenmedi / ayar kapalı ise satır hiç yoktur (hata metni de yok).
- **Şu an kartı:** `program_is.program_ozeti` çıktısı aynen (geri sayım yazılmaz; istemci saatine
  güvenilmez), `bugun.akis` yalnız ders numarası ve başlangıç saati verir (ikili eğitimde devre başına bir
  sıra). "Program kilidini durdur" 0.17.0 şeridindeki formun aynısıdır (`POST /program/istisna`, onaysız,
  JS'siz çalışır, iki role açık; geri alma Program › İstisnalar).
- **Tahtalar özeti:** altı durum kutusu (`/tahtalar?durum=…`; sayılar `tahta_liste.sayilar`, listedeki
  haplarla aynı) ve `tahta_liste.gruplar` sırasıyla konum çipleri (çip tahta sayfasına, grup adı
  `/tahtalar#grup-<no>`'ya gider). 60'tan çok onaylı tahtada çip yerine grup başına tek özet satırı
  (`bugun.CIP_EN_COK`). Çipte durum simgesi + ad + en çok iki ek işaret (açık arıza, sınav kipi; altında
  lejant); durum sözcükle de (gizli metin) gider. Soru 71'in önerisi uygulandı.
- **"Hepsini kilitle…" (soru 78, 81):** form yalnız `donus=/` ve `kapsam=hepsi` taşır; gönder düğmesi,
  metin alanı ve `tur` alanı YOKTUR. `tur=kilitle` yalnız onay penceresinin "evet" düğmesiyle eklenir;
  JS'siz ve Enter'la hiçbir şey gitmez (`<noscript>` notu söyler). Onay penceresi kaç tahtanın
  kilitleneceğini, kaçının sınavda atlanacağını ve kaçının çevrimdışı olduğunu söyler; tahta adı
  listelemez; hedef yoksa pencere açılmaz. Sunucuda `kapsam` dalı çevrimiçi tahtalardan sınav
  penceresindekileri (`sinav.pencere_haritasi`; satır rozetiyle aynı kaynak) çıkarır ve iletide sayısını
  söyler (**V2, varsayıldı**); `tek` ve işaretli liste dalları değişmedi. Acil yayın sürerken düğme
  çizilmez (sayfa açıkken acil başlarsa `panel.js` düğmeyi hemen kapatır); sunucu ucu acilde ayrıca
  reddetmez (0.17.0 davranışı; ayrı karar).
- **"Güncelleme var" rozeti satırda çizilmez (V1, varsayıldı; soru 80):** `tahta_liste.durum_ozeti` düz
  güncelleme rozetine eklemeli `"liste": false` yazar; şablon ve `panel.js` yalnız bu alana bakarak satırda
  atlar. `liste.rozetler`, `liste.durumlar`, hap sayısı, `?durum=guncelleme` ve `/api/durum` aynıdır.
  Program ajanı eskiyken çıkan "Ajan güncellenmeli" rozeti satırda kalır. Sürüm sütunu güncel olmayan
  satırda işaretlidir ve gizli metinle "güncelleme var" der.
- **`/api/durum` yalnız eklemeli değişti:** `bekleyen_is: {sayi, imza}` (isteği yapanın rolüyle; imza
  `anahtar:sayı` çiftleridir, metin taşımaz) ve rozet sözlüklerinde isteğe bağlı `liste`/`cip` alanları.
  Bugün 4 sn'de bir aynı uçtan tazelenir: şu an satırı, program kilidi, durum kutuları, çipler ve
  "Hepsini kilitle"nin sayıları yazılır; kural JS'te yeniden hesaplanmaz. Bekleyen işlerin metni JS ile
  yazılmaz: imza değişince "Bekleyen işler değişti. Sayfayı yenile" bandı açılır. Yoklama ve duyuru
  kutuları yalnız sayfa yüklenirken hesaplanır.
- **Sorgu sayısı tahta ve öğrenci sayısından bağımsızdır** (testi var): yoklama özeti
  `yoklama_defter.Veri` ile toplu yüklenir (şube başına sorgu atan `gunluk_gorunum` çağrılmaz), duyuru
  özeti iki sorgudur (en çok 200 etkin plan işlenir). `/api/durum` için bu bilgisayarın adres listesi 60 sn,
  kurulum satırı 30 sn süreç belleğinde tutulur (kişi verisi taşımaz).
- **`/tahtalar`'da kalan bantlar:** onay bekleyen tahtalar (Bugün'deki satırın hedefi; adlar yalnız orada
  ve yalnız yöneticiye), "kilit kodu tanımlı değil" (komutun verildiği yerde durur), sayfa başındaki
  otomatik kapatma özeti, yenile ve acil bantları. `_pano_bantlar.html` silindi.

Beşinci aşamanın kuralları (0.19.0; "hangi sayfa ve sekme nereye gitti" çizelgesi, varsayılan kararlar ve
denenmeyenler `docs/surum-0.19.0.md`'dedir):

- **Adres değişmez.** Yeni adres açılmadı, hiçbir adres kalkmadı ve yönlenmiyor; sekme gereken tek yerde var
  olan sayfa `?sekme=` aldı (`/acil?sekme=gecmis`). Sayfa içerikleri, gönderim uçları, alan adları,
  doğrulama, şema ve ajan aynıdır. Menü üç küme ve tam on öğedir (öğe eklenmedi, çıkmadı).
- **Şeritlerin TEK tanımı `bolum_serit.py`'dir** (FastAPI'siz, saf): `SERITLER` altı bölümün (yoklama,
  kisiler, program, duyurular, acil, tahtalar) kümelerini ve sekmelerini tutar; `gorunum(ad, rol, etkin,
  sayilar)` role göre süzülmüş şeridi verir, çizim tek makrodadır (`_serit.html::ciz`; şablon evrenseli
  `bolum_seridi`). Şablona ya da `web.py`'ye ikinci sekme listesi yazılmaz. Rolle gizlenen sekme görünümde
  hiç dönmez (CSS ile gizlenmez), boş kalan küme ve ayracı düşer; her şeritte tam bir etkin sekme vardır.
  Başka bölüme giden sekme (`dis`; Yoklama ayarları ↗) hiçbir zaman etkin olmaz.
- **Etkin sekmeyi şablon verir, istek yolundan çıkarılmaz:** aynı şablon başka uçta yeniden çizilir
  (`POST /duyurular` 400, `POST /acil/baslat` 400, `POST /program/gecmis/{id}/geri-yukle` onay adımı).
  Etkin anahtar rolle gizlenen bir sekmeyse şeridin ilk sekmesi etkin olur.
- **Şerit yalnız görünümdür;** yetki denetimi uçlardadır. Şerit çizen her sayfa menüde o bölümün
  `esler`'indedir (`/ogretmen-programi` Program'a taşındı; yetkisiz dönüşü de `/program`'dır). Testi
  `bolum_serit.sayfa_onekleri` ile menüyü karşılaştırır.
- **Bölümler:** Yoklama — Günlük · Şube defteri · Mazeret ve izin · Panelden gir · Devamsızlık icmali |
  Yoklama ayarları* ↗; "Son günler" ayrı sekme değildir, Şube defteri altında çizilir (şeritte o etkin).
  Kişiler ve anahtarlar — Öğrenciler · Öğretmenler ve PIN · USB anahtarlar (`_kisiler_bas.html`;
  `_yoklama_bas.html` ile aynı bağlam: başlık, şerit, KVKK bandı). Program — Günü önizle · Zil saatleri ·
  Derslik programları · Öğretmen programı* | Kurallar · İstisnalar · Uyarılar (rozetli) | İçe aktar* ·
  Önceki programlar*; şeridi çizen HER Program sayfası `serit` (program özeti) bağlamını verir; Derslik'teki
  "Önceki programlar" kutusu kalktı, liste ve geri yükleme yalnız `/program/gecmis`'tedir. Duyurular —
  Duyurular ve planlar · Yeni duyuru · Sayaçlar (0.26.0; plan düzenleme sayfasında liste etkin). Acil durum — Yayın başlat ·
  Geçmiş ve raporlar | Şablonlar*; şerit idareciye de çizilir; süren yayın kutusu (`_acil_aktif.html`) iki
  sekmede aynı kimliklerle çizilir; başlatma hatası her zaman "Yayın başlat"ı çizer. Parola + onay kutusu ve
  kural 10/26 değişmedi. (* yalnız yönetici.)
- **Şerit her genişlikte sarar; kaydırmaz, yapışmaz.** Küme (`.sekme-kume`) geniş ekranda birlikte sarar;
  ayraç kümenin ilk çocuğudur, satır başına düşen kümenin ayracı kırpılır, dar ekranda (≤ 640 px) ayraç
  satır başıdır. Yana kaydırma bilerek yoktur (0.15.0/0.17.0: taşan öğe sayfayı ve alt çubuğu genişletir).
  Baskıda şerit gizlidir. JS yoktur: her sekme tam sayfa GET'tir.
- **Duyuru formu tek sayfadır, sunucu yolu aynıdır.** Bölümler DOM sırasıyla 1. Ne yazılsın? · 2. Kime? ·
  3. Ne zaman?; tek form, tek uç, alan adları sözleşmedir (`zamanlama.form_coz` ve `hedef.formdan`
  değişmedi; `panel_duyuru.py`'ye yalnız `hata_yeri` görünüm bilgisi eklendi). `zaman` radyolarından biri HER
  ZAMAN işaretli çizilir (sunucu eksik `zaman`'ı "hemen" sayar). Gönder düğmesi düz `submit`'tir
  (`data-onay`, `type="button"`, `required`, `data-kirli-izle` yok): JS'siz bütün bölümler ve üç zaman bloğu
  görünür, seçili olmayan zamanın alanları sunucuda yok sayılır (`<noscript>` notu söyler). Kapalı
  `<details>` içindeki kutular da gönderilir; seçim varsa açık çizilir.
- **Gönder çubuğu onay penceresinin yerine geçen önlemdir, bu yüzden bayat kalamaz:** özet `hidden` çizilir
  ve yalnız `panel.js` açar; hedef değişince sayı hemen "hesaplanıyor…", ağ hatasında "alınamadı" olur;
  zaman kısmı seçilen tarih, saat ve günleri yazar, eksik alanı açıkça söyler. JS'sizken düğme yansızdır
  ("Yayımla ya da planı kaydet"). Hızlı gün düğmeleri tarihi sunucunun `data-bugun`'undan hesaplar.
- **Doğrulama iletisi ilgili bölümde de çizilir:** `panel_duyuru.hata_yeri` → `icerik | kime | zaman` (yalnız
  görünüm; doğrulama aynı). İkinci kopya `role="alert"` taşımaz. `/api/hedef-onizleme` ve 0.17.0'ın
  `?tahta=…&secimden=1` ön seçimi aynıdır.
- Yeni varsayımlar §17 soru 82–90'dadır. Ders başlığı ve öğretmen bilgisi eklenmedi (soru 75 onaylanmadı).

Altıncı aşamanın kuralları (0.20.0; neyin arandığı, neyin bilerek aranmadığı, varsayılan kararlar ve
denenmeyenler `docs/surum-0.20.0.md`'dedir):

- **Yeni adres yalnız ikidir:** `GET /ara?q=…` (tam sayfa sonuç; JS'siz çalışır) ve `GET /api/ara?q=…`
  (öneriler; `{sorgu, sonuclar: [{tur, ad, yer, yol}], toplam, fazla}`, en çok 8 sonuç, 2 karakterden kısa
  sorguda veritabanına gitmez). İkisi de oturum ister ve `no-store` döner. Var olan adresler, uçlar, alan
  adları, `/api/durum`, şema ve ajan aynıdır. Arama menü öğesi değildir: menü üç küme ve tam on öğedir, `/ara`
  sayfasında hiçbir menü öğesi etkin değildir.
- **Dizinin TEK yeri `arama.py`'dir** (FastAPI'siz, saf) ve var olan tek tanımlardan TÜRER: sayfalar
  `web.py::MENU` + `MENU_ACIL`'den, sekmeler `bolum_serit.SERITLER`'den (başka bölüme giden `dis` sekme
  atlanır), süzgeçler `tahta_liste.SUZGECLER`'den, ayar bölümleri `ayar_bolumleri.BOLUMLER`'den, kısa yollar
  `ayar_bolumleri.BASKA_YERDE` + `arama.SIK_ISLER`'den. `arama.py`'ye sayfa, sekme ya da ayar adı yazılmaz
  (testi kaynakta arar). Elle yazılan tek liste `SIK_ISLER`'dir: var olan GET sayfasına giden kısa yol ve eş
  anlamlıları. Sabit dizin süreç başında bir kez kurulur (`web.py::ARAMA`) ve kurulurken kendini denetler.
- **Rol hedeften türer, elle yazılmaz:** `arama.yer_coz(yol)` hedef adresin hangi bölümde olduğunu (kırıntı)
  ve kime açık olduğunu menüden ve şeritlerden bulur; hedef yöneticiye özelse girdi de öyledir. Bölümü
  bulunamayan hedef `ValueError` verir (program açılmaz): sahipsiz girdi sessizce "herkese açık" olmaz.
  `SIK_ISLER`'deki açık `rol` yalnız daraltır. Süzme eşleştirmeden ÖNCE yapılır; sayılar süzülmüş kümedendir.
  Rolün göremeyeceği devingen girdi (gruplar) için sorgu da atılmaz. Arama yalnız görünümdür; yetki denetimi
  uçlardadır.
- **Devingen kısım dar ve önbelleksizdir:** onaylı tahtalar (ad, derslik, bina, kat, şubeler), yoklama açıksa
  etkin şubeler (şube defterine gider), yöneticide grup adları. İstek başına en çok dört SELECT; sayısı tahta,
  öğrenci ve grup sayısından bağımsızdır. Önbellek bilerek yoktur (tahta, grup ve öğrenci aktarımı gibi çok
  sayıda geçersizleşme noktası; bayat ad göstermektense dört sorgu). `sayfa()`'ya ve `/api/durum`'a hiçbir
  sorgu eklenmedi: kabuktaki kutu durağan HTML'dir.
- **Dizine girmeyenler bağlayıcıdır:** öğrenci adı ve numarası, öğretmen adı ve kodu, panel kullanıcı adı,
  USB anahtar etiketi, mazeret ve yoklama kaydı, duyuru başlığı/metni, acil şablonu, arıza açıklaması, sınav
  adı ve listesi, ders başlığı ve öğretmen programı (soru 75), tahtanın ağ adresi, makine adı, demirbaş
  numarası, envanter notu, onay bekleyen tahta, grup açıklaması, ayar değerleri. Bu tablolara arama yolundan
  sorgu gitmez (öğrenci tablosundan yalnız `DISTINCT sube`). Tahta adı ve şube adı girer.
- **Sorgu hiçbir yere yazılmaz:** işlem kaydı, günlük, tablo, çerez, tarayıcı deposu yok; "son aramalar"
  yok; sunucunun erişim günlüğü kapalıdır (testi bağlar); sayfa başlığına sorgu konmaz. JS'siz `GET /ara?q=`
  adresi tarayıcının kendi geçmişinde kalır (GET'in doğal sonucu; sürüm notunda yazılı).
- **Sonuçsuz notu sabittir:** sorguya göre değişmez (kişi adı aranınca "var ama gösterilmez" ipucu
  verilmez; testi karşılaştırır). Yalnız role göre bir satır eklenir ve o satır sayfa adı ya da adres
  taşımaz. Sonuçsuz sayfada sonuç satırı çizilmez.
- **Eşleştirme yalnız sunucudadır.** Metin ilkelleri `ayar_bolumleri`'ndekilerdir (`kucult`, `katla`,
  `sozcukler`, `samanlik`, `uyar`, `SORGU_EN_UZUN` = 60); ikinci harf haritası yoktur ve `panel.js`'e dizin,
  kural ya da harita kopyalanmaz. Kural: her sorgu sözcüğü dizindeki bir sözcüğün BAŞINDA geçer (sözcük
  ortası yok, yazım toleransı yok). Sıra: Türkçe harfle eşleşen → harf katlanınca eşleşen → yalnız ekli
  sözcükle eşleşen (`_ekli_uyar`: dizindeki en az dört harfli kök sorgu sözcüğünün başıysa ve artan kısım
  yalnız harfse; "pusulası" → "pusula"); içinde başlık öneki → başlık sözcüğü → anahtar sözcük; sonra tür
  sırası (sayfa, sekme, iş, süzgeç, ayar, şube, tahta, grup). Aynı hedef bir kez listelenir. "9/a", "9-a" ve
  "9a" aynı şubeyi ve tahtayı bulur (dizin tarafı genişletilir, sorgu tarafı değişmez). Ayarlar içi arama
  (`/ayarlar?ara=`) değişmedi; genel arama onun bulduğu her bölümü yöneticiye bulur (testi var).
- **Sonuç yalnız GET bağlantısıdır:** arama sonucundan komut, gönderim ya da indirme tetiklenmez; iş girdisi
  formun durduğu sayfaya götürür. Hedef site içi yoldur ("/" ile başlar, "//" ile başlamaz; sunucu dizini
  kurarken, `panel.js` bağlarken denetler). Vurgulama yoktur; metin şablonda kaçışlı, betikte `textContent`
  ile yazılır.
- **Kabuk:** kutu yan menüde Acil'in altında, gezinmenin üstündedir (`form.genel-ara`, düz `GET /ara`; gönder
  düğmesi yok, Enter gönderir). Çekmece kipinde aynı form çekmecenin içindedir ve üst çubukta `/ara`'ya giden
  büyüteç (`a.ust-ara`) vardır; açılır arama katmanı yoktur, alt çubuk değişmedi. Öneri listesi menünün
  İÇİNDE mutlak konumludur ve yüksekliği sınırlıdır (menü taşmayı kırpar). Combobox öznitelikleri şablonda
  yoktur, `panel.js` ekler (JS yokken yanlış rol duyurulmasın). `/ara` sayfasındaki kutu aynı kodla öneri
  verir (`aramaOneriKur`; iki arama alanı ayrı adlıdır).
- **Klavye:** yalnız `/` (Ctrl+K yok). Metin alanında, seçim listesinde, düzenlenebilir alanda, açık
  pencerede (`dialog`) ve değiştirici tuşla tetiklenmez. Sabit kipte kutuya odaklar; çekmece kipinde sayfadan
  AYIRMAZ, çekmeceyi açıp kutuya odaklar; `/ara` sayfasında sayfa kutusuna odaklar. Ok tuşları seçenek
  gezer (odak kutuda kalır), yazınca seçim sıfırlanır; Enter seçili öneriye, seçim yoksa sonuç sayfasına
  gider; Esc önce listeyi, sonra çekmeceyi kapatır.
- **Yer açan iki kabuk kuralı:** ≤ 26rem'de üst çubukta okul adı görsel olarak gizlidir (erişilebilir ad
  durur); kısa pencerede (≤ 40rem yükseklik, fare) menü satırı 2rem'dir (dokunmatikte 44 px kalır).
- Yeni varsayımlar §17 soru 91–101'dedir. Ders başlığı ve öğretmen bilgisi eklenmedi (soru 75 onaylanmadı).

## 12. Ders programı ve program kilidi

Panelde **Program** sayfası (menüde "Dönemlik" kümesinde) sekmelidir (sekmelerin tam listesi §11.1). Üstte bugünün şeridi (bugün,
şu anki ders ya da teneffüs, sunucu saati, program kilidinin durumu, boş ders uyarısı
sayısı) durur; aynı şerit pano başında da görünür. Program sunucu saatine
(Europe/Istanbul) göre işler; tahta saatine güvenilmez.

- **Zil saatleri.** 0.10.0'dan beri Tahta Kontrol'ün kendi zil düzenleyicisi vardır (§12.2):
  adlandırılmış çizelgeler, haftalık düzen ve tarihe özel çizelgeler; Okul Zili gerekmez. Okul
  Zili kullanan okul `ayarlar.json` dosyasını ya da `.okulzili` yedeğini yükler (Okul Zili sunucu
  bilgisayarında kuruluysa tek düğmeyle sabit yolundan salt okunur alınır); yalnız ders saatleri ve
  takvim (öğretim dönemi, ara tatiller, resmî tatiller, tarih kuralları) alınır, ses, okul adı,
  cihaz alanları okunmaz; önizlemeden sonra onaylanınca Okul Zili kaynaklı çizelgeler ve haftalık
  düzen kurulur, elle oluşturulan çizelgeler kalır. Okul Zili'ne hiçbir şey yazılmaz.
- **Derslik programı.** Hangi tahtada hangi gün hangi ders saatinde ders **olduğu**;
  öğretmen ve ders adı alınmaz (KVKK: amaçla sınırlı veri — kilit ve uyarı için dersliğin
  dolu olup olmadığı yeter). 0.10.0'dan beri içe aktarma sihirbazıyla (§12.3: aSc XML, şablon
  CSV/XLSX, yapay zekâ çıktısı; önizlemeli, eşlemeli, geri alınabilir) ya da tahta sayfasındaki
  haftalık ızgarayla girilir. Şube isteğe bağlıdır, yalnız panelde görünür. Programı
  girilmemiş tahta yalnız teneffüste kilitlenir ve boş ders uyarısı üretmez.
- **İkili eğitim** (16.11.2026 kararı). Sabahçı ve öğlenci devre ayrı zil çizelgesidir
  (Okul Zili'nin oturumu ya da elle üretimde ayrı devre adı); aynı tahtada sabah bir şube, öğle
  başka şube ders görebilir. Derslik programı ve boş ders uyarısı (gün, devre, ders no) anahtarıyla
  tutulur; program kilidi her tahtanın kendi derslerinden aralık hesaplar (devre geçişindeki boşluk
  20 dakikayı aşıyorsa "Öğle arası", aşmıyorsa "Teneffüs"). "Dersi olmayan saatte de kilitle"
  kapalıyken bütün devrelerin dersleri dolu sayılır (yalnız teneffüs kilitlenir). Bilinen sınır:
  iki devrenin dersleri zamanda çakışırsa çakışan aralıkta teneffüs kilidi verilmez (açık kalmak
  yeğlenir); bir şubenin aynı gün iki devrede dersi varsa yoklamada ders saati serbest seçilir.
- **Program kilidi** (varsayılan kapalı). Teneffüste, öğle arasında ve (istenirse)
  dersliğin boş olduğu ders saatlerinde ders bitiminden `gecikme` dakika sonra tahtaya
  bir kez kilit gider; aralığın bitimine 3 dakikadan az kaldıysa gitmez. Kilit **süreli**
  verilir: süre sunucuda, komut tahtaya inerken hesaplanır; tahta kendi monotonik
  saatiyle sayar ve derse girilecek saatte **sunucu kapalı olsa da** kendiliğinden açılır
  (kural 3; ayrıca 90 sn sonra kodsuz açma düğmesi aynen sürer). Kilit ekranında yalnız
  neden ve açılış saati yazar ("Teneffüs · Tahta 10:40'ta açılır."); şube, ders,
  öğretmen yazılmaz. Öğretmen ortak kodla açarsa o aralıkta yeniden kilitlenmez.
  Yeniden başlatılan tahtada program kilidi geri yüklenmez (süresi bilinmez; açık
  kalmak döngüsel kilit/açmadan iyidir). Komut ömrü 120 sn'dir.
- **Yetenek.** Program kilidi yalnız `durum.yetenekler` içinde `program_kilidi` bildiren
  tahtaya verilir. Eski ajan `kilitle`'nin verisini bilmez, süresiz kilitler ve sonraki
  açma idarenin kilidini de açardı. Panelde böyle tahtalar "Ajan güncellenmeli" diye
  görünür.
- **Askı.** Program kilidi şu durumlarda verilmez ve program kaynaklı kilitli tahtaya hemen
  açma gider: tahta muafsa (kütüphane, öğretmenler odası), istisna aralığındaysa, Okul
  Zili'nde planlanmış sınav penceresindeyse, gün tatilse, acil yayın sürüyorsa, kural
  kapatılınca ya da zil saatleri silinince. İstisna tarih-saat aralıklıdır (bütün ya da
  seçili tahtalar, en çok 400 gün); pano ve Program şeridinde "1 saat / bugün durdur"
  kısayolu vardır. İstisnayı idareci de ekleyip iptal edebilir; kuralları, zil saatlerini
  ve derslik programını yalnız yönetici değiştirir.
- **Açma yedeği.** Asıl açma tahtadaki süredir; sunucu, aralığı bittiği hâlde program
  kaynaklı kilitli görünen tahtaya en çok 5 dakikada bir açma komutu verir (saat kayması
  ve istisna için).
- **Boş ders uyarısı** (0.8.0'dan beri varsayılan açık; yöneticinin önceden kaydettiği ayar göçle
  değişmez). Derslik programında dersi olan tahta, ders
  başladıktan sonra eşik süre (5–30 dk) boyunca kesintisiz kapalı, program kilidinde ya da
  oturumsuz kalırsa panelde uyarı çıkar; idarenin bilerek kilitlediği tahta uyarı vermez.
  Tahta sonra kullanılırsa uyarı silinmez, "10:14'te kullanılmaya başlandı" diye kapanır.
  Uyarı tahtanın kullanılıp kullanılmadığını gösterir, dersin işlenip işlenmediğini değil;
  öğretmen adı tutulmaz, işlem kaydına yazılmaz, dışa aktarılmaz (yazdırılabilir), tahtada
  görünmez ve **geçmişiyle** öğretim yılı bitiş tarihine kadar saklanır (§14 "Saklama ve imha";
  silmede `secure_delete` ve WAL budama). Uyarılar sekmesi rapordur: tarih aralığı (en çok 400
  gün), tahta/derslik ve ders saati süzgeci, tahtaya ve ders saatine göre sayılar; kişi adı yoktur
  ("görüldü" yalnız saattir, işaretleyen yalnız işlem kaydındadır). Birden çok günlük ya da süzgeçli
  görüntüleme işlem kaydına yalnız tarih aralığı ve süzgecin varlığıyla düşer. Öğretmenlerin önceden
  bilgilendirilmesi okul idaresinin sorumluluğundadır. Sunucu yeniden başlarsa o
  dersin uyarısı geç ya da hiç üretilmez (yanlış uyarı yerine eksik uyarı).
- **Sonraya bırakılanlar** (göç gerektirmez): boş ders uyarısında "tahtaya dokunulmamışsa da
  uyar" ölçütü. Ortak hesapta oturum temizliği §12.1'dedir (K7, 0.8.0).

### 12.1 Oturum temizliği (K7, 0.8.0)

Ortak hesapla açılan tahtada bir öğretmenin tarayıcıda açık bıraktığı e-posta ya da okul sistemi
oturumu, sonraki kullanıcıya açık kalmasın diye gün sonunda **hafif** bir temizlik yapılır.
Silme değil, oturum kapatmadır: amaç sonraki kullanıcının önceki oturuma girememesidir.

- **Ayar** (Ayarlar › Oturum temizliği, `ayar.oturum_temizligi`, yalnız yönetici): varsayılan
  **kapalı**. Zaman: otomatik kapatma saatlerinin her birinden 5 dk önce (otomatik kapatma kapalıysa
  temizlik yapılmaz ve Ayarlar uyarır), günün son dersi bittikten 10 dk sonra (ikili eğitimde son
  devrenin sonu; tatil ve dersiz günde yok) ya da belirli bir saat. Yalnız hafta içi.
- **Zamanlayıcı** (`temizlik.zamanlayici`, 20 sn'lik turda `oturum_temizligi`): zamanı gelen an için
  okul genelinde bir kez (`program_isaret`, tahta 0), yalnız o an çevrimiçi ve `temizlik` yeteneği
  bildiren tahtalara `temizlik` komutu verir. Acil yayın sürerken hiçbirine, sınav penceresindeki
  tahtaya verilmez. **Kaçan iş sonradan çalışmaz:** zamanından sonraki 4 dk içinde sunucu
  çalışmıyorsa o günün temizliği yapılmaz; komut ömrü 2 dk'dır (`KOMUT_OMRU["temizlik"]`), sonradan
  açılan tahta eski temizliği almaz. Her tur işlem kaydına tek satır düşer (tahta sayısı, eski ajan
  ve sınavdaki tahta sayısı).
- **Elle:** tahta sayfasındaki "Şimdi temizle…" (onay dialoglu; yönetici ve idareci; ayar kapalı olsa
  da). Panodaki toplu işlem ucu bu komutu kabul etmez (yetenek denetimi yalnız tahta ucunda).
  Tahta sayfası son sonucu (komut geçmişinden) ve süren temizliği gösterir.
- **Ajan:** yalnız **ortak hesap** sınıflarında (`ogretmen`, `ogrenci`; sabit
  `temizlik.TEMIZLENEBILIR_HESAPLAR`; sunucunun listesi bunu daraltır, genişletemez). `etapadmin`,
  kişisel hesap ve root **hiçbir koşulda** temizlenmez. Acil yayın, sınav ekranı ya da açık ders
  yoklaması varsa atlanır. Kullanılan tahtada (ekran var, kilitli değil) önce kapatma uyarısı
  sayfasının diliyle 60 sn geri sayımlı uyarı ve "Vazgeç" çıkar; kilitli ya da ekransız tahtada
  uyarısızdır. Geri sayımda acil yayın gelirse temizlik iptal edilir. Kapatma uyarısı ekrandayken
  (öncelik kapatma > temizlik) temizlik geri sayımı durur ve kapatma kalkınca 60 sn baştan gösterilir;
  kapatma uyarısındaki "Vazgeç" bekleyen temizliği de iptal eder (temizlik görülmeden çalışmaz). Adımlar:
  1. **Pencereler:** oturumdaki ekran yardımcısı ayrı bir süreçte (`python3 -m tahta_ajan.temizlik
     pencereler`) görev çubuğunda görünen NORMAL/DIALOG pencerelere EWMH `_NET_CLOSE_WINDOW` gönderir
     (libX11, ctypes; wmctrl/xdotool varsayılmaz). Kibar kapatmadır: kaydedilmemiş belgesi olan
     uygulama soru sorar ve açık kalır. Masaüstü, panel, ekran klavyesi gibi görev çubuğu dışı
     pencereler, pid'i bilinmeyen pencere ve ekran yardımcısının kendisi atlanır. Wayland'de yapılmaz.
     Ekran yardımcısı her oturumda (etapadmin ve kişisel hesaplar dahil) başladığı için istek yalnız
     **temizlenen oturumun kullanıcı kimliğine** ait yardımcıya gider: servis bağlantının sahibini
     çekirdekten (`/proc/net/tcp`, uid sütunu) okur, yardımcının beyanına güvenmez; yardımcı da
     kimlik kendisininkiyle eşleşmezse hiçbir pencereye dokunmaz. Eşleşen yardımcı yoksa adım atlanır.
  2. **Tarayıcı süreçleri:** yalnız o hesabın ve yalnız tarayıcı adlı süreçler (`TARAYICI_SURECLERI`):
     önce 5 sn kendiliğinden kapanması beklenir, sonra SIGTERM, 10 sn sonra SIGKILL. Kapanmayan
     tarayıcının verisine dokunulmaz. Tarayıcı dışında hiçbir süreç sonlandırılmaz.
  3. **Tarayıcı verisi:** Firefox, Chromium, Chrome, Yandex, Opera, Brave, Vivaldi, Edge profillerinde
     (Flatpak yolları dahil) YALNIZ çerez ve oturum dosyaları: Firefox `cookies.sqlite*`,
     `sessionstore.jsonlz4`, `sessionstore.js`, `sessionstore.bak`, `sessionstore-backups/` içindeki
     dosyalar; Chromium ailesi (`Default`, `Profile N`) `Cookies`, `Cookies-journal`,
     `Network/Cookies*`, `Current Session`, `Current Tabs`, `Last Session`, `Last Tabs`, `Sessions/` ve
     `Session Storage/` içindeki dosyalar.
- **Dokunulmayanlar:** geçmiş ve yer imleri (`places.sqlite`, `History`, `Bookmarks`), kayıtlı
  parolalar (`logins.json`, `key4.db`, `Login Data`), form ve otomatik doldurma (`formhistory.sqlite`,
  `Web Data`), site depolaması (`webappsstore.sqlite`, `storage/`, `Local Storage/`, `IndexedDB/`;
  web tabanlı çizim uygulamaları çalışmayı burada tutabilir), uzantılar, ayarlar ve ev dizinindeki
  bütün dosyalar (İndirilenler, Masaüstü, Belgeler). Bunun bedeli: bilgisini yerel depolamada tutan
  bir site oturumu açık kalabilir (saha belgesinde doğrulanacak).
- **Korumalar:** tarayıcı adımı servisin içinde değil, oturum sahibinin kimliğiyle (root yetkisi
  düşürülerek, `subprocess` `user=`) kök dizinde başlatılan ayrı süreçte çalışır; bu süreç root
  olarak çalıştırılırsa reddeder. Ev dizini mutlak, sembolik bağ içermeyen gerçek dizin olmalıdır;
  her dizin `O_NOFOLLOW | O_DIRECTORY` ile dosya tanıtıcısı olarak açılır ve listeleme, denetim ve
  silme o tanıtıcıya göre (`dir_fd`) yapılır: denetimden sonra bir dizini sembolik bağla değiştirmek
  silmeyi başka yere (ör. Belgeler) yöneltemez; sembolik bağ dizin sayılmaz ve izlenmez; beyaz listedeki ad
  sembolik bağsa silinmez (bağın kendisi de); dizinlerde alt dizine inilmez, dizinin kendisi kalır.
  Her adımın hatası sessizce atlanır ve rapora sayı olarak girer.
- **Rapor** (komutun sonucu, işlem kaydı "Oturum temizliği sonucu"): yalnız sayılar ve adım
  sonuçları, ör. "Tamamlandı · Pencereler: 2 pencereye kapatma istendi · Tarayıcı: 1 tarayıcı süreci
  kapatıldı, Firefox 1 profil, 5 çerez/oturum dosyası silindi". Kullanıcı adı, ev dizini, profil
  adı, dosya adı ve pencere başlığı gönderilmez (kural 6). Sonuç komut "iletildi" durumundayken
  temizlik bitince ertelenmiş olarak gider; tahta temizlik sırasında yeniden başlarsa komut
  "Tahtaya iletildi"de kalır.
- **Benzetim:** `TAHTA_AJAN_BENZETIM=1` iken hiçbir pencereye istek gitmez, süreç sonlandırılmaz,
  dosya silinmez; rapor ne yapılacağını "kapatılacak/silinecek" diye sayar ve "BENZETİM" der.
- **Geriye uyum:** eski ajan `temizlik` yeteneği bildirmediği için komut almaz (panelde "ajan
  güncellenmeli"); eski sunucu yeni ajana bu komutu hiç vermez. Eski ekran yardımcısı uyarıyı
  göstermez ama servis sürüm farkında yardımcıyı yeniden başlatır; pencere yanıtı 15 sn içinde
  gelmezse o adım "atlandı" olur.

### 12.2 Zil düzenleyici (0.10.0)

Okul Zili'nin "gün programı + oturum + tarih kuralı" üçlüsü Tahta Kontrol'de **çizelge + devre +
haftalık düzen + tarihe özel çizelge** olarak tutulur (GOCLER 8. öğe, `user_version` 8: `zil_cizelgesi`, `zil_cizelge_ders`,
`zil_haftalik`, `zil_tarihli`). Zil sesi, öğrenci zili, blok düzeni, tören ve anons alınmaz: Tahta
Kontrol zil çalmaz, yalnız ders aralığını bilmesi gerekir.

- **Çizelge** adlandırılmış bir günün ders akışıdır ("Normal gün", "Cuma", "Kısa gün"); bir ya da iki
  devre (`normal`, ya da `sabah` + `ogle`; taşınan özel kimlikler korunur). Ders numarası elle
  girilmez, devre içinde başlangıç saatine göre kendiliğinden verilir. Teneffüs ve öğle arası satır
  değildir, iki dersin arasındaki boşluktur (≤ 20 dk teneffüs). Gerekçe: "Pzt–Per aynı, Cuma farklı"
  en sık durumdur; tek çizelgeyi düzeltmek atandığı bütün günleri düzeltir.
- **`ders_saati` türetilmiş tablodur:** haftalık düzen ya da bir çizelge her değiştiğinde atanan
  çizelgelerden yeniden yazılır. Böylece derslik programı, tahta ızgarası, kilit, yoklama ve boş ders
  uyarısı değişmeden çalışır. Mevcut zil saatleri yükseltmede bir kez çizelgelere taşınır (aynı
  imzalı günler tek çizelge, "Ders saatleri · Pzt–Per"); taşıma sonrası `ders_saati` birebir aynıdır.
- **Düzenleme:** "Hızlı oluştur" (ilk ders, ders sayısı, süre, teneffüs, uzun ara) satırları üretir
  ama kaydetmez; öğle devresinin ilk dersi boşsa sabahın son dersinden 20 dk sonrası (5'e yuvarlanır)
  önerilir. Tablo satır satır düzeltilir; JS'siz de çalışır (her devre sonunda 3 boş satır, sıralama
  sunucuda), JS varken "Ders ekle"/"Araya ekle" ve canlı numara/ara hesabı vardır. Hata ya da taslak
  yönlendirmeyle kaybolmaz: sayfa girilen değerlerle yeniden çizilir. Devreler arası saat çakışması
  **uyarıdır**, kaydı engellemez (aynı devre içindeki çakışma hatadır).
- **Günün planı (öncelik):** takvim tatili (Okul Zili `tatil` kuralı, dönem dışı, ara/resmî tatil) >
  **tarihe özel çizelge** > Okul Zili'nin diğer tarih kuralları > haftalık düzen. Tatil hiçbir zaman
  yerel kayıtla ezilmez (uzun "şu tarihten itibaren" aralığı resmî tatili derse çevirmesin). Tek giriş
  noktası `program.gun_plani(b, tarih)`. Tarihe özel çizelgeyi yalnız yönetici ekler; aynı günlere
  düşen iki yerel kayıt olmaz. Takvimi olmayan okul tatilleri "Ders yok" tarihe özel çizelge olarak girer.
- **Yürürlük hemen:** kayıt işlemi bitince `ders_saati` yeniden yazılır, zamanlayıcı en geç 20 sn içinde
  yeni planla çalışır. Bugünün planı değiştiyse ve okul saatindeysek program kaynaklı kilitli tahtalar
  hemen açılır, sonraki aralıktan itibaren yeni saatlerle kilitlenir. İleri tarihli değişiklik için
  tarihe özel çizelge vardır (bekleyen sürüm tutulmaz).
- **Numara kayması:** kullanılan bir çizelgede bir devrenin ders sayısı değişiyor ve o devrede derslik
  programı varsa kayıt ayrıca onay ister ("Anladım, kaydet"); artık olmayan ders saatine bağlı derslik
  programı satırları bugünkü yetim mekanizmasıyla görünür. Yoklama kayıtları değiştirilmez.
- **Önizleme:** günün zaman çizgisi sunucuda çizilen satır içi SVG'dir (konumlar öznitelikle, CSP'ye
  uygun); asıl erişilebilir biçim yanındaki metin listesidir. "Günü önizle" herhangi bir tarihin
  planını ve kaynağını gösterir. Çizelgeler CSV olarak dışa/içe aktarılır (içe aktarım taslaktır).
- **Ajan değişmez:** tahta yalnız süreli `kilitle`/`kilit_ac` alır; komut biçimi ve yetenekler aynıdır.
- **Devre uyuşmazlığı (0.10.0 düzeltmesi):** günün çizelgesindeki devreler derslik programındaki devrelerle
  hiç kesişmiyorsa (ör. ikili okulda "Tek devre" ile yapılmış kısa gün) derslik programı o güne uygulanamaz;
  tahta programsız sayılır (yalnız teneffüs kilidi, boş saat kilidi ve boş ders uyarısı yok). Eskiden tahta
  ders sürerken bütün gün "ders yok" diye kilitleniyordu. Tarihe özel çizelge eklenirken uyarı çıkar.
- **Haftalık düzen boşken** tarihe özel çizelge yine o günün planını verir; kilit, açılışta kilit ve
  temizlik de `gun_plani`'yi okur (eskiden `ders_saati` boşsa erken dönülüyordu).
- **Telafi (bilinen sınır):** tarihe özel çizelge derslik programını **kendi hafta gününden** eşler
  (`program_gunu` = takvim günü). Cumartesi'ye "Pazartesi telafisi" girilirse zil saatleri gelir ama
  Pazartesi'nin derslik programı uygulanmaz (tahtalar programsız sayılır, açık kalır). Telafi için Okul
  Zili'nin telafi kuralı ya da program istisnası kullanılır; `zil_tarihli`'ye isteğe bağlı "hangi günün
  derslik programı" sütunu sonraki sürüme bırakıldı.

### 12.3 Ders programını içe aktarma (0.10.0)

Program › Derslik programları › "Ders programını içe aktar" sihirbazı (yalnız yönetici; önce zil
saatleri tanımlı olmalı; 0.21.0'dan beri aSc dosyası zilsiz de yüklenir). Adımlar: kaynak → eşleme → önizleme ve onay. GOCLER 9. öğe (`user_version` 9): `program_eslesme`
(hatırlanan eşlemeler), `program_surum` (geri alma).

- **Kaynaklar:** aSc Timetables XML (0.10.0–0.20.0'da "deneme"di; 0.21.0'da gerçek dosyayla doğrulandı, aşağıda; yalnız sınıf, derslik,
  gün, ders saati öznitelikleri okunur, öğretmen ve ders adı bölümleri hiç okunmaz; DTD/varlık reddi,
  boyut/derinlik sınırları, `guvenli_xml.py`), Tahta Kontrol şablonu (CSV/XLSX/XLS, sürüm 2: derslik
  boşsa şubenin tahtası), **yapay zekâ ile dönüştür** (hazır istem + KVKK uyarısı; kullanıcı kendi
  aracında çalıştırır, Tahta Kontrol hiçbir yapay zekâ hizmetine bağlanmaz; çıktı güvenilmeyen girdi sayılır)
  ve elle giriş (tahta sayfası). 0.12.0'dan beri beşinci kaynak **e-Okul "Haftalık Ders Programları"
  raporu** (OOK11002_R01, .XLS; §12.4).
- **Eşleme:** derslik → tahta, sınıf → şube, aSc ders saati → (devre, ders no), şube → tahta; onayda
  hatırlanır. İkili eğitimde dosyanın devresi saatlerden ya da soruyla belirlenir.
- **Kapsam:** onayda yalnız içe aktarımda geçen (tahta, devre) çiftlerinin satırları değişir; sabahçı
  programı yüklemek öğlenci satırlarını silmez. Dosyada geçmeyen tahtalar ancak işaretlenirse temizlenir.
  Hatalı satırlar atlanır; satırların çoğu okunamadıysa ek onay istenir.
- **Geri alma:** her onaydan ve geri yüklemeden önce bütün derslik programı saklanır (en yeni 10 sürüm,
  yalnız tahta·gün·devre·ders·şube); "Önceki programlar"dan geri yüklenir. İşlem kaydına yalnız biçim
  ve sayılar yazılır. Eski `/program/derslik/yukle` ve `/onayla` uçları sihirbaza yönlendirir; bir
  sürüm sonra silinir.

**aSc Timetables 2012 XML (0.21.0; talep 5, kullanıcının bildirdiği sorunlar).** Okulda 0.20.0 ile yapılan
aktarımda üç sorun görüldü: ikili eğitimde öğle dersleri sabah devresine yazıldı, "9/I" ile "9/İ" tek şube
sayıldı, tahtalar aynı adı taşıdığı için derslik eşlemesi körlemesine yapıldı. Yol bir okulun gerçek dosyasıyla
doğrulandı (dosya depoya girmez) ve "deneme"/"Sınanıyor" etiketi kalktı. Doğrulanan dosya biçimi şudur: gün
maskesi Pazartesi'den başlar; blok derste de her ders saati ayrı karttır; `class@classroomids` sınıfın ana
dersliğidir. aSc dosyası artık zil saatleri tanımlanmadan da yüklenir (e-Okul ve şablon yolu yine zil ister).

- **Devre eşlemesi** (`program_aktar.asc_devre_gruplari`; ders numarası devre başınadır, kural 25):
  - Ders saatleri önce adlarındaki önekle gruplanır: "S1…S8" ve "Ö1…Ö8"de önek devre, sayı devre içindeki
    ders numarasıdır.
  - Önek yoksa iki parçalı bölme aranır. Bölmenin kabulü için sınıfların en az %90'ı tek parçada kalmalı ve
    tek parçadaki sınıflar o parçanın saatlerinin ortalama en az %60'ını kullanmalıdır (`DEVRE_HAPSI_ORANI`,
    `DEVRE_KAPSAMA`). `breaks` bölümünden yalnız saatler okunur ve yalnız eşitliği bozar.
  - Hiçbiri tutmazsa tek grup kalır (eski davranış). Başlangıç saati olmayan ders saati gruplamayı kapatmaz,
    ayrı tutulur.
  - Her grup bir zil devresine eşlenir. Seçim önce gelir, sonra hatırlanan; devre sayıları eşitse başlangıç
    sırası, değilse ilk dersin saati ±5 dk; o da yoksa eşleme ekranında soru sorulur.
  - Otomatik bulunan saat ve devre eşlemeleri **hatırlanmaz**; yalnız elle seçilen hatırlanır, çünkü zil
    değişince bayat kalıyorlardı. 0.20.0'ın hatırladığı aSc saat eşlemeleri göçte bir kez silinir.
- **Şube anahtarı:** kanonik şubedir (`metin.sube_duzelt`). Harf katlama (`katla`) şube anahtarı olarak
  kullanılmaz; kullanılırsa I/İ birleşir.
- **Zil önerisi** (`asc_zil_hazirla`/`asc_zil_yaz`; `POST /program/aktar/asc/zil`, onaylı):
  - Zil yoksa ya da dosyanın saatleri zile uymuyorsa dosyadaki saatlerden çizelge önerilir. Uymama durumu
    yalnız ikili eğitimli dosyada ele alınır; tek gruplu dosyada öneri yalnız zil yokken ya da ders saati
    eşlenemiyorsa çıkar.
  - Öneri `cizelge` yoluyla yazılır, kaynağı "aSc Timetables" olur.
  - Dosyadaki saatlerde teneffüs olmayabileceği için öneri onay kutusu ve uyarıyla çıkar.
- **Tahta eşlemesi:**
  - Seçenekler "No {id} · {ad} · {derslik}" biçimindedir (`tahta_etiketi`; numara §4'tekiyle aynıdır). Aynı
    adlı tahta varsa uyarı çıkar.
  - Derslik alanı ya da adı tutmazsa ikinci aday rakam kümesidir (`metin.rakam_anahtari`: "DERSLİK-101" ↔
    "101"). Bu aday yalnız dosyada o rakamı taşıyan tek derslik ve sistemde tek tahta varsa kullanılır.
    Tahtanın adı ancak baştan sona numaraysa aday sayılır. Rakam eşleşmesi "Numarasından öneri" diye
    gösterilir ve hatırlanmaz.
- **Hatırlanan eşleşmeleri unutma** (`POST /program/aktar/unut`, onaylı): o kaynağın (asc | eokul | tablo)
  bütün hatırlanan eşleşmelerini siler. Derslik programı değişmez; işlem kaydına kaynak ve sayı yazılır.
- **Tahtaların şube bilgisi** (onayda isteğe bağlı kutu, `subeleri_guncelle=1`, işaretsiz gelir; yalnız aSc):
  - Tahtanın şubeleri, ana dersliği o tahtaya eşlenen sınıflardan **tamamen** yeniden yazılır.
  - Hiç sınıfı düşmeyen tahtanın (ör. atölye) şubeleri silinmez.
  - Derslik alanı yalnız boşsa ve tahtaya tek aSc dersliği eşlendiyse yazılır.
  - Program aynıyken de tek başına onaylanabilir.
  - Eski ve yeni değerler `program_surum.tahta_json`'da saklanır. "Önceki programlar"dan geri yükleme yalnız o
    onaydan beri değişmemiş tahtalarda geri yazar; sonradan elle girilen değer korunur.
- **Göç** (GOCLER'e tek öğe): `program_eslesme`'den aSc saat eşlemeleri silinir ve
  `program_surum.tahta_json` eklenir.

Gerçek dosyayla yapılan yerel denemede (uydurma tahtalar, çıktıda yalnız sayı) zil dosyayla aynıyken 1820
satır çıktı (sabah 894, öğle 926); 9/I ve 9/İ ayrı kaldı. Zil yokken iki devreli öneri onaylandı, sonra yine
1820 satır çıktı. Varsayılan kararlar §17 soru 106–112'dedir.

**"Dersleri sınıfın kendi dersliğinde de say" (0.24.0; kullanıcı isteği 04.12.2026, yalnız aSc).** Kullanıcı
"sınıfın bütün programı derslikteymiş gibi ele alma seçeneği" istedi. Yorum (soru 166, varsayıldı): aSc'de başka
bir dersliğe (laboratuvar, spor salonu) yazılmış ders, kartın dersliğine EK OLARAK derse giren her sınıfın kendi
dersliğindeki tahtaya da yazılsın. Varsayılan kapalıdır; kapalıyken çıktı 0.23.0 ile birebir aynıdır.

- **Kendi derslik:** `class@classroomids` TEK derslikse odur; dersliği olmayan ya da çok derslikli sınıf için ek
  yerleşim üretilmez. Yeni öznitelik okunmaz (`ASC_IZINLI`/`ASC_ATLA` değişmedi; kural 30).
- **Ek yerleşim** (`asc_ara`): derse giren her sınıf için (classids + groupids → classid), ana dersliği kartın
  çözülen derslikleri arasında değilse `{"d": ana derslik, "s": [yalnız o sınıf], "g", "p", "n", "ek": 1}`. Ek
  yerleşimler `ara`'nın SONUNA eklenir.
- **Yazım** (`esle`): ek yerleşim asıl yerleşimlerden sonra işlenir ve dolu ders saatini EZMEZ (dosya sırasından
  bağımsız). Aynı şube zaten yazılıysa bir şey olmaz; başka şube yazılıysa o kalır ve çakışma uyarısı sayılmaz.
  Sayaçlar (hepsi TEKİL ders saati; bölünmüş grubun iki kartı bir sayılır): `ek_yazilan` ve `ek_dolu` (tahta, ders
  saati), `ek_birlesik` (tahta, ders saati; dolu satırı bu sınıfı da içeren birleşik asıl kart yazmış: ilk şube yazılı
  kalır, "başka sınıfın dersi" sayılmaz), `ek_tahtasiz` (ana derslik, ders saati). Ek yerleşim `hatalar`, `atlanan`,
  `eslesmeyen_saat` ve `yerlesim_sayisi`'na girmez (çok hata oranı asıl kartlardan hesaplanır). Birleşik derste ilk
  olmayan sınıf o saatte kendi tahtasında ön seçilmez ve programsız görünür (seçenek kapalıyken de böyle; birleşik
  derste kendi şubesini yazmak "dolu saat ezilmez" kuralını değiştirir, kullanıcı kararıdır).
- **Form:** eşleme adımında `fieldset#kendi-derslik`; kutu `kendi_derslik=1`, nöbetçi `kendi_derslik_formu=1`
  (nöbetçi yoksa kutu okunmaz: eksik gövde ya da eski sekme seçeneği ne açar ne kapatır). Seçenek açılınca
  eşleme listesine tahtası bulunamayan yeni bir derslik geldiyse önizleme yerine bir kez eşleme adımına dönülür.
  Önizlemede `p#kendi-derslik-ozet` sayıları yazar.
- **Hatırlama:** onayda `program_eslesme`'ye (kaynak `asc`, tür `secenek`, anahtar `kendi_derslik`, değer `1`)
  yazılır; kapalı onay satırı SİLER (kapalı = satır yok). `hatirlanan_sayisi` bu satırı saymaz;
  `hatirlananlari_unut` siler ama dönen sayı yalnız eşleşmedir. Öncelik: oturumdaki seçim > hatırlanan > kapalı.
  `aktar_unut` hatırlanan seçeneği unuturken önizleme kaydındaki oturum seçimini (`secimler["kendi_derslik"]`) de
  siler (form "kapalıya döner" der); seçenek hatırlanmıyorsa bu oturumdaki kutuya dokunmaz (soru 176).
- **Fark, sürüm, geri yükleme:** ayrı kod yoktur; ek satırlar var olan yoldan geçer.
- **Yan etkiler** (seçenek `tahta_ders`'e satır ekler): program kilidi o saati dersli sayar (kendi tahtası
  kilitlenmez); boş ders uyarısı sınıf laboratuvardayken kapalı/kilitli/oturumsuz duran kendi tahtası için de
  üretilir; yoklama önerisi kendi tahtasında o şubeyi önerir; açılışta kilit ve sınav eşleşme önerisi o saati
  dersli sayar; günlük yoklamada laboratuvarın tahtası eşlenmemişse ya da birleşik derste ilk olmayan sınıfta o saat
  şubenin programına girer ("alınmadı" sayılabilir); sınıf başkanı anahtarının oda kısıtı (§14.3) şube bilgisi BOŞ olan kendi derslik tahtasında
  laboratuvar saatinde de tutar (şube bilgisi dolu tahtada başkan o saatte zaten yazabiliyordu: `tahta.subeler`
  koşulu dersin yerine bakmaz; soru 172). Kilit ekranı gün programı (§12.5) `tahta_ders`'i okumaz, etkilenmez.

Gerçek aSc dosyasıyla denenmedi (yalnız uydurma XML). Varsayılan kararlar §17 soru 166–172 ve 176.

### 12.4 e-Okul "Haftalık Ders Programları" raporu (0.12.0)

Kullanıcının verdiği gerçek bir örnekten (ikili eğitimli bir lise; dosya depoda YOKTUR, testler uydurma
matrisle çalışır) gözlenen yerleşim: tek sayfa; ilk satırda gün başlıkları (Pazartesi–Cuma, "ÇARSAMBA"
gibi Ş'siz yazım olabilir; Türkçe katlamayla eşlenir); sonra şube blokları art arda — blok başlığı yok,
**şube adı raporda hiç yok**. Satır = ders saati: 1. sütun ders no, 2. sütun "13:30-14:05", gün
sütunlarında hücre ("DERS ADI\nÖĞRETMEN", seçmelide "SEÇMELİ DERS\nÖĞRETMEN - DERS"; boş = ders yok).
Ders no 1'e (ya da öncekine eşit/küçüğe) dönünce yeni blok; ders no'suz satırlar (altbilgi) atlanır.
Derslik yoktur. Şube adı ve sırası yalnız raporun PDF'indedir ("9. Sınıf / A Şubesi"; düzey artan, harf
Türk abecesiyle … H, I, İ, J …); bu derslik aktarımında PDF ayrıştırılmaz, kullanıcı gözle doğrular.
(0.13.0'dan beri ayrı öğretmen programı yolunda PDF `pypdf` ile okunur; yalnız şube başlığı ve sıra
doğrulaması için, §12.5. Derslik aktarımı PDF'i yine reddeder.)

- **Okuma** (`eokul_program.py`, saf): ilk baytlardan OLE2 → `eokul.xls_oku` (xlrd; her hata Türkçe
  iletiye döner), ZIP → `xlsx.oku`, PDF ve diğerleri Türkçe ret. 2 MB, 5000 satır, 300 blok sınırı; T.C.
  kimlik numarasına benzeyen hücre varsa dosya reddedilir (işlem kaydına yalnız "reddedildi"). Dosya diske
  yazılmaz (`bellekte_form`), saklanmaz; yalnız SHA-256 özeti.
- **KVKK:** hücreden yalnız "dolu mu" alınır. Öğretmen adı (hücrenin ikinci ve sonraki satırları) hiç
  saklanmaz, gösterilmez. Ders adı programa girmez; tek istisna eşleme ekranında blokları tanımaya yardım
  eden blok başına en çok 3 ipucu ("Pzt 1: MATEMATİK", iki satırlı hücrenin İLK satırı; tek satırlı
  hücreden ipucu alınmaz). İpucu yalnız önizleme kaydında durur ve önizlemeyle (30 dk, onay, vazgeç) silinir.
- **Devre:** bloklar ilk dersin başlangıcına göre (±5 dk) gruplanır; grup, zil çizelgesindeki devreye
  ilk dersin başlangıcı ±5 dk tutan ve en çok dersi tutan devre olarak eşlenir. Zil çizelgesi yoksa ya da
  bir grup hiçbir devreye uymuyorsa (ya da bazı dersleri 5 dk'dan çok farklıysa) eşleme adımında **"Bu
  rapordaki saatlerden zil çizelgesi oluştur"** önerilir: tek grup → Normal, iki grup → Sabah + Öğleden
  sonra (zil çizelgesinde aynı sayıda devre varsa onların kimlik ve adları korunur; yoksa mevcut derslik
  programı yetim kalabilir). Onay kutusunun üstünde kuru çalıştırmayla etkisi gösterilir
  (`eokul_program.zil_etkisi`): o günlerin şu anki çizelgeleri (yeni çizelge yerlerini alır) ve karşılığı
  kalmayacak derslik programı satırı sayısı. Zil uyuyor da yalnız bazı ders saatleri ±5 dk'dan çok farklıysa
  bloklar yine yazılır; farklı dersler uyarıda listelenir, öneri ikincil kalır. İkiden çok başlangıç grubu
  varsa öneri yapılmaz, nedeni yazılır ve zil düzenleyicisine yönlendirilir. Ayrı onay kutusuyla `zil_cizelgesi` (kaynak `eokul`, ad "e-Okul · Pzt–Cum") yazılır ve haftalık
  düzende rapordaki günlere atanır; başka günler ve mevcut çizelgeler değişmez; zil yazımının bütün
  etkileri (`panel_cizelge.Etki`: bugünün planı değiştiyse program kilitleri açılır, yetim uyarısı) geçerlidir.
  Raporda her gün aynı saat yazar; farklı saatli gün (ör. Cuma) sonra zil düzenleyicisinde ayarlanır.
  Hiçbir devreye uymayan grubun blokları yazılmaz (uyarı). Rapor zil çizelgesi yokken de yüklenebilir
  (diğer kaynaklar zil ister).
- **Şube eşlemesi zorunlu adımdır:** bloklar sırayla listelenir (blok no, devre ve saat, dolu ders sayısı,
  ipucu); her blok için şube yazılır/seçilir (boş = atla). Öneri sırası: bu oturumda seçilen > yapıştırılan
  sıralı şube listesi ("9/A, 9/B…", satır satır ya da PDF başlıkları "AL - 9. Sınıf / A Şubesi";
  `metin.sube_duzelt`) > önceki onayda hatırlanan (`program_eslesme` `tur='blok'`, yalnız blok sayısı aynıysa)
  > sistemde kayıtlı şubeler (tahtaların şubeleri + öğrenci listesi) düzey ve **Türk abecesi** sırasıyla
  (`eokul_program.sube_sira_anahtari`, kod noktası sırası değil) > boş. Blok sayısı ile şube sayısı tutmazsa
  belirgin uyarı; aynı şube iki bloğa atanırsa iki blok da yazılmaz ve onay kapalıdır. Hiç dolu hücresi
  olmayan blok (e-Okul'da programı girilmemiş şube) uyarıyla gösterilir, tahtaya bir şey yazılmaz.
- **Tahta:** derslik olmadığından her şubenin dersi `tahta.subeler`'inde o şube geçen tek tahtaya yazılır;
  yoksa ya da birden çoksa "Tahtası belli olmayan şubeler" tablosunda tahta seçilir (hatırlanır, `tur='sube'`)
  ya da atlanır. Öncelik: bu oturumda seçilen > `tahta.subeler`'de tek tahta > hatırlanan seçim; yani
  `tahta.subeler`'den bulunan eşleme hatırlanmaz ve hatırlanan seçim güncel `tahta.subeler`'in önüne geçmez
  (şube başka dersliğe taşınınca eski tahtaya yazılmasın; bu kural tablo kaynağı için de geçerlidir).
  Tahtası bulunan şubeler eşleme ekranında kapalı bir bölümde durur. İkili eğitimde aynı tahtaya sabahçı bir şube ve öğlenci bir şube düşer; kapsam (tahta,
  devre) olduğundan biri ötekini silmez.
- Sonrası ortak yol: önizleme (tahta başına +/−/~, şube başına haftalık ders saati, dolu/boş ders saati
  sayısı), onay, önceki sürümün saklanması, işlem kaydı (yalnız biçim ve sayılar). Yalnız yönetici.
  Tahta Kontrol e-Okul'a bağlanmaz.

### 12.5 Öğretmen programı ve kilit ekranında gün programı (0.13.0, 0.13.1, 0.24.0)

Kullanıcının 17.11.2026 talimatıyla, öğretmen programı ayrı bir içe aktarma
yolunda (`ogretmen_program.py`, `/ogretmen-programi`) mevcut öğretmen kimliklerine
bağlanır. PDF şube başlıklarını, XLS gün/saat/ders ve kaynak öğretmen satırlarını
sağlar. Ham dosyalar ve kaynak adlar yalnız süreli önizleme belleğindedir;
kalıcı tabloda öğretmen kimliği vardır. Öğretmen adı otomatik oluşturulmaz.
Eski e-Okul dolu/boş program okuyucusu ve kişi verisi tutmayan derslik programı
aynen korunur. Program eşlemesi **yoklama yetkisini kısıtlamaz**; nöbet veya boş
ders gözetimi için başka sınıfın geçerli dersine yoklama alınabilir.

Yeni `ogretmen_program` tablosu yıl sonu saklama sınırında temizlenir; yalnız
bu tablonun silinmesi de WAL budamasını tetikler. Program sürüm sayacı,
bekleyen önizlemelerin eski veri üzerine sessizce yazmasını önler.

Kilit ekranına yalnız ilgili şubelerin bugünkü şube/ders/saat listesi gönderilir.
Öğretmen ve öğrenci kimliği/ismi gönderilmez (0.24.0'dan beri yalnız "Kilit ekranında
öğretmen adı" ayarı açıksa dersin öğretmeninin adı gider; aşağıda). Ajan bellek görünümü sunucunun
gece yarısı süresiyle sona erer, disk/tanılamaya yazılmaz. Bu görünüm eski
program kilidi gerekçesi satırından ayrıdır. Dört satırlık sayfalama tuş
takımının altında kalır; gerçek ETAP ekran ölçümü saha aşamasıdır.

**0.13.1 düzeltmeleri** (0.13.0'ın bağımsız incelemesi; `docs/surum-0.13.1.md`):

- **Hücre çözümü kapalı hata** (`ogretmen_program.hucre_coz`). Seçmeli hücrede birden çok grup tek satırda
  "KİŞİ - DERS" parçaları olarak gelir ve parçalar `,` `;` sekme ya da iki ve daha çok boşlukla ayrılır.
  0.13.0 boşlukları bölmeden önce sadeleştirdiği için ikinci kişinin adı ders başlığına karışıyordu; ders
  başlığı kilit ekranına gittiğinden bu bir ad sızıntısıydı. Artık önce bölünür; bölündükten sonra hâlâ
  birden çok " - " taşıyan parça belirsiz sayılır: ders başlığı hücrenin ilk satırındaki genel başlığa
  iner, kişi eşlemeye alınmaz, önizleme yalnız sayıyla uyarır. İlk satırın kendisi "kişi - ders"
  kalıbındaysa başlık "Ders" olur. PDF'ten ders adı hiç çıkarılmaz.
- **Göç:** `ders_adi` içinde " - " geçen eski satırlar "Seçmeli ders" yapılır (metnin neresinin ad olduğu
  bilinemediği için kırpılmaz), çakışan bozuk satır silinir. 0.13.0'da kaybolan ikinci grubun satırı geri
  gelmez; 0.13.0 ile aktarım yapılmışsa program yeniden aktarılır. Göç öncesi kopya (`goc-oncesi`) eski
  değeri saklama düzeni içinde taşımaya devam eder.
- **Aynı adlı iki kaynak öğretmen:** rapor iki kişiyi ayırt etmez. Aynı ad aynı gün ve saatte farklı
  derslerde görünüyorsa önizleme sayıyla uyarır ve satırı işaretler (şubeleri birleştirilen aynı ders
  sayılmaz). Hiç çakışmayan iki adaş yine tek kişide birleşir; bu bilinen sınırdır.
- **Önizleme belleği:** 15 dk (`yoklama.ONIZLEME_OMRU_SN`); süresi dolan kayıt zamanlayıcıda (20 sn) silinir,
  "Vazgeç" (`POST /ogretmen-programi/vazgec`, JS'siz `formaction`) hemen siler, onay tek kullanımlıktır.
  Dosya ayrıştırma iş parçacığı havuzunda çalışır (olay döngüsü beklemez).
- **Kilit ekranı kutusu:** öğretmen programı hiç aktarılmamışsa ya da tahtanın şubesi yoksa
  `ajan_gorunumu` `None` döner; anahtar yetenekli ajana yine gider (değeri null), ajan elindeki programı
  kaldırır ve kutu çıkmaz. Tahtanın tarihi sunucununkinden farklıysa program gizlenmez; başlık
  "Bugünün ders programı" yerine sunucunun tarihini taşır ve ilk sayfadan açılır (tahtanın saatine
  güvenilmez). Tarih tutuyorsa program şimdiki ya da sıradaki dersin sayfasından açılır; elle seçilen
  sayfa 60 sn kalır. Sunucunun iletisi dersler varken de gösterilir (160 karakter, ekranda en çok iki
  satır). Sayfa değişince tuş takımı ve düğmeler yer değiştirmez (`scripts/ekran_olcum.py` "OYNADI").
- **Yüzer düğme** (§5.1): pencere yapışkandır (`stick`), ipucu UTILITY kalır; grab ve POPUP yoktur.
  Dokunuşun ardından gelen öykünülmüş fare basışı 0,7 sn yok sayılır; dokunmada sürükleme eşiği 28 px.

Yalnız Debian 12 kabında (Xvfb) ölçülen pencere davranışı (18.11.2026); ETAP'ın pencere yöneticisi
bilinmediği için saha denemesinin yerini tutmaz:

| Pencere yöneticisi | Odaklı tam ekranın üstünde tıklanır | 2. çalışma alanında | "Masaüstünü göster" kipinde |
|---|---|---|---|
| xfwm4 | evet | evet | evet |
| Mutter | evet | evet | hayır (gizlenir) |
| Muffin | evet | evet | hayır (gizlenir) |
| Openbox | hayır | evet | hayır (gizlenir) |

Gerçek dokunma olayı kapta üretilemedi; dokunma yolu yalnız taklit testlerle sınandı.

**0.24.0: şimdiki ve sıradaki ders, öğretmen adı** (kullanıcı isteği 04.12.2026; `docs/surum-0.24.0.md`).
Kullanıcı kilit ekranında ders programının yanında o an işlenen dersi, sıradaki dersi ve dersin öğretmenini
istedi. Yukarıdaki "öğretmen adı gönderilmez" kararı (17.11.2026) bu istekle ve yalnız aşağıdaki ayar açıkken
değişti (kural 41); ayar kapalıyken davranış 0.13.1'deki gibidir.

- **Özet** (`ekran.ders_ozeti`, `ders_ozeti_bloklari`; saf işlevler). Durumlar: `ders` (ŞİMDİ + varsa SIRADAKİ),
  `teneffus` ve `once` (yalnız SIRADAKİ, başlangıç saatiyle; "N dk sonra" sayacı yok), `bitti` ("Bugünün dersleri
  bitti."), boş (tarih tutmuyorsa ya da program yoksa özet çizilmez). `kalan_dk` en az 1'dir. Özet kilit sayfasının
  sol sütununda, saat ve tarihin altındadır: iki blok, her blok başlık + ayrıntı,
  ikisi de en çok iki satır ve sabit piksel eniyle (`KILIT_OZET_EN`; 0.26.0'a kadar karakter eniydi; metin değişince sütun oynamasın). Listede süren dersin satırı
  arka plan şeridiyle vurgulanır. Yeniden çizim yalnız (düzeltilmiş tarih, dakika, elle sayfa) değişince yapılır.
- **Saat sözleşmesi.** Sunucu `gun_programi` sözlüğünün içinde `saat_sn` (İstanbul, gece yarısından beri saniye)
  yollar; program `None` ise hiç gitmez. Ajan `gun_programi.saat_farki(sunucu_sn, yerel_sn, onceki)` ile farkı
  hesaplar: gün sarması (−43200…43200), önce 30 sn oynama payı (fark bu kadar değişmediyse eski değer kalır),
  sonra 90 sn ölü bölge (küçük fark 0 sayılır). Fark yalnız servis belleğindedir, ekrana `saat_farki` olarak
  gider; ekran "şimdiki ders"i `duzeltilmis_an` ile bulur. Büyük saat tahtanın kendi saatini gösterir.
- **Öğretmen adı** (`kilit_program.py`; ayar `kilit_ogretmen_adi` = `kapali` | `tam` | `kisa`, varsayılan
  `kapali`; Ayarlar › Kilit ve güvenlik › `#ogretmen_adi`, `bolum=kilit_ogretmen_adi`, nöbetçi radyo `ko_kip`).
  Ad tek sorguyla `ogretmen_program LEFT JOIN ogretmen` (yalnız `aktif = 1`) üzerinden gelir; ham e-Okul metni
  okunmaz. `tam` "Ayşe Yılmaz", `kisa` "A. Yılmaz" (`yoklama.ogretmen_etiketi`). Aynı ders saatinde birden çok
  öğretmen Türkçe sırayla ", " ile birleşir; 60 karakteri aşarsa "N öğretmen". Ad yalnız tahtanın şubelerinin
  bugünkü derslerinde ve yalnız `gun_programi_ogretmen` yeteneğini bildiren ajana gider
  (`kilit_program.tahta_kipi`); kapalıyken yanıtta öğretmenle ilgili alan yoktur ve `ogretmen` tablosu okunmaz
  (testi var). Ajan `gun_programi.coz` alanı 60 karakterde keser, 11 haneli sayı taşıyan metni atar; ekran aynı
  sınırı ayrıca uygular. Ad ajanda yalnız bellektedir, `gecerli_sn` ile gece yarısında kalkar; `durum.json`'a,
  günlüğe, tanılamaya girmez. Ayar değişince onaylı tahtalar uyandırılır. İşlem kaydına yalnız biçim yazılır.
- **Eksik program** (inceleme düzeltmesi): sunucu listeyi 24 satırda keserse ya da devresi belirsiz şubenin satırlarını
  atlarsa `gun_programi`'ne `eksik: true` ekler (yalnız doğruyken; ajan yalnız tam `True`'yu geçirir). Ekran eksik
  programda "bitti" durumu üretmez ve elde sıradaki yoksa SIRADAKİ yazmaz; bayrak göndermeyen eski sunucu için
  `KILIT_PROGRAM_SATIR_SINIRI`'na ulaşan liste de eksik sayılır (tam 24 satırlı günde "bitti" yazılmaz; soru 174).
  Satır 24, ders adı 80, ileti 160, şube 16, ders no 20, öğretmen 60 sınırları sunucu `kilit_program`, ajan
  `gun_programi` ve `ekran.KILIT_PROGRAM_*` içinde adlandırılmış sabittir; `tests/test_gun_programi_zincir.py` hem
  eşler hem gerçek sunucu çıktısını ajandan ve ekrandan geçirir.
- **Ulaşılamayan tahtada ad** (inceleme düzeltmesi): servis ekrana giden görünümde tahta çevrimdışıyken
  (`CEVRIMDISI_SN`) ya da kayıtlı değilken derslerin kopyasından `ogretmen`'i çıkarır (ders ve saat kalır; bekçinin
  çevrimdışı geçiş yayını ekrana taşır). 401/403'te ad bellekten de silinir ve bir kez yayınlanır. Sunucu dönünce ad
  yeniden iner. Soru 173.
- **Öğretmen sayımı** (inceleme düzeltmesi): ders saati başına öğretmen KİMLİĞİYLE tutulur
  (`kilit_program.ogretmenleri_yaz`); "N öğretmen" ayrık kimlik sayısıdır, kimlik yanıta girmez. Kısa kipte iki ayrı
  öğretmen aynı kısa ada düşüyor ve tam ad onları ayırıyorsa o ders saati tam adla yazılır; birebir adaşlarda kısa
  kalır (soru 175). Kısa kipte soyad boşsa adın son sözcüğü soyad sayılır, tek sözcük olduğu gibi gider
  (`yoklama.ogretmen_etiketi` değişmedi). Ajan çözücüsü 11 haneli sayı denetimini metni 60'a KESMEDEN önce (ve sonra)
  yapar.
- **Panelin öbür sayfaları değişmedi:** soru 75 hâlâ onaysızdır; Bugün'e, tahta listesine, aramaya ders başlığı
  ya da öğretmen bilgisi eklenmedi (kural 36).
- **Ölçülmedi:** yeni düzen Xvfb'de ölçülemedi (geliştirme bilgisayarında Docker açılmadı); `scripts/ekran_olcum.py`
  senaryoları (`kilit-ders-*`) ve `ders_ozeti_denetle` yazıldı, çalıştırılmadı. Varsayılan kararlar §17 soru
  154–165 ve 173–175.

## 13. Sınav kipi ve sınav yoklaması

Kaynak, Kelebek Sınav'ın **Toplu Dağıtım Çizelgesi** (R5, `.xlsx`) dosyasıdır; bir dosya bir
sınav oturumudur. Sunucu dosyayı standart kitaplıkla okur (`xlsx.py`: zip üye sayısı ve açılmış
boyut sınırı, `<!DOCTYPE` reddi; yeni bağımlılık yok), dosyayı diske yazmaz. Başlık satırı (A2)
künyeyi verir; süre çizelgede olmadığı için idareci yazar (varsayılan 40 dk, ders başına
değiştirilebilir). Aynı sınavın (ad + başlangıç) yeni dosyası, giriş penceresinden önce
yüklenirse öğrenci listesini yeniler; süreler, eşleşmeler ve gözetmen kodları korunur.

**Veri en aza:** ad soyad sunucuda **saklanmaz**; içe aktarma anında maske hesaplanır
(`maske.kalabalik`: "Ah*** Yı****") ve ad bellekte atılır. Sunucuda okul no, şube, salon,
koltuk, ders ve maske durur. Tahtaya yalnız maske, okul numarasının son iki hanesi, şube ve
koltuk gider; tam okul no ve ders gitmez. İşlem kaydına ad, maske, okul no yazılmaz (salon adı,
koltuk numaraları ve sayılar yazılır). Kişisel veri **öğretim yılı bitiş tarihi** geçince (o
tarihte ve öncesinde yapılan sınavlarınki; §14 "Saklama ve imha") kendiliğinden silinir
(`secure_delete` + WAL budama); salon başına "mevcut / gelmeyen" sayıları kalır. Tahtadan alınan
sınav yoklaması salon evrakındaki imzalı yoklamanın yanında yardımcı kayıttır. İdare daha önce de silebilir (yalnız sınav bittikten sonra).

**Bildirimsel `ayar.sinav`:** sınav kipi komut olarak bir kez inmez; her `/ajan/bekle`
yanıtında sunucu, tahtanın o an sınav penceresinde olup olmadığını yeniden hesaplar
(`sinav.tahta_sinavi`). Pencere [başlangıç − 10 dk, salon bitişi) aralığıdır; sınav yayında,
salonda kip kaldırılmamış ve kişisel veri silinmemiş olmalıdır. Kalan süreler saniye olarak
gelir ve ajan bunları kendi monotonik saatine çapalar: tahtanın saati yanlış olsa da sayaç
doğrudur; ajan ya da tahta yeniden başlarsa, süre uzatılırsa durum kendiliğinden düzelir.
Pencere dışında değer `null`'dur. Eski ajan anahtarı yok sayar; panel o tahtada "Ajan
güncellenmeli" der (yetenek `sinav`). Eski sunucu anahtarı hiç göndermez; yeni ajan sınav
durumuna dokunmaz.

**Tahta ekranı:** başlangıçtan 10 dk önce **giriş ekranı** (sınav adı, salon, başlangıç saati,
maskeli oturma listesi; ≤ 20 kişi tek, ≤ 40 iki, ≤ 60 üç sütun, fazlası "ve N kişi daha");
başlangıçta **sınav ekranı** (büyük geri sayım, bitiş saati ya da karma salonda ders başına
bitiş, okulun sınav kuralları; son 5 dakikada sayaç kehribar). Liste sınav başlayınca ekrandan
**ve servisin belleğinden** silinir. İki ekranda da klavye ve fare pencereye bağlıdır ve ortak
kilit kodu kabul edilmez (kod sınıfın önünde girildiği için öğrencilerce bilinebilir). Panelden
"Kilidi aç" sınav ekranını kaldırmaz; sınav ekranı süre bitince, "Sınavı bitir" ya da salonda
"Sınav kipini kaldır" ile kalkar ve alttaki kilit durumu görünür. Ekran önceliği:
acil > kapatma uyarısı > gözetmen > (0.6.0: ders yoklaması) > duyuru > sınav > kilit. Liste ve gözetmen belirteci
`durum.json`'a, günlüğe ve tanılama raporuna yazılmaz.

**Kural 3 sınavda da geçerlidir:** sunucuya 90 sn ulaşılamazsa sınav ekranında "Kilidi aç"
düğmesi çıkar; basılınca kilit açılır ve sınav ekranı o çevrimdışılık süresince kapanır. Sunucu
dönünce sınav hâlâ sürüyorsa ekran geri gelir. Sunucuya hiç ulaşılamasa da sınav ekranı
süresinde (en çok 8 saat) kalkar.

**Gözetmen kodu modeli ("salon fişine sahip gözetmen"):** her salona 6 haneli rastgele kod
üretilir ve panelden fiş olarak yazdırılır (sayfaya 6 fiş). Kod yalnız o salonun eşli tahtasında
ve yalnız sınav penceresinde geçerlidir; **sunucuda doğrulanır** (tahtada özet tutulmaz, servis
kodu saklamaz). Tahta başına 10 dakikada 5 hatalı deneme 5 dakika bekletir ve her deneme işlem
kaydına düşer. Doğru kod 15 dakikalık, tahtaya ve salona bağlı bir belirteç verir; belirteç
yalnız tahtadaki yönetici yetkili serviste ve sunucuda (özetiyle, bellekte) durur, ekran
yardımcısına gitmez. Gözetmen menüsünden "Yoklama al" sınav başlayınca açılır; koltuk
düğmelerine dokunup gelmeyenleri işaretler, kaydeder. Kayıt salonun yoklamasını bütünüyle
yazar; işaretler kaydedilince ekrandan ve bellekten silinir. 60'tan kalabalık salonun yoklaması
panelden alınır. Bilinen sınır: kod kişiye değil fişe bağlıdır; kişiye bağlı kimlik Aşama 5'in
öğretmen PIN'idir. Panel yoklaması kullanıcı adıyla kaydedilir ve tahta yoklamasının üzerine
yazabilir (idare son sözü söyler).

**Zamanlayıcıyla ilişki:** sınav penceresindeki eşli tahtaya otomatik kapatma, program kilidi
ve boş ders uyarısı verilmez; pencereden önceki 10 dakikada yeni program kilidi de verilmez
(süreli kilit pencereye taşmasın). Ajan da sınav ekranı açıkken uyarılı kapatmayı
"Sınav sürüyor; otomatik kapatma uygulanmadı." diye atlar. Panoda sınavdaki tahtaya duyuru,
kilit açma, kapatma ya da yeniden başlatma ek onay ister.

**Şube duyurusu:** sınavdan önce şube dersliklerinde (tahta sayfasındaki "Şubeler" alanı; şube
hiçbir tahtanın alanında yoksa derslik programında o şubenin en çok dersinin olduğu tahta)
"kim hangi salonda, hangi koltukta" listesi maskeli olarak, süreli ve öğretmence kapatılabilir
bir duyuru olarak gösterilir. Duyuru kaydına liste değil özet yazılır; liste yalnız komut
verisindedir ve saklama süresi dolunca o da boşaltılır. Duyurunun süresi sınav başlangıcına
kırpılır (liste sınav sürerken görünmez); başlangıca bir dakikadan az kala gönderilemez.
Tahtada 12 satırdan uzun duyuru 1–3 sütuna bölünür, yazı boyu satır sayısına göre küçülür;
Kapat düğmesi her uzunlukta ekranda kalır.

**Sınav kuralları metni** en çok 1500 karakter ve 8 satırdır; tahta da en çok 8 satır
(satır başına en çok 2 sarılmış satır) gösterir. Ekranın alt satırı (saat, "Gözetmen",
çevrimdışıyken "Kilidi aç") her metin uzunluğunda ekranda kalır.

**İcmal:** "Sınav Yoklama İcmali" yazdırılabilir sayfadır (salon özeti, şube ve okul no
sırasıyla gelmeyenler, imza alanları). Liste CSV/Excel olarak dışa verilmez. İcmal ve panel
yoklama sayfası okul no içerir; görüntülenmeleri işlem kaydına düşer. Salon evrakındaki imzalı
yoklama esastır; icmal bunu kolaylaştırır, yerine geçmez.

Sonraya bırakılanlar (göç gerektirmez): şube duyurusunun tahtada tablo olarak gösterimi,
gözetmen menüsünde "Sınav ekranını bu tahtada kapat" (açık soru 20; kip kaldırma panelden
yapılır), 60'tan kalabalık salonda tahtada sayfalı yoklama ızgarası, Aşama 5'ten sonra gözetmen
ekranında öğretmen PIN'i.

## 14. Ders yoklaması

Öğretmen derste tahtadan, ders saati bazında **yalnız gelmeyenleri** işaretler; idare gün sonu
icmalini e-Okul'a **elle** işler (devamsızlık e-Okul'a ders saati bazında işlenir; icmal şube ve
ders saati bazındadır). Tahtadan alınan yoklama sınıftaki **kâğıt yoklamanın yanında yardımcı
kayıttır**, onun yerine geçmez; arayüz ve icmal bunu yazar. İkili eğitimde ders numarası şubenin
kendi devresinindir (sabahçının 3. dersi ile öğlencinin 3. dersi ayrıdır); ızgara ve icmal şubenin
yanında devre adını gösterir. Tahta Kontrol e-Okul'a bağlanmaz, veri göndermez, ondan veri
çekmez; resmî devamsızlık kaydı e-Okul'dadır. Yarım gün/tam gün hesabı yapılmaz. 0.6.0–0.13.1'de özür,
rapor, izin nedeni tutulmuyor, "geç geldi" ayrı işaret sayılmıyordu; kullanıcının 18.11.2026 isteğiyle
0.14.0'da ikisi de sınırlı biçimde eklendi (§14.2): geç yalnız devrenin ilk dersinde; mazeret yalnız
panelde, sabit türle ve serbest metinsiz (sağlık verisi birikmesin). Aşağıdaki tahta akışı ve panel
anlatımının 0.14.0'da değişen yerleri de §14.2'dedir.

**Sınıf listesi:** e-Okul'un "OOG01001R020 — Sınıf/Şube Öğrenci Listesi" Excel çıktısı (`.XLS`,
blok düzenli; şube yalnız blok başlığında) olduğu gibi yüklenir; elle hazırlanmış düz tablo
(`.xlsx`, `.csv`) da kabul edilir (`eokul.py`; `.xls` için `xlrd`, `.xlsx` için A4'ün
`xlsx.py`'si). Yalnız şube, okul no, ad, soyad okunur; T.C. kimlik no, cinsiyet, pansiyon ve
bilinmeyen sütunlar okunmaz (T.C. sütunu görülürse önizlemede "okunmadı" denir). Dosya diske
yazılmaz; önizleme yalnız bellekte 15 dakika ve yalnız yükleyen kullanıcı için durur, "Aktar"
tek kullanımlıktır. Dosyadaki her şube **tam liste** sayılır: o şubede dosyada olmayan öğrenci
listeden çıkar (pasif), dosyada geçmeyen şubelere dokunulmaz.

**Öğretmen kimliği:** öğretmen panel kullanıcısı değildir. Her öğretmene 3 haneli **öğretmen
kodu** (gizli değil) ve 6 haneli **PIN** verilir. PIN sunucuda yalnız scrypt özeti olarak durur;
düz PIN yalnız üretildiği POST yanıtındaki **pusulada** bir kez görünür (`no-store`, yönlendirme
yok). Tahtaya ne PIN ne özeti gider; doğrulama her seferinde sunucudadır. Deneme sınırları üç
katmanlıdır: tahta başına 10 dakikada 10 hata → o tahtada 10 dakika kapalı; öğretmen kodu +
tahta çifti art arda 3 hata → 120 sn bekleme; öğretmen başına 24 saatte 10 hata → PIN
**kilitlenir**, yalnız panelden açılır. Bilinmeyen kod, pasif öğretmen ve yanlış PIN aynı yanıtı
alır ve aynı süreyi harcar. Bir öğrencinin bilerek hatalı girip öğretmeni kilitlemesi mümkündür;
bunun bedeli idarenin tek tıkla kilidi açmasıdır, kaba kuvvet ise imkânsız kalır. Doğru PIN
**kilidi açmaz**; kilitli tahtada yoklama sürerken klavye kilidi sürer, yoklama bitince kilit
ekranı geri gelir.

**Toplu öğretmen yükleme (0.21.0; talep 1, kullanıcı kararı 21.11.2026; soru 34 kapandı).**
Yer: Kişiler ve anahtarlar › Öğretmenler ve PIN › "Toplu yükle"; yalnız yönetici; `ogretmen_aktar.py`,
`/ogretmenler/onizle` ve `/ogretmenler/aktar`.

- **Kaynaklar.** Kaynak dosyanın içeriğinden tanınır; dosya diske yazılmaz.
  - **aSc Timetables 2012 XML:** yalnız `teachers/teacher` öğesinin `firstname` ve `lastname` öznitelikleri
    okunur. Biri boşsa `name` son sözcükten bölünür. Bu, derslik sihirbazından AYRI bir expat okuyucudur;
    `program_aktar.ASC_ATLA` değişmedi ve derslik sihirbazı öğretmen okumamaya devam eder.
  - **e-Okul personel listesi OOK01001R1 (.XLS):** başlıktan "Adı Soyadı" ve "Görevi" bulunur. Sütun yeri
    dosyadan dosyaya değişir. Görev yalnız önizlemede görünür ve saklanmaz. Görevi boş satır rapor altbilgisi
    sayılır.
  - **"Adı; Soyadı; Kod" şablonu:** .xlsx, .xls ya da .csv.
- **Okunmayanlar:** T.C. kimlik no, kadro, branş, aSc kısa adı, e-posta ve telefon okunmaz. Adında T.C. kimlik
  numarasına benzeyen değer bulunan satır atlanır.
- **Önizleme** öğrenci aktarımının kalıbıdır: bellekte 15 dakika durur, tek kullanımlıktır, "Vazgeç" onu
  siler.
  - Satırlar katlanmış tam adla (`metin.katla`) eşlenir; her satır eklenecek, zaten var, pasif olarak var ya
    da dosyada yinelenen olur.
  - Eklenecekler satır satır seçilir. e-Okul'da görevi öğretmen ya da müdür olmayanlar ve şablonun örnek
    satırı işaretsiz gelir.
  - Pasif aynı ad yalnız satırdaki "Etkinleştir" işaretiyle etkinleşir.
  - Onayda plan işlemin içinde yeniden hesaplanır.
- **Ad biçimi (kullanıcı kararı):** tamamı büyük ya da tamamı küçük harfli ad `metin.tr_bas_buyuk` ile
  Türkçe baş harf biçimine çevrilir ("IŞIK" → "Işık"). "Soyadı" boş ve "Adı" çok sözcüklüyse ya da ad tek
  sütundaysa son sözcük soyad sayılır. Üç ya da daha çok sözcük "bölmesini denetleyin" diye işaretlenir.
- **Kod:** dosyadaki geçerli ve boşta kod kullanılır, yoksa 101'den ilk boş kod verilir. Var olan öğretmenin
  kodu değişmez.
- **Dokunulmayanlar (kullanıcı kararı):** dosyada olmayan öğretmene dokunulmaz, kimse pasifleştirilmez. PIN
  üretilmez; pusulalar var olan "PIN'i olmayanların hepsine PIN üret" düğmesiyle alınır (kural 19).
- **İz:** işlem kaydına yalnız sayılar yazılır; ayrı aktarım geçmişi tablosu yoktur.

Varsayılan kararlar §17 soru 113–119'dadır.

**Tahtada akış:** "Yoklama Al" kısayolu (`/usr/share/applications/tahta-yoklama.desktop` →
`tahta-ajan yoklama`) ya da kilit ekranındaki **Yoklama al** düğmesi (yoklama etkin, tahta
çevrimiçi ve kayıtlıyken). Kısayol servise yerel soketle "yoklama aç" der ve kapanır; bu kısa
ömürlü istemci kendini `arayuz: komut` diye tanıtır, servis ona hiçbir durum yayını göndermez ve
onu ekran yardımcısı saymaz. Servis sunucudan **öneri** alır (bugünün tarihi, şubenin ders
saatleri ve hangilerinin başladığı, programdaki şu anki ders ya da tahtanın tek şubesi; öğrenci
verisi yok). Şu an ders yoksa tahtada 5 dakika içinde başlayacak, o da yoksa 15 dakika içinde
bitmiş ders önerilir; tahtanın "Şubeler" alanında birden çok şube varsa (ikili eğitim) devresi şu
an süren tek şube önerilir. Öğretmen kodunu ve PIN'ini tuş takımıyla girer (fiziksel klavyeden de olur);
sunucu 3–15 dakikalık (varsayılan 8) bir **belirteç** verir. Belirteç yalnız yönetici yetkili
serviste ve sunucuda (özetiyle) durur, ekran yardımcısına gitmez (kural 5). Şube ve ders saati
biliniyorsa liste hemen gelir; değilse öğretmen şubeyi ve başlamış bir ders saatini seçer (zil
saati yoksa 1–12). Liste düğmeleri maskeli etiket taşır ("Ayşe Y.", çakışmada "Ayşe Y. (47)", yine çakışırsa
yalnız o öğrenciler için "1047 A. Y."; ayarla hep "1047 A. Y."); tahtada ad ve okul numarası
hiçbir zaman ikisi birden açık görünmez. Çakışma eki düğmede ikinci satırdadır: uzun ad üç
noktayla kısalsa da ek kesilmez. **0.14.0:** varsayılan biçim okul no + ad + soyadın baş harfidir
("123 Ayşe Y."; kullanıcı kararı 18.11.2026) ve liste okul no sırasındadır; "ad ve numara birlikte açık
görünmez" hükmü yalnız ders yoklaması listesi için kalktı, sınav ekranlarında sürer; tam soyad ve T.C.
kimlik no tahtaya hiçbir biçimde gitmez (§14.2).
Öğretmen gelmeyenlere dokunur (kırmızı zemin + "YOK" yazısı), **Kaydet** → onay sayfası
("2 öğrenci yok yazılacak: …") → **Onayla**. Kayıt tek seferliktir: belirteç silinir, liste
ve işaretler ekrandan ve servisin belleğinden atılır; "Kaydedildi" iletisi 3 sn görünür. Aynı
öğretmen aynı ders saatine yeniden PIN girerse önceki işaretleri hazır gelir ve kayıt güncellenir.
Dokunulmazsa (varsayılan 3 dk) ya da süre dolunca ekran sessizce kapanır; bitime 1 dk kala
"Süre dolmak üzere; kaydedin." yazar. Ağ kaydet anında koparsa işaretler kalır ve yeniden
denenebilir; ikinci denemede oturum bulunamazsa "Yoklama kaydedilmiş olabilir; panelde kontrol
edilir." denir (kayıt upsert olduğu için çift kayıt oluşmaz).

**Bildirimsel `ayar.yoklama_etkin`:** her `/ajan/bekle` yanıtında yalnız açık/kapalı bayrağı
gider; maske ve süreler sunucuda uygulanır. Ajan `durum.yetenekler`'e `yoklama` ve
`durum.yoklama_acik` (yalnız bayrak) ekler; şube, öğretmen, öğrenci sunucuya giden duruma
girmez. Eski ajan anahtarı yok sayar, panel tahta sayfasında "Yoklama: ajan güncellenmeli"
der. Eski sunucu anahtarı göndermez; yeni ajan kilit ekranında düğmeyi göstermez, kısayolla
açılan yoklama sunucunun 404'ünde "Sunucu ders yoklamasını desteklemiyor" der.

**Ekran önceliği:** acil > kapatma uyarısı > gözetmen > **yoklama** > duyuru > sınav > kilit.
Yoklama öğretmenin başlattığı kısa etkileşimdir; dokunurken ekran değişirse yanlış işaret olur.
Gelen duyuru serviste bekler, yoklama kapanınca kalan süresiyle görünür. Sınav penceresinde
yoklama açılmaz (sunucu da reddeder); acil sürerken açılmaz. Yoklama açıkken tahta kilitli olsa
da "kullanılıyor" sayılır: uyarılı otomatik kapatma önce geri sayım gösterir.

**Kural 3:** sunucuya ulaşılamıyorsa yoklama açılmaz ("Sunucuya ulaşılamıyor. Bu dersin
yoklamasını kâğıda alın."; K5: asıl dayanak kâğıt yoklamadır); PIN tahtada doğrulanamaz, liste tahtaya kalıcı
yazılmaz. Kilit davranışı değişmez.

**Panel:** üst menüde **Yoklama**; sayfa içi sekmelerin güncel listesi §11.1'dedir (öğretmenler, PIN ve
öğrenci listesi 0.19.0'dan beri "Kişiler ve anahtarlar"dadır). Günlük görünüm şube × ders saati ızgarasıdır: "0"
(alındı, yok yok), "3 yok", "alınmadı" (programda ders var, bitişinden 15 dk geçti; program
yoksa hiç üretilmez), "·". Aynı saatin birden çok kaydı (bölünmüş ders, panel kaydı) 0.13.1'e kadar
**birleşim** olarak gösterilirdi; 0.14.0'dan beri en son kaydedilen geçerlidir (§14.2 birleşim kuralı). Satır sonunda "e-Okul'a işlendi" kutusu (değişince kendiliğinden kaydedilir;
JS'siz "Kaydet" düğmesi). Kayıt ayrıntısında düzeltme ve silme **gerekçe** ister (T.C. kimlik
no reddedilir); gerekçe ve öğrenci kimlikli değişiklik izi yalnız `yoklama_iz`'de durur, işlem
kaydına yalnız sayılar ve öğretmen kodu yazılır. Panelden yoklama bugün ve son 7 gün içindir.
İcmal yazdırılabilir (A4, şube başına sayfa, okul adı yazdırılmaz; "e-Okul girişine yardımcı
çalışma belgesi"), sekmeyle ayrılmış metin olarak kopyalanabilir ve CSV (UTF-8 BOM, `;`)
indirilebilir; görüntüleme ve indirme işlem kaydına düşer. Öğrenci adı içeren her sayfanın
başında "Bu sayfa öğrenci adları içerir" notu vardır. Öğrenci listesi dışa verilmez.

**Yetki:** görme, düzeltme, panelden yoklama, icmal, yeni PIN, PIN kilidini açma iki role açık;
öğretmen ekleme/düzenleme/pasifleştirme, toplu PIN, öğrenci aktarma, yıl sonu silme ve ayarlar
yalnız yöneticinin.

**Saklama ve imha (16.11.2026 kararı):** öğrenci verisi içeren kayıtlar — ders yoklaması (iz ve
e-Okul işaretiyle), sınavın öğrenci listesi ve yoklaması, boş ders uyarısı — **öğretim yılı
sonuna kadar** saklanır. Bitiş tarihini yönetici Ayarlar › Kişisel veri saklama'dan girer
(`ayar.ogretim_yili_bitis`, `saklama.py`; Okul Zili takvimi varsa öğretimin bitişi tek tıkla
önerilir, kendiliğinden yazılmaz). Tarih geçince (ertesi gün) o tarihte ve öncesinde oluşan
kayıtlar kalıcı silinir (yoklama saatte bir, sınav ve uyarı 20 sn'lik turda; `secure_delete` +
WAL budama, işlem kaydına yalnız sayılar); tarihten sonra oluşanlar bir sonraki yılın bitişine
kadar kalır. Tarih boşsa hiçbir şey silinmez ve Ayarlar uyarır; tarih geçtikten sonra da yeni
yılın tarihi girilene kadar uyarır. Geçmiş bir tarih girmek onay kutusu ister ve silinecek kayıt
sayılarını gösterir. Gün sayılı saklama ayarı (0.6–0.7: 30 gün, 7–365) göçle kalktı. Hiçbir
kaydın göstermediği pasif öğrenciler saatlik imhada silinir; sınıf listesinin kendisi yıl sonu
silmesine girmez: "Tüm öğrenci ve yoklama verisini sil" (`SİL` onayı) ya da yeni yılın listesi.
**Şifreli yedekler** bu veriyi silindikten sonra da yedek saklama süresi kadar (günlük yedek sayısı
kadar gün, varsayılan 14) daha taşır; Ayarlar ve Yedekler sayfası bunu yazar.

**Bilinen sınırlar:** sunucu kapalıyken yoklama alınamaz; yerel soket `127.0.0.1` TCP'dir ve o
tahtadaki herhangi bir yerel süreç yoklama açıkken ekrandaki etiketleri alabilir (belirteç ve
PIN yayına girmez; Unix soketine taşıma ayrı iş); PIN sınıf önünde girilir, gözetlenmeye karşı
önlem kısa oturum ve deneme sınırıdır.

**Yerel soket sınırları (0.24.1; `docs/surum-0.24.1.md`):** satır en çok 64 KB, başlamış ilk satır 3 sn içinde
tamamlanmalı, aynı anda en çok 32 bağlantı. Kendini `arayuz: komut` diye tanıtan bağlantı yalnız `merhaba`,
`ekran_durumu`, `yoklama_ac` ve `ariza` gönderebilir; sonradan ekran diye tanıtamaz. Ekran iletilerine oturum
kimliği denetimi EKLENMEDİ: kilit kodunda, çevrimdışı açmada ya da kapatma iptalinde yanlış bir ret dersi rehin
alır (kural 3). Unix soketine geçilmedi; aynı oturumdaki bir süreç ekran yardımcısıyla aynı kullanıcıdır ve onu
zaten kapatabilir, kilit ekranı böyle bir sürece karşı koruma değildir. `ajan.json`, `durum.json` ve logo
`ayar.atomik_yaz` ile yazılır (geçici dosya baştan 0600, `O_EXCL | O_NOFOLLOW`, `fsync`, `os.replace`, dizin
`fsync`).

Sonraya bırakılanlar (göç gerektirmez): e-Okul personel listesi (OOK01001R1) aktarımı
(0.21.0'da geldi; yukarıda "Toplu öğretmen yükleme"); günlük ızgarada "programdaki öğretmenden farklı" işareti (Aşama 3
öğretmen tutmaz).

### 14.1 USB anahtar (0.11.0)

İstek: idareciler her sınıfta USB bellekle yoklama alabilsin; isteyen öğretmenler için de seçenek olsun;
bellek "yalnız anahtar olarak işgal edilmesin". Özellik Ayarlar › USB anahtar'da **varsayılan kapalıdır**;
kapalıyken tahtalar takılan belleklere hiç bakmaz.

| Konu | Karar | Gerekçe |
|---|---|---|
| Bellek | Biçimlendirilmez, bölünmez, yazılmaz. Anahtar kök dizindeki tek küçük metin dosyasıdır: `tahta-kontrol.anahtar` (ASCII, ≤ 1 KB) | Bellek ders sunumu için de kullanılır |
| Dosya | Başlık + `surum=1` + `kimlik` (8 karakter, gizli değil) + `sunucu` (sertifika parmak izinin ilk 16 hanesi) + `gizli` (32 rastgele bayt, base32). Ad, kod, kullanıcı adı, okul adı YOK | Bulan kişi kime ait olduğunu öğrenemez |
| Sunucu | Yalnız gizlinin SHA-256 özeti saklanır; gizli yalnız bir kez, tek seferlik indirilen dosyada çıkar (5 dk, yalnız üreten oturum) | Veritabanı ya da yedek sızarsa anahtar üretilemez |
| Okuyan | Yalnız kök yetkili servis (`sistem.anahtar_oku`): kök dizinde `O_NOFOLLOW`/`dir_fd`, düz dosya, aynı aygıt, ≤ 1 KB, ayrı iş parçacığında 3 sn zaman aşımı; dizin listelenmez | Güvenilmeyen bellekte sembolik bağ, FIFO, dev dosya, yarış |
| Bağlama | Servis BAĞLAMAZ; oturumdaki dosya yöneticisi (udisks2) bağlar. `/proc/self/mountinfo` poll ile izlenir (5 sn yedek). Aday: `/media` ya da `/run/media`, kök `/`, vfat/exfat/ntfs/fuseblk/ext4, çıkarılabilir aygıt (`/usb` yolu ya da `removable=1`), etkin oturumun hesabı | Kök yetkiyle bağlama çekirdek sürücüsünü saldırıya açar, kurumun USB politikasını deler |
| Tetikleme | Takılınca tam ekran açılmaz; köşede 10 sn'lik bildirim ("USB anahtar tanındı · A. Yılmaz (kod 112)" [Yoklama al] [Kapat]). Kilitliyse kilit ekranında aynı satır + "USB anahtarla aç" | Yanlışlıkla yoklama/kilit ekranı açılmasın |
| Yoklama | Her "Yoklama al" yolu (yüzer düğme, kilit ekranı, kısayol, bildirim) tanınan anahtarla kod + PIN adımını atlar; PIN gerekiyorsa yalnız 6 haneli PIN sorulur; "Başka öğretmen (kod ve PIN)" anahtarı o yoklamada yok sayar | Tek dokunuş; bellek takılıyken başkası da yoklama alabilsin |
| Kimin adına | Öğretmen anahtarı: kod + PIN ile alınanla aynı satır. İdare anahtarı: öğretmensiz, `kaydeden='kullanici:<ad>'` (panelde "idare (ad)"); her şube seçilebilir | Kullanıcının yanıtlamadığı soruda şartname varsayımı (açık soru 61) |
| Kilit | Ayar açıksa (varsayılan açık) idare ve öğretmen anahtarları kilidi açar; sınav ekranında ve acil yayında hayır. Sunucu onay verir, kilidi servis açar | Ortak kilit kodundan zayıf değil; kişiye bağlı, iptal edilebilir, iz bırakır |
| PIN | İdare anahtarında varsayılan açık (anahtarın kendi PIN'i, üretimde bir kez gösterilir); öğretmen anahtarında varsayılan kapalı (açılırsa öğretmenin yoklama PIN'i, aynı sayaçlar) | Kopyalanan idare dosyası tek başına işe yaramasın |
| Ömür | Tanınan anahtar tahtada 10 dk geçerli; sonra "çıkarıp yeniden takın". Bellek çıkarılınca gizli silinir, açık yoklama listesi KALIR, PIN bekleyen ekran kapanır | Unutulan bellek kalıcı yetki bırakmasın; öğretmen listeyi bitirebilsin |
| Çevrimdışı | Çalışmaz ("sunucuya ulaşılamıyor"); bağlantı gelince bir kez yeniden dener. Kural 3 (90 sn sonra kodsuz açma) değişmez | İptal edilen anahtar tahtada geçerli kalmasın |
| Kapsam | Yalnız ders yoklaması ve kilit açma; panel oturumu, ayar, komut, duyuru, sınav/gözetmen yok | Dar yetki = küçük zarar |
| Kişi başına | En çok 2 iptal edilmemiş anahtar; yenileme yok (iptal + yeni üretim) | Tek yol, tek kural |

**Dürüst sınır.** Anahtar bir dosyadır ve kopyalanabilir: bellek tahtaya takılınca udisks onu oturumdaki
kullanıcının izinleriyle bağlar; tahtayı kullanan herkes (öğrenci dahil) dosya yöneticisinden dosyayı
birkaç saniyede kopyalayabilir. Bunu belleği "işgal etmeden" engellemenin yolu yoktur (dosyayı gizlemek
koruma değildir). Karşı önlemler katmanlıdır: PIN, dar yetki, anlık iptal (o anahtarla açılmış yoklama
oturumları da düşer), her işlemin (yoklama, kilit açma, reddedilen deneme) anahtar kimliği + sahip
koduyla işlem kaydına düşmesi, 60 sn içinde iki
farklı tahtada kullanılan anahtar için "kopyalanmış olabilir" uyarısı (engellemez), 10 dk tanıma ömrü,
geçersiz anahtar ve PIN için hız sınırları, dosyadaki sunucu parmak izi (başka sunucuya gizli gitmez).
**Bellek takılınca dosya yöneticisi penceresi kendiliğinden açılıyorsa anahtar dosyası sınıfın önünde
listelenir — okulda denetlenecek** (`docs/saha-denemesi.md` §3.10).

**Tahtada iz yok.** Gizli değer yalnız servis belleğinde durur (Python belleği sıfırlamayı garanti etmez;
referans bırakılır — bilinen sınır). Gizli, anahtar kimliği, bağlama yolu (`/media/<hesap>/…`) ve bellek
etiketi `durum.json`'a, günlüğe, tanılamaya, ekran yardımcısına, sunucuya giden duruma yazılmaz; sunucuya
yalnız `usb_izleme` (`kapali` | `izleniyor` | `desteklenmiyor`) gider. Tanılama yalnız sayı ve evet/hayır verir.

**Sunucuda saklama.** `usb_anahtar` satırı yalnız SON kullanım zamanını ve tahtasını tutar (geçmiş tablo
yok; panelde yalnız yöneticiye ve sahibine görünür). Belleğin kendiliğinden tanınması işlem kaydına
yazılmaz (açık soru 64); kayda yalnız yoklama, kilit açma ve reddedilen denemeler düşer. Öğretim yılı bitişinde (kural 24) iptal edilmiş
anahtarlar silinir, etkinlerin son kullanım bilgisi boşaltılır; etkin anahtar yeni yıla geçer.

**Kaybolan bellek.** Sahibi idareye bildirir → anahtar Kişiler ve anahtarlar › USB anahtarlar'dan iptal edilir (idareci
kendi anahtarını, yönetici herhangi birini) → yeni anahtar üretilir. Dosyada kişi verisi olmadığından kayıp
yalnız yetki kaybıdır; iptal onu kapatır. PIN'i kilitlenen idare anahtarının kilidi açılmaz: iptal + yeni.

**Geriye uyum.** Yeni sunucu + eski ajan: `ayar.usb_anahtar` yok sayılır, anahtar o tahtada çalışmaz; panel
"N tahtada ajan güncellenmeli" der (yetenek `usb_anahtar`). Eski sunucu + yeni ajan: alan gelmez, izleme
kapalı kalır. Yeni servis + eski ekran yardımcısı: "merhaba" sürüm farkıyla yardımcı yeniden başlar.

Yerleşim: sunucu `usb_anahtar.py` (iş mantığı), `panel_usb.py` (panel ve `/ajan/usb/{tani,yoklama,kilit_ac}`
uçları, SÖZLEŞME bloğu); ajan `usb_anahtar.py` (saf: ayrıştırıcı, mountinfo, metinler), `sistem.py`
(izleme, okuma), `servis.py` (durum makinesi), `ekran.py` (usb-pin sayfası, yoklama PIN'inin USB kipi,
kilit ekranı düğmesi, `UsbBildirimi`), `tani.py` (USB satırları).

### 14.2 Yoklama yeniden tasarımı (0.14.0)

Kullanıcının 18.11.2026 isteği: tahtadaki yoklama ekranı kullanışsızdı (şube seçilince ders saati için
kaydırmak gerekiyordu); öğrenciler numara sırasıyla "numara + ad + soyadın baş harfi" görünsün; birinci
derste "geç" işaretlenebilsin; saate göre o anın dersi seçili gelsin; panelde yoklama kolay görülsün,
mazeret/izin girilebilsin, son beş gün görülsün. Bu bölüm §14'ün üç hükmünü değiştirir: "geç ayrı işaret
değildir", "özür/rapor/izin tutulmaz" ve "tahtada ad ile numara birlikte açık görünmez" (yalnız ders
yoklaması listesi için). Değişmeyenler: yoklama kâğıdın yanında yardımcı kayıttır (K5), yarım/tam gün
hesabı yapılmaz (K2), e-Okul'a bağlanılmaz, liste tahtada diske yazılmaz, saklama öğretim yılı sonuna
kadardır (K3), ikili eğitimde ders numarası devre başınadır (K1).

**Kararlar (18.11.2026; varsayım olarak kullanıcıya bildirildi, itiraz gelmedi):** tahtada okul no + ad +
soyadın baş harfi gösterilir, tam soyad ve T.C. kimlik no tahtaya gitmez; mazerette serbest açıklama yoktur,
seçenekler sabittir; defterde mazeretli yokluk tek "Ö" ile görünür; idare düzeltmesi öğretmen kaydını
silmez (ayrı katman); yok → var düzeltmesinde kısa not zorunludur; geç yalnız her devrenin ilk dersindedir;
teneffüste hangi dersin kastedildiği belirsizse "biten / başlayacak" sorulur.

**Tahta — seçim görünümü (kaydırmasız).** `yoklama-liste` sayfasının içindeki görünümdür; kaydırma alanı
yoktur. Üst satırda öneri düğmesi ("10/A · 3. ders 09:50–10:30 → Listeyi aç") ve öne alınan şubeler (★,
en çok 6; açıklama yazısı yok); solda düzey sütunu (yalnız şube sayısı 15'i geçince; düzey, şube adının
"/" öncesidir); ortada 5 sütunlu (bir düzeyde 20'den çok şube varsa 6) homojen şube ızgarası; sağda iki
sütunlu ders saatleri. Şimdiki ders "● 3. ders · şimdi" diye yazıyla da işaretlidir (renk tek başına
anlam taşımaz); biten ders "bitti" yazar; başlamamış ders soluk ve dokunulamazdır. Çok devreli okulda
başlıkta devre adı durur; devre bilinmiyorsa sütun "Önce şubeyi seçin" der; devresi hiç bulunamayan şubede
saatsiz 1–12 düğmesi çıkar. Ölçüler sabit değildir: ızgaralar kalan alanı paylaşır, yalnız sütun × satır
sayısı saf işlevle seçilir. Şubeye dokununca servis sunucudan o şubenin ders saatlerini ve ders önerisini
alır; ders tekse liste hemen açılır (tek dokunuş). 0.13.1'de ajan şube elle seçilince ders önerisini
atıyordu; ikinci dokunuş ve kaydırma bu yüzden gerekiyordu. Öğretmen ders saatine şubeden ÖNCE dokunduysa
seçim "elle" sayılır ve şube değişince yalnız yeni şubede aynı numara VE aynı başlangıç saati varsa
korunur (sabahın 3. dersi öğlenin 3. dersine dönüşmez); saatsiz görünümden hiç korunmaz. Üst satırda uzun
düzey adı yalnız gösterimde kısalır ("Hazırlık/G" → "Hz/G"); ızgara düğmeleri tam adı taşır.

**Ders ön seçimi (sunucu, tek saf kural `yoklama.ders_kurali`).** Şubenin devresinin o günkü ders saatleri
üzerinde, sunucu saatiyle: (1) süren ders; (2) yoksa 5 dakika içinde başlayacak ders; (3) yoksa son 15
dakikada bitmiş ders; (4) yoksa ön seçim yok. Teneffüste hem biten hem başlayacak ders tutuyorsa ve kimlik
(öğretmen programı) hangisinin kastedildiğini göstermiyorsa ders seçilmez: yanıt iki aday taşır
(`ders_adaylari`), liste doğrudan açılmaz, seçim görünümü iki dersi "biten 2. ders" / "başlayacak 3. ders"
diye vurgular ve tek dokunuşla seçilir. Tahtanın derslik programı o şubeye yalnız birinde ders gösteriyorsa
aday teke iner. Kimlik biliniyorsa (PIN ya da öğretmen USB anahtarı sonrası) öğretmenin programında biten
derste satırı olup başlayacakta olmayana biten, tersine başlayacak ders seçilir. Listenin üst satırında
ders numarası ve saat aralığı en büyük yazıyla durur: yanlış ön seçimin savunması budur.

Devre: şube verilmişse önce derslik programından, bulunamazsa öğretmen programındaki o şube-gün
satırlarının saatlerinden bulunur (sorgu yalnız şube, gün, ders no ve saatleri seçer; ders adı ve
öğretmen adı sorguya girmez); yoksa saatsiz 1–12. Şubesiz istekte devre, penceresi (ilk ders − 5 dk … son
ders + 15 dk) şu anı kapsayan TEK devredir; iki devre birden kapsıyorsa (devir saati) ya da hiçbiri
kapsamıyorsa ders saatleri boş döner ve ön seçim yapılmaz.

Şube önerisi: PIN'siz `/ajan/yoklama/oneri` yalnız tahtanın derslik programını ve şubelerini kullanır;
yanıtı hiçbir öğretmene bağlı değildir. PIN/USB doğrulandıktan sonra `/baslat` ve `/ajan/usb/yoklama`
öğretmenin bugünkü programından öneri ve en çok dört şube ekler (idare anahtarında yok). İkisi aynıysa
ya da yalnız biri varsa ve ders tekse liste doğrudan açılır. İkisi farklıysa liste AÇILMAZ: seçim görünümü
tahtanın şubesi seçili, öğretmeninki ★ satırında açılır (vekâlet ve ders değişimi olağandır). Bu karar
serviste liste isteğinden önce verilir (kod + PIN, USB + PIN ve PIN'siz USB aynı yerden geçer). Hiçbir
durumda şube ya da ders düğmesi programa göre kapatılmaz (0.13.0 kararı: program yalnız ön seçimdir).

**Tahta — öğrenci listesi.** Sıra okul numarasıdır (sunucu sıralar, ajan sırayı korur; numarasız öğrenci
sonda). Etiketin yeni varsayılan biçimi `no_ad_soyadbas`: "123 Ayşe Y."; bu biçimde çakışma çözümü
çalışmaz (numara ayırır). Pango kısaltması soyadın baş harfini yuttuğu için ad kısmını sunucu kısaltır:
eşikten uzunsa ikinci ve sonraki adlar baş harfe iner ("Muhammed E. Y."), hâlâ uzunsa ilk ad kesilir;
soyadın baş harfi her zaman kalır. Eşik sütun sayısına bağlıdır (6 sütun: 16, 7 sütun: 13 karakter).
Göç, kayıtlı `ad_soyadbas` ayarını `no_ad_soyadbas` yapar; "Ayşe Y." ve "1047 A. Y." biçimleri Ayarlar'da
seçilebilir kalır. Etiket sunucuda kurulduğu için güncellenmemiş (eski ajanlı) tahtalarda da numara görünür.

Liste kaydırmasızdır: homojen ızgara, mevcut ≤ 42 ise 6×7, 43–48 ise 6×8, 49–56 ise 7×8; 56'dan çok
öğrenci 56'lık sayfalara bölünür. Sayfalı listede ana düğme bütün sayfalar en az bir kez gösterilene kadar
"Sonraki sayfa ›" olarak çalışır, sonra KAYDET olur (görülmeyen sayfadaki öğrenciler sessizce "var"
sayılmasın); işaretler sayfa değişince korunur. Öğrenci düğmesi iki satırdır: üstte okul no ve durum
yazısı (YOK / GEÇ), altta ad. YOK koyu kırmızı, GEÇ koyu kehribar zemin ve kalın kenardır; yanıp sönme
yoktur. Dokunuş ekranda hemen çizilir (servisin yanıtı beklenmez), servis aynı saf işlevle
(`tahta_ajan/yoklama.sonraki_durum`) eşitler. Alt çubuk "Yok: n · Geç: m · Derste: k/toplam" yazar;
"Temizle" KAYDET ve Vazgeç'ten uzakta, en soldadır ve iki dokunuş ister. Sonuç iletisi "Kaydedildi: n yok,
m geç."dir. Listeden seçim görünümüne dönüp aynı şube ve derse gelince işaretler korunur.

**Geç.** Yalnız şubenin devresinin o günkü planındaki en küçük numaralı derste seçilebilir (sabah ve öğle
devresinin ilk dersi ayrı ayrı; devre bulunamazsa 1. ders). O derste dokunuş döngüsü var → yok → geç →
var, diğer derslerde var ↔ yok'tur. Yeniden açılan listede var olan durum görünür: yok kayıtlı öğrenci tek
dokunuşla geç, geç kayıtlı öğrenci tek dokunuşla var olur. Sunucu ilk ders dışındaki geçi ve aynı
öğrencinin hem yok hem geç gönderilmesini 400 ile reddeder. Geç ayrı tablodadır (`yoklama_gec`), "yok"
sayımına girmez, ayrı sayılır; panelde de aynı sınır geçerlidir.

**Sunucu–ajan uyumu.** Ajan `durum.yetenekler`'e `yoklama_gec` ekler. Sözleşmenin örnek istek ve yanıtları
`tests/yoklama_sozlesme.json`'dadır; iki tarafın testleri bu dosyadan beslenir. Karar tahtanın yeteneğine
göredir: yetenekli ajan `/kaydet` gövdesinde `gec`'i her zaman yollar (boş liste dahil; yoksa 400);
yeteneksiz ajanın kaydı var olan geçi silmez, ona geç öğrenci " (geç)" ekli etiketle gider, teneffüste
biten ders ve iki aday önerilmez. Yeni ajan eski sunucuda geç sunmaz ve `gec` göndermez. `/liste`'deki
`yok` ve `gec` o ders saatinin geçerli durumudur (aşağıdaki birleşim kuralı); kimin kaydı olduğu yanıtta
yoktur. `/kaydet` gövdesi öğretmenin gördüğü tam durumdur ve kaydedenin kendi kaydına yazılır; başka
öğretmenin kaydına dokunulmaz. Yeni alanların hiçbiri (`gec`, `subeler_once`, öneri, adaylar) tahtada
`durum.json`'a, günlüğe, tanılamaya yazılmaz; öğretmene bağlı olanlar ekran yardımcısına yalnız belirteç
varken gider; yoklama kapanınca bellekten atılır. Mazeret, geçmiş gün, tam soyad ve ders adı ajan
yanıtlarına girmez; gelecek ya da bugünkü mazeret `/liste`'yi değiştirmez (0.27.0'dan beri istisna: ayar açıksa yalnız
Görevli/İzinli etiketi gider, §14.4).

**Panel — şube defteri** (`/yoklama/sube`; Yoklama sekmelerinde "Şube defteri", günlük görünümde şube adı
buraya bağlanır). Varsayılan kip **son beş öğretim günüdür**: satırlar öğrenciler (okul no sırası, No + ad
soyad), sütun grupları bitiş tarihinden geriye beş öğretim günü. Öğretim günü, şubenin devresine o gün
ders veren ya da o şubenin yoklama kaydı bulunan gündür; hafta sonu, tatil ve "ders yok" günleri (kayıt
yoksa) atlanır, en çok 30 takvim günü geriye bakılır. Plan dışı bir derse yazılmış kayıt başlığında `*`
ile görünür. Sol yapışkan blok No · Ad · "N gündür" rozeti · beş işaretlik gün şerididir (gün başına tek
işaret: alınan bütün derslerde yok, kısmen yok, tam, alınmadı; mazeretli gün ayrı işaret); sağda yapışkan
yok/geç sayıları. Hücre simgeleri harf + renk + desendir: `·` var, `Y` yok, `G` geç, `Ö` yok ve geçerli
mazeret, `V` idarenin "var" yaptığı hücre, `–` yoklama alınmadı, boş hücre o saatte ders yok (bugünün
başlamamış dersi "henüz başlamadı"). 8 ders × 5 gün 1366 px'te yatay kaydırmasız sığar; sığan tabloda iç
kaydırma yoktur (tek sayfa kaydırması, başlık satırı yapışkan), daha çok sütunda ve dar ekranda tablo kendi
kabında kayar. "Yalnız yokluğu olanlar" süzgeci ve beşer günlük gezgin vardır. Yazdırma A4 yataydır.

"N gündür derste görülmedi" rozeti türetilir, saklanmaz, dışa aktarılmaz, icmale girmez: bitişten geriye,
yoklaması alınmış en az bir dersi olan ve alınan BÜTÜN derslerinde yok olduğu art arda gün sayısıdır.
Yoklama alınmamış gün zinciri ne kırar ne sayılır; sayım beş günle sınırlı değildir (en çok 30 öğretim
günü). Vurgu yalnız zincirde mazeretsiz en az bir gün varsa yapılır (N ≥ 2 düz, N ≥ 3 vurgulu); zincirin
tamamı mazeret kapsamındaysa vurgusuz "N gündür yok (özürlü)" yazar, tür yazılmaz. Sayfa "e-Okul
devamsızlık günü değildir" notunu taşır (K2, K5). Okul geneli kısa liste `/yoklama/son-gunler`'dedir
(N ≥ 2; varsayılan olarak yalnız mazeretsiz günü olanlar). `/yoklama/ogrenci/{id}` bir öğrencinin son 20
öğretim gününü ve mazeret kayıtlarını gösterir; salt okunurdur.

**Gün kipi ve düzeltme katmanı.** Gün başlığından ya da hücreden o günün gün kipine geçilir. Düzenleme tek
"fırça" modelidir ve JS'li ile JS'siz aynı çalışır: üstte yapışkan şeritte Yok / Geç / Var seçilir, hücreye
tıklanınca o durum uygulanır, aynı durumdaki hücreye yeniden tıklamak düzeltmeyi kaldırır (alttaki kayıt
geri görünür). JS yalnız yerinde güncelleme, ok tuşlarıyla gezinme ve `aria-live` iletisi ekler. Düzeltme
öğretmenin/tahtanın kaydına DOKUNMAZ; `yoklama_duzeltme` tablosuna satır ekler (tablo kendi izidir: kim,
ne zaman, hangi durum, not). Aynı kullanıcı aynı hücreyi 60 sn içinde yeniden değiştirirse yeni satır
açılmaz. Yok/geç'i "var"a çeviren düzeltmede not zorunludur (en az 5 karakter, T.C. kimlik no reddedilir,
"ad yazmayın" uyarısı); yok/geç eklemede isteğe bağlıdır. Not JS'siz gönderimler arasında adrese yazılmaz,
sunucu belleğinde 30 dk tutulur. Geç yalnız devrenin ilk dersinde; gelecek ders reddedilir; bugün ve son 7
gün düzenlenir, eskisi salt okunurdur.

Yoklaması alınmamış (`–`) hücre tıklanamaz (409, satır oluşmaz): yalnız yok/geç satırı tutulduğu için kayıt
açmak sınıfın geri kalanını "var" saymak olur. Kayıt panelden yalnız sütun başlığındaki "Alındı" düğmesiyle
ve iki adımda açılır: düğme onay sorusunu tablonun üstünde açar ("işaretlenmeyen herkes derste sayılacak");
o gün alınan bütün derslerde yok olan öğrenciler varsa, varsayılan işaretli seçenekle bu derste de yok
yazılır. Satır işlemleri: "Bütün gün yok" (yalnız kaydı bulunan ders saatlerine; kaç dersin atlandığı
iletide yazar), "Temizle" (satırın düzeltmelerini kaldırır), "Mazeret gir".

**Birleşim kuralı (tek kod: `yoklama_defter.Veri.gecerli_duzeltmeler`/`kumeler`, `hucre_durumu`).** Bir
ders saatinin geçerli durumu: o saatin EN SON KAYDEDİLEN yoklama kaydı; üstüne, o kayıttan eski olmayan en
yeni panel düzeltmesi. Aynı ders saatinin iki kaydı artık birleştirilmez (0.6.0–0.13.1'de birleşimdi):
tahta listeyi geçerli durumla açtığı ve kaydet tam durumu yazdığı için en son kayıt eksiksizdir. Örnek: A
öğrenciyi yok kaydetti, sonra B geç kaydetti → hücre G; A'nın kaydı olduğu gibi durur. Günlük görünüm,
icmal, metin, CSV, panelden giriş formu ve tahtanın `/liste` yanıtı aynı koddan geçer.

Şartname panel düzeltmesinin her kaydı ezmesini öngörüyordu; uygulamada **"en son işlem geçerlidir"**
seçildi: düzeltmeden SONRA tahtadan yeniden kaydedilen yoklama düzeltmenin üstüne geçer. Gerekçe: aksi
halde öğretmene "Kaydedildi" denip kaydı gösterilmiyor, silinen bir kaydın düzeltmesi de sonradan alınan
yeni yoklamayı eziyordu. Düzeltme ve iz satırları silinmez (kayıt silinip o ders saatinin başka kaydı
kalmadıysa düzeltmeleri de silinir). Yan etkiler: kayıt ayrıntısındaki "Düzelt" eski bir kaydı düzeltince o
kayıt en yeni olur ve öbür kaydı da panel düzeltmelerini de örter; aynı saniyedeki düzeltme ve kayıtta
düzeltme kazanır; üstüne kayıt gelen (bayat) düzeltme hücrede görünmez, izi yalnız tablodadır. Bu seçimi
kullanıcı 18.11.2026'da onayladı (§17 soru 65, kapandı).

**Mazeret/izin** (`/yoklama/mazeret`). Form: okul no(ları) (en çok 50), tarih aralığı, tam gün ya da ders
aralığı, tür, isteğe bağlı dayanak. Türler: izinli, mazeretli, görevli (nöbet, yarışma, gezi, okul
görevi). "Raporlu" türü 31.12.2026'da kalktı
(sağlık verisi; §17 soru 235): raporlu öğrenci "izinli" girilir, eski kayıtlar göçle "izinli" oldu.
**Serbest açıklama alanı yoktur** (sağlık verisi ve gerekçe metni birikmesin; belge e-Okul'da ve
dosyasında durur); yerine sabit dayanak seçimi vardır: veli dilekçesi, kurum yazısı, belge sunuldu, idare
izni. Tür saklanır ama mazeret sayfası ve öğrenci görünümünün mazeret bölümü dışında tek "özürlü" (`Ö`)
olarak görünür: hücrede, icmalde, metinde, CSV'de, yazdırmada, erişilebilirlik metninde ve işlem kaydında
tür yoktur. İstisna (kullanıcı kararı 31.12.2026, §17 soru 234): icmal, kopyalanan metin ve CSV "görevli"yi ayırır (`F`).
Tarih: bitiş başlangıçtan önce olamaz, en çok 31 gün; bitiş öğretim yılı bitişini (boşsa bugün +
31 günü) geçemez; başlangıç en çok 31 gün geriye gider (OKY md. 36/7; §17 soru 233; şube defteri
düzeltmesi 7 günde kalır). Ders aralıklı mazerette bütün öğrenciler aynı
devreden olmalıdır; kayıt giriş anındaki devreyi yazar. İki adımdır: önizleme (bulunan ve bulunamayan
numaralar, kapsanan gün ve ders saati, kaçının yok kayıtlı olduğu) yalnız bellekte 10 dk durur, onay atomik
yazar. Kaldırınca tür `iptal` yapılır, dayanak boşaltılır; kayıt listede tür göstermeden "kaldırıldı" diye
30 gün görünür; geriye dönük girilen eski kayıt da girişinden sonra 30 gün listede kalır (kaldırılabilsin). Mazeret AYRI KATMANDIR: öğretmenin kaydını ve panel düzeltmesini değiştirmez; gösterimde
yok + geçerli mazeret `Ö` olur, kaldırılınca asıl durum geri görünür. Tahtada mazeret görünmez (istisna §14.4).

**İcmal, e-Okul işareti, işlem kaydı, saklama.** İcmal hücrelerine `G` ve `Ö` eklendi; CSV'nin SONUNA
"Geç Sayısı" ve "Özürlü Yok Sayısı" sütunları geldi (var olan sütunların sırası değişmedi; yok toplamı
özürlü yokları içerir). Görevli saat (OKY md. 36/3) icmalde `F` ile ve "Görevli" sütununda (yalnız görevli varsa çizilir),
metinde "görevli: 1,2" ile, CSV'nin sonundaki "Görevli Yok Sayısı"nda ayrı sayılır; "Özürlü Yok Sayısı"na girmez, yok
toplamında kalır. Aynı saatte iki kayıt varsa görevli önce gelir. Şube defterinde hücre yine `Ö`'dür. "e-Okul'a işlendi" işareti, işaretten sonra o gün-şubede kayıt, düzeltme ya da
mazeret değişirse "İşlendikten sonra değişti" olur. İşlem kaydına ad, numara, maske, mazeret türü ve tarih
aralığı yazılmaz ("Şube defteri düzeltmesi: 16.11.2026 10/A, 3 hücre"; "Mazeret girildi: 2 öğrenci, 3
gün"); öğrenci kimlikli iz yalnız `yoklama_iz`, `yoklama_duzeltme` ve `yoklama_mazeret`'tedir. Üçü de,
`yoklama_gec` ile birlikte, öğretim yılı sonu imhasına ve "tümünü sil"e girer (aralığı sınırı aşan mazeret
bütünüyle silinir); yalnız geç, düzeltme ya da mazeret kaydı olan pasif öğrenci imhaya kadar silinmez;
şifreli yedek yeni tabloları taşır. Yeni sayfalar ve hücre yanıtı `no-store` döner, yönetici ve idareciye
açıktır; beş günlük görünüm, son günler listesi, öğrenci görünümü ve mazeret listesi dışa aktarılmaz
(yalnız yazdırılır). Şube defteri ve son günler aralığı toplu yükler: sorgu sayısı öğrenci ve şube
sayısından bağımsızdır (uydurma 1200 öğrencide son günler listesi yaklaşık 65 ms).

**Veri modeli (tek göç).** `yoklama.devre` (kayıt anındaki devre; eski satırda boş = türetilir),
`yoklama_gec` (yoklama, öğrenci), `yoklama_iz`'e geç eklenen/çıkarılan sütunları, `yoklama_duzeltme` (tarih,
şube, ders, öğrenci, durum var/yok/geç/kaldır, not, giren, zaman), `yoklama_mazeret` (öğrenci, tarih
aralığı, ders aralığı ya da tam gün, devre, tür, dayanak, giren, oluşturma, iptal zamanı ve eden) ve maske
ayarının çevrilmesi.

**Dosyalar:** sunucu `yoklama.py`, `yoklama_defter.py` (yeni; defter, son günler, mazeret, birleşim),
`panel_yoklama.py`, `panel_defter.py` (yeni uçlar), `maske.py`, `program.py` (`gun_planlari`), `vt.py`;
ajan `servis.py`, `ekran.py`, `yoklama.py` (yeni; ortak saf kurallar); `scripts/ekran_olcum.py`.

**Bilinen sınırlar ve denenmeyenler:** gerçek ETAP'ta dokunma ve gerçek sınıf listesiyle denenmedi; portre
ekran yerleşimi yalnız ölçümle görüldü. Beş gün kipinde ad sütunu dardır (uzun soyad üç noktayla kesilir, tam
ad ipucundadır); plan dışı dersle 40 sütunu aşan şubede tablo kendi kabında kayar. Hücre gezinmesi ok
tuşlarıyladır; sekme sırası kısaltılmadı. Taslaktaki rehberlik/idari görüşme, nöbetçi ve faaliyet
kategorileri, hücre aralığı seçimi ve ders arası yokluk uyarısı uygulanmadı
(`docs/yoklama-yonetimi-tasarimi.md`). Saha adımları: `docs/saha-denemesi.md` §3.14.

### 14.3 Sınıf başkanı USB anahtarı (0.21.0, deneme)

İstek (talep 2): okul, ders yoklamasını öğretmenlere yaygınlaştırmadan önce sınıf başkanlarıyla denemek
istedi. Kullanıcının 21.11.2026 kararları:

- anahtar **şubeye** bağlıdır, kişiye değil; sistemde başkanın adı tutulmaz;
- **öğretmen önceliği** geçerlidir;
- anahtar yalnız kendi şubesinde, o şubenin tahtasında ve o anki derste çalışır; PIN ister, kilit açmaz;
- Ayarlar'da ayrıca kapatılır ve varsayılan kapalıdır.

Bu bölüm iki hükmü daraltır. §14.2'deki "program yalnız ön seçimdir" hükmü (kural 33) başkan anahtarı için
geçerli değildir. "123 Ayşe Y." liste istisnası (kural 18) başkan anahtarıyla açılan listeyi de kapsar. İkisi
de kullanıcı onaylıdır.

| Konu | Karar |
|---|---|
| Sahip | `usb_anahtar.sahip_turu = 'sube'` ve `sube` ('10/A'). Öğrenci kimliği ya da başkanın adı hiçbir tabloya yazılmaz; etiket alanında T.C. denetimi vardır. Kimin taşıdığını idare kendi tutar; bellek el değiştirince yeni anahtar gerekmez |
| Dosya ve ajan | Değişmedi. Anahtar türü dosyada yoktur. Ajan bilinmeyen türü öğretmen sayar ve etiketi ("Sınıf başkanı · 10/A") olduğu gibi gösterir; kod boştur. Panel etiketi tahtaya inmez |
| Ayar | `usb_anahtar.baskan` varsayılan kapalı, `pin_baskan` varsayılan açık (aynı formda nöbetçi `ua_baskan_formu`). USB anahtar ayarı ve ders yoklaması açık değilse çalışmaz. Kapatılınca açık başkan oturumları anında düşer: belirteçler silinir, `oturum_coz` ayarı da denetler |
| Kilit | Hiçbir zaman: `izinler` şube anahtarına `kilit_ac` vermez; `/ajan/usb/kilit_ac` PIN sorulmadan 403 döner |
| Yazma koşulları | Tek yer `yoklama.baskan_denetle`'dir; /liste ve /kaydet'te ikisinde de çalışır. Koşullar aşağıda |
| Kayıt | `kaynak='baskan'`, `kaydeden='baskan:<şube>'`. Birleşim kuralı (kural 34) değişmez: öğretmen sonra alırsa öğretmeninki geçerlidir. İşlem kaydına yalnız şube, ders saati, sayılar ve anahtar kimliği yazılır |
| Panel | Kayıt, günlük görünüm, icmal ve şube defteri kaydı "sınıf başkanı" diye ve sabit notla gösterir ("deneme amaçlı yardımcı kayıttır; öğretmenin yoklamasının yerine geçmez", K5). Şube defterinde ders saati başlığı "b" ile işaretlenir |
| Üretim | Yalnız yönetici, Kişiler ve anahtarlar › USB anahtarlar › Sınıf başkanı anahtarları. Bir ya da birçok şube seçilir. Yanıt PIN pusulasıdır (`no-store`, yönlendirmesiz). Tek şubede düz dosya iner, çok şubede tek seferlik zip iner (5 dk; şube başına klasör + ASCII OKUBENI.txt). Şube başına en çok 2 etkin anahtar vardır (indirilmeyi bekleyen dahil); bir seferde en çok 80 şube |
| Ömür | Şubede etkin öğrenci kalmazsa anahtar geçersizdir. Öğretim yılı sonunda bitiş tarihinden önce üretilmiş şube anahtarları silinir |

Yazma koşulları (sırasıyla):

1. Yalnız anahtarın şubesi yazılabilir; başka şube 400 alır ve tahta seçime döner.
2. Yalnız o şubenin tahtası kullanılabilir: `tahta.subeler` şubeyi içermeli ya da derslik programı o ders
   saatinde şubeyi bu tahtaya koymalı; değilse 409.
3. Yalnız `ders_kurali` penceresindeki ders yazılabilir: süren, 5 dk içinde başlayacak ya da son 15 dk'da biten
   ders; pencere dışı 400. Ders saati hiç bulunamazsa 409 döner ve nedeni ayrı iletiyle söylenir: zil yok, bugün
   ders yok ya da şubenin devresi belirsiz.
4. **Öğretmen önceliği:** o ders saatinde başka kaynaklı kayıt (öğretmen, idare, panel), şube defteri
   düzeltmesi ya da başkan kaydının kayıt sayfasından düzeltilmesi (`yoklama_iz.islem='duzelt'`) varsa 409.

**Oturum.** Başkan oturumunda öğretmen ve kullanıcı yoktur; `yoklama_belirtec` satırında yalnız `anahtar_id`
doludur. Tahtanın önerisi anahtarın şubesidir; ders numarası öneriden gelir.

**Göç** (GOCLER'e tek öğe): `yoklama_belirtec` düşer; `usb_anahtar` üç dallı CHECK ile ve `sube` sütunuyla
yeniden kurulur (var olan idare ve öğretmen anahtarları korunur); `yoklama_belirtec` yeniden kurulur.
Belirteç satırları en çok 15 dk yaşadığı için yükseltme anında açık yoklama ekranı kapanır.

**Dürüst sınır.** §14.1'deki gibi anahtar kopyalanabilir bir dosyadır. Karşı önlemler PIN, dar yetki, öğretmen
önceliği ve anlık iptaldir. Okulun aydınlatma metni öğrencinin arkadaşlarının devam verisini okul adına
işlemesini kapsamalıdır; yoklamayı alma görevi öğretmenindir (OKY md. 86/4-h; §18). Varsayılan kararlar §17 soru 125–135'tedir.

Yerleşim: sunucu `usb_anahtar.py` (şube anahtarı, `BekleyenPaket`, `paket_zip`, `baskan_acik`), `panel_usb.py`
(üretim, pusula, `/ajan/usb/*` başkan dalı), `yoklama.py` (`baskan_denetle`, `oturum_kaynagi`),
`yoklama_defter.py` (defterde işaret), şablon `usb_baskan_pusula.html`.

### 14.4 Görevli ve izinli öğrenciler tahtada (0.27.0, kural 44)

İstek (kullanıcı 15.12.2026): faaliyet için izin verilen öğrenciler sınıfın tahtasında görünsün; öğretmen ders başında
öğrencinin nerede olduğunu merak etmesin. Kullanıcının kararları:

- "öğrencinin hangi sürelerde faaliyette olduğu tahtada görünebilir; özel nitelikli bir kişisel veri değil. zaten
  yoklamada isimler duyuluyor." Bu, kural 35'teki "mazeret tahtaya gitmez" hükmünün bilinçli istisnasıdır;
- "okul saatindeyken dersten hangi mazeretle ayrılan olursa olsun görevli ya da izinli olarak görünsün": tahtada yalnız
  iki etiket vardır. `gorevli` → "Görevli"; `izinli`, `mazeretli` → "İzinli" ("raporlu" türü 31.12.2026'da
  kalktı, "izinli" girilir);
- gösterim: ders başında köşe bildirimi + yoklama listesinde etiket;
- ayar vardır, varsayılan kapalıdır (Ayarlar › Ders yoklaması › Görevli ve izinli öğrenciler).

Akış:

- **Köşe bildirimi** durumdur (`ayar.faaliyet`, `faaliyet.ajan_gorunumu`): her `/ajan/bekle` yanıtında, tahtanın
  şubeleri (`tahta.subeler` + derslik programındaki şimdiki şube) için o anki dersin ilk 10 dakikasında, o ders saatini
  kapsayan geçerli mazeret kaydı olan öğrenciler gider. Öğe: şube, ders no, kalan süre, en çok 12 öğrenci (etiket +
  tür) ve "ve N öğrenci daha"; en çok 4 ders. Ajan listeyi yalnız belleğinde tutar ve kalan süreyle kaldırır.
  Ekran yardımcısı sağ üst köşede 2 dk gösterir, Kapat'la kapanır, odak çalmaz; aynı ders saatleri için bir kez.
  Kilitliyken, tam ekran sayfa (kilit, duyuru, yoklama, sınav, acil) açıkken bekler; ders başının 10 dakikası
  içinde açılırsa gösterilir.
- **Yoklama listesi:** `/ajan/yoklama/liste` yanıtının `faaliyet` alanı `[{id, tur}]`dır. "Var" durumdaki öğrencinin
  düğmesinde "GÖREVLİ" / "İZİNLİ" yazar (mavi zemin); öğretmen yine "yok" işaretleyebilir, o zaman "YOK" yazar.
  Etiket yoklama durumunu, kaydı, şube defterini değiştirmez.
- **Ad biçimi:** yoklama listesinin maskesi (`maske.sinif_etiketleri`, Ayarlar › Ders yoklaması); tam soyad ve T.C. yok.
- **Gitmeyenler:** mazeret türü (izinli/mazeretli), dayanak, tarih aralığı, kaydı giren, geçmiş gün, başka şube.
- **Kapalıyken** iki yolda da `yoklama_mazeret` tablosu okunmaz (test); yanıtta `faaliyet: []` (liste) ya da boş
  liste (bekle). Yoklama kapalıyken bildirim gitmez.

**0.28.0 — yüzer düğmeden açılır, kendiliğinden kaybolmaz** (kullanıcı isteği 15.12.2026; bir tahtada denendi,
"sorunsuz çalıştı. yalnız kaybolan bir duyuru verimli olmayabilir"). Kullanıcının kararları:

- liste yüzer düğmeden **bütün ders boyunca** açılabilir: `faaliyet_ders` yeteneğini bildiren ajana sunucu listeyi ders
  bitene kadar gönderir (`ajan_gorunumu(..., butun_ders=True)`; `kalan_sn` dersin sonuna, en çok 7200 sn); öğede
  `bildir` yalnız dersin ilk 10 dakikasında True'dur. Eski (0.27.0) ajana eskisi gibi yalnız ilk 10 dakika gider;
- ders başındaki bildirim **Kapat'a basılana kadar** kalır (2 dk'lık süre kalktı); ders bitince (liste boşalınca)
  kendiliğinden kapanır.

Tahtada: yüzer düğme menüsünün başında, liste doluyken "Görevli/izinli (N)" öğesi çıkar (N öğrenci sayısıdır, ad
menüye girmez); dokununca aynı köşe bildirimi açılır. Bildirim kendiliğinden yalnız `bildir` doğruyken ve o ders saatleri
için bir kez açılır; ders ortasında açılan ya da kilidi ders ortasında açılan tahtada yalnız düğmeden açılır. Ayrı bir
yüzer düğme ayarı yoktur: öğe, faaliyet ayarı açık ve liste doluyken kendiliğinden çıkar; yüzer düğme bütünüyle
kapalıysa öğe de yoktur.

### 14.5 Telefon kodu: kilit açma ve yoklama (0.31.0, kural 48)

**İstek (28.12.2026):** başka bir okul telefonla kilit açmayı sordu; kullanıcı doğrulama uygulamasının (Google Authenticator)
eklenmesini ve yoklamanın da bu kodla alınmasını istedi. Kullanıcı onayı: "Telefon tanımlayan öğretmende PIN kapanacak
şekilde" → "Evet, başla". Ayrıntılar VARSAYILDI (§17 soru 225–232).

- **Neden TOTP:** telefonun internete ya da okul ağına bağlanması, telefona bizim uygulamamızın kurulması, panelin
  telefona açılması gerekmez. Kod RFC 6238'dir (SHA-1, 6 hane, 30 sn; doğrulama uygulamalarının ortak varsayılanı);
  ± 1 adım saat payı vardır.
- **Tanımlama (`panel_telefon.py`):** yalnız yönetici. Gizli değer önce bellektedir (`TanimDeposu`, 10 dk, kullanıcıya
  bağlı); telefondaki kod doğrulanınca `ogretmen_telefon`'a yazılır. Karekod sunucuda çizilir (`segno`, satır içi SVG);
  sayfa `no-store`'dur. Karekodda yalnız "Tahta Kontrol" ve öğretmen kodu vardır. Saat farkı görülürse sayfa söyler.
- **Doğrulama (`telefon_kod.dogrula`):** her adım bir kez geçer; `son_adim` koşullu UPDATE ile ilerler, kilitte kullanılan
  kod yoklamada da geçmez. Hatalar tahta ve (tahta, kod) katmanlarında PIN'le birlikte sayılır; öğretmen
  katmanı ayrıdır: bütün tahtalarda 10 dk'da 10 hata → 10 dk bekleme (`PinKapisi.telefon_hata`, bellekte). Kalıcı kilit YOKTUR
  (3 haneli kodu bilen öğrenci öğretmeni kilitlemesin); PIN kilidi de telefon kodunu durdurmaz. Kilit ekranında telefonu olan
  ve olmayan öğretmenin yanıtları aynıdır. Yoklama ekranında ise PIN'li öğretmen 10 hatada kilitlenir (423), telefonlu bekler
  (429): bu fark bilinen sınırdır.
- **USB anahtar yedektir:** `pin_ogretmen` açıkken takılı anahtarda öğretmenin PIN'i sorulur, telefonu tanımlı olsa da
  (`pin_dogrula(usb=True)`); PIN'i hiç yoksa telefon kodu. Sayaçları ayrıdır (`PinKapisi.usb`). Kullanıcı onayı 28.12.2026.
- **Kilit:** `/ajan/telefon/kilit_ac` yalnız telefon kodunu kabul eder; PIN hiçbir öğretmende kilit açmaz. Sınav
  penceresinde, acil yayında, ayar kapalıyken 409. Tahtada kod sayfası 90 sn boşta kalınca kapanır (bekleme sürerken açık kalır).
- **Yoklama:** `/ajan/yoklama/baslat` sözleşmesi değişmedi; ayrımı sunucu yapar, bu yüzden eski ajanla da çalışır.
- **Geçiş hakkı:** kilit açılınca sunucu 5 dk geçerli, tahtaya bağlı, tek kullanımlık bir belirteç verir; ajan yalnız
  belleğinde tutar. Tahta yeniden kilitlenince, süre dolunca, telefon değişince ya da
  kaldırılınca düşer; USB anahtar takılıysa kullanılmaz; geçersizse olağan PIN sayfası açılır.
- **Gizli değer özetlenemez:** kodu hesaplamak için gerekir. Veritabanı yalnız sunucu hesabına ve yöneticiye açıktır, yedek
  şifrelidir; bu sınır sürüm notunda yazılıdır.
- **Yapılmayanlar:** çevrimdışı doğrulama (gizliyi tahtaya indirmek gerekirdi; kural 5), sınav gözetmen kodu yerine
  geçme, panel girişi, telefona uygulama ya da bildirim.

## 15. Altyapı: şifreli yedek, sunucu adresleri, envanter, arıza (0.7.0)

Aşama 6'nın çekirdeği (6A). Windows hizmeti 0.8.0'da geldi (K8, §15.6); ajan paketi imzası
(sürüm anahtarını kim tutacak kararı gerekir) hâlâ sonraya bırakılmıştır. Göç: `tahta`'ya
`envanter_json, envanter_ozet, envanter_zamani, donanim_kimligi, demirbas_no, envanter_notu`;
yeni `ariza`, `ariza_hareket` tabloları (`user_version` 6).

### 15.1 Şifreli yedek

- **Biçim:** tek dosya `.tkyedek` = başlık (JSON: KDF değiştirgeleri, alıcı açık anahtarı, geçici
  açık anahtar, nonce) + AES-256-GCM ile şifreli ZIP (`tahta-kontrol.db` SQLite yedek API'siyle
  tutarlı görüntü, sunucu sertifikası ve anahtarı, `bilgi.json`). Başlık şifrelemenin ek verisidir;
  değiştirilirse çözme düşer. Okul adı yalnız şifreli içerikte durur.
- **Anahtar:** yedek parolası (en az 12 karakter) scrypt (n=2^17, r=8, p=1) ile X25519 özel anahtara
  çevrilir; sunucuda **yalnız açık anahtar** saklanır. Bu yüzden sunucu parolayı bilmeden her gün
  yedek alabilir ama yedeği açamaz; sunucu diski çalınsa da eski yedekler açılmaz. Parola
  belirlenirken hesap parolası yeniden istenir. Parola unutulursa yedekler açılamaz.
- **Zamanlama:** 0.12.1 geliştirmesinde otomatik yedek ve geri yükleme kalıntılarının temizliği
  tek bir arka plan işinde yürür; yavaş ikinci disk diğer zamanlayıcı işlerini bekletmez.
  Önceki iş bitmediyse yeni tur yedek başlatmaz. İş hataları günlüğe yazılır; sonraki tur
  yeniden denenebilir. Parola varsa, program en az 5 dk açıksa ve bugünün
  (Europe/Istanbul) günlük yedeği yoksa alınır; başarısızsa 30 dk sonra yeniden denenir. Aynı gün
  ikinci günlük yedek üretilmez. Saklama: günlük yedeklerden en yeni N (3–90, varsayılan 14), elle
  alınanlardan en yeni 10; elle alınanlar ayrıca N günden eskiyince silinir (KVKK: seyrek alınan elle
  yedek süreli silinen veriyi süresiz taşımasın). Aynı kurallar ikinci kopya klasörüne de uygulanır.
  İsteğe bağlı ikinci kopya klasörü (başka disk/sürücü); klasöre yazılamazsa ayar kaydedilmez. İzin
  komutu (`yedek.izin_komutu`) 6A'da programı çalıştıran Windows hesabına, hizmet kipinde (6B)
  LocalService'e (`*S-1-5-19`) yazma izni verir. Yedek, göç ve geri yükleme aynı kilitte (`vt.KILIT`) çalışır.
  Kapanış önce yeni yedek kabulünü kapatır ve zamanlayıcıyı uyandırır; HTTP, zamanlayıcı ve
  süren yedek toplam en çok 16 saniye beklenir (Windows hizmeti ipucu 20 saniye).
  İşletim sisteminde takılmış disk I/O'su Python iş parçacığından zorla iptal edilemez;
  süre dolarsa uyarı yazılır ve daemon işi süreç kapanırken sonlanır. Dosyanın atomik
  değiştirilmesi mevcut tamamlanmış yedeği korur; yarıda kalan `.yeni` dosyası yedek sayılmaz.
- **Parolasız yedek yoktur:** parola belirlenene kadar panoda kırmızı şerit durur.
- **Geri yükleme** yalnız sunucu bilgisayarından (127.0.0.1) ve yöneticiyle; ilk kurulumda
  (kullanıcı yokken) oturumsuz ama yine yalnız yerelden ("Yedekten geri yükle" bağlantısı). Akış:
  dosya + parola → denetim (sihirli bayt, başlık, KDF sınırları, parola, GCM, ZIP içinde tam dört
  dosya ve boyut sınırı, `integrity_check`, şema sürümü, sertifika/anahtar eşleşmesi) → önizleme
  (yedek tarihi, okul adı, tahta ve kullanıcı sayısı, parmak izleri; sertifika farklıysa kırmızı
  uyarı) → onay → **program kapatılıp açılınca** uygulanır: bugünkü dosyalar
  `geri-yukleme-oncesi/<zaman>/` klasörüne taşınır, yedektekiler yerleşir, oturumlar silinir. Hata
  olursa taşınanlar geri konur. Onaydan sonra da yeniden açılıştan önce vazgeçilebilir. Başarısız
  denemeye 10 dakikada 5 sınırı vardır.
- **Sapma (şartnameden):** onaylanan yedek açılışta parolasız uygulanabilsin diye denetlenmiş içerik
  çözülmüş olarak `geri-yukleme/bekleyen/` altında (canlı veritabanıyla aynı klasör izinlerinde)
  bekler; vazgeçilince ya da uygulanınca silinir, onaylanmadan 24 saat bekleyen kendiliğinden silinir.
  Parola ya da özel anahtar diske hiç yazılmaz. `geri-yukleme-oncesi/` altında yalnız en yeni klasör
  kalır, o da N günden eskiyince silinir (zamanlayıcının yedek işi budar; işlem kaydına düşer).
- **KVKK:** şifreli yedekler, öğretim yılı sonunda silinen kişisel verinin (sınav, yoklama, boş
  ders uyarısı) kopyasını yedek saklama süresi kadar daha taşır; Yedekler ve Ayarlar sayfası bunu yazar. Arayüzde mevzuat
  atfı yoktur (dayanak: KVKK md. 12/1, §18).

### 15.2 Sunucu adres listesi

- Ayarlar › Sunucu adresleri: en çok 5 adres (IP ya da DNS adı, `https://`, yol yok, yerel adres
  değil). İlk satır birincildir (kurulum betiği bunu kullanır; `kur.sh` listeyi de `ajan.json`'a
  `sunucular` olarak yazar). Eski tek adres ayarı (`sunucu_adresi`) okunur ve ilk kayıtta taşınır.
- Liste **durum tabanlıdır**: her `/ajan/bekle` yanıtında `ayar.sunucu_adresleri` (boşsa hiç
  gönderilmez). Ajan listeyi aynı kurallarla süzer, farklıysa `ajan.json`'a yazar; boş ya da hiç
  gelmeyen listede kendi listesine dokunmaz.
- Ajan bir adrese art arda **3 bağlantı hatasında** (parmak izi hatası dahil; HTTP 401/403/5xx
  dahil değil, çünkü sunucuya ulaşılmıştır) sıradaki adrese geçer; birincil olmayan bir adreste ilk
  başarılı yanıtta onu kalıcı birincil yapar ve olay kaydı düşer. Üstel bekleme (2→30 sn) ve
  `CEVRIMDISI_SN` (kural 3) değişmez.
- Panel: "n/m tahta güncel adres listesini aldı" (ajanın bildirdiği liste özeti sunucununkiyle
  karşılaştırılır), tahta sayfasında bağlandığı adres ve "listede yok" uyarısı, panoda "bu
  bilgisayarın adresi listede yok" şeridi (listede DNS adı varsa uyarılmaz).
- Adres habersiz değişirse tahtalar listeyi alamaz; çözüm: eski IP'yi geri vermek, listeye
  önceden DNS adı koymak ya da tahtada `sudo tahta-ajan sunucu https://YENİ:8788` (parmak izi
  tutmazsa ya da ulaşılamazsa hiçbir şey yazmaz). Ağ taraması ve yayınla keşif bilerek yoktur
  (kurum ağında saldırı sayılabilir; alt ağlar ayrı olduğundan yayın zaten ulaşmaz).

### 15.3 Envanter

- Ajan donanım okumalarını (`sistem.donanim_bilgisi`: DMI üretici/model/seri, anakart, BIOS,
  işlemci, bellek, diskler — takılı USB bellek hariç, dokunmatik aygıt adları, fiziksel ağ
  arayüzleri ve MAC, işletim sistemi, çekirdek, ETAP paketleri, Python) açılışta ve 6 saatte bir
  yeniler; ekran çözünürlüğü bağlı ekran yardımcısından gelir. Yer tutucu seri numaraları ("To be
  filled by O.E.M." vb.) boş sayılır.
- Envanter yalnız sunucu `envanter_iste` deyince (sunucuda yoksa ya da özet farklıysa) ya da
  "Envanteri yenile" (`envanter` komutu) ile gider; aynı özet ikinci kez gönderilmez.
- **Girmez:** hesap/kullanıcı adları, ev dizinleri, dosya adları, makine adı, açık kalma süresi
  (kural 6). Seri no, MAC, model **cihaz** verisidir.
- Panel: Envanter sayfası (sıralanabilir tablo; CSV: UTF-8 BOM, `;`, formül kaçışı, MAC ve IP
  dahil), tahta sayfasında envanter kartı ve yöneticinin girdiği demirbaş no/not. Seri no iki
  tahtada aynıysa "başka tahtada da var" rozeti (kopyalanmış disk belirtisi). Donanım kimliği
  (ürün seri no, yoksa anakart seri no) dolu→farklı dolu değişirse işlem kaydı ve panoda "Donanım
  değişti" rozeti; yönetici "Gördüm" diyene kadar durur. Bağlantı kesilmez (yanlış alarm dersi
  rehin almasın); karar yöneticinindir.

### 15.4 Arıza bildirimi

- **Tahtadan:** menüde "Arıza bildir" (`tahta-ariza.desktop` → `tahta-ajan ariza`). Kullanıcı
  yetkisiyle açılan ayrı bir GTK3 penceresidir (ekran yardımcısının sayfalarına dokunmaz): sekiz iri
  tür düğmesi ("Açılmıyor" yalnız panelden), isteğe bağlı 300 karakterlik açıklama, sabit "Kişi adı
  yazmayın" notu. Pencere servise yerel soketle `merhaba arayuz=komut` + `ariza` yollar; tahtanın
  adı, eski kayıtlar ve hiçbir arıza metni tahtada gösterilmez. Pencere varsayılan tahta paletiyle
  çizilir (okulun renkleri yalnız servisten ekran yardımcısına gider).
- **Servis:** kategori ve açıklamayı denetler, saatte 3 bildirim ve en çok 10 bekleyen kayıt sınırı
  koyar, kaydı `durum.json`'daki kuyruğa yazar (yalnız hesap SINIFIYLA) ve hemen iletmeyi dener.
  Sunucu 5 sn içinde `ariza_alindi` derse pencere "Arıza kaydı iletildi.", demezse "Kayıt tahtada
  bekletiliyor; sunucuya ulaşınca iletilecek." der. Kuyruk sonraki her bağlantıda gönderilir;
  7 günde iletilemeyen kayıt atılır. Aynı kayıt iki kez gelse de (`yerel_id`) tek kayıt olur.
  Onaylanmamış ya da kayıtsız tahta bildiremez.
- **Panelden:** Arızalar sayfası ve tahta sayfası; iki rol de açar ve izler. Durumlar: Açık →
  İnceleniyor / Çözüldü / İptal; İnceleniyor → Açık / Çözüldü / İptal; Çözüldü → Açık; İptal
  sondur. Her değişiklik hareket geçmişine ve işlem kaydına düşer; kayıt silinmez. Süren arıza
  sayısı menüde ve pano kartında rozetle görünür.
- **KVKK:** açıklama serbest metindir; her giriş yerinde "Kişi adı yazmayın" notu, 300 karakter;
  T.C. kimlik numarasına benzeyen sayı panelde reddedilir, tahtadan gelende metin kaydedilmez
  (kayıt alınır ki kuyruk tıkanmasın).

### 15.5 Geriye uyum

- Eski ajan (0.6 ve öncesi) + yeni sunucu: yeni yanıt alanlarını yok sayar; panel "Envanter ve
  arıza bildirimi için ajanı güncelleyin" der, "Envanteri yenile" o tahtayı atlar.
- Yeni ajan + eski sunucu: liste, `envanter_iste`, `ariza_alindi` gelmez; liste değişmez, envanter
  gönderilmez, arıza kuyrukta 7 gün bekler.
- Windows hizmeti (§15.6) tahta arayüzünü değiştirmez: aynı kapı, aynı sertifika (taşınır), aynı uçlar.
  Ajanın yeniden kurulması gerekmez.

### 15.6 Windows hizmeti (K8, 0.8.0)

Sunucu bilgisayar açılınca, kimse oturum açmadan başlar. 0.8 öncesinde sunucu, oturum açan
kullanıcının denetim penceresiydi ve `{commonstartup}` kısayoluyla **her oturum açan kullanıcıda**
kendi verisiyle açılabiliyordu.

**Seçim: pywin32 ile gerçek Windows hizmeti** (`pywin32>=308`, yalnız Windows; PSF lisansı).
- Derleme anında PyPI'den gelen bir Python kitaplığıdır; kuruluma ayrı ikili araç (NSSM, WinSW)
  girmez, kurulumda internet gerekmez. PyInstaller'la hizmet barındırma (`servicemanager`) olgun,
  yaygın bir yoldur.
- Reddedilen: **Görev Zamanlayıcı "sistem açılışında"** — düzgün durdurma (`net stop`), durum
  sorgusu ve çökmede yeniden başlatma vermez; kurucunun görev kaydı yetki hatalarına açıktır.
  **ctypes ile elle hizmet protokolü** — ek bağımlılık yok ama sahada hiç denenmemiş kendi
  kodumuz olurdu. **NSSM/WinSW** — üçüncü taraf ikili.
- `tahta_sunucu/hizmet.py` içe aktarılırken pywin32 istemez (Linux ve testler); pywin32 yalnız
  `TahtaKontrol.exe hizmet` çalışırken yüklenir. Hizmetin işi saf Python `govde()`'dedir.

**Hesap: Yerel Hizmet (`NT AUTHORITY\LocalService`)**, en az yetki. 8787 ve 8788 ayrıcalıksız
kapılardır; sunucunun sistem ayarı değiştirmesi gerekmez. SYSTEM seçilmedi: panelde ya da bir
kitaplıkta açık bulunursa bütün bilgisayar ele geçmesin. Bedeli: yedeğin ikinci kopyası ağ
paylaşımına yazılamaz (Yerel Hizmet ağda anonim görünür); yerel disk/USB çalışır (açık soru 42).

**Kayıt** (kurucu, `sc.exe`): `TahtaKontrol`, "Tahta Kontrol Sunucusu", `start= auto`,
`binPath= "…\TahtaKontrol.exe" hizmet`; çökmede 5 sn, 5 sn, 30 sn sonra yeniden başlatma
(`sc failure … reset= 86400`, `failureflag 1`). Hizmet zaten varsa `sc config` ile güncellenir.
Hizmet yöneticisi dışından `TahtaKontrol.exe hizmet` çalıştırılırsa (1063) sessizce 2 koduyla çıkar.

**Veri dizini** (`ayar.veri_dizini_sec`):
1. `TAHTA_VERI_DIZINI` her şeyi ezer (deneme, derleme duman testi).
2. Paketli Windows programı → `%PROGRAMDATA%\TahtaKontrol` (hizmet ve kurucu).
3. Windows'ta geliştirme (`uv run`) → `%LOCALAPPDATA%\TahtaKontrol` (eskisi gibi).
4. Diğer → XDG yolu.

Hizmet günlüğü `gunluk\sunucu.log` (5 MB × 3); başlama/durma ve açılmama nedenleri ayrıca Olay
Görüntüleyicisi > Windows Günlükleri > Uygulama'ya yazılır.

**İzinler** (kurucu, SID'lerle; Türkçe Windows'ta grup adları yerelleştiği için ad kullanılmaz):
`icacls "%ProgramData%\TahtaKontrol" /inheritance:r /grant:r *S-1-5-18:(OI)(CI)F *S-1-5-32-544:(OI)(CI)F *S-1-5-19:(OI)(CI)M`.
Yalnız SYSTEM, Administrators ve Yerel Hizmet erişir; sıradan kullanıcılar veritabanını, sertifika
anahtarını ve yedekleri okuyamaz (ProgramData'nın varsayılanı Users'a okuma verir; devralma bu
yüzden kesilir). Taşınan dosyalar `icacls … /reset /T` ile klasörün izinlerini devralır.

**Eski veriyi taşıma** (`tahta_sunucu/tasima.py`). Kurucu yönetici yetkisiyle
`TahtaKontrol.exe tasi --hedef "%ProgramData%\TahtaKontrol" --tercih "<kurucuyu çalıştıranın %LOCALAPPDATA%>\TahtaKontrol"`
çağırır; hizmet hesabı kullanıcı profillerini okuyamadığı için taşıma hizmette değil kurucudadır.
Sertifika değişirse bütün tahtalar koptuğu (kural 4) için kurallar sıkıdır:
- **Hedefte veri varsa** (veritabanı ya da sertifika) hiçbir şey taşınmaz; hedef kazanır (kod 11).
  0.8.0'dan sonraki her yükseltme bu yoldan geçer.
- **Adaylar:** kurucuyu çalıştıran hesabın klasörü ve bilgisayardaki bütün profillerin
  (`ProfileList` + Users klasörü; yalnız okunur) `AppData\Local\TahtaKontrol` klasörleri; içinde
  veritabanı ya da sertifika olan ve `TASINDI.txt` taşımayanlar. Hiç yoksa ilk kurulum (kod 10).
- **Seçim:** tek aday → o. Birden çoksa (başlangıç kısayolu her oturumda programı açtığı için
  mümkündür) tahtaların **en son bağlandığı** (onaylı tahtaların en yeni `son_gorulme`'si)
  veritabanı; hiçbirinde tahta yoksa kurucuyu çalıştıran hesabınki; o da yoksa **seçim yapılmaz**
  (kod 20). Adayların veritabanı geçici bir kopyada okunur; kaynağa yazılmaz.
- **Kopyalama:** bütün dosyalar (veritabanı ve `-wal` dosyası, sertifika ve anahtar, `yedekler\`,
  `goc-oncesi\`, `marka\`, bekleyen geri yükleme…) kopyalanır; günlükler ve `-shm` kopyalanmaz,
  sembolik bağ izlenmez. Her dosyanın SHA-256'sı karşılaştırılır, veritabanı `integrity_check`'ten
  geçer, sertifikayla anahtar birlikte olmalıdır. Hata → bu taşımanın oluşturduğu dosyalar silinir
  (kod 21). Başarı → kaynağa yalnız `TASINDI.txt` yazılır; **eski klasör silinmez** (geri dönüş:
  eski sürüm yeniden kurulursa eski veri yerindedir; ama o günden sonraki değişiklikleri taşımaz).
- **Belirsizlik ya da hata** → hedefe `TASIMA-BEKLIYOR.txt` (adaylar, tahta sayıları, son temas,
  çözüm adımları) yazılır; hizmet bu dosya durdukça **açılmaz** (yeni sertifika üretmesin), kurucu
  hizmeti başlatmaz ve bitişte kırmızı uyarı gösterir. Çözüm: doğru klasörü
  `TahtaKontrol.exe tasi --hedef … --kaynak …` ile vermek ya da dosyaları elle kopyalayıp işareti
  silmek; eski veri gerçekten istenmiyorsa yalnız işareti silmek. Taşıma programı hiç
  çalışamadıysa kurucu işareti kendisi yazar.
- **Kesinti** (süreç öldürülür, elektrik gider; istisna yolu çalışmaz): kopyalama ve doğrulama
  hedefteki `.tasima-gecici` dizininde yapılır; hedef ancak her şey doğrulanınca dolar. Yerleştirme
  `TASIMA-SURUYOR.txt` işaretiyle yapılır (önce sertifika çifti ve diğer dosyalar, en son
  veritabanı; aynı birimde yeniden adlandırma). Sonraki çalıştırma geçiciyi siler; işaret kalmışsa
  hedefteki yarım dosyaları `yarim-tasima-<zaman>` klasörüne **kaldırır** (silmez) ve baştan taşır.
  İşaret durdukça hizmet açılmaz (yarım kopyayla boş veritabanı açılıp tahtalar reddedilmesin).
- **Geri dönüşten sonra yeniden yükseltme:** hedef dolu olsa da, `TASINDI.txt` taşıyan bir eski
  klasördeki veritabanı (ya da `-wal`) `TASINDI.txt`'den 2 dakikadan fazla sonra değişmişse eski
  sürüm o klasörde kullanılmış demektir: kod 20, `TASIMA-BEKLIYOR.txt` iki kopyayı tahta sayısı ve
  son temasla yazar; hizmet başlatılmaz. Seçenekler: (A) eski klasör doğruysa hedefteki veri
  dosyaları kenara alınır, eski klasördeki `TASINDI.txt` silinir, `tasi --kaynak`; (B) hedef
  doğruysa eski klasörün adı değiştirilir ya da silinir.
- **Kurucu yükseltmede** hizmeti durdurmadan önce `start= demand` ve boş `sc failure` eylemleri
  yazar: çökme döngüsündeki hizmeti hizmet yöneticisi dosya kopyalanırken yeniden açmasın; ikisi
  de kayıt adımında geri yazılır.

**Kurulum ve yükseltme akışı** (`tahta-kontrol.iss`):
1. Hazırlık: hizmet varsa `net stop` (durana kadar bekler); sonra `taskkill /F /T /IM TahtaKontrol.exe`
   — 0.8 öncesi oturum programı (her oturumda) ve durum pencereleri kapanır. SQLite işlenmiş
   kayıtları diske yazmıştır; son yazılar `-wal`'daysa o da taşınır.
2. Dosyalar; eski `{commonstartup}\Tahta Kontrol.lnk` silinir (hizmetle ikinci sunucu açmasın).
   0.21.0: "durumsimgesi" görevi seçiliyse `{commonstartup}\Tahta Kontrol durum simgesi.lnk` kurulur, seçili
   değilse silinir (aşağıda "Bildirim alanı durum simgesi").
3. Veri klasörü, izinler, taşıma, izinlerin devralınması, hizmet kaydı, güvenlik duvarı (8788,
   eskisiyle aynı kural adı), taşıma güvenle bittiyse `net start`.
4. Bitiş sayfası taşımanın sonucunu ve uyku notunu yazar; taşınamadıysa ayrıca kırmızı ileti.

**Kaldırma:** `net stop`, açık pencereler kapatılır, `sc delete`, güvenlik duvarı kuralı silinir.
`%ProgramData%\TahtaKontrol` **silinmez** (veritabanı, sertifika, yedekler); kaldırıcı bunu söyler.

**Durum penceresi** (`pencere.py`; kısayollar açar, kullanıcı oturumunda çalışır, hizmetin
verisine dokunmaz, günlüğü `%LOCALAPPDATA%\TahtaKontrol\pencere.log`). Açılışta
`http://127.0.0.1:8787/yerel/durum` (2 sn) ve `sc query TahtaKontrol` ile kip seçer; hizmet
yeni başlıyorsa 20 sn yanıt bekler:
- **Çalışıyor:** sürüm, yerel ve ağ adresleri, uyarılar (yedek parolası yok, son yedek eski ya da
  başarısız, uyku), "Paneli aç", "Kapat". Pencereyi kapatmak sunucuyu durdurmaz.
- **Hizmet kurulu ama yanıt yok:** "Sunucu hizmeti çalışmıyor; kilitler 90 saniye sonra tahtadan
  açılabilir", günlük yerleri, `TASIMA-BEKLIYOR.txt` olasılığı, "Hizmeti başlat" (UAC sorar),
  "Yeniden dene".
- **Paketli program ama hizmet yok:** "Kurucuyu yeniden çalıştırın". Pencere sunucu **açmaz**
  (hizmetle çift çalışma olmasın).
- **Geliştirme** (`uv run … pencere`, hizmet yok ve yanıt yok): eskisi gibi sunucuyu pencerede
  çalıştırır. Yanıt veren bir sunucu varsa ikincisini açmaz.
- **Okunamadı** (0.21.0): `/yerel/durum` yanıt vermiyor ve `sc query` de okunamıyorsa pencere "Sunucunun
  durumu okunamadı" der ve "Yeniden dene" düğmesini gösterir. "Kurulu değil" yalnız `sc` 1060 döndürdüğünde
  denir. "Hizmet yeni başladı" yalnız START_PENDING/CONTINUE_PENDING durumunda ya da bu pencereden "Hizmeti
  başlat" dendikten sonra yazar.

**Bildirim alanı durum simgesi (0.21.0; talep 4).** Kurulu programda durum penceresi tek bir Tk köküyle
çalışır (`pencere.DurumUygulamasi`). X ya da "Gizle" pencereyi gizler; süreç bildirim alanında simgeyle kalır
ve ilk gizlemede bir balon çıkar. Çıkış, simge menüsündeki "Çık"tır.

- **Durum:** simge yalnız durumu gösterir. Yeşil sunucunun yanıt verdiğini, gri başlatılıyor, yanıt yok ya
  da okunamadı durumunu, kırmızı hizmetin durduğunu ya da kurulu olmadığını söyler.
- **Okuma** (`tepsi.DurumIzleyici`): ayrı iş parçacığında 15 sn arayla `127.0.0.1:8787/yerel/durum` ve
  `sc query` okunur. Açılışta ve "Hizmeti başlat"tan sonraki 20 sn boyunca aralık 1 sn'dir.
- **İpucu ve balon:** ipucu en çok 127 karakterdir; ipucu ve balon ağ adresi, okul adı ya da kişi verisi
  taşımaz. Hizmet "çalışıyor"dan "durdu"ya geçince bir kez balon çıkar.
- **Menü:** Paneli aç (yalnız sunucu yanıt verirken etkin) · Durumu göster · Hizmeti başlat (yalnız hizmet
  STOPPED iken; UAC) · Çık.
- **Simge katmanı** (`tepsi.Tepsi`): pywin32 `Shell_NotifyIcon` kullanılır; yeni bağımlılık yoktur. pystray +
  Pillow düşünüldü, iki yeni bağımlılık getirdiği için seçilmedi.
  - Simge kendi iş parçacığında, görünmeyen üst düzey bir pencere ve ileti döngüsüyle çalışır. Explorer
    yeniden başlayınca TaskbarCreated ile simge yeniden eklenir; ileti penceresi (`HWND_MESSAGE`) bu yayını
    almadığı için kullanılmaz.
  - Menü seçimi kuyruğa düşer; Tk onu `after` ile ana iş parçacığında okur.
  - Simge penceresine gelen WM_CLOSE "Çık" sayılır.
- **Tek örnek:** her oturumda tek örnek vardır (mutex `Local\TahtaKontrolDurum`). İkinci açılış var olan
  pencereyi gösterir; gizli açılış ikinciyse sessizce çıkar.
- **Simge dosyaları:** `scripts/durum_simgeleri.py` ile üretilir (saf Python ICO; 16/24/32 px):
  `packaging/windows/durum-*.ico`; pakette `tahta_sunucu/simgeler/`.

**Başlangıç kısayolu istisnası (kullanıcı kararı 21.11.2026).** Kurucuda "Oturum açılınca durum simgesini
göster (bildirim alanı; sunucuyu açmaz)" görevi vardır ve işaretli gelir. Görev
`{commonstartup}\Tahta Kontrol durum simgesi.lnk` → `TahtaKontrol.exe pencere --gizli` kısayolunu kurar.
`pencere --gizli` pencere açmadan yalnız simgeyi getirir ve sunucu **açmaz**.

Bu kısayol kural 28'in yasağına girmez. Kural 28'in yasakladığı, oturum açılınca SUNUCU başlatan kısayoldur;
o kısayol çift sunucuya, kullanıcı başına veriye ve taşıma belirsizliğine yol açıyordu. Simge sunucu açmadığı
için bu tehlikeyi geri getirmez.

- Eski `Tahta Kontrol.lnk` yine silinir.
- Görev seçilmezse önceki kurulumdan kalan simge kısayolu `[InstallDelete]` ile silinir.
- `test_kurucu_betigi_hizmeti_kurar_ve_eski_baslangic_kisayolunu_siler` başlangıç klasöründe yalnız bu
  satıra izin verir.

Simge her oturumda o kullanıcının kendi sürecidir; hizmet oturum 0'da çalıştığı için simgeyi kullanıcı
süreci çizer. Windows 11 yeni simgeyi taşma alanına koyar; program görev çubuğuna sabitlemeyi zorlamaz.
Varsayılan kararlar §17 soru 120–124'tedir.

**Geri yükleme** (§15.1): hizmet kipinde onaydan 2 sn sonra süreç 75 koduyla çıkar; hizmet
yöneticisi 5 sn sonra yeniden başlatır, yedek açılışta yerleştirilir. `/yerel/durum`'un `hizmet`
alanı hizmet kipinde `true` döner.

**Çift çalışmayı önleme:** sunucu açan başlangıç kısayolu silinir (0.21.0'ın durum simgesi kısayolu
sunucu açmaz); paketli pencere ve simge sunucu açmaz; iki sunucu aynı kapıyı tutamaz (ikincisi
"kullanımda" ile açılmaz).

**Bilinen sınırlar:** bilgisayar uyku/hazırda beklemeye geçerse hizmet durmuş sayılır (pencere ve
kurucu uyarır, güç ayarı değiştirilmez). Gerçek hizmet kurulumu ve PyInstaller paketinde pywin32'nin
hizmet olarak çalışması henüz yönetici yetkili bir denemede doğrulanmadı (saha-denemesi.md §3.7).

### 15.7 Yeni sürüm denetimi (0.13.1)

Sunucu günde en çok bir kez GitHub'daki "son sürüm" kaydına bakar ve yeni sürüm varsa panoda yalnız
yöneticiye haber verir; indirme ve kurma yapmaz. İstekle hiçbir bilgi gitmez, tahtalar kendiliğinden internete çıkmaz (§9.1),
ayar kapatılabilir, internet yoksa program etkilenmez (yalnız Ayarlar'da "GitHub'a ulaşılamadı" yazar).
Şema değişmedi: `ayar.guncelleme_denetimi` ve `ayar.guncelleme_durumu`. Ayrıntı ve gerekçeler §9.1'dedir.

Bilinen sınırlar: hizmet Yerel Hizmet hesabıyla çalıştığı için kullanıcıya özgü vekil (proxy) ayarını
görmez; vekil zorunlu ya da GitHub'ı engelleyen ağda sonuç hep "ulaşılamadı" olur ve yeni sürüm elle
izlenir. Kurulu (PyInstaller) programda sistem sertifika deposunun bulunduğu henüz denenmedi
(saha-denemesi.md §3.13).

## 16. Yol haritası

| Aşama | İçerik | Durum |
|---|---|---|
| 0–1 | Sunucu, ajan, kayıt, pano, kilit, duyuru, kapatma, tanılama, güncelleme, otomatik kapatma | 0.1.2 — ETAP'ta denenecek |
| 1.5 | Görünüm ve okul kimliği: okul logosu ve renkleri, yeni panel ve tahta ekranı tasarımı | 0.2.0 — ETAP'ta denenecek |
| 2 | Duyuru zamanlama ve hedef grupları (bina, kat, düzey, devre, gruplar, CSV), acil durum ve tatbikat yayını | 0.3.0 — Debian 12 kabında denendi; ETAP'ta denenecek |
| 3 | Ders programı ve zil saatleri (Okul Zili'nden ya da elle), derslik programı, programa bağlı otomatik kilit/açma, istisnalar, boş geçen ders uyarısı | 0.4.0 — Debian 12 kabında denendi; ETAP'ta denenecek. Oturum temizliği sonraya (§12) |
| 4 | Kelebek sınav duyurusu ve sınav kipi (Kelebek Sınav verisinden, maskeli liste), sınav yoklaması | 0.5.0 — Debian 12 kabında denendi; ETAP'ta ve gerçek Kelebek çizelgesiyle denenecek. Tablo gösterimi, tahtadan sınav ekranını kapatma ve sayfalı ızgara sonraya (§13) |
| 5 | Ders yoklaması (öğretmen kodu + PIN, e-Okul sınıf listesi, tahtadan ve panelden yoklama, icmal, imha) | 0.6.0 — Debian 12 kabında denendi; ETAP'ta ve gerçek e-Okul dosyasıyla denenecek. e-Okul personel listesi aktarımı sonraya (§14) |
| 6A | Altyapı çekirdeği: şifreli yedek ve geri yükleme, sunucu adres listesi (`tahta-ajan sunucu`), tahta envanteri, arıza bildirimi (panel + tahtadaki "Arıza bildir" penceresi) | 0.7.0 — Debian 12 kabında ve tarayıcıda denendi; ETAP'ta denenecek (§15) |
| 6B | Sunucunun Windows hizmeti olarak çalışması (oturum açılmadan başlar, Yerel Hizmet hesabı, veri ProgramData'ya kurucuda kopyalanır, durum penceresi) | 0.8.0 (K8, §15.6) — birim testleriyle ve hizmet kipi uçbirimde denendi; gerçek hizmet kurulumu yönetici yetkili denemede doğrulanacak. Ajan paketi imzası sonraya |
| K | 16.11.2026 kararları (§17): ikili eğitim denetimi ve düzeltmeleri (yoklama önerisi, devre süzgeci, sınav şube duyurusu, ızgara/icmalde devre adı), öğretim yılı sonuna kadar saklama, acil yayını bütün idarecilere açma, yardımcı kayıt metinleri, boş ders uyarısı varsayılan açık + rapor; gün sonu oturum temizliği (K7, §12.1) | 0.8.0 — testlerle ve tarayıcıda denendi; oturum temizliği Debian 12 kabında (Xvfb + openbox, sahte profil) denendi; ETAP'ta denenecek |
| 5B | USB anahtar: bellekteki anahtar dosyasıyla idare ve isteyen öğretmen için yoklama, ayarla kilit açma; tek seferlik indirme, iptal, kopya uyarısı (§14.1) | 0.11.0 — testlerle, tarayıcıda ve Debian 12 kabında loop bellekle (USB benzetimi) denendi; gerçek USB bellek, udisks ve ETAP'ta denenecek |
| 3B | Zil düzenleyici (çizelgeler, haftalık düzen, tarihe özel çizelge, günü önizle, CSV; Okul Zili'nden alma aynı yapıya yazar) ve ders programını içe aktarma sihirbazı (aSc XML deneme, şablon CSV/XLSX, yapay zekâ istemi, önceki programlar) | 0.10.0 (§12.2–12.3) — testlerle ve tarayıcıda uydurma veriyle denendi; gerçek aSc dosyası ve okulun gerçek zil saatleriyle denenecek |
| 5C | Yoklama yeniden tasarımı: tahtada kaydırmasız şube/ders seçimi, okul no sıralı liste, devrenin ilk dersinde geç, saate göre ders ön seçimi; panelde şube defteri (son beş öğretim günü, düzeltme katmanı), mazeret/izin, son günler listesi (§14.2) | 0.14.0 — testlerle, Debian 12 kabında (Xvfb) ekran ölçümüyle ve tarayıcıda uydurma veriyle denendi; ETAP'ta ve gerçek sınıfta denenecek |
| P1 | Panel arayüzü 1. aşama (kabuk): sol menü (üç küme, role göre), dar ekranda çekmece ve telefon alt çubuğu, Acil en üstte, ölçek belirteçleri, şekilli rozet, dokunma hedefi (§11.1) | 0.15.0 — testlerle ve deneme sunucusunda başsız tarayıcı ölçümüyle (uydurma veri; 1366 ve 390 px, açık/koyu) denendi; okulun bilgisayarlarında, gerçek telefonda ve ekran okuyucuyla denenecek |
| P2 | Panel arayüzü 2. aşama (Ayarlar): giriş sayfası (bölüm kartları, değer özetleri, kurulum listesi, arama), 11 bölüm sayfası, yeni `bolum=okul`/`kapatma`/`kilit_kodu` (her biri yalnız kendi anahtarını yazar), Kullanıcılar Ayarlar'da, acil şablonları Acil'de (§11.1) | 0.16.0 — testlerle ve deneme sunucusunda başsız tarayıcıyla (uydurma veri; JS açık ve kapalı kayıt denemesi, 1366 ve 390 px ölçümü) denendi; okulun bilgisayarlarında, gerçek ayarlarla ve kurulu hizmette denenecek |
| P3 | Panel arayüzü 3. aşama (Tahtalar): `/tahtalar` listesi (konuma göre gruplu satırlar, duruma göre tek düğme, "⋯" menüsü, seçim çubuğu, JS'siz `?durum=` süzgeci), `/islem`'e `tek=<tür>:<kimlik>` (yalnız o tahta) ve `kapsam=hepsi` (yalnız kilitle; onaylı + çevrimiçi), duyuru formunda tahta ön seçimi, tahta sayfası dört sekme, Tahtalar bölümünün sekme şeridi (§11.1) | 0.17.0 — testlerle ve deneme sunucusunda başsız tarayıcıyla (uydurma veri, benzetilmiş ajanlar; JS açık ve kapalı komut denemesi, 1366 ve 390 px ölçümü) denendi; okulun bilgisayarlarında, gerçek telefonda ve gerçek tahtalarla denenecek |
| P4 | Panel arayüzü 4. aşama (Bugün): `/` Bugün sayfası (şu an + "Program kilidini durdur", "Sizi bekleyenler" — tek işlev `bugun.bekleyenler`, role göre; durum sayıları ve konum çipleri; onaylı "Hepsini kilitle…"; yoklama özeti ve duyurular), `/tahtalar` yalnız liste, menüde ve alt çubukta "Bugün", `/api/durum`'a `bekleyen_is`; varsayılan iki karar: V1 (satırda güncelleme rozeti yok) ve V2 (toplu kilit sınavdakileri atlar) (§11.1, §17 soru 80–81) | 0.18.0 — testlerle ve deneme sunucusunda başsız tarayıcıyla (uydurma veri, benzetilmiş ajanlar; JS açık ve kapalı komut denemesi, 1366 ve 390 px ölçümü) denendi; okulun bilgisayarlarında, gerçek telefonda ve gerçek tahtalarla denenecek |
| P5 | Panel arayüzü 5. aşama (Sekmeler): bölüm sekme şeritlerinin tek tanımı (`bolum_serit.py`, `_serit.html`) — Yoklama, Kişiler ve anahtarlar, Program (üç küme), Duyurular, Acil durum (Geçmiş ve raporlar ayrı sekme), Tahtalar; tek sayfalık duyuru formu (Ne · Kime · Ne zaman, gönder çubuğu, iletinin ilgili bölümde çizilmesi); adresler, uçlar, alan adları ve doğrulama aynı; varsayılan kararlar §17 soru 82–90 (§11.1) | 0.19.0 — testlerle ve deneme sunucusunda başsız tarayıcıyla (uydurma veri, benzetilmiş ajanlar; JS açık ve kapalı duyuru gönderimi veritabanından doğrulanarak, 1366 ve 390 px ölçümü) denendi; okulun bilgisayarlarında, gerçek telefonda ve gerçek tahtalarla denenecek |
| P6 | Panel arayüzü 6. aşama (Arama): genel arama — yan menüde kutu ve yazarken öneri (`GET /api/ara`), sonuç sayfası (`GET /ara`, JS'siz), üst çubukta büyüteç, `/` kısayolu; dizin tek yerde ve var olan tanımlardan türer (`arama.py`), rol hedef sayfadan türer, dizinde kişi adı yok, sorgu hiçbir yere yazılmaz; varsayılan kararlar §17 soru 91–101 (§11.1) | 0.20.0 — testlerle ve deneme sunucusunda başsız tarayıcıyla (uydurma veri, benzetilmiş ajanlar; klavye ve öneri etkileşimi, iki rolde sızıntı denemesi, 1366 ve 390 px ölçümü) denendi; okulun bilgisayarlarında, gerçek telefonda, gerçek klavyeyle ve ekran okuyucuyla denenecek. Altı aşamanın hepsi uygulandı |
| 3C | Sihirbaza e-Okul "Haftalık Ders Programları" raporu (OOK11002_R01, .XLS): blok ayrıştırma, rapordan zil çizelgesi, zorunlu şube eşlemesi, şubenin tahtasına yazma (§12.4) | 0.12.0 — testlerle (uydurma matris) ve geliştirme bilgisayarında gerçek bir raporla (ayrı veri dizini, uydurma tahtalar) uçtan uca denendi; okulda denenecek |
| S1 | Sahadan beş talep (kullanıcı kararı 21.11.2026; okulda 24 ETAP tahtasında 0.20.0 kullanımından): toplu öğretmen yükleme (aSc XML, e-Okul OOK01001R1, şablon; §14), sınıf başkanı USB anahtarı (şubeye bağlı, öğretmen önceliği; §14.3), tahta numarası ve "Tahta <no>" varsayılan adı (§4), bildirim alanı durum simgesi (§15.6), aSc ikili eğitim, I/İ şubeleri, zil önerisi ve şube bilgisi (§12.3); varsayılan kararlar §17 soru 102–135 | 0.21.0 — yalnız sunucu, ajan değişmedi; testlerle, deneme sunucusunda başsız tarayıcıyla (uydurma veri, 1366 ve 390 px) ve gerçek aSc ve e-Okul dosyalarıyla yerelde denendi; gerçek ETAP'ta, gerçek USB bellekle, okul bilgisayarında ve kurulu hizmette denenecek |

Aşama 2'den sonraya bırakılanlar (göç gerektirmez): panoda "Hızlı seç" ve "Seçili
tahtalara alan ata", plan formunda "sonraki 3 gösterim" canlı önizlemesi, çakışan
plan uyarısı.

## 17. Kararlar (16.11.2026) ve açık sorular

### Kararlar (16.11.2026)

Okul idaresinin (bir ortaöğretim kurumunun idarecisi) yanıtları; kesindir. Uygulandıkları yer
parantezdedir. Bu kararlarla yanıtlanan açık sorular (1, 4, 12, 16, 22, 23, 27, 32, 41) aşağıdaki
listeden çıkarıldı; kalan soruların numaraları değişmedi.

- **K1. İkili eğitim.** Okulda sabahçı ve öğlenci devre vardır; zil çizelgeleri ayrıdır; aynı
  derslikte/tahtada iki ayrı şube ders görebilir. "Devre" alanı bu anlamdadır (bina ayrı alandır).
  (§6.1 devre süzgecinin programdan türetilmesi, §12 ikili eğitim, §14 öneri; 0.8.0)
- **K2. Devamsızlık e-Okul'a ders saati bazında işlenir;** icmal şube ve ders saati bazında kalır,
  yarım gün/tam gün hesabı yapılmaz. (§14)
- **K3. Öğrenci verisi içeren kayıtlar** (ders yoklaması, sınav yoklaması ve listesi, boş ders
  uyarısı) **öğretim yılı sonuna kadar** saklanır. Bitiş tarihini yönetici Ayarlar'da girer; boşsa
  silme yapılmaz ve Ayarlar uyarır; tarih geçince kayıtlar kalıcı silinir, sonra yönetici yeni
  yılın tarihini girer. Şifreli yedekler bu veriyi yedek saklama süresi kadar daha taşır.
  (§13, §14 "Saklama ve imha", §15.1; 0.8.0 göçü gün sayılı ayarı kaldırır)
- **K4. Acil durum yayınını bütün idareciler ve yöneticiler başlatabilir;** parola ve onay kutusu
  yine istenir; ayrı acil yetkisi yoktur (göçle herkese verildi, sütun okunmaz). (§7)
- **K5. Tahtadan alınan ders ve sınav yoklaması kâğıdın yanında yardımcı kayıttır;** arayüz ve
  belge resmî kayıt iddiasında bulunmaz. (§13, §14)
- **K6. Boş ders uyarısı açık ve geçmişiyle:** varsayılan açıktır; uyarılar K3 süresince saklanır
  ve tarih aralığı, tahta/derslik ve ders saatine göre raporlanır (kişi adı yok; ikili eğitimde ders
  süzgeci devreyle birlikte seçilir, ör. "Sabah · 3. ders"). Uyarı oluştuğu andaki şubeyi saklar
  (sonradan değişen program eski uyarıyı başka şubeye yazmasın); 0.8.0 öncesi uyarıda şube güncel
  programdan bulunur ve "(güncel programa göre)" diye işaretlenir. Öğretmenlerin
  önceden bilgilendirilmesi okul idaresinin sorumluluğundadır. (§12)
- **K7. Oturum temizliği: gün sonu, hafif.** Gün sonunda (otomatik kapatmadan önce ya da ayarlanan
  saatte) ortak hesap oturumunda açık pencereler kapanır, tarayıcı oturumları ve çerezleri silinir;
  dosyalara (İndirilenler, Masaüstü, belgeler), tarayıcı geçmişine ve kayıtlı parolalara
  dokunulmaz. (§12.1; 0.8.0. Varsayılan kapalı.)
- **K8. Sunucu Windows hizmeti olarak çalışır** (bilgisayar açılınca, oturum açılmadan başlar).
  Ajan paketi imzası bu sürümde yoktur. (§15.6; 0.8.0. Yerel Hizmet hesabı, veri
  `%ProgramData%\TahtaKontrol`, eski veri kurucuda kopyalanır.)

### Açık sorular

Yanıt gelene kadar bu belgedeki karar geçerlidir.

2. **Acil yayın onayı yeterli mi?** Karar: tek kişi + parola + açık onay kutusu. İki
   kişinin onayı gerçek acil durumda gecikme yaratır; istenirse eklenir.
3. **Acil yayın yalnız bütün okula mı?** Karar: evet. Yalnız bir binaya yayın
   gerekiyorsa bina seçimi eklenebilir.
5. **Acil şablon metinleri** okulun acil durum planındaki ifadelerle değiştirilmeli mi?
   Örnek metinler mevzuattan alınmadı; iş güvenliği/sivil savunma sorumlusunun
   görüşü önerilir.
6. **Tatbikat raporu:** rapordaki alanlar okulun tatbikat formu ve MEBBİS'e girilen
   bilgiler için yeterli mi? (İlgili modülün alan listesi bilinmiyor.)
7. **Kaçırma kuralı:** süresi dolmuş zamanlanmış duyuru hiç gösterilmez, yalnız
   bildirilir. "Gün içinde geç de olsa göster" istenirse kural değişir.
8. **Resmî tatil:** Aşama 3'e (Okul Zili takvimi) kadar tatil günlerinde tekrarlı
   planlar elle duraklatılacak. Kabul edilebilir mi?
9. Acil yayının okulun acil durum planında bir "uyarı aracı" olarak yazılıp
   yazılamayacağı iş güvenliği uzmanı ve sivil savunma sorumlusunun kararıdır;
   yazılım bu iddiada bulunmaz.

Ders programı ve program kilidi (0.4.0):

10. **Teneffüs kilidi gecikmesi** 2 dakika seçildi. Öğretmen dersi uzatırsa kodla açar;
    2 dakika uygun mu?
11. **Dersi olmayan saatte kilit** varsayılan açık. Boş saatte tahtanın öğretmence bireysel
    çalışma için kullanılması okulda olağan mı? Olağansa varsayılan kapatılır.
13. **Derslik programı kaynağı:** (0.10.0'da aSc XML, şablon CSV/XLSX ve yapay zekâ yolu, §12.3;
    0.12.0'da e-Okul "Haftalık Ders Programları" raporu, §12.4.) Kalan: aSc XML'in (öğretmenleri "Ö1,
    Ö2…" diye adlandırılmış kopyadan) bir örneği gelirse aSc okuyucusunun "deneme" etiketi kalkar. e-Okul
    raporunda bir okulun örneği görüldü; başka okulun raporunda (tek devre, hazırlık sınıfı, Cumartesi,
    farklı ders sayısı) yerleşim aynı mı, okulda denenecek.
14. **Sınav pencereleri:** Okul Zili'nde planlanmış sınav sırasında program kilidi askıya
    alınıyor. Sınav sırasında tahtaların kilitli kalması mı istenir? (0.5.0'da Tahta Kontrol'ün
    kendi sınav kipi bu soruyu karşıladı: sınav penceresindeki tahta sınav ekranında kilitlidir.)
15. **Kurum içi karar:** teneffüste tahtaların kilitlenmesine ilişkin öğretmenler kurulu ya
    da okul yönetimi kararı var mı/gerekli mi? Varsa arayüzde ona atıf yapılabilir;
    yazılım hiçbir mevzuat maddesine dayanak olarak atıf yapmıyor.
17. **Program kilidi süresi tahtada en çok 8 saat** sayılır. Gün boyu dersi olmayan
    dersliklerde bu, tahtanın öğleden sonra kendiliğinden açılması demektir; uygun mu?

Zil düzenleyici ve ders programı içe aktarma (0.10.0; yanıt gelene kadar karar geçerli):

54. **Tarihe özel çizelgeyi idareci de ekleyebilsin mi?** Karar: yalnız yönetici; idareci İstisna ile
    program kilidini durdurabilir.
55. **Sabahçı ve öğlenci devrenin dersleri zamanda çakışıyor mu?** Karar: çakışma uyarıdır, kaydı
    engellemez; çakışan aralıkta teneffüs kilidi verilmez.
56. **Yarıyıl ortasında saat değişikliği** için "şu tarihten itibaren" tarihe özel çizelge yeterli mi,
    yoksa haftalık düzenin ileri bir tarihte kendiliğinden değişmesi mi isteniyor? Karar: tarihe özel çizelge.
57. **Tahta Kontrol'de girilen tarihe özel çizelge Okul Zili'nin tarih kurallarından önce gelsin mi?**
    Karar: evet (tatiller hariç; tatil her zaman üstte).
58. **Birleşik derste** (iki şube tek derslikte) tahtaya hangi şube yazılsın? Karar: düzey sırasındaki
    ilk şube + uyarı. **İki haftada bir** yapılan dersler her hafta dolu sayılır; yeterli mi?
59. **Yapay zekâ aracı:** kurumun izin verdiği bir araç var mı? Panelde araç adı geçmez, yalnız genel
    KVKK uyarısı durur.

Sınav kipi ve sınav yoklaması (0.5.0):

18. **Maske biçimi:** "Ah*** Yı****" (harf sayısı kadar yıldız) uygulandı. Sabit uzunluk
    ("Ah* Yı*") daha az bilgi verir ama aynı baş harfli öğrencileri ayırmak zorlaşır. Hangisi?
19. **Giriş penceresi** 10 dakika. Okulun teneffüs süresine göre uygun mu (önceki dersi
    bölüyor mu)?
20. **Gözetmen kodu tahtayı açabilsin mi?** Şimdilik gözetmen kodu yalnız yoklama açar; sınav
    ekranını tahtada kapatma ("Sınav ekranını bu tahtada kapat") uygulanmadı, salonda sınav
    kipi panelden kaldırılır. Gözetmenin tahtadan kapatabilmesi istenir mi?
21. **Sınav kuralları** varsayılan metni okulun uygulamasına uyuyor mu? Özellikle "ilk ve son
    10 dakika salondan çıkılmaz" maddesi okul tercihi olarak yazıldı; dayanak gösterilmedi.
24. **Şube duyurusu** tahtada gösterilsin mi, yoksa kâğıt liste yeter mi? Gösterilecekse süre
    (varsayılan 10 dk) uygun mu?
25. **Kelebek'e dışa aktarım:** Kelebek'e "Tahta Kontrol için dışa aktarım" (süre, gözetmen,
    hazır maskeli liste) eklenirse R5'teki süre eksikliği ve açık adların taşınması ortadan
    kalkar; komşu projede değişiklik ister. İstenir mi?
26. **Gözetmen adı** fişte ve icmalde isteğe bağlı elle yazılıyor (Kelebek'in görevlendirme
    çıktısı içe aktarılmıyor). Yeterli mi?

Ders yoklaması (0.6.0):

28. **"Geç geldi"** ayrı işaret olarak gerekli mi? (Karar, 18.11.2026, 0.14.0: evet; yalnız her devrenin
    ilk dersinde, "yok" sayımına girmeden ayrı sayılır; §14.2.)
29. **Kilitli tahtada doğru PIN kilidi de açsın mı?** Karar: açmaz; yoklama bitince kilit geri gelir.
30. **PIN'i öğretmen kendisi değiştirebilsin mi?** Karar: hayır; idare yeni PIN üretir (sınıf
    önünde iki kez PIN yazdırmak gözetlenme riskini artırır).
31. **Tahtadaki ad görünümü:** varsayılan "Ayşe Y." uygun mu? Seçenek: "1047 A. Y.". Ad soyadın
    açık gösterimi bilerek kaldırıldı. (Karar, 18.11.2026, 0.14.0: varsayılan "123 Ayşe Y.", okul no
    sırasıyla; eski iki biçim seçilebilir; tam soyad yine gösterilmez; §14.2.)
33. **Aydınlatma:** okulun öğrenci/veli aydınlatma metni "ders yoklamasının etkileşimli tahtadan
    alınıp okul sunucusunda tutulmasını" kapsıyor mu?
34. ~~**Öğretmen listesi kaynağı:** öğretmenler elle ekleniyor; e-Okul personel listesi (OOK01001R1)
    aktarımı istenir mi?~~ **Kapandı (kullanıcı kararı, 21.11.2026; 0.21.0):** evet. Toplu yükleme üç
    kaynaktan yapılır: aSc XML (yalnız ad ve soyad), e-Okul OOK01001R1 .XLS ve Excel/CSV şablonu. Büyük harfli
    ad Türkçe baş harf biçimine çevrilir. "Soyadı" boş ve "Adı" çok sözcüklüyse ad bölünür; üç ve daha çok
    sözcükte işaretlenir. Dosyada olmayan öğretmene dokunulmaz. PIN var olan toplu PIN düğmesiyle üretilir.
    Ayrıntı §14 "Toplu öğretmen yükleme". Yeniden tartışılmaz.
35. **İcmal üstbilgisi:** yazdırılan icmalde okul adı istenir mi? (Şimdi yok; "Düzenleyen/İmza"
    satırı var.)
36. **Kimler icmal görür:** bütün idareci hesapları mı, yalnız devamsızlıktan sorumlu müdür
    yardımcısı mı? (Şimdi bütün idareciler.)
37. **Yoklaması alınmayan derse tahtada hatırlatma** (ders ortasında küçük uyarı) istenir mi?
    (Kapsam dışı bırakıldı.)
38. **"Yoklama Al" kısayolu** ETAP'ta öğretmen hesabının menüsünde görünüyor; masaüstüne de
    konulsun mu? (Sahada denenecek.)
39. **İkinci çakışma:** ortak sözlük M1 "yine çakışırsa tam no" diyor, M2 ise "ad ve numara
    tahtada hiçbir zaman ikisi birden açık görünmez". "Ayşe Y. (1047)" M2'ye aykırı olacağından
    ikinci çakışmada o öğrenciler "1047 A. Y." biçimine geçer. Uygun mu?
40. **Program yokken icmal:** ders programı yüklenmemişse icmal, günlük ızgara gibi 8 ders
    saati varsayar ("ders programı yüklü değil, 8 saat varsayıldı"). Okulun günlük ders sayısı
    farklıysa programın yüklenmesi gerekir.
65. ~~**Düzeltmeden sonra tahtadan yeniden alınan yoklama** idarenin şube defterindeki düzeltmesinin üstüne
    geçsin mi?~~ **Kapandı (kullanıcı kararı, 18.11.2026):** evet, "en son işlem geçerlidir"; gerekçe ve yan
    etkiler §14.2. Yeniden tartışılmaz.
66. **Mazeret türleri** (izinli, mazeretli, görevli; "raporlu" soru 235 ile kalktı) ve dayanak seçenekleri okulun uygulamasına
    uyuyor mu? Defterde tür harfi görmek istenir mi? (Şimdi tek "Ö".)
67. **Teneffüste ön seçim:** program hangi dersin kastedildiğini göstermiyorsa "biten / başlayacak"
    sorulur. Her zaman başlayacak ders mi seçilsin?
68. **Aydınlatma:** okulun aydınlatma metni tahtada okul numarası ile adın birlikte görünmesini ve mazeret
    türünün okul sunucusunda tutulmasını kapsıyor mu? (Soru 33'ün devamı.)

Panel arayüzü (0.15.0–0.20.0; taslağın soruları — yanıt gelene kadar **önerilen** seçenek geçerlidir, §11.1):

69. **Panel kullanıcıları nerede dursun?** Öneri: Ayarlar içinde bir bölüm. (0.16.0'da öneri uygulandı:
    `/ayarlar/kullanicilar`; menüde ayrı öğe kalktı. Geri istenirse menü öğesi tek satırdır.)
70. **Ana sayfanın adı:** öneri "Bugün" (4. aşama). 0.17.0'dan beri menüdeki "Tahtalar" `/tahtalar`'a gider;
    `/` 4. aşamaya kadar aynı listeyi çizer. (0.18.0'da öneri uygulandı: `/` "Bugün"dür, menünün ilk
    öğesidir.)
71. **Bugün ekranında tahtalar:** öneri kat/blok çipleri ve durum sayıları, tam liste Tahtalar'da; öbür
    seçenek bugünkü kart ızgarası. (0.18.0'da öneri uygulandı; 60'tan çok tahtada çip yerine grup özeti.)
72. **Genel arama ne zaman?** Öneri: son aşamada; önce yalnız Ayarlar içinde (0.16.0'da Ayarlar araması var).
    (0.20.0'da öneri uygulandı: genel arama 6. aşamada geldi; Ayarlar içi arama ayrıca duruyor, soru 98.)
73. **Sol menünün rengi:** öneri okulun şerit rengi (0.15.0'da böyle); öbür seçenek nötr koyu gri.
74. **Yoklama'ya tıklayınca ilk sayfa:** öneri Günlük (bugünkü gibi); öbür seçenek şube defteri.
    (0.19.0'da öneri VARSAYILDI: şeridin ilk sekmesi Günlük'tür.)
75. **Tahta ayrıntısında bugünün ders başlıkları gösterilsin mi?** Öneri: gösterilsin, öğretmen adı olmadan.
    Kural 12 istisnası bugün yalnız kilit ekranı kutusu içindir; panelde göstermek yeni bir kullanımdır ve
    uygulanmadan önce açıkça onaylanmalıdır. (0.17.0'da ONAYLANMADI ve uygulanmadı: tahta listesinde ve tahta
    sayfasında ders başlığı ya da öğretmen bilgisi yoktur.)
76. **Açık/koyu görünüm elle seçilebilsin mi?** Öneri: hayır, işletim sistemini izlesin (0.15.0'da böyle).
77. **Menü adı:** öneri "Kişiler ve anahtarlar" (0.15.0'da böyle); öbür seçenekler "Okul verisi",
    "Öğrenci ve öğretmenler". (0.19.0'da bölüm bu adla kendi sekme şeridini aldı; ad yalnız `web.py::MENU`
    ve `bolum_serit.py`'dedir.)
78. **"Hepsini kilitle" kime gitsin?** Öneri: çevrimiçi ve onaylı bütün tahtalara (3. aşama); öbür seçenek
    bugünkü gibi yalnız seçilenlere. (0.17.0'da öneri SUNUCUDA uygulandı: `/islem` `kapsam=hepsi`, yalnız
    kilitle. 0.18.0'da düğmesi Bugün'e geldi: onay penceresiyle, yönetici ve idareciye. Sınav ayrımı: soru 81.)
79. **Koyu görünümde birincil düğme tonu:** öneri olduğu gibi kalsın (kontrast eşiği tutuyor, `tema.py`
    değişmez); öbür seçenek koyuda ayrı ton türetmek.
80. **"Güncelleme var" rozeti tahta listesinin her satırında çizilsin mi? (V1)** 0.17.0 sonunda soruldu,
    yanıt gelmedi. Öneri: çizilmesin; süzgeç hapındaki sayıda, Sürüm sütununda, tahta sayfasında ve Bugün'de
    kalsın (çok tahtada her satırda yinelenen rozet kalabalık ediyordu). **0.18.0'da öneri VARSAYILDI;
    soru açıktır.** Geri almak: `tahta_liste.durum_ozeti`'ndeki `rozet["liste"] = False` satırı kaldırılır
    (şablon ve `panel.js` yalnız bu alana bakar; `/api/durum` sözleşmesi iki durumda da aynıdır).
81. **"Hepsini kilitle" sınav kipindeki tahtaları da kilitlesin mi? (V2)** 0.17.0 sonunda soruldu, yanıt
    gelmedi. Öneri: atlasın ve kaç tahtanın atlandığını söylesin (sınav ekranının üstüne kilit binmesin;
    sınavdaki tahta tek tek ya da işaretlenerek yine kilitlenebilir). **0.18.0'da öneri VARSAYILDI; soru
    açıktır.** Geri almak: `web.py::islem`'in `kapsam` dalındaki sınav süzmesi kaldırılır; onay penceresinin
    "atlanacak" cümlesi ve `bugun.tahta_ozeti`'ndeki `kilit_hedefi` hesabı buna göre düzeltilir. Ayrıca
    açık: acil yayın sürerken sunucu `kapsam=hepsi`'yi reddetsin mi? (Bugün yalnız düğme çizilmiyor.)
82. **Duyuruda "Tüm tahtalar + hemen" için ek onay istensin mi?** Öneri: hayır; önlem gönder çubuğundaki
    özettir (kaç tahtaya, ne zaman). **0.19.0'da öneri VARSAYILDI; soru açıktır.** Onay istenirse JS'siz
    gönderim bozulmasın diye sunucuda iki adımlı onay gerekir (doğrulama yolu değişir; ayrı iş).
83. **"Hemen" seçiliyken dolu plan alanları (ya da tersi) reddedilsin mi?** Öneri: hayır, eskisi gibi yok
    sayılsın; JS'siz kullanıcıya `<noscript>` notu söyler. **Varsayıldı.** Reddetmek sunucu doğrulamasını
    değiştirir.
84. **"Son günler" ayrı sekme mi olsun?** Öneri: hayır; Şube defteri altında, iki girişle (Günlük'ün araç
    çubuğu ve şube defteri). **Varsayıldı.** Değiştirmek: `bolum_serit.py`'de bir satır + şablonda `bolum`.
85. **Menüde Program'a tıklayınca ilk sayfa:** öneri Zil saatleri (eskisi gibi); öbür seçenek Günü önizle.
    **Varsayıldı.** Değiştirmek: `web.py::MENU`'de Program öğesinin `yol`'u. Bağlı soru: "Günü önizle" hem
    kendi sekmesinde hem Zil saatleri'ndeki küçük formda duruyor; biri kaldırılsın mı?
86. **Derslik'teki "Önceki programlar" kutusu:** öneri kalksın, liste ve geri yükleme yalnız sekmede
    (yönetici). **Varsayıldı.** Geri almak: kutu `program.html`'e geri konur.
87. **Acil şeridi idareciye de çizilsin mi?** Öneri: evet (iki sekme); geçmiş ayrı sekmeye indiği için
    gerekli. **Varsayıldı.**
88. **Sekme adları** taslaktaki gibi mi ("Günlük", "Mazeret ve izin", "Öğrenciler")? **Varsayıldı;** bazı
    sayfa başlıkları ve bağlantı metinleri eski adlarıyla duruyor ("Öğrenci listesi", "Panelden yoklama",
    "Günlük görünüm"). Hepsi sekme adına çekilsin mi?
89. **Dar ekranda şerit sarsın mı, yana mı kaysın?** Öneri: sarsın, yapışmasın. **Varsayıldı.** Sonucu:
    telefonda yöneticide Program şeridi 4, Yoklama 3 satır tutar. Kısaltmak için sekme adı ya da sayısı
    değişmeli; yana kaydırma gizli sekme ve sayfa genişlemesi riski taşır.
90. **Devamsızlık icmali her açılışta işlem kaydına satır düşsün mü?** Var olan davranıştır; icmal sekme
    olduğu için daha sık açılabilir ve kayıt kalabalıklaşabilir. **Varsayıldı: değişmedi.**
91. **Arama kısayolu yalnız `/` mi, Ctrl+K da olsun mu?** Öneri: yalnız `/` (Ctrl+K tarayıcının kendi
    kısayoluyla çakışır). **0.20.0'da öneri VARSAYILDI; soru açıktır.**
92. **Şube aranınca ne açılsın?** Öneri: şube defteri; şube, aynı adlı tahtadan önce sıralansın.
    **Varsayıldı.** Sıra `arama.TUR_SIRASI`/`GRUP_SIRASI`'ndadır.
93. **Grup sonucu idareciye de çıksın mı?** Hedef sayfa (Gruplar) yöneticiye özeldir; idareci için anlamlı
    hedef "bu gruba duyuru" olurdu ve yeni bir `GET /duyurular/yeni?grup=` ön seçimi gerektirir. Öneri:
    yalnız yönetici, Gruplar'a gider. **Varsayıldı.**
94. **Onay bekleyen tahtanın adı yöneticinin aramasında çıksın mı?** Öneri: hayır (ad henüz verilmemiştir,
    makine adı kişisel olabilir; Tahtalar bandında durur). **Varsayıldı.**
95. **Demirbaş numarasıyla tahta aransın mı?** Öneri: hayır. **Varsayıldı.**
96. **Telefonda arama:** üst çubuk düğmesi `/ara` sayfasına mı gitsin, yerinde açılan kutu mu olsun? Öneri:
    sayfaya gitsin (açılır katman yok). **Varsayıldı.**
97. **Öneri seçilmeden Enter:** ilk öneriye mi, bütün sonuçların sayfasına mı? Öneri: sonuç sayfası.
    **Varsayıldı.**
98. **Ayarlar içi arama ayrı mı kalsın?** Öneri: ayrı kalsın (değer özetlerini gösterir), aynı tanımlardan
    beslensin. **Varsayıldı.**
99. **Sonuçsuz notunun metni uygun mu?** Not sabittir (sorguya göre değişmez), yol gösterir; idarecide
    "Yalnız yöneticinin açabildiği sayfalar sonuçlarda görünmez." satırı vardır. **Varsayıldı.** Metin
    değişebilir; sorguya göre değişen not yazılmaz.
100. **Sorgu boşken gösterilen sekiz "sık iş" ve sırası** okulun günlük işine uyuyor mu? **Varsayıldı**
    (`arama.SIK_ISLER`'deki `one`). Bağlı: eş anlamlı sözcükler tahmindir; kullanımda eksik çıkanlar eklenir.
101. **Yazım hatası toleransı olsun mu ("yoklma")?** Öneri: hayır; yalnız ek almış sözcük eşleşir
    ("pusulası"). **Varsayıldı.** Tolerans gürültü ve yanlış hedef riski taşır; ayrı iş. Bağlı küçükler:
    yan menüdeki yer tutucu yöneticide de "ayar" demiyor; `/ara` sayfasında üst çubuktaki büyüteç işaretli
    değil; "çıkış", "tahta sil" gibi sözcükler sonuç vermiyor.

Sahadan beş talep (0.21.0; kullanıcı kararı 21.11.2026'nın ayrıntıları; yanıt gelene kadar **önerilen**
seçenek geçerlidir; ayrıntı `docs/surum-0.21.0.md`):

Tahta numarası (§4):

102. **Numara biçimi ve varsayılan ad:** öneri "No 7" (sıfır doldurma yok; kurulum çıktısındaki numarayla birebir)
    ve yeni tahtanın adı "Tahta 7". Yeni kayıtta makine adı ad olarak hiç kullanılmaz. Varsayılan ad, okulun bir
    tahtaya elle verdiği "Tahta N" adıyla çakışabilir; onay iletisi bunu uyarır. **Varsayıldı.** Başka biçim
    istenirse (ör. "Yeni tahta (No 12)") `tahta_liste.varsayilan_ad` değişir.
103. **Numara nerede görünsün?** Öneri: her yerde "ad · No 7" (ad "Tahta 7" olsa da; tutarlılık için). Bugün
    çipinde yalnız adı başka bir onaylı tahtayla aynı olan tahtada yazar (çip dar). Duyuru formunun tek tek seçim
    listesinde, gruplar, program ve sınav salonu seçimlerinde yazmaz. Genel aramaya girmez; girmesi kural 36'yı
    değiştirir. **Varsayıldı.**
104. **Aynı ad reddedilsin mi?** Öneri: hayır, kayıttan sonra çakışan numaralarla uyarılsın. Karşılaştırmada
    büyük/küçük harf, Türkçe harf ve boşluk farkı sayılmaz ("ETAP" = "etap"). Sayıma onaylı ve onay bekleyen
    tahtalar girer, kaldırılanlar girmez. **Varsayıldı.**
105. **Toplu adlandırma neyi değiştirsin?** Öneri: yalnız adını kurulumdan almış (makine adı ya da "Yeni
    tahta") ve başka bir tahtayla aynı adı taşıyan tahtalar değişsin; onay bekleyenler de dahil. Elle verilmiş
    aynı adlar (iki "Konferans salonu") için bant çıkmaz. Düğme onay penceresiyle çalışır ve JavaScript
    kapalıyken çalışmaz (`<noscript>` notu var). **Varsayıldı.** Elle verilmiş aynı adların bantta yalnız
    bilgi olarak sayılması ya da JS'siz iki adımlı onay istenebilir.

aSc ders programı aktarımı (§12.3):

106. **Önek yoksa devre nasıl ayrılsın?** Öneri: yalnız sınıfların saat kullanımından ayrılsın (≥ %90 tek
    parçada, ≥ %60 kapsama); `breaks` yalnız eşitliği bozsun, çünkü tek devreli okulda öğle arası da break
    olabilir. Sınıflar birden çok önekin saatlerini birlikte kullanıyorsa önek yalnız etiket sayılsın (tek grup).
    **Varsayıldı.**
107. **Devre grubu zil devresine nasıl eşlensin?** Öneri: devre sayıları eşitse başlangıç sırasıyla eşlensin ve
    soru sorulmasın (tablo kapalı açılırda durur, değiştirilebilir). Eşit değilse ilk dersin saati ±5 dk tutan
    devreye, o da yoksa soruyla eşlensin. **Varsayıldı.**
108. **Otomatik eşlemeler hatırlansın mı?** Öneri: otomatik saat ve devre eşlemeleri hatırlanmasın, yalnız elle
    seçilenler hatırlansın. 0.20.0'ın hatırladığı aSc saat eşlemeleri göçte silinir; hangilerinin elle seçildiği
    ayırt edilemediği için elle seçilenler de silinir. Tek devreli okulda saatler zile uymuyorsa "hangi devre?"
    sorusu bir kez yeniden sorulur. **Varsayıldı.**
109. **aSc zil önerisi ne zaman çıksın?** Öneri: zil farkı uyarısı ve "yalnız fark" önerisi yalnız ikili eğitimli
    (çok gruplu) dosyada çıksın; tek gruplu dosyada görünüm değişmesin (kural 25). Zil hiç yoksa ya da ders saati
    eşlenemiyorsa tek gruplu dosyada da çıksın ("Normal" devre adıyla). Öneri dosyadaki bütün günlere aynı
    saatleri atar (Cuma farkı sonra elle girilir). Onay kutuludur ve "gerçek zil saatleri değilse oluşturmayın"
    uyarısı taşır. **Varsayıldı.**
110. **Tahtaların şube bilgisi nasıl güncellensin?** Öneri:
    - şubeler tamamen değiştirilsin (birleştirilmesin);
    - hiç sınıfı düşmeyen tahtanın şubeleri silinmesin;
    - derslik alanı yalnız boşsa ve tahtaya tek aSc dersliği eşlendiyse yazılsın;
    - kutu işaretsiz gelsin; program aynıyken de tek başına yapılabilsin;
    - tahtalar uyandırılmasın (sonraki bekleme turunda alınır);
    - geri yüklemede yalnız o onaydan beri değişmemiş tahtalar dönsün.
    **Varsayıldı.**
111. **"Hatırlanan eşleşmeleri unut" ne silsin?** Öneri: o kaynağın (asc | eokul | tablo) bütün hatırlanan
    eşleşmelerini; tek tek silme yok; ekrandaki seçimler durur. **Varsayıldı.**
112. **Rakamla derslik eşlemesi:** öneri olarak gösterilsin ("Numarasından öneri") ve hatırlanmasın. Tahtanın
    adı yalnız baştan sona numaraysa ("101") aday olsun ("12/A", "Tahta 12" olmaz). İki tahta aynı rakamı
    taşırsa eşlenmesin. **Varsayıldı.**

Toplu öğretmen yükleme (§14; soru 34 kapandı):

113. **Hangi satırlar işaretli gelsin?** Öneri: eklenecekler satır satır seçilsin. Öğretmenler, müdür ve müdür
    yardımcıları işaretli gelsin. e-Okul'da görevi öğretmen ya da müdür içermeyenler (memur, hizmetli…) ve
    şablonun örnek satırı işaretsiz gelsin. **Varsayıldı.**
114. **"Zaten var" ölçütü:** öneri katlanmış tam ad (ad + soyad; Türkçe harf ve büyük/küçük harf farkı yok).
    Benzer ad (ör. ikinci adı eksik) yeni kayıt olur, otomatik birleştirme yapılmaz. Dosyada aynı ad iki kez
    geçerse ilki alınır, sonrakiler "dosyada yinelenen" olur. **Varsayıldı.**
115. **Pasif aynı ad:** öneri satır başına "Etkinleştir" kutusu, varsayılan işaretsiz; işaretsizse yeni kayıt da
    açılmasın. **Varsayıldı.**
116. **Kod:** öneri dosyadaki geçerli ve boşta kod; geçersiz, başkasında olan ya da yinelenen kodda satır atlanmaz,
    101'den ilk boş kod verilir ve işaretle bildirilir. Var ya da pasif öğretmenin kodu dosyadan değişmez.
    **Varsayıldı.**
117. **Ad düzeltme önizlemede yapılsın mı?** Öneri: hayır. Üç ve daha çok sözcüklü ad işaretlenir ve yüklemeden
    sonra "Düzenle" ile düzeltilir. Karışık harfli ad ("Ayşe YILMAZ") olduğu gibi kalır; tamamı büyük ya da
    tamamı küçük ad çevrilir (kullanıcı kararı). **Varsayıldı.**
118. **Aktarım geçmişi ve geri alma:** öneri ayrı tablo yok (göç gerekmesin), iz yalnız işlem kaydında sayı olarak
    durur. "Bu aktarımı geri al" ya da öğretmen silme yok; yanlış yükleme pasifleştirmeyle geri alınır.
    **Varsayıldı.**
119. **aSc'de ad ya da soyad boşsa:** öneri `name` son sözcükten bölünsün (o da boşsa dolu alan). aSc kısa adı
    (`short`) kod olarak kullanılmasın. **Varsayıldı.**

Bildirim alanı durum simgesi (§15.6; başlangıç kısayolu kullanıcı kararıdır):

120. **Okuma aralığı:** öneri 15 sn; açılışta ve "Hizmeti başlat"tan sonraki 20 sn boyunca 1 sn. **Varsayıldı.**
121. **Simge renkleri:** öneri:
    - hizmet çalışıyor ama sunucu yanıt vermiyorsa gri; 20 sn sonra pencere "çalışmıyor" kipine geçer ve menüde
      "Hizmeti başlat" çıkmaz (`sc start` çalışan hizmette hata verir);
    - STOP_PENDING, STOPPED, PAUSED ve "kurulu değil" kırmızı;
    - yedek uyarısı için sarı simge yok.
    **Varsayıldı.** Yanıtsız hizmetin kırmızı gösterilmesi istenebilir.
122. **Balon:** öneri yalnız "çalışıyor → durdu" geçişinde bir kez çıksın; aradaki "yanıt yok" atlanır, açılışta
    zaten durmuşsa çıkmaz. Hizmet yeniden çalışınca balon çıkmaz. **Varsayıldı.**
123. **Menü ve ikinci açılış:** öneri:
    - "Paneli aç" sunucu yanıt vermezken gri kalsın;
    - gizli açılış ikinci örnekse sessizce çıksın;
    - elle ikinci açılış var olan pencereyi göstersin, ≈ 2 sn'de bulamazsa uyarı kutusu açsın;
    - simge kurulamazsa gizli kip 1 koduyla çıksın, normal pencere simgesiz çalışsın.
    **Varsayıldı.**
124. **Geliştirme ve kurucu:** öneri geliştirmede `pencere --gizli` 2 koduyla çıksın (`TAHTA_TEPSI_DENE=1`
    ile açılır, sunucu açmaz). Kurucuya Inno `AppMutex` eklenmesin; kurucu zaten `taskkill` yapar, AppMutex
    kullanıcıya "kapatın" uyarısı çıkarırdı. **Varsayıldı.**

Sınıf başkanı USB anahtarı (§14.3; şubeye bağlılık, öğretmen önceliği, dar yetki ve ayrı ayar kullanıcı
kararıdır):

125. **Ders saati bilinemezse:** öneri başkan yazamasın (kapalı hata, 409). Zil yoksa, bugün ders yoksa ve
    ikili eğitimde şubenin devresi belirlenemezse ayrı iletiler verilir. Öğretmen ve idare yolunda zil yoksa
    1–12 serbesttir; başkanda "şu anki ders" bilinemez. **Varsayıldı.**
126. **İdare düzeltmesi varken:** öneri başkan yazamasın. Bu, o ders saatinde şube defteri düzeltmesi varsa ya da
    başkan kaydı kayıt sayfasından ("Düzelt") düzeltildiyse (`yoklama_iz.islem='duzelt'`) geçerlidir; yoksa
    başkanın yeniden kaydı kural 34 gereği idarenin düzeltmesini örterdi. Kayıt sayfasından düzeltilen başkan
    kaydının kaynağı `baskan` kalır ("izden oku" yolu; kayıt modeli değişmesin diye kaynak 'panel'e
    çevrilmez). **Varsayıldı.**
127. **Tahta ve saat kısıtı:** öneri derslik programı yalnız AYNI ders saati (ve şubenin devresi) için tahtaya
    izin versin. Teneffüste hem biten hem başlayacak ders yazılabilsin (`ders_kurali`'nın adaylarıyla aynı).
    **Varsayıldı.**
128. **Yıl sonu:** öneri şube anahtarları iptal edilmeden doğrudan silinsin. Yalnız bitiş tarihinden önce
    üretilenler silinir; yeni yılda tarih güncellenmeden üretilenler korunur. Kayıt "N sınıf başkanı anahtarı
    silindi". **Varsayıldı.**
129. **Toplu üretim:** öneri:
    - tek etiket bütün seçilen şubelere yazılsın;
    - şube başına en çok 2 etkin anahtar olsun, indirilmeyi bekleyen dahil;
    - bir şube sınıra takılırsa hiçbiri üretilmesin (yarım üretim yok);
    - bir seferde en çok 80 şube;
    - tek şubede düz `.anahtar`, çok şubede zip.
    **Varsayıldı.**
130. **Öğrencisi kalmayan şube:** öneri şubede etkin öğrenci kalmazsa anahtar geçersiz sayılsın. **Varsayıldı.**
131. **Tahtadaki etiket:** öneri "Sınıf başkanı · 10/A"; paneldeki etiket tahtaya inmesin. **Varsayıldı.**
132. **Başkan kaydı nerede sayılsın?** Öneri: e-Okul işaretine, icmale, şube defterine ve Bugün yoklama özetine
    normal kayıt gibi girsin. Ayırt edici olan "sınıf başkanı" etiketi, sabit not ve defterdeki `b`
    işaretidir. K5 açısından ayrıca onay ister. **Varsayıldı.**
133. **Ayar:** öneri:
    - başkan oturumu USB anahtar ayarı (`etkin`) kapatılınca da geçersiz olsun;
    - başkan PIN'i (`pin_baskan`) varsayılan açık olsun ve Ayarlar'dan kapatılabilsin;
    - nöbetçisiz eski form (`ua_baskan_formu` yok) başkan kutularını değiştirmesin.
    **Varsayıldı.**
134. **İptal edilmiş ya da silinmiş başkan anahtarı takılırsa ne olsun?** Öneri **yok, karar gerekir.** Bugün
    sunucu, 0.11.0'dan beri öğretmen anahtarında olduğu gibi, "iptal edilmiş"/"Geçersiz USB anahtar" satırını
    işlem kaydına yazar; silinmiş anahtar geçersiz sayacını da tüketir. Öğrencinin kişisel belleği her gün
    takılırsa konum izi birikebilir. Seçenekler:
    - yalnız dokunuşla başlayan uçlarda yazmak;
    - yıl sonunda silmek yerine iptal edip iptal edilmiş şube anahtarını kayıtsız reddetmek.
    **Kapandı (kullanıcı kararı 10.12.2026): "iptal edilen USB kime ait olursa olsun çalışmasın."** Kod
    0.11.0'dan beri böyledir: `usb_anahtar.tani` iptali sahip türüne (idare, öğretmen, şube) ve başkan ayarına
    bakmadan önce denetler; tanıma, yoklama ve kilit açma 410 `iptal` döner. Karar
    `test_iptal_edilen_anahtar_kime_ait_olursa_olsun_calismaz` ile sabitlendi. Reddin işlem kaydına yazılması
    değişmedi (kullanıcı ayrıca istemedi).
135. **Aydınlatma (başkan):** okulun aydınlatma metni, ders yoklamasının sınıf başkanınca tahtadan alınmasını ve
    öğrencinin arkadaşlarının devam verisini okul adına işlemesini kapsıyor mu? Velilere bilgi verilecek mi?
    (Soru 33 ve 68'in devamı; dayanak §18.) Kullanıcı 10.12.2026: başkan anahtarı, yoklama hizmetini
    öğretmenlere yaymadan önce denemek için eklenen bir **pilottur**; temel kullanım yolu olarak düşünülmüyor
    (varsayılan kapalı kalır). Aydınlatma sorusu, ayar okulda açılırsa yine yanıtlanmalıdır; açıktır.

Otomatik giriş (0.22.0, §5.2). Kullanıcı "sunucudan ayarlansın" dedi (27.11.2026); ayrıntılar önerildiği gibi
**varsayıldı**, kullanıcı ayrıca yanıtlamadı:

136. **Tasarım §5'in "otomatik giriş bu yazılımca ayarlanmaz" kararı değişsin mi?** Kullanıcı isteğiyle
    değişti; varsayılan "dokunma" olduğu için ayarı açmayan okulda davranış aynıdır.
137. **Hangi hesaplar?** Öneri: yalnız `ogretmen`. `ogrenci` eklenmedi; etapadmin ve kişisel hesap hiçbir
    koşulda eklenmez. **Varsayıldı.**
138. **Varsayılan değer:** öneri "dokunma" (alan gönderilmez). **Varsayıldı.**
139. **Açılışta kilit kapalı ya da kilit kodu yokken ne olsun?** Öneri: kaydetme reddedilir; sonradan bozulursa
    yalnız uyarı çıkar (Bugün, Ayarlar), ayar kendiliğinden kapanmaz. **Varsayıldı.**
140. **Tahta başına istisna** (ör. bir tahtada otomatik giriş olmasın): yapılmadı; okul geneli tek ayar.
    **Varsayıldı.**
141. **Tahtada elle (etapadmin) yapılan ayar:** "dokunma"da korunur; "kaldır" yalnız Tahta Kontrol dosyasını
    siler, başka dosya bildirilir. "Öğretmen"de başka dosya bizim ayarımızı ezerse panelde uyarı çıkar, ajan o
    dosyaya dokunmaz. **Varsayıldı.**
142. **Paket kaldırılınca:** imzalı dosya silinir (açılışta kilit de kalktığı için). **Varsayıldı.**
143. **24 tahtada ajan güncellemesi:** özellik için gereklidir; güncellemek yine isteğe bağlıdır, güncellenmeyen
    tahtada ayar uygulanmaz. **Varsayıldı.**
144. **Önce tek tahtada deneme:** önerildi (`araclar/otomatik-giris.sh` ile ya da 0.22.0 ajanı tek tahtaya
    kurularak); kullanıcı doğrudan 0.22.0'ı istedi. Saha denemesi §4 O1–O9 adımları önce bir tahtada yapılır.
145. **Tahtalar kablolu mu, kablosuz mu? İlçe MEM ya da LiderAhenk yönetimi otomatik girişe karışıyor mu?**
    Bilinmiyor; okulda denetlenecek.

ETAP güncellemesi (0.23.0, §9.0). Kullanıcı "Evet, yaz" dedi (02.12.2026); ayrıntılar önerildiği gibi
**varsayıldı**, kullanıcı ayrıca yanıtlamadı:

146. **Program ETAP'ı kendisi kursun mu?** Hayır (öneri): kural 1 ve 32 değişmez, ETAP'ın kendi düzeni
    (Pardus Güncelleyici, `eta-unattended-upgrade`) kullanılır. **Varsayıldı.**
147. **Bekletme hangi yollara uygulansın?** Bütün güç yollarına: panel (uyarılı ve uyarısız), otomatik kapatma,
    yüzer düğme. **Varsayıldı.**
148. **En uzun bekleme:** 30 dakika; dolarsa eylem UYGULANMAZ (kesilmez de, sonradan da yapılmaz). **Varsayıldı.**
149. **Vazgeç ve acil yayın:** bekleyen eylemi düşürür; sınav ekranı da düşürür. **Varsayıldı.**
150. **Bugün:** yalnız yarım kalmış kurulum, yalnız yöneticiye; bekleyen güncelleme sayısı ve kapalı otomatik
    güncelleme Bugün'e girmez (tahta sayfası ve Envanter'de). **Varsayıldı.**
151. **Bekleyen sayı:** tahtanın kendi son listesine göre (benzetim); tahta listeyi tazeleyemiyorsa eskir. Liste
    tazelemesi (apt update) program tarafından YAPILMAZ. **Varsayıldı.**
152. **Kilitli tahtada "Güncelleme kuruluyor" sayfası:** gösterilmez; kilit ekranı kalır. **Varsayıldı.**
153. **`eta-unattended-upgrade` okulda kurulu ve açık mı, İlçe MEM ya da LiderAhenk güncelleme dağıtıyor mu?**
    Bilinmiyor; 0.23.0 ajanının raporuyla okulda görülecek (saha denemesi §4.1).

Kilit ekranında şimdiki/sıradaki ders ve öğretmen adı (0.24.0, §12.5). Kullanıcı 04.12.2026'da "ders programı,
mevcut ders, sonraki ders, ders öğretmeni bilgileri kilit ekranında görünecekti" dedi ve ilk adım için "Kilit
ekranı dersi" onayını verdi; ayrıntılar önerildiği gibi **varsayıldı**, kullanıcı ayrıca yanıtlamadı:

154. **Öğretmen adı her tahtada kendiliğinden mi görünsün?** Hayır: ayardır ve varsayılanı KAPALIDIR (tahta
    herkese açık ekrandır). 17.11.2026 kararı yalnız ayar açıkken değişir (kural 41). **Varsayıldı.**
155. **Ad biçimi:** "ad ve soyad" ya da "baş harf ve soyad" (yalnız ilk adın baş harfi). **Varsayıldı.**
156. **Aynı saatte birden çok öğretmen** (seçmeli gruplar): Türkçe sırayla virgülle; 60 karakteri aşarsa
    "N öğretmen". **Varsayıldı.**
157. **Özetin yeri:** sol sütunda, saat ve tarihin altında; sağ sütun (tuş takımı, gün programı) yerinde.
    **Varsayıldı; ekran ölçümü yapılmadı.**
158. **Sayaç:** ders içinde "N dk kaldı" (en az 1); teneffüste ve ilk dersten önce yalnız sıradaki dersin
    başlangıç saati, "N dk sonra" yok. **Varsayıldı.**
159. **Süren dersin listede vurgusu:** arka plan şeridi (kalın yazı satır enini değiştirir). **Varsayıldı.**
160. **Uzun satır:** ders adı "…" ile kısalır, öğretmen adı görünür kalır. **Varsayıldı.**
161. **Çok şubeli tahta:** özet başlığında şube, aynı anda süren öbür dersler "+N ders"; tek şubeli tahtada
    şube liste başlığına taşındı. **Varsayıldı.**
162. **Saati yanlış tahta:** yalnız "şimdiki ders" hesabı sunucu saatine göre düzeltilir (90 sn'den küçük fark
    yok sayılır); büyük saat tahtanın kendi saatini gösterir, düzeltilmez. **Varsayıldı.**
163. **Tahtanın tarihi farklıysa** özet gösterilmez (liste 0.13.1 kuralıyla durur). **Varsayıldı.**
164. **Ayar değişince** onaylı tahtalar uyandırılır; işlem kaydına yalnız biçim yazılır. **Varsayıldı.**
165. **Adın kaynağı:** yalnız Öğretmenler listesindeki etkin kayıt; eşlenmemiş ders ve pasif öğretmen adsız.
    Program öğretmenidir; nöbetçi ya da yerine giren görünmez (kart söyler). **Varsayıldı.**

aSc "Dersleri sınıfın kendi dersliğinde de say" (0.24.0, §12.3). Kullanıcı "sınıfın tüm programı derslikteymiş
gibi ele alma seçeneği olsa" dedi; ayrıntılar **varsayıldı**:

166. **Sözün yorumu:** aSc'de başka dersliğe yazılmış ders, sınıfın kendi dersliğindeki tahtada da dersli
    sayılsın. Kullanıcı bu yorumu teyit etmedi. **Varsayıldı.**
167. **Yerine mi, ek olarak mı?** Ek olarak (laboratuvarın tahtası da dersli kalır); varsayılan kapalı.
    **Varsayıldı.**
168. **Kendi derslikte o saatte başka sınıfın gerçek dersi varsa** o kalır, ezilmez; çakışma uyarısı verilmez,
    önizlemede ayrı sayılır. **Varsayıldı.**
169. **Eşleme listesi:** seçenek açılınca hiçbir kartta geçmeyen ana derslik de eşleme listesine girer;
    "Tahtaların şube bilgisini programdan güncelle" o tahtayı da kapsayabilir. **Varsayıldı.**
170. **Hatırlama:** seçim onayda hatırlanır; kapalı onay ve "unut" siler; "N eşleşme hatırlanıyor" sayısına
    girmez. **Varsayıldı.**
171. **Boş ders uyarısı:** sınıf laboratuvardayken kapalı duran kendi tahtası için de uyarı üretilir (kutu
    açıklaması söyler). Uyarı sayısı artabilir; kabul mü? **Varsayıldı.**
172. **Sınıf başkanı anahtarı:** oda kısıtı (kural 37) "tahtanın şube bilgisi ya da derslik programında aynı ders
    saati"dir. Şube bilgisi dolu olan kendi derslik tahtasında başkan laboratuvar saatinde zaten yazabiliyordu;
    seçenek açıkken şube bilgisi BOŞ olan kendi derslik tahtasında da yazabilir. Yine yalnız kendi dersliğinin
    tahtasıdır; başka şubenin tahtası açılmaz. **Varsayıldı** (kuralın amacıyla uyumlu sayıldı; kısıt ek satırları
    saymasın istenirse `tahta_ders`'e işaret eklemek gerekir, göç ister).

0.24.0 bağımsız incelemesinin düzeltmelerinde verilen kararlar (**varsayıldı**, kullanıcı ayrıca yanıtlamadı):

173. **Sunucuya ulaşamayan tahtada öğretmen adı:** 90 sn sonra (çevrimdışı sayılınca) ekrandan kalkar, ders ve saat
    kalır; kaldırılan tahtada bellekten de silinir. Bedeli: uzun sunucu kesintisinde ad görünmez. **Varsayıldı.**
174. **Eksik programda "Bugünün dersleri bitti." yazılmaz;** eski sunucuyla tam 24 satırlı günde de yazılmaz (zararsız
    yöndeki hata). **Varsayıldı.**
175. **Kısa kipte aynı kısa ada düşen iki öğretmen** (Ayşe ve Ali Yapay → "A. Yapay"): o ders saatinin adları tam
    yazılır (kısa seçiliyken tam adın görünebildiği tek durum); birebir adaşlarda kısa kalır. Seçenekler: tam ad
    (seçilen), kısa adı yinelemek ("A. Yapay, A. Yapay"), sayı yazmak ("2 öğretmen"). **Varsayıldı.**
176. **"Hatırlanan eşleşmeleri unut" ve bu aktarımdaki kutu:** seçenek hatırlanıyorsa kutu da kalkar; hatırlanmıyorsa
    (unut onu anmadığı için) kutuya dokunulmaz. **Varsayıldı.**

0.25.0 kilit ekranında duran duyuru ve biçimli metin (kullanıcı isteği 10.12.2026; dört karar kullanıcının, aşağıdakiler
**varsayıldı**, kullanıcı ayrıca yanıtlamadı):

177. **Biçim yazımı:** işaretli düz metin (`**`, `*`, `==`, `## `, `- `) + formda düğmeler; görsel (WYSIWYG) düzenleyici
    yok. JS'siz de elle yazılır. **Varsayıldı.**
178. **Kalış süresi:** 1 saat – 30 gün, varsayılan 1 gün. **Varsayıldı.**
179. **Duran duyuruda metin sınırı** 600, başlık 80 karakter (sütun sabit ölçülü; fazlası kesilirdi). **Varsayıldı.**
180. **Hedef yayımlanma anında sabitlenir:** gruba sonradan eklenen tahta duran duyuruyu almaz (tam ekran duyurudaki
    gibi). **Varsayıldı.**
181. **Kilitli tahtada tam ekran yok:** kilitliyken gelen duran duyuru tam ekran açılmaz; sonradan kilit açılınca da
    tam ekran gösterilmez (yalnız kilit ekranındaydı). **Varsayıldı.**
182. **Ders listesi duyuru varken gizlenir;** şimdiki/sıradaki ders özeti solda kalır. **Varsayıldı** (seçilen
    görünüm böyleydi).
183. **Seçilen duyuru 60 sn sonra en yenisine döner** (ders listesindeki kuralla aynı). **Varsayıldı.**
184. **Sunucudan kaldırılan tahtada (401/403)** duran duyuru süresi dolana kadar kilit ekranında kalır (kişi verisi
    taşımadığı sayıldı; öğretmen adındaki gibi silinmez). **Varsayıldı.**

0.26.0 kilit ekranı düzeni ve sayaçlar (kullanıcı isteği 10.12.2026; tuş takımı, sayaç türleri, hedef, deneme
başlatıcısı ve tam ekran kullanıcının kararı; aşağıdakiler **varsayıldı**):

185. **Gün sayacında ek yok:** kart "TYT / 183 / gün kaldı" ("TYT'ye 183 gün" değil). **Varsayıldı.**
186. **Hazır sınav adları** TYT, AYT, YDT, LGS, MSÜ; tarihleri idare girer, program yazmaz. **Varsayıldı.**
187. **Deneme sayacı kilidi değiştirmez;** panelden başlayanı tahtada gizlemek kilit kodu ister (çevrimdışıyken
    kodsuz). **Varsayıldı.**
188. **Tahtada süre sayacı** kod/PIN istemez, yalnız kilit açıkken yüzer düğmeden başlar, 10–180 dk. **Varsayıldı.**
189. **Süre dolunca** sesli uyarı yok (tahtanın sesi derste açık olabilir); "Süre doldu" 2 dk görünür. **Varsayıldı.**
190. **Tuş takımı katı** 30 sn dokunulmazsa kapanır. **Varsayıldı.**
191. **Sağ büyük kart** duyuru yoksa bugünün ders programını gösterir (0.25.0'da duyuru varken program gizliydi).
    **Varsayıldı.**

0.27.0 görevli ve izinli öğrenciler (kullanıcı isteği 15.12.2026; etiketler, gösterim ve varsayılan kapalı ayar
kullanıcının kararı; aşağıdakiler **varsayıldı**):

192. **Bildirim penceresi** dersin ilk 10 dakikasıdır; ekranda 2 dk kalır. **Varsayıldı.**
193. **Konum** sağ üst köşedir (USB bildirimi sağ altta); kilitliyken ve tam ekran sayfada bekler. **Varsayıldı.**
194. **Teneffüste** bildirim yoktur; dersin 10. dakikasından sonra açılan tahtada da yoktur (listede etiket vardır).
    **Varsayıldı.**
195. **Görevli önceliği:** aynı ders saatinde hem görevli hem izinli kaydı olan öğrenci "Görevli" görünür. **Varsayıldı.**
196. **Sınırlar:** ders başına 12 öğrenci (fazlası "ve N öğrenci daha"), aynı anda 4 ders. **Varsayıldı.**
197. **Öğrenci adı** yoklama listesinin maskesiyle yazılır (ayrı bir maske ayarı yok). **Varsayıldı.**
198. **Etiket yalnız "var" durumda** görünür; öğretmen "yok" işaretlerse "YOK" yazar (mazeret katmanı ayrıdır,
    kural 35). **Varsayıldı.**

0.28.0 yüzer düğmeden görevli/izinli (kullanıcı isteği 15.12.2026; bütün ders boyunca ve "Kapatılana kadar kalsın"
kullanıcının kararı; aşağıdakiler **varsayıldı**):

199. **Menü öğesi** yalnız liste doluyken ve menünün EN BAŞINDA çıkar; etiketi "Görevli/izinli (N)", N öğrenci
    sayısıdır ("ve N öğrenci daha" dahil). **Varsayıldı.**
200. **Ayrı düğme ayarı yok:** öğe Ayarlar › Tahtadaki yüzer düğme'de işaretlenmez; yüzer düğme kapalıysa (ya da hiç
    işlem seçilmemişse) öğe de yoktur. **Varsayıldı.**
201. **Kendiliğinden açılma** yalnız dersin ilk 10 dakikasında; ders ortasında açılan/kilidi açılan tahtada bildirim
    kendiliğinden çıkmaz, düğmeden açılır. **Varsayıldı.**
202. **Ders sonunda** bildirim açık kalmaz (liste boşalınca kapanır); teneffüste menüde öğe yoktur. **Varsayıldı.**

Altyapı (0.7.0 ve 6B):

42. **Hizmet hesabı Yerel Hizmet (LocalService) olsun mu?** (Karar, 0.8.0: evet, en az yetki; §15.6.)
    Sonucu: yedeğin ikinci kopyası ağ paylaşımına yazılamaz, yalnız yerel disk/USB. Ağ paylaşımı
    gerekiyorsa daha geniş yetkili hesap gerekir.
43. **Parola belirlenmeden yedek almamak** kabul mü? (Karar: hiç almamak + panoda sürekli kırmızı şerit.)
44. **Saklama:** varsayılan 14 günlük yedek yeterli mi? Okulun imha politikası daha kısa süre
    istiyorsa ayardan 3 güne kadar indirilebilir.
45. **Arıza kategorileri** okulun ihtiyacına uyuyor mu; eklenecek/çıkarılacak var mı?
46. **Öğrenci hesabından arıza bildirimi** açık kalsın mı? (Karar: açık; saatte 3 sınırı ve kayıtta
    hesap sınıfı görünür.)
47. **Arıza açıklamasındaki kişi adı:** yönetici açıklamayı sonradan düzeltebilsin mi (düzeltme hareket
    geçmişine "açıklama düzeltildi" diye düşer, eski metin saklanmaz)? Şimdilik düzeltme yok.
48. **Demirbaş numarası biçimi:** taşınır kayıt sistemindeki sicil biçimi mi, serbest metin mi?
    (Şimdi serbest metin, en çok 40 karakter; sicil numarasının biçimi §18'dedir.)
49. **Kapalı arızalar** ne kadar saklansın? (Karar: süresiz; cihaz bakım geçmişi.)
50. **Sunucu bilgisayarının güç ayarı** (uyku kapalı) kim tarafından yapılacak? Yazılım yalnız uyarır.
51. **Okul DNS'inde sunucu için ad tanımlanabiliyor mu?** Tanımlanabiliyorsa adres listesine eklenmesi
    önerilir; IP habersiz değişince tahtalar ada geçer.
52. **Envanter CSV'sinde MAC ve IP** bulunuyor (şartname böyle istiyor; eski tahta CSV'si bu iki alanı
    dışarıda bırakıyordu). Cihaz verisidir ama ağ yönetimi bilgisidir; CSV'den çıkarılsın mı?
53. **Arıza penceresi okulun renklerini kullansın mı?** Şimdi varsayılan tahta paletiyle çiziliyor
    (pencere servisten durum yayını almaz). İstenirse servis pencereye yalnız paleti verebilir.
Duyuruya görsel (tasarım 25.12.2026, §6.4; yanıt gelene kadar yazılan karar geçerli):

203. **Görselli duyuruda başlık zorunlu, metin isteğe bağlı** mı? (Karar: evet.)
204. **Dönüş süresi** 5/10/20/30 sn, varsayılan 10 sn uygun mu? (Karar: evet.)
205. **Kilit ekranında büyütülen görsel** 60 sn sonra kendiliğinden küçülsün mü? (Karar: evet.)
206. **Görseller yedeğe girsin mi?** (Karar: girmez; geri yüklemeden sonra eski duyurunun yalnız yazısı kalır.)
207. **Kullanılmayan görsel** ne zaman silinsin? (Karar: son yayından 30 gün sonra.)
208. **Kim yükleyebilsin?** (Karar: duyuru gönderebilen herkes, yani yönetici ve idareciler.)
209. **PDF/PowerPoint** doğrudan yüklenebilsin mi? (Karar: hayır; resim olarak kaydedilir.)
210. **Görsel tahtanın diskinde dursun mu?** (Karar: duyuru sürdüğü sürece evet; her açılışta yeniden inmesin.)
211. **Video sınırları yeterli mi?** (Karar: 200 MB, 20 dk, 1920x1080, yalnız H.264.)
212. **Seçilen süre video için ne demek?** (Karar: videonun başlayabileceği süre; başlayan video sonuna kadar oynar.)
213. **Aynı duyuruda görsel ve video birlikte olsun mu?** (Karar: hayır.)
214. **Oynarken kilitlenen ya da araya acil yayın giren tahtada video sonradan sürsün mü?** (Karar: hayır; "yarıda kaldı".)
215. **Oynatılamayan tahtada ne görünsün?** (Karar: metin yazıldıysa kalan sürede yazı; yazılmadıysa hiçbir şey.)
216. **Planlı video ne zaman dağıtılsın?** (Karar: gösterimden bir gün önce.)
217. **Program tahtanın sesini açsın mı?** (Karar: hayır; tahtanın o anki sesi kullanılır.)
218. **Oynatıcı kurulu değilse program kursun mu?** (Karar: hayır, kural 1 ve 40; tanılama ve panel haber verir.)

0.30.0 (video denetimi ve "Öğretmen başlatsın"; önerilenler varsayıldı):

219. **Video eklenince hangi seçenek işaretli gelsin?** (Karar: "Öğretmen başlatsın"; kendiliğinden başlaması için "Tam ekran".)
220. **Menüde en çok kaç video dursun?** (Karar: 6, en yenisi önde.)
221. **Yeni video gelince haber verilsin mi?** (Karar: köşede, oturumda bir kez, [Şimdi oynat] [Sonra].)
222. **Duraklatılıp unutulan video ne zaman kalksın?** (Karar: 15 dakika sonra.)
223. **Kaç kez izletildiği panelde görünsün mü?** (Karar: hayır; tahta bildirmez, öğretmenin kullanımı izlenmez.)
224. **Yüzer düğme kapalıysa?** (Karar: form reddeder ve nedenini söyler.)

0.31.0 (telefon kodu; önerilenler varsayıldı):

225. **Telefonu öğretmen kendisi tanımlayabilsin mi?** (Karar: hayır; yönetici, öğretmen yanındayken tanımlar.)
226. **Kilidi açan öğretmen yoklamada yeniden kod girsin mi?** (Karar: aynı tahtada 5 dakika içinde bir kez girmez.)
227. **Telefonu olan öğretmenin PIN'i yedek olarak dursun mu?** (Karar: hayır, kullanıcı onayı; yalnız takılı USB anahtarla geçer.)
228. **Hatalı telefon kodu PIN sayacına yazılsın mı?** (Karar, 28.12.2026 kullanıcı onayı: hayır; 10 dk bekletir, kalıcı kilitlemez.)
229. **Kilidi açan öğretmen işlem kaydında görünsün mü?** (Karar: yalnız öğretmen kodu; ad yazılmaz.)
230. **Ortak kilit kodu telefon kodu açılınca kapansın mı?** (Karar: hayır; kaldırılırsa açılışta kilit, otomatik giriş ve "Kilitle" düğmesi çalışmaz.)
231. **Kod ekranda gizlensin mi?** (Karar: görünür; bir kez geçer ve sürekli değişir.)
232. **Okul dışına gösterilen örnekte hangi uygulama adı geçsin?** (Karar: Google ve Microsoft Authenticator örnek olarak.)

Mevzuat denetimi (31.12.2026; dayanaklar §18; üçü de aynı gün kapandı):

233. ~~**Mazeret geriye doğru kaç gün girilebilsin?**~~ **Kapandı (31.12.2026, kullanıcı "31 güne çıkar"):** başlangıç en
    çok 31 takvim günü geriye gider (eskiden 7). OKY md. 36/7 özür belgesine özür gününü takip eden 5 iş günü tanır, okul
    yönetimi 20 iş gününe uzatabilir. Şube defteri düzeltmesi 7 günde kalır.
234. ~~**"Görevli" yokluk ayrı sayılsın mı?**~~ **Kapandı (31.12.2026, kullanıcı "Ayrı göster"):** icmal, metin ve CSV görevliyi
    özürlüden ayrı sayar (§14.2; kural 35'e istisna). OKY md. 36/3 faaliyet izinli süreyi devamsızlık süresine katmaz.
235. ~~**"Raporlu" türü tutulsun mu?**~~ **Kapandı (31.12.2026, kullanıcı "Birleştir"):** tür kalktı, "izinli" ile birleşti;
    eski kayıtlar göçle çevrildi. KVKK md. 6/1'e göre sağlık verisi özel niteliklidir, Kurulun 2018/10 sayılı kararı
    kriptografik muhafaza ister, canlı veritabanı ise şifresizdir. Eski yedekler türü saklama süreleri dolana,
    `goc-oncesi/` kopyası ise ardından üç göç kopyası daha alınana ya da elle silinene kadar taşır.

USB anahtar (0.11.0; yanıt gelene kadar karar geçerli):

60. **Öğretmen anahtarında PIN sorulsun mu?** (Karar, 0.11.0: varsayılan sorulmaz; Ayarlar'dan açılır.
   Bedeli: bellek tahtada takılıyken bir öğrenci dosyayı kopyalarsa o öğretmen adına yoklama yazıp kilidi
   açabilir; her kayıt anahtar kimliğiyle iz bırakır ve yoklama düzeltilebilir.)
61. **İdare anahtarıyla alınan yoklama kimin adına?** (Karar, 0.11.0: "idare (kullanıcı adı)" adına,
   öğretmen seçilmez. İstenirse tahtada dersin öğretmenini seçme adımı eklenir.)
62. **Kilidi hangi anahtar açsın?** (Karar, 0.11.0: ayar açıkken idare ve öğretmen anahtarlarının ikisi
   de; ayar kapatılınca hiçbiri. Yalnız idare anahtarı seçeneği istenirse ayar genişletilir.)
63. **Tahtada bellek takınca dosya yöneticisi kendiliğinden açılıyor mu?** Açılıyorsa anahtar dosyası
   ekranda herkese görünür; PIN varsayılanları buna göre gözden geçirilir. Okulda denetlenecek.
64. **Belleğin her tanınması işlem kaydına yazılsın mı?** (Karar, 0.11.0: yazılmaz. Tahta belleği takılır
   takılmaz, dokunuş beklemeden tanır; bellek yalnız sunum için takıldığında da. Her tanımayı kayda yazmak,
   işlem kaydını gören her panel kullanıcısına personelin gün gün hangi tahtada olduğunu süresiz gösterirdi;
   bu, "yalnız son kullanım" kararıyla çelişir. Kayda yalnız yoklama, kilit açma ve reddedilen denemeler
   düşer — bugünkü kod + PIN yoklamasının kaydıyla aynı düzey. İşlem kaydı sayfası idareciye de açıktır;
   USB satırları yalnız yöneticiye gösterilsin mi?)

## 18. Dayanaklar

Arayüzde hiçbir mevzuat maddesine atıf yapılmaz; bu bölüm geliştirme belgesidir. 31.12.2026'da eski "doğrulanacaklar"
listesi resmî metinle tek tek karşılaştırıldı. Metinler `docs/mevzuat/` altındadır (kanonik nüsha evrakmotoru deposunda);
her atıf, hükümden birebir alıntısıyla `scripts/mevzuat/mevzuat_proje.py::DAYANAKLAR` tablosundadır ve
`tests/test_mevzuat_atiflari.py` ikisini de denetler. Kısaltmalar: KVKK (6698 sayılı Kanun), OKY (Ortaöğretim Kurumları
Yönetmeliği).

### 18.1 Doğrulananlar

| Konu | Dayanak | Hüküm ve programa etkisi |
|---|---|---|
| Ders yoklamasını kim alır (§14, §14.3) | OKY md. 86/4-h | Öğretmen "ders başlangıcında öğrenci yoklamasını yapar". Sınıf başkanı kaydı bu yüzden yalnız deneme amaçlı yardımcı kayıttır ve öğretmen önceliği uygulanır (K5). OKY md. 32 sınıf başkanının seçimini düzenler, yoklama görevi vermez. |
| Yoklamanın işlenmesi (§14, K5) | OKY md. 36/2-a | Devamsızlık ders öğretmenince yoklama fişine, ilgili müdür yardımcısınca e-Okul'a işlenir. Asıl kayıt fiş ve e-Okul'dur; program yardımcı kayıttır. |
| Ders saatinden güne çevirme (K2) | OKY md. 36/2-b | Günlük toplam ders saatinin 2/3'ü ve fazlası bir gün, diğerleri yarım gün. Program çevirme yapmaz, ders saatini gösterir. |
| Geç gelme (§14.2) | OKY md. 35/1 | Geç gelme birinci ders saati için belirlenen süreyle sınırlıdır: "geç"in yalnız devrenin ilk dersinde seçilmesi bununla uyumludur. Her beş geç kalmanın yarım gün sayılması programda hesaplanmaz (K2). |
| Özür belgesi (§14.2) | OKY md. 36/7 | Özür gününü takip eden en geç 5 iş günü; zorunlu hâllerde okul yönetimince en çok 20 iş gününe uzatılır. Mazeret bu yüzden 31 gün geriye girilebilir (soru 233, kapandı). |
| Faaliyet izni (§14.2, §14.4) | OKY md. 36/3 | Faaliyet izinli sayılan süre devamsızlık süresine dâhil edilmez. İcmal ve CSV görevliyi bu yüzden ayrı sayar (soru 234, kapandı). |
| Veri güvenliği (§13, §14, §15.1) | KVKK md. 12/1 | Uygun güvenlik düzeyi için gerekli her türlü teknik ve idari tedbir. Yetki, maske, silme ve şifreli yedek bu yükümlülüğün tedbirleridir; hüküm belirli bir tekniği adıyla saymaz. |
| Yalnız gereken alanın okunması | KVKK md. 4/2-ç | İşlendikleri amaçla bağlantılı, sınırlı ve ölçülü olma. |
| Süreli saklama ve silme (K3) | KVKK md. 4/2-d, KVKK md. 7/1 | Amaç için gerekli süre kadar muhafaza; sebep kalkınca resen silme. "Öğretim yılı sonu" süresi hükümde yazmaz, okul idaresinin kararıdır. |
| "Raporlu" türü (§14.2) | KVKK md. 6/1 | Kişilerin sağlığıyla ilgili veri özel nitelikli kişisel veridir. Tür, sağlık durumuna işaret ettiği için kaldırıldı, "izinli" ile birleşti (soru 235, kapandı); KVKK md. 6/4 böyle veri için Kurulca belirlenen yeterli önlemleri şart koşar. |
| Aydınlatma (soru 33, 68, 135; boş ders uyarısı) | KVKK md. 10/1, Aydınlatma Tebliği md. 5/1-a, 5/1-d | Kişisel veri işlenen her durumda yapılır, ilgilinin talebine bağlı değildir. Boş ders uyarısı ad taşımaz ama derslik ve saatten öğretmen belirlenebilir (KVKK md. 3/1-d: kimliği belirlenebilir kişiye ilişkin her bilgi kişisel veridir); öğretmenler de aydınlatılır, bu okul idaresinin sorumluluğundadır (K6). |
| Arıza açıklamasındaki kişi adı (soru 47) | KVKK md. 11/1-d, KVKK md. 11/1-e | İlgili kişi eksik ya da yanlış verinin düzeltilmesini, KVKK md. 7/1 çerçevesinde silinmesini isteyebilir. Programda açıklama düzeltilemez; soru 47 bu hükümle birlikte yanıtlanmalıdır. |
| Demirbaş numarası (soru 48) | Taşınır Mal Yönetmeliği md. 36/2, 36/3 | Sicil numarası üç grup rakamdır (taşınır kodu, giriş yılının son iki rakamı, giriş sıra numarası); elektronik kayıtta sıra uygun verilen numara onun yerine geçer. Biçim tek olmadığı için serbest metin alanı uygundur. |
| Acil yayın "uyarı sistemi" mi (soru 9) | İşyerlerinde Acil Durumlar Hakkında Yönetmelik md. 10/1, 12/1-f | Uyarı verme yöntemini işveren belirler ve yazılı hâle getirir; uyarı sistemleri, bulunması hâlinde krokide yer alır. Hüküm bir yazılımı uyarı sistemi saymaz da dışlamaz da: karar planı hazırlayanlarındır, yazılım bu iddiada bulunmaz. |

Madde numarası olmayan resmî kaynaklar (denetçi sınamaz, elle okundu):

- Şifreli yedek: Kişisel Verileri Koruma Kurulu'nun 31/01/2018 tarihli ve 2018/10 sayılı kararı (kvkk.gov.tr/Icerik/4110/2018-10,
  31.12.2026'da okundu), elektronik ortamdaki özel nitelikli veri için kriptografik yöntemle muhafazayı ve anahtarların güvenli
  ve farklı ortamlarda tutulmasını sayar. Yedek (§15.1) buna uyar: dosya şifrelidir, sunucuda yalnız açık anahtar durur.
  Canlı veritabanı şifresizdir; mazeret türlerinden "raporlu" bu yüzden kalktı (soru 235).
- Sınavda gözetmen (§13): MEB "2026-2027 Ülke Geneli 1. Dönem 1. Ortak Yazılı Sınavlar Kılavuzu" 9. bölüm, katılımın sınıf
  yoklama listesine işlenip imzalanmasını ve kopyada tutanak düzenlenmesini görevli/gözetmen öğretmene verir. Kılavuz yalnız
  ülke geneli sınavlar içindir; okul geneli sınavda dayanak okulun kendi görevlendirmesidir.
- Tatbikat verisi: MEB 2021/13 sayılı Genelge, tatbikat sonunda MEBBİS İSGB Modülü'ne veri girişini ister; alan listesini
  vermez (soru 6 açıktır).
- Etkileşimli tahta: MEB 2026/70 sayılı Genelge'nin 35. sırası Pardus'ta kalınmasını ve güncellemelerin aksatılmamasını ister
  (kural 40'ın bekletmesi en çok 30 dakikadır, güncellemeyi engellemez). Tahtanın teneffüste kilitlenmesine ilişkin hüküm
  bulunamadı; kilit okul yönetimi tedbiridir (soru 15). Öğrencinin kendi bilişim aracıyla ilgili disiplin hükmü okulun
  tahtası için dayanak gösterilmez.

### 18.2 Karşılığı bulunamayanlar

- "İlk ve son 10 dakika salondan çıkılmaz" (soru 21): OKY'de, MEB Yazılı ve Uygulamalı Sınavlar Yönergesi'nde, Ölçme ve
  Değerlendirme Yönetmeliği'nde ve yukarıdaki kılavuzda böyle bir hüküm yoktur. Okul tercihi olarak kalır, dayanak yazılmaz.
- Okulun kişisel veri saklama ve imha politikasıyla uyum (K3, K6): politika kurumun kendi belgesidir, depoda yoktur; okul
  idaresi karşılaştırır.
