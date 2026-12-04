# 0.23.0 — ETAP güncellemesine karşı kapatma koruması ve güncelleme durumu

2 Aralık 2026. Ayrı sürüm olarak yayımlanmadı; 04.12.2026'da GitHub'daki v0.24.0'ın içinde çıktı. Okuldaki kurulu
sunucu ve tahtalar değiştirilmedi. Denemeler
uydurma veriyle ve geçici klasörde yapıldı; gerçek bir ETAP tahtasında denenmedi.

## Neden

Kullanıcı, tahtadaki programın ETAP güncellemelerini denetleyip indirmesini ve kurmasını sordu (02.12.2026).
Fizibilite incelemesinin sonuçları:

- ETAP'ın kendi güncelleme düzeni var: Pardus Güncelleyici her gün paket listesini tazeler, kurulum için
  etapadmin parolası ister. Ekim 2026'dan beri ETAP deposunda `eta-unattended-upgrade` (Debian'ın kendiliğinden
  güncelleme aracı) da var.
- Tahta Kontrol'ün kendi kurucusu kural 1 ve 32'yi değiştirirdi (tahta internete çıkardı). Yarıda kalan bir
  kurulum tahtayı açılmaz bırakabilir; onarım etapadmin işidir.
- Bugün de bir risk var: tahta güncelleme kurarken panelden ya da otomatik kapatmayla kapatılırsa kurulum
  yarıda kesilir.

Öneri internetsiz bir sürümdü; kullanıcı "Evet, yaz" dedi. **Program ETAP'ı güncellemez, indirmez, paket
listesini tazelemez.** Kural 1 ve 32 değişmedi.

## Ne değişti

### Güncelleme kurulurken tahta kapanmaz

Tahtada paket kuruluyorsa (dpkg kilidi tutuluyor ya da root yetkili bir `dpkg` kurulum yapıyor) kapatma ve
yeniden başlatma bekletilir. `dpkg -l` gibi yalnız okuyan çağrılar ve başka kullanıcıların `dpkg` adlı süreçleri
sayılmaz. Bu, bütün yollar için geçerlidir: panelden kapatma, otomatik kapatma, yüzer düğme, uyarı süresinin
dolması.

- Komutun sonucu "Tahtada paket kuruluyor (ETAP güncellemesi); kapatma kurulum bitince uygulanacak. 30 dk
  içinde bitmezse ya da acil yayın/sınav başlarsa uygulanmaz." der. Söz verilmez: sonuç işlem kaydına "Tahta
  olayı" olarak düşer.
- Kurulum bitince (10 sn kesintisiz "sürmüyor" görülünce) eylem uygulanır. Uygulanırken yeniden denetlenir:
  araya yeni bir kurulum girdiyse yine bekler, ama 30 dakika ilk bekletmeden sayılır (sınır sıfırlanmaz).
- **30 dakikada bitmezse eylem uygulanmaz** ve işlem kaydına "uygulanmadı" olayı düşer. Takılı kalmış bir
  kurulum tahtayı sonsuza dek açık tutmaz, kesilmez de.
- Bekleyen yeniden başlatmanın üstüne kapatma gelirse kapatma geçerli olur.
- Kurulum sürerken acil yayın ya da sınav ekranı VARSA komut hiç bekletilmez, "Tahtada paket kuruluyor ve acil
  yayın sürüyor; kapatma uygulanmadı." gibi bir sonuçla reddedilir. Bekletme sırasında acil ya da sınav
  başlarsa bekleyen eylem düşer.
- Bekleyen eylem tahtada `durum.json`'a da yazılır: ajan servisi aynı açılışta yeniden başlarsa (ör. ajan
  güncellemesi) bekletme sürer; tahta yeniden açılmışsa ya da 30 dk dolmuşsa geri yüklenmez.
- Ekranda "Güncelleme kuruluyor" sayfası çıkar: "Tahtayı kapatmayın, fişini çekmeyin". Vazgeç bekleyen
  kapatmayı iptal eder; güncellemeye dokunmaz. Kilitli tahtada kilit ekranı kalır; kilitliyken yoklama
  açıksa sayfa yoklamanın önüne gelir (yoklama uyarısız kesilmesin).
- Güncelleme sürerken "Ajanı güncelle" de kurulmaz; komut "Güncelleme bitince yeniden deneyin" der.

