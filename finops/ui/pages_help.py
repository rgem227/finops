from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .widgets import PageHeader, connect_debounced_search


HELP_IMAGE_DIR = Path(__file__).resolve().parent / "help_images"


GUIDE_STEPS = [
    {
        "number": "01",
        "title": "建立登录账号和角色权限",
        "summary": "先确认谁能登录、谁维护业务、谁负责财务确认和系统管理。",
        "prerequisites": ["首次启动时已创建系统管理员"],
        "steps": [
            "进入“系统管理 → 用户管理”，为财务、项目、商务和分析人员创建账号。",
            "进入“角色权限”，按岗位勾选业务查看、维护、财务确认、导入导出等权限。",
            "用户停用时不要删除账号，使用“启用/停用”保留历史审计关系。",
        ],
        "notes": [
            "业务维护、财务确认、备份恢复和系统管理权应分开配置。",
            "权限修改后重新打开对应页面即可生效。",
        ],
        "screenshot": "01_roles.png",
    },
    {
        "number": "02",
        "title": "维护工作日历和系统参数",
        "summary": "先把会影响人员成本、预警和报表口径的基础规则设置好。",
        "prerequisites": ["已具备系统参数或基础资料维护权限"],
        "steps": [
            "进入“基础资料 → 工作日历”，维护节假日和调休工作日。",
            "进入“系统管理 → 系统参数”，设置成本口径、覆盖率和毛利率预警阈值。",
            "设置质保到期提前预警天数，默认30天。",
        ],
        "notes": [
            "成本期间按项目交付起止期和日历工作日计算，工作日历应在确认成本前维护。",
            "成本版本号由系统自动递增，参数中的成本口径标识用于确认审计。",
        ],
        "screenshot": "02_calendar.png",
    },
    {
        "number": "03",
        "title": "先维护完整的基础资料",
        "summary": "客户、员工、账户等基础信息是所有后续业务的前置条件。",
        "prerequisites": ["已完成账号权限和基础参数设置"],
        "steps": [
            "“客户管理”：维护客户名称、税号、联系人、电话和开票信息。",
            "“代理公司”：维护代理公司、默认提成规则及开票银行信息。",
            "“员工管理”：维护工号、姓名、部门、入职和离职日期。",
            "“银行账户”和“开票主体”：维护本公司的收付款账户及开票资料。",
            "“业务字典”：按需维护产品线、费用类别、费用类型和差旅项目。",
        ],
        "notes": [
            "没有客户不能建立合同；没有员工不能建立项目人员和月度人员成本。",
            "没有银行账户不能新增银行流水；没有开票主体不能新增正常发票。",
            "已被历史记录引用的基础资料只能停用，不建议物理删除。",
        ],
        "screenshot": "03_customers.png",
    },
    {
        "number": "04",
        "title": "登记线索并持续跟进",
        "summary": "销售机会先在线索台账登记，再通过联系人、跟进、需求、报价逐步推进。",
        "prerequisites": ["已创建负责人账号", "客户已建档可直接选择，未建档可先填写客户名称"],
        "steps": [
            "“线索跟进 → 线索台账”点击新增，填写名称、客户、负责人和预计金额。",
            "打开线索详情，先新增联系人，再录入跟进记录并生成下次跟进待办。",
            "需求确认后新建需求版本；方案报价按版本保存，提交后金额和附件锁定。",
            "赢单后使用“转为合同”，系统优先采用客户接受的报价生成合同草稿。",
        ],
        "notes": [
            "线索失效或过期通过“关闭线索”处理并填写原因，记录会保留在阶段历史。",
            "需求、报价可上传 PDF、Word、Excel、PPT、图片和 ZIP 文档。",
        ],
        "screenshot": "04_leads.png",
    },
    {
        "number": "05",
        "title": "建立合同并完成财务确认",
        "summary": "合同先保存为草稿，金额、类型和提成核对无误后由财务确认。",
        "prerequisites": ["客户已维护", "代理公司已维护（如涉及代理）"],
        "steps": [
            "进入“合同与项目 → 合同台账”，点击新增合同并选择客户、合同类型。",
            "销售、实施等需要交付的合同填写签订日期、金额和提成；运维合同填写运维服务起止日。",
            "保存草稿后上传合同 PDF 附件，再由财务执行确认。",
            "已确认合同金额、范围或期限调整必须走“合同变更”，不能直接编辑。",
        ],
        "notes": [
            "运维合同属于年度服务合同，不进入项目交付和人员成本分摊。",
            "未确认合同不能作为成本、收入确认和多数发票业务的有效归属。",
        ],
        "screenshot": "05_contracts.png",
    },
    {
        "number": "06",
        "title": "维护项目交付和项目人员",
        "summary": "主合同确认后，再维护交付期和参与人员，形成人员成本分摊依据。",
        "prerequisites": ["合同已财务确认", "员工已维护"],
        "steps": [
            "进入“合同与项目 → 项目交付”，选择主合同填写交付开始日、结束日和验收信息。",
            "进入“项目人员”，把参与该项目的员工和项目角色挂接到合同。",
            "如合同有质保期，填写质保到期日并维护本期续保决策。",
        ],
        "notes": [
            "项目人员不填报工时；成本期间取项目交付起止期。",
            "运维合同不会出现在项目交付和项目人员页面。",
        ],
        "screenshot": "06_delivery.png",
    },
    {
        "number": "07",
        "title": "维护年度运维合同和续保",
        "summary": "每一年度运维合同都归属同一份主合同，由系统按服务期判断当前有效合同。",
        "prerequisites": ["主合同已确认", "年度运维合同已在合同台账建立并填写类型为运维"],
        "steps": [
            "在合同台账建立下一年度运维合同，维护运维服务开始日和结束日。",
            "进入“合同与项目 → 续保管理”，或从驾驶舱风险合同点击“关联续保合同”。",
            "选择新运维合同并核对服务期，保存后与原主合同建立关联。",
            "续签合同确认且服务开始后，系统自动切换当前运维合同，无需再次确认续保。",
        ],
        "notes": [
            "同一主合同可以有多份不同年度的运维合同，但同一年度服务期不能重叠。",
            "一份运维合同只能归属一份主合同。",
        ],
        "screenshot": "07_renewals.png",
    },
    {
        "number": "08",
        "title": "维护运维任务和有效人日",
        "summary": "只有运维合同需要维护任务级人日；普通销售、实施项目继续按交付期自动分摊。",
        "prerequisites": ["运维合同已确认", "参与员工已维护"],
        "steps": [
            "进入“合同与项目 → 运维任务”，选择所属运维合同并填写任务名称、类型、负责人和计划日期。",
            "任务编号由系统按 YW-年月日-流水号自动生成，无需手工填写。",
            "把任务状态更新为“已完成”；完成任务时填写实际完成日和处理结果。",
            "选中任务，在下方点击“登记人日”，分别为参与员工填写工作日期和0.5、1等人日。",
        ],
        "notes": [
            "同一员工同一天所有任务合计人日不能超过1。",
            "只有“已完成”任务的人日计入成本；已取消和未完成任务只作工作记录。",
            "期间关账后不能再修改所属期间的人日。",
        ],
        "screenshot": "08_maintenance_tasks.png",
    },
    {
        "number": "09",
        "title": "核对运维成本与员工分摊口径",
        "summary": "确认员工本月按项目交付期还是按运维任务人日分摊，并查看运维合同成本。",
        "prerequisites": ["月度人员成本已确认", "已完成运维任务并登记有效人日"],
        "steps": [
            "进入“成本与人员 → 运维成本”，查看员工的交付项目、运维人日和系统建议口径。",
            "员工同时参与交付项目和运维任务时显示“待选择”，点击“设置分摊方式”明确选择一种。",
            "运行成本试算，确认无口径冲突后生成并确认成本快照。",
            "返回运维成本查看有效人日、运维人工、差旅、直接成本和运维总成本。",
        ],
        "notes": [
            "运维人工 = 员工月度成本 × 有效任务人日 ÷ 当月工作日。",
            "未登记人日或未分配工作的部分自动进入闲置成本，不强行摊入运维合同。",
            "按项目交付期分摊的员工继续沿用原规则，不需要填工时。",
        ],
        "screenshot": "09_maintenance_cost.png",
    },
    {
        "number": "10",
        "title": "维护月度人员成本并确认快照",
        "summary": "员工维护完成后，逐月维护工资和单位承担费用，再试算、确认并关账。",
        "prerequisites": ["员工已维护入职离职日期", "工作日历已维护", "项目交付和项目人员已维护"],
        "steps": [
            "进入“成本与人员 → 月度人员成本”，点击复制上月、单人新增或下载工资模板导入。",
            "补齐单位社保、单位公积金和其他单位承担费用，核对实发工资后确认当月成本。",
            "进入“成本试算”检查缺失成本、交付期和项目归属问题。",
            "试算无错误后确认成本快照；期间结束后在系统管理中关账。",
        ],
        "notes": [
            "月度成本等于应发工资、单位社保、单位公积金和其他单位承担费用之和。",
            "个人扣缴只影响实发工资，不计入公司人员成本。",
        ],
        "screenshot": "08_employee_cost.png",
    },
    {
        "number": "11",
        "title": "维护差旅和公司成本费用",
        "summary": "实际发生的项目差旅和公司费用在确认后进入成本分析。",
        "prerequisites": ["员工、费用类型和参考合同已维护"],
        "steps": [
            "进入“成本与人员 → 出差与差旅费用”，新增出差单和费用明细。",
            "财务确认前必须选择归属合同，确认后可上传车票、发票等业务凭证。",
            "公司费用在“成本费用”录入，区分公司级费用与合同专属参考费用。",
        ],
        "notes": [
            "已确认的差旅和费用不能直接删除，应通过后续更正方式处理。",
            "合同专属参考费用不自动重复计入合同标准核算成本。",
        ],
        "screenshot": "09_travel_expense.png",
    },
    {
        "number": "12",
        "title": "登记发票和付款计划",
        "summary": "合同确认后，可按合同登记付款节点和正常、红字发票。",
        "prerequisites": ["合同已确认", "客户开票信息已维护", "我方开票主体已维护"],
        "steps": [
            "进入“收入与回款 → 付款计划”，按合同维护各期金额和计划日期。",
            "进入“发票管理”新增正常发票，选择合同、开票主体并填写发票类型。",
            "核对金额、税额和开票日期后确认；需要更正时使用红字发票或作废。",
        ],
        "notes": [
            "正常发票必须关联合同；已确认发票不能直接修改。",
            "合同发票可上传 PDF 附件并在台账显示回形针。",
        ],
        "screenshot": "10_invoices.png",
    },
    {
        "number": "13",
        "title": "登记回款并完成核销和收入确认",
        "summary": "到账回款先登记确认，再核销到合同、付款计划或发票；收入确认独立处理。",
        "prerequisites": ["合同已确认", "收款账户已维护", "核销目标发票或付款计划已确认"],
        "steps": [
            "进入“收入与回款 → 回款登记”，录入回款单号、金额、到账日期和账户。",
            "确认回款后进入“回款核销”，选择目标并分配金额，系统自动限制可核销余额。",
            "发生退款时从原回款建立退款单并确认，回款余额会自动恢复计算。",
            "进入“收入确认”按会计期间确认不含税经营收入。",
        ],
        "notes": [
            "收入确认不要求先收到回款，回款、开票和收入确认相互独立但可互相对账。",
            "核销记录只能撤销，不能直接删除历史。",
        ],
        "screenshot": "11_receipts.png",
    },
    {
        "number": "14",
        "title": "导入银行流水并完成匹配核对",
        "summary": "银行流水作为资金事实导入，确认后生成草稿收支明细并进行匹配。",
        "prerequisites": ["银行账户已维护", "银行导出流水文件为 xls 或 xlsx"],
        "steps": [
            "进入“资金与流水 → 银行流水”，先下载导入模板确认格式。",
            "点击“导入流水”选择银行文件，预览后确认导入，再确认流水事实。",
            "到“收支明细”补充合同、方向和收支分类并确认。",
            "进入“匹配核对”查看自动候选，确认高可信匹配或逐条人工归集。",
        ],
        "notes": [
            "同一账户相同交易流水号会进行重复校验。",
            "自动匹配只是建议，最终高点或低点匹配都需要人工确认。",
        ],
        "screenshot": "12_bank_flows.png",
    },
    {
        "number": "15",
        "title": "查看驾驶舱和经营报表",
        "summary": "业务数据确认后，在驾驶舱和分析页面查看结果，并导出或打印报表。",
        "prerequisites": ["相关合同、成本、开票、回款或流水已完成确认"],
        "steps": [
            "驾驶舱查看收入、成本、资金、未回款及质保风险，点击风险指标切换合同页签。",
            "“经营分析”按合同、期间、人力、发票、成本和资金视角查看报表。",
            "“报表中心”选择报表和会计月份，可导出 Excel、打印和比较成本版本。",
        ],
        "notes": [
            "金额表底部的统计行汇总当前筛选结果，表头支持排序。",
            "正式经营报表以已确认业务数据和成本快照为准。",
        ],
        "screenshot": "13_reports.png",
    },
    {
        "number": "16",
        "title": "关账、审计和备份恢复",
        "summary": "期末完成成本确认后关账，并定期备份整库和全部附件。",
        "prerequisites": ["成本快照已确认", "具备期间关账或系统管理权限"],
        "steps": [
            "确认每月成本快照后，在“期间关账”关闭会计期间；重开必须由管理员填写原因。",
            "定期进入“备份与恢复”创建完整备份，备份包包含数据库、附件和校验清单。",
            "通过“审计日志”查询用户维护、确认、导入导出、关账和恢复操作。",
        ],
        "notes": [
            "恢复前系统会自动保留当前整包备份，恢复后应重启程序。",
            "备份文件应保存到另一磁盘或安全位置。",
        ],
        "screenshot": "14_backup.png",
    },
]


