"""Tests für Skonto, Referenzen, Lieferantenstamm und Historie (Antworten aus dem Konzept)."""
import datetime as dt
from decimal import Decimal
from pathlib import Path

from lxml import etree

from zugferd2pain import datei_lesen, duplikate_markieren
from zugferd2pain.historie import Historie
from zugferd2pain.konfiguration import Auftraggeber, Konfiguration
from zugferd2pain.pain001 import NS, ausfuehrungsdatum, erzeugen, validieren
from zugferd2pain.skonto import aus_freitext

CII = (Path(__file__).parent / "daten" / "rechnung_cii.xml").read_bytes()
KONFIG = Konfiguration(Auftraggeber(name="Kunde GmbH", iban="DE02120300000000202051", bic="GENODEF1S02",
                                    ort="Münster", land="DE"))
HEUTE = dt.date(2026, 11, 12)  # Donnerstag; Rechnung vom 10.11.2026, fällig 10.12.2026
JETZT = dt.datetime(2026, 11, 12, 9, 0)
M = {"p": NS}


def mit_bedingungen(text: str, xml: bytes = CII) -> bytes:
    return xml.replace(
        b"<ram:SpecifiedTradePaymentTerms>",
        b"<ram:SpecifiedTradePaymentTerms><ram:Description>" + text.encode() + b"</ram:Description>",
    )


def test_xrechnung_skonto_wird_abgezogen_und_frist_bestimmt_ausfuehrung():
    z = datei_lesen("s.xml", mit_bedingungen("#SKONTO#TAGE=14#PROZENT=2.00#\n#SKONTO#TAGE=30#PROZENT=0.00#"), heute=HEUTE)
    assert z.ok and z.skonto and z.skonto_anwenden
    assert z.skonto.frist == dt.date(2026, 11, 24)
    assert z.betrag == Decimal("980.00") and z.betrag_voll == Decimal("1000.00")
    assert ausfuehrungsdatum(z, KONFIG, HEUTE) == dt.date(2026, 11, 24)
    z.skonto_setzen(False)
    assert z.betrag == Decimal("1000.00")
    assert ausfuehrungsdatum(z, KONFIG, HEUTE) == dt.date(2026, 12, 10)


def test_skontofrist_am_wochenende_wird_auf_freitag_vorgezogen():
    # 10.11.2026 + 12 Tage = Sonntag 22.11.2026 -> Freitag 20.11.2026
    z = datei_lesen("s.xml", mit_bedingungen("#SKONTO#TAGE=12#PROZENT=3.00#"), heute=HEUTE)
    assert ausfuehrungsdatum(z, KONFIG, HEUTE) == dt.date(2026, 11, 20)


def test_abgelaufenes_skonto_voller_betrag():
    z = datei_lesen("s.xml", mit_bedingungen("#SKONTO#TAGE=1#PROZENT=3.00#"), heute=HEUTE)
    assert z.skonto is None and z.betrag == Decimal("1000.00")
    assert any("abgelaufen" in h for h in z.hinweise)


def test_skonto_mit_basisbetrag():
    z = datei_lesen("s.xml", mit_bedingungen("#SKONTO#TAGE=14#PROZENT=2.00#BASISBETRAG=500.00#"), heute=HEUTE)
    assert z.skonto_abzug == Decimal("10.00") and z.betrag == Decimal("990.00")


def test_skonto_aus_freitext():
    s = aus_freitext("Zahlbar innerhalb 30 Tagen netto bis 04.04.2018, 3% Skonto innerhalb 10 Tagen bis 15.03.2018",
                     dt.date(2018, 3, 5))
    assert len(s) == 1 and s[0].prozent == 3 and s[0].frist == dt.date(2018, 3, 15)
    s = aus_freitext("Bei Zahlung innerhalb von 8 Tagen gewähren wir 2,5 % Skonto.", dt.date(2026, 11, 10))
    assert s[0].prozent == Decimal("2.5") and s[0].frist == dt.date(2026, 11, 18)


def test_skonto_strukturiert_extended():
    xml = CII.replace(
        b"</ram:SpecifiedTradePaymentTerms>",
        b"<ram:ApplicableTradePaymentDiscountTerms><ram:BasisPeriodMeasure unitCode=\"DAY\">7</ram:BasisPeriodMeasure>"
        b"<ram:CalculationPercent>1.5</ram:CalculationPercent></ram:ApplicableTradePaymentDiscountTerms>"
        b"</ram:SpecifiedTradePaymentTerms>",
    )
    z = datei_lesen("e.xml", xml, heute=HEUTE)
    assert z.skonto.frist == dt.date(2026, 11, 17) and z.betrag == Decimal("985.00")


