"""Writes packaging/version_info.txt so Waver.exe shows its name, publisher and version in Windows."""

import sys
from pathlib import Path

version = sys.argv[1] if len(sys.argv) > 1 else "2.1.0"
parts = [int(p) for p in version.split(".")[:4]]
parts += [0] * (4 - len(parts))
t = tuple(parts)
text = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Waver'),
      StringStruct('FileDescription', 'Waver - Capture. Create. Connect.'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('InternalName', 'Waver'),
      StringStruct('LegalCopyright', 'Waver contributors'),
      StringStruct('OriginalFilename', 'Waver.exe'),
      StringStruct('ProductName', 'Waver'),
      StringStruct('ProductVersion', '{version}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
Path(__file__).with_name("version_info.txt").write_text(text, encoding="utf-8")
print("version info", version)
