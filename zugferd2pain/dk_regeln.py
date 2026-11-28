"""Regeln der DK-Spezifikation (DFÜ-Abkommen Anlage 3, Kapitel 2), die das DK-Schema
pain.001.001.09_GBIC_5.xsd nicht selbst prüft.

Das XSD wird für SEPA-Überweisung (SCT) und Echtzeitüberweisung (SCT Inst) gemeinsam
verwendet und lässt deshalb manches zu, was für SCT verboten ist. Außerdem kann ein XSD
keine Summen, Prüfziffern, Kalender oder Zeichenzahlen über mehrere Elemente prüfen.
"""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation
from functools import lru_cache

from lxml import etree

from .iban import iban_gueltig

NS = "urn:iso:std:iso:20022:tech:xsd:pain.001.001.09"
M = {"p": NS}

# Kap. 2.1 "Zeichensatz": Latin Character Set plus die DK-Zusatzzeichen
# (Umlaute, ß, &, *, $, %), die alle deutschen Kreditinstitute annehmen.
ZEICHEN_DK = re.compile(r"[A-Za-z0-9/\-?:().,'+ ÄÖÜäöüß&*$%]*")

# Kap. 2.1: Referenzen, Kennzeichnungen und Kennungen dürfen nicht mit "/" beginnen
# oder enden und kein "//" enthalten (EPC230-15).
REFERENZEN = ("MsgId", "PmtInfId", "InstrId", "EndToEndId", "Ref")

# Kap. 2.2.1.5 (Anmerkung zum Ausführungstermin): Banken müssen Aufträge nicht
# verarbeiten, die mehr als 15 Kalendertage vor dem Ausführungstag eingereicht werden.
MAX_VORLAUF_TAGE = 15


def _ostersonntag(jahr: int) -> dt.date:
    a, b, c = jahr % 19, jahr // 100, jahr % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    monat = (h + l - 7 * m + 114) // 31
    tag = (h + l - 7 * m + 114) % 31 + 1
    return dt.date(jahr, monat, tag)


@lru_cache(maxsize=None)
def target_feiertage(jahr: int) -> frozenset[dt.date]:
    """Tage, an denen TARGET2 geschlossen ist (zusätzlich zu Sa/So)."""
    ostern = _ostersonntag(jahr)
    return frozenset({
        dt.date(jahr, 1, 1),
        ostern - dt.timedelta(days=2),  # Karfreitag
        ostern + dt.timedelta(days=1),  # Ostermontag
        dt.date(jahr, 5, 1),
        dt.date(jahr, 12, 25),
        dt.date(jahr, 12, 26),
    })


def ist_target_geschaeftstag(tag: dt.date) -> bool:
    return tag.weekday() < 5 and tag not in target_feiertage(tag.year)


def _text(el) -> str:
    return el.text or ""


def _tag(el) -> str:
    return etree.QName(el).localname


def _summe(betraege) -> Decimal:
    s = Decimal("0")
    for b in betraege:
        try:
            s += Decimal(b)
        except InvalidOperation:
            pass
    return s


