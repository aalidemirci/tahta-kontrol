"""Mevzuat atıfları `docs/mevzuat/` metinlerine karşı denetlenir (kural: CLAUDE.md "Mevzuat atfı").

Çekirdek denetçi olmayan maddeyi, fıkrayı, bendi yakalar; numarası var ama hükmü başka olan atfı göremez. Onu
`mevzuat_proje.DAYANAKLAR` tablosu tutar: depodaki her atfın hükmünden birebir bir söz yazılıdır.
"""

import re
import sys
from pathlib import Path

import pytest

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK / "scripts" / "mevzuat"))

import mevzuat_atif as denetci  # noqa: E402
import mevzuat_proje as proje  # noqa: E402


def _sade(metin: str) -> str:
    return re.sub(r"\s+", " ", metin)


def _hukum(dosya: str, atif: str) -> str:
    """Atfın gösterdiği en dar parça: bent, yoksa fıkra, yoksa madde."""
    no, fikra, bent = re.fullmatch(r"(\d+)(?:/(\d+))?(?:-(\w+))?", atif).groups()
    mevzuat = denetci.yukle(dosya)
    parca = mevzuat.fikralar(no)[int(fikra)] if fikra else mevzuat.maddeler[no]
    return _sade(denetci.bent_parcasi(parca, bent) if bent else parca)


@pytest.fixture()
def bulgular(tmp_path, monkeypatch):
    """Depo dışındaki örnek belgeyi denetler. Denetçi yolu depoya göre yazar; Windows'ta geçici klasör başka sürücüdeyse
    (GitHub: depo D:, geçici klasör C:) bu hesap ValueError verir, o yüzden kök geçici klasör yapılır."""
    monkeypatch.setattr(denetci, "PROJE", str(tmp_path))

    def denetle(metin: str) -> list[dict]:
        belge = tmp_path / "ornek.md"
        belge.write_text(metin, encoding="utf-8")
        return denetci.denetle(str(belge))["bulgu"]

    return denetle


@pytest.fixture(scope="module")
def belgeler():
    yollar = list(denetci._git_belgeleri(None))
    assert len(yollar) > 200, "taranan belge sayısı beklenenden az; UZANTI ya da ATLA bozulmuş olabilir"
    return yollar


def test_depoda_hatali_ya_da_adsiz_atif_yok(belgeler):
    sorunlu, sayi = [], 0
    for yol in belgeler:
        sonuc = denetci.denetle(yol)
        sayi += sonuc["sayi"]
        sorunlu += [f"{sonuc['yol']}: {b['duzey']} {b['atif']} — {b['ileti']}" for b in sonuc["bulgu"]]
    assert sorunlu == []
    assert sayi >= len(proje.DAYANAKLAR), "denetçi atıfları görmüyor"


def test_her_atif_dayanaklar_tablosunda_ve_tabloda_fazlalik_yok(belgeler):
    gorulen = {}
    for yol in belgeler:
        for a in denetci.atiflar(denetci.belge_metni(yol)):
            if a["kaynak"] and not a["kaynak"].startswith("#"):
                atif = a["madde"] + (f"/{a['fikra']}" if a["fikra"] else "") + (f"-{a['bent']}" if a["bent"] else "")
                gorulen.setdefault((a["kaynak"], atif), Path(yol).name)
    assert {k: y for k, y in gorulen.items() if k not in proje.DAYANAKLAR} == {}
    assert set(proje.DAYANAKLAR) - set(gorulen) == set()


@pytest.mark.parametrize(("dosya", "atif"), sorted(proje.DAYANAKLAR))
def test_dayanagin_alintisi_hukumde_birebir_gecer(dosya, atif):
    assert proje.DAYANAKLAR[(dosya, atif)] in _hukum(dosya, atif)


@pytest.mark.parametrize("metin", [
    "Yoklama, Ortaöğretim Kurumları Yönetmeliği md. 999 gereğidir.",
    "Yoklama OKY md. 86/99 gereğidir.",
    "Veri en az tutulur (KVKK md. 4/2-h).",
    "Sicil numarası Taşınır Mal Yönetmeliği md. 36/2-z biçimindedir.",
])
def test_bilerek_yanlis_atif_yakalanir(metin, bulgular):
    assert [b["duzey"] for b in bulgular(metin)] == ["HATA"]


def test_dogru_atif_gecer_adsiz_atif_bildirilir(bulgular):
    assert bulgular("Yoklamayı öğretmen alır (OKY md. 86/4-h).") == []
    assert [b["duzey"] for b in bulgular("Ayrıntı md. 36/7 hükmündedir.")] == ["ADSIZ"]


def test_mevzuat_metinlerinde_kurum_ici_not_yok():
    """Depo herkese açıktır; kanonik metinlerin '>' ile başlayan çalışma notları buraya kopyalanmaz."""
    metinler = sorted(Path(proje.MEVZUAT).glob("*.md"))
    assert {m.name for m in metinler} >= {dosya for dosya, _ in proje.DAYANAKLAR}
    assert [m.name for m in metinler if re.search(r"(?m)^\s*>", m.read_text(encoding="utf-8"))] == []
