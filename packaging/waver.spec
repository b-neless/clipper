# PyInstaller recipe for Waver.exe. Built by .github/workflows/release.yml:
#   pyinstaller packaging/waver.spec --noconfirm --clean --distpath dist --workpath build
# Output: dist/Waver/Waver.exe plus its _internal folder. FFmpeg is added by the installer, not here.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "ui"), "ui"),
    (str(ROOT / "brand" / "tray-64.png"), "brand"),
    (str(ROOT / "brand" / "waver.ico"), "brand"),
]
build_info = ROOT / "app" / "_build.json"
if build_info.exists():
    datas.append((str(build_info), "app"))
datas += collect_data_files("webview")
for pkg in ("pythonnet", "clr_loader"):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass

binaries = collect_dynamic_libs("webview")
for pkg in ("clr_loader", "pythonnet", "pyaudiowpatch"):
    try:
        binaries += collect_dynamic_libs(pkg)
    except Exception:
        pass

hiddenimports = (collect_submodules("app")
                 + ["webview.platforms.winforms", "webview.platforms.edgechromium", "clr", "clr_loader",
                    "pystray._win32", "pyaudiowpatch", "psutil", "PIL.Image", "PIL.ImageDraw", "PIL.ImageFont"])

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "pytest", "IPython", "webview.platforms.gtk",
              "webview.platforms.qt", "webview.platforms.cocoa", "webview.platforms.android"],
    noarchive=False,
)
pyz = PYZ(a.pure)
version_file = ROOT / "packaging" / "version_info.txt"
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Waver",
    icon=str(ROOT / "brand" / "waver.ico"),
    version=str(version_file) if version_file.exists() else None,
    console=False,
    disable_windowed_traceback=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Waver", upx=False)
