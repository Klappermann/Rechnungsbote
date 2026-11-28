import datetime as dt
import glob
import io
import os
from decimal import Decimal
from pathlib import Path

import pytest
from lxml import etree
from pypdf import PdfWriter

from zugferd2pain import datei_lesen, duplikate_markieren
from zugferd2pain.konfiguration import Auftraggeber, Konfiguration, Optionen
from zugferd2pain.pain001 import NS, erzeugen, validieren
from zugferd2pain.zeichensatz import bereinigen

DATEN = Path(__file__).parent / "daten"
CII = (DATEN / "rechnung_cii.xml").read_bytes()
KONFIG = Konfiguration(Auftraggeber(name="Kunde GmbH", iban="DE02120300000000202051"))
JETZT = dt.datetime(2026, 11, 25, 10, 0, 0)


def pdf_mit_anhang(xml: bytes, name="factur-x.xml") -> bytes:
    w = PdfWriter()
    w.add_blank_page(595, 842)
    w.add_attachment(name, xml)
    puffer = io.BytesIO()
    w.write(puffer)
    return puffer.getvalue()


def ns(pfad):
    return "/".join(f"p:{t}" for t in pfad.split("/"))


def test_pdf_wird_gelesen():
    z = datei_lesen("r.pdf", pdf_mit_anhang(CII))
    assert z.ok, z.fehler
    assert z.rechnungsnummer == "RE-2026-0815"
    assert z.iban == "DE89370400440532013000"
    assert z.bic == "COBADEFFXXX"
    assert z.betrag == Decimal("1000.00")
    assert z.faellig == dt.date(2026, 12, 10)
    assert z.empfaenger.startswith("Bäckerei")
    assert z.adresse["ort"] == "Münster"


def test_pdf_ohne_anhang():
    w = PdfWriter(); w.add_blank_page(100, 100); b = io.BytesIO(); w.write(b)
    z = datei_lesen("leer.pdf", b.getvalue())
    assert not z.ok and "keine eingebetteten" in z.fehler[0]


def test_pain001_ist_schemagueltig_und_korrekt():
    z = datei_lesen("r.pdf", pdf_mit_anhang(CII))
    xml, msg_id = erzeugen([z], KONFIG, jetzt=JETZT)
    assert validieren(xml) == []
    d = etree.fromstring(xml)
    m = {"p": NS}
    assert d.findtext(ns("CstmrCdtTrfInitn/GrpHdr/NbOfTxs"), namespaces=m) == "1"
    assert d.findtext(ns("CstmrCdtTrfInitn/GrpHdr/CtrlSum"), namespaces=m) == "1000.00"
    tx = d.find(ns("CstmrCdtTrfInitn/PmtInf/CdtTrfTxInf"), namespaces=m)
    assert tx.findtext(ns("Cdtr/Nm"), namespaces=m) == "Bäckerei Größe & Co. KG"
    assert tx.findtext(ns("CdtrAcct/Id/IBAN"), namespaces=m) == "DE89370400440532013000"
    assert tx.findtext(ns("PmtId/EndToEndId"), namespaces=m) == "RE-2026-0815"
    assert tx.findtext(ns("RmtInf/Ustrd"), namespaces=m) == "RE RE-2026-0815 vom 10.11.2026"
    assert d.findtext(ns("CstmrCdtTrfInitn/PmtInf/BtchBookg"), namespaces=m) == "false"
    # Fälligkeit 10.12.2026 ist ein Donnerstag
    assert d.findtext(ns("CstmrCdtTrfInitn/PmtInf/ReqdExctnDt/Dt"), namespaces=m) == "2026-12-10"


def test_gruppierung_nach_ausfuehrungstag():
    a = datei_lesen("a.xml", CII)
    b = datei_lesen("b.xml", CII.replace(b"20261210", b"20261101").replace(b"RE-2026-0815", b"RE-2"))
    xml, _ = erzeugen([a, b], KONFIG, jetzt=JETZT)
    d = etree.fromstring(xml)
    tage = d.xpath("//p:PmtInf/p:ReqdExctnDt/p:Dt/text()", namespaces={"p": NS})
    assert tage == ["2026-11-25", "2026-12-10"]  # überfällige Rechnung -> heute


def test_sofort_und_wochenende():
    k = Konfiguration(KONFIG.auftraggeber, Optionen(ausfuehrung="sofort"))
    z = datei_lesen("a.xml", CII)
    xml, _ = erzeugen([z], k, jetzt=dt.datetime(2026, 11, 28, 9, 0))  # Samstag
    assert b"<Dt>2026-11-30</Dt>" in xml


def test_gutschrift_lastschrift_waehrung_werden_abgelehnt():
    assert not datei_lesen("g.xml", CII.replace(b"<ram:TypeCode>380", b"<ram:TypeCode>381")).ok
    assert not datei_lesen("l.xml", CII.replace(b"<ram:TypeCode>58", b"<ram:TypeCode>59")).ok
    assert not datei_lesen("w.xml", CII.replace(b">EUR<", b">USD<")).ok
    assert not datei_lesen("i.xml", CII.replace(b"DE89 3704", b"DE88 3704")).ok


def test_zahlungsreferenz_hat_vorrang():
    xml = CII.replace(b"<ram:InvoiceCurrencyCode>", b"<ram:PaymentReference>KD 4711 RE 0815</ram:PaymentReference><ram:InvoiceCurrencyCode>")
    assert datei_lesen("r.xml", xml).verwendungszweck == "KD 4711 RE 0815"


def test_duplikate():
    a, b = datei_lesen("a.xml", CII), datei_lesen("b.pdf", pdf_mit_anhang(CII))
    duplikate_markieren([a, b])
    assert any("Doppelzahlung" in h for h in b.bestaetigen)
    assert not a.bestaetigen


def test_auftraggeber_pflicht():
    with pytest.raises(ValueError, match="Auftraggeber"):
        erzeugen([datei_lesen("a.xml", CII)], Konfiguration())


def test_zeichensatz():
    assert bereinigen("Müller & Söhne – Café", 70) == "Mueller + Soehne - Cafe"
    assert bereinigen("Müller & Söhne", 70, "dk") == "Müller & Söhne"
    assert len(bereinigen("x" * 200, 140)) == 140


KORPUS = os.environ.get("ZUGFERD_KORPUS")


@pytest.mark.skipif(not KORPUS, reason="ZUGFERD_KORPUS nicht gesetzt (Pfad zu github.com/ZUGFeRD/corpus)")
def test_oeffentlicher_korpus():
    dateien = sorted(glob.glob(f"{KORPUS}/ZUGFeRDv2/correct/**/*.pdf", recursive=True)
                     + glob.glob(f"{KORPUS}/ZUGFeRDv1/correct/**/*.pdf", recursive=True)
                     + glob.glob(f"{KORPUS}/XML-Rechnung/**/*.xml", recursive=True))
    assert dateien
    zahlungen = [datei_lesen(Path(f).name, Path(f).read_bytes()) for f in dateien]
    for z in zahlungen:
        assert z.ok or z.fehler  # nie stilles Scheitern
    ok = [z for z in zahlungen if z.ok]
    assert len(ok) >= 20
    xml, _ = erzeugen(ok, KONFIG, jetzt=JETZT)
    assert validieren(xml) == []
