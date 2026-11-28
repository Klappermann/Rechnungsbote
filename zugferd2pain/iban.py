"""IBAN- und BIC-Prüfung."""
import re

IBAN_LAENGEN = {
    "AD": 24, "AT": 20, "BE": 16, "BG": 22, "CH": 21, "CY": 28, "CZ": 24, "DE": 22,
    "DK": 18, "EE": 20, "ES": 24, "FI": 18, "FR": 27, "GB": 22, "GI": 23, "GR": 27,
    "HR": 21, "HU": 28, "IE": 22, "IS": 26, "IT": 27, "LI": 21, "LT": 20, "LU": 20,
    "LV": 21, "MC": 27, "MT": 31, "NL": 18, "NO": 15, "PL": 28, "PT": 25, "RO": 24,
    "SE": 24, "SI": 19, "SK": 24, "SM": 27, "VA": 22,
}


def iban_normalisieren(iban: str) -> str:
    return re.sub(r"\s+", "", iban or "").upper()


def iban_gueltig(iban: str) -> bool:
    iban = iban_normalisieren(iban)
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{1,30}", iban):
        return False
    laenge = IBAN_LAENGEN.get(iban[:2])
    if laenge and len(iban) != laenge:
        return False
    umgestellt = iban[4:] + iban[:4]
    zahl = "".join(str(int(c, 36)) for c in umgestellt)
    return int(zahl) % 97 == 1


def iban_im_sepa_raum(iban: str) -> bool:
    return iban_normalisieren(iban)[:2] in IBAN_LAENGEN


def bic_gueltig(bic: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]{6}[A-Z2-9][A-NP-Z0-9]([A-Z0-9]{3})?", (bic or "").upper()))
