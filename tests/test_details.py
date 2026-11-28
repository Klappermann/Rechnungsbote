"""Rechnungsdetails für das Overlay (Beispiele aus der KoSIT-XRechnung-Testsuite)."""
import datetime as dt
from decimal import Decimal
from pathlib import Path

import pytest

from zugferd2pain import datei_lesen, details

DATEN = Path(__file__).parent / "daten"


@pytest.mark.parametrize("datei", ["xrechnung_cii_positionen.xml", "xrechnung_ubl_positionen.xml"])
def test_details_cii_und_ubl(datei):
    d = datei_lesen(datei, (DATEN / datei).read_bytes()).details
    assert d["art"] == "Rechnung (380)" and d["nummer"] == "123456XX" and d["datum"] == dt.date(2016, 4, 4)
    assert d["kaeufer"] == "[Buyer name]" and d["kaeufer_referenz"] == "04011000-12345-03"
    assert [p["netto"] for p in d["positionen"]] == [Decimal("288.79"), Decimal("26.07")]
    assert d["positionen"][0]["einheit"] == "Stk" and d["positionen"][0]["steuersatz"] == Decimal("7")
    assert d["steuern"][0]["art"] == "Normalsatz (S)" and d["steuern"][0]["betrag"] == Decimal("22.04")
    assert d["brutto"] == Decimal("336.9") and d["faellig_betrag"] == Decimal("336.9")
    assert d["zahlart"] == "SEPA-Überweisung (58)" and d["konten"][0]["iban"] == "DE79000000001234567890"


def test_details_unlesbar_ist_leer():
    assert details.lesen(b"<kaputt")["positionen"] == []


def test_details_route(client):
    from zugferd2pain import web
    z = datei_lesen("a.xml", (DATEN / "xrechnung_cii_positionen.xml").read_bytes())
    z.details["positionen"][0]["name"] = "<script>alert(1)</script>"
    web.STAPEL["tok"] = [z]
    teil = client.get("/details/tok/0", headers={"X-Teilansicht": "1"}).get_data(as_text=True)
    assert "Porto + Versandkosten" in teil and "<html" not in teil
    assert "<script>alert" not in teil  # escaped
    assert "<html" in client.get("/details/tok/0").get_data(as_text=True)  # eigener Tab
    assert client.get("/details/tok/5").status_code == 404
    assert client.get("/details/fehlt/0").status_code == 404
    seite = client.get("/pruefen/tok").get_data(as_text=True)
    assert "Details anzeigen" in seite and '<dialog class="details"' in seite


def test_seitenleiste_farbschema_und_druckknoepfe(client):
    seite = client.get("/historie").get_data(as_text=True)
    assert '<nav class="seite"' in seite and 'aria-current="page"' in seite
    assert all(f'data-schema="{s}"' in seite for s in ("system", "hell", "dunkel"))
    assert "@media print" in seite and "function auswahlDrucken" in seite


def test_details_tab_hat_druckknopf(client):
    from zugferd2pain import web
    web.STAPEL["tok2"] = [datei_lesen("a.xml", (DATEN / "xrechnung_cii_positionen.xml").read_bytes())]
    assert "window.print()" in client.get("/details/tok2/0").get_data(as_text=True)
    assert 'id="details-drucken"' in client.get("/pruefen/tok2").get_data(as_text=True)
