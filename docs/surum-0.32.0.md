# 0.32.0 — Mazeret süresi, görevli öğrencinin ayrı sayılması ve mevzuat denetimi

31 Aralık 2026. GitHub'da v0.32.0 olarak yayımlandı. Testlerle ve uydurma veriyle denendi; okulda denenmedi.

## Neden

Belgelerdeki mevzuat atıfları resmî metinle tek tek karşılaştırıldı. Programın üç davranışı hükümle tam uyuşmuyordu;
üçü de kullanıcı kararıyla değişti (`docs/tasarim.md` §17 soru 233–235).

## Ne değişti

- **Mazeret 31 gün geriye girilebilir** (eskiden 7). Özür belgesi, özür gününden sonra gelebilir (OKY md. 36/7). Şube
  defteri düzeltmesi ve panelden yoklama 7 günde kaldı. Kayıt listesi son 30 günde girilenleri de gösterir.
- **Görevli öğrenci icmalde ayrı sayılır.** Faaliyet izni devamsızlığa katılmaz (OKY md. 36/3). İcmalde görevli saat `F`
  ile yazılır, o gün görevli varsa "Görevli" sütunu çıkar; kopyalanan metinde "görevli: 1,2" yazar.
- **CSV'nin sonuna "Görevli Yok Sayısı" sütunu geldi.** Öbür sütunların yeri değişmedi. "Özürlü Yok Sayısı" artık görevliyi
  içermez. "Yok" toplamı değişmedi: özürlü ve görevli saatler toplamın içindedir.
- **"Raporlu" mazeret türü kalktı, "izinli" ile birleşti.** Tür sağlık bilgisine işaret ediyordu (KVKK md. 6/1). Raporlu
  öğrenci "İzinli" girilir.
- **Mevzuat denetimi:** dayanaklar `docs/tasarim.md` §18'de, metinler `docs/mevzuat/` altındadır; yanlış atıf testleri düşürür.

## Yükseltirken

- **Veritabanı değişir:** eski "raporlu" kayıtlar "izinli" olur. Bu geri alınamaz; öbür bilgiler aynı kalır.
- Yükseltmeden önce veritabanının kopyası kendiliğinden `C:\ProgramData\TahtaKontrol\goc-oncesi` klasörüne alınır. Bu kopya
  şifresizdir, eski türü taşır ve süreyle silinmez: yeni sürümün sorunsuz çalıştığını görünce elle silin.
- **Tahtadaki ajan değişmedi.** Panel tahtalarda "güncelleme var" der; 0.31.1 kurulu tahtada güncelleme isteğe bağlıdır.
- Yeni ayar yoktur.
