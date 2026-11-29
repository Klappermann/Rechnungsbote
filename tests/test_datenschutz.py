"""Tests für Verschlüsselung, Anmeldung, Suche, Löschen und Löschfristen (DSGVO)."""
import datetime as dt
import json

import pytest

from zugferd2pain import web
from zugferd2pain.anzeige import betrag_de, betrag_lesen, datum_de, zeit_de
from zugferd2pain.historie import Historie
from zugferd2pain.tresor import Tresor, TresorFehler

PW = "geheim-genug-1"


def _eintraege(h: Historie, jetzt: dt.datetime, lieferant="DE123", name="Muster GmbH", iban="DE89370400440532013000",
               nr="RE-1", msg="Z2P-1"):
    with h._verbindung() as db:
        db.execute("INSERT INTO zahlung (erzeugt_am, msg_id, ausfuehrung, lieferant, name, rechnungsnummer, iban, betrag) "
                   "VALUES (?,?,?,?,?,?,?,?)", (jetzt.isoformat(), msg, jetzt.date().isoformat(), lieferant, name, nr, iban, "1234.50"))
        db.execute("INSERT OR REPLACE INTO lieferant_iban VALUES (?,?,?,?,?)", (lieferant, name, iban, jetzt.isoformat(), jetzt.isoformat()))


def test_deutsche_formate():
    assert betrag_de("1234.5") == "1.234,50" and betrag_de("12345678.90") == "12.345.678,90" and betrag_de(None) == ""
    assert str(betrag_lesen("1.234,56")) == "1234.56" and str(betrag_lesen("1234.56")) == "1234.56"
    assert str(betrag_lesen("99,9")) == "99.9"
    assert datum_de("2026-11-25") == "25.11.2026" and datum_de("2026-11-25T16:22:07") == "25.11.2026"
    assert zeit_de("2026-11-25T16:22:07") == "25.11.2026 16:22" and datum_de(None) == ""


def test_tresor_verschluesselt_und_wieder_lesbar(tmp_path):
    pfad = tmp_path / "t.tresor"
    t = Tresor(pfad)
    wkey = t.einrichten("Anna", PW)
    h = Historie(t)
    _eintraege(h, dt.datetime(2026, 11, 1, 10, 0))
    roh = pfad.read_bytes()
    assert b"Muster" not in roh and b"DE8937" not in roh and b"RE-1" not in roh
    assert not (tmp_path / "t.sqlite").exists()

    t2 = Tresor(pfad)
    with pytest.raises(TresorFehler):
        t2.anmelden("Anna", "falsches-passwort")
    with pytest.raises(TresorFehler):
        t2.anmelden("Unbekannt", PW)
    assert not t2.offen
    assert t2.anmelden("anna", PW) == {"name": "Anna", "admin": True}  # Name ohne Groß-/Kleinschreibung
    assert Historie(t2).lieferanten()[0]["name"] == "Muster GmbH"

    # Wiederherstellung mit Schlüssel (Bindestriche/Kleinschreibung egal)
    t3 = Tresor(pfad)
    with pytest.raises(TresorFehler):
        t3.wiederherstellen("Anna", "AAAA-BBBB", "neues-passwort-1")
    t3.wiederherstellen("Anna", wkey.lower().replace("-", " "), "neues-passwort-1")
    assert Tresor(pfad).anmelden("Anna", "neues-passwort-1")["admin"]
    with pytest.raises(TresorFehler):
        Tresor(pfad).anmelden("Anna", PW)


def test_admin_recht_nicht_manipulierbar(tmp_path):
    pfad = tmp_path / "t.tresor"
    t = Tresor(pfad)
    t.einrichten("Anna", PW)
    t.benutzer_anlegen("Petra", "petras-passwort", admin=False)
    with pytest.raises(TresorFehler):
        t.benutzer_anlegen("petra", "noch-ein-passwort")
    with pytest.raises(TresorFehler):
        t.benutzer_anlegen("Kurz", "kurz")
    daten = json.loads(pfad.read_text())
    next(b for b in daten["benutzer"] if b["name"] == "Petra")["admin"] = True
    pfad.write_text(json.dumps(daten))
    with pytest.raises(TresorFehler):
        Tresor(pfad).anmelden("Petra", "petras-passwort")


def test_letzter_admin_bleibt(tmp_path):
    t = Tresor(tmp_path / "t.tresor")
    t.einrichten("Anna", PW)
    with pytest.raises(TresorFehler):
        t.benutzer_loeschen("Anna")


def test_aufraeumen_nach_fristen(tmp_path):
    t = Tresor(tmp_path / "t.tresor")
    t.einrichten("Anna", PW)
    h = Historie(t)
    jetzt = dt.datetime(2026, 11, 27, 12, 0)
    _eintraege(h, dt.datetime(2022, 1, 1), lieferant="ALT", name="Alt GmbH", nr="A1", msg="Z2P-ALT")
    _eintraege(h, dt.datetime(2026, 6, 1), lieferant="NEU", name="Neu GmbH", nr="N1", msg="Z2P-NEU")
    # Lieferant NEU hat eine alte und eine neue Bankverbindung: bleibt komplett erhalten
    with h._verbindung() as db:
        db.execute("INSERT INTO lieferant_iban VALUES ('NEU','Neu GmbH','DE02120300000000202051','2020-01-01T00:00:00','2020-01-01T00:00:00')")
    assert h.aufraeumen(0, 0, jetzt) == (0, 0)
    assert h.aufraeumen(3, 3, jetzt) == (1, 1)
    assert {r["lieferant"] for r in h.lieferanten()} == {"NEU"} and len(h.lieferanten()) == 2
    assert [r["msg_id"] for r in h.letzte_zahlungen()] == ["Z2P-NEU"]
    p = h.loeschprotokoll()[0]
    assert p["anlass"] == "automatisch" and p["lieferanten"] == 1 and p["zahlungen"] == 1


