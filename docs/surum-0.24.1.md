# 0.24.1 — Ajanın yerel bağlantısı ve gizli dosyaların yazımı

6 Aralık 2026. GitHub'da v0.24.1 olarak yayımlandı; dosyalar indir.okulapp.org'da, okulapp.org kartı güncel.
Okuldaki kurulu sunucu ve tahtalar değiştirilmedi. Gerçek bir ETAP
tahtasında denenmedi.

## Neden

Programın bağımsız bir incelemesi (06.12.2026) iki bulguyu öncelikli saydı; ikisi de kodda doğrulandı. Kullanıcı
"Yerel soket + dosya yazımı" diyerek bu ikisinin düzeltilmesini istedi.

1. Ajanın yerel bağlantı noktasında (127.0.0.1:47811; ekran yardımcısı, "Yoklama Al" kısayolu ve arıza penceresi
   buraya bağlanır) satır uzunluğu ve bağlantı sayısı için sınır yoktu. Kısa ömürlü komut istemcisi de kilit kodu
   gibi ekran iletilerini gönderebiliyordu.
2. `ajan.json` (tahta anahtarı) ve `durum.json` (kilit kodu özeti) önce herkesin okuyabileceği izinle yazılıp sonra
   0600 yapılıyordu; diske indirme (`fsync`) yoktu.

## Ne değişti

### Yerel bağlantı (`tahta_ajan/servis.py`)

- Bir satır en çok 64 KB'tır (`YEREL_SATIR_EN_COK`). Aşan satır belleğe biriktirilmez, bağlantı kapatılır.
- İlk satır gelmeye başladıysa 3 sn içinde tamamlanmalıdır (`YEREL_ILK_SATIR_SN`); yarım satırla bekleyen bağlantı
  kapatılır. Hiç satır gelmezse bağlantı eskisi gibi ekran yardımcısı sayılır (kural 20 değişmedi).
- Aynı anda en çok 32 yerel bağlantı açık olabilir (`YEREL_BAGLANTI_EN_COK`); fazlası hemen kapatılır.
- İlk satırda `arayuz: komut` diyen bağlantı yalnız `merhaba`, `ekran_durumu`, `yoklama_ac` ve `ariza` gönderebilir
  (`KOMUT_ILETILERI`). Kilit kodu, duyuru/kapatma/temizlik iptali, çevrimdışı açma, gözetmen ve yoklama adımları
  reddedilir. Komut istemcisi sonradan `merhaba` ile kendini ekran diye tanıtamaz. Yüzer düğme ve USB kilit açma
  iletileri eskisi gibi kendi reddini yanıtlar.

### Gizli dosyalar (`tahta_ajan/ayar.py`, `kur.sh`, `tahta_sunucu/marka.py`)

- Yeni ortak işlev `ayar.atomik_yaz`: geçici dosya baştan 0600 izniyle, `O_EXCL | O_NOFOLLOW` ile açılır (sembolik
  bağ izlenmez; önceki yarım yazımdan kalan dosya silinir), içerik `fsync` ile diske indirilir, `os.replace` ile
  yerine konur, dizin de `fsync`'lenir. `ajan.json`, `durum.json` ve logo bu yoldan yazılır.
- `kur.sh` yeniden kurulumda `ajan.json`'u aynı biçimde yazar.
- Sunucudaki okul logosu da `fsync`'le yazılır.

## Bilerek yapılmayanlar

- **Ekran iletilerine oturum kimliği denetimi (`_etkin_oturumdan`) eklenmedi.** Kilit kodu, çevrimdışı açma ve
  kapatma iptali için yanlış bir "oturum değil" kararı öğretmenin kilidi açamaması ya da dersteki tahtanın kapanması
  demektir (kural 3). Yalnız kendini komut istemcisi diye tanıtan bağlantı reddedilir; bu, gerçek ekran yardımcısını
  hiçbir koşulda engellemez.
- **Unix soketine geçilmedi.** Aynı oturumda çalışan bir süreç, ekran yardımcısıyla aynı kullanıcıdır: yardımcıyı
  doğrudan kapatabilir. Kilit ekranı bu tür bir sürece karşı koruma değildir; yapılanlar servisin (root) çökertilmesini
  ve komut istemcisinin yetkisini sınırlar.
- **`/etc/tahta-kontrol` ve `/var/lib/tahta-kontrol` dizinlerinin izni değiştirilmedi** (0755). Dosyaların kendisi
  0600'dür; dizini 0700 yapmanın tanılama ve kurulum betiklerine etkisi denenmedi.

## Bilinen sınırlar

- 32 bağlantı sınırını dolduran bir süreç, yeni açılan ekran yardımcısının bağlanmasını engelleyebilir. Sınır
  olmadan da dosya tanıtıcıları tükenerek aynı sonuç (ve sunucu bağlantısının kopması) olurdu.
- 0600 izni ve sembolik bağın izlenmemesi testi yalnız POSIX'te çalışır; bu sürüm Windows'ta yazıldı ve o test
  orada atlandı. 06.12.2026'dan beri CI'da (GitHub `ubuntu-latest`) ayrı adımda atlanmadan geçer; atlanırsa iş
  düşer. Gerçek ETAP'ta denenmedi.

## Ajan, göç

Ajan DEĞİŞTİ (sürüm yükseldi, tahtalar "güncelleme var" görür). Yeni yetenek yok, sunucu–ajan sözleşmesi aynı.
Göç YOK. Testler: `tests/test_ajan_yerel_soket.py`.
