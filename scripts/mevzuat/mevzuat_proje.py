"""MEVZUAT DENETÇİSİNİN PROJEYE ÖZEL AYARLARI (Tahta Kontrol).

Çekirdek (`mevzuat_atif.py`, `mevzuat_kutugu.py`, `mevzuat_esitle.py`, `mevzuat_adlari.json`) evrakmotoru deposundan
AYNEN kopyalanır, burada düzenlenmez. Projeye özel ne varsa bu dosyadadır. Kilit testi: `tests/test_mevzuat_atiflari.py`.
"""

import os

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MEVZUAT = os.path.join(KOK, "docs", "mevzuat")
UZANTI = (".py", ".html", ".js", ".mjs", ".css", ".md", ".json", ".yml", ".toml", ".sh", ".ps1", ".iss", ".txt",
          ".desktop", ".service", "/control", "/postinst", "/prerm")

KVKK = "6698-kvkk.md"
OKY = "ortaogretim-kurumlari-yonetmeligi.md"
ADY = "isyerlerinde-acil-durumlar-hakkinda-yonetmelik.md"
TMY = "tasinir-mal-yonetmeligi.md"

# Denetçinin kendisi ve bilerek yanlış atıf taşıyan testi taranmaz.
ATLA = {"scripts/mevzuat/", "tests/test_mevzuat_atiflari.py"}

TEBLIG = "kvkk-aydinlatma-yukumlulugu-tebligi.md"

# mevzuat_esitle.py bunların üstüne yazmaz; hüküm metni yine kanonikle karşılaştırılır.
YEREL = {
    OKY: "açık depo kopyası: kanonikteki '>' ile başlayan kurum içi notlar çıkarıldı, hüküm metni aynıdır",
}

# Depodaki HER atıf: (mevzuat, "madde/fıkra-bent") → hükmün, atfın dayandığı sözünün birebir alıntısı.
# Numarası doğru ama sözü başka olan atfı denetçi göremez; bu tabloyu test eder. Yeni atıf yazınca hükmü OKUYUP ekleyin.
DAYANAKLAR = {
    (KVKK, "3/1-d"): "Kimliği belirli veya belirlenebilir gerçek kişiye ilişkin her türlü bilgiyi",
    (KVKK, "4/2-ç"): "İşlendikleri amaçla bağlantılı, sınırlı ve ölçülü olma",
    (KVKK, "4/2-d"): "işlendikleri amaç için gerekli olan süre kadar muhafaza edilme",
    (KVKK, "6/1"): "sağlığı",
    (KVKK, "6/4"): "Kurul tarafından belirlenen yeterli önlemlerin alınması şarttır",
    (KVKK, "7/1"): "resen veya ilgili kişinin talebi üzerine",
    (KVKK, "10/1"): "Kişisel verilerin elde edilmesi sırasında",
    (KVKK, "11/1-d"): "düzeltilmesini isteme",
    (KVKK, "11/1-e"): "silinmesini veya yok edilmesini isteme",
    (KVKK, "12/1"): "gerekli her türlü teknik ve idari tedbirleri almak zorundadır",
    (TEBLIG, "5/1-a"): "kişisel veri işlendiği her durumda aydınlatma yükümlülüğü yerine getirilmelidir",
    (TEBLIG, "5/1-d"): "ilgili kişinin talebine bağlı değildir",
    (OKY, "32"): "sınıf başkanı ve başkan yardımcısı seçer",
    (OKY, "35/1"): "her beş defa geç kalma yarım gün devamsızlıktan sayılır",
    (OKY, "36/2-a"): "ders öğretmeni tarafından yoklama fişine",
    (OKY, "36/2-b"): "devamsızlığı bir gün, diğer devamsızlıklar ise yarım gün sayılır",
    (OKY, "36/3"): "bu süre devamsızlık süresine dâhil edilmez",
    (OKY, "36/7"): "özür gününü takip eden en geç 5 iş günü içinde",
    (OKY, "86/4-h"): "Ders başlangıcında öğrenci yoklamasını yapar",
    (ADY, "10/1"): "uyarı verme",
    (ADY, "12/1-f"): "bulunması halinde uyarı sistemlerinin de yer aldığı",
    (TMY, "36/2"): "Sicil numarası üç grup rakamdan oluşur",
    (TMY, "36/3"): "sicil numarasının yerine geçer",
}
