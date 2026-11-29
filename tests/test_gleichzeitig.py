"""Mehrere Browserfenster am selben laufenden Programm (z. B. Firefox als Benutzer, Edge als Admin).

Alle Fenster teilen sich im Programm einen Tresor; Änderungen landen nacheinander in derselben
Datenbank. Geschützt werden muss nur, was ein Fenster vorher angezeigt hat und später speichert.
"""
import re
from pathlib import Path

from zugferd2pain import konfiguration as kfg
from zugferd2pain import web

RECHNUNG = (Path(__file__).parent / "daten" / "rechnung_cii.xml").read_bytes()


def _einrichten():
    kfg.speichern(kfg.Konfiguration(kfg.Auftraggeber(name="Kunde GmbH", iban="DE02120300000000202051", ort="Münster")))


def _hochladen(client) -> str:
    from io import BytesIO
    antwort = client.post("/hochladen", data={"dateien": (BytesIO(RECHNUNG), "r.xml")}, content_type="multipart/form-data")
    assert antwort.status_code == 302
    return antwort.headers["Location"].rsplit("/", 1)[-1]


def _formular(client, token) -> dict:
    """Werte so, wie der Browser das Prüfformular mit der ersten Rechnung absendet."""
    seite = client.get(f"/pruefen/{token}").get_data(as_text=True)
    betrag = re.search(r'name="betrag_0"[^>]*value="([^"]*)"', seite).group(1)
    vz = re.search(r'name="vz_0"[^>]*value="([^"]*)"', seite).group(1)
    return {"auswahl": "0", "betrag_0": betrag, "vz_0": vz}


def _zweites_fenster(client):
    """Zweiter Browser, angemeldet als normaler Benutzer."""
    client.tresor.benutzer_anlegen("Petra", "petras-passwort")
    petra = web.app.test_client()
    assert petra.post("/anmelden", data={"name": "Petra", "passwort": "petras-passwort"}).status_code == 302
    return petra


def test_gleiche_rechnung_in_zwei_fenstern_nur_einmal_ohne_warnung(client):
    _einrichten()
    petra = _zweites_fenster(client)
    t_anna, t_petra = _hochladen(client), _hochladen(petra)
    daten_anna, daten_petra = _formular(client, t_anna), _formular(petra, t_petra)

    assert client.post(f"/erzeugen/{t_anna}", data=daten_anna).status_code == 200  # Datei für Anna

    antwort = petra.post(f"/erzeugen/{t_petra}", data=daten_petra)
    assert antwort.status_code == 302 and "Keine Datei erzeugt" in antwort.headers["Location"].replace("+", " ").replace("%20", " ")
    seite = petra.get(antwort.headers["Location"]).get_data(as_text=True)
    assert "wurde inzwischen" in seite and "Mögliche Doppelzahlung" in seite
    assert not re.search(r'name="auswahl" value="0"[^>]*checked', seite)  # nicht mehr vorausgewählt

    # Wer die Rechnung trotzdem bewusst auswählt, bekommt die Datei
    assert petra.post(f"/erzeugen/{t_petra}", data=daten_petra).status_code == 200


def test_doppelklick_im_selben_fenster(client):
    _einrichten()
    token = _hochladen(client)
    daten = _formular(client, token)
    assert client.post(f"/erzeugen/{token}", data=daten).status_code == 200
    assert client.post(f"/erzeugen/{token}", data=daten).status_code == 302  # zweite Datei erst nach Bestätigung


def test_einstellungen_aus_zwei_fenstern_nicht_ueberschreiben(client):
    _einrichten()
    stand = re.search(r'name="stand" value="([^"]+)"', client.get("/einstellungen").get_data(as_text=True)).group(1)
    felder = {"name": "Kunde GmbH", "iban": "DE02120300000000202051", "ort": "Münster", "land": "DE"}
    assert "Gespeichert." in client.post("/einstellungen", data={**felder, "stand": stand, "bic": "GENODEF1S02"}).get_data(as_text=True)

    # Das zweite Fenster hat die Seite vor dem Speichern geöffnet und schickt den alten Stand
    seite = client.post("/einstellungen", data={**felder, "stand": stand, "name": "Alt GmbH"}).get_data(as_text=True)
    assert "Nicht gespeichert" in seite and "GENODEF1S02" in seite
    assert kfg.laden().auftraggeber.name == "Kunde GmbH" and kfg.laden().auftraggeber.bic == "GENODEF1S02"

