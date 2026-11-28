# PyInstaller-Bauanleitung für rbote.exe (Rechnungsbote).
# Bauen (unter Windows):  python tools/version_info.py && pyinstaller --noconfirm rbote.spec
# Ergebnis: dist/Rechnungsbote/rbote.exe samt Unterordner _internal
import os

a = Analysis(
    ["rbote.py"],
    pathex=["."],
    datas=[("zugferd2pain/schemas/*.xsd", "zugferd2pain/schemas")],  # DK-Schema für die Prüfung der pain.001
    hiddenimports=["waitress"],
    excludes=["tkinter", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="rbote",
    console=True,  # Konsolenprogramm: Kommandozeile und Passwortabfrage funktionieren
    upx=False,     # ohne UPX: weniger Fehlalarme von Virenscannern
    version="version_info.txt" if os.path.exists("version_info.txt") else None,  # tools/version_info.py
)
coll = COLLECT(exe, a.binaries, a.datas, name="Rechnungsbote", upx=False)