class UserGuidePage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("pageRoot")
        self.scroll.setWidget(content)
        outer.addWidget(self.scroll)
        root = QVBoxLayout(content)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(14)
        root.addWidget(
            PageHeader(
                "使用说明",
                "按企业实际业务顺序操作；每一步先完成前置条件，再添加合同、人员、成本、回款等任务",
            )
        )
        search_bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(
            "搜索步骤、业务名称或前置条件，例如：客户、员工、合同、回款、续保、备份"
        )
        search_bar.addWidget(self.search, 1)
        self.result_label = QLabel("")
        self.result_label.setObjectName("muted")
        search_bar.addWidget(self.result_label)
        root.addLayout(search_bar)
        tip = QLabel(
            "建议顺序：01 账号权限 → 02 工作日历与参数 → 03 基础资料 → 04 线索 → "
            "05 合同 → 06 交付人员 → 07 年度运维续保 → 08 运维任务人日 → "
            "09 运维成本 → 10 人员成本 → 11 差旅成本 → 12 发票计划 → "
            "13 回款核销 → 14 银行流水 → 15 报表 → 16 关账备份"
        )
        tip.setWordWrap(True)
        tip.setObjectName("warningBanner")
        root.addWidget(tip)
        self.card_widgets = []
        for step in GUIDE_STEPS:
            card = self._build_card(step)
            self.card_widgets.append(card)
            root.addWidget(card)
        self.empty_label = QLabel("没有找到匹配的使用说明，请更换关键词。")
        self.empty_label.setObjectName("muted")
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setVisible(False)
        root.addWidget(self.empty_label)
        root.addStretch(1)
        connect_debounced_search(self.search, self.refresh)
        self.refresh()

    def _build_card(self, step):
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 18)
        layout.setSpacing(9)
        heading = QHBoxLayout()
        badge = QLabel(step["number"])
        badge.setObjectName("guideStepNumber")
        badge.setAlignment(Qt.AlignCenter)
        badge.setFixedSize(42, 34)
        heading.addWidget(badge)
        title = QLabel(step["title"])
        title.setObjectName("guideStepTitle")
        heading.addWidget(title, 1)
        layout.addLayout(heading)
        summary = QLabel(step["summary"])
        summary.setWordWrap(True)
        summary.setObjectName("muted")
        layout.addWidget(summary)
        layout.addWidget(
            self._text_block("前置条件", step["prerequisites"], "#edf4ff")
        )
        layout.addWidget(
            self._text_block(
                "操作步骤",
                [
                    "%d. %s" % (index, value)
                    for index, value in enumerate(step["steps"], 1)
                ],
                "#f7f9fc",
            )
        )
        layout.addWidget(
            self._text_block("注意事项", step["notes"], "#fff7e6")
        )
        screenshot_path = HELP_IMAGE_DIR / step["screenshot"]
        image = QLabel()
        image.setObjectName("guideScreenshot")
        image.setAlignment(Qt.AlignCenter)
        image.setMinimumHeight(260)
        if screenshot_path.is_file():
            pixmap = QPixmap(str(screenshot_path))
            if not pixmap.isNull():
                image.setPixmap(
                    pixmap.scaledToWidth(
                        1080, Qt.SmoothTransformation
                    )
                )
                image.setToolTip(step["title"] + "界面截图")
            else:
                image.setText("截图暂不可用：" + step["screenshot"])
        else:
            image.setText("截图待补充：" + step["screenshot"])
        layout.addWidget(image)
        searchable = " ".join(
            [
                step["number"],
                step["title"],
                step["summary"],
                " ".join(step["prerequisites"]),
                " ".join(step["steps"]),
                " ".join(step["notes"]),
            ]
        ).casefold()
        card._search_text = searchable
        return card

    @staticmethod
    def _text_block(title, lines, background):
        label = QLabel(
            "<b>%s</b><br>%s"
            % (title, "<br>".join(str(line) for line in lines))
        )
        label.setTextFormat(Qt.RichText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setStyleSheet(
            "QLabel { background: %s; border-radius: 6px; padding: 9px 11px; }"
            % background
        )
        return label

    def refresh(self, *args):
        terms = [
            item
            for item in self.search.text().strip().casefold().split()
            if item
        ]
        visible = 0
        for card in self.card_widgets:
            matched = not terms or all(
                term in card._search_text for term in terms
            )
            card.setVisible(matched)
            if matched:
                visible += 1
        self.empty_label.setVisible(visible == 0)
        self.result_label.setText(
            "匹配 %d / %d 项" % (visible, len(self.card_widgets))
        )
