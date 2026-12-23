from __future__ import annotations

import hashlib
import re
import shutil
from pathlib import Path

from ..config import files_dir
from ..db import row, rows
from ..money import ValidationError
from .base import BaseService


ALLOWED_TYPES = {
    "contract": "contract",
    "invoice": "invoice",
    "receipt": "payment_receipt",
    "refund": "refund",
    "travel": "travel_trip",
    "cost_expense": "cost_expense",
    "lead": "sales_lead",
    "lead_followup": "lead_followup",
    "lead_requirement": "lead_requirement",
    "lead_quote": "lead_quote",
}

MAX_ATTACHMENT_BYTES = 50 * 1024 * 1024


def _safe_name(name):
    name = Path(str(name or "file.pdf")).name
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name).strip()
    return name[:120] or "file.pdf"


class AttachmentService(BaseService):
    def __init__(self, db, user=None, root_dir=None):
        super().__init__(db, user)
        self.root_dir = Path(root_dir) if root_dir else files_dir()

    def _check_entity(self, entity_type, entity_id):
        table = ALLOWED_TYPES.get(entity_type)
        if not table:
            raise ValidationError("不支持的附件业务类型")
        with self.db.read() as conn:
            exists = row(
                conn,
                "SELECT id FROM %s WHERE id=?" % table,
                (int(entity_id),),
            )
        if not exists:
            raise ValidationError("附件关联的业务记录不存在")

    @staticmethod
    def _view_permission(entity_type):
        if str(entity_type or "").startswith("lead"):
            return "lead.view"
        return "business.view"

    def list_attachments(self, entity_type, entity_id):
        self.require_permission(self._view_permission(entity_type))
        self._check_entity(entity_type, entity_id)
        return self.list_rows(
            "SELECT a.*,u.display_name AS uploader_name,l.category "
            "FROM attachment_link l JOIN attachment a ON a.id=l.attachment_id "
            "LEFT JOIN app_user u ON u.id=a.uploaded_by "
            "WHERE l.entity_type=? AND l.entity_id=? ORDER BY a.id DESC",
            (entity_type, int(entity_id)),
        )

    def counts(self, entity_type):
        if entity_type not in ALLOWED_TYPES:
            return {}
        self.require_permission(self._view_permission(entity_type))
        result = self.list_rows(
            "SELECT entity_id,COUNT(*) AS n FROM attachment_link "
            "WHERE entity_type=? GROUP BY entity_id",
            (entity_type,),
        )
        return {int(r["entity_id"]): int(r["n"]) for r in result}

    def add_pdf(self, entity_type, entity_id, source_path):
        return self._add_file(
            entity_type,
            entity_id,
            source_path,
            {".pdf"},
            "PDF",
        )

    def add_document(
        self, entity_type, entity_id, source_path, category=None
    ):
        allowed = {
            ".pdf",
            ".doc",
            ".docx",
            ".xls",
            ".xlsx",
            ".ppt",
            ".pptx",
            ".png",
            ".jpg",
            ".jpeg",
            ".zip",
        }
        return self._add_file(
            entity_type,
            entity_id,
            source_path,
            allowed,
            "文档",
            category,
        )

    def _add_file(
        self,
        entity_type,
        entity_id,
        source_path,
        allowed_extensions,
        kind_name,
        category=None,
    ):
        self.require_editor()
        self._check_entity(entity_type, entity_id)
        source = Path(source_path)
        if not source.is_file():
            raise ValidationError("所选文件不存在")
        if source.stat().st_size > MAX_ATTACHMENT_BYTES:
            raise ValidationError(
                "单个附件不能超过 %d MB"
                % (MAX_ATTACHMENT_BYTES // (1024 * 1024))
            )
        suffix = source.suffix.lower()
        if suffix not in allowed_extensions:
            raise ValidationError("不支持上传 %s 文件" % suffix)
        data = source.read_bytes()
        if not data:
            raise ValidationError("文件内容为空")
        if suffix == ".pdf" and b"%PDF-" not in data[:1024]:
            raise ValidationError("文件不是有效的 PDF")
        if suffix in (".docx", ".xlsx", ".pptx", ".zip") and not data.startswith(b"PK"):
            raise ValidationError("文件格式与扩展名不匹配")
        if suffix in (".doc", ".xls", ".ppt") and not data.startswith(b"\xd0\xcf\x11\xe0"):
            raise ValidationError("文件格式与扩展名不匹配")
        digest = hashlib.sha256(data).hexdigest()
        entity_id = int(entity_id)
        with self.db.read() as conn:
            duplicate = row(
                conn,
                "SELECT a.id FROM attachment_link l "
                "JOIN attachment a ON a.id=l.attachment_id "
                "WHERE l.entity_type=? AND l.entity_id=? AND a.file_hash=?",
                (entity_type, entity_id, digest),
            )
            if duplicate:
                raise ValidationError("该文件已经上传到当前记录")

        relative_dir = Path(entity_type) / str(entity_id)
        dest_dir = self.root_dir / relative_dir
        dest_dir.mkdir(parents=True, exist_ok=True)
        file_name = _safe_name(source.name)
        dest_name = "%s_%s" % (digest[:12], file_name)
        dest = dest_dir / dest_name
        relative_path = (relative_dir / dest_name).as_posix()
        created = not dest.exists()
        if created:
            shutil.copyfile(str(source), str(dest))
        try:
            with self.db.transaction() as conn:
                mime = {
                    ".pdf": "application/pdf",
                    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                    ".zip": "application/zip",
                    ".png": "image/png",
                    ".jpg": "image/jpeg",
                    ".jpeg": "image/jpeg",
                }.get(suffix, "application/octet-stream")
                cur = conn.execute(
                    "INSERT INTO attachment(file_name,rel_path,file_hash,file_size,"
                    "mime_type,uploaded_by) VALUES (?,?,?,?,?,?)",
                    (
                        file_name,
                        relative_path,
                        digest,
                        len(data),
                        mime,
                        self.user_id,
                    ),
                )
                attachment_id = cur.lastrowid
                conn.execute(
                    "INSERT INTO attachment_link(attachment_id,entity_type,entity_id,"
                    "category) VALUES (?,?,?,?)",
                    (
                        attachment_id,
                        entity_type,
                        entity_id,
                        str(category or "").strip() or None,
                    ),
                )
                self.audit(
                    conn,
                    "create",
                    "attachment",
                    attachment_id,
                    "上传%s附件「%s」→ %s #%s"
                    % (kind_name, file_name, entity_type, entity_id),
                )
        except Exception:
            if created:
                try:
                    dest.unlink()
                except OSError:
                    pass
            raise
        return attachment_id

    def absolute_path(self, att):
        return self.root_dir / att["rel_path"]

    def delete_attachment(self, attachment_id, entity_type=None, entity_id=None):
        self.require_editor()
        with self.db.transaction() as conn:
            att = row(
                conn,
                "SELECT * FROM attachment WHERE id=?",
                (int(attachment_id),),
            )
            if not att:
                raise ValidationError("附件不存在")
            if entity_type and entity_id:
                conn.execute(
                    "DELETE FROM attachment_link WHERE attachment_id=? "
                    "AND entity_type=? AND entity_id=?",
                    (int(attachment_id), entity_type, int(entity_id)),
                )
            else:
                conn.execute(
                    "DELETE FROM attachment_link WHERE attachment_id=?",
                    (int(attachment_id),),
                )
            remaining = row(
                conn,
                "SELECT COUNT(*) AS n FROM attachment_link WHERE attachment_id=?",
                (int(attachment_id),),
            )["n"]
            if not remaining:
                conn.execute(
                    "DELETE FROM attachment WHERE id=?",
                    (int(attachment_id),),
                )
            self.audit(
                conn,
                "delete",
                "attachment",
                int(attachment_id),
                    "删除附件「%s」" % att["file_name"],
            )
        if not remaining:
            try:
                (self.root_dir / att["rel_path"]).unlink()
            except OSError:
                pass

