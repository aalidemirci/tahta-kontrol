# 0.28.0 — Görevli/izinli öğrenciler yüzer düğmeden

15 Aralık 2026. GitHub'da v0.28.0 olarak yayımlandı (dosyalar indir.okulapp.org'da). Gerçek bir ETAP tahtasında denenmedi.

## Neden

Kullanıcı 0.27.0'ı okulda bir tahtada denedi: "sorunsuz çalıştı. yalnız kaybolan bir duyuru verimli olmayabilir. bunu
öğretmenin yüzer düğmeden seçip kontrol edebileceği bir yapıya kavuşturabilir miyiz?" Kararları:

- liste yüzer düğmeden **bütün ders boyunca** açılabilsin;
- ders başındaki bildirim **kapatılana kadar kalsın**.

## Ne değişti

- **Sunucu:** `faaliyet_ders` yeteneğini bildiren tahtaya `ayar.faaliyet` ders bitene kadar gider; öğede `bildir`
  (dersin ilk 10 dakikası mı) vardır. `kalan_sn` dersin sonuna kadardır (en çok 7200 sn). Eski ajana değişiklik yok.
- **Tahta, bildirim:** 2 dakikalık süre kalktı; Kapat'a basılana ya da ders bitene kadar durur. Kendiliğinden yalnız
  ders başında (`bildir`) ve o ders saatleri için bir kez açılır.
- **Tahta, yüzer düğme:** liste doluyken menünün başında "Görevli/izinli (N)"; dokununca bildirim yeniden açılır.
  Menüye yalnız sayı girer, ad girmez. Ayrı bir düğme ayarı yoktur.

## Gizlilik

Kural 44 değişmedi: yalnız iki etiket, yalnız tahtanın şubelerinin o anki dersi, yalnız servis belleği. Ad artık
dersin ilk 10 dakikası yerine dersin sonuna kadar tahtanın belleğinde durur (kullanıcının kararı); teneffüste ve ders
bitince silinir. Sunucuya ulaşılamayan tahtada yine ekrana gitmez.

## Uyumluluk

Ajan değişti (yetenek `faaliyet_ders`); göç yok. 0.27.0 ajanı eski davranışla (ilk 10 dakika, 2 dk bildirim) çalışmayı
sürdürür.

## Denendi / denenmedi

- Birim ve uç testleri (`tests/test_faaliyet.py`), bütün test takımı, ruff.
- Bildirim penceresi ve menü öğesi Xvfb'de ölçülmedi, gerçek ETAP'ta denenmedi (saha denemesi §4.7, G1–G6).
- Varsayımlar: tasarım §17 soru 199–202.
