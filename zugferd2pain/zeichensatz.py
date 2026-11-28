"""Texte auf den im SEPA-Zahlungsverkehr erlaubten Zeichensatz bringen."""
import re
import unicodedata

ERSETZUNGEN = {
    "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss",
    "&": "+", "€": "EUR", "–": "-", "—": "-", "„": "'", "“": "'", "”": "'", "‚": "'",
    "‘": "'", "’": "'", "\"": "'", "_": "-", "#": " ", ";": ",", "\n": " ", "\t": " ",
}

# Umsetzung der DK-Zusatzzeichen, wenn nur der EPC-Basiszeichensatz verwendet wird
# (DFÜ-Abkommen Anlage 3, Kap. 2.1, Spalte "Umsetzung gemäß EPC Best Practices").
EPC_ERSETZUNGEN = {"*": ".", "$": ".", "%": "."}

# EPC-Basiszeichensatz (SEPA Rulebook).
EPC = re.compile(r"[^A-Za-z0-9/\-?:().,'+ ]")
# Deutsche Kreditwirtschaft (DK) lässt zusätzlich Umlaute, ß, &, *, $ und % zu.
DK = re.compile(r"[^A-Za-z0-9/\-?:().,'+ ÄÖÜäöüß&*$%]")


def bereinigen(text: str, maxlaenge: int, modus: str = "epc") -> str:
    text = text or ""
    if modus == "dk":
        text = "".join(c if c in "ÄÖÜäöüß&" else ERSETZUNGEN.get(c, c) for c in text)
        muster = DK
    else:
        text = "".join(EPC_ERSETZUNGEN.get(c, ERSETZUNGEN.get(c, c)) for c in text)
        muster = EPC
    # Akzente entfernen (é -> e), übrige unerlaubte Zeichen durch Leerzeichen.
    text = "".join(
        c if not muster.match(c) else (unicodedata.normalize("NFKD", c).encode("ascii", "ignore").decode() or " ")
        for c in text
    )
    text = muster.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    # Kein "//" (EPC230-15, gilt für Referenzen; im Freitext unschädlich).
    text = re.sub(r"/{2,}", "/", text)
    return text[:maxlaenge].strip()


def referenz(text: str, maxlaenge: int = 35) -> str:
    """Für IDs wie EndToEndId: nur unkritische Zeichen, ohne Leerzeichen."""
    text = bereinigen(text, 200, "epc").replace(" ", "")
    text = re.sub(r"[^A-Za-z0-9/\-?:().,'+]", "", text)
    # Referenzen dürfen nicht mit "/" beginnen oder enden und kein "//" enthalten (DK Kap. 2.1).
    text = re.sub(r"/{2,}", "/", text).strip("/")
    return text[:maxlaenge].rstrip("/") or "NOTPROVIDED"
