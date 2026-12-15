# 0.26.1 — Ekran yardımcısının tanılama günlüğü ve takılan dokunuş

11 Aralık 2026. Ayrı yayımlanmadı; v0.27.0'ın içindedir (15.12.2026). Gerçek bir ETAP tahtasında denenmedi.

## Neden

Kullanıcı 0.26.0'ı bir tahtada denedi: ajan güncellendikten sonra yüzer düğme dondu, tahta yeniden başlatılınca sorun
geçti. Neden kodda kesin bulunamadı. İki fark var:

- Güncellemede servis yeniden başlar, eski sürümlü ekran yardımcısı ona "yeniden başla" iletisiyle kendini yerinde
  yeni sürümle başlatır (`os.execv`).
- Tahta yeniden başlatılınca yardımcı masaüstünden sıfırdan açılır.

Kullanıcı sorun yeniden çıkarsa ne olduğunu görebilmek için tanılama günlüğü istedi ("Evet, günlük ekle").

İnceleme sırasında kodda bir aday da bulundu: yüzer düğme bir dokunuşun başladığını (TOUCH_BEGIN) görüp bitişini
(TOUCH_END/CANCEL) hiç almazsa sonraki bütün dokunuşları ve fare basışlarını "aynı dokunuşun öykünmesi" sayıp yok
sayıyordu. Düğme ancak tam ekran bir sayfa (kilit, duyuru) açılınca kendine geliyordu. Yardımcı tam dokunulurken
yeniden başlarsa ya da pencere yöneticisi dokunuşu alırsa böyle olabilir. Bu doğrulanmadı.

## Ne değişti

### Günlük (`tahta_ajan/ekran_gunlugu.py`, yeni; yalnız standart kitaplık)

- Dosya: oturum hesabında `~/.cache/tahta-kontrol/ekran.log` (`XDG_CACHE_HOME` varsa onun altında). 256 KB'ı aşınca
  `ekran.log.1`'e döner; dakikada en çok 120 satır (fazlası tek "satir_atlandi" satırıyla sayılır). Yazma hatası
  yardımcıyı durdurmaz.
- Yazılanlar: yardımcının başlaması (sürüm, üst süreç, güncelleme sonrası mı, aynı kullanıcının başka kaç ekran
  yardımcısı süreci var), "yeniden başla" iletisi, servis bağlantısı koptu/geldi, tam ekranın açılıp kapanması (sayfa
  adı), yüzer düğmenin görünmesi/gizlenmesi, dokunuş başladı/bitti/iptal, yok sayılan fare basışı, menü açıldı/kapandı,
  menü seçimi ve servisin yanıtı, yakalanmamış hatalar.
- Donma bekçisi: ana döngü 3 sn'den uzun yanıt vermezse o an nerede takıldığı ("dosya:satır:işlev") bir kez, döngü
  dönünce toplam süre yazılır.
- KVKK (kural 6): yalnız olay adları, sayılar ve kısa tanımlayıcılar yazılır. Dize değerleri `[A-Za-z0-9_.:-]` ile
  süzülür ve 40 karakterde kesilir. Duyuru, öğrenci/öğretmen adı, ders, kod, hata iletisinin metni, dosya yolu ve
  hesap adı yazılmaz; hata kaydında yalnız istisna türü ve konumlar vardır. Dosya sunucuya gönderilmez, tanılama
  raporuna girmez.

### Takılan dokunuş (`tahta_ajan/yuzer.py`)

- 10 sn hiçbir olay gelmeyen basış ya da dokunuş bitmiş sayılır (`TAKILMA_SN`, `takili_basis_mi`); düğme yeniden
  dokunuş kabul eder. Böyle bir sıfırlama günlüğe `yuzer_takili_basis` olarak yazılır. Bu satır görülürse aday
  doğrulanmış olur.

Ajan değişti (sürüm yükseldi; tahtalar "güncelleme var" görür). Sunucu değişmedi, göç yok.

## Sorun yeniden çıkarsa

Tahtayı yeniden başlatmadan önce, öğretmen oturumunda bir uçbirimde:

```
tail -n 80 ~/.cache/tahta-kontrol/ekran.log
ps -eo pid,lstart,args | grep "tahta_ajan ekran"
```

Bakılacaklar:

- `basladi … diger=1` ya da `ps`'te iki satır: iki yardımcı üst üste.
- `ana_dongu_tepkisiz`: yardımcının kendisi takıldı.
- `yuzer_takili_basis`: kaybolan dokunuş bitişi, ve düğme 10 sn sonra kendine geldi.
- Hiçbir `yuzer_dokunma_basladi` satırı yoksa dokunuş düğmeye hiç ulaşmıyor (pencere yöneticisi).

Çıktıda kişi verisi yoktur; olduğu gibi paylaşılabilir.

## Denenenler

- Birim testleri (`tests/test_ekran_gunlugu.py`): süzme, sınır, yedeğe dönme, hata metninin yazılmaması, `/proc`
  taraması, donma bekçisi, takılma süresi, günlük çağrılarında durum içeriği olmaması.
- Bütün test takımı ve `ruff`. Gerçek ETAP'ta ve Xvfb'de dokunuşla denenmedi.
