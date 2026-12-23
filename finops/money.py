from __future__ import annotations

import datetime as dt
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


class ValidationError(ValueError):
    """可直接展示给用户的业务校验错误。"""


CENT = Decimal("0.01")


def q2(value) -> Decimal:
    try:
        return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError("不是有效金额：%r" % (value,))


def to_cents(value, field="金额", allow_empty=False) -> int:
    if value is None or str(value).strip() == "":
        if allow_empty:
            return 0
        raise ValidationError("%s不能为空" % field)
    text = str(value).strip()
    for ch in (",", "，", "¥", "￥", "元", " "):
        text = text.replace(ch, "")
    try:
        dec = Decimal(text).quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ValidationError("%s不是有效金额：%r" % (field, value))
    return int(dec * 100)


def to_cents_allow_zero(value, field="金额") -> int:
    return to_cents(value, field, allow_empty=True)


def cents_text(cents) -> str:
    if cents is None:
        cents = 0
    return f"{Decimal(int(cents)) / Decimal(100):,.2f}"


def cents_decimal(cents) -> Decimal:
    return Decimal(int(cents or 0)) / Decimal(100)


def percent_to_rate_bp(value, field="税率") -> int:
    """把 20 或 20% 转成万分比 2000；把 0.2 也按 20% 识别。"""
    if value is None or str(value).strip() == "":
        return 0
    text = str(value).strip().replace("%", "")
    try:
        dec = Decimal(text)
    except InvalidOperation:
        raise ValidationError("%s不是有效百分比：%r" % (field, value))
    if Decimal(0) < abs(dec) < Decimal(1):
        dec = dec * 100
    return int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def rate_bp_text(rate_bp) -> str:
    return f"{(Decimal(int(rate_bp or 0)) / Decimal(100)).normalize():f}%"


def parse_date(value, field="日期", required=False):
    if value is None or str(value).strip() == "":
        if required:
            raise ValidationError("%s不能为空" % field)
        return None
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    text = str(value).strip()
    try:
        return dt.date.fromisoformat(text).isoformat()
    except ValueError:
        raise ValidationError("%s格式应为 YYYY-MM-DD：%r" % (field, value))


def validate_period(value):
    text = str(value or "").strip()
    try:
        d = dt.datetime.strptime(text, "%Y-%m")
    except ValueError:
        raise ValidationError("期间格式应为 YYYY-MM")
    return d.strftime("%Y-%m")


def add_years(date_iso, years):
    if not date_iso:
        return None
    d = dt.date.fromisoformat(date_iso)
    y = Decimal(str(years or 0))
    whole = int(y)
    frac = y - whole
    try:
        result = d.replace(year=d.year + whole)
    except ValueError:
        result = d.replace(year=d.year + whole, day=28)
    if frac:
        result += dt.timedelta(days=int((frac * 365).to_integral_value()))
    return result.isoformat()

