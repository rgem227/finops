from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
)

from .widgets import CalendarPeriodEdit, DataTable, show_error


class PayrollImportDialog(QDialog):
    def __init__(self, ctx, parsed, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.parsed = parsed
        self.setWindowTitle("导入月度人员成本 · " + parsed["source_file"])
        self.resize(920, 560)
        root = QVBoxLayout(self)
        title = QLabel("工资表导入")
        title.setObjectName("pageTitle")
        root.addWidget(title)
        info = QLabel(
            "文件：%s　可识别工资记录：%d 条　异常行：%d 条"
            % (
                parsed["source_file"],
                len(parsed["rows"]),
                len(parsed["errors"]),
            )
        )
        info.setObjectName("muted")
        root.addWidget(info)
        form = QFormLayout()
        self.period = CalendarPeriodEdit(
            parsed.get("suggested_period") or ctx.period()
        )
        self.period.setFixedWidth(130)
        form.addRow("导入月份 *", self.period)
        root.addLayout(form)
        if parsed.get("warning"):
            warning = QLabel(parsed["warning"])
            warning.setStyleSheet("color: #b26a00; font-weight: 600;")
            warning.setWordWrap(True)
            root.addWidget(warning)
        note = QLabel(
            "导入后先保存为草稿。该工资表不含单位承担的社保、公积金和其他费用，"
            "请在月度人员成本中补充后再确认。重复员工月份会自动跳过。"
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        root.addWidget(note)
        self.table = DataTable(
            [
                ("employee_no", "编号", "text", 60),
                ("employee_name", "姓名", "text", 110),
                ("base_salary_cents", "基本工资", "money", 100),
                ("gross_salary_cents", "应发工资", "money", 110),
                ("personal_deduction_cents", "个人扣缴", "money", 105),
                ("net_pay_cents", "实发工资", "money", 110),
            ]
        )
        self.table.set_rows(parsed["rows"])
        root.addWidget(self.table, 1)
        if parsed["errors"]:
            error_label = QLabel(
                "异常行（不导入）："
                + "；".join(
                    "第%d行 %s：%s"
                    % (
                        item["row"],
                        item.get("employee") or "",
                        item["error"],
                    )
                    for item in parsed["errors"][:5]
                )
            )
            error_label.setObjectName("muted")
            error_label.setWordWrap(True)
            root.addWidget(error_label)
        buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        buttons.button(QDialogButtonBox.Save).setText("开始导入")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._import)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _import(self):
        try:
            result = self.ctx.payroll_import.import_rows(
                self.parsed, self.period.period_text()
            )
            message = "新增草稿 %d 条，重复跳过 %d 条，异常 %d 条" % (
                result["inserted"],
                result["skipped"],
                len(result["errors"]),
            )
            if result["errors"]:
                message += "\n" + "\n".join(
                    "第%d行 %s：%s"
                    % (
                        item["row"],
                        item.get("employee") or "",
                        item["error"],
                    )
                    for item in result["errors"][:5]
                )
            QMessageBox.information(self, "导入完成", message)
            self.accept()
        except Exception as exc:
            show_error(self, exc)

