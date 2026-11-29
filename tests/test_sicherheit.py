"""Tests für CSRF-Schutz, Benutzernamen und den festen Datenordner."""
import pytest
from urllib.parse import urlparse

from zugferd2pain import datenordner, konfiguration as kfg, web
from zugferd2pain.tresor import Tresor, TresorFehler, name_pruefen


def test_post_ohne_csrf_token_abgewiesen(client):
    antwort = client.post("/benutzer", data={"aktion": "anlegen", "name": "petra", "passwort": "x" * 12}, ohne_csrf=True)
    assert antwort.status_code == 403
    antwort = client.post("/benutzer", data={"aktion": "anlegen", "name": "petra", "passwort": "x" * 12, web.CSRF_FELD: "falsch"},
                          ohne_csrf=True)
    assert antwort.status_code == 403
    assert [b["name"] for b in client.tresor.benutzer()] == ["anna"]


def test_post_von_anderem_port_abgewiesen(client):
    daten = {"aktion": "anlegen", "name": "petra", "passwort": "x" * 12}
    for herkunft in ("http://localhost:3000", "http://127.0.0.1:3000", "null", "https://localhost"):
        assert client.post("/benutzer", data=dict(daten), headers={"Origin": herkunft}).status_code == 403, herkunft
    assert client.post("/benutzer", data=dict(daten), headers={"Referer": "http://localhost:3000/x"}).status_code == 403
    # Gleiche Herkunft (Host und Port wie die Anfrage) ist erlaubt
    antwort = client.post("/benutzer", data=dict(daten), headers={"Origin": "http://localhost"})
    assert antwort.status_code == 200 and "petra" in [b["name"] for b in client.tresor.benutzer()]


def test_formulare_enthalten_csrf_token(client):
    seite = client.get("/benutzer").get_data(as_text=True)
    with client.session_transaction() as s:
        token = s["csrf"]
    assert seite.count('<form method="post"') == seite.count(f'name="{web.CSRF_FELD}" value="{token}"')


def test_anmeldung_erneuert_csrf_token(client):
    with client.session_transaction() as s:
        vorher = s["csrf"]
    client.post("/abmelden")
    client.post("/anmelden", data={"name": "anna", "passwort": "geheim-genug-1"})
    with client.session_transaction() as s:
        assert s["csrf"] != vorher


@pytest.mark.parametrize("name", ["x');alert(1);('", "<b>", 'a"b', "  ", "a" * 41, "a  b", "tab\tname"])
def test_unzulaessige_benutzernamen(name):
    with pytest.raises(TresorFehler):
        name_pruefen(name)


@pytest.mark.parametrize("name", ["anna", "Jürgen Müller", "f.schulte@firma.de", "admin-2", "max_m"])
def test_zulaessige_benutzernamen(name):
    assert name_pruefen(f" {name} ") == name


def test_loeschdialog_ohne_namen_im_javascript(client):
    client.tresor.benutzer_anlegen("Jürgen Müller", "y" * 12)
    seite = client.get("/benutzer").get_data(as_text=True)
    assert "confirm('Benutzer Jürgen" not in seite
    assert 'data-name="Jürgen Müller"' in seite and "this.dataset.name" in seite


def test_standardpfade_im_datenordner(tmp_path):
    assert datenordner.ordner() == tmp_path / "daten"
    assert Tresor().pfad == tmp_path / "daten" / "rechnungsbote.tresor"
    k = kfg.laden()
    kfg.speichern(k)  # legt den Ordner an
    assert (tmp_path / "daten" / "konfiguration.json").is_file()


def test_umzug_alter_dateien(tmp_path):
    """Bis Version 0.5: Dateien im Programmordner, alter Dateiname."""
    alt = tmp_path / "programm"
    alt.mkdir()
    (alt / "zugferd2pain.tresor").write_bytes(b"TRESOR")
    (alt / "zugferd2pain.tresor.bak").write_bytes(b"BAK")
    (alt / "konfiguration.json").write_text('{"auftraggeber": {"name": "Anna"}}', encoding="utf-8")
    meldungen = datenordner.umziehen([alt])
    neu = tmp_path / "daten"
    assert len(meldungen) == 3
    assert (neu / "rechnungsbote.tresor").read_bytes() == b"TRESOR"
    assert (neu / "rechnungsbote.tresor.bak").read_bytes() == b"BAK"
    assert kfg.laden().auftraggeber.name == "Anna"
    # Alte Dateien sind nur umbenannt, nicht gelöscht
    assert (alt / "zugferd2pain.tresor.umgezogen").read_bytes() == b"TRESOR"
    assert not (alt / "zugferd2pain.tresor").exists()
    assert not list(neu.glob("*.kopie"))
    # Zweiter Lauf: nichts mehr zu tun
    assert datenordner.umziehen([alt]) == []


