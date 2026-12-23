from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

from ..config import (
    APP_VERSION,
    data_dir,
    is_single_file_build,
    updates_dir,
)
from ..money import ValidationError
from .base import BaseService
from .master import SystemService


DEFAULT_MANIFEST_URL = (
    "https://raw.githubusercontent.com/rgem227/finops/main/update/latest.json"
)


def _version_key(value):
    parts = str(value or "").strip().split(".")
    if not parts or any(not re.match(r"^\d+$", part) for part in parts):
        raise ValidationError("版本号格式无效")
    return tuple(int(part) for part in parts)


def _safe_zip_names(archive):
    for name in archive.namelist():
        pure = PurePosixPath(name)
        if (
            pure.is_absolute()
            or ".." in pure.parts
            or "\\" in name
        ):
            raise ValidationError("升级包包含不安全的文件路径")
        info = archive.getinfo(name)
        if info.file_size > 512 * 1024 * 1024:
            raise ValidationError("升级包内单个文件过大")


class UpdateService(BaseService):
    def __init__(
        self, db, user=None, files_root=None, updates_root=None
    ):
        super().__init__(db, user)
        self.files_root = files_root
        self.updates_root = (
            Path(updates_root) if updates_root else None
        )

    def _require_update_permission(self):
        self.require_any_permission(
            ("system.settings", "system.restore", "system.admin"),
            "当前账号没有软件升级权限",
        )

    def manifest_location(self):
        self._require_update_permission()
        location = str(
            os.environ.get("FINOPS_UPDATE_URL")
            or DEFAULT_MANIFEST_URL
        ).strip()
        if not location:
            raise ValidationError(
                "尚未配置更新地址，请填写 latest.json、内网共享目录或 HTTP 地址"
            )
        return location

    @staticmethod
    def _is_remote(location):
        return urllib.parse.urlparse(str(location)).scheme.lower() in (
            "http",
            "https",
        )

    @staticmethod
    def _read_bytes(location, timeout=15):
        if UpdateService._is_remote(location):
            try:
                with urllib.request.urlopen(
                    location, timeout=timeout
                ) as response:
                    return response.read()
            except Exception as exc:
                raise ValidationError("无法读取更新服务器：%s" % exc)
        path = Path(location)
        if path.is_dir():
            path = path / "latest.json"
        if not path.is_file():
            raise ValidationError("升级清单不存在：%s" % path)
        try:
            return path.read_bytes()
        except OSError as exc:
            raise ValidationError("无法读取升级清单：%s" % exc)

    def _resolve_download(self, manifest_location, download_url):
        raw = str(download_url or "").strip()
        if not raw:
            raise ValidationError("升级清单缺少下载地址")
        if self._is_remote(manifest_location):
            return urllib.parse.urljoin(manifest_location, raw)
        base = Path(manifest_location)
        if base.is_dir():
            base = base / "latest.json"
        candidate = Path(raw)
        return (
            candidate
            if candidate.is_absolute()
            else base.parent / candidate
        )

    def check_update(self):
        self._require_update_permission()
        location = self.manifest_location()
        try:
            manifest = json.loads(
                self._read_bytes(location).decode("utf-8-sig")
            )
        except ValidationError:
            raise
        except Exception as exc:
            raise ValidationError("升级清单格式无效：%s" % exc)
        version = str(manifest.get("version") or "").strip()
        current_key = _version_key(APP_VERSION)
        latest_key = _version_key(version)
        available = latest_key > current_key
        single_build = is_single_file_build()
        if single_build and available:
            download_value = manifest.get("single_download_url")
            checksum = str(
                manifest.get("single_sha256") or ""
            ).strip().lower()
            if not str(download_value or "").strip():
                raise ValidationError(
                    "最新版本暂未提供适配单文件版的升级程序"
                )
        else:
            download_value = manifest.get("download_url")
            checksum = str(
                manifest.get("sha256") or ""
            ).strip().lower()
        if not re.match(r"^[0-9a-f]{64}$", checksum):
            label = "单文件版 " if single_build and available else ""
            raise ValidationError(
                "升级清单中的%sSHA-256 无效" % label
            )
        download = self._resolve_download(
            location, download_value
        )
        schema_version = manifest.get("schema_version")
        if schema_version not in (None, ""):
            try:
                schema_version = int(schema_version)
            except (TypeError, ValueError):
                raise ValidationError("升级清单中的数据库版本无效")
        return {
            "current_version": APP_VERSION,
            "version": version,
            "available": available,
            "download_url": str(download),
            "sha256": checksum,
            "package_kind": "single" if single_build else "directory",
            "release_notes": str(
                manifest.get("release_notes") or ""
            ).strip(),
            "mandatory": bool(manifest.get("mandatory")),
            "schema_version": schema_version,
            "manifest_location": location,
        }

    def download_update(self, update_info, progress=None):
        self._require_update_permission()
        url = update_info.get("download_url")
        version = str(update_info.get("version") or "unknown")
        package_kind = update_info.get("package_kind") or "directory"
        root = self.updates_root or updates_dir()
        safe_version = version.replace("/", "_")
        filename = (
            "FinOps_%s_Single.exe" % safe_version
            if package_kind == "single"
            else "FinOps_%s_Update.zip" % safe_version
        )
        target = root / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".part")
        try:
            if self._is_remote(url):
                with urllib.request.urlopen(url, timeout=30) as response:
                    total = int(response.headers.get("Content-Length") or 0)
                    done = 0
                    with temporary.open("wb") as stream:
                        while True:
                            chunk = response.read(1024 * 128)
                            if not chunk:
                                break
                            stream.write(chunk)
                            done += len(chunk)
                            if progress:
                                progress(done, total)
            else:
                source = Path(url)
                if not source.is_file():
                    raise ValidationError(
                        "升级包不存在：%s" % source
                    )
                shutil.copyfile(str(source), str(temporary))
                if progress:
                    progress(
                        temporary.stat().st_size,
                        temporary.stat().st_size,
                    )
            digest = hashlib.sha256(temporary.read_bytes()).hexdigest()
            if digest != update_info.get("sha256"):
                raise ValidationError(
                    "升级包 SHA-256 校验失败，文件可能损坏或被篡改"
                )
            if package_kind == "single":
                if temporary.stat().st_size > 512 * 1024 * 1024:
                    raise ValidationError("单文件升级程序过大")
                with temporary.open("rb") as stream:
                    if stream.read(2) != b"MZ":
                        raise ValidationError(
                            "下载的单文件升级程序不是有效 EXE"
                        )
            else:
                if not zipfile.is_zipfile(temporary):
                    raise ValidationError(
                        "下载的升级包不是有效 ZIP 文件"
                    )
                with zipfile.ZipFile(temporary, "r") as archive:
                    _safe_zip_names(archive)
                    if "FinOps.exe" not in archive.namelist():
                        raise ValidationError(
                            "升级包中未找到 FinOps.exe"
                        )
            os.replace(temporary, target)
        except ValidationError:
            if temporary.exists():
                temporary.unlink()
            raise
        except Exception as exc:
            if temporary.exists():
                temporary.unlink()
            raise ValidationError("下载升级包失败：%s" % exc)
        return target

    def apply_update(self, update_info, package_path):
        self.require_any_permission(
            ("system.restore", "system.admin"),
            "当前账号没有执行软件升级的权限",
        )
        if not getattr(sys, "frozen", False):
            raise ValidationError(
                "当前为开发源码环境，不能覆盖正在使用的程序；打包为 EXE 后可自动升级"
            )
        package = Path(package_path)
        if not package.is_file():
            raise ValidationError("升级包不存在")
        system = SystemService(
            self.db, self.user, files_root=self.files_root
        )
        backup = system.backup_now()
        package_kind = update_info.get("package_kind") or "directory"
        single_build = is_single_file_build()
        if package_kind == "single" and not single_build:
            raise ValidationError(
                "单文件升级程序不能用于目录版客户端"
            )
        if single_build and package_kind != "single":
            raise ValidationError(
                "当前为单文件版，升级包类型不匹配"
            )
        root = self.updates_root or updates_dir()
        log_path = root / "update.log"
        if single_build:
            updater = self._stage_bundled_updater(root)
            target_exe = Path(sys.executable).resolve()
            command = [
                str(updater),
                "--single-exe",
                "--pid",
                str(os.getpid()),
                "--package",
                str(package),
                "--target-exe",
                str(target_exe),
                "--backup",
                str(backup),
                "--data-dir",
                str(data_dir()),
                "--version",
                str(update_info.get("version") or ""),
                "--log",
                str(log_path),
            ]
        else:
            app_dir = Path(sys.executable).resolve().parent
            updater_candidates = [
                app_dir.parent / "updater" / "FinOpsUpdater.exe",
                app_dir.parent / "FinOpsUpdater.exe",
            ]
            updater = next(
                (path for path in updater_candidates if path.is_file()),
                None,
            )
            if updater is None:
                raise ValidationError(
                    "未找到独立更新器 FinOpsUpdater.exe"
                )
            command = [
                str(updater),
                "--pid",
                str(os.getpid()),
                "--package",
                str(package),
                "--app-dir",
                str(app_dir),
                "--backup",
                str(backup),
                "--data-dir",
                str(data_dir()),
                "--version",
                str(update_info.get("version") or ""),
                "--log",
                str(log_path),
            ]
        creationflags = 0
        if os.name == "nt":
            creationflags = (
                getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(
                    subprocess, "CREATE_NEW_PROCESS_GROUP", 0
                )
            )
        process = subprocess.Popen(
            command,
            close_fds=True,
            creationflags=creationflags,
        )
        return {
            "backup": backup,
            "updater_pid": process.pid,
            "package": package,
            "package_kind": package_kind,
        }

    @staticmethod
    def _stage_bundled_updater(root):
        bundle_root = getattr(sys, "_MEIPASS", None)
        source = (
            Path(bundle_root) / "finops" / "updater" / "FinOpsUpdater.exe"
            if bundle_root
            else None
        )
        if source is None or not source.is_file():
            raise ValidationError(
                "当前单文件版缺少内置更新器，请下载新版单文件程序"
            )
        target_dir = Path(root) / "updater"
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / "FinOpsUpdater.exe"
        temporary = target_dir / (
            "FinOpsUpdater.%s.tmp" % os.getpid()
        )
        shutil.copy2(str(source), str(temporary))
        os.replace(str(temporary), str(target))
        return target
