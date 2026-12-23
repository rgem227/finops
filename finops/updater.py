"""独立更新器：等待主程序退出后替换程序，失败时回滚程序和数据。"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath


def log_message(log_path, message):
    line = "[%s] %s" % (
        dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        message,
    )
    if not log_path:
        return
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(line + "\n")


def wait_for_pid(pid, timeout=90):
    if not pid:
        return
    if os.name == "nt":
        import ctypes

        synchronize = 0x00100000
        handle = ctypes.windll.kernel32.OpenProcess(
            synchronize, False, int(pid)
        )
        if handle:
            try:
                ctypes.windll.kernel32.WaitForSingleObject(
                    handle, int(timeout * 1000)
                )
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
        return
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            os.kill(int(pid), 0)
        except OSError:
            return
        time.sleep(0.5)


def safe_extract(package, destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(package, "r") as archive:
        for info in archive.infolist():
            pure = PurePosixPath(info.filename)
            if (
                pure.is_absolute()
                or ".." in pure.parts
                or "\\" in info.filename
            ):
                raise RuntimeError("升级包包含不安全路径")
            target = destination.joinpath(*pure.parts)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info, "r") as source, target.open(
                "wb"
            ) as output:
                shutil.copyfileobj(source, output)


def replace_application(package, app_dir):
    app_dir = Path(app_dir).resolve()
    parent = app_dir.parent
    staging = parent / (".finops_staging_" + uuid.uuid4().hex)
    old = parent / (".finops_old_" + uuid.uuid4().hex)
    safe_extract(package, staging)
    if not (staging / "FinOps.exe").is_file():
        shutil.rmtree(staging, ignore_errors=True)
        raise RuntimeError("升级包中缺少 FinOps.exe")
    moved = False
    try:
        if app_dir.exists():
            app_dir.rename(old)
            moved = True
        staging.rename(app_dir)
        if moved and old.exists():
            shutil.rmtree(old)
        return old
    except Exception:
        if not app_dir.exists() and moved and old.exists():
            old.rename(app_dir)
        shutil.rmtree(staging, ignore_errors=True)
        raise


def rollback_application(app_dir, old_dir):
    app_dir = Path(app_dir)
    old_dir = Path(old_dir)
    failed = app_dir.with_name(
        app_dir.name + ".failed_" + uuid.uuid4().hex
    )
    if app_dir.exists():
        app_dir.rename(failed)
    if old_dir.exists():
        old_dir.rename(app_dir)
    if failed.exists():
        shutil.rmtree(failed, ignore_errors=True)


def restore_data_backup(backup_path, data_dir):
    backup = Path(backup_path)
    if not backup.is_file() or not zipfile.is_zipfile(backup):
        return False
    data_dir = Path(data_dir)
    temp = data_dir.parent / (
        ".finops_data_restore_" + uuid.uuid4().hex
    )
    temp.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(backup, "r") as archive:
            names = archive.namelist()
            if "finops.db" not in names:
                return False
            for info in archive.infolist():
                pure = PurePosixPath(info.filename)
                if pure.is_absolute() or ".." in pure.parts:
                    raise RuntimeError("备份包路径不安全")
                target = temp.joinpath(*pure.parts)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(info, "r") as source, target.open(
                        "wb"
                    ) as output:
                        shutil.copyfileobj(source, output)
        data_dir.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(str(data_dir / "finops.db") + suffix)
            if candidate.exists():
                candidate.unlink()
        shutil.copy2(temp / "finops.db", data_dir / "finops.db")
        if (temp / "files").is_dir():
            old_files = data_dir / "files"
            if old_files.exists():
                shutil.rmtree(old_files)
            shutil.copytree(temp / "files", old_files)
        return True
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def launch_app(app_dir, data_dir):
    executable = Path(app_dir) / "FinOps.exe"
    env = os.environ.copy()
    env["FINOPS_DATA_DIR"] = str(data_dir)
    return subprocess.Popen(
        [str(executable)],
        cwd=str(app_dir),
        env=env,
    )


def apply_update(args):
    log_message(args.log, "开始升级到 %s" % args.version)
    wait_for_pid(args.pid)
    log_message(args.log, "主程序已退出，解压升级包")
    app_dir = Path(args.app_dir).resolve()
    parent = app_dir.parent
    staging = parent / (".finops_staging_" + uuid.uuid4().hex)
    old = parent / (".finops_old_" + uuid.uuid4().hex)
    safe_extract(args.package, staging)
    if not (staging / "FinOps.exe").is_file():
        shutil.rmtree(staging, ignore_errors=True)
        raise RuntimeError("升级包中缺少 FinOps.exe")
    try:
        if app_dir.exists():
            app_dir.rename(old)
        staging.rename(app_dir)
        process = launch_app(app_dir, args.data_dir)
        time.sleep(3)
        if process.poll() is not None:
            raise RuntimeError(
                "新版启动检查失败，退出码 %s" % process.returncode
            )
        log_message(args.log, "新版启动成功")
        if old.exists():
            shutil.rmtree(old, ignore_errors=True)
    except Exception as exc:
        log_message(args.log, "升级失败：%s" % exc)
        if old.exists():
            rollback_application(app_dir, old)
        try:
            restore_data_backup(args.backup, args.data_dir)
            log_message(args.log, "已恢复升级前数据备份")
        except Exception as restore_exc:
            log_message(
                args.log, "恢复数据备份失败：%s" % restore_exc
            )
        try:
            launch_app(app_dir, args.data_dir)
        except Exception:
            pass
        raise
    log_message(args.log, "升级完成")


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--pid", type=int, default=0)
    parser.add_argument("--package", required=True)
    parser.add_argument("--app-dir", required=True)
    parser.add_argument("--backup", default="")
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--version", default="")
    parser.add_argument("--log", default="")
    args = parser.parse_args(argv)
    try:
        apply_update(args)
        return 0
    except Exception as exc:
        log_message(args.log, "更新器异常：%s" % exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
