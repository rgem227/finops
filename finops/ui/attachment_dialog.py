from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QVBoxLayout,
)

from .widgets import DataTable, button, confirm, show_error


DOCUMENT_ENTITY_TYPES = (
    "lead",
    "lead_followup",
    "lead_requirement",
    "lead_quote",
    "receipt",
    "refund",
    "travel",
    "cost_expense",
)
VOUCHER_ENTITY_TYPES = (
    "receipt",
    "refund",
    "travel",
    "cost_expense",
)
VOUCHER_CATEGORIES = [
    "业务凭证",
    "银行回单",
    "发票",
    "合同/申请单",
    "其他",
]


def _size_text(size):
    size = int(size or 0)
    if size < 1024:
        return "%d B" % size
    if size < 1024 * 1024:
        return "%.1f KB" % (size / 1024.0)
    return "%.1f MB" % (size / 1024.0 / 1024.0)


class AttachmentDialog(QDialog):
    def __init__(
        self,
        ctx,
        entity_type,
        entity_id,
        title,
        parent=None,
        documents=None,
        categories=None,
    ):
        super().__init__(parent)
        self.ctx = ctx
        self.entity_type = entity_type
        self.entity_id = int(entity_id)
        self.documents = bool(
            entity_type in DOCUMENT_ENTITY_TYPES
            if documents is None
            else documents
        )
        self.is_voucher = entity_type in VOUCHER_ENTITY_TYPES
        self.categories = list(
            categories
            or (VOUCHER_CATEGORIES if self.is_voucher else [])
        )
        self.setWindowTitle("附件 · " + title)
        self.resize(760, 460)
        layout = QVBoxLayout(self)
        heading = QLabel(
            "%s 的%s"
            % (
                title,
                (
                    "业务凭证"
                    if self.is_voucher
                    else "需求/方案文档"
                )
                if self.documents
                else " PDF 附件",
            )
        )
        heading.setObjectName("pageTitle")
        hint = QLabel(
            "支持上传、查看多个%s；双击记录可直接打开。文件保存在本机正式数据目录。"
            % (
                "业务凭证（PDF、图片、Word、Excel、PPT 或 ZIP）"
                if self.is_voucher
                else " PDF、Word、Excel、PPT、图片或 ZIP 文档"
                if self.documents
                else " PDF"
            )
        )
        hint.setObjectName("muted")
        layout.addWidget(heading)
        layout.addWidget(hint)

        if self.documents:
            category_row = QHBoxLayout()
            category_row.addWidget(QLabel("文档分类"))
            self.category = QComboBox()
            for category in self.categories or ["其他"]:
                self.category.addItem(category, category)
            category_row.addWidget(self.category)
            category_row.addStretch(1)
            layout.addLayout(category_row)
        else:
            self.category = None
        actions = QHBoxLayout()
        upload = button("上传" if self.documents else "上传 PDF", primary=True)
        view = button("查看所选")
        delete = button("删除所选", danger=True)
        upload.clicked.connect(self._upload)
        view.clicked.connect(self._view)
        delete.clicked.connect(self._delete)
        actions.addWidget(upload)
        actions.addWidget(view)
        actions.addWidget(delete)
        actions.addStretch(1)
        layout.addLayout(actions)
        permission = (
            "lead.edit"
            if self.entity_type in ("lead", "lead_requirement", "lead_quote")
            else "business.edit"
        )
        if not self.ctx.permissions.can(permission):
            upload.setEnabled(False)
            delete.setEnabled(False)

        columns = [
            ("file_name", "文件名", "text", 280),
            ("size_text", "大小", "text", 80),
            ("uploaded_at", "上传时间", "text", 150),
            ("uploader_name", "上传人", "text", 100),
        ]
        if self.documents:
            columns.insert(1, ("category", "分类", "text", 100))
        self.table = DataTable(columns)
        self.table.rowActivated.connect(self._open_row)
        layout.addWidget(self.table, 1)
        self.refresh()

    def refresh(self):
        rows = self.ctx.attachments.list_attachments(
            self.entity_type, self.entity_id
        )
        for r in rows:
            r["size_text"] = _size_text(r["file_size"])
            r["uploader_name"] = r.get("uploader_name") or "系统"
        self.table.set_rows(rows)

    def _upload(self):
        if self.documents:
            paths, _ = QFileDialog.getOpenFileNames(
                self,
                (
                    "选择业务凭证"
                    if self.is_voucher
                    else "选择需求或方案文档"
                ),
                "",
                "文档 (*.pdf *.doc *.docx *.xls *.xlsx *.ppt *.pptx *.png *.jpg *.jpeg *.zip)",
            )
        else:
            paths, _ = QFileDialog.getOpenFileNames(
                self, "选择 PDF 附件", "", "PDF 文件 (*.pdf)"
            )
        if not paths:
            return
        errors = []
        uploaded = 0
        for path in paths:
            try:
                if self.documents:
                    category = (
                        self.category.currentData()
                        if self.category is not None
                        else None
                    )
                    self.ctx.attachments.add_document(
                        self.entity_type,
                        self.entity_id,
                        path,
                        category,
                    )
                else:
                    self.ctx.attachments.add_pdf(
                        self.entity_type, self.entity_id, path
                    )
                uploaded += 1
            except Exception as exc:
                errors.append("%s：%s" % (path, exc))
        self.refresh()
        if errors:
            QMessageBox.warning(
                self, "部分文件未上传", "\n".join(errors)
            )
        elif uploaded:
            QMessageBox.information(
                self,
                "上传完成",
                "已上传 %d 个%s"
                % (uploaded, "文档" if self.documents else " PDF 附件"),
            )

    def _view(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择一个附件")
            return
        self._open_row(row)

    def _open_row(self, row):
        path = self.ctx.attachments.absolute_path(row)
        if not path.is_file():
            show_error(self, "附件文件不存在：%s" % path)
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            show_error(self, "无法调用系统文件查看程序，请检查对应办公软件是否已安装")

    def _delete(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择一个附件")
            return
        if not confirm(
            self,
            "删除附件",
            "确定删除“%s”？删除后文件将从本机附件目录移除。" % row["file_name"],
        ):
            return
        try:
            self.ctx.attachments.delete_attachment(
                row["id"], self.entity_type, self.entity_id
            )
            self.refresh()
        except Exception as exc:
            show_error(self, exc)

