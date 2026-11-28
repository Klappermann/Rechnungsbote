"""Skonto-Konditionen aus Rechnungen erkennen.

Unterstützt:
- XRechnung-Konvention in den Zahlungsbedingungen:
  ``#SKONTO#TAGE=14#PROZENT=2.00#`` (optional ``BASISBETRAG=123.45#``)
- ZUGFeRD EXTENDED: ``ram:ApplicableTradePaymentDiscountTerms`` (wird in invoice.py gelesen)
- Freitext wie „3% Skonto innerhalb 10 Tagen bis 15.03.2018“ (heuristisch, als solcher markiert)
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

QUELLE_XRECHNUNG = "XRechnung-Skontoangabe"
QUELLE_STRUKTUR = "strukturierte Skontoangabe"
QUELLE_FREITEXT = "aus dem Freitext erkannt, bitte prüfen"


@dataclass
class Skonto:
    prozent: Decimal
    tage: int | None
    frist: dt.date | None
    basis: Decimal | None
    quelle: str
    betrag_fest: Decimal | None = None  # bei EXTENDED: ActualDiscountAmount

    def abzug(self, voller_betrag: Decimal) -> Decimal:
        if self.betrag_fest is not None:
            return self.betrag_fest.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        basis = self.basis if self.basis is not None else voller_betrag
        return (basis * self.prozent / Decimal(100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def beschreibung(self) -> str:
        teile = [f"{_de(self.prozent)} % Skonto"]
        if self.frist:
            teile.append(f"bis {self.frist:%d.%m.%Y}")
        elif self.tage:
            teile.append(f"innerhalb {self.tage} Tagen")
        return " ".join(teile)


def _de(d: Decimal) -> str:
    s = f"{d.normalize():f}" if d == d.to_integral() else f"{d:.2f}"
    return s.replace(".", ",")


def _dezimal(s: str | None) -> Decimal | None:
    if not s:
        return None
    try:
        return Decimal(s.replace(",", "."))
    except InvalidOperation:
        return None


def _frist(rechnungsdatum: dt.date | None, tage: int | None) -> dt.date | None:
    if rechnungsdatum and tage is not None:
        return rechnungsdatum + dt.timedelta(days=tage)
    return None


_XR = re.compile(
    r"#SKONTO#TAGE=(\d+)#PROZENT=(\d+(?:\.\d+)?)#(?:BASISBETRAG=(-?\d+(?:\.\d+)?)#)?", re.IGNORECASE
)


def aus_xrechnung_text(text: str, rechnungsdatum: dt.date | None) -> list[Skonto]:
    ergebnis = []
    for m in _XR.finditer(text or ""):
        tage = int(m.group(1))
        ergebnis.append(
            Skonto(
                prozent=Decimal(m.group(2)),
                tage=tage,
                frist=_frist(rechnungsdatum, tage),
                basis=_dezimal(m.group(3)),
                quelle=QUELLE_XRECHNUNG,
            )
        )
    return ergebnis


_PROZENT = re.compile(r"(?<![\d.,])(\d{1,2}(?:[.,]\d{1,3})?)\s*%")
_TAGE = re.compile(r"(\d{1,3})\s*(?:Kalender)?Tag", re.IGNORECASE)
_DATUM = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})")


def aus_freitext(text: str, rechnungsdatum: dt.date | None) -> list[Skonto]:
    """Heuristik für Sätze wie „2 % Skonto bei Zahlung innerhalb von 8 Tagen“."""
    if not text or "skonto" not in text.lower() or "#SKONTO#" in text.upper():
        return []
    # Abschnitte enden nach „Skonto“ bzw. „ohne Abzug“ oder an Satzzeichen; so werden auch Staffeln wie
    # „Bis zum 14.02. 2 % Skonto Bis zum 01.03. 1,5 % Skonto Bis zum 31.03. ohne Abzug“ getrennt.
    abschnitte = [a for a in re.split(r"(?<=Skonto)|(?<=Abzug)|[;\n|]|,(?!\d)", text, flags=re.IGNORECASE)
                  if a.strip()]
    ergebnis = []
    for i, abschnitt in enumerate(abschnitte):
        if "skonto" not in abschnitt.lower():
            continue
        prozent = _PROZENT.search(abschnitt)
        if not prozent:
            continue
        # Frist steht meist im selben Abschnitt, manchmal im nächsten.
        suchbereich = abschnitt
        if not (_TAGE.search(abschnitt) or _DATUM.search(abschnitt)) and i + 1 < len(abschnitte):
            folgend = abschnitte[i + 1].lower()
            if "netto" not in folgend and "skonto" not in folgend and "abzug" not in folgend:
                suchbereich += " " + abschnitte[i + 1]
        tage_m = _TAGE.search(suchbereich)
        datum_m = _DATUM.search(suchbereich)
        tage = int(tage_m.group(1)) if tage_m else None
        frist = None
        if datum_m:
            try:
                frist = dt.date(int(datum_m.group(3)), int(datum_m.group(2)), int(datum_m.group(1)))
            except ValueError:
                frist = None
        frist = frist or _frist(rechnungsdatum, tage)
        if frist is None:
            continue
        ergebnis.append(
            Skonto(prozent=_dezimal(prozent.group(1)), tage=tage, frist=frist, basis=None, quelle=QUELLE_FREITEXT)
        )
    return ergebnis


def bestes(kandidaten: list[Skonto], heute: dt.date) -> tuple[Skonto | None, list[Skonto]]:
    """Liefert (höchstes noch gültiges Skonto, abgelaufene Skonti)."""
    gueltig = [s for s in kandidaten if s.frist and s.frist >= heute and s.prozent > 0]
    abgelaufen = [s for s in kandidaten if s.frist and s.frist < heute and s.prozent > 0]
    if not gueltig:
        return None, abgelaufen
    return max(gueltig, key=lambda s: (s.prozent, -(s.frist - heute).days)), abgelaufen
