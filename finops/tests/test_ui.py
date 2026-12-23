from __future__ import annotations

import os
import tempfile
import unittest
import datetime as dt
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QPushButton,
)

from finops.db import Database
from finops.services import SystemService
from finops.ui.main_window import LOGO_PATH, MainWindow, NAVIGATION
from finops.ui.app import LoginDialog
from finops.ui.attachment_dialog import AttachmentDialog
from finops.ui.pages_revenue import AllocationDialog
from finops.ui.pages_leads import LeadDetailDialog
from finops.ui.pages_help import GUIDE_STEPS, HELP_IMAGE_DIR
from finops.ui.theme import QSS
from finops.ui.warranty_renewal_dialog import WarrantyRenewalDialog
from finops.ui.widgets import (
    CalendarDateEdit,
    CalendarDateTimeEdit,
    CalendarPeriodEdit,
    DataTable,
    FormDialog,
    connect_debounced_search,
)


class MainWindowSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(QSS)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="finops_ui_test_")
        self.db = Database(Path(self.tmp.name) / "finops.db")
        service = SystemService(self.db)
        service.create_user("admin", "管理员", "admin1234", "admin")
        self.user = service.authenticate("admin", "admin1234")
        self.window = MainWindow(
            self.db,
            self.user,
            attachment_root=Path(self.tmp.name) / "files",
        )

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        self.tmp.cleanup()

    def test_all_50_pages_can_be_created_and_refreshed(self):
        keys = []
        for key, label, children in NAVIGATION:
            if children is None:
                keys.append(key)
            else:
                keys.extend(child_key for child_key, child_label in children)
        self.assertEqual(len(keys), 50)
        for key in keys:
            self.window.navigate(key)
            page = self.window._page(key)
            self.assertIsNotNone(page, key)

    def test_attachment_column_shows_paperclip_only_when_present(self):
        table = DataTable([("attachment_count", "附件", "attachment")])
        table.set_rows([{"attachment_count": 0}, {"attachment_count": 2}])
        self.assertTrue(table.item(0, 0).icon().isNull())
        self.assertFalse(table.item(1, 0).icon().isNull())
        self.assertEqual(table.item(1, 0).text(), "2")
        self.assertIn("2 个附件", table.item(1, 0).toolTip())

    def test_table_uses_smooth_left_to_right_scrolling(self):
        table = DataTable([("value", "列", "text", 300)])
        self.assertEqual(
            table.verticalScrollMode(), QAbstractItemView.ScrollPerPixel
        )
        self.assertEqual(
            table.horizontalScrollMode(), QAbstractItemView.ScrollPerPixel
        )
        self.assertFalse(table.horizontalScrollBar().invertedAppearance())
        self.assertFalse(table.horizontalScrollBar().invertedControls())
        self.assertFalse(table.verticalScrollBar().invertedAppearance())

    def test_table_sorting_uses_numeric_values_and_keeps_row_data(self):
        table = DataTable(
            [
                ("name", "名称", "text"),
                ("amount", "金额", "money"),
                ("state", "状态", "tag"),
            ]
        )
        table.set_tag_style(
            "state", {"已全部回款": ("#18794e", "#e7f4ef")}
        )
        table.set_rows(
            [
                {"id": 1, "name": "甲", "amount": 10000, "state": "已全部回款"},
                {"id": 2, "name": "乙", "amount": 2000, "state": "未全部回款"},
            ]
        )
        table.sort_by_column(1, Qt.AscendingOrder)
        self.assertEqual(table.item(0, 1).text(), "20.00")
        self.assertEqual(table.item(0, 2).text(), "未全部回款")
        table.sort_by_column(1, Qt.DescendingOrder)
        table.setCurrentCell(0, 0)
        self.assertEqual(table.selected_row()["id"], 1)
        self.assertEqual(table.item(0, 2).foreground().color().name(), "#18794e")
        self.assertTrue(table.select_by_id(1))
        self.assertEqual(table.selected_row()["id"], 1)

    def test_allocation_target_is_selected_automatically(self):
        ctx = self.window.ctx
        customer_id = ctx.master.save_entity(
            "customer", {"name": "核销测试客户"}
        )
        contract_id = ctx.contract.save_contract(
            {
                "contract_no": "ALLOC-TEST",
                "contract_name": "核销测试合同",
                "contract_type": "销售",
                "customer_id": customer_id,
                "total_amount": "100000",
                "commission_type": "none",
            }
        )
        ctx.contract.confirm_contract(contract_id)
        receipt_id = ctx.revenue.save_receipt(
            {
                "receipt_no": "ALLOC-RCP-1",
                "contract_id": contract_id,
                "receipt_date": "2026-12-20",
                "amount": "10000",
            }
        )
        ctx.revenue.confirm_receipt(receipt_id)
        receipts = [
            r
            for r in ctx.revenue.list_receipts()
            if r["id"] == receipt_id
        ]
        dialog = AllocationDialog(ctx, receipts)
        self.assertEqual(dialog.contract_combo.currentData(), contract_id)
        self.assertFalse(dialog.contract_combo.isEnabled())
        self.assertEqual(dialog.type_combo.currentData(), "contract")
        self.assertEqual(dialog.target_combo.currentData(), contract_id)
        self.assertEqual(dialog.amount.text(), "10000.00")

    def test_login_dialog_uses_login_button(self):
        dialog = LoginDialog()
        self.assertEqual(
            dialog.buttons.button(QDialogButtonBox.Save).text(), "登录"
        )
        retry = LoginDialog(username="existing_user")
        self.assertEqual(retry.value("username"), "existing_user")
        self.assertEqual(retry.value("password"), "")

    def test_application_logo_is_loaded_in_title_and_window_icon(self):
        self.assertTrue(LOGO_PATH.is_file())
        self.assertIn("<svg", LOGO_PATH.read_text(encoding="utf-8"))
        self.assertFalse(self.window.windowIcon().isNull())
        logo = self.window.findChild(QSvgWidget, "brandLogo")
        self.assertIsNotNone(logo)
        self.assertEqual((logo.width(), logo.height()), (38, 38))

    def test_date_period_and_datetime_widgets_use_calendar_popups(self):
        date_edit = CalendarDateEdit("2026-12-23")
        self.assertTrue(date_edit.calendarPopup())
        self.assertEqual(date_edit.date_text(), "2026-12-23")
        date_edit.set_date("")
        self.assertEqual(date_edit.date_text(), "")
        self.assertEqual(
            date_edit.date().toString("yyyy-MM"),
            dt.date.today().strftime("%Y-%m"),
        )
        self.assertEqual(
            "%04d-%02d"
            % (
                date_edit.calendarWidget().yearShown(),
                date_edit.calendarWidget().monthShown(),
            ),
            dt.date.today().strftime("%Y-%m"),
        )
        period_edit = CalendarPeriodEdit("2026-12")
        self.assertTrue(period_edit.calendarPopup())
        self.assertEqual(period_edit.period_text(), "2026-12")
        datetime_edit = CalendarDateTimeEdit("2026-12-23 10:30")
        self.assertTrue(datetime_edit.calendarPopup())
        self.assertEqual(
            datetime_edit.datetime_text(), "2026-12-23 10:30"
        )
        form = FormDialog("日期控件测试", 460)
        form.add_date("date_value", "日期", "2026-12-23")
        form.add_period("period_value", "期间", "2026-12")
        form.add_datetime(
            "datetime_value", "时间", "2026-12-23 10:30"
        )
        self.assertEqual(form.value("date_value"), "2026-12-23")
        self.assertEqual(form.value("period_value"), "2026-12")
        self.assertEqual(
            form.value("datetime_value"), "2026-12-23 10:30"
        )
        calendar_page = self.window._page("calendar")
        calendar_dialog = calendar_page._dialog()
        self.assertEqual(
            calendar_dialog.value("cal_date"),
            dt.date.today().isoformat(),
        )

    def test_accounting_period_defaults_to_current_natural_month(self):
        self.window.ctx.system.set_setting(
            "ui.default_period", "2024-03"
        )
        window = MainWindow(
            self.db,
            self.user,
            attachment_root=Path(self.tmp.name) / "period_files",
        )
        try:
            self.assertEqual(
                window.current_period(),
                dt.date.today().strftime("%Y-%m"),
            )
            self.assertTrue(window.period_edit.calendarPopup())
            self.assertTrue(window.cutoff.calendarPopup())
        finally:
            window.close()
            window.deleteLater()

    def test_software_update_page_shows_version_and_controls(self):
        from finops.config import APP_VERSION
        from finops.services.update import DEFAULT_MANIFEST_URL

        page = self.window._page("software_update")
        page.refresh()
        self.assertIn(APP_VERSION, page.version_label.text())
        self.assertIn("数据库版本", page.version_label.text())
        self.assertTrue(page.check_button.isEnabled())
        self.assertFalse(page.install_button.isEnabled())
        self.assertEqual(page.progress.value(), 0)
        self.assertEqual(page.url.text(), DEFAULT_MANIFEST_URL)

    def test_settings_page_exposes_data_directory_migration(self):
        page = self.window._page("settings")
        page.refresh()
        self.assertEqual(
            Path(page.data_dir.text()).resolve(),
            self.db.path.parent.resolve(),
        )
        self.assertTrue(page.choose_data_dir_button.isEnabled())
        self.assertTrue(page.migrate_data_dir_button.isEnabled())

    def test_money_table_has_filtered_summary_footer(self):
        table = DataTable(
            [
                ("name", "名称", "text"),
                ("amount", "金额", "money"),
            ]
        )
        table.set_rows(
            [
                {"name": "甲", "amount": 10000},
                {"name": "乙", "amount": 2000},
            ]
        )
        count_label = table._summary_bar.findChild(
            QLabel, "tableSummaryCount"
        )
        value_label = table._summary_bar.findChild(
            QLabel, "tableSummaryValue"
        )
        self.assertEqual(count_label.text(), "当前筛选 2 条")
        self.assertIn("120.00", value_label.text())
        table.set_rows([{"name": "乙", "amount": 2000}])
        self.app.processEvents()
        self.assertEqual(
            table._summary_bar.findChild(QLabel, "tableSummaryCount").text(),
            "当前筛选 1 条",
        )
        self.assertIn(
            "20.00",
            table._summary_bar.findChild(QLabel, "tableSummaryValue").text(),
        )

    def test_large_table_renders_500_rows_per_page_and_sorts_all_rows(self):
        table = DataTable(
            [
                ("id", "编号", "int"),
                ("amount", "金额", "money"),
            ],
            page_size=500,
        )
        table.set_rows(
            [{"id": i, "amount": i} for i in range(1, 1206)]
        )
        self.assertEqual(table.rowCount(), 500)
        total_label = table._summary_bar.findChild(
            QLabel, "tableSummaryValue"
        )
        self.assertIn("7,266.15", total_label.text())
        table.next_page()
        self.assertEqual(table.rowCount(), 500)
        table.next_page()
        self.assertEqual(table.rowCount(), 205)
        table.sort_by_column(1, Qt.DescendingOrder)
        table.setCurrentCell(0, 0)
        self.assertEqual(table.selected_row()["id"], 1205)
        page_label = table._summary_bar.findChild(QLabel, "tablePageLabel")
        self.assertIn("第 1 / 3 页", page_label.text())

    def test_summary_bar_sits_above_horizontal_scrollbar(self):
        table = DataTable(
            [
                ("c%d" % i, "列%d" % i, "text", 180)
                for i in range(8)
            ]
        )
        table.set_rows(
            [
                {"c%d" % i: "值%d" % i for i in range(8)}
                for _ in range(80)
            ]
        )
        table.resize(520, 320)
        table.show()
        self.app.processEvents()
        hbar = table.horizontalScrollBar()
        self.assertTrue(hbar.isVisible())
        hbar_top = hbar.mapTo(table, QPoint(0, 0)).y()
        footer_bottom = table._summary_bar.geometry().bottom()
        self.assertLess(footer_bottom, hbar_top)

    def test_ledger_page_has_direction_filter(self):
        page = self.window._page("ledger")
        self.assertGreater(page.search.maximumWidth(), 1000)
        self.assertEqual(page.direction_filter.width(), 150)
        self.assertEqual(
            [page.direction_filter.itemText(i) for i in range(3)],
            ["全部收支", "收入", "支出"],
        )
        self.assertEqual(
            [page.direction_filter.itemData(i) for i in range(3)],
            ["", "收入", "支出"],
        )

    def test_roles_page_has_editable_permission_matrix(self):
        page = self.window._page("roles")
        page.refresh()
        self.assertEqual(page.table.rowCount(), 20)
        admin_system_cell = page.table.cellWidget(14, 6)
        checkbox = admin_system_cell.findChild(QCheckBox)
        self.assertTrue(checkbox.isChecked())
        self.assertFalse(checkbox.isEnabled())

    def test_report_center_lists_reports_and_preview(self):
        page = self.window._page("reports")
        page.refresh()
        self.assertEqual(page.report_combo.count(), 8)
        self.assertIsNotNone(page.table)
        self.assertTrue(page.export_button.isEnabled())

    def test_lead_detail_includes_requirement_and_quote_tabs(self):
        lead_id = self.window.ctx.leads.save_lead(
            {
                "title": "界面测试线索",
                "customer_name_draft": "未建档测试客户",
                "owner_user_id": self.user["id"],
                "estimated_amount": "50000",
            }
        )
        dialog = LeadDetailDialog(self.window.ctx, lead_id)
        self.assertEqual(
            [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())],
            ["联系人", "用户需求", "方案报价", "跟进时间线", "跟进待办", "阶段历史"],
        )

    def test_lead_ledger_shows_contact_name(self):
        lead_id = self.window.ctx.leads.save_lead(
            {
                "title": "联系人显示测试线索",
                "customer_name_draft": "测试客户",
                "owner_user_id": self.user["id"],
            }
        )
        self.window.ctx.leads.save_contact(
            lead_id,
            {
                "name": "王主任",
                "wechat": "wang_dr",
                "is_primary": True,
            },
        )
        page = self.window._page("leads")
        page.refresh()
        self.assertEqual(page.table.rowCount(), 1)
        columns = {
            page.table.horizontalHeaderItem(index).text(): index
            for index in range(page.table.columnCount())
        }
        self.assertEqual(
            page.table.item(0, columns["联系人"]).text(), "王主任"
        )
        self.assertRegex(
            page.table.item(0, columns["创建时间"]).text(),
            r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$",
        )

    def test_contact_table_and_dialog_include_wechat(self):
        lead_id = self.window.ctx.leads.save_lead(
            {
                "title": "联系人微信测试线索",
                "customer_name_draft": "测试客户",
                "owner_user_id": self.user["id"],
            }
        )
        self.window.ctx.leads.save_contact(
            lead_id,
            {
                "name": "李经理",
                "wechat": "limanager",
                "is_primary": True,
            },
        )
        dialog = LeadDetailDialog(self.window.ctx, lead_id)
        columns = {
            dialog.contacts.horizontalHeaderItem(index).text(): index
            for index in range(dialog.contacts.columnCount())
        }
        self.assertIn("微信", columns)
        self.assertEqual(
            dialog.contacts.item(0, columns["微信"]).text(), "limanager"
        )
        edit_dialog = dialog._contact_dialog(
            self.window.ctx.leads.list_contacts(lead_id)[0]
        )
        self.assertEqual(edit_dialog.value("wechat"), "limanager")

    def test_attachment_upload_button_label_matches_document_mode(self):
        lead_id = self.window.ctx.leads.save_lead(
            {
                "title": "附件按钮测试线索",
                "customer_name_draft": "测试客户",
                "owner_user_id": self.user["id"],
            }
        )
        documents_dialog = AttachmentDialog(
            self.window.ctx,
            "lead",
            lead_id,
            "线索",
            documents=True,
        )
        pdf_dialog = AttachmentDialog(
            self.window.ctx,
            "lead",
            lead_id,
            "线索",
            documents=False,
        )
        document_buttons = {
            item.text() for item in documents_dialog.findChildren(QPushButton)
        }
        pdf_buttons = {
            item.text() for item in pdf_dialog.findChildren(QPushButton)
        }
        self.assertIn("上传", document_buttons)
        self.assertNotIn("上传 PDF", document_buttons)
        self.assertIn("上传 PDF", pdf_buttons)

    def test_lead_attachment_defaults_to_document_mode_and_uploads(self):
        lead_id = self.window.ctx.leads.save_lead(
            {
                "title": "默认文档上传测试线索",
                "customer_name_draft": "测试客户",
                "owner_user_id": self.user["id"],
            }
        )
        dialog = AttachmentDialog(
            self.window.ctx,
            "lead",
            lead_id,
            "线索",
        )
        self.assertTrue(dialog.documents)
        self.assertIsNotNone(dialog.category)
        self.assertIn(
            "上传",
            {item.text() for item in dialog.findChildren(QPushButton)},
        )
        source = Path(self.tmp.name) / "线索资料.pdf"
        source.write_bytes(b"%PDF-1.4\n%%EOF")
        with patch(
            "finops.ui.attachment_dialog.QFileDialog.getOpenFileNames",
            return_value=([str(source)], "PDF"),
        ), patch(
            "finops.ui.attachment_dialog.QMessageBox.information"
        ), patch(
            "finops.ui.attachment_dialog.QMessageBox.warning"
        ) as warning:
            dialog._upload()
            self.assertEqual(warning.call_count, 0)
        self.assertEqual(dialog.table.rowCount(), 1)
        stored = self.window.ctx.attachments.absolute_path(
            self.window.ctx.attachments.list_attachments("lead", lead_id)[0]
        )
        self.assertTrue(
            str(stored.resolve()).startswith(str(Path(self.tmp.name).resolve()))
        )

    def test_viewer_travel_actions_are_disabled(self):
        system = self.window.ctx.system
        system.create_user(
            "ui_viewer",
            "只读用户",
            "viewer123",
            "viewer",
            actor_id=self.user["id"],
        )
        viewer = system.authenticate("ui_viewer", "viewer123")
        window = MainWindow(
            self.db,
            viewer,
            attachment_root=Path(self.tmp.name) / "viewer_files",
        )
        try:
            page = window._page("travel")
            self.assertFalse(page.buttons["新增出差单"].isEnabled())
            self.assertFalse(page.buttons["删除草稿"].isEnabled())
            self.assertFalse(page.buttons["确认"].isEnabled())
        finally:
            window.close()
            window.deleteLater()

    def test_dashboard_shows_trends_cost_structure_and_expanded_todos(self):
        page = self.window._page("dashboard")
        page.refresh()
        self.assertEqual(len(page.trend_chart.categories), 6)
        self.assertEqual(len(page.trend_chart.series), 3)
        self.assertEqual(
            page.cost_chart.categories,
            ["人员成本", "差旅费用", "公司成本"],
        )
        todo_kinds = {
            page.todo.item(index, 0).text()
            for index in range(page.todo.rowCount())
        }
        self.assertIn("逾期线索跟进", todo_kinds)
        self.assertIn("草稿人员成本", todo_kinds)
        self.assertIn("草稿收支明细", todo_kinds)
        self.assertEqual(page.risk_tabs.count(), 4)
        self.assertEqual(
            set(page.risk_cards),
            {
                "outstanding",
                "warranty_due",
                "warranty_expired",
                "warranty_incomplete",
            },
        )
        self.assertIn("未回款合同", page.risk_tabs.tabText(0))
        self.assertIn("到期未续保", page.risk_tabs.tabText(2))
        page.todo.setCurrentCell(0, 0)
        page._todo_clicked(0, 0)
        self.assertEqual(page.risk_tabs.currentIndex(), 2)
        self.assertEqual(
            set(page.risk_buttons),
            {
                "查看合同",
                "关联续保合同",
                "取消关联",
                "标记不续保",
            },
        )
        page.expired_table.set_rows(
            [
                {
                    "id": 10,
                    "contract_id": 9,
                    "contract_no": "HT-RISK",
                    "contract_name": "风险测试合同",
                    "customer_name": "客户",
                    "warranty_end_date": "2026-12-01",
                    "days_overdue": 22,
                    "renewal_status": "待确认",
                    "renewal_contract_name": "WH-2028 · 2028年度运维合同",
                    "owner_name": "负责人",
                }
            ]
        )
        page.risk_tabs.setCurrentIndex(2)
        page.expired_table.selectRow(0)
        self.app.processEvents()
        self.assertTrue(page.risk_buttons["查看合同"].isEnabled())
        self.assertTrue(
            page.risk_buttons["关联续保合同"].isEnabled()
        )
        self.assertTrue(page.risk_buttons["取消关联"].isEnabled())

    def test_dashboard_scrolls_at_minimum_window_height(self):
        self.window.resize(1180, 720)
        self.window.show()
        self.window.navigate("dashboard")
        self.app.processEvents()
        page = self.window._page("dashboard")
        scrollbar = page.scroll.verticalScrollBar()
        self.assertGreater(scrollbar.maximum(), 0)
        scrollbar.setValue(scrollbar.maximum())
        self.app.processEvents()
        self.assertEqual(scrollbar.value(), scrollbar.maximum())

    def test_search_debounce_waits_for_typing_to_stop(self):
        edit = QLineEdit()
        calls = []
        connect_debounced_search(
            edit, lambda: calls.append("refresh"), delay=30
        )
        edit.setText("合同")
        self.app.processEvents()
        self.assertEqual(calls, [])
        self.assertTrue(edit._search_debounce_timer.isActive())
        QTest.qWait(300)
        self.assertEqual(calls, ["refresh"])

    def test_voucher_pages_expose_attachment_entry(self):
        for key in ("travel", "cost_expenses", "receipts", "refunds"):
            page = self.window._page(key)
            buttons = {
                item.text() for item in page.findChildren(QPushButton)
            }
            headers = {
                page.table.horizontalHeaderItem(index).text()
                for index in range(page.table.columnCount())
            }
            self.assertIn("附件", buttons, key)
            self.assertIn("附件", headers, key)

    def test_user_guide_has_searchable_steps_and_screenshots(self):
        page = self.window._page("user_guide")
        page.refresh()
        self.assertEqual(len(page.card_widgets), len(GUIDE_STEPS))
        self.assertEqual(len(GUIDE_STEPS), 16)
        self.assertTrue(
            all(
                (HELP_IMAGE_DIR / step["screenshot"]).is_file()
                and (HELP_IMAGE_DIR / step["screenshot"]).stat().st_size > 1000
                for step in GUIDE_STEPS
            )
        )
        self.assertIn("匹配 16 / 16 项", page.result_label.text())
        page.search.setText("客户")
        page.refresh()
        visible = [
            card
            for card in page.card_widgets
            if not card.isHidden()
        ]
        self.assertGreater(len(visible), 0)
        self.assertLess(len(visible), len(GUIDE_STEPS))
        self.assertEqual(
            page.result_label.text(),
            "匹配 %d / %d 项"
            % (len(visible), len(GUIDE_STEPS)),
        )

    def test_warranty_renewal_dialog_links_operations_contract(self):
        ctx = self.window.ctx
        customer_id = ctx.master.save_entity(
            "customer", {"name": "续保测试客户"}
        )
        source_id = ctx.contract.save_contract(
            {
                "contract_no": "SOURCE-1",
                "contract_name": "原项目合同",
                "contract_type": "销售",
                "customer_id": customer_id,
                "total_amount": "10000",
                "commission_type": "none",
            }
        )
        ctx.contract.confirm_contract(source_id)
        renewal_id = ctx.contract.save_contract(
            {
                "contract_no": "OPS-2028",
                "contract_name": "2028年度运维",
                "contract_type": "运维",
                "customer_id": customer_id,
                "total_amount": "10000",
                "commission_type": "none",
            }
        )
        dialog = WarrantyRenewalDialog(
            ctx,
            source_id,
            "SOURCE-1 · 原项目合同",
            "2026-12-31",
        )
        self.assertEqual(
            dialog._contract_combo.currentData(), renewal_id
        )
        self.assertEqual(dialog.value("period_start"), "2027-01-01")
        self.assertTrue(dialog.value("period_end"))
        dialog.save()
        history = ctx.contract.list_warranty_renewals(source_id)
        self.assertEqual(history[0]["renewal_contract_id"], renewal_id)
        self.assertEqual(history[0]["decision"], "续保")
        page = self.window._page("renewals")
        page.refresh()
        self.assertEqual(page.table.rowCount(), 1)
        self.assertEqual(page.table.item(0, 0).text(), "SOURCE-1")
        self.assertEqual(page.table.item(0, 3).text(), "OPS-2028")

    def test_form_save_failure_keeps_dialog_for_retry(self):
        from PySide6.QtWidgets import QDialog
        from finops.money import ValidationError

        from finops.ui.widgets import FormDialog

        class RetryForm(FormDialog):
            def exec(self):
                self.calls += 1
                return (
                    QDialog.Accepted
                    if self.calls == 1
                    else QDialog.Rejected
                )

        form = RetryForm("保存测试", 420)
        form.calls = 0
        form.add_line("name", "名称", "保留内容")
        attempts = []

        def action(current):
            attempts.append(current.value("name"))
            if len(attempts) == 1:
                raise ValidationError("模拟保存失败")

        with patch("finops.ui.widgets.show_error") as error:
            saved = form.save_with(action)
        self.assertFalse(saved)
        self.assertEqual(attempts, ["保留内容"])
        error.assert_called_once()

    def test_cost_analysis_includes_confirmed_personnel_cost(self):
        ctx = self.window.ctx
        period = ctx.period()
        ctx.master.save_entity(
            "employee",
            {"name": "成本分析测试员工", "hire_date": "2020-01-01"},
        )
        ctx.payroll.generate_month(period)
        cost = ctx.payroll.list_month(period)[0]
        ctx.payroll.save_cost(
            cost["id"],
            {
                "gross_salary": "8000",
                "personal_deduction": "500",
                "employer_social_insurance": "1000",
            },
        )
        ctx.payroll.confirm_month(period)
        ctx.costing.confirm(period, ctx.as_of())
        page = self.window._page("cost_analysis")
        page.refresh()
        self.assertEqual(page.table.rowCount(), 1)
        self.assertEqual(page.table.item(0, 1).text(), "人员成本")
        self.assertIn("差旅费用 0.00 元", page.label.text())


if __name__ == "__main__":
    unittest.main()

