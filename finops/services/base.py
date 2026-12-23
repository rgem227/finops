from __future__ import annotations

from ..db import rows, row
from ..money import ValidationError


class BaseService:
    def __init__(self, db, user=None):
        self.db = db
        self.user = user or {}

    @property
    def user_id(self):
        return self.user.get("id")

    @property
    def role(self):
        return self.user.get("role") or "viewer"

    def can(self, permission_code):
        with self.db.read() as conn:
            result = row(
                conn,
                "SELECT allowed FROM role_permission "
                "WHERE role_code=? AND permission_code=?",
                (self.role, permission_code),
            )
        return bool(result and result["allowed"])

    def require_permission(self, permission_code, message=None):
        if not self.can(permission_code):
            raise ValidationError(
                message or "当前账号没有执行此操作的权限"
            )

    def require_any_permission(self, permission_codes, message=None):
        if not any(self.can(code) for code in permission_codes):
            raise ValidationError(
                message or "当前账号没有查看此数据的权限"
            )

    def require_finance(self):
        self.require_permission(
            "financial.confirm", "当前账号没有财务确认权限"
        )

    def require_admin(self):
        self.require_permission("system.admin", "当前账号没有系统管理权限")

    def require_editor(self):
        self.require_permission(
            "business.edit", "当前账号没有修改业务数据的权限"
        )

    def list_rows(self, sql, params=()):
        with self.db.read() as conn:
            return rows(conn, sql, params)

    def one_row(self, sql, params=()):
        with self.db.read() as conn:
            return row(conn, sql, params)

    def audit(self, conn, action, entity_type, entity_id, summary, changes=None):
        self.db.audit(
            conn, self.user_id, action, entity_type, entity_id, summary, changes
        )

