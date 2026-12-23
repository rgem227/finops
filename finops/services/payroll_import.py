from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ..db import row
from ..money import ValidationError, validate_period
from .base import BaseService


FLAT_HEADERS = [
    "编号",
    "姓名",
    "出勤",
    "基本工资",
    "岗位工资",
    "年终奖",
    "全勤奖",
    "补助",
    "应发合计",
    "个人社保",
    "个人公积金",
    "个税",
    "请假扣款",
    "迟到扣款",
    "其他扣款",
    "应扣合计",
    "实发工资",
    "员工签字",
]

HEADER_KEYS = {
    "编号": "employee_no",
    "姓名": "employee_name",
    "出勤": "attendance",
    "基本工资": "base_salary",
    "岗位工资": "post_salary",
    "年终奖": "year_end_bonus",
    "全勤奖": "full_attendance",
    "补助": "allowance",
    "应发合计": "gross_salary",
    "个人社保": "personal_social",
    "社保": "personal_social",
    "个人公积金": "personal_housing",
    "公积金": "personal_housing",
    "个税": "personal_tax",
    "请假扣款": "leave_deduct",
    "迟到扣款": "late_deduct",
    "其他扣款": "other_deduct",
    "应扣合计": "deduct_total",
    "实发工资": "net_pay",
    "员工签字": "signature",
}


def _money(value, field):
    if value is None or str(value).strip() in ("", "-", "--", "—"):
        return 0
    text = str(value).strip().replace(",", "").replace("，", "")
    try:
        return int(Decimal(text).quantize(Decimal("0.01")) * 100)
    except InvalidOperation:
        raise ValidationError("%s不是有效金额：%r" % (field, value))


def _period_from_text(text):
    match = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月", str(text or ""))
    if not match:
        match = re.search(r"(\d{4})[-_](\d{1,2})", str(text or ""))
    if not match:
        return None
    year, month = int(match.group(1)), int(match.group(2))
    if 1 <= month <= 12:
        return "%04d-%02d" % (year, month)
    return None