### Tahta sayfası › Bakım › Bağlantı ve ajan › ETAP güncellemesi

Yeni satır. Tahta şunları bildirir (internete çıkmadan, kendi dosyalarından):

| Satır | Nereden |
|---|---|
| Sürüm (ör. "ETAP 23.4.3") | `base-files` paketinin sürüm dizesi |
| Otomatik güncelleme: açık · kapalı · kurulu değil | `unattended-upgrades` kurulu mu, `apt-config` ayarı |
| ETAP'ın otomatik güncelleme paketi kurulu | `eta-unattended-upgrade` |
| Son güncelleme | apt geçmişinde paket yükseltilen en son gün |
| Bekleyen güncelleme | tahtanın KENDİ son paket listesine göre (benzetim; indirme yok) |
| Paket listesi N gün önce tazelendi | apt'nin başarılı tazeleme damgasından (`update-success-stamp`; `update-stamp` başarısız tazelemede de yazıldığı için kullanılmaz); liste 7 günden eskiyse "sayı güncel olmayabilir". Damga yoksa "listedeki en yeni depo yayını N önce" yazar (yalnız üst sınırdır, uyarı verilmez) |
| Yarım kalmış kurulum | `dpkg-query` paket durumu (yarı kurulu, yarı yapılandırılmış, tetik bekliyor, yeniden kurulmalı) ya da `/var/lib/dpkg/updates`; onarım için etapadmin yönergesi |
| Şu an kuruluyor · kapatma bekletiliyor | anlık; tahta çevrimdışıysa gösterilmez |

Tahta raporu açıldıktan 5 dakika sonra okur, sonra 6 saatte bir yeniler; kurulum sürerken okumaz, okuma
sırasında kurulum başlar (ya da başlayıp biterse) sonucu atar. Kurulum bitince rapor hemen yeniden okunur; yarım
kurulum görülmüşse 10 dakikada bir yalnız yarım durumu denetlenir (onarıldığında uyarı kalksın; uzun apt benzetimi
yinelenmez), onarılınca rapor bütünüyle yeniden okunur. Bekleyen sayısı kesilmemiş çıktıdan sayılır.
Paket adı, dosya yolu ve hata metni sunucuya gitmez.

### Envanter

- Yeni **ETAP güncellemesi** sütunu: sürüm, otomatik güncelleme, son güncelleme, bekleyen sayı. Yarım kurulumu
  olan tahta rozetle işaretlenir ve sıralamada başa gelir.
- CSV'nin sonuna beş sütun eklendi: ETAP sürümü, Otomatik güncelleme, Son ETAP güncellemesi, Bekleyen
  güncelleme, Yarım kurulum. Eski sütunların yeri değişmedi.
- ETAP paket listesi alfabetik ilk 30 paketle kesiliyordu. Artık önce `base-files`, `eta-touchdrv`,
  `eta-unattended-upgrade`, `unattended-upgrades`, `pardus-update` gelir; sınır 60'tır.

### Bugün

Yarım kalmış kurulumu olan tahta varsa yöneticiye uyarı satırı çıkar: "N tahtada ETAP güncellemesi yarım
kalmış." Envanter'e götürür. Tahtanın adı Bugün'e yazılmaz. İdareci görmez (onarım etapadmin işidir). Başka
güncelleme bilgisi Bugün'e girmez.

### Tanılama

- "İnternet ve paket deposu" satırı artık doğru adrese bakar. 0.22.0'a kadar `depo.pardus.org.tr:443`
  deneniyordu; ETAP 23'ün deposu `depo.etap.org.tr`dir ve yalnız HTTP (80) üzerinden çalışır. Önce tahtanın
  kendi apt kaynakları denenir. Yalnız TCP bağlantısı açılıp kapanır; veri gönderilmez.
- Yeni "ETAP güncellemesi" satırı tahta sayfasındaki bilgiyi tahtada da verir. Servisin bellekteki son
  raporunu kullanır; uzun süren apt benzetimini tanılama sırasında yeniden çalıştırmaz (sunucu döngüsü
  durmasın). Komut satırından (`tahta-ajan tani`) çalışınca raporu kendisi okur.

**Ajan güncellemesi bu özellikler için gereklidir.** Güncellemek yine isteğe bağlıdır; güncellenmeyen tahtada
kapatma eskisi gibi hemen uygulanır ve satır "ajan desteklemiyor" der. Veritabanına göç eklenmedi.

