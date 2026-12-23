from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import uuid
import zipfile
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ..config import APP_VERSION, backup_dir, files_dir, set_data_dir
from ..db import row, rows
from ..money import ValidationError, parse_date, to_cents
from ..security import hash_password, verify_password
from .base import BaseService


ROLE_NAMES = {
    "admin": "系统管理员",
    "finance": "财务",
    "project": "项目人员",
    "business": "商务",
    "viewer": "只读分析",
}


SPECS = {
    "customer": {
        "table": "customer",
        "fields": [
            "name",
            "tax_no",
            "contact",
            "phone",
            "region",
            "invoice_title",
            "invoice_address",
            "invoice_phone",
            "bank_name",
            "bank_account",
            "remark",
        ],
        "required": ["name"],
        "order": "name",
    },
    "partner": {
        "table": "partner",
        "fields": [
            "name",
            "tax_no",
            "contact",
            "phone",
            "default_commission_type",
            "default_commission_rate_bp",
            "default_commission_amount_cents",
            "invoice_title",
            "invoice_address",
            "invoice_phone",
            "bank_name",
            "bank_account",
            "remark",
        ],
        "required": ["name"],
        "order": "name",
    },
    "employee": {
        "table": "employee",
        "fields": [
            "employee_no",
            "name",
            "department",
            "position",
            "hire_date",
            "leave_date",
            "phone",
            "remark",
        ],
        "required": ["name"],
        "order": "name",
    },
    "bank_account": {
        "table": "bank_account",
        "fields": [
            "name",
            "account_type",
            "owner",
            "account_no",
            "opening_balance_cents",
        ],
        "required": ["name"],
        "order": "id",
    },
    "product_line": {
        "table": "product_line",
        "fields": ["name", "sort_order"],
        "required": ["name"],
        "order": "sort_order,id",
    },
    "expense_category": {
        "table": "expense_category",
        "fields": ["name", "sort_order"],
        "required": ["name"],
        "order": "sort_order,id",
    },
    "expense_type": {
        "table": "expense_type",
        "fields": ["category_id", "name"],
        "required": ["category_id", "name"],
        "order": "category_id,id",
    },
    "travel_expense_item": {
        "table": "travel_expense_item",
        "fields": ["name", "sort_order"],
        "required": ["name"],
        "order": "sort_order,id",
    },
    "invoice_issuer": {
        "table": "invoice_issuer",
        "fields": [
            "name",
            "tax_no",
            "address",
            "phone",
            "bank_name",
            "bank_account",
            "remark",
        ],
        "required": ["name", "tax_no"],
        "order": "name",
    },
}


