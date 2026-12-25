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


GITEE_MANIFEST_URL = (
    "https://gitee.com/rgem/finops/raw/master/update/latest.json"
)
GITHUB_MANIFEST_URL = (
    "https://raw.githubusercontent.com/rgem227/finops/main/update/latest.json"
)
DEFAULT_MANIFEST_URLS = (GITEE_MANIFEST_URL, GITHUB_MANIFEST_URL)
DEFAULT_MANIFEST_URL = DEFAULT_MANIFEST_URLS[0]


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

    def manifest_locations(self):
        self._require_update_permission()
        override = str(
            os.environ.get("FINOPS_UPDATE_URL") or ""
        ).strip()
        configured = (override,) if override else DEFAULT_MANIFEST_URLS
        locations = []
        for location in configured:
            value = str(location or "").strip()
            if value and value not in locations:
                locations.append(value)
        if not locations:
            raise ValidationError(
                "尚未配置更新地址，请填写 latest.json、内网共享目录或 HTTP 地址"
            )
        return tuple(locations)

    def manifest_location(self):
        return self.manifest_locations()[0]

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

    def _read_manifest(self, location):
        try:
            manifest = json.loads(
                self._read_bytes(location).decode("utf-8-sig")
            )
        except ValidationError:
            raise
        except Exception as exc:
            raise ValidationError("升级清单格式无效：%s" % exc)
        if not isinstance(manifest, dict):
            raise ValidationError("升级清单格式无效：应为 JSON 对象")
        return manifest

    def _resolve_downloads(
        self, location, manifest, single_build, available
    ):
        if single_build and available:
            download_value = manifest.get("single_download_url")
            mirror_value = manifest.get("gitee_single_download_url")
            fallback_value = manifest.get(
                "github_single_download_url"
            )
            checksum = str(
                manifest.get("single_sha256") or ""
            ).strip().lower()
            if not str(download_value or "").strip():
                raise ValidationError(
                    "最新版本暂未提供适配单文件版的升级程序"
                )
        else:
            download_value = manifest.get("download_url")
            mirror_value = manifest.get("gitee_download_url")
            fallback_value = manifest.get("github_download_url")
            checksum = str(
                manifest.get("sha256") or ""
            ).strip().lower()
        if not re.match(r"^[0-9a-f]{64}$", checksum):
            label = "单文件版 " if single_build and available else ""
            raise ValidationError(
                "升级清单中的%sSHA-256 无效" % label
            )
        primary = self._resolve_download(location, download_value)
        mirror = (
            self._resolve_download(location, mirror_value)
            if str(mirror_value or "").strip()
            else None
        )
        fallback = (
            self._resolve_download(location, fallback_value)
            if str(fallback_value or "").strip()
            else None
        )
        locations = []
        if mirror is not None:
            locations.append(mirror)
            second = fallback if fallback is not None else primary
            if second not in locations:
                locations.append(second)
        else:
            locations.append(primary)
            if fallback is not None and fallback not in locations:
                locations.append(fallback)
        return locations, checksum

    def _check_manifest(self, location, current_key, single_build):
        manifest = self._read_manifest(location)
        version = str(manifest.get("version") or "").strip()
        latest_key = _version_key(version)
        available = latest_key > current_key
        downloads, checksum = self._resolve_downloads(
            location, manifest, single_build, available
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
            "download_url": str(downloads[0]),
            "download_urls": [str(item) for item in downloads],
            "sha256": checksum,
            "package_kind": "single" if single_build else "directory",
            "release_notes": str(
                manifest.get("release_notes") or ""
            ).strip(),
            "mandatory": bool(manifest.get("mandatory")),
            "schema_version": schema_version,
            "manifest_location": location,
        }

    def check_update(self):
        self._require_update_permission()
        current_key = _version_key(APP_VERSION)
        single_build = is_single_file_build()
        locations = self.manifest_locations()
        failures = []
        for location in locations:
            try:
                return self._check_manifest(
                    location, current_key, single_build
                )
            except ValidationError as exc:
                failures.append(str(exc))
        if len(locations) == 1:
            raise ValidationError(failures[0])
        detail = "；".join(
            "地址 %s：%s" % (index, message)
            for index, message in enumerate(failures, 1)
        )
        raise ValidationError("所有升级地址均不可用：%s" % detail)

    def _download_candidate(
        self, url, temporary, update_info, progress, package_kind
    ):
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
                raise ValidationError("升级包不存在：%s" % source)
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

    def download_update(self, update_info, progress=None):
        self._require_update_permission()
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
        configured_urls = update_info.get("download_urls")
        if not isinstance(configured_urls, (list, tuple)):
            configured_urls = [update_info.get("download_url")]
        urls = []
        for url in configured_urls:
            value = str(url or "").strip()
            if value and value not in urls:
                urls.append(value)
        if not urls:
            raise ValidationError("升级清单缺少下载地址")
        failures = []
        for url in urls:
            if temporary.exists():
                temporary.unlink()
            try:
                self._download_candidate(
                    url,
                    temporary,
                    update_info,
                    progress,
                    package_kind,
                )
                os.replace(temporary, target)
                return target
            except Exception as exc:
                if temporary.exists():
                    temporary.unlink()
                if isinstance(exc, ValidationError):
                    failures.append(str(exc))
                else:
                    failures.append("下载升级包失败：%s" % exc)
        if len(failures) == 1:
            raise ValidationError(failures[0])
        raise ValidationError(
            "升级包下载失败（已尝试 %s 个地址）：%s"
            % (len(failures), "；".join(failures))
        )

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
