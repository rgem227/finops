from __future__ import annotations

import contextlib
import json
import sqlite3
from pathlib import Path

from .config import database_path
from .schema import MIGRATIONS


class Database:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path is not None else database_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.migrate()

    def connect(self):
        conn = sqlite3.connect(
            str(self.path), timeout=10, isolation_level=None, check_same_thread=False
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    @contextlib.contextmanager
    def transaction(self):
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @contextlib.contextmanager
    def read(self):
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    def migrate(self):
        conn = self.connect()
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migration "
                "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL "
                "DEFAULT (datetime('now','localtime')))"
            )
            applied = {
                r["version"]
                for r in conn.execute("SELECT version FROM schema_migration")
            }
            for version, sql in MIGRATIONS:
                if version in applied:
                    continue
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_migration(version) VALUES (?)", (version,)
                )
            self._seed_reference(conn)
        finally:
            conn.close()

    def _seed_reference(self, conn):
        # 只初始化系统字典，不创建任何业务演示数据。
        conn.executemany(
            "INSERT OR IGNORE INTO product_line(name,sort_order) VALUES (?,?)",
            [
                ("DRG", 1),
                ("合理用药", 2),
                ("基金监管", 3),
                ("运维费用", 4),
                ("其他", 5),
            ],
        )
        conn.executemany(
            "INSERT OR IGNORE INTO expense_category(name,sort_order) VALUES (?,?)",
            [
                ("主营业务成本", 1),
                ("管理费用", 2),
                ("财务费用", 3),
                ("税金及附加", 4),
                ("营业外支出", 5),
                ("其他成本费用", 6),
            ],
        )
        cats = {
            r["name"]: r["id"]
            for r in conn.execute("SELECT id,name FROM expense_category")
        }
        defaults = [
            ("主营业务成本", "日常运营成本"),
            ("主营业务成本", "外包服务费"),
            ("管理费用", "职工薪酬"),
            ("管理费用", "办公费"),
            ("管理费用", "固定资产折旧"),
            ("管理费用", "服务费"),
            ("管理费用", "安全培训费"),
            ("管理费用", "差旅费"),
            ("财务费用", "手续费"),
            ("税金及附加", "税金及附加"),
            ("其他成本费用", "其他"),
        ]
        conn.executemany(
            "INSERT OR IGNORE INTO expense_type(category_id,name) VALUES (?,?)",
            [(cats[c], n) for c, n in defaults if c in cats],
        )
        conn.executemany(
            "INSERT OR IGNORE INTO travel_expense_item(name,sort_order) VALUES (?,?)",
            [("交通费", 1), ("住宿费", 2), ("餐费", 3), ("补助", 4), ("其他", 5)],
        )
        conn.execute(
            "INSERT OR IGNORE INTO system_setting(key,value,remark) VALUES "
            "('costing.version','v1','正式版成本计算口径')"
        )
        conn.commit()

    def audit(
        self,
        conn,
        user_id,
        action,
        entity_type,
        entity_id,
        summary,
        changes=None,
    ):
        conn.execute(
            "INSERT INTO audit_log"
            "(user_id,action,entity_type,entity_id,summary,changes_json) "
            "VALUES (?,?,?,?,?,?)",
            (
                user_id,
                action,
                entity_type,
                entity_id,
                summary,
                json.dumps(changes, ensure_ascii=False) if changes else None,
            ),
        )


def rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def row(conn, sql, params=()):
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r else None