def test_skonto_in_pain_datei():
    z = datei_lesen("s.xml", mit_bedingungen("#SKONTO#TAGE=14#PROZENT=2.00#"), heute=HEUTE)
    xml, _ = erzeugen([z], KONFIG, jetzt=JETZT)
    assert validieren(xml) == []
    d = etree.fromstring(xml)
    assert d.xpath("string(//p:InstdAmt)", namespaces=M) == "980.00"
    assert d.xpath("string(//p:Ustrd)", namespaces=M) == "RE RE-2026-0815 vom 10.11.2026 abzgl. 20,00 Skonto"
    assert d.xpath("string(//p:ReqdExctnDt/p:Dt)", namespaces=M) == "2026-11-24"
    # Profi cash: BIC und Adresse des Auftraggebers
    assert d.xpath("string(//p:DbtrAgt//p:BICFI)", namespaces=M) == "GENODEF1S02"
    assert d.xpath("string(//p:Dbtr/p:PstlAdr/p:TwnNm)", namespaces=M) == "Münster"


def test_rf_referenz_wird_strukturiert_uebertragen():
    xml = CII.replace(b"<ram:InvoiceCurrencyCode>",
                      b"<ram:PaymentReference>RF18 5390 0754 7034</ram:PaymentReference><ram:InvoiceCurrencyCode>")
    z = datei_lesen("rf.xml", xml, heute=HEUTE)
    assert z.rf_referenz == "RF18539007547034"
    out, _ = erzeugen([z], KONFIG, jetzt=JETZT)
    assert validieren(out) == []
    d = etree.fromstring(out)
    assert d.xpath("string(//p:CdtrRefInf/p:Ref)", namespaces=M) == "RF18539007547034"
    assert d.xpath("string(//p:CdtrRefInf/p:Tp/p:CdOrPrtry/p:Cd)", namespaces=M) == "SCOR"
    assert not d.xpath("//p:Ustrd", namespaces=M)


def test_kontoinhaber_hat_vorrang():
    xml = CII.replace(b"<ram:IBANID>", b"<ram:AccountName>Groesse Treuhand</ram:AccountName><ram:IBANID>", 1)
    # AccountName steht im Schema hinter IBANID; die Reihenfolge ist für das Auslesen egal
    z = datei_lesen("k.xml", xml, heute=HEUTE)
    assert z.empfaenger == "Groesse Treuhand"


def test_historie_doppelzahlung_und_iban_wechsel(tmp_path):
    h = Historie(tmp_path / "h.sqlite")
    z = datei_lesen("a.xml", CII, heute=HEUTE)
    h.pruefen([z])
    assert not z.bestaetigen
    _, msg = erzeugen([z], KONFIG, jetzt=JETZT)
    h.speichern([z], msg, jetzt=JETZT)

    nochmal = datei_lesen("a2.xml", CII, heute=HEUTE)
    h.pruefen([nochmal])
    assert any("Doppelzahlung" in w for w in nochmal.bestaetigen)

    neue_iban = datei_lesen("b.xml", CII.replace(b"RE-2026-0815", b"RE-2026-0900")
                            .replace(b"DE89 3704 0044 0532 0130 00", b"DE02100100100006820101"), heute=HEUTE)
    h.pruefen([neue_iban])
    assert len(neue_iban.bestaetigen) == 1 and "Neue Bankverbindung" in neue_iban.bestaetigen[0]

    ohne_iban = datei_lesen("c.xml", CII.replace(b"RE-2026-0815", b"RE-2026-0901")
                            .replace(b"<ram:IBANID>DE89 3704 0044 0532 0130 00</ram:IBANID>", b""), heute=HEUTE)
    assert ohne_iban.nur_iban_fehlt
    h.pruefen([ohne_iban])
    assert ohne_iban.iban_vorschlag == "DE89370400440532013000"
    assert ohne_iban.iban_von_hand(ohne_iban.iban_vorschlag) and ohne_iban.ok
    assert len(h.letzte_zahlungen()) == 1 and len(h.lieferanten()) == 1


def test_iban_von_hand_wird_geprueft():
    z = datei_lesen("c.xml", CII.replace(b"<ram:IBANID>DE89 3704 0044 0532 0130 00</ram:IBANID>", b""), heute=HEUTE)
    assert not z.iban_von_hand("DE00123")
    assert not z.ok


def test_doppelte_datei_im_stapel_muss_bestaetigt_werden():
    a, b = datei_lesen("a.xml", CII, heute=HEUTE), datei_lesen("b.xml", CII, heute=HEUTE)
    duplikate_markieren([a, b])
    assert not a.bestaetigen and b.bestaetigen
