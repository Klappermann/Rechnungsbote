"""Deutsche Darstellung von Datum und Beträgen (TT.MM.JJJJ, 1.234,56)."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal, InvalidOperation


def betrag_de(wert) -> str:
    """1234.5 / "1234.50" / Decimal -> "1.234,50". Leere Werte bleiben leer."""
    if wert is None or wert == "":
        return ""
    try:
        d = Decimal(str(wert))
    except InvalidOperation:
        return str(wert)
    s = f"{d:,.2f}"  # 1,234.50
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def betrag_lesen(text: str) -> Decimal:
    """Liest "1.234,56", "1234,56" oder "1234.56". Wirft InvalidOperation bei Unsinn."""
    s = (text or "").strip().replace(" ", "").replace(" ", "").replace("€", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    return Decimal(s)


def _als_datum(wert):
    if wert is None or wert == "":
        return None
    if isinstance(wert, (dt.date, dt.datetime)):
        return wert
    try:
        return dt.datetime.fromisoformat(str(wert))
    except ValueError:
        return None


def datum_de(wert) -> str:
    """ISO-Datum oder -Zeitstempel -> "TT.MM.JJJJ"."""
    d = _als_datum(wert)
    return d.strftime("%d.%m.%Y") if d else (wert or "")


def zeit_de(wert) -> str:
    """ISO-Zeitstempel -> "TT.MM.JJJJ HH:MM"."""
    d = _als_datum(wert)
    if not d:
        return wert or ""
    if not isinstance(d, dt.datetime):
        return d.strftime("%d.%m.%Y")
    return d.strftime("%d.%m.%Y %H:%M")
