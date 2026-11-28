"""pain.001.001.09 (SEPA-Überweisung) erzeugen und prüfen.

Geprüft wird gegen das DK-Schema pain.001.001.09_GBIC_5.xsd (DFÜ-Abkommen Anlage 3,
Version 26.11) und zusätzlich gegen die Regeln der DK-Spezifikation, die das Schema
nicht abbildet (siehe dk_regeln.py)."""
from __future__ import annotations

import datetime as dt
import secrets
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from importlib import resources

from lxml import etree

from . import dk_regeln
from .invoice import Zahlung
from .konfiguration import Konfiguration
from .zeichensatz import bereinigen, referenz

NS = "urn:iso:std:iso:20022:tech:xsd:pain.001.001.09"
_schema: etree.XMLSchema | None = None


def schema() -> etree.XMLSchema:
    global _schema
    if _schema is None:
        xsd = resources.files("zugferd2pain").joinpath("schemas/pain.001.001.09_GBIC_5.xsd").read_bytes()
        _schema = etree.XMLSchema(etree.fromstring(xsd))
    return _schema


def validieren(xml: bytes, heute: dt.date | None = None) -> list[str]:
    """Prüft gegen das DK-Schema und die zusätzlichen DK-Regeln. Leere Liste = gültig."""
    if xml.startswith(b"\xef\xbb\xbf"):
        return ["Datei beginnt mit einem Byte Order Mark (BOM); das ist nach DK-Spezifikation unzulässig."]
    s = schema()
    doc = etree.fromstring(xml)
    if not s.validate(doc):
        return [f"Zeile {e.line}: {e.message}" for e in s.error_log]
    return dk_regeln.pruefen(doc, heute)


def naechster_werktag(tag: dt.date) -> dt.date:
    """Nächster TARGET-Geschäftstag (ohne Sa/So, Neujahr, Karfreitag, Ostermontag, 1. Mai, 25./26.12.)."""
    while not dk_regeln.ist_target_geschaeftstag(tag):
        tag += dt.timedelta(days=1)
    return tag


def letzter_werktag_bis(tag: dt.date, heute: dt.date) -> dt.date:
    """Für Skontofristen: auf den TARGET-Geschäftstag davor ziehen, aber nicht vor heute."""
    kandidat = tag
    while not dk_regeln.ist_target_geschaeftstag(kandidat):
        kandidat -= dt.timedelta(days=1)
    return kandidat if kandidat >= heute else naechster_werktag(max(tag, heute))


def ausfuehrungsdatum(z: Zahlung, konfig: Konfiguration, heute: dt.date, fest: dt.date | None = None) -> dt.date:
    if fest:
        return naechster_werktag(max(fest, heute))
    if konfig.optionen.ausfuehrung != "faelligkeit":
        return naechster_werktag(heute)
    if z.skonto_anwenden and z.skonto and z.skonto.frist:
        # Mit Skonto: spätestens am letzten Tag der Skontofrist zahlen.
        ziel = min(z.skonto.frist, z.faellig) if z.faellig else z.skonto.frist
        return letzter_werktag_bis(max(ziel, heute), heute)
    if z.faellig:
        return naechster_werktag(max(z.faellig, heute))
    return naechster_werktag(heute)


