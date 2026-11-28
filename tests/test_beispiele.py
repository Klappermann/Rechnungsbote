"""Tests mit den Beispielrechnungen im Ordner „Beispiele“ (offizielle ZUGFeRD-Beispiele)."""
import datetime as dt
from decimal import Decimal
from pathlib import Path

import pytest

from zugferd2pain import datei_lesen
from zugferd2pain.konfiguration import Auftraggeber, Konfiguration
from zugferd2pain.pain001 import ausfuehrungsdatum, erzeugen, validieren

BEISPIELE = Path(__file__).parent.parent / "Beispiele"
KONFIG = Konfiguration(Auftraggeber(name="Muster GmbH", iban="DE02120300000000202051", bic="GENODEF1S02"))
pytestmark = pytest.mark.skipif(not BEISPIELE.exists(), reason="Ordner Beispiele fehlt")


def lesen(muster: str, heute: dt.date):
    treffer = sorted(BEISPIELE.rglob(muster))
    assert treffer, muster
    return datei_lesen(treffer[0].name, treffer[0].read_bytes(), heute=heute)


def test_alle_pdfs_ergeben_gueltige_datei():
    heute = dt.date(2026, 11, 25)
    zahlungen = [datei_lesen(p.name, p.read_bytes(), heute=heute) for p in sorted(BEISPIELE.rglob("*.pdf"))]
    assert len(zahlungen) >= 60
    for z in zahlungen:
        assert z.ok or z.fehler, z.quelle  # nie stilles Scheitern
    ok = [z for z in zahlungen if z.ok]
    assert len(ok) >= 25
    xml, _ = erzeugen(ok, KONFIG, jetzt=dt.datetime(2026, 11, 25, 10, 0))
    assert validieren(xml) == []


@pytest.mark.parametrize("muster,abzug,betrag", [
    ("X02_01_*.pdf", "33.44", "1638.51"),
    ("X03_01_*.pdf", "107.10", "4176.90"),
    ("X17_01_*.pdf", "35.70", "1749.30"),
])
def test_extended_skonto_mit_datum_statt_tagen(muster, abzug, betrag):
    heute = dt.date(2026, 6, 1)
    z = lesen(muster, heute)
    assert z.ok and z.skonto and z.skonto.frist == dt.date(2026, 6, 6)
    assert z.skonto_abzug == Decimal(abzug) and z.betrag == Decimal(betrag)
    # Nettofälligkeit aus dem Block ohne Skonto, nicht der Skontotermin
    assert z.faellig == dt.date(2026, 6, 13)
    # 06.06.2026 ist ein Samstag: mit Skonto am Freitag davor, ohne Skonto zur Nettofälligkeit
    assert ausfuehrungsdatum(z, KONFIG, heute) == dt.date(2026, 6, 5)
    z.skonto_setzen(False)
    assert ausfuehrungsdatum(z, KONFIG, heute) == dt.date(2026, 6, 15)  # 13.06. ist Samstag -> Montag


def test_skonto_staffel_im_freitext():
    z = lesen("E25_01_*.pdf", dt.date(2026, 2, 1))
    assert z.skonto.prozent == 2 and z.skonto.frist == dt.date(2026, 2, 14)
    z = lesen("E25_01_*.pdf", dt.date(2026, 2, 20))
    assert z.skonto.prozent == Decimal("1.5") and z.skonto.frist == dt.date(2026, 3, 1)
    z = lesen("E25_01_*.pdf", dt.date(2026, 3, 10))
    assert z.skonto is None and not any("0 %" in h for h in z.hinweise)


def test_gutschriftverfahren_muss_bestaetigt_werden():
    z = lesen("E10_01_*.pdf", dt.date(2026, 3, 6))
    assert z.ok and any("Gutschriftverfahren" in w for w in z.bestaetigen)


def test_lastschrift_korrektur_und_anlagen_werden_aussortiert():
    heute = dt.date(2026, 11, 25)
    assert any("Lastschrift" in f for f in lesen("E24_01_*.pdf", heute).fehler)
    assert any("nichts zu überweisen" in f for f in lesen("E20_01_*.pdf", heute).fehler)
    assert any("keine eingebetteten" in f for f in lesen("Aufmass.pdf", heute).fehler)
    assert lesen("MINIMUM_Rechnung_fx.pdf", heute).nur_iban_fehlt
