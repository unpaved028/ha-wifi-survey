import pytest

from wifi_survey import i18n


@pytest.fixture(autouse=True)
def german_by_default(monkeypatch):
    """Die Tests prüfen die deutschen Texte im Code; ohne Angabe gilt hier Deutsch statt Englisch.
    Englisch prüft tests/test_i18n.py ausdrücklich."""
    monkeypatch.setattr(i18n, "DEFAULT", "de")