def _betrag(b: Decimal) -> str:
    return str(b.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _el(eltern, name, text=None, **attr):
    e = etree.SubElement(eltern, f"{{{NS}}}{name}", **attr)
    if text is not None:
        e.text = text
    return e


def _adresse(eltern, strasse, plz, ort, land, modus):
    ort = bereinigen(ort, 35, modus)
    land = (land or "").upper()
    if not ort or len(land) != 2:
        return
    strasse = bereinigen(strasse, 70, modus)
    plz = bereinigen(plz, 16, modus)
    a = _el(eltern, "PstlAdr")
    if strasse:
        _el(a, "StrtNm", strasse)
    if plz:
        _el(a, "PstCd", plz)
    _el(a, "TwnNm", ort)
    _el(a, "Ctry", land)


def erzeugen(
    zahlungen: list[Zahlung],
    konfig: Konfiguration,
    jetzt: dt.datetime | None = None,
    festes_datum: dt.date | None = None,
) -> tuple[bytes, str]:
    """Erzeugt das pain.001-XML. Liefert (xml_bytes, MsgId)."""
    fehlend = konfig.fehlende_angaben()
    if fehlend:
        raise ValueError("Auftraggeberdaten unvollständig: " + " ".join(fehlend))
    zahlungen = [z for z in zahlungen if z.ok]
    if not zahlungen:
        raise ValueError("Keine überweisbaren Rechnungen ausgewählt.")

    jetzt = (jetzt or dt.datetime.now()).replace(microsecond=0)
    modus = konfig.optionen.zeichensatz
    ag = konfig.auftraggeber
    msg_id = f"Z2P-{jetzt:%Y%m%d%H%M%S}-{secrets.token_hex(4).upper()}"

    gruppen: dict[dt.date, list[Zahlung]] = defaultdict(list)
    for z in zahlungen:
        z.ausfuehrung = ausfuehrungsdatum(z, konfig, jetzt.date(), festes_datum)
        gruppen[z.ausfuehrung].append(z)

    gesamt = sum((z.betrag.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) for z in zahlungen), Decimal("0"))

    doc = etree.Element(f"{{{NS}}}Document", nsmap={None: NS})
    root = _el(doc, "CstmrCdtTrfInitn")
    kopf = _el(root, "GrpHdr")
    _el(kopf, "MsgId", msg_id)
    _el(kopf, "CreDtTm", jetzt.isoformat())
    _el(kopf, "NbOfTxs", str(len(zahlungen)))
    _el(kopf, "CtrlSum", _betrag(gesamt))
    _el(_el(kopf, "InitgPty"), "Nm", bereinigen(ag.name, 70, modus))

    for nr, (tag, posten) in enumerate(sorted(gruppen.items()), start=1):
        summe = sum((z.betrag.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) for z in posten), Decimal("0"))
        pi = _el(root, "PmtInf")
        _el(pi, "PmtInfId", f"{msg_id}-{nr}"[:35])
        _el(pi, "PmtMtd", "TRF")
        _el(pi, "BtchBookg", "true" if konfig.optionen.sammelbuchung else "false")
        _el(pi, "NbOfTxs", str(len(posten)))
        _el(pi, "CtrlSum", _betrag(summe))
        _el(_el(_el(pi, "PmtTpInf"), "SvcLvl"), "Cd", "SEPA")
        _el(_el(pi, "ReqdExctnDt"), "Dt", tag.isoformat())
        dbtr = _el(pi, "Dbtr")
        _el(dbtr, "Nm", bereinigen(ag.name, 70, modus))
        if konfig.optionen.auftraggeberadresse:
            _adresse(dbtr, ag.strasse, ag.plz, ag.ort, ag.land, modus)
        _el(_el(_el(pi, "DbtrAcct"), "Id"), "IBAN", ag.iban.replace(" ", "").upper())
        fi = _el(_el(pi, "DbtrAgt"), "FinInstnId")
        if ag.bic:
            _el(fi, "BICFI", ag.bic.replace(" ", "").upper())
        else:
            _el(_el(fi, "Othr"), "Id", "NOTPROVIDED")
        _el(pi, "ChrgBr", "SLEV")

        for z in posten:
            tx = _el(pi, "CdtTrfTxInf")
            pid = _el(tx, "PmtId")
            _el(pid, "EndToEndId", referenz(z.rechnungsnummer))
            _el(_el(tx, "Amt"), "InstdAmt", _betrag(z.betrag), Ccy="EUR")
            if z.bic:
                _el(_el(_el(tx, "CdtrAgt"), "FinInstnId"), "BICFI", z.bic)
            cdtr = _el(tx, "Cdtr")
            name = bereinigen(z.empfaenger, 70, modus)
            if not name:
                raise ValueError(f"Name des Empfängers bei {z.quelle} enthält keine im SEPA-Zeichensatz zulässigen Zeichen.")
            _el(cdtr, "Nm", name)
            if konfig.optionen.empfaengeradresse and z.adresse:
                a = z.adresse
                _adresse(cdtr, a.get("strasse"), a.get("plz"), a.get("ort"), a.get("land"), modus)
            _el(_el(_el(tx, "CdtrAcct"), "Id"), "IBAN", z.iban)
            rmt = _el(tx, "RmtInf")
            if z.rf_referenz and z.verwendungszweck == z.zahlungsreferenz:
                # Strukturierte Gläubigerreferenz (ISO 11649) statt Freitext. Nach DK entweder
                # <Strd> oder <Ustrd>, nie beides; die Skonto-Notiz entfällt deshalb hier.
                ref = _el(_el(rmt, "Strd"), "CdtrRefInf")
                _el(_el(_el(ref, "Tp"), "CdOrPrtry"), "Cd", "SCOR")
                _el(ref, "Ref", z.rf_referenz)
            else:
                text = z.verwendungszweck or "Rechnung"
                if z.skonto_anwenden and z.skonto_abzug > 0:
                    zusatz = " abzgl. " + f"{z.skonto_abzug:.2f}".replace(".", ",") + " Skonto"
                    if len(text) + len(zusatz) <= 140:
                        text += zusatz
                _el(rmt, "Ustrd", bereinigen(text, 140, modus) or "Rechnung")

    xml = etree.tostring(doc, xml_declaration=True, encoding="UTF-8", pretty_print=True)
    fehler = validieren(xml, jetzt.date())
    if fehler:
        raise ValueError("Erzeugte Datei verletzt das DK-Schema bzw. die DK-Regeln für pain.001.001.09: " + "; ".join(fehler))
    return xml, msg_id
