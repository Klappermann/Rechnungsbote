"""Schreibt version_info.txt (Dateieigenschaften der rbote.exe) aus zugferd2pain.__version__."""
import re
from pathlib import Path

wurzel = Path(__file__).resolve().parent.parent
version = re.search(r'__version__ = "([^"]+)"', (wurzel / "zugferd2pain" / "__init__.py").read_text("utf-8")).group(1)
zahlen = tuple(int(x) for x in (version.split(".") + ["0"] * 4)[:4])
(wurzel / "version_info.txt").write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={zahlen}, prodvers={zahlen}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0),
  kids=[
    StringFileInfo([StringTable('040704b0', [
      StringStruct('ProductName', 'Rechnungsbote'),
      StringStruct('FileDescription', 'Rechnungsbote: E-Rechnungen in SEPA-Überweisungen umwandeln'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('ProductVersion', '{version}'),
      StringStruct('OriginalFilename', 'rbote.exe'),
      StringStruct('InternalName', 'rbote')])]),
    VarFileInfo([VarStruct('Translation', [0x0407, 1200])])
  ]
)
""", encoding="utf-8")
print(f"version_info.txt für {version} geschrieben")
