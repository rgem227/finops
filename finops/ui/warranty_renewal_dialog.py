from __future__ import annotations

import datetime as dt

from PySide6.QtWidgets import QLabel

from .widgets import FormDialog


class WarrantyRenewalDialog(FormDialog):
    """把上一份合同关联到新签运维合同，并确认本次服务期限。"""

    def __init__(
        self,
        ctx,
        source_contract_id,
        source_label,
        previous_end_date="",
        parent=None,
    ):
        super().__init__(
            "关联续保运维合同 · " + source_label, 600, parent
        )
        self.ctx = ctx
        self.source_contract_id = int(source_contract_id)
        self.candidates = ctx.contract.renewal_candidates(
            self.source_contract_id
        )
        self.candidates_by_id = {
            int(item["id"]): item for item in self.candidates
        }
        self.previous_end_date = previous_end_date or ""
        self.form.addRow(
            "原合同",
            QLabel(source_label),
        )
        self.form.addRow(
            "上一到期日",
            QLabel(self.previous_end_date or "未维护"),
        )
        self.add_combo(
            "renewal_contract_id",
            "续保运维合同 *",
            [
                (
                    "%s · %s · %s"
                    % (
                        item["contract_no"],
                        item.get("contract_name") or "未命名合同",
                        {
                            "draft": "草稿",
                            "confirmed": "已确认",
                            "active": "履行中",
                        }.get(
                            item.get("status"), item.get("status")
                        ),
                    ),
                    item["id"],
                )
                for item in self.candidates
            ],
        )
        self.add_date(
            "period_start",
            "续保服务开始日 *",
            "",
        )
        self.add_date(
            "period_end",
            "续保服务结束日 *",
            "",
        )
        self.add_text("remark", "续保说明", "", 65)
        self._contract_combo = self._widgets["renewal_contract_id"]
        self._contract_combo.currentIndexChanged.connect(
            self._prefill_period
        )
        self._prefill_period()

    def _prefill_period(self, *args):
        contract_id = self._contract_combo.currentData()
        item = self.candidates_by_id.get(int(contract_id or 0)) or {}
        default_start = ""
        if self.previous_end_date:
            default_start = (
                dt.date.fromisoformat(self.previous_end_date)
                + dt.timedelta(days=1)
            ).isoformat()
        start = (
            item.get("service_start_date")
            or item.get("delivery_start_date")
            or default_start
        )
        end = (
            item.get("service_end_date")
            or item.get("delivery_end_date")
            or item.get("warranty_end_date")
            or ""
        )
        if not end and start:
            end = (
                dt.date.fromisoformat(start) + dt.timedelta(days=364)
            ).isoformat()
        self.set_value("period_start", start)
        self.set_value("period_end", end)

    def save(self):
        contract_id = self._contract_combo.currentData()
        if not contract_id:
            from ..money import ValidationError

            raise ValidationError("请先建立并选择新签运维合同")
        return self.ctx.contract.link_warranty_renewal(
            self.source_contract_id,
            contract_id,
            self.value("period_start"),
            self.value("period_end"),
            self.value("remark"),
        )
