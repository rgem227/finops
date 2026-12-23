from __future__ import annotations

import datetime as dt

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from .widgets import (
    DataTable,
    FormDialog,
    PageHeader,
    button,
    confirm,
    connect_debounced_search,
    show_error,
)


TASK_TYPES = (
    "日常巡检",
    "故障处理",
    "电话支持",
    "现场支持",
    "需求变更",
    "部署升级",
    "培训",
    "驻场服务",
    "其他",
)
TASK_STATUS_ITEMS = [
    ("待处理", "pending"),
    ("处理中", "working"),
    ("待客户确认", "accepting"),
    ("已完成", "completed"),
    ("已取消", "cancelled"),
]


class MaintenanceTasksPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader(
            "运维任务与工作量",
            "只有运维合同维护任务人日；销售、实施项目继续按交付期自动分摊，不填工时",
        )
        self.task_buttons = {}
        can_edit = ctx.permissions.can("business.edit")
        for text, primary, slot in (
            ("新增任务", True, self._add_task),
            ("编辑任务", False, self._edit_task),
            ("删除任务", False, self._delete_task),
        ):
            item = header.add_action(button(text, primary))
            item.clicked.connect(slot)
            item.setEnabled(can_edit)
            self.task_buttons[text] = item
        root.addWidget(header)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(
            "任务编号、任务名称、运维合同或工作内容"
        )
        connect_debounced_search(self.search, self.refresh)
        self.status_filter = QComboBox()
        self.status_filter.setFixedWidth(130)
        self.status_filter.addItem("全部状态", "")
        for label, value in TASK_STATUS_ITEMS:
            self.status_filter.addItem(label, value)
        self.status_filter.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.status_filter)
        root.addLayout(filters)
        splitter = QSplitter(Qt.Vertical)
        task_box = QWidget()
        task_layout = QVBoxLayout(task_box)
        task_layout.setContentsMargins(0, 0, 0, 0)
        task_layout.addWidget(QLabel("运维任务"))
        self.task_table = DataTable(
            [
                ("task_no", "任务编号", "text", 125),
                ("contract_no", "运维合同", "text", 135),
                ("contract_name", "合同名称", "text", 170),
                ("title", "任务名称", "text", 200),
                ("task_type", "任务类型", "text", 95),
                ("owner_employee_name", "负责人", "text", 95),
                ("planned_start_date", "计划开始", "text", 100),
                ("planned_end_date", "计划完成", "text", 100),
                ("status_name", "状态", "tag", 95),
                ("estimated_person_days", "预计人日", "text", 80),
                ("actual_person_days", "实际人日", "text", 80),
            ]
        )
        self.task_table.set_tag_style(
            "status_name",
            {
                "待处理": ("#b26a00", "#fff2d9"),
                "处理中": ("#1769e0", "#eaf2ff"),
                "待客户确认": ("#7c3aed", "#f3e8ff"),
                "已完成": ("#18794e", "#e7f4ef"),
                "已取消": ("#697586", "#eef1f4"),
            },
        )
        self.task_table.itemSelectionChanged.connect(self._task_changed)
        self.task_table.doubleClicked.connect(lambda _: self._edit_task())
        task_layout.addWidget(self.task_table, 1)
        splitter.addWidget(task_box)
        workload_box = QWidget()
        workload_layout = QVBoxLayout(workload_box)
        workload_layout.setContentsMargins(0, 8, 0, 0)
        workload_header = QHBoxLayout()
        self.workload_label = QLabel("请选择上方任务查看参与人员人日")
        workload_header.addWidget(self.workload_label, 1)
        self.workload_buttons = {}
        for text, primary, slot in (
            ("登记人日", True, self._add_workload),
            ("编辑人日", False, self._edit_workload),
            ("删除人日", False, self._delete_workload),
        ):
            item = button(text, primary, danger=text == "删除人日")
            item.clicked.connect(slot)
            item.setEnabled(can_edit)
            workload_header.addWidget(item)
            self.workload_buttons[text] = item
        workload_layout.addLayout(workload_header)
        self.workload_table = DataTable(
            [
                ("work_date", "工作日期", "text", 110),
                ("employee_name", "参与员工", "text", 110),
                ("department", "部门", "text", 120),
                ("person_days", "人日", "text", 75),
                ("remark", "工作说明", "text", 0),
            ]
        )
        workload_layout.addWidget(self.workload_table, 1)
        splitter.addWidget(workload_box)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)

    def refresh(self, *args):
        self.task_table.set_rows(
            self.ctx.maintenance.list_tasks(
                status=self.status_filter.currentData() or "",
                search=self.search.text().strip(),
            )
        )
        self._task_changed()

    def _selected_task(self):
        return self.task_table.selected_row()

    def _task_changed(self):
        task = self._selected_task()
        if not task:
            self.workload_label.setText(
                "请选择上方任务查看参与人员人日"
            )
            self.workload_table.set_rows([])
            return
        self.workload_label.setText(
            "任务 %s · %s　有效人日合计 %s"
            % (
                task["task_no"],
                task["title"],
                task.get("actual_person_days") or 0,
            )
        )
        self.workload_table.set_rows(
            self.ctx.maintenance.list_workloads(task["id"])
        )

    def _task_dialog(self, row=None):
        row = row or {}
        contracts = [
            item
            for item in self.ctx.contract.list_contracts()
            if item.get("contract_type") == "运维"
        ]
        employees = self.ctx.master.list_entity(
            "employee", active_only=True
        )
        dlg = FormDialog(
            "编辑运维任务" if row else "新增运维任务", 660, self
        )
        dlg.add_combo(
            "contract_id",
            "所属运维合同 *",
            [
                (
                    "%s · %s"
                    % (
                        item["contract_no"],
                        item.get("contract_name") or "",
                    ),
                    item["id"],
                )
                for item in contracts
            ],
            row.get("contract_id"),
        )
        dlg.form.addRow(
            "任务编号",
            QLabel(
                row.get("task_no", "")
                if row
                else "保存后自动生成"
            ),
        )
        dlg.add_line("title", "任务名称 *", row.get("title", ""))
        dlg.add_combo(
            "task_type",
            "任务类型",
            [(item, item) for item in TASK_TYPES],
            row.get("task_type", "故障处理"),
        )
        dlg.add_combo(
            "status",
            "任务状态",
            TASK_STATUS_ITEMS,
            row.get("status", "pending"),
        )
        dlg.add_combo(
            "priority",
            "优先级",
            [(item, item) for item in ("高", "中", "低")],
            row.get("priority", "中"),
        )
        dlg.add_combo(
            "owner_employee_id",
            "负责人",
            [("未指定", None)]
            + [
                (
                    "%s · %s" % (e["name"], e.get("department") or ""),
                    e["id"],
                )
                for e in employees
            ],
            row.get("owner_employee_id"),
        )
        dlg.add_date(
            "planned_start_date",
            "计划开始日",
            row.get("planned_start_date", ""),
        )
        dlg.add_date(
            "planned_end_date",
            "计划完成日",
            row.get("planned_end_date", ""),
        )
        dlg.add_date(
            "completed_date",
            "实际完成日",
            row.get("completed_date", ""),
        )
        dlg.add_line(
            "estimated_person_days",
            "预计人日",
            row.get("estimated_person_days", "0"),
        )
        dlg.add_text(
            "description",
            "工作内容",
            row.get("description", ""),
            70,
        )
        dlg.add_text(
            "result", "处理结果", row.get("result", ""), 65
        )
        dlg.add_check(
            "customer_confirmed",
            "客户已确认",
            bool(row.get("customer_confirmed")),
        )
        dlg.add_text(
            "remark", "备注", row.get("remark", ""), 50
        )
        return dlg

    def _refresh_task(self):
        self.refresh()

    def _add_task(self):
        dlg = self._task_dialog()
        if dlg.save_with(
            lambda d: self.ctx.maintenance.save_task(d.values())
        ):
            self._refresh_task()

    def _edit_task(self):
        row = self._selected_task()
        if not row:
            return
        dlg = self._task_dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.maintenance.save_task(
                d.values(), row["id"]
            )
        ):
            self._refresh_task()

    def _delete_task(self):
        row = self._selected_task()
        if not row:
            return
        if confirm(
            self,
            "删除运维任务",
            "确定删除任务“%s”？" % row["title"],
        ):
            try:
                self.ctx.maintenance.delete_task(row["id"])
                self._refresh_task()
            except Exception as exc:
                show_error(self, exc)

    def _workload_dialog(self, task, row=None):
        row = row or {}
        employees = self.ctx.master.list_entity(
            "employee", active_only=True
        )
        dlg = FormDialog("登记运维人日", 520, self)
        dlg.add_combo(
            "employee_id",
            "参与员工 *",
            [
                (
                    "%s · %s" % (e["name"], e.get("department") or ""),
                    e["id"],
                )
                for e in employees
            ],
            row.get("employee_id") or task.get("owner_employee_id"),
        )
        dlg.add_date(
            "work_date",
            "工作日期 *",
            row.get("work_date") or dt.date.today().isoformat(),
        )
        dlg.add_line(
            "person_days", "人日 *", row.get("person_days", "1")
        )
        dlg.add_text(
            "remark", "工作说明", row.get("remark", ""), 65
        )
        return dlg

    def _add_workload(self):
        task = self._selected_task()
        if not task:
            QMessageBox.information(self, "提示", "请先选择运维任务")
            return
        dlg = self._workload_dialog(task)
        if dlg.save_with(
            lambda d: self.ctx.maintenance.save_workload(
                task["id"], d.values()
            )
        ):
            self._refresh_task()

    def _edit_workload(self):
        task = self._selected_task()
        row = self.workload_table.selected_row()
        if not task or not row:
            return
        dlg = self._workload_dialog(task, row)
        if dlg.save_with(
            lambda d: self.ctx.maintenance.save_workload(
                task["id"], d.values(), row["id"]
            )
        ):
            self._refresh_task()

    def _delete_workload(self):
        row = self.workload_table.selected_row()
        if not row:
            return
        if confirm(self, "删除人日", "确定删除该条人日记录？"):
            try:
                self.ctx.maintenance.delete_workload(row["id"])
                self._refresh_task()
            except Exception as exc:
                show_error(self, exc)


class MaintenanceCostPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader(
            "运维成本",
            "运维人工成本按已完成任务的有效人日分摊；未登记人日进入闲置成本",
        )
        self.mode_button = header.add_action(
            button("设置分摊方式", True)
        )
        self.mode_button.clicked.connect(self._set_mode)
        self.mode_button.setEnabled(
            ctx.permissions.can("financial.confirm")
        )
        root.addWidget(header)
        self.info = QLabel("")
        self.info.setObjectName("muted")
        root.addWidget(self.info)
        splitter = QSplitter(Qt.Vertical)
        mode_box = QWidget()
        mode_layout = QVBoxLayout(mode_box)
        mode_layout.setContentsMargins(0, 0, 0, 0)
        mode_layout.addWidget(
            QLabel("员工月度成本分摊方式（同一员工同月只选择一种口径）")
        )
        self.mode_table = DataTable(
            [
                ("employee_no", "工号", "text", 90),
                ("employee_name", "员工", "text", 100),
                ("department", "部门", "text", 120),
                ("project_state", "交付项目", "text", 80),
                ("maintenance_days", "运维人日", "text", 85),
                ("mode_name", "成本分摊方式", "tag", 110),
            ]
        )
        self.mode_table.set_tag_style(
            "mode_name",
            {
                "按交付期": ("#1769e0", "#eaf2ff"),
                "按运维人日": ("#18794e", "#e7f4ef"),
                "待选择": ("#c43c4a", "#fdebed"),
            },
        )
        mode_layout.addWidget(self.mode_table, 1)
        splitter.addWidget(mode_box)
        cost_box = QWidget()
        cost_layout = QVBoxLayout(cost_box)
        cost_layout.setContentsMargins(0, 8, 0, 0)
        cost_layout.addWidget(QLabel("运维合同成本汇总"))
        self.cost_table = DataTable(
            [
                ("contract_no", "运维合同", "text", 145),
                ("contract_name", "合同名称", "text", 190),
                ("customer_name", "客户", "text", 160),
                ("person_days", "有效人日", "text", 85),
                ("labor_cents", "运维人工", "money", 110),
                ("travel_cents", "差旅费用", "money", 110),
                ("direct_cents", "直接成本", "money", 110),
                ("total_cost_cents", "运维总成本", "money", 125),
            ]
        )
        cost_layout.addWidget(self.cost_table, 1)
        splitter.addWidget(cost_box)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        root.addWidget(splitter, 1)

    def refresh(self, *args):
        period = self.ctx.period()
        self.mode_table.set_rows(
            self.ctx.maintenance.allocation_mode_overview(period)
        )
        self.cost_table.set_rows(
            self.ctx.maintenance.cost_summary(period)
        )
        self.info.setText(
            "当前期间：%s　运维成本 = 运维人工 + 已确认差旅 + 已确认直接成本"
            % period
        )

    def _set_mode(self):
        row = self.mode_table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择员工")
            return
        period = self.ctx.period()
        current = row.get("explicit_mode") or (
            "maintenance"
            if row.get("resolved_mode") == "maintenance"
            else "delivery"
        )
        dlg = FormDialog(
            "设置 %s 成本分摊方式" % row["employee_name"], 470, self
        )
        dlg.add_combo(
            "mode",
            "本月分摊方式 *",
            [
                ("按项目交付期（不填工时）", "delivery"),
                ("按运维任务人日", "maintenance"),
            ],
            current,
        )
        if dlg.save_with(
            lambda d: self.ctx.maintenance.set_employee_mode(
                row["employee_id"],
                period,
                d.value("mode"),
            )
        ):
            self.refresh()
