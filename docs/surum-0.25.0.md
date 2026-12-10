# 0.25.0 — Kilit ekranında duran duyuru ve biçimli metin

10 Aralık 2026. Yerel geliştirme; GitHub'da yayımlanmadı. Okuldaki kurulu sunucu ve tahtalar değiştirilmedi. Gerçek
bir ETAP tahtasında denenmedi; kilit ekranının yeni düzeni bu sürüm yazılırken ölçülmedi (Docker kapalıydı), ölçüm
GitHub'daki otomatik denetime (`kilit-duran-*` senaryoları) bırakıldı.

## Neden

Kullanıcı 04.12.2026'da konuşulan "duyuru içeriğinin zenginleştirilmesi"nden iki parçayı istedi (10.12.2026, "Duran
duyuru + biçim"): duyuru kilitli tahtada da görünsün ve metin biçimlenebilsin. Kullanıcının dört kararı:

| Soru | Karar |
|---|---|
| Kilit ekranında nerede? | Büyük duyuru alanı: sağda; ders listesi gizlenir, saat ve ŞİMDİ/SIRADAKİ özeti solda kalır |
| Kilidi açık tahtada? | Başlangıçta bir kez tam ekran, sonra yalnız kilit ekranında |
| Biçim | Kalın ve italik, madde listesi, ara başlık, vurgu rengi (okulun vurgu rengi; serbest renk yok) |
| Kaç duyuru? | En çok 3, en yenisi önde, Önceki/Sonraki düğmeli; kendiliğinden dönmez |

## Ne değişti

### Panel (yalnız Duyurular › Yeni duyuru ve plan sayfası)

- "1. Ne yazılsın?" bölümüne **biçim düğmeleri** (Kalın, İtalik, Vurgu, Ara başlık, Madde; yalnız JS ile görünür) ve
  her zaman görünen kısa yazım notu eklendi: `**kalın**`, `*italik*`, `==vurgu==`, satır başında `## ` ve `- `.
- **"Nerede görünsün?"**: Tam ekran (eskisi gibi) · Kilit ekranında kalsın. İkincisinde "Kilit ekranında kalma süresi"
  (1 saat – 30 gün; saat ya da gün), metin en çok 600, başlık en çok 80 karakter. Eski "Ekranda kalma süresi"nin adı
  "Tam ekranda kalma süresi" oldu.
- "Tahtada böyle görünür" önizlemesi biçimi gösterir. Biçim sunucuda çözülür (`POST /api/duyuru-bicim`; metin
  hiçbir yere yazılmaz), panel yalnız çizer.
- Duyurular listesinde kilit ekranında kalan yayın "kilit ekranında · bitiş …" notunu taşır.
- Durdurma, yeniden gönderme, planlar (bir kez, tekrarlı) duran duyuruda da çalışır. Kaçırma kuralı duran duyuruda
  kalış süresidir.

### Sunucu

- Göç (`GOCLER`'e tek öğe): `duyuru` ve `duyuru_plani`'na `kip` ('tam' | 'duran'), `kalis_sn`, `bicim`; yeni tablo
  `duyuru_tahta` (duran yayının yayımlandığı andaki hedef tahtaları). Eski kayıtlar tam ekran, düz metin kalır.
- `/ajan/bekle` yanıtında `ayar.duran_duyurular` (durum; yalnız `duran_duyuru` yeteneğini bildiren ajana): en çok 3,
  en yenisi önde, `{id, baslik, metin, kalan_sn}`.
- Duran yayının tam ekran komutu yalnız tam ekran süresi kadar geçerlidir ve `duran: true` taşır. `duyuru_bicim`
  bildirmeyen ajana işaretleri atılmış düz metin gider. Sınav şube duyurusu ve acil yayın biçimsizdir.

### Tahta (ajan değişti)

- Yeni yetenekler `duyuru_bicim`, `duran_duyuru`; yeni dosyalar `tahta_ajan/bicim.py` (tek çözücü; sunucu da kullanır)
  ve `tahta_ajan/duran_duyuru.py` (gelen listenin süzgeci).
- Duran duyuru listesi yalnız servis belleğindedir (`durum.json`, günlük, tanılama yok); her öğe kendi süresiyle,
  sunucuya ulaşılamasa da kalkar.
- Kilitliyken gelen duran duyuru tam ekran açılmaz ("Tahta kilitli; duyuru kilit ekranında duruyor.").
- Kilit sayfası duyuru varken üç sütundur: sol sütun aynı · tuş takımı · sabit ölçülü duyuru sütunu (1920x1080'de
  440x720; başlık en çok iki satır, metin üç yazı boyundan biri, fazlası "…"). Ders listesi o sürede gizlidir.
- Biçimli tam ekran duyuru Pango işaretlemesiyle çizilir (bütün metin kaçırılır), sütunlara bölünmez.

Sürüm yükseldi: tahtalar "güncelleme var" görür. Güncellenmeyen tahta duran duyuruyu yalnız bir kez tam ekran ve düz
metin olarak gösterir.

## Bilerek yapılmayanlar

- Resim, video, bağlantı, serbest renk ve yazı tipi seçimi (04.12.2026 konuşmasının öbür parçaları) yok.
- Görsel (WYSIWYG) düzenleyici yok; işaretli düz metin + düğmeler.
- Duyurular kendiliğinden dönmez (kullanıcı kararı).
- Acil yayın ve sınav ekranı değişmedi.

## Varsayılanlar

Ayrıntıdaki kararlar varsayıldı: tasarım §17 soru 177–184 (kalış süresi sınırları ve varsayılanı, metin sınırı, hedefin
yayımlanma anında sabitlenmesi, kilitliyken hiç tam ekran gösterilmemesi, 60 sn sonra en yeniye dönüş, kaldırılan
tahtada süresi dolana kadar kalması).

## Denendi / denenmedi

- Birim ve uç testleri (`tests/test_duran_duyuru.py`, form ve kilit programı testleri güncellendi); bütün takım geçti.
- Kilit ekranının yeni düzeni ölçülmedi: `scripts/ekran_olcum.py`'ye `kilit-duran`, `kilit-duran-tek`,
  `kilit-duran-tam`, `kilit-duran-kodsuz`, `kilit-duran-cevrimdisi` ve `duyuru-bicimli` eklendi; CI'ın `ekran` işi
  dört çözünürlükte ölçer.
- Deneme sunucusunda tarayıcıyla (uydurma veri): biçim düğmeleri (kalın, vurgu, madde), önizlemenin sunucudan
  çizilmesi ve "Kilit ekranında kalsın" seçilince kalış alanının açılması denendi; gönderim tarayıcıdan denenmedi
  (uç testleri var).
- Gerçek ETAP'ta ve okul ağında denenmedi. Saha adımları:
  `docs/saha-denemesi.md` §4.3 (R1–R9).
