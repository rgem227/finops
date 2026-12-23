from __future__ import annotations

from ..db import row, rows
from ..money import ValidationError
from .base import BaseService


ROLE_ORDER = [
    ("finance", "财务"),
    ("project", "项目人员"),
    ("business", "商务"),
    ("viewer", "只读分析"),
    ("admin", "系统管理员"),
]

PERMISSION_DEFINITIONS = [
    ("business.view", "业务查看", "查看合同、收入、成本、资金和报表数据"),
    ("business.edit", "业务维护", "新增、修改、确认前草稿、项目和资金等业务记录"),
    ("financial.confirm", "财务确认", "确认合同、发票、回款、成本、收入及匹配关系"),
    ("data.import", "数据导入", "导入银行对账单和工资表"),
    ("data.export", "数据导出", "从报表中心导出 Excel"),
    ("period.close", "期间关账", "确认成本快照后执行关账，管理员可重开"),
    ("basic.view", "基础资料查看", "查看客户、代理、员工、账户、开票主体等"),
    ("basic.edit", "基础资料维护", "新增、修改和停用基础资料"),
    ("report.view", "经营分析查看", "查看驾驶舱、经营分析和报表中心"),
    ("audit.view", "审计日志查看", "查看操作和导入导出审计记录"),
    ("system.users", "用户管理", "新增、停用用户及重置密码"),
    ("system.settings", "系统参数", "修改系统参数和显示规则"),
    ("system.backup", "备份数据库", "创建数据库备份"),
    ("system.restore", "恢复数据库", "从备份恢复正式数据库"),
    ("system.admin", "系统管理", "管理员入口和权限矩阵维护"),
    ("lead.view", "线索查看", "查看线索、商机、跟进待办和转化分析"),
    ("lead.edit", "线索维护", "新增、编辑线索和联系人"),
    ("lead.followup", "跟进维护", "录入跟进记录、待办和推进阶段"),
    ("lead.convert", "线索转合同", "将赢单线索转为合同草稿"),
    ("lead.manage", "线索管理", "重新分配负责人或关闭无效线索"),
]


class PermissionService(BaseService):
    def can_role(self, role, permission_code):
        with self.db.read() as conn:
            result = row(
                conn,
                "SELECT allowed FROM role_permission "
                "WHERE role_code=? AND permission_code=?",
                (role, permission_code),
            )
        return bool(result and result["allowed"])

    def can(self, permission_code):
        return self.can_role(self.role, permission_code)

    def matrix(self):
        data = {}
        with self.db.read() as conn:
            for r in conn.execute(
                "SELECT role_code,permission_code,allowed "
                "FROM role_permission"
            ):
                data[(r["role_code"], r["permission_code"])] = bool(
                    r["allowed"]
                )
        result = []
        for code, label, description in PERMISSION_DEFINITIONS:
            item = {
                "code": code,
                "label": label,
                "description": description,
            }
            for role, role_name in ROLE_ORDER:
                item[role] = data.get((role, code), False)
            result.append(item)
        return result

    def set_permission(self, role, permission_code, allowed):
        if not self.can("system.admin"):
            raise ValidationError("只有系统管理员可以修改角色权限")
        valid_roles = {r for r, _ in ROLE_ORDER}
        valid_permissions = {p[0] for p in PERMISSION_DEFINITIONS}
        if role not in valid_roles:
            raise ValidationError("角色无效")
        if permission_code not in valid_permissions:
            raise ValidationError("权限代码无效")
        if role == "admin" and permission_code == "system.admin" and not allowed:
            raise ValidationError("系统管理员必须保留系统管理权限")
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO role_permission(role_code,permission_code,allowed,"
                "updated_by,updated_at) VALUES (?,?,?,?,datetime('now','localtime')) "
                "ON CONFLICT(role_code,permission_code) DO UPDATE SET "
                "allowed=excluded.allowed,updated_by=excluded.updated_by,"
                "updated_at=excluded.updated_at",
                (role, permission_code, 1 if allowed else 0, self.user_id),
            )
            self.audit(
                conn,
                "permission",
                "role_permission",
                None,
                "%s · %s → %s"
                % (role, permission_code, "允许" if allowed else "拒绝"),
            )