class MasterService(BaseService):
    def list_entity(self, entity, active_only=False, search=""):
        self.require_permission("basic.view")
        spec = SPECS[entity]
        sql = "SELECT * FROM %s" % spec["table"]
        params = []
        clauses = []
        if active_only:
            clauses.append("is_active=1")
        if search:
            q = str(search).strip()
            if entity == "employee":
                clauses.append("(name LIKE ? OR COALESCE(employee_no,'') LIKE ?)")
                params += ["%" + q + "%", "%" + q + "%"]
            elif entity in ("customer", "partner"):
                clauses.append(
                    "(name LIKE ? OR COALESCE(tax_no,'') LIKE ? "
                    "OR COALESCE(contact,'') LIKE ? OR COALESCE(phone,'') LIKE ? "
                    "OR COALESCE(invoice_title,'') LIKE ? "
                    "OR COALESCE(invoice_address,'') LIKE ? "
                    "OR COALESCE(invoice_phone,'') LIKE ? "
                    "OR COALESCE(bank_name,'') LIKE ? "
                    "OR COALESCE(bank_account,'') LIKE ?)"
                )
                params += ["%" + q + "%"] * 9
            elif entity == "expense_type":
                clauses.append("name LIKE ?")
                params.append("%" + q + "%")
            else:
                clauses.append("name LIKE ?")
                params.append("%" + q + "%")
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY " + spec["order"]
        rows_ = self.list_rows(sql, tuple(params))
        if entity == "expense_type":
            cats = {
                r["id"]: r["name"]
                for r in self.list_rows("SELECT id,name FROM expense_category")
            }
            for r in rows_:
                r["category_name"] = cats.get(r["category_id"], "")
        return rows_

    def get_entity(self, entity, entity_id):
        self.require_permission("basic.view")
        spec = SPECS[entity]
        return self.one_row(
            "SELECT * FROM %s WHERE id=?" % spec["table"], (int(entity_id),)
        )

    def save_entity(self, entity, data, entity_id=None):
        self.require_editor()
        if entity not in SPECS:
            raise ValidationError("不支持的基础资料类型")
        spec = SPECS[entity]
        values = {}
        for field in spec["fields"]:
            value = data.get(field)
            if field.endswith("_cents"):
                if field == "default_commission_amount_cents":
                    value = to_cents(value, field, allow_empty=True)
                elif field == "opening_balance_cents":
                    value = to_cents(value, field, allow_empty=True)
            elif field.endswith("_bp"):
                try:
                    value = int(value or 0)
                except (TypeError, ValueError):
                    raise ValidationError("默认提成比例无效")
            elif field in ("sort_order", "category_id"):
                value = int(value or 0)
            elif field in ("hire_date", "leave_date"):
                value = parse_date(value, field)
            elif isinstance(value, str):
                value = value.strip() or None
            values[field] = value
        for required in spec["required"]:
            if values.get(required) in (None, ""):
                raise ValidationError("必填字段不能为空：%s" % required)
        if entity == "employee" and values.get("hire_date") and values.get("leave_date"):
            if values["leave_date"] < values["hire_date"]:
                raise ValidationError("离职日期不能早于入职日期")
        if entity == "partner":
            ct = values.get("default_commission_type") or "none"
            if ct not in ("none", "rate", "amount"):
                raise ValidationError("默认提成方式无效")
            values["default_commission_type"] = ct
            if values["default_commission_rate_bp"] < 0 or values["default_commission_rate_bp"] > 10000:
                raise ValidationError("默认提成比例应在 0%～100%")
            if values["default_commission_amount_cents"] < 0:
                raise ValidationError("默认提成金额不能为负数")
        if entity == "bank_account" and values["opening_balance_cents"] < 0:
            raise ValidationError("期初余额不能为负数")
        fields = list(values)
        with self.db.transaction() as conn:
            old = None
            if entity_id:
                old = row(
                    conn,
                    "SELECT * FROM %s WHERE id=?" % spec["table"],
                    (int(entity_id),),
                )
                if not old:
                    raise ValidationError("记录不存在或已删除")
                sets = ",".join("%s=?" % f for f in fields)
                if entity != "product_line" and entity != "expense_category" and entity != "expense_type" and entity != "travel_expense_item":
                    sets += ",updated_at=datetime('now','localtime')"
                conn.execute(
                    "UPDATE %s SET %s WHERE id=?" % (spec["table"], sets),
                    tuple(values[f] for f in fields) + (int(entity_id),),
                )
                eid = int(entity_id)
                action = "update"
            else:
                marks = ",".join("?" for _ in fields)
                cur = conn.execute(
                    "INSERT INTO %s(%s) VALUES (%s)"
                    % (spec["table"], ",".join(fields), marks),
                    tuple(values[f] for f in fields),
                )
                eid = cur.lastrowid
                action = "create"
            self.audit(
                conn,
                action,
                entity,
                eid,
                "%s %s" % ("修改" if old else "新增", values.get("name") or eid),
            )
        return eid

    def set_active(self, entity, entity_id, active):
        self.require_editor()
        if entity not in SPECS:
            raise ValidationError("不支持的基础资料类型")
        table = SPECS[entity]["table"]
        with self.db.transaction() as conn:
            cur = conn.execute(
                "UPDATE %s SET is_active=? WHERE id=?"
                % table,
                (1 if active else 0, int(entity_id)),
            )
            if not cur.rowcount:
                raise ValidationError("记录不存在")
            self.audit(
                conn,
                "activate" if active else "deactivate",
                entity,
                int(entity_id),
                "%s #%s" % ("启用" if active else "停用", entity_id),
            )

    # 工作日历
    def calendar_year(self, year):
        self.require_permission("basic.view")
        return self.list_rows(
            "SELECT * FROM workday_calendar "
            "WHERE cal_date>=? AND cal_date<=? ORDER BY cal_date",
            ("%04d-01-01" % int(year), "%04d-12-31" % int(year)),
        )

    def save_calendar_day(self, data, day_id=None):
        self.require_editor()
        cal_date = parse_date(data.get("cal_date"), "日期", required=True)
        is_workday = 1 if data.get("is_workday") else 0
        desc = str(data.get("description") or "").strip() or None
        with self.db.transaction() as conn:
            if day_id:
                old = row(conn, "SELECT * FROM workday_calendar WHERE id=?", (int(day_id),))
                if not old:
                    raise ValidationError("日期记录不存在")
                conn.execute(
                    "UPDATE workday_calendar SET cal_date=?,is_workday=?,description=? WHERE id=?",
                    (cal_date, is_workday, desc, int(day_id)),
                )
                action, eid = "update", int(day_id)
            else:
                try:
                    cur = conn.execute(
                        "INSERT INTO workday_calendar(cal_date,is_workday,description) VALUES (?,?,?)",
                        (cal_date, is_workday, desc),
                    )
                except Exception as exc:
                    raise ValidationError("该日期已存在：%s" % exc)
                action, eid = "create", cur.lastrowid
            self.audit(conn, action, "workday_calendar", eid, cal_date)
        return eid

    def delete_calendar_day(self, day_id):
        self.require_editor()
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM workday_calendar WHERE id=?", (int(day_id),))
            self.audit(conn, "delete", "workday_calendar", int(day_id), "删除特殊工作日")