def test_suche_und_loeschen(tmp_path):
    h = Historie(tmp_path / "h.sqlite")
    jetzt = dt.datetime(2026, 11, 1)
    _eintraege(h, jetzt, lieferant="DE1", name="Alpha 100% GmbH", nr="R_1", msg="Z2P-A")
    _eintraege(h, jetzt, lieferant="DE2", name="Beta AG", iban="DE02120300000000202051", nr="R-2", msg="Z2P-B")
    assert len(h.lieferanten("alpha")) == 1 and len(h.lieferanten("de02 1203")) == 1
    assert len(h.letzte_zahlungen(None, "100%")) == 1 and len(h.letzte_zahlungen(None, "R_")) == 1
    assert len(h.letzte_zahlungen(None, "Z2P-B")) == 1
    assert h.lieferanten_loeschen([("DE1", "DE89370400440532013000")], "anna", mit_zahlungen=True) == (1, 1)
    assert h.zahlungen_loeschen([z["id"] for z in h.letzte_zahlungen()], "anna") == 1
    assert h.anzahl() == (1, 0)


def test_web_nur_mit_anmeldung(client):
    anonym = web.app.test_client()
    antwort = anonym.get("/historie")
    assert antwort.status_code == 302 and "/anmelden" in antwort.headers["Location"]
    assert anonym.post("/anmelden", data={"name": "anna", "passwort": "falsch-falsch"}).status_code == 200
    assert client.get("/historie").status_code == 200
    # Fremder Host (DNS-Rebinding) und Formular einer fremden Seite werden abgewiesen
    assert client.get("/historie", headers={"Host": "boese.example"}).status_code == 403
    assert client.post("/loeschen", data={"art": "zahlungen"}, headers={"Origin": "https://boese.example"}).status_code == 403
    # Abmelden sperrt den Tresor
    client.post("/abmelden")
    assert not client.tresor.offen
    assert client.get("/historie").status_code == 302


def test_web_rechte_suche_loeschen_auskunft(client):
    t = client.tresor
    h = Historie(t)
    _eintraege(h, dt.datetime(2026, 11, 1, 9, 30), lieferant="DE1", name="Alpha GmbH", msg="Z2P-A")
    _eintraege(h, dt.datetime(2026, 11, 2, 9, 30), lieferant="DE2", name="Beta AG", iban="DE02120300000000202051", msg="Z2P-B")
    seite = client.get("/historie?q=alpha").get_data(as_text=True)
    assert "Alpha GmbH" in seite and "Beta AG" not in seite and "1.234,50" in seite and "01.11.2026" in seite
    csv = client.get("/auskunft.csv?q=alpha").get_data().decode("utf-8-sig")
    assert "Alpha GmbH" in csv and "Beta" not in csv and "1.234,50" in csv

    # normaler Benutzer: sieht Daten, darf aber nicht löschen und keine Einstellungen ändern
    t.benutzer_anlegen("Petra", "petras-passwort")
    petra = web.app.test_client()
    assert petra.post("/anmelden", data={"name": "Petra", "passwort": "petras-passwort"}).status_code == 302
    assert "Alpha GmbH" in petra.get("/historie").get_data(as_text=True)
    assert petra.post("/loeschen", data={"art": "zahlungen", "auswahl": "1"}).status_code == 403
    assert petra.get("/einstellungen").status_code == 403

    # Administrator löscht Lieferant samt Überweisungen
    wert = json.dumps(["DE1", "DE89370400440532013000"])
    antwort = client.post("/loeschen", data={"art": "lieferanten", "auswahl": wert, "mit_zahlungen": "1"})
    assert antwort.status_code == 302
    assert [r["name"] for r in h.lieferanten()] == ["Beta AG"] and len(h.letzte_zahlungen()) == 1
    assert h.loeschprotokoll()[0]["benutzer"] == "anna"



def test_hinweis_auftraggeber_fehlt_je_nach_rolle(client):
    """Nur Administratoren bekommen den Link auf die Einstellungen, Benutzer einen Hinweis."""
    seite = client.get("/").get_data(as_text=True)
    assert "Auftraggeber noch nicht eingerichtet" in seite and "Jetzt einrichten" in seite
    assert "von einem Administrator eingerichtet" not in seite

    client.tresor.benutzer_anlegen("Petra", "petras-passwort")
    petra = web.app.test_client()
    assert petra.post("/anmelden", data={"name": "Petra", "passwort": "petras-passwort"}).status_code == 302
    seite = petra.get("/").get_data(as_text=True)
    assert "Auftraggeber noch nicht eingerichtet" in seite
    assert "Jetzt einrichten" not in seite and "/einstellungen" not in seite
    assert "Diese Daten müssen von einem Administrator eingerichtet werden." in seite


def test_pruefseite_ohne_admin_link_fuer_benutzer(client):
    from io import BytesIO
    from pathlib import Path
    client.tresor.benutzer_anlegen("Petra", "petras-passwort")
    petra = web.app.test_client()
    assert petra.post("/anmelden", data={"name": "Petra", "passwort": "petras-passwort"}).status_code == 302
    rechnung = (Path(__file__).parent / "daten" / "rechnung_cii.xml").read_bytes()
    antwort = petra.post("/hochladen", data={"dateien": (BytesIO(rechnung), "r.xml")}, content_type="multipart/form-data")
    seite = petra.get(antwort.headers["Location"]).get_data(as_text=True)
    assert "Auftraggeber unvollständig" in seite and "/einstellungen" not in seite
    assert "Diese Daten müssen von einem Administrator eingerichtet werden." in seite