## Bilinen sınırlar

Gerçek ETAP'ta denenmedi; denenecekler `docs/saha-denemesi.md` §4.1'de (E1–E9):

- `eta-unattended-upgrade`'in okulda kurulu ve açık olup olmadığı, ayarının nasıl okunacağı bilinmiyor.
  Paketin yapılandırması yayımlanmamış; "otomatik güncelleme açık/kapalı" satırı Debian'ın standart ayarına
  (`APT::Periodic::Unattended-Upgrade`) bakar.
- Pardus Güncelleyici'nin kurulumu (`pkexec` altında apt) dpkg kilidini tutar; ajan onu görür. Kilit almayan
  başka bir kurucu görülmez.
- Tahta güncelleme sürerken fişten çekilirse bu sürüm bir şey yapamaz. Bekletme yalnız Tahta Kontrol'ün
  kapatmasını kapsar.
- Bekleyen sayı tahtanın son listesine göredir. Tahta internete çıkamıyorsa liste eskir ve sayı düşük görünür;
  satır listenin yaşını gösterir.

## Varsayılan kararlar

Kullanıcı ayrıca yanıtlamadı; `docs/tasarim.md` §17 soru 146–153:

- bekletme bütün güç yollarına uygulanır;
- en çok 30 dakika; sonra eylem uygulanmaz;
- Vazgeç ve acil yayın bekleyen eylemi düşürür;
- Bugün yalnız yarım kurulumu ve yalnız yöneticiye gösterir;
- program ETAP'ı kurmaz ve indirmez (kural 1 ve 32 aynı).

## Denendi

- Birim testleri: `/proc/locks` ayrıştırması, `dpkg` süreci, apt ayarı ve geçmişi, benzetim sayımı, yarım
  kurulum, deb822 kaynakları, servis akışı (bekletme, 30 dk, Vazgeç, acil, yüzer düğme, ajan güncellemesi),
  sunucu süzgeci, tahta sayfası, Envanter ve CSV, Bugün (iki rol). Bütün test takımı geçti.
- Bağımsız çok ajanlı inceleme (dört boyut: servis, okuyucu, sunucu, güvenlik). Doğrulanan bulgular
  düzeltildi ve teste bağlandı: yetkisiz kullanıcının `dpkg` adlı süreçle kapatmayı süresiz engellemesi (uid 0
  ve salt okur denetimi), 6000 karakterde kesilen çıktı yüzünden düşük bekleyen sayısı (`calistir_tam`),
  kurulumla çakışan okumanın 6 saat "yarım" göstermesi, liste yaşının depo yayın zamanından okunması,
  `dpkg --audit` çağrısının ajanın kendi okumasını "kuruluyor" saydırması (yerine `dpkg-query`), tutulan (hold)
  ve kaldırılmış (rc) paketlerin yanlış sayılması, bozuk gz geçmişi, `apt-config` hatasının "kapalı" sayılması,
  tanılamanın döngüyü durdurması, bekletmenin servis yeniden başlayınca kaybolması, yeniden bekletmede 30 dk'nın
  sıfırlanması, bekçinin tek hatada durması, çevrimdışı tahtada eski "kuruluyor", Envanter sıralaması. Bilerek
  bırakılanlar: btrfs alt biriminde kilit eşlemesi (süreç denetimi yine yakalar), deb822 çok satırlı `URIs`,
  panelde "zorla kapat" seçeneği (ayrı karar).
- Düzeltmeler ayrıca bağımsız ajanlarla bulgu bulgu doğrulandı. Bu ikinci tur altı küçük sorun daha buldu ve
  onlar da düzeltildi: yarım kurulumda 10 dk'da bir tam rapor okunması (artık yalnız yarım denetimi), apt'nin
  `DPkg::Options`'ı eklediği salt okur dpkg çağrısının "kuruluyor" sayılması, başarısız tazelemede de yazılan
  `update-stamp`'in "tazelendi" sayılması, panelde "en çok 30 dk" sözü, okuma sürerken başlayıp biten kurulumun
  bayat bekleyen sayısını 6 saat bırakması, tanılamada süresiz ad çözümlemesi. Bütün test takımı ve `ruff`
  yeniden geçti.
