"""ZUGFeRD/Factur-X/XRechnung -> pain.001.001.09 (SEPA-Überweisung)."""
import datetime as dt

from .extract import ExtraktionsFehler, xml_aus_datei
from .invoice import Zahlung, rechnung_lesen

__version__ = "0.8.0"


def datei_lesen(dateiname: str, daten: bytes, heute: dt.date | None = None) -> Zahlung:
    """Eine hochgeladene PDF/XML-Datei in eine Zahlung umwandeln (mit Fehlern/Hinweisen)."""
    try:
        _, xml = xml_aus_datei(dateiname, daten)
    except ExtraktionsFehler as e:
        z = Zahlung(quelle=dateiname)
        z.fehler.append(str(e))
        return z
    return rechnung_lesen(dateiname, xml, heute=heute)


def duplikate_markieren(zahlungen: list[Zahlung]) -> None:
    """Gleiche Rechnung mehrfach im selben Stapel: die zweite muss bestätigt werden."""
    from .historie import lieferanten_schluessel

    gesehen: dict[tuple, str] = {}
    for z in zahlungen:
        if not (z.ok or z.nur_iban_fehlt):
            continue
        schluessel = (lieferanten_schluessel(z), z.rechnungsnummer, z.betrag_voll)
        if schluessel in gesehen:
            z.bestaetigen.append(f"Mögliche Doppelzahlung: gleiche Rechnung wie in {gesehen[schluessel]}.")
        else:
            gesehen[schluessel] = z.quelle
