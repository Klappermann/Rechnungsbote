"""Wertet einen ScanCode-Bericht (JSON) aus und vergleicht die Funde mit tools/scancode_erwartet.txt.

Aufruf:

    python tools/scancode_auswerten.py quelltext scancode-quelltext.json
    python tools/scancode_auswerten.py pakete    scancode-pakete.json

Die Übersicht geht als Markdown nach stdout (in der GitHub Action in die Zusammenfassung des Laufs).
Endet mit Fehler, wenn eine Datei eine Lizenz enthält, die für sie nicht erwartet ist. Dann bitte
die Fundstelle ansehen: ist sie unbedenklich, in tools/scancode_erwartet.txt mit Begründung
eintragen, sonst das Problem beheben (bzw. bei Fremdpaketen erst klären, wie es weitergeht).
"""
from __future__ import annotations

import fnmatch
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ERWARTET = Path(__file__).resolve().parent / "scancode_erwartet.txt"
SCHLUESSEL = re.compile(r"[A-Za-z0-9.+-]+")
OPERATOREN = {"AND", "OR", "WITH"}


def erwartungen(bereich: str) -> list[tuple[str, set[str]]]:
    """(Pfadmuster, erlaubte Lizenzschlüssel) für den Bereich [quelltext] oder [pakete]."""
    regeln, aktuell = [], None
    for zeile in ERWARTET.read_text("utf-8").splitlines():
        zeile = zeile.split("#", 1)[0].strip()
        if not zeile:
            continue
        if zeile.startswith("[") and zeile.endswith("]"):
            aktuell = zeile[1:-1]
        elif aktuell == bereich:
            muster, _, lizenzen = zeile.partition(":")
            regeln.append((muster.strip(), set(lizenzen.split())))
    return regeln


def schluessel(ausdruck: str) -> set[str]:
    return {s for s in SCHLUESSEL.findall(ausdruck) if s not in OPERATOREN}


def main() -> int:
    if len(sys.argv) != 3 or sys.argv[1] not in ("quelltext", "pakete"):
        print(__doc__)
        return 2
    bereich, bericht = sys.argv[1], json.loads(Path(sys.argv[2]).read_text("utf-8"))
    regeln = erwartungen(bereich)

    unerwartet: list[tuple[str, str]] = []
    gesamt: dict[str, set[str]] = defaultdict(set)
    urheber: dict[str, set[str]] = defaultdict(set)
    for datei in bericht["files"]:
        if datei.get("type") != "file":
            continue
        pfad = datei["path"]
        ausdruck = datei.get("detected_license_expression_spdx") or ""
        gruppe = pfad.split("/", 1)[0] if bereich == "pakete" else "Repository"
        for k in schluessel(ausdruck):
            gesamt[k].add(gruppe)
        for c in datei.get("holders", []):
            urheber[c["holder"]].add(pfad)
        erlaubt: set[str] = set()
        for muster, lizenzen in regeln:
            if fnmatch.fnmatchcase(pfad, muster):
                erlaubt |= lizenzen
        if "*" in erlaubt:
            continue
        fremd = schluessel(ausdruck) - erlaubt
        if fremd:
            unerwartet.append((pfad, ", ".join(sorted(fremd))))

    titel = "Quelltext des Repositorys" if bereich == "quelltext" else "Mitgelieferte Python-Pakete"
    print(f"## ScanCode: {titel}\n")
    print("| Lizenz (SPDX) | gefunden in |\n|---|---|")
    for k in sorted(gesamt):
        print(f"| {k} | {', '.join(sorted(gesamt[k]))} |")
    if bereich == "quelltext":
        print("\n**Urheber laut Copyright-Vermerken**\n")
        for h in sorted(urheber):
            print(f"- {h}: {', '.join(sorted(urheber[h]))}")
    if unerwartet:
        print(f"\n### {len(unerwartet)} unerwartete Fundstellen\n")
        print("| Datei | nicht erwartete Lizenz |\n|---|---|")
        for pfad, fremd in unerwartet:
            print(f"| `{pfad}` | {fremd} |")
        print("\nBitte prüfen und dann beheben oder in `tools/scancode_erwartet.txt` begründet eintragen.")
        return 1
    print("\nKeine unerwarteten Lizenzen gefunden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
