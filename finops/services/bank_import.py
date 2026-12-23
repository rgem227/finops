from __future__ import annotations

import datetime as dt
import hashlib
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ..db import row
from ..money import ValidationError
from .base import BaseService


HEADER_ALIASES = {
    "交易日期": "txn_date",
    "交易时间": "txn_time",
    "借方金额": "debit_amount",
    "贷方金额": "credit_amount",
    "余额": "balance",
    "对方账号": "counterparty_acct",
    "对方户名": "counterparty_name",
    "对方行名": "counterparty_bank",
    "交易流水号": "txn_serial",
    "传票序号": "voucher_no",
    "记录状态": "record_status",
    "摘要": "summary",
    "备注": "remark",
}

META_FIELDS = {"账号": "account_no", "账户名称": "account_name", "总笔数": "declared_count"}

BANK_FLOW_TEMPLATE_HEADERS = [
    "交易日期",
    "交易时间",
    "申请日期",
    "凭证号",
    "借方金额",
    "贷方金额",
    "余额",
    "对方账号",
    "对方户名",
    "对方行名",
    "交易流水号",
    "传票序号",
    "记录状态",
    "摘要",
    "备注",
]


def _clean(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _date_text(value, datemode=None, xlrd_module=None):
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, (int, float)) and xlrd_module and datemode is not None:
        try:
            return xlrd_module.xldate_as_datetime(value, datemode).date().isoformat()
        except Exception:
            pass
    text = _clean(value)
    if not text:
        return None
    if len(text) == 8 and text.isdigit():
        return "%s-%s-%s" % (text[:4], text[4:6], text[6:8])
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _time_text(value):
    text = _clean(value)
    if text.isdigit() and len(text) <= 6:
        text = text.zfill(6)
        return "%s:%s:%s" % (text[:2], text[2:4], text[4:6])
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%H:%M:%S")
        except ValueError:
            continue
    return text or None


def _amount_cents(value, field):
    if value is None:
        return 0
    text = _clean(value)
    if text in ("", "-", "--", "—"):
        return 0
    text = (
        text.replace(",", "")
        .replace("，", "")
        .replace("￥", "")
        .replace("¥", "")
    )
    try:
        dec = Decimal(text).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValidationError("%s不是有效金额：%r" % (field, value))
    return int(dec * 100)


def _rows_from_xls(path):
    import xlrd

    book = xlrd.open_workbook(str(path), on_demand=True)
    try:
        for sheet in book.sheets():
            yield sheet.name, [
                (sheet.row_values(r), book.datemode) for r in range(sheet.nrows)
            ]
    finally:
        book.release_resources()


def _rows_from_xlsx(path):
    import openpyxl

    book = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    try:
        for sheet in book.worksheets:
            yield sheet.title, [list(row) for row in sheet.iter_rows(values_only=True)]
    finally:
        book.close()


