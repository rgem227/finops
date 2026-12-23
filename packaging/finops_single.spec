import os
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent
updater_path = Path(os.environ["FINOPS_SINGLE_UPDATER"]).resolve()
if not updater_path.is_file():
    raise SystemExit("Missing single-file updater: %s" % updater_path)

a = Analysis(
    [str(ROOT / "run_finops.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "finops" / "ui" / "icons"), "finops/ui/icons"),
        (str(ROOT / "finops" / "ui" / "help_images"), "finops/ui/help_images"),
        (str(ROOT / "packaging" / "single_file_marker.txt"), "finops"),
        (str(updater_path), "finops/updater"),
    ],
    hiddenimports=[
        "PySide6.QtSvg",
        "PySide6.QtSvgWidgets",
        "openpyxl",
        "xlrd",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="FinOps",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "finops" / "ui" / "icons" / "app_logo.ico"),
    version=str(ROOT / "packaging" / "version_info.txt"),
)
