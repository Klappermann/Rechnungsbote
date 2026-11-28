"""Regeln der DK-Spezifikation (Anlage 3 V26.11), die das GBIC_5-Schema nicht prüft."""
import datetime as dt
from pathlib import Path

from lxml import etree

from zugferd2pain import datei_lesen
from zugferd2pain.dk_regeln import ist_target_geschaeftstag, pruefen, target_feiertage
from zugferd2pain.konfiguration import Auftraggeber, Konfiguration, Optionen
from zugferd2pain.pain001 import NS, erzeugen, naechster_werktag, schema, validieren
from zugferd2pain.zeichensatz import bereinigen, referenz

CII = (Path(__file__).parent / "daten" / "rechnung_cii.xml").read_bytes()
KONFIG = Konfiguration(Auftraggeber(name="Kunde GmbH", iban="DE02120300000000202051", bic="GENODEF1S02"))
JETZT = dt.datetime(2026, 11, 25, 10, 0, 0)
M = {"p": NS}


def _datei(**ersetzen) -> bytes:
    xml, _ = erzeugen([datei_lesen("r.xml", CII)], KONFIG, jetzt=JETZT)
    for alt, neu in ersetzen.items():
        xml = xml.replace(alt.encode(), neu.encode())
    return xml


def _nur_dk(xml: bytes) -> list[str]:
    """XSD muss die Datei annehmen, die DK-Regel aber ablehnen."""
    doc = etree.fromstring(xml)
    assert schema().validate(doc), schema().error_log
    return pruefen(doc)


def test_schema_ist_das_dk_schema():
    xsd = (Path(__file__).parents[1] / "zugferd2pain" / "schemas" / "pain.001.001.09_GBIC_5.xsd").read_text("utf-8")
    assert "GBIC" in xsd and "CCU_GBIC_5" in xsd


def test_erzeugte_datei_erfuellt_dk_regeln():
    xml = _datei()
    assert not xml.startswith(b"\xef\xbb\xbf")
    assert validieren(xml) == []


def test_dk_schema_begrenzt_namen_auf_70_und_nur_eur():
    zu_lang = _datei(**{"<Nm>Kunde GmbH</Nm>": "<Nm>" + "K" * 71 + "</Nm>"})
    assert validieren(zu_lang)
    usd = _datei(**{'Ccy="EUR"': 'Ccy="USD"'})
    assert validieren(usd)


def test_kontrollsumme_und_anzahl_werden_geprueft():
    falsch = _datei(**{"<CtrlSum>1000.00</CtrlSum>": "<CtrlSum>999.00</CtrlSum>"})
    assert any("CtrlSum" in f for f in _nur_dk(falsch))
    xml = _datei()
    doc = etree.fromstring(xml)
    doc.find(".//p:GrpHdr/p:NbOfTxs", M).text = "2"
    assert any("NbOfTxs" in f for f in pruefen(doc))


def test_ustrd_und_strd_nicht_gemeinsam():
    xml = _datei()
    doc = etree.fromstring(xml)
    rmt = doc.find(".//p:RmtInf", M)
    ref = etree.SubElement(etree.SubElement(rmt, f"{{{NS}}}Strd"), f"{{{NS}}}CdtrRefInf")
    etree.SubElement(etree.SubElement(etree.SubElement(ref, f"{{{NS}}}Tp"), f"{{{NS}}}CdOrPrtry"), f"{{{NS}}}Cd").text = "SCOR"
    etree.SubElement(ref, f"{{{NS}}}Ref").text = "RF18539007547034"
    neu = etree.tostring(doc)
    assert any("gemeinsam" in f for f in _nur_dk(neu))


def test_schraegstriche_in_referenzen():
    for wert in ("/RE-1", "RE-1/", "RE//1"):
        xml = _datei(**{"<EndToEndId>RE-2026-0815</EndToEndId>": f"<EndToEndId>{wert}</EndToEndId>"})
        assert any("EndToEndId" in f for f in _nur_dk(xml)), wert
    assert referenz("//RE//2026///1/") == "RE/2026/1"
    assert referenz("/" * 5) == "NOTPROVIDED"


def test_nur_leerzeichen_und_unzulaessige_zeichen():
    leer = _datei(**{"<Nm>Kunde GmbH</Nm>": "<Nm>   </Nm>"})
    assert any("Leerzeichen" in f for f in _nur_dk(leer))
    euro = _datei(**{"<Nm>Kunde GmbH</Nm>": "<Nm>Kunde € GmbH</Nm>"})
    assert any("unzulässige Zeichen" in f for f in _nur_dk(euro))


def test_lclinstrm_und_uhrzeit_nur_fuer_echtzeit():
    inst = _datei(**{"<SvcLvl>": "<SvcLvl>", "</SvcLvl>": "</SvcLvl><LclInstrm><Cd>INST</Cd></LclInstrm>"})
    assert any("LclInstrm" in f for f in _nur_dk(inst))


def test_ungueltige_iban_pruefziffer():
    xml = _datei(**{"DE89370400440532013000": "DE00370400440532013000"})
    assert any("IBAN" in f for f in _nur_dk(xml))


def test_target_feiertage():
    assert target_feiertage(2027) == {
        dt.date(2027, 1, 1), dt.date(2027, 3, 26), dt.date(2027, 3, 29),
        dt.date(2027, 5, 1), dt.date(2027, 12, 25), dt.date(2027, 12, 26),
    }
    assert not ist_target_geschaeftstag(dt.date(2026, 12, 25))  # Freitag
    assert naechster_werktag(dt.date(2026, 12, 25)) == dt.date(2026, 12, 28)
    assert naechster_werktag(dt.date(2027, 3, 26)) == dt.date(2027, 3, 30)  # Karfreitag -> Dienstag


def test_ausfuehrung_an_weihnachten_wird_verschoben():
    k = Konfiguration(KONFIG.auftraggeber, Optionen(ausfuehrung="sofort"))
    xml, _ = erzeugen([datei_lesen("r.xml", CII)], k, jetzt=dt.datetime(2026, 12, 24, 18, 0))
    assert xml.count(b"<Dt>2026-12-24</Dt>") == 1
    xml, _ = erzeugen([datei_lesen("r.xml", CII)], k, jetzt=dt.datetime(2026, 12, 25, 9, 0))
    assert b"<Dt>2026-12-28</Dt>" in xml


def test_zeichensatz_umsetzung():
    assert bereinigen("50% * 3 $", 70, "dk") == "50% * 3 $"
    assert bereinigen("50% * 3 $", 70, "epc") == "50. . 3 ."
    assert bereinigen("A//B///C", 70, "dk") == "A/B/C"