def test_umzug_aus_altem_datenordner(tmp_path):
    """Version 0.6: Dateien in %LOCALAPPDATA%\\zugferd2pain; wird beim Start ohne Angabe gefunden."""
    alt = tmp_path / "appdata" / "zugferd2pain"
    alt.mkdir(parents=True)
    (alt / "zugferd2pain.tresor").write_bytes(b"T06")
    (alt / "konfiguration.json").write_text("{}", encoding="utf-8")
    meldungen = datenordner.umziehen()
    assert len(meldungen) == 2
    assert (tmp_path / "daten" / "rechnungsbote.tresor").read_bytes() == b"T06"
    assert (alt / "zugferd2pain.tresor.umgezogen").exists() and (alt / "konfiguration.json.umgezogen").exists()
    assert Tresor().existiert()


def test_umzug_ueberschreibt_nichts(tmp_path):
    alt = tmp_path / "programm"
    alt.mkdir()
    neu = tmp_path / "daten"
    neu.mkdir()
    (neu / "rechnungsbote.tresor").write_bytes(b"NEU")
    (alt / "zugferd2pain.tresor").write_bytes(b"ALT")
    (alt / "zugferd2pain.tresor.bak").write_bytes(b"ALT-BAK")
    meldungen = datenordner.umziehen([alt])
    assert len(meldungen) == 1 and "nicht übernommen" in meldungen[0]
    assert (neu / "rechnungsbote.tresor").read_bytes() == b"NEU"
    assert (alt / "zugferd2pain.tresor").read_bytes() == b"ALT"  # bleibt, wo es war
    assert not (neu / "rechnungsbote.tresor.bak").exists()       # .bak gehört zum alten Tresor


@pytest.mark.parametrize("variable", ["RECHNUNGSBOTE_TRESOR", "ZUGFERD2PAIN_TRESOR"])
def test_umzug_respektiert_eigene_pfade(tmp_path, monkeypatch, variable):
    alt = tmp_path / "programm"
    alt.mkdir()
    (alt / "zugferd2pain.tresor").write_bytes(b"T")
    monkeypatch.setenv(variable, str(alt / "zugferd2pain.tresor"))
    assert datenordner.umziehen([alt]) == []
    assert (alt / "zugferd2pain.tresor").exists()
    assert Tresor().pfad == alt / "zugferd2pain.tresor"


def test_cli_datenordner(tmp_path, monkeypatch):
    from pathlib import Path
    from zugferd2pain.__main__ import main
    rechnung = Path(__file__).parent / "daten" / "rechnung_cii.xml"
    ziel = tmp_path / "anderswo"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RECHNUNGSBOTE_DATEN", "")  # wird von --datenordner gesetzt und nach dem Test zurückgesetzt
    (tmp_path / "konfiguration.json").write_text('{"auftraggeber": {"name": "Anna"}}', encoding="utf-8")
    main(["umwandeln", "--datenordner", str(ziel), "--ohne-historie", "-o", str(tmp_path / "x.xml"), str(rechnung)])
    assert (ziel / "konfiguration.json").is_file()
    assert (tmp_path / "konfiguration.json.umgezogen").is_file()


def test_cli_version_und_hilfe(capsys):
    from zugferd2pain.__main__ import main
    with pytest.raises(SystemExit):
        main(["--version"])
    assert "Rechnungsbote" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "rbote" in capsys.readouterr().out


def test_startseite_hat_ablagebereich(client):
    seite = client.get("/").get_data(as_text=True)
    assert 'class="ablage"' in seite and 'id="dateien"' in seite and "addEventListener('drop'" in seite


@pytest.mark.parametrize("ziel", ["https://boese.example", "//boese.example", "/\\boese.example",
                                  "\\\\boese.example", "/\t/boese.example", "/\n/boese.example",
                                  "javascript:alert(1)", "historie", "", None])
def test_kein_offener_redirect_nach_anmeldung(ziel):
    with web.app.test_request_context():
        ergebnis = web._sicheres_ziel(ziel)
        teile = urlparse(ergebnis)
        assert ergebnis.startswith("/") and not ergebnis.startswith("//")
        assert not teile.netloc and not teile.scheme


@pytest.mark.parametrize("ziel", ["/historie", "/einstellungen?reiter=konten", "/pruefen?"])
def test_eigene_seiten_als_ziel_nach_anmeldung(ziel):
    with web.app.test_request_context():
        assert web._sicheres_ziel(ziel) == ziel.rstrip("?")