class BankImportService(BaseService):
    def write_template(self, target_path):
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter

        path = Path(target_path)
        if path.suffix.lower() != ".xlsx":
            path = path.with_suffix(".xlsx")
        path.parent.mkdir(parents=True, exist_ok=True)
        book = openpyxl.Workbook()
        sheet = book.active
        sheet.title = "银行流水"
        sheet.append(BANK_FLOW_TEMPLATE_HEADERS)
        header_fill = PatternFill("solid", fgColor="1F5FBF")
        for cell in sheet[1]:
            cell.font = Font(color="FFFFFF", bold=True)
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
        sheet.freeze_panes = "A2"
        widths = [13, 11, 13, 10, 14, 14, 14, 22, 24, 24, 22, 11, 12, 18, 30]
        for idx, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(idx)].width = width
        sheet.auto_filter.ref = "A1:O1"

        guide = book.create_sheet("填写说明")
        guide_rows = [
            ("字段/规则", "说明"),
            ("交易日期", "必填，支持 YYYYMMDD、YYYY-MM-DD 或 Excel 日期。"),
            ("交易时间", "可选，支持 HHMMSS、HH:MM:SS；直接填写六位时间。"),
            ("借方金额", "支出金额；同一行不能同时填写借方和贷方。"),
            ("贷方金额", "收入金额；同一行至少填写借方或贷方之一。"),
            ("余额", "可选，按元填写。"),
            ("交易流水号", "建议填写银行唯一流水号；同一账户下用于判断重复导入。"),
            ("记录状态", "可填写正常。"),
            ("摘要/备注", "按银行原始信息填写，不要在第一行表头前插入额外标题。"),
            ("导入方式", "保存后到“银行流水 → 导入流水”选择本文件，先预览再确认。"),
        ]
        for values in guide_rows:
            guide.append(values)
        for cell in guide[1]:
            cell.font = Font(bold=True)
        guide.column_dimensions["A"].width = 22
        guide.column_dimensions["B"].width = 80
        book.save(str(path))
        return path

    def parse_file(self, source_path):
        path = Path(source_path)
        if not path.is_file():
            raise ValidationError("所选流水文件不存在")
        suffix = path.suffix.lower()
        if suffix == ".xls":
            sheets = _rows_from_xls(path)
        elif suffix == ".xlsx":
            sheets = _rows_from_xlsx(path)
        else:
            raise ValidationError("只支持 .xls 或 .xlsx 银行流水文件")
        for sheet_name, source_rows in sheets:
            header_index = None
            columns = {}
            datemode = None
            normalized = []
            for values_and_mode in source_rows:
                if (
                    len(values_and_mode) == 2
                    and isinstance(values_and_mode[1], int)
                    and isinstance(values_and_mode[0], (list, tuple))
                ):
                    values, datemode = values_and_mode
                else:
                    values = values_and_mode
                normalized.append(list(values))
            for idx, values in enumerate(normalized):
                mapped = {}
                for col, raw in enumerate(values):
                    key = HEADER_ALIASES.get(_clean(raw))
                    if key:
                        mapped[key] = col
                if {"txn_date", "debit_amount", "credit_amount"} <= set(mapped):
                    header_index = idx
                    columns = mapped
                    break
            if header_index is None:
                continue
            meta = {}
            for values in normalized[:header_index]:
                if len(values) >= 2:
                    key = META_FIELDS.get(_clean(values[0]))
                    if key:
                        meta[key] = _clean(values[1])
            records, errors = [], []
            for idx in range(header_index + 1, len(normalized)):
                values = normalized[idx]
                excel_row = idx + 1
                if not any(_clean(v) for v in values):
                    continue

                def get(field):
                    col = columns.get(field)
                    return values[col] if col is not None and col < len(values) else None

                try:
                    txn_date = _date_text(get("txn_date"), datemode)
                    if not txn_date:
                        raise ValidationError("交易日期无效")
                    debit = _amount_cents(get("debit_amount"), "借方金额")
                    credit = _amount_cents(get("credit_amount"), "贷方金额")
                    if debit < 0 or credit < 0:
                        raise ValidationError("借方和贷方金额不能为负数")
                    if debit == 0 and credit == 0:
                        continue
                    if debit and credit:
                        raise ValidationError("同一行不能同时存在借方和贷方金额")
                    balance_value = get("balance")
                    balance = (
                        _amount_cents(balance_value, "余额")
                        if _clean(balance_value)
                        else None
                    )
                    serial = _clean(get("txn_serial"))
                    record = {
                        "txn_date": txn_date,
                        "txn_time": _time_text(get("txn_time")),
                        "debit_amount_cents": debit,
                        "credit_amount_cents": credit,
                        "balance_cents": balance,
                        "counterparty_acct": _clean(get("counterparty_acct")) or None,
                        "counterparty_name": _clean(get("counterparty_name")) or None,
                        "counterparty_bank": _clean(get("counterparty_bank")) or None,
                        "txn_serial": serial or None,
                        "voucher_no": _clean(get("voucher_no")) or None,
                        "record_status": _clean(get("record_status")) or None,
                        "summary": _clean(get("summary")) or None,
                        "remark": _clean(get("remark")) or None,
                        "excel_row": excel_row,
                    }
                    if not record["txn_serial"]:
                        raw = "|".join(
                            str(record.get(k) or "")
                            for k in (
                                "txn_date",
                                "txn_time",
                                "debit_amount_cents",
                                "credit_amount_cents",
                                "balance_cents",
                                "counterparty_acct",
                            )
                        )
                        record["txn_serial"] = "AUTO-" + hashlib.sha256(
                            raw.encode("utf-8")
                        ).hexdigest()[:20]
                    records.append(record)
                except ValidationError as exc:
                    errors.append({"row": excel_row, "error": str(exc)})
            return {
                "source_path": str(path),
                "source_file": path.name,
                "sheet_name": sheet_name,
                "meta": meta,
                "records": records,
                "errors": errors,
            }
        raise ValidationError("未找到包含交易日期、借方金额和贷方金额的表头")

    def import_records(self, account_id, parsed):
        self.require_permission("data.import", "当前账号没有数据导入权限")
        with self.db.read() as conn:
            if not row(
                conn,
                "SELECT id FROM bank_account WHERE id=? AND is_active=1",
                (int(account_id),),
            ):
                raise ValidationError("入账银行账户不存在或已停用")
        inserted = skipped = entries_created = 0
        with self.db.transaction() as conn:
            for rec in parsed["records"]:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO bank_flow("
                    "account_id,txn_date,txn_time,debit_amount_cents,"
                    "credit_amount_cents,balance_cents,counterparty_name,"
                    "counterparty_account,counterparty_bank,txn_serial,voucher_no,"
                    "record_status,summary,remark,source_type,source_file,status,"
                    "created_by,confirmed_by,confirmed_at"
                    ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'bank_statement',?,"
                    "'confirmed',?,?,datetime('now','localtime'))",
                    (
                        int(account_id),
                        rec["txn_date"],
                        rec["txn_time"],
                        rec["debit_amount_cents"],
                        rec["credit_amount_cents"],
                        rec["balance_cents"],
                        rec["counterparty_name"],
                        rec["counterparty_acct"],
                        rec["counterparty_bank"],
                        rec["txn_serial"],
                        rec["voucher_no"],
                        rec["record_status"],
                        rec["summary"],
                        rec["remark"],
                        parsed["source_file"],
                        self.user_id,
                        self.user_id,
                    ),
                )
                if cur.rowcount:
                    inserted += 1
                else:
                    skipped += 1
                flow = row(
                    conn,
                    "SELECT * FROM bank_flow WHERE account_id=? AND txn_serial=?",
                    (int(account_id), rec["txn_serial"]),
                )
                if flow and (flow["credit_amount_cents"] or flow["debit_amount_cents"]):
                    direction = "收入" if flow["credit_amount_cents"] > 0 else "支出"
                    amount = (
                        flow["credit_amount_cents"]
                        if direction == "收入"
                        else flow["debit_amount_cents"]
                    )
                    entry_cur = conn.execute(
                        "INSERT OR IGNORE INTO ledger_entry("
                        "entry_date,voucher_no,summary,direction,amount_cents,"
                        "account_id,counterparty,related_type,related_id,status,"
                        "remark,created_by) VALUES "
                        "(?,?,?,?,?,?,?,'bank_flow',?,'draft',?,?)",
                        (
                            flow["txn_date"],
                            flow["voucher_no"],
                            flow["summary"]
                            or flow["remark"]
                            or "银行流水导入",
                            direction,
                            amount,
                            flow["account_id"],
                            flow["counterparty_name"],
                            flow["id"],
                            flow["remark"],
                            self.user_id,
                        ),
                    )
                    if entry_cur.rowcount:
                        entries_created += 1
            self.audit(
                conn,
                "import",
                "bank_flow",
                None,
                "导入银行流水「%s」：新增 %d 条，重复跳过 %d 条，生成草稿收支明细 %d 条"
                % (
                    parsed["source_file"],
                    inserted,
                    skipped,
                    entries_created,
                ),
            )
        return {
            "inserted": inserted,
            "skipped": skipped,
            "entries_created": entries_created,
        }

