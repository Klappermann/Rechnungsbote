import pytest
from flask.testing import FlaskClient

from zugferd2pain import tresor as tr
from zugferd2pain import web


class CsrfClient(FlaskClient):
    """Test-Client, der wie ein Browser das CSRF-Token des Formulars mitsendet."""

    def open(self, *args, **kwargs):
        if kwargs.get("method", "GET").upper() == "POST" and kwargs.pop("ohne_csrf", False) is False:
            with self.session_transaction() as s:
                token = s.setdefault("csrf", "test-token")
            daten = kwargs.setdefault("data", {})
            if isinstance(daten, dict):
                daten.setdefault(web.CSRF_FELD, token)
        else:
            kwargs.pop("ohne_csrf", None)
        return super().open(*args, **kwargs)


web.app.test_client_class = CsrfClient


@pytest.fixture(autouse=True)
def eigener_datenordner(tmp_path, monkeypatch):
    """Tests schreiben nie in den echten Datenordner."""
    for praefix in ("RECHNUNGSBOTE", "ZUGFERD2PAIN"):
        for name in ("DATEN", "TRESOR", "KONFIG"):
            monkeypatch.delenv(f"{praefix}_{name}", raising=False)
    monkeypatch.setenv("RECHNUNGSBOTE_DATEN", str(tmp_path / "daten"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "appdata"))  # alter Datenordner zugferd2pain
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    # Nie echte Dateien aus Arbeits- oder Programmordner umziehen, nur aus dem Testordner
    from zugferd2pain import datenordner
    echte_orte = datenordner.alte_orte
    monkeypatch.setattr(datenordner, "alte_orte",
                        lambda: [o for o in echte_orte() if o.is_relative_to(tmp_path.resolve())])


@pytest.fixture(autouse=True)
def schnelles_scrypt(monkeypatch):
    monkeypatch.setattr(tr, "KDF", {"n": 2**10, "r": 8, "p": 1})


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Web-Client mit eingerichtetem Tresor, angemeldet als Administrator 'anna'."""
    t = tr.Tresor(tmp_path / "test.tresor")
    monkeypatch.setattr(web, "TRESOR", t)
    monkeypatch.setattr(web, "SITZUNGEN", {})
    monkeypatch.setattr(web, "_LETZTE_BEREINIGUNG", {})
    c = web.app.test_client()
    antwort = c.post("/einrichten", data={"name": "anna", "passwort": "geheim-genug-1", "passwort2": "geheim-genug-1"})
    assert antwort.status_code == 200 and "Wiederherstellungsschlüssel" in antwort.get_data(as_text=True)
    c.tresor = t
    return c