class SystemService(BaseService):
    def __init__(
        self,
        db,
        user=None,
        files_root=None,
        backup_root=None,
    ):
        super().__init__(db, user)
        self.files_root = Path(files_root) if files_root else files_dir()
        self.backup_root = Path(backup_root) if backup_root else backup_dir()

    def has_users(self):
        r = self.one_row("SELECT COUNT(*) AS n FROM app_user")
        return bool(r and r["n"])

    def create_user(self, username, display_name, password, role="finance", actor_id=None):
        if self.has_users():
            self.require_permission(
                "system.users", "当前账号没有用户管理权限"
            )
        username = str(username or "").strip()
        display_name = str(display_name or "").strip()
        role = str(role or "finance").strip()
        if not username or not display_name:
            raise ValidationError("用户名和显示名称不能为空")
        if role not in ROLE_NAMES:
            raise ValidationError("角色无效")
        digest, salt = hash_password(password)
        with self.db.transaction() as conn:
            try:
                cur = conn.execute(
                    "INSERT INTO app_user(username,display_name,password_hash,password_salt,role) "
                    "VALUES (?,?,?,?,?)",
                    (username, display_name, digest, salt, role),
                )
            except Exception as exc:
                raise ValidationError("用户名已存在：%s" % exc)
            uid = cur.lastrowid
            self.db.audit(conn, actor_id, "create", "app_user", uid, "新增用户 %s" % username)
        return uid

    def authenticate(self, username, password):
        with self.db.transaction() as conn:
            r = row(
                conn,
                "SELECT * FROM app_user WHERE username=?",
                (str(username or "").strip(),),
            )
            if not r or not r["is_active"]:
                return None
            if not verify_password(password, r["password_hash"], r["password_salt"]):
                return None
            conn.execute(
                "UPDATE app_user SET last_login_at=datetime('now','localtime') WHERE id=?",
                (r["id"],),
            )
            self.db.audit(conn, r["id"], "login", "app_user", r["id"], "用户登录")
            r.pop("password_hash", None)
            r.pop("password_salt", None)
            return r

    def list_users(self):
        self.require_any_permission(
            ("system.users", "system.admin"),
            "当前账号没有查看用户的权限",
        )
        return self.list_rows(
            "SELECT id,username,display_name,role,is_active,created_at,last_login_at "
            "FROM app_user ORDER BY username"
        )

    def set_user_active(self, user_id, active):
        self.require_permission("system.users", "当前账号没有用户管理权限")
        if self.user_id == user_id and not active:
            raise ValidationError("不能停用当前登录账号")
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE app_user SET is_active=? WHERE id=?",
                (1 if active else 0, int(user_id)),
            )
            self.audit(
                conn,
                "activate" if active else "deactivate",
                "app_user",
                int(user_id),
                "启用/停用用户",
            )

    def reset_password(self, user_id, password):
        self.require_permission("system.users", "当前账号没有用户管理权限")
        digest, salt = hash_password(password)
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE app_user SET password_hash=?,password_salt=? WHERE id=?",
                (digest, salt, int(user_id)),
            )
            self.audit(conn, "reset_password", "app_user", int(user_id), "重置密码")

    def list_audit(self, limit=None, search=""):
        self.require_permission("audit.view", "当前账号没有审计日志查看权限")
        sql = (
            "SELECT a.*, COALESCE(u.display_name,'系统') AS user_name "
            "FROM audit_log a LEFT JOIN app_user u ON u.id=a.user_id"
        )
        params = []
        if search:
            sql += " WHERE a.summary LIKE ? OR a.entity_type LIKE ?"
            params = ["%" + search + "%", "%" + search + "%"]
        sql += " ORDER BY a.id DESC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(int(limit))
        return self.list_rows(sql, tuple(params))

    def get_setting(self, key, default=None):
        r = self.one_row("SELECT value FROM system_setting WHERE key=?", (key,))
        return r["value"] if r else default

    def set_setting(self, key, value):
        self.require_permission("system.settings", "当前账号没有系统参数权限")
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO system_setting(key,value,updated_by,updated_at) "
                "VALUES (?,?,?,datetime('now','localtime')) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value,"
                "updated_by=excluded.updated_by,updated_at=excluded.updated_at",
                (key, str(value), self.user_id),
            )
            self.audit(conn, "update", "system_setting", None, "修改参数 %s" % key)

    def save_parameters(
        self,
        costing_version,
        low_coverage,
        low_margin,
        warranty_days=30,
    ):
        self.require_permission(
            "system.settings", "当前账号没有系统参数权限"
        )
        version = str(costing_version or "").strip()
        if not version:
            raise ValidationError("成本口径标识不能为空")
        if len(version) > 40:
            raise ValidationError("成本口径标识不能超过 40 个字符")
        values = {}
        for key, label, raw in (
            ("warning.coverage", "低覆盖率预警阈值", low_coverage),
            ("warning.margin", "低毛利率预警阈值", low_margin),
        ):
            try:
                value = Decimal(str(raw).strip())
            except (InvalidOperation, ValueError):
                raise ValidationError("%s必须是 0~1 之间的小数" % label)
            if value < 0 or value > 1:
                raise ValidationError("%s必须是 0~1 之间的小数" % label)
            values[key] = str(value.normalize())
        try:
            days = int(str(warranty_days).strip())
        except (TypeError, ValueError):
            raise ValidationError("质保到期预警天数必须是整数")
        if days < 1 or days > 365:
            raise ValidationError("质保到期预警天数应在 1~365 天")
        values["costing.version"] = version
        values["warning.warranty_days"] = str(days)
        with self.db.transaction() as conn:
            conn.executemany(
                "INSERT INTO system_setting(key,value,updated_by,updated_at) "
                "VALUES (?,?,?,datetime('now','localtime')) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value,"
                "updated_by=excluded.updated_by,updated_at=excluded.updated_at",
                [
                    (key, value, self.user_id)
                    for key, value in values.items()
                ],
            )
            self.audit(
                conn,
                "update",
                "system_setting",
                None,
                "保存系统参数：口径 %s，覆盖率 %.2f，毛利率 %.2f，"
                "质保预警 %d 天"
                % (
                    version,
                    float(values["warning.coverage"]),
                    float(values["warning.margin"]),
                    days,
                ),
            )

    def backup_now(self, target=None):
        self.require_permission("system.backup", "当前账号没有备份权限")
        if target:
            target = Path(target)
            if target.suffix.lower() == ".db":
                return self._backup_file(target)
            return self._backup_package(target)
        self.backup_root.mkdir(parents=True, exist_ok=True)
        return self._backup_package(
            self.backup_root
            / (
                "finops_%s.finops.zip"
                % dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            )
        )

    def _backup_file(self, target=None):
        self.backup_root.mkdir(parents=True, exist_ok=True)
        target = (
            Path(target)
            if target
            else self.backup_root
            / ("finops_%s.db" % dt.datetime.now().strftime("%Y%m%d_%H%M%S"))
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        src = self.db.connect()
        dst = sqlite3.connect(str(target))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        return target

    @staticmethod
    def _sha256(path):
        digest = hashlib.sha256()
        with Path(path).open("rb") as stream:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
        return digest.hexdigest()

    def _backup_package(self, target):
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(
            target.name + ".tmp_" + uuid.uuid4().hex
        )
        files = []
        try:
            with tempfile.TemporaryDirectory(
                prefix="finops_backup_", dir=str(target.parent)
            ) as temp_dir:
                snapshot = Path(temp_dir) / "finops.db"
                self._backup_file(snapshot)
                with self.db.read() as conn:
                    schema_row = conn.execute(
                        "SELECT MAX(version) FROM schema_migration"
                    ).fetchone()
                schema_version = (
                    int(schema_row[0]) if schema_row and schema_row[0] else 0
                )
                with zipfile.ZipFile(
                    temporary, "w", compression=zipfile.ZIP_DEFLATED
                ) as archive:
                    archive.write(str(snapshot), "finops.db")
                    if self.files_root.is_dir():
                        for source in sorted(self.files_root.rglob("*")):
                            if not source.is_file():
                                continue
                            relative = source.relative_to(
                                self.files_root
                            ).as_posix()
                            entry = "files/" + relative
                            archive.write(str(source), entry)
                            files.append(
                                {
                                    "path": relative,
                                    "size": source.stat().st_size,
                                    "sha256": self._sha256(source),
                                }
                            )
                    manifest = {
                        "format": "finops-backup-v1",
                        "app_version": APP_VERSION,
                        "schema_version": schema_version,
                        "created_at": dt.datetime.now().strftime(
                            "%Y-%m-%d %H:%M:%S"
                        ),
                        "database": {
                            "path": "finops.db",
                            "size": snapshot.stat().st_size,
                            "sha256": self._sha256(snapshot),
                        },
                        "files": files,
                    }
                    archive.writestr(
                        "manifest.json",
                        json.dumps(
                            manifest,
                            ensure_ascii=False,
                            indent=2,
                        ).encode("utf-8"),
                    )
            os.replace(temporary, target)
        finally:
            if temporary.exists():
                try:
                    temporary.unlink()
                except OSError:
                    pass
        return target

    def _validate_database(self, path):
        source = sqlite3.connect(str(path))
        try:
            if source.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValidationError("备份数据库完整性检查失败")
            tables = {
                item[0]
                for item in source.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            if not {"schema_migration", "app_user", "contract"}.issubset(
                tables
            ):
                raise ValidationError("所选文件不是本系统的正式数据库备份")
        finally:
            source.close()

    def _prepare_package(self, source, staging):
        try:
            archive = zipfile.ZipFile(source, "r")
        except zipfile.BadZipFile as exc:
            raise ValidationError("备份包已损坏，无法打开") from exc
        with archive:
            names = set(archive.namelist())
            if "manifest.json" not in names or "finops.db" not in names:
                raise ValidationError("所选压缩包不是本系统的完整备份")
            for name in names:
                pure = Path(name)
                if (
                    pure.is_absolute()
                    or ".." in pure.parts
                    or name.startswith(("/", "\\"))
                ):
                    raise ValidationError("备份包包含不安全的文件路径")
            try:
                manifest = json.loads(
                    archive.read("manifest.json").decode("utf-8")
                )
            except Exception as exc:
                raise ValidationError("备份包校验清单格式无效") from exc
            if manifest.get("format") != "finops-backup-v1":
                raise ValidationError("不支持的备份包格式")
            database_info = manifest.get("database") or {}
            database_path = Path(staging) / "finops.db"
            database_path.write_bytes(archive.read("finops.db"))
            if (
                database_path.stat().st_size
                != int(database_info.get("size", -1))
                or self._sha256(database_path)
                != database_info.get("sha256")
            ):
                raise ValidationError("备份数据库校验失败，文件可能已损坏")
            files_root = Path(staging) / "files"
            files_root.mkdir(parents=True, exist_ok=True)
            for item in manifest.get("files") or []:
                relative = str(item.get("path") or "").replace("\\", "/")
                pure = Path(relative)
                if (
                    not relative
                    or pure.is_absolute()
                    or ".." in pure.parts
                ):
                    raise ValidationError("备份附件路径无效")
                member = "files/" + relative
                if member not in names:
                    raise ValidationError("备份包缺少附件：%s" % relative)
                destination = files_root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(archive.read(member))
                if (
                    destination.stat().st_size
                    != int(item.get("size", -1))
                    or self._sha256(destination)
                    != item.get("sha256")
                ):
                    raise ValidationError(
                        "备份附件校验失败：%s" % relative
                    )
        self._validate_database(database_path)
        return database_path, files_root

    def _replace_files_root(self, staged_root):
        staged_root = Path(staged_root)
        parent = self.files_root.parent
        parent.mkdir(parents=True, exist_ok=True)
        old_root = parent / (
            self.files_root.name + ".restore_old_" + uuid.uuid4().hex
        )
        moved_old = False
        try:
            if self.files_root.exists():
                self.files_root.rename(old_root)
                moved_old = True
            staged_root.rename(self.files_root)
        except Exception:
            if moved_old and old_root.exists() and not self.files_root.exists():
                old_root.rename(self.files_root)
            raise
        if moved_old and old_root.exists():
            shutil.rmtree(old_root)

    def restore_backup(self, source_path):
        self.require_permission("system.restore", "当前账号没有恢复数据库权限")

        source = Path(source_path)
        if not source.is_file():
            raise ValidationError("备份文件不存在")
        if source.resolve() == self.db.path.resolve():
            raise ValidationError("不能把当前数据库文件当作备份恢复")
        staging = Path(
            tempfile.mkdtemp(
                prefix="finops_restore_", dir=str(source.parent)
            )
        )
        try:
            if zipfile.is_zipfile(source):
                restore_database, restore_files = self._prepare_package(
                    source, staging
                )
            else:
                self._validate_database(source)
                restore_database, restore_files = source, None
            safety = self._backup_package(
                source.parent
                / (
                    "恢复前备份_%s.finops.zip"
                    % dt.datetime.now().strftime("%Y%m%d_%H%M%S")
                )
            )
            src = sqlite3.connect(str(restore_database))
            dst = self.db.connect()
            try:
                src.backup(dst)
                if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValidationError("恢复后的数据库完整性检查失败")
            finally:
                dst.close()
                src.close()
            if restore_files is not None:
                self._replace_files_root(restore_files)
            try:
                with self.db.transaction() as conn:
                    self.db.audit(
                        conn,
                        self.user_id,
                        "restore",
                        "database",
                        None,
                        "从备份恢复数据库%s：%s；恢复前备份：%s"
                        % (
                            "及附件" if restore_files is not None else "",
                            source.name,
                            safety.name,
                        ),
                    )
            except Exception:
                pass
            return {"safety_backup": safety, "restored_from": source}
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def change_data_directory(self, target):
        self.require_admin()
        if os.environ.get("FINOPS_DATA_DIR"):
            raise ValidationError(
                "当前数据目录由环境变量 FINOPS_DATA_DIR 指定，请先修改启动配置"
            )
        target = Path(target).expanduser().resolve()
        source_root = self.db.path.resolve().parent
        if target == source_root:
            raise ValidationError("当前已经在使用该数据目录")
        try:
            common = Path(
                os.path.commonpath([str(source_root), str(target)])
            )
        except ValueError:
            common = None
        if common in (source_root, target):
            raise ValidationError("新数据目录不能与当前目录互相嵌套")
        if target.exists() and any(target.iterdir()):
            raise ValidationError(
                "新数据目录必须为空目录，避免覆盖已有文件"
            )
        existed = target.exists()
        try:
            target.mkdir(parents=True, exist_ok=True)
            temporary_db = target / "finops.db.tmp"
            src = self.db.connect()
            dst = sqlite3.connect(str(temporary_db))
            try:
                src.backup(dst)
                if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValidationError("复制的数据库完整性检查失败")
            finally:
                dst.close()
                src.close()
            os.replace(temporary_db, target / "finops.db")
            if self.files_root.is_dir():
                shutil.copytree(
                    self.files_root, target / "files"
                )
            if self.backup_root.is_dir():
                shutil.copytree(
                    self.backup_root, target / "backups"
                )
            set_data_dir(target)
            with sqlite3.connect(str(target / "finops.db")) as conn:
                conn.execute(
                    "INSERT INTO audit_log(user_id,action,entity_type,"
                    "entity_id,summary) VALUES (?,?,?,?,?)",
                    (
                        self.user_id,
                        "migrate_data_dir",
                        "system_setting",
                        None,
                        "数据目录切换：%s → %s"
                        % (source_root, target),
                    ),
                )
            return target
        except Exception:
            if not existed and target.exists():
                shutil.rmtree(target, ignore_errors=True)
            elif target.exists():
                for item in target.iterdir():
                    if item.is_dir():
                        shutil.rmtree(item, ignore_errors=True)
                    else:
                        try:
                            item.unlink()
                        except OSError:
                            pass
            raise

