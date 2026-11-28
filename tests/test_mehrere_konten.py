"""Rechnungen mit mehreren Bankverbindungen (CII und UBL)."""
import datetime as dt
from pathlib import Path

from zugferd2pain import datei_lesen, web
from zugferd2pain.historie import Historie

CII = (Path(__file__).parent / "daten" / "rechnung_cii.xml").read_bytes()
HEUTE = dt.date(2026, 11, 12)
ZWEITE = "DE02120300000000202051"
ERSTE = "DE89370400440532013000"

ZWEITES_KONTO = (
    "<ram:SpecifiedTradeSettlementPaymentMeans><ram:TypeCode>58</ram:TypeCode>"
    "<ram:PayeePartyCreditorFinancialAccount><ram:IBANID>DE02 1203 0000 0000 2020 51</ram:IBANID>"
    "<ram:AccountName>Muster Bank Zwei</ram:AccountName></ram:PayeePartyCreditorFinancialAccount>"
    "<ram:PayeeSpecifiedCreditorFinancialInstitution><ram:BICID>BYLADEM1001</ram:BICID>"
    "</ram:PayeeSpecifiedCreditorFinancialInstitution></ram:SpecifiedTradeSettlementPaymentMeans>"
).encode()


def cii_zwei_konten(erstes_ungueltig: bool = False) -> bytes:
    xml = CII.replace(b"<ram:SpecifiedTradePaymentTerms>", ZWEITES_KONTO + b"<ram:SpecifiedTradePaymentTerms>", 1)
    if erstes_ungueltig:
        xml = xml.replace(b"DE89 3704 0044 0532 0130 00", b"DE00 3704 0044 0532 0130 00")
    return xml


UBL = b"""<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
 <cbc:ID>UBL-77</cbc:ID><cbc:IssueDate>2026-11-10</cbc:IssueDate><cbc:DueDate>2026-12-10</cbc:DueDate>
 <cbc:InvoiceTypeCode>380</cbc:InvoiceTypeCode><cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode>
 <cac:AccountingSupplierParty><cac:Party><cac:PartyLegalEntity><cbc:RegistrationName>UBL Lieferant GmbH</cbc:RegistrationName></cac:PartyLegalEntity></cac:Party></cac:AccountingSupplierParty>
 <cac:AccountingCustomerParty><cac:Party><cac:PartyLegalEntity><cbc:RegistrationName>Kunde GmbH</cbc:RegistrationName></cac:PartyLegalEntity></cac:Party></cac:AccountingCustomerParty>
 <cac:PaymentMeans><cbc:PaymentMeansCode>58</cbc:PaymentMeansCode>
  <cac:PayeeFinancialAccount><cbc:ID>DE89370400440532013000</cbc:ID></cac:PayeeFinancialAccount></cac:PaymentMeans>
 <cac:PaymentMeans><cbc:PaymentMeansCode>58</cbc:PaymentMeansCode>
  <cac:PayeeFinancialAccount><cbc:ID>DE02120300000000202051</cbc:ID></cac:PayeeFinancialAccount></cac:PaymentMeans>
 <cac:LegalMonetaryTotal><cbc:TaxInclusiveAmount currencyID="EUR">119.00</cbc:TaxInclusiveAmount>
  <cbc:PayableAmount currencyID="EUR">119.00</cbc:PayableAmount></cac:LegalMonetaryTotal>
</Invoice>"""


def test_cii_liest_alle_konten_und_waehlt_das_erste():
    z = datei_lesen("r.xml", cii_zwei_konten(), heute=HEUTE)
    assert z.ok
    assert [k["iban"] for k in z.auswahl_konten] == [ERSTE, ZWEITE]
    assert z.iban == ERSTE
    assert any("2 Bankverbindungen" in h for h in z.hinweise)
    assert z.waehle_konto("DE02 1203 0000 0000 2020 51")
    assert z.iban == ZWEITE and z.bic == "BYLADEM1001" and z.empfaenger == "Muster Bank Zwei"
    assert not z.waehle_konto("DE12500105170648489890")


def test_ungueltige_erste_iban_wird_uebersprungen():
    z = datei_lesen("r.xml", cii_zwei_konten(erstes_ungueltig=True), heute=HEUTE)
    assert z.ok and z.iban == ZWEITE
    assert [k["iban"] for k in z.auswahl_konten] == [ZWEITE]


def test_ubl_mehrere_konten_mit_hinweis():
    z = datei_lesen("u.xml", UBL, heute=HEUTE)
    assert z.ok and z.iban == ERSTE
    assert len(z.auswahl_konten) == 2
    assert any("2 Bankverbindungen" in h for h in z.hinweise)


def test_bekanntes_konto_wird_vorgewaehlt_ohne_warnung(tmp_path):
    h = Historie(tmp_path / "h.sqlite")
    alt = datei_lesen("r.xml", cii_zwei_konten(), heute=HEUTE)
    alt.waehle_konto(ZWEITE)
    alt.ausfuehrung = HEUTE
    h.speichern([alt], "MSG-1")

    neu = datei_lesen("r2.xml", cii_zwei_konten().replace(b"RE-2026-0815", b"RE-2026-0900"), heute=HEUTE)
    h.pruefen([neu])
    assert neu.iban == ZWEITE
    assert neu.bekannte_ibans == [ZWEITE]
    assert not neu.bestaetigen
    assert any("schon bezahlt" in t for t in neu.hinweise)


def test_warnung_nur_wenn_kein_konto_bekannt(tmp_path):
    h = Historie(tmp_path / "h.sqlite")
    alt = datei_lesen("r.xml", CII.replace(b"DE89 3704 0044 0532 0130 00", b"DE12 5001 0517 0648 4898 90"), heute=HEUTE)
    alt.ausfuehrung = HEUTE
    h.speichern([alt], "MSG-1")
    neu = datei_lesen("r2.xml", cii_zwei_konten().replace(b"RE-2026-0815", b"RE-2026-0900"), heute=HEUTE)
    h.pruefen([neu])
    assert any("Neue Bankverbindung" in t for t in neu.bestaetigen)


def test_web_auswahlliste_und_uebernahme(client, monkeypatch):
    from zugferd2pain.konfiguration import Auftraggeber, Konfiguration
    konfig = Konfiguration(Auftraggeber(name="Kunde GmbH", iban="DE02120300000000202051", bic="GENODEF1S02",
                                        ort="Münster", land="DE"))
    monkeypatch.setattr(web.kfg, "laden", lambda *a, **k: konfig)
    z = datei_lesen("r.xml", cii_zwei_konten(), heute=HEUTE)
    token = "t1"
    web.STAPEL[token] = [z]
    seite = client.get(f"/pruefen/{token}").get_data(as_text=True)
    assert 'name="konto_0"' in seite and ZWEITE in seite
    antwort = client.post(f"/erzeugen/{token}", data={
        "auswahl": "0", "konto_0": ZWEITE, "betrag_0": "1.000,00", "vz_0": "RE-2026-0815"})
    assert antwort.status_code == 200, antwort.headers.get("Location")
    xml = antwort.get_data(as_text=True)
    assert f"<IBAN>{ZWEITE}</IBAN>" in xml and "BYLADEM1001" in xml and "Muster Bank Zwei" in xml
    assert f"<IBAN>{ERSTE}</IBAN>" not in xml
