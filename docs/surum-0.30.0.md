# 0.30.0 — Videoyu öğretmen başlatır ve yönetir

26 Aralık 2026. GitHub'da yayımlandı. 27 Aralık 2026'da bir ETAP tahtasında denendi: video düğmeleri ve yüzer düğmedeki liste sorunsuz.

## Neden

0.29.0 aynı gün bir ETAP tahtasında denendi: video ve görsel sorunsuz çalıştı. Ancak video kendiliğinden başlıyordu;
durdurma, başa alma ve ses düğmeleri yoktu. Öğretmenin videoyu yüzer düğmeden görüp istediğinde başlatması istendi.

## Ne değişti

- **Video ekranında düğmeler:** Duraklat/Oynat, Başa al, Ses −, Ses +, Sesi kapat/aç, Kapat ve sürüklenebilir süre çubuğu.
  Kendiliğinden başlayan videoda da vardır. Duraklatılıp 15 dakika unutulan video ekrandan kalkar.
- **"Öğretmen başlatsın (video)":** duyuru formunda "Nerede görünsün?" altında yeni seçenek. Video tahtaya iner ve 1 saat –
  30 gün boyunca yüzer düğmenin menüsünde "Videolar (N)" altında durur; istenildiği kadar izletilir. Yeni video inince
  köşede "Yeni video — Şimdi oynat / Sonra" bildirimi bir kez çıkar.
- Forma video eklenince bu seçenek kendiliğinden işaretlenir. Eski davranış için "Tam ekran" seçilir.
- Panelden durdurulan video menüden düşer, o an oynuyorsa kapanır. Kilitli tahtada video yine oynamaz.
- **Düzeltme (mpv):** ekran kartı hızlandırması olmayan bilgisayarda mpv sesi çalıyor, görüntüyü pencereye çizmiyordu.

## Bilinen sınırlar

- "Öğretmen başlatsın" için tahtadaki ajan da 0.30.0 olmalıdır; eski ajanlı tahta sayısı gönderirken söylenir.
- Yüzer düğme kapalıysa bu seçenek kabul edilmez. Bir tahtanın menüsünde en çok 6 video durur (en yeniler).
- Panel videonun tahtaya eklendiğini gösterir; kaç kez izletildiğini göstermez (tahta bildirmez).
- VLC, ses düzeyini tahtadaki kullanıcı için hatırlar: kısılan ses sonraki VLC videosunda da kısık başlar. "Sesi kapat"
  hatırlanmaz.
- VLC'nin denetim modülü kurulu değilse video oynar, düğmeler (Kapat dışında) soluk kalır.

## Yükseltme

Ajan değişti (yetenek `video_liste`); tahtalar panelden güncellenir. Veritabanı göçü yoktur.