def pruefen(doc: etree._Element, heute: dt.date | None = None) -> list[str]:
    """Liefert Verstöße gegen DK-Regeln, die das XSD nicht abdeckt. Leer = in Ordnung."""
    fehler: list[str] = []

    # Kap. 2.1 Präfixe: nur der Standard-Namensraum ohne Präfix ist zulässig.
    for el in doc.iter():
        if isinstance(el.tag, str) and el.prefix:
            fehler.append(f"Namensraum-Präfix '{el.prefix}:' ist unzulässig.")
            break

    # Kap. 2.1 Textfelder und Zeichensatz
    for el in doc.iter():
        if not isinstance(el.tag, str) or len(el):
            continue
        t = _text(el)
        if t and not t.strip():
            fehler.append(f"<{_tag(el)}> enthält nur Leerzeichen.")
        if not ZEICHEN_DK.fullmatch(t):
            falsch = "".join(sorted({c for c in t if not ZEICHEN_DK.fullmatch(c)}))
            fehler.append(f"<{_tag(el)}> enthält unzulässige Zeichen: {falsch!r}.")
        for wert in el.attrib.values():
            if not ZEICHEN_DK.fullmatch(wert):
                fehler.append(f"Attribut an <{_tag(el)}> enthält unzulässige Zeichen.")

    # Kap. 2.1 Schrägstrich-Regel für Referenzen
    for name in REFERENZEN:
        for el in doc.iterfind(f".//p:{name}", M):
            t = _text(el)
            if t.startswith("/") or t.endswith("/") or "//" in t:
                fehler.append(f"<{name}> '{t}' darf nicht mit '/' beginnen oder enden und kein '//' enthalten.")

    # Kap. 2.1: NbOfTxs und CtrlSum sind maschinell zu prüfen.
    kopf = doc.find("p:CstmrCdtTrfInitn/p:GrpHdr", M)
    alle = doc.findall(".//p:CdtTrfTxInf", M)
    if kopf is not None:
        if kopf.findtext("p:NbOfTxs", namespaces=M) != str(len(alle)):
            fehler.append("GrpHdr/NbOfTxs stimmt nicht mit der Anzahl der Transaktionen überein.")
        summe = _summe(e.text for e in doc.iterfind(".//p:InstdAmt", M))
        if _summe([kopf.findtext("p:CtrlSum", "", M)]) != summe:
            fehler.append("GrpHdr/CtrlSum stimmt nicht mit der Summe der Beträge überein.")

    for pi in doc.iterfind(".//p:PmtInf", M):
        pid = pi.findtext("p:PmtInfId", "", M)
        txs = pi.findall("p:CdtTrfTxInf", M)
        if pi.findtext("p:NbOfTxs", namespaces=M) != str(len(txs)):
            fehler.append(f"PmtInf {pid}: NbOfTxs stimmt nicht.")
        if _summe([pi.findtext("p:CtrlSum", "", M)]) != _summe(t.findtext("p:Amt/p:InstdAmt", "", M) for t in txs):
            fehler.append(f"PmtInf {pid}: CtrlSum stimmt nicht.")

        # Kap. 2.2.1.5: Für SCT kein LclInstrm (nur SCT Inst) und kein Ausführungszeitpunkt DtTm.
        if pi.find(".//p:LclInstrm", M) is not None:
            fehler.append(f"PmtInf {pid}: <LclInstrm> ist bei SEPA-Überweisungen nicht zulässig.")
        if pi.find("p:ReqdExctnDt/p:DtTm", M) is not None:
            fehler.append(f"PmtInf {pid}: <ReqdExctnDt><DtTm> ist bei SEPA-Überweisungen nicht zulässig.")
        datum = pi.findtext("p:ReqdExctnDt/p:Dt", "", M)
        try:
            tag = dt.date.fromisoformat(datum)
        except ValueError:
            tag = None
        if tag and not ist_target_geschaeftstag(tag):
            fehler.append(f"PmtInf {pid}: Ausführungstag {tag:%d.%m.%Y} ist kein TARGET-Geschäftstag.")
        if tag and heute and tag < heute:
            fehler.append(f"PmtInf {pid}: Ausführungstag {tag:%d.%m.%Y} liegt in der Vergangenheit.")

        # Kap. 2.2.1.5/2.2.1.6: PmtTpInf, ChrgBr und UltmtDbtr nicht auf beiden Ebenen.
        for gruppe in ("PmtTpInf", "ChrgBr", "UltmtDbtr"):
            if pi.find(f"p:{gruppe}", M) is not None and any(t.find(f"p:{gruppe}", M) is not None for t in txs):
                fehler.append(f"PmtInf {pid}: <{gruppe}> darf nicht auf Sammler- und Transaktionsebene zugleich stehen.")
        for t in txs:
            if t.find("p:PmtTpInf/p:LclInstrm", M) is not None:
                fehler.append(f"PmtInf {pid}: <LclInstrm> ist bei SEPA-Überweisungen nicht zulässig.")
            if t.find("p:PmtTpInf/p:InstrPrty", M) is not None:
                fehler.append(f"PmtInf {pid}: <InstrPrty> ist nur auf Sammlerebene zulässig.")

    # Gültige IBAN (Prüfziffer), Kap. 2.2.1.5/2.2.1.6. Das XSD prüft nur das Muster.
    for el in doc.iterfind(".//p:IBAN", M):
        if not iban_gueltig(_text(el)):
            fehler.append(f"IBAN {_text(el)} ist ungültig (Prüfziffer oder Länge).")

    # Kap. 2.1/2.2.1.7 Verwendungszweck: entweder strukturiert oder unstrukturiert;
    # strukturiert höchstens 140 Zeichen einschließlich der inneren Tags.
    for rmt in doc.iterfind(".//p:RmtInf", M):
        strd = rmt.find("p:Strd", M)
        if strd is not None and rmt.find("p:Ustrd", M) is not None:
            fehler.append("Verwendungszweck: <Ustrd> und <Strd> dürfen nicht gemeinsam belegt sein.")
        if strd is not None:
            if strd.find("p:CdtrRefInf", M) is None:
                fehler.append("Strukturierter Verwendungszweck: nur <CdtrRefInf> ist zulässig.")
            if strukturiert_laenge(strd) > 140:
                fehler.append("Strukturierter Verwendungszweck ist länger als 140 Zeichen (inkl. Tags).")

    return fehler


def strukturiert_laenge(strd: etree._Element) -> int:
    """Zeichenzahl von <Strd> inklusive der inneren Tags, ohne <Strd></Strd> selbst."""
    innen = "".join(
        etree.tostring(kind, encoding="unicode", with_tail=False) for kind in strd
    )
    innen = re.sub(r'\s+xmlns(:\w+)?="[^"]*"', "", innen)
    innen = re.sub(r">\s+<", "><", innen)
    return len(innen)


def vorlauf_zu_lang(tag: dt.date, heute: dt.date) -> bool:
    return (tag - heute).days > MAX_VORLAUF_TAGE
