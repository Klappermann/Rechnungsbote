"""Lizenzen der Abhängigkeiten prüfen, DRITTLIZENZEN.txt und SBOM für die rbote.exe erzeugen.

Aufruf (in der Umgebung, in der die Pakete aus requirements.txt installiert sind):

    python tools/lizenzen.py pakete                  Pakete, die im Programm landen (eins pro Zeile)
    python tools/lizenzen.py pruefen                 Lizenzen mit pip-licenses gegen die Freigabeliste prüfen
    python tools/lizenzen.py drittlizenzen DATEI     DRITTLIZENZEN.txt mit allen Lizenztexten schreiben
    python tools/lizenzen.py sbom DATEI              Stückliste (SBOM) im Format CycloneDX 1.6 (JSON) schreiben

Gezählt werden nur die Pakete, die das Programm wirklich braucht: requirements.txt samt allen
(auch indirekten) Abhängigkeiten, passend zum laufenden Betriebssystem. Werkzeuge wie pytest,
pip-licenses oder PyInstaller selbst gehören nicht dazu (der PyInstaller-Starter steckt zwar in
der exe, seine Lizenz kommt deshalb gesondert in DRITTLIZENZEN.txt).

Erlaubte Lizenzen stehen in tools/lizenzen_erlaubt.txt. Taucht eine andere auf, endet
`pruefen` mit Fehler. Dann bitte prüfen, ob die Lizenz mit MIT verträglich ist, und erst danach
die Freigabeliste ergänzen oder das Paket ersetzen.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import sysconfig
from importlib import metadata
from pathlib import Path

try:
    from packaging.requirements import Requirement
except ImportError:  # pragma: no cover - pip bringt packaging immer mit
    from pip._vendor.packaging.requirements import Requirement

QUELLE = Path(__file__).resolve().parent.parent
ANFORDERUNGEN = QUELLE / "requirements.txt"
ERLAUBT = QUELLE / "tools" / "lizenzen_erlaubt.txt"
TEXTE = QUELLE / "tools" / "drittlizenzen"
LIZENZDATEI = re.compile(r"(LICEN[CS]E|COPYING|NOTICE|AUTHORS)", re.IGNORECASE)

# Bestandteile, die nicht als Python-Paket installiert sind, aber mit im Programm stecken.
EIGENE_BESTANDTEILE = """\
Symbole der Weboberfläche
-------------------------
Das Zahnrad-Symbol (Einstellungen) in zugferd2pain/web.py stammt aus Lucide (https://lucide.dev,
Symbol "settings" in der bis 2025 verwendeten Form).

ISC License

Copyright (c) 2026 Lucide Icons and Contributors

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.


