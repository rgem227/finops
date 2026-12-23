from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent

a = Analysis(
    [str(ROOT / "run_finops.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "finops" / "ui" / "icons"), "finops/ui/icons"),
        (str(ROOT / "finops" / "ui" / "help_images"), "finops/ui/help_images"),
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
    [],
    exclude_binaries=True,
    name="FinOps",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "finops" / "ui" / "icons" / "app_logo.ico"),
    version=str(ROOT / "packaging" / "version_info.txt"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="FinOps",
)