class PayrollImportService(BaseService):
    def write_template(self, target_path, period):
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter

        period = validate_period(period)
        path = Path(target_path)
        if path.suffix.lower() != ".xlsx":
            path = path.with_suffix(".xlsx")
        path.parent.mkdir(parents=True, exist_ok=True)
        book = openpyxl.Workbook()
        sheet = book.active
        sheet.title = "员工工资"
        sheet.merge_cells("A1:R1")
        sheet["A1"] = "员 工 工 资 表"
        sheet["A1"].font = Font(size=16, bold=True)
        sheet["A1"].alignment = Alignment(horizontal="center")
        sheet["A2"] = "期间"
        sheet["B2"] = period
        sheet["A3"] = "黄色区域按工资表填写；单位承担的社保、公积金等请在工资表导入后由财务补充。"
        sheet.merge_cells("A3:R3")
        sheet["A3"].font = Font(color="9C5700")
        sheet.append([])
        sheet.append(FLAT_HEADERS)
        fill = PatternFill("solid", fgColor="1F5FBF")
        for cell in sheet[5]:
            cell.font = Font(color="FFFFFF", bold=True)
            cell.fill = fill
            cell.alignment = Alignment(horizontal="center")
        sheet["I6"] = "=SUM(D6:H6)"
        sheet["P6"] = "=SUM(J6:O6)"
        sheet["Q6"] = "=I6-P6"
        for col in (4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15):
            sheet.cell(6, col).fill = PatternFill("solid", fgColor="FFF2CC")
        widths = [8, 12, 9, 12, 12, 11, 11, 11, 12, 12, 13, 10, 12, 12, 12, 12, 13, 12]
        for idx, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(idx)].width = width
        sheet.freeze_panes = "A6"
        sheet.auto_filter.ref = "A5:R5"

        guide = book.create_sheet("填写说明")
        guide.append(["字段/规则", "说明"])
        for item in (
            ("期间", "必须为 YYYY-MM；如果文件名和表内月份不一致，以导入窗口确认的月份为准。"),
            ("姓名", "必填，必须与系统员工姓名一致。"),
            ("基本工资至补助", "填写各应发项目；应发合计未填时按五项相加。"),
            ("个人社保至其他扣款", "填写个人扣款项目；应扣合计未填时自动相加。"),
            ("实发工资", "应等于应发合计减应扣合计；未填时自动计算。"),
            ("单位承担部分", "本模板不包含单位社保、公积金和其他单位承担费用，导入后为草稿，请核对补充后再确认。"),
        ):
            guide.append(item)
        guide.column_dimensions["A"].width = 24
        guide.column_dimensions["B"].width = 88
        book.save(str(path))
        return path

    def parse_file(self, source_path):
        import openpyxl

        path = Path(source_path)
        if not path.is_file():
            raise ValidationError("所选工资表文件不存在")
        if path.suffix.lower() != ".xlsx":
            raise ValidationError("工资表目前只支持 .xlsx 文件")
        book = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
        try:
            sheet = book.worksheets[0]
            all_rows = [list(r) for r in sheet.iter_rows(values_only=True)]
        finally:
            book.close()
        if not all_rows:
            raise ValidationError("工资表中没有数据")

        file_period = _period_from_text(path.name)
        title_text = " ".join(
            str(cell)
            for values in all_rows[:10]
            for cell in values
            if cell not in (None, "")
        )
        title_period = _period_from_text(title_text)
        suggested = file_period or title_period
        warning = ""
        if file_period and title_period and file_period != title_period:
            warning = (
                "文件名期间为 %s，表内标题期间为 %s，请确认本次导入月份。"
                % (file_period, title_period)
            )

        header_index = None
        columns = {}
        flat = False
        for idx, values in enumerate(all_rows[:15]):
            mapped = {}
            for col, value in enumerate(values):
                key = HEADER_KEYS.get(str(value or "").strip())
                if key:
                    mapped[key] = col
            if {"employee_name", "gross_salary", "net_pay"} <= set(mapped):
                header_index, columns, flat = idx, mapped, True
                break
        if not flat:
            # 兼容用户提供的多级表头工资表（数据从第 6 行开始）。
            header_index = 4
            columns = {
                "employee_no": 0,
                "employee_name": 1,
                "attendance": 2,
                "base_salary": 3,
                "year_end_bonus": 4,
                "full_attendance": 5,
                "allowance": 6,
                "gross_salary": 7,
                "personal_social": 8,
                "personal_housing": 9,
                "personal_tax": 10,
                "leave_deduct": 11,
                "late_deduct": 12,
                "other_deduct": 13,
                "deduct_total": 14,
                "net_pay": 15,
                "signature": 16,
            }
        parsed_rows, errors = [], []
        data_start = header_index + 1
        for idx in range(data_start, len(all_rows)):
            values = all_rows[idx]
            excel_row = idx + 1

            def get(field):
                col = columns.get(field)
                return values[col] if col is not None and col < len(values) else None

            name = str(get("employee_name") or "").strip()
            if not name or name in ("合计", "总计"):
                continue
            try:
                base = _money(get("base_salary"), "基本工资")
                post = _money(get("post_salary"), "岗位工资")
                year_end = _money(get("year_end_bonus"), "年终奖")
                full = _money(get("full_attendance"), "全勤奖")
                allowance = _money(get("allowance"), "补助")
                gross_items = base + post + year_end + full + allowance
                gross = _money(get("gross_salary"), "应发合计")
                if gross == 0:
                    gross = gross_items
                elif gross_items and gross != gross_items:
                    raise ValidationError("应发合计与各应发项目合计不一致")
                personal_social = _money(get("personal_social"), "个人社保")
                housing = _money(get("personal_housing"), "个人公积金")
                tax = _money(get("personal_tax"), "个税")
                leave = _money(get("leave_deduct"), "请假扣款")
                late = _money(get("late_deduct"), "迟到扣款")
                other = _money(get("other_deduct"), "其他扣款")
                deduction_items = personal_social + housing + tax + leave + late + other
                deduction = _money(get("deduct_total"), "应扣合计")
                if deduction == 0:
                    deduction = deduction_items
                elif deduction_items and deduction != deduction_items:
                    raise ValidationError("应扣合计与各扣款项目合计不一致")
                if deduction > gross:
                    raise ValidationError("个人扣缴不能超过应发工资")
                net = _money(get("net_pay"), "实发工资")
                calculated_net = gross - deduction
                if net == 0:
                    net = calculated_net
                elif net != calculated_net:
                    raise ValidationError(
                        "实发工资与应发工资减应扣合计不一致"
                    )
                parsed_rows.append(
                    {
                        "excel_row": excel_row,
                        "employee_no": str(get("employee_no") or "").strip(),
                        "employee_name": name,
                        "attendance": str(get("attendance") or "").strip() or None,
                        "base_salary_cents": base,
                        "gross_salary_cents": gross,
                        "personal_deduction_cents": deduction,
                        "net_pay_cents": net,
                    }
                )
            except ValidationError as exc:
                errors.append({"row": excel_row, "employee": name, "error": str(exc)})
        return {
            "source_path": str(path),
            "source_file": path.name,
            "file_period": file_period,
            "title_period": title_period,
            "suggested_period": suggested,
            "warning": warning,
            "rows": parsed_rows,
            "errors": errors,
        }

    def import_rows(self, parsed, period):
        self.require_permission("data.import", "当前账号没有数据导入权限")
        period = validate_period(period)
        inserted = skipped = 0
        errors = list(parsed.get("errors") or [])
        with self.db.transaction() as conn:
            for record in parsed["rows"]:
                employee = row(
                    conn,
                    "SELECT * FROM employee WHERE name=?",
                    (record["employee_name"],),
                )
                if not employee and record.get("employee_no"):
                    employee = row(
                        conn,
                        "SELECT * FROM employee WHERE employee_no=?",
                        (record["employee_no"],),
                    )
                if not employee:
                    errors.append(
                        {
                            "row": record["excel_row"],
                            "employee": record["employee_name"],
                            "error": "系统员工档案中找不到该员工",
                        }
                    )
                    continue
                if not employee["is_active"]:
                    errors.append(
                        {
                            "row": record["excel_row"],
                            "employee": record["employee_name"],
                            "error": "员工已停用",
                        }
                    )
                    continue
                if row(
                    conn,
                    "SELECT 1 AS x FROM employee_month_cost "
                    "WHERE employee_id=? AND period=?",
                    (employee["id"], period),
                ):
                    skipped += 1
                    continue
                gross = record["gross_salary_cents"]
                cur = conn.execute(
                    "INSERT INTO employee_month_cost("
                    "employee_id,period,gross_salary_cents,"
                    "employer_social_insurance_cents,employer_housing_fund_cents,"
                    "employer_other_cents,personal_deduction_cents,net_pay_cents,"
                    "total_cost_cents,status,remark,created_by,updated_by"
                    ") VALUES (?,?,?,0,0,0,?,?,?,'draft',?,?,?)",
                    (
                        employee["id"],
                        period,
                        gross,
                        record["personal_deduction_cents"],
                        record["net_pay_cents"],
                        gross,
                        "工资表导入「%s」：单位承担社保/公积金/其他费用未包含，请补充后确认"
                        % parsed["source_file"],
                        self.user_id,
                        self.user_id,
                    ),
                )
                inserted += 1
            self.audit(
                conn,
                "import",
                "employee_month_cost",
                None,
                "导入工资表「%s」到 %s：新增 %d 条，跳过 %d 条，异常 %d 条"
                % (parsed["source_file"], period, inserted, skipped, len(errors)),
            )
        return {
            "inserted": inserted,
            "skipped": skipped,
            "errors": errors,
        }