Schema für SEPA-Überweisungen
-----------------------------
zugferd2pain/schemas/pain.001.001.09_GBIC_5.xsd ist das Prüfschema (Technical Validation Subset)
der Deutschen Kreditwirtschaft (DK) für pain.001.001.09 nach Anlage 3 des DFÜ-Abkommens, das auf
ISO 20022 beruht. Es wird von der DK öffentlich bereitgestellt (https://www.ebics.de) und
unverändert mitgeliefert. Es unterliegt nicht der MIT-Lizenz des Rechnungsboten; die Rechte
liegen bei der Deutschen Kreditwirtschaft bzw. ISO.
"""


def _name(n: str) -> str:
    return re.sub(r"[-_.]+", "-", n).lower()


def pakete() -> list[metadata.Distribution]:
    """Alle installierten Pakete, die requirements.txt (direkt oder indirekt) verlangt."""
    offen: list[tuple[Requirement, frozenset[str]]] = []
    for zeile in ANFORDERUNGEN.read_text("utf-8").splitlines():
        zeile = zeile.split("#", 1)[0].strip()
        if zeile:
            offen.append((Requirement(zeile), frozenset({""})))
    gefunden: dict[str, metadata.Distribution] = {}
    extras_gesehen: dict[str, set[str]] = {}
    while offen:
        anf, extras_des_aufrufers = offen.pop()
        if anf.marker and not any(anf.marker.evaluate({"extra": e}) for e in extras_des_aufrufers):
            continue
        name = _name(anf.name)
        neue_extras = set(anf.extras) - extras_gesehen.setdefault(name, set())
        if name in gefunden and not neue_extras:
            continue
        try:
            dist = gefunden.get(name) or metadata.distribution(anf.name)
        except metadata.PackageNotFoundError:
            sys.exit(f"Paket {anf.name} ist nicht installiert. Bitte zuerst: pip install -r requirements.txt")
        gefunden[name] = dist
        extras_gesehen[name] |= set(anf.extras)
        aktiv = frozenset({""} | extras_gesehen[name])
        for unter in dist.requires or []:
            offen.append((Requirement(unter), aktiv))
    return sorted(gefunden.values(), key=lambda d: _name(d.metadata["Name"]))


def erlaubte_lizenzen() -> list[str]:
    zeilen = (z.strip() for z in ERLAUBT.read_text("utf-8").splitlines())
    return [z for z in zeilen if z and not z.startswith("#")]


def pruefen() -> int:
    namen = [d.metadata["Name"] for d in pakete()]
    befehl = [sys.executable, "-m", "piplicenses", "--from=mixed", "--format=markdown",
              "--packages", *namen, "--allow-only", ";".join(erlaubte_lizenzen())]
    ergebnis = subprocess.run(befehl)
    if ergebnis.returncode:
        print("\nLizenzprüfung fehlgeschlagen: mindestens eine Lizenz steht nicht in "
              "tools/lizenzen_erlaubt.txt (siehe Meldung oben).")
    else:
        print(f"\nLizenzprüfung bestanden: {len(namen)} Pakete, alle Lizenzen freigegeben.")
    return ergebnis.returncode


def _lizenz_kurz(dist: metadata.Distribution) -> str:
    m = dist.metadata
    if m.get("License-Expression"):
        return m["License-Expression"]
    klassen = [k.split(" :: ")[-1] for k in m.get_all("Classifier") or [] if k.startswith("License ::")]
    if klassen:
        return "; ".join(klassen)
    lizenz = (m.get("License") or "").strip()
    return lizenz if lizenz and "\n" not in lizenz else "siehe Lizenztext"


def _lizenztexte(dist: metadata.Distribution) -> list[tuple[str, str]]:
    texte = []
    for datei in dist.files or []:
        teile = Path(str(datei)).parts
        if teile and teile[0].endswith(".dist-info") and LIZENZDATEI.search(teile[-1]):
            pfad = Path(str(dist.locate_file(datei)))
            if pfad.is_file():
                texte.append(("/".join(teile[1:]), pfad.read_text("utf-8", errors="replace").strip()))
    return sorted(texte)


def _sbom_liste(dist: metadata.Distribution) -> str:
    """Bestandteile laut mitgelieferter SBOM (z. B. die Rust-Bibliotheken in cryptography)."""
    zeilen = []
    for datei in dist.files or []:
        teile = Path(str(datei)).parts
        if teile and teile[0].endswith(".dist-info") and teile[-1].endswith(".cyclonedx.json"):
            daten = json.loads(Path(str(dist.locate_file(datei))).read_text("utf-8"))
            for k in daten.get("components", []):
                lizenzen = " / ".join(l.get("expression") or l.get("license", {}).get("id", "?")
                                      for l in k.get("licenses", []))
                zeilen.append(f"  {k.get('name', '?'):<34} {k.get('version', ''):<10} {lizenzen}")
    if not zeilen:
        return ""
    return ("Eingebaute Bestandteile laut Stückliste (SBOM) des Pakets; es gelten die oben\n"
            "stehenden Lizenztexte bzw. die Standardtexte der genannten Lizenzen:\n\n" + "\n".join(sorted(zeilen)))


# Bibliotheken, die Pakete fest in ihre Binärdateien einbauen und deren Lizenz mehr verlangt,
# als in den Lizenzdateien des Pakets steht.
EINGEBAUT = {
    "lxml": ("Die Binärpakete von lxml enthalten fest eingebaut zlib, libiconv, libxml2, libxslt und\n"
             "libexslt (siehe Lizenzübersicht von lxml oben). libiconv steht unter der GNU Lesser General\n"
             "Public License 2.1, deren Text hier folgt. Den Quelltext von libiconv gibt es unter\n"
             "https://www.gnu.org/software/libiconv/, den von lxml samt Bauanleitung unter\n"
             "https://github.com/lxml/lxml. lxml liegt im Programmordner als eigene Dateien vor\n"
             "(_internal\\lxml) und kann durch eine selbst gebaute Fassung ersetzt werden.",
             "LGPL-2.1.txt"),
}


def _python_lizenz() -> str:
    for ordner in (sys.base_prefix, sysconfig.get_paths()["stdlib"]):
        for name in ("LICENSE.txt", "LICENSE"):
            pfad = Path(ordner) / name
            if pfad.is_file():
                return pfad.read_text("utf-8", errors="replace").strip()
    return "Lizenztext nicht gefunden, siehe https://docs.python.org/3/license.html"


def _abschnitt(titel: str, inhalt: str) -> str:
    return f"{'=' * 78}\n{titel}\n{'=' * 78}\n\n{inhalt.strip()}\n\n"


def drittlizenzen(ziel: Path) -> int:
    liste = pakete()
    version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    kopf = ("Rechnungsbote - Lizenzen der mitgelieferten Fremdbestandteile\n\n"
            "Der Rechnungsbote selbst steht unter der MIT-Lizenz (LICENSE.txt). Die rbote.exe enthält\n"
            "außerdem den Python-Interpreter, die unten aufgeführten Python-Pakete und den Starter von\n"
            "PyInstaller. Deren Lizenzen verlangen, dass ihre Lizenztexte mitgeliefert werden; das\n"
            "geschieht mit dieser Datei. Sie wird beim Bauen automatisch erzeugt (tools/lizenzen.py).\n\n"
            "Übersicht\n---------\n")
    zeilen = [f"  {'Python':<22} {version:<12} PSF-2.0"]
    zeilen += [f"  {d.metadata['Name']:<22} {d.version:<12} {_lizenz_kurz(d)}" for d in liste]
    try:
        pyi = metadata.distribution("pyinstaller")
        zeilen.append(f"  {'PyInstaller (Starter)':<22} {pyi.version:<12} GPL-2.0-or-later WITH Bootloader-exception")
    except metadata.PackageNotFoundError:
        pyi = None
    teile = [kopf + "\n".join(zeilen) + "\n\n"]
    teile.append(_abschnitt(f"Python {version}", _python_lizenz()))
    for d in liste:
        texte = _lizenztexte(d) or [("", "Kein Lizenztext im Paket enthalten. Lizenz laut Paketangaben: "
                                         + _lizenz_kurz(d))]
        inhalt = "\n\n".join((f"--- {n} ---\n\n{t}" if n else t) for n, t in texte)
        if sbom := _sbom_liste(d):
            inhalt += "\n\n" + sbom
        if (eingebaut := EINGEBAUT.get(_name(d.metadata["Name"]))):
            hinweis, textdatei = eingebaut
            inhalt += f"\n\n--- Eingebaute Bibliotheken ---\n\n{hinweis}\n\n" + (TEXTE / textdatei).read_text("utf-8")
        teile.append(_abschnitt(f"{d.metadata['Name']} {d.version} ({_lizenz_kurz(d)})", inhalt))
    if pyi:
        texte = _lizenztexte(pyi)
        teile.append(_abschnitt(f"PyInstaller {pyi.version} (nur der Starter der exe)",
                                "\n\n".join(t for _, t in texte) or "GPL-2.0-or-later mit Bootloader-Ausnahme"))
    teile.append(_abschnitt("Weitere Bestandteile", EIGENE_BESTANDTEILE))
    ziel.write_text("".join(teile).replace("\r\n", "\n"), "utf-8", newline="\r\n")
    print(f"{ziel} geschrieben ({len(liste)} Pakete).")
    return 0


def _cdx_lizenzen(ausdruck: str) -> list[dict]:
    """CycloneDX-Lizenzangabe: SPDX-Ausdruck, wenn es einer ist, sonst als Name."""
    if re.fullmatch(r"[A-Za-z0-9.+-]+(?: (?:AND|OR|WITH) [A-Za-z0-9.+-]+)*", ausdruck) and " " in ausdruck:
        return [{"expression": ausdruck}]
    if re.fullmatch(r"[A-Za-z0-9.+-]+", ausdruck) and not ausdruck.endswith("License"):
        return [{"license": {"id": ausdruck}}]
    return [{"license": {"name": ausdruck}}]


def _sbom_bestandteile(dist: metadata.Distribution) -> list[dict]:
    """Die in einem Paket eingebauten Bestandteile laut seiner eigenen CycloneDX-SBOM."""
    teile = []
    for datei in dist.files or []:
        p = Path(str(datei)).parts
        if p and p[0].endswith(".dist-info") and p[-1].endswith(".cyclonedx.json"):
            daten = json.loads(Path(str(dist.locate_file(datei))).read_text("utf-8"))
            for k in daten.get("components", []):
                eintrag = {"type": k.get("type", "library"), "name": k.get("name", "?"),
                           "version": k.get("version", "")}
                if k.get("licenses"):
                    eintrag["licenses"] = k["licenses"]
                if k.get("purl", "").startswith("pkg:cargo/") and "download_url=file" not in k["purl"]:
                    eintrag["purl"] = k["purl"]
                teile.append(eintrag)
    return teile


def _lxml_bibliotheken() -> list[dict]:
    """Die in die Binärpakete von lxml fest eingebauten C-Bibliotheken (siehe LICENSES.txt von lxml)."""
    try:
        from lxml import etree
        xml = ".".join(map(str, etree.LIBXML_VERSION))
        xslt = ".".join(map(str, etree.LIBXSLT_VERSION))
    except ImportError:
        xml = xslt = ""
    return [{"type": "library", "name": n, **({"version": v} if v else {}), "licenses": [{"license": {"id": l}}]}
            for n, v, l in (("libxml2", xml, "MIT"), ("libxslt", xslt, "MIT"), ("libexslt", xslt, "MIT"),
                            ("libiconv", "", "LGPL-2.1-only"), ("zlib", "", "Zlib"))]


def sbom(ziel: Path) -> int:
    """Stückliste aller Bestandteile der exe (CycloneDX 1.6, JSON)."""
    import datetime
    import uuid
    sys.path.insert(0, str(QUELLE))
    from zugferd2pain import __version__ as version

    py = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    bestandteile = [{"type": "platform", "bom-ref": "python", "name": "CPython", "version": py,
                     "licenses": [{"license": {"id": "PSF-2.0"}}],
                     "purl": f"pkg:generic/cpython@{py}"}]
    for d in pakete():
        name = d.metadata["Name"]
        eintrag = {"type": "library", "bom-ref": f"pypi:{_name(name)}", "name": name, "version": d.version,
                   "purl": f"pkg:pypi/{_name(name)}@{d.version}", "licenses": _cdx_lizenzen(_lizenz_kurz(d))}
        if _name(name) == "lxml":
            eintrag["components"] = _lxml_bibliotheken()
        if eingebaut := _sbom_bestandteile(d):
            eintrag["components"] = eingebaut
        bestandteile.append(eintrag)
    try:
        pyi = metadata.distribution("pyinstaller")
        bestandteile.append({"type": "library", "bom-ref": "pypi:pyinstaller", "name": "PyInstaller (Starter)",
                             "version": pyi.version, "purl": f"pkg:pypi/pyinstaller@{pyi.version}",
                             "licenses": [{"expression": "GPL-2.0-or-later WITH Bootloader-exception"}]})
    except metadata.PackageNotFoundError:
        pass
    bom = {
        "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "metadata": {
            "timestamp": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tools": {"components": [{"type": "application", "name": "tools/lizenzen.py (Rechnungsbote)"}]},
            "component": {"type": "application", "bom-ref": "rechnungsbote", "name": "Rechnungsbote",
                          "version": version, "licenses": [{"license": {"id": "MIT"}}],
                          "externalReferences": [{"type": "vcs",
                                                  "url": "https://github.com/Klappermann/Rechnungsbote"}]},
        },
        "components": bestandteile,
        "dependencies": [{"ref": "rechnungsbote", "dependsOn": [b["bom-ref"] for b in bestandteile]}],
    }
    ziel.write_text(json.dumps(bom, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(f"{ziel} geschrieben ({len(bestandteile)} Bestandteile).")
    return 0


def main() -> int:
    befehl = sys.argv[1] if len(sys.argv) > 1 else ""
    if befehl == "pakete":
        print("\n".join(d.metadata["Name"] for d in pakete()))
        return 0
    if befehl == "pruefen":
        return pruefen()
    if befehl == "drittlizenzen" and len(sys.argv) == 3:
        return drittlizenzen(Path(sys.argv[2]))
    if befehl == "sbom" and len(sys.argv) == 3:
        return sbom(Path(sys.argv[2]))
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
