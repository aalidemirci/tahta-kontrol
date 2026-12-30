# 0.31.1 — Ekran klavyesi kilit ekranını kapatmıyor

30 Aralık 2026. GitHub'da v0.31.1 olarak yayımlandı; 0.31.0'ın (ön sürüm) telefon kodunu da içerir. Klavye düzeltmesi
gerçek ETA Klavye ile benzetimde denendi, ETAP tahtasında denenmedi.

## Neden

Bir ETAP tahtasında tahta kilitliyken ekran klavyesi (ETA Klavye) açık kaldı: tuş takımını örttü, kendi düğmesiyle
kapatılamadı, kilit açılamadı ve tahtanın fişi çekildi. ETA Klavye'nin penceresi pencere yöneticisini atladığı için
tam ekran kilit ekranının üstünde kalır; kilit bütün dokunuşları kendine bağladığı için de klavye dokunuş almaz.
Sorun 0.31.0'a özgü değildir, ilk sürümden beri vardır.

## Ne değişti

- Tahta kilitlenince açık olan ekran klavyesi gizlenir. Kilit sürerken yeniden açılırsa en geç bir saniyede yine gizlenir.
- Klavye programı kapatılmaz, ayarları değişmez; kilit açılınca eskisi gibi kullanılır.
- Klavye ya da oturumun veri yolu yoksa hiçbir şey değişmez; kilit ekranı onu beklemez.
- **Panel:** bir tahtanın bildirdiği durum bozuk gelirse sınav ve tahta sayfaları artık hata vermez. Görevli/izinli
  bildiriminin ayar metni düzeltildi (bildirim Kapat'a basılana ya da ders bitene kadar kalır).

Tahta tarafı değişti: **tahtalarda ajanı güncelleyin.** 0.31.0'a göre veritabanı değişmedi; 0.30.0'dan
yükseltmede 0.31.0'ın göçü uygulanır. Yeni ayar yoktur.

## Güncellenmeyen tahtada olursa

Fişi çekmeyin: panelden o tahtaya **Kilidi aç** deyin. Kilit kalkınca klavye dokunuşa yanıt verir; kapatıp yeniden kilitleyin.
