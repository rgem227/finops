from __future__ import annotations

import os
import json
import sys
from pathlib import Path


APP_NAME = "财务运营分析系统"
APP_VERSION = "0.2.5"

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def config_dir() -> Path:
    raw = os.environ.get("FINOPS_CONFIG_DIR")
    if raw:
        return Path(raw).expanduser().resolve()
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "FinOps"
    return Path.home() / ".config" / "FinOps"


def location_file() -> Path:
    return config_dir() / "location.json"


def configured_data_dir():
    path = location_file()
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get("data_dir")
    except Exception:
        return None
    return Path(value).expanduser().resolve() if value else None


def set_data_dir(path) -> Path:
    target = Path(path).expanduser().resolve()
    directory = config_dir()
    directory.mkdir(parents=True, exist_ok=True)
    location = directory / "location.json"
    temporary = location.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(
            {"data_dir": str(target)},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    os.replace(temporary, location)
    return target


def data_dir() -> Path:
    raw = os.environ.get("FINOPS_DATA_DIR")
    if raw:
        return Path(raw).expanduser().resolve()
    configured = configured_data_dir()
    if configured:
        return configured
    if getattr(sys, "frozen", False):
        local = os.environ.get("LOCALAPPDATA")
        root = (
            Path(local)
            if local
            else Path.home() / "AppData" / "Local"
        )
        return root / "FinOps" / "data"
    return PROJECT_ROOT / "finops_data"


def database_path() -> Path:
    return data_dir() / "finops.db"


def is_single_file_build() -> bool:
    """Return whether this process was started from the one-file package."""
    if not getattr(sys, "frozen", False):
        return False
    marker = (
        Path(__file__).resolve().parent / "single_file_marker.txt"
    )
    return marker.is_file()


def backup_dir() -> Path:
    return data_dir() / "backups"


def files_dir() -> Path:
    return data_dir() / "files"


def updates_dir() -> Path:
    return data_dir() / "updates"

