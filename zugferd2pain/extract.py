"""Eingebettetes Rechnungs-XML aus einer ZUGFeRD/Factur-X-PDF holen."""
from __future__ import annotations

import io

from lxml import etree
from pypdf import PdfReader
from pypdf.errors import DependencyError

# Übliche Dateinamen des eingebetteten XML, in dieser Reihenfolge bevorzugt.
BEKANNTE_NAMEN = [
    "factur-x.xml",          # ZUGFeRD 2.1+ / Factur-X
    "zugferd-invoice.xml",   # ZUGFeRD 2.0
    "ZUGFeRD-invoice.xml",   # ZUGFeRD 1.0
    "xrechnung.xml",         # XRechnung in ZUGFeRD-Container
]


class ExtraktionsFehler(Exception):
    pass


def _ist_rechnungs_xml(daten: bytes) -> bool:
    try:
        wurzel = etree.fromstring(daten, parser=_sicherer_parser())
    except etree.XMLSyntaxError:
        return False
    return etree.QName(wurzel).localname in {
        "CrossIndustryInvoice", "CrossIndustryDocument", "Invoice", "CreditNote"
    }


def _sicherer_parser() -> etree.XMLParser:
    # Keine externen Entitäten / kein Netzwerkzugriff beim Parsen fremder Dateien.
    return etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)


def xml_aus_pdf(pdf_daten: bytes) -> tuple[str, bytes]:
    """Liefert (Dateiname, XML-Bytes) des eingebetteten Rechnungs-XML."""
    try:
        reader = PdfReader(io.BytesIO(pdf_daten))
        if reader.is_encrypted:
            # Viele Banken/Portale verschlüsseln nur mit Besitzer-Passwort; das
            # Öffnen gelingt dann mit leerem Benutzer-Passwort.
            if not reader.decrypt(""):
                raise ExtraktionsFehler(
                    "Die PDF ist mit einem Passwort zum Öffnen geschützt. "
                    "Bitte ungeschützte Fassung verwenden."
                )
        anhaenge = reader.attachments  # {name: [bytes, ...]}
    except ExtraktionsFehler:
        raise
    except DependencyError as e:
        raise ExtraktionsFehler(
            "Die PDF ist verschlüsselt (AES), das Python-Paket „cryptography“ fehlt. "
            "Bitte start.bat neu ausführen oder „pip install -r requirements.txt“."
        ) from e
    except Exception as e:  # pypdf wirft je nach Defekt verschiedene Fehler
        raise ExtraktionsFehler(f"PDF konnte nicht gelesen werden: {e}") from e

    if not anhaenge:
        raise ExtraktionsFehler(
            "Die PDF enthält keine eingebetteten Dateien. "
            "Vermutlich ist es keine ZUGFeRD/Factur-X-Rechnung."
        )

    namen_klein = {n.lower(): n for n in anhaenge}
    for bekannt in BEKANNTE_NAMEN:
        original = namen_klein.get(bekannt.lower())
        if original and anhaenge[original]:
            return original, anhaenge[original][0]

    # Fallback: irgendeine XML-Datei, die wie eine Rechnung aussieht.
    for name, inhalte in anhaenge.items():
        for inhalt in inhalte:
            if name.lower().endswith(".xml") and _ist_rechnungs_xml(inhalt):
                return name, inhalt

    raise ExtraktionsFehler(
        "Kein Rechnungs-XML in der PDF gefunden. Eingebettete Dateien: "
        + ", ".join(anhaenge)
    )


def xml_aus_datei(dateiname: str, daten: bytes) -> tuple[str, bytes]:
    """PDF oder bereits reines XML (z. B. XRechnung) annehmen."""
    if daten[:5] == b"%PDF-" or dateiname.lower().endswith(".pdf"):
        return xml_aus_pdf(daten)
    if _ist_rechnungs_xml(daten):
        return dateiname, daten
    raise ExtraktionsFehler("Datei ist weder PDF noch erkanntes Rechnungs-XML.")
