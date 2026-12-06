"""Test takımı hızı için hafifletilen değerlerin programdaki asıl değerleri (tests/conftest.py::hizli_test).

Test takımı scrypt'i n=2**8, SQLite'ı synchronous=OFF ile çalıştırır. Bu dosya programın kendisinin yine güçlü
değerlerle çalıştığını denetler: hafifletme yalnız testlerdedir.
"""

from __future__ import annotations

import pytest


@pytest.mark.gercek_scrypt
def test_parola_ozeti_programda_tam_guclu():
    from tahta_sunucu import guvenlik

    assert (guvenlik._N, guvenlik._R, guvenlik._P) == (2**14, 8, 1)
    ozet = guvenlik.parola_ozetle("deneme-parola")
    assert ozet.startswith("scrypt$") and guvenlik.parola_dogrula("deneme-parola", ozet)
    assert not guvenlik.parola_dogrula("yanlis", ozet)


def test_test_takiminda_hafifletme_etkin():
    from tahta_sunucu import guvenlik, vt

    assert guvenlik._N == 2**8 and vt.SENKRON == "OFF"


def test_veritabani_programda_her_islemi_diske_yazar():
    """Hafifletme monkeypatch'tir; modülün kendi değeri FULL kalır (kaynakta denetlenir)."""
    from pathlib import Path

    from tahta_sunucu import vt

    kaynak = Path(vt.__file__).read_text(encoding="utf-8")
    assert 'SENKRON = "FULL"' in kaynak and "PRAGMA synchronous = {SENKRON}" in kaynak
