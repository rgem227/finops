from __future__ import annotations


MIGRATIONS = [
    (
        1,
        """
CREATE TABLE app_user (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'viewer',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    last_login_at TEXT
);

CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES app_user(id),
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id INTEGER,
    summary TEXT NOT NULL,
    changes_json TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE customer (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    tax_no TEXT,
    contact TEXT,
    phone TEXT,
    region TEXT,
    remark TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE partner (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    tax_no TEXT,
    contact TEXT,
    phone TEXT,
    default_commission_type TEXT NOT NULL DEFAULT 'none',
    default_commission_rate_bp INTEGER NOT NULL DEFAULT 0,
    default_commission_amount_cents INTEGER NOT NULL DEFAULT 0,
    remark TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE employee (
    id INTEGER PRIMARY KEY,
    employee_no TEXT UNIQUE,
    name TEXT NOT NULL,
    department TEXT,
    position TEXT,
    hire_date TEXT,
    leave_date TEXT,
    phone TEXT,
    remark TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE bank_account (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    account_type TEXT NOT NULL DEFAULT '银行',
    owner TEXT,
    account_no TEXT,
    opening_balance_cents INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE product_line (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE expense_category (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE expense_type (
    id INTEGER PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES expense_category(id),
    name TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    UNIQUE(category_id, name)
);

CREATE TABLE workday_calendar (
    id INTEGER PRIMARY KEY,
    cal_date TEXT NOT NULL UNIQUE,
    is_workday INTEGER NOT NULL DEFAULT 1,
    description TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE contract (
    id INTEGER PRIMARY KEY,
    contract_no TEXT NOT NULL UNIQUE,
    sign_date TEXT,
    customer_id INTEGER NOT NULL REFERENCES customer(id),
    partner_id INTEGER REFERENCES partner(id),
    contract_type TEXT,
    contract_content TEXT,
    total_amount_cents INTEGER NOT NULL DEFAULT 0,
    commission_type TEXT NOT NULL DEFAULT 'none',
    commission_rate_bp INTEGER NOT NULL DEFAULT 0,
    commission_amount_cents INTEGER NOT NULL DEFAULT 0,
    net_amount_cents INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'draft',
    owner_user_id INTEGER REFERENCES app_user(id),
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_by INTEGER REFERENCES app_user(id),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    confirmed_by INTEGER REFERENCES app_user(id),
    confirmed_at TEXT
);

CREATE TABLE contract_change (
    id INTEGER PRIMARY KEY,
    contract_id INTEGER NOT NULL REFERENCES contract(id),
    change_no TEXT NOT NULL,
    change_type TEXT NOT NULL,
    effective_date TEXT,
    amount_delta_cents INTEGER NOT NULL DEFAULT 0,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    confirmed_by INTEGER REFERENCES app_user(id),
    confirmed_at TEXT,
    UNIQUE(contract_id, change_no)
);

CREATE TABLE project_delivery (
    id INTEGER PRIMARY KEY,
    contract_id INTEGER NOT NULL UNIQUE REFERENCES contract(id),
    delivery_start_date TEXT,
    delivery_end_date TEXT,
    entry_date TEXT,
    exit_date TEXT,
    acceptance_date TEXT,
    warranty_years NUMERIC,
    warranty_end_date TEXT,
    status TEXT NOT NULL DEFAULT '未开始',
    remark TEXT,
    updated_by INTEGER REFERENCES app_user(id),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE project_personnel (
    id INTEGER PRIMARY KEY,
    contract_id INTEGER NOT NULL REFERENCES contract(id),
    employee_id INTEGER NOT NULL REFERENCES employee(id),
    role TEXT NOT NULL DEFAULT '实施',
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    UNIQUE(contract_id, employee_id)
);

CREATE TABLE employee_month_cost (
    id INTEGER PRIMARY KEY,
    employee_id INTEGER NOT NULL REFERENCES employee(id),
    period TEXT NOT NULL,
    gross_salary_cents INTEGER NOT NULL DEFAULT 0,
    employer_social_insurance_cents INTEGER NOT NULL DEFAULT 0,
    employer_housing_fund_cents INTEGER NOT NULL DEFAULT 0,
    employer_other_cents INTEGER NOT NULL DEFAULT 0,
    total_cost_cents INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'draft',
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_by INTEGER REFERENCES app_user(id),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    confirmed_by INTEGER REFERENCES app_user(id),
    confirmed_at TEXT,
    UNIQUE(employee_id, period)
);

CREATE TABLE travel_expense_item (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE travel_trip (
    id INTEGER PRIMARY KEY,
    employee_id INTEGER NOT NULL REFERENCES employee(id),
    contract_id INTEGER REFERENCES contract(id),
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    destination TEXT,
    days INTEGER NOT NULL,
    subsidy_per_day_cents INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'draft',
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    confirmed_by INTEGER REFERENCES app_user(id),
    confirmed_at TEXT
);

CREATE TABLE travel_expense (
    id INTEGER PRIMARY KEY,
    trip_id INTEGER NOT NULL REFERENCES travel_trip(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES travel_expense_item(id),
    expense_date TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    remark TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE cost_expense (
    id INTEGER PRIMARY KEY,
    expense_date TEXT NOT NULL,
    category_id INTEGER NOT NULL REFERENCES expense_category(id),
    type_id INTEGER NOT NULL REFERENCES expense_type(id),
    detail TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    contract_id INTEGER REFERENCES contract(id),
    supplier TEXT,
    department TEXT,
    status TEXT NOT NULL DEFAULT 'draft',
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    confirmed_by INTEGER REFERENCES app_user(id),
    confirmed_at TEXT
);

CREATE TABLE invoice (
    id INTEGER PRIMARY KEY,
    contract_id INTEGER REFERENCES contract(id),
    original_invoice_id INTEGER REFERENCES invoice(id),
    invoice_kind TEXT NOT NULL DEFAULT 'normal',
    invoice_code TEXT,
    issuer TEXT,
    invoice_date TEXT NOT NULL,
    counterparty TEXT NOT NULL,
    tax_no TEXT,
    item_name TEXT,
    amount_incl_tax_cents INTEGER NOT NULL DEFAULT 0,
    tax_rate_bp INTEGER NOT NULL DEFAULT 0,
    tax_amount_cents INTEGER NOT NULL DEFAULT 0,
    amount_excl_tax_cents INTEGER NOT NULL DEFAULT 0,
    delivery_status TEXT NOT NULL DEFAULT '未送达',
    status TEXT NOT NULL DEFAULT 'draft',
    handler TEXT,
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    confirmed_by INTEGER REFERENCES app_user(id),
    confirmed_at TEXT,
    UNIQUE(issuer, invoice_code)
);

CREATE TABLE payment_plan (
    id INTEGER PRIMARY KEY,
    contract_id INTEGER NOT NULL REFERENCES contract(id),
    seq INTEGER NOT NULL,
    name TEXT NOT NULL,
    ratio_bp INTEGER,
    planned_amount_cents INTEGER NOT NULL DEFAULT 0,
    planned_date TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    UNIQUE(contract_id, seq)
);

CREATE TABLE payment_receipt (
    id INTEGER PRIMARY KEY,
    receipt_no TEXT NOT NULL UNIQUE,
    contract_id INTEGER REFERENCES contract(id),
    receipt_date TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    account_id INTEGER REFERENCES bank_account(id),
    counterparty TEXT,
    bank_ref TEXT,
    status TEXT NOT NULL DEFAULT 'draft',
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    confirmed_by INTEGER REFERENCES app_user(id),
    confirmed_at TEXT
);

CREATE TABLE receipt_allocation (
    id INTEGER PRIMARY KEY,
    receipt_id INTEGER NOT NULL REFERENCES payment_receipt(id),
    contract_id INTEGER NOT NULL REFERENCES contract(id),
    target_type TEXT NOT NULL,
    target_id INTEGER NOT NULL,
    amount_cents INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    reversed_by INTEGER REFERENCES app_user(id),
    reversed_at TEXT,
    remark TEXT
);

CREATE TABLE refund (
    id INTEGER PRIMARY KEY,
    refund_no TEXT NOT NULL UNIQUE,
    receipt_id INTEGER NOT NULL REFERENCES payment_receipt(id),
    refund_date TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    account_id INTEGER REFERENCES bank_account(id),
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    confirmed_by INTEGER REFERENCES app_user(id),
    confirmed_at TEXT
);

CREATE TABLE revenue_recognition (
    id INTEGER PRIMARY KEY,
    contract_id INTEGER NOT NULL REFERENCES contract(id),
    period TEXT NOT NULL,
    amount_excl_tax_cents INTEGER NOT NULL,
    basis TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    confirmed_by INTEGER REFERENCES app_user(id),
    confirmed_at TEXT,
    UNIQUE(contract_id, period)
);

CREATE TABLE bank_flow (
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES bank_account(id),
    txn_date TEXT NOT NULL,
    debit_amount_cents INTEGER NOT NULL DEFAULT 0,
    credit_amount_cents INTEGER NOT NULL DEFAULT 0,
    balance_cents INTEGER,
    counterparty_name TEXT,
    counterparty_account TEXT,
    txn_serial TEXT,
    summary TEXT,
    source_type TEXT NOT NULL DEFAULT 'manual',
    status TEXT NOT NULL DEFAULT 'draft',
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    confirmed_by INTEGER REFERENCES app_user(id),
    confirmed_at TEXT,
    UNIQUE(account_id, txn_serial)
);

CREATE TABLE ledger_entry (
    id INTEGER PRIMARY KEY,
    entry_date TEXT NOT NULL,
    voucher_no TEXT,
    summary TEXT NOT NULL,
    direction TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    account_id INTEGER REFERENCES bank_account(id),
    counterparty TEXT,
    contract_id INTEGER REFERENCES contract(id),
    related_type TEXT,
    related_id INTEGER,
    status TEXT NOT NULL DEFAULT 'draft',
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    confirmed_by INTEGER REFERENCES app_user(id),
    confirmed_at TEXT
);

CREATE TABLE reconciliation_link (
    id INTEGER PRIMARY KEY,
    bank_flow_id INTEGER NOT NULL REFERENCES bank_flow(id),
    target_type TEXT NOT NULL,
    target_id INTEGER NOT NULL,
    amount_cents INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    remark TEXT
);

CREATE TABLE period_labor_result (
    id INTEGER PRIMARY KEY,
    period TEXT NOT NULL,
    employee_id INTEGER NOT NULL REFERENCES employee(id),
    monthly_cost_cents INTEGER NOT NULL,
    total_project_days INTEGER NOT NULL,
    workdays INTEGER NOT NULL,
    coverage NUMERIC NOT NULL,
    idle_cost_cents INTEGER NOT NULL,
    calculation_version INTEGER NOT NULL,
    confirmed_by INTEGER REFERENCES app_user(id),
    confirmed_at TEXT NOT NULL,
    UNIQUE(period, employee_id, calculation_version)
);

CREATE TABLE period_cost_allocation (
    id INTEGER PRIMARY KEY,
    period TEXT NOT NULL,
    contract_id INTEGER NOT NULL REFERENCES contract(id),
    employee_id INTEGER NOT NULL REFERENCES employee(id),
    engaged_days INTEGER NOT NULL,
    total_engaged_days INTEGER NOT NULL,
    period_workdays INTEGER NOT NULL,
    coverage NUMERIC NOT NULL,
    employee_month_cost_cents INTEGER NOT NULL,
    allocated_cost_cents INTEGER NOT NULL,
    calculation_version INTEGER NOT NULL,
    confirmed_at TEXT NOT NULL,
    UNIQUE(period, contract_id, employee_id, calculation_version)
);

CREATE TABLE accounting_period (
    period TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'open',
    calculation_version INTEGER,
    closed_by INTEGER REFERENCES app_user(id),
    closed_at TEXT,
    reopened_by INTEGER REFERENCES app_user(id),
    reopened_at TEXT,
    remark TEXT
);

CREATE TABLE system_setting (
    key TEXT PRIMARY KEY,
    value TEXT,
    remark TEXT,
    updated_by INTEGER REFERENCES app_user(id),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE attachment (
    id INTEGER PRIMARY KEY,
    file_name TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    file_hash TEXT NOT NULL,
    file_size INTEGER NOT NULL,
    mime_type TEXT,
    uploaded_by INTEGER REFERENCES app_user(id),
    uploaded_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE attachment_link (
    id INTEGER PRIMARY KEY,
    attachment_id INTEGER NOT NULL REFERENCES attachment(id),
    entity_type TEXT NOT NULL,
    entity_id INTEGER NOT NULL,
    UNIQUE(attachment_id, entity_type, entity_id)
);

CREATE INDEX idx_contract_customer ON contract(customer_id);
CREATE INDEX idx_contract_status ON contract(status);
CREATE INDEX idx_change_contract ON contract_change(contract_id);
CREATE INDEX idx_personnel_contract ON project_personnel(contract_id);
CREATE INDEX idx_personnel_employee ON project_personnel(employee_id);
CREATE INDEX idx_month_cost_period ON employee_month_cost(period);
CREATE INDEX idx_trip_contract ON travel_trip(contract_id);
CREATE INDEX idx_trip_employee ON travel_trip(employee_id);
CREATE INDEX idx_trip_dates ON travel_trip(start_date, end_date);
CREATE INDEX idx_invoice_contract ON invoice(contract_id);
CREATE INDEX idx_invoice_date ON invoice(invoice_date);
CREATE INDEX idx_plan_contract ON payment_plan(contract_id);
CREATE INDEX idx_receipt_contract ON payment_receipt(contract_id);
CREATE INDEX idx_receipt_date ON payment_receipt(receipt_date);
CREATE INDEX idx_allocation_receipt ON receipt_allocation(receipt_id);
CREATE INDEX idx_flow_date ON bank_flow(txn_date);
CREATE INDEX idx_ledger_date ON ledger_entry(entry_date);
CREATE INDEX idx_labor_result_period ON period_labor_result(period);
CREATE INDEX idx_cost_allocation_period ON period_cost_allocation(period);
CREATE INDEX idx_audit_entity ON audit_log(entity_type, entity_id);
CREATE INDEX idx_audit_created ON audit_log(created_at);
"""
    ),
    (
        2,
        """
ALTER TABLE contract ADD COLUMN contract_name TEXT;

-- v1 正式库已有合同用合同内容回填名称，后续可在草稿或变更流程中维护正式名称。
UPDATE contract
SET contract_name = contract_content
WHERE contract_name IS NULL AND COALESCE(contract_content,'') <> '';

UPDATE contract
SET contract_name = contract_no
WHERE contract_name IS NULL;
""",
    ),
    (
        3,
        """
ALTER TABLE invoice ADD COLUMN invoice_type TEXT NOT NULL DEFAULT '普票';

-- 已录入参考资料中的首张增值税专用发票。
UPDATE invoice SET invoice_type='专票' WHERE invoice_code='00154608';
""",
    ),
    (
        4,
        """
CREATE TABLE invoice_issuer (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    tax_no TEXT NOT NULL,
    address TEXT,
    phone TEXT,
    bank_name TEXT,
    bank_account TEXT,
    remark TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

ALTER TABLE customer ADD COLUMN invoice_title TEXT;
ALTER TABLE customer ADD COLUMN invoice_address TEXT;
ALTER TABLE customer ADD COLUMN invoice_phone TEXT;
ALTER TABLE customer ADD COLUMN bank_name TEXT;
ALTER TABLE customer ADD COLUMN bank_account TEXT;

ALTER TABLE partner ADD COLUMN invoice_title TEXT;
ALTER TABLE partner ADD COLUMN invoice_address TEXT;
ALTER TABLE partner ADD COLUMN invoice_phone TEXT;
ALTER TABLE partner ADD COLUMN bank_name TEXT;
ALTER TABLE partner ADD COLUMN bank_account TEXT;

UPDATE customer SET invoice_title=name, invoice_phone=phone
WHERE invoice_title IS NULL;
UPDATE partner SET invoice_title=name, invoice_phone=phone
WHERE invoice_title IS NULL;

ALTER TABLE invoice ADD COLUMN issuer_id INTEGER REFERENCES invoice_issuer(id);
ALTER TABLE invoice ADD COLUMN issuer_tax_no TEXT;
ALTER TABLE invoice ADD COLUMN issuer_address TEXT;
ALTER TABLE invoice ADD COLUMN issuer_phone TEXT;
ALTER TABLE invoice ADD COLUMN issuer_bank_name TEXT;
ALTER TABLE invoice ADD COLUMN issuer_bank_account TEXT;
ALTER TABLE invoice ADD COLUMN counterparty_type TEXT;
ALTER TABLE invoice ADD COLUMN counterparty_id INTEGER;
ALTER TABLE invoice ADD COLUMN counterparty_address TEXT;
ALTER TABLE invoice ADD COLUMN counterparty_phone TEXT;
ALTER TABLE invoice ADD COLUMN counterparty_bank_name TEXT;
ALTER TABLE invoice ADD COLUMN counterparty_bank_account TEXT;

INSERT OR IGNORE INTO invoice_issuer(name,tax_no,remark)
SELECT DISTINCT issuer,'待完善','由现有发票回填，请在基础资料中完善'
FROM invoice WHERE COALESCE(issuer,'')<>'';

UPDATE invoice SET issuer_id=(
    SELECT id FROM invoice_issuer WHERE name=invoice.issuer
) WHERE issuer_id IS NULL AND COALESCE(issuer,'')<>'';

UPDATE invoice SET issuer_tax_no=(
    SELECT tax_no FROM invoice_issuer WHERE id=invoice.issuer_id
) WHERE issuer_id IS NOT NULL;

UPDATE invoice SET counterparty_type='partner',counterparty_id=(
    SELECT id FROM partner
    WHERE name=invoice.counterparty OR invoice_title=invoice.counterparty
    LIMIT 1
) WHERE counterparty_id IS NULL AND EXISTS(
    SELECT 1 FROM partner
    WHERE name=invoice.counterparty OR invoice_title=invoice.counterparty
);

UPDATE invoice SET counterparty_type='customer',counterparty_id=(
    SELECT id FROM customer
    WHERE name=invoice.counterparty OR invoice_title=invoice.counterparty
    LIMIT 1
) WHERE counterparty_id IS NULL AND EXISTS(
    SELECT 1 FROM customer
    WHERE name=invoice.counterparty OR invoice_title=invoice.counterparty
);

UPDATE invoice SET counterparty_address=(
    SELECT invoice_address FROM partner WHERE id=invoice.counterparty_id
) WHERE counterparty_type='partner' AND counterparty_id IS NOT NULL;
UPDATE invoice SET counterparty_phone=(
    SELECT COALESCE(invoice_phone,phone) FROM partner WHERE id=invoice.counterparty_id
) WHERE counterparty_type='partner' AND counterparty_id IS NOT NULL;
UPDATE invoice SET counterparty_bank_name=(
    SELECT bank_name FROM partner WHERE id=invoice.counterparty_id
) WHERE counterparty_type='partner' AND counterparty_id IS NOT NULL;
UPDATE invoice SET counterparty_bank_account=(
    SELECT bank_account FROM partner WHERE id=invoice.counterparty_id
) WHERE counterparty_type='partner' AND counterparty_id IS NOT NULL;
""",
    ),
    (
        5,
        """
ALTER TABLE employee_month_cost
ADD COLUMN personal_deduction_cents INTEGER NOT NULL DEFAULT 0;
ALTER TABLE employee_month_cost
ADD COLUMN net_pay_cents INTEGER NOT NULL DEFAULT 0;

-- 现有业务核对数据的个人扣缴和实发工资取自参考资料。
UPDATE employee_month_cost
SET personal_deduction_cents=44528,
    net_pay_cents=gross_salary_cents-44528
WHERE period IN ('2024-01','2024-02','2024-03')
  AND gross_salary_cents IN (800000,700000)
  AND status='confirmed';
""",
    ),
    (
        6,
        """
ALTER TABLE bank_flow ADD COLUMN txn_time TEXT;
ALTER TABLE bank_flow ADD COLUMN counterparty_bank TEXT;
ALTER TABLE bank_flow ADD COLUMN voucher_no TEXT;
ALTER TABLE bank_flow ADD COLUMN record_status TEXT;
ALTER TABLE bank_flow ADD COLUMN remark TEXT;
ALTER TABLE bank_flow ADD COLUMN source_file TEXT;
""",
    ),
    (
        7,
        """
CREATE UNIQUE INDEX IF NOT EXISTS uq_ledger_bank_flow
ON ledger_entry(related_type, related_id)
WHERE related_type='bank_flow' AND related_id IS NOT NULL;

INSERT OR IGNORE INTO ledger_entry(
    entry_date,voucher_no,summary,direction,amount_cents,account_id,
    counterparty,related_type,related_id,status,remark,created_by
)
SELECT
    bf.txn_date,
    bf.voucher_no,
    COALESCE(NULLIF(bf.summary,''),NULLIF(bf.remark,''),'银行流水导入'),
    CASE WHEN bf.credit_amount_cents>0 THEN '收入' ELSE '支出' END,
    CASE WHEN bf.credit_amount_cents>0
         THEN bf.credit_amount_cents ELSE bf.debit_amount_cents END,
    bf.account_id,
    bf.counterparty_name,
    'bank_flow',
    bf.id,
    'draft',
    bf.remark,
    bf.created_by
FROM bank_flow bf
WHERE bf.status='confirmed'
  AND (bf.credit_amount_cents>0 OR bf.debit_amount_cents>0);
""",
    ),
    (
        8,
        """
CREATE TABLE role_permission (
    role_code TEXT NOT NULL,
    permission_code TEXT NOT NULL,
    allowed INTEGER NOT NULL DEFAULT 0,
    updated_by INTEGER REFERENCES app_user(id),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    PRIMARY KEY(role_code, permission_code)
);

INSERT INTO role_permission(role_code,permission_code,allowed)
SELECT 'admin', code, 1 FROM (
    SELECT 'business.view' AS code UNION ALL SELECT 'business.edit'
    UNION ALL SELECT 'financial.confirm' UNION ALL SELECT 'data.import'
    UNION ALL SELECT 'data.export' UNION ALL SELECT 'period.close'
    UNION ALL SELECT 'basic.view' UNION ALL SELECT 'basic.edit'
    UNION ALL SELECT 'report.view' UNION ALL SELECT 'audit.view'
    UNION ALL SELECT 'system.users' UNION ALL SELECT 'system.settings'
    UNION ALL SELECT 'system.backup' UNION ALL SELECT 'system.restore'
    UNION ALL SELECT 'system.admin'
);

INSERT INTO role_permission(role_code,permission_code,allowed) VALUES
('finance','business.view',1),('finance','business.edit',1),
('finance','financial.confirm',1),('finance','data.import',1),
('finance','data.export',1),('finance','period.close',1),
('finance','basic.view',1),('finance','basic.edit',1),
('finance','report.view',1),('finance','audit.view',1),
('finance','system.admin',0),('finance','system.users',0),
('finance','system.settings',0),('finance','system.backup',0),
('finance','system.restore',0),
('project','business.view',1),('project','business.edit',1),
('project','basic.view',1),('project','report.view',0),
('project','financial.confirm',0),('project','data.import',0),
('project','data.export',0),('project','period.close',0),
('project','basic.edit',0),('project','audit.view',0),
('project','system.users',0),('project','system.settings',0),
('project','system.backup',0),('project','system.restore',0),
('project','system.admin',0),
('business','business.view',1),('business','business.edit',1),
('business','basic.view',1),('business','basic.edit',1),
('business','report.view',1),('business','financial.confirm',0),
('business','data.import',0),('business','data.export',0),
('business','period.close',0),('business','audit.view',0),
('business','system.users',0),('business','system.settings',0),
('business','system.backup',0),('business','system.restore',0),
('business','system.admin',0),
('viewer','business.view',1),('viewer','basic.view',1),
('viewer','report.view',1),('viewer','business.edit',0),
('viewer','financial.confirm',0),('viewer','data.import',0),
('viewer','data.export',0),('viewer','period.close',0),
('viewer','basic.edit',0),('viewer','audit.view',0),
('viewer','system.users',0),('viewer','system.settings',0),
('viewer','system.backup',0),('viewer','system.restore',0),
('viewer','system.admin',0);
""",
    ),
    (
        9,
        """
CREATE TABLE sales_lead (
    id INTEGER PRIMARY KEY,
    lead_no TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    customer_id INTEGER REFERENCES customer(id),
    customer_name_draft TEXT,
    partner_id INTEGER REFERENCES partner(id),
    business_line_id INTEGER REFERENCES product_line(id),
    source TEXT,
    stage TEXT NOT NULL DEFAULT 'new',
    owner_user_id INTEGER NOT NULL REFERENCES app_user(id),
    region TEXT,
    department TEXT,
    need_description TEXT,
    estimated_amount_cents INTEGER NOT NULL DEFAULT 0,
    expected_sign_date TEXT,
    probability_bp INTEGER NOT NULL DEFAULT 1000,
    next_followup_date TEXT,
    priority TEXT NOT NULL DEFAULT '中',
    lost_reason_category TEXT,
    lost_reason TEXT,
    won_at TEXT,
    converted_at TEXT,
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_by INTEGER REFERENCES app_user(id),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE lead_contact (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES sales_lead(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    position TEXT,
    phone TEXT,
    email TEXT,
    decision_role TEXT,
    is_primary INTEGER NOT NULL DEFAULT 0,
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE lead_followup (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES sales_lead(id) ON DELETE CASCADE,
    occurred_at TEXT NOT NULL,
    method TEXT NOT NULL,
    content TEXT NOT NULL,
    result TEXT,
    next_action TEXT,
    next_followup_date TEXT,
    owner_user_id INTEGER NOT NULL REFERENCES app_user(id),
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE lead_task (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES sales_lead(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    due_date TEXT NOT NULL,
    owner_user_id INTEGER NOT NULL REFERENCES app_user(id),
    priority TEXT NOT NULL DEFAULT '中',
    status TEXT NOT NULL DEFAULT 'pending',
    source_followup_id INTEGER REFERENCES lead_followup(id) ON DELETE SET NULL,
    completed_at TEXT,
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE lead_stage_history (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES sales_lead(id) ON DELETE CASCADE,
    from_stage TEXT,
    to_stage TEXT NOT NULL,
    reason TEXT,
    changed_by INTEGER REFERENCES app_user(id),
    changed_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

ALTER TABLE contract ADD COLUMN lead_id INTEGER REFERENCES sales_lead(id);

CREATE INDEX idx_lead_stage ON sales_lead(stage);
CREATE INDEX idx_lead_owner ON sales_lead(owner_user_id);
CREATE INDEX idx_lead_next_followup ON sales_lead(next_followup_date);
CREATE INDEX idx_lead_contact ON lead_contact(lead_id);
CREATE INDEX idx_lead_followup ON lead_followup(lead_id,occurred_at);
CREATE INDEX idx_lead_task_due ON lead_task(status,due_date);
CREATE INDEX idx_contract_lead ON contract(lead_id);

INSERT INTO role_permission(role_code,permission_code,allowed) VALUES
('admin','lead.view',1),('admin','lead.edit',1),('admin','lead.followup',1),
('admin','lead.convert',1),('admin','lead.manage',1),
('finance','lead.view',1),('finance','lead.edit',0),('finance','lead.followup',0),
('finance','lead.convert',0),('finance','lead.manage',0),
('project','lead.view',1),('project','lead.edit',1),('project','lead.followup',1),
('project','lead.convert',0),('project','lead.manage',0),
('business','lead.view',1),('business','lead.edit',1),('business','lead.followup',1),
('business','lead.convert',1),('business','lead.manage',1),
('viewer','lead.view',1),('viewer','lead.edit',0),('viewer','lead.followup',0),
('viewer','lead.convert',0),('viewer','lead.manage',0);
""",
    ),
    (
        10,
        """
CREATE TABLE lead_requirement (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES sales_lead(id) ON DELETE CASCADE,
    version_no INTEGER NOT NULL,
    title TEXT NOT NULL,
    record_date TEXT NOT NULL,
    source_contact TEXT,
    summary TEXT,
    scope TEXT,
    constraints TEXT,
    budget_cents INTEGER NOT NULL DEFAULT 0,
    target_date TEXT,
    status TEXT NOT NULL DEFAULT 'draft',
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    confirmed_by INTEGER REFERENCES app_user(id),
    confirmed_at TEXT,
    UNIQUE(lead_id,version_no)
);

CREATE TABLE lead_quote (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES sales_lead(id) ON DELETE CASCADE,
    version_no INTEGER NOT NULL,
    quote_no TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    quote_date TEXT NOT NULL,
    valid_until TEXT,
    tax_included INTEGER NOT NULL DEFAULT 1,
    tax_rate_bp INTEGER NOT NULL DEFAULT 0,
    total_amount_cents INTEGER NOT NULL DEFAULT 0,
    discount_note TEXT,
    implementation_period TEXT,
    payment_terms TEXT,
    summary TEXT,
    status TEXT NOT NULL DEFAULT 'draft',
    is_current INTEGER NOT NULL DEFAULT 0,
    accepted_at TEXT,
    rejected_at TEXT,
    rejection_reason TEXT,
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_by INTEGER REFERENCES app_user(id),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    submitted_at TEXT,
    UNIQUE(lead_id,version_no)
);

ALTER TABLE attachment_link ADD COLUMN category TEXT;

CREATE INDEX idx_lead_requirement ON lead_requirement(lead_id,version_no);
CREATE INDEX idx_lead_quote ON lead_quote(lead_id,version_no);
""",
    ),
    (
        11,
        """
ALTER TABLE lead_contact ADD COLUMN wechat TEXT;
""",
    ),
    (
        12,
        """
ALTER TABLE project_delivery ADD COLUMN renewal_status TEXT NOT NULL DEFAULT '待确认';
ALTER TABLE project_delivery ADD COLUMN renewal_remark TEXT;

CREATE TABLE contract_warranty_renewal (
    id INTEGER PRIMARY KEY,
    contract_id INTEGER NOT NULL REFERENCES contract(id),
    previous_end_date TEXT,
    new_end_date TEXT,
    decision TEXT NOT NULL,
    processed_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    processed_by INTEGER REFERENCES app_user(id),
    remark TEXT
);

CREATE INDEX idx_warranty_renewal_contract
ON contract_warranty_renewal(contract_id, processed_at);
""",
    ),
    (
        13,
        """
ALTER TABLE contract_warranty_renewal
ADD COLUMN renewal_contract_id INTEGER REFERENCES contract(id);
ALTER TABLE contract_warranty_renewal ADD COLUMN period_start TEXT;
ALTER TABLE contract_warranty_renewal ADD COLUMN period_end TEXT;
ALTER TABLE contract_warranty_renewal
ADD COLUMN status TEXT NOT NULL DEFAULT 'active';

CREATE INDEX idx_warranty_renewal_next
ON contract_warranty_renewal(renewal_contract_id,status);
""",
    ),
    (
        14,
        """
CREATE UNIQUE INDEX idx_warranty_one_next_per_source
ON contract_warranty_renewal(contract_id)
WHERE decision='续保' AND status='active';

CREATE UNIQUE INDEX idx_warranty_one_source_per_renewal
ON contract_warranty_renewal(renewal_contract_id)
WHERE decision='续保' AND status='active'
  AND renewal_contract_id IS NOT NULL;
""",
    ),
    (
        15,
        """
ALTER TABLE contract ADD COLUMN service_start_date TEXT;
ALTER TABLE contract ADD COLUMN service_end_date TEXT;

UPDATE contract
SET service_start_date=(
        SELECT pd.delivery_start_date FROM project_delivery pd
        WHERE pd.contract_id=contract.id
    ),
    service_end_date=(
        SELECT COALESCE(pd.warranty_end_date,pd.delivery_end_date)
        FROM project_delivery pd WHERE pd.contract_id=contract.id
    )
WHERE contract_type='运维';

UPDATE contract_warranty_renewal
SET period_start=COALESCE((
        SELECT c.service_start_date FROM contract c
        WHERE c.id=contract_warranty_renewal.renewal_contract_id
    ),period_start),
    period_end=COALESCE((
        SELECT c.service_end_date FROM contract c
        WHERE c.id=contract_warranty_renewal.renewal_contract_id
    ),period_end)
WHERE decision='续保' AND renewal_contract_id IS NOT NULL;

DROP INDEX IF EXISTS idx_warranty_one_next_per_source;

WITH RECURSIVE renewal_tree(link_id,root_id) AS (
    SELECT wr.id,wr.contract_id
    FROM contract_warranty_renewal wr
    JOIN contract c ON c.id=wr.contract_id
    WHERE wr.decision='续保'
      AND wr.renewal_contract_id IS NOT NULL
      AND c.contract_type<>'运维'
    UNION ALL
    SELECT child.id,renewal_tree.root_id
    FROM contract_warranty_renewal child
    JOIN renewal_tree
      ON child.contract_id=(
          SELECT parent.renewal_contract_id
          FROM contract_warranty_renewal parent
          WHERE parent.id=renewal_tree.link_id
      )
    WHERE child.decision='续保'
      AND child.renewal_contract_id IS NOT NULL
)
UPDATE contract_warranty_renewal
SET contract_id=(
    SELECT renewal_tree.root_id FROM renewal_tree
    WHERE renewal_tree.link_id=contract_warranty_renewal.id
)
WHERE id IN (SELECT link_id FROM renewal_tree);

UPDATE contract
SET service_start_date=COALESCE(service_start_date,(
        SELECT wr.period_start FROM contract_warranty_renewal wr
        WHERE wr.renewal_contract_id=contract.id
          AND wr.decision='续保' AND wr.status='active'
        ORDER BY wr.id DESC LIMIT 1
    )),
    service_end_date=COALESCE(service_end_date,(
        SELECT wr.period_end FROM contract_warranty_renewal wr
        WHERE wr.renewal_contract_id=contract.id
          AND wr.decision='续保' AND wr.status='active'
        ORDER BY wr.id DESC LIMIT 1
    ))
WHERE contract_type='运维';

CREATE UNIQUE INDEX idx_warranty_pair_unique
ON contract_warranty_renewal(contract_id,renewal_contract_id)
WHERE decision='续保' AND status='active'
  AND renewal_contract_id IS NOT NULL;

DELETE FROM project_delivery
WHERE contract_id IN (SELECT id FROM contract WHERE contract_type='运维');
""",
    ),
    (
        16,
        """
CREATE TABLE maintenance_task (
    id INTEGER PRIMARY KEY,
    contract_id INTEGER NOT NULL REFERENCES contract(id),
    task_no TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    task_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    priority TEXT NOT NULL DEFAULT '中',
    owner_employee_id INTEGER REFERENCES employee(id),
    planned_start_date TEXT,
    planned_end_date TEXT,
    completed_date TEXT,
    estimated_person_days NUMERIC NOT NULL DEFAULT 0,
    description TEXT,
    result TEXT,
    customer_confirmed INTEGER NOT NULL DEFAULT 0,
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_by INTEGER REFERENCES app_user(id),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE maintenance_task_workload (
    id INTEGER PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES maintenance_task(id) ON DELETE CASCADE,
    employee_id INTEGER NOT NULL REFERENCES employee(id),
    work_date TEXT NOT NULL,
    person_days NUMERIC NOT NULL,
    remark TEXT,
    created_by INTEGER REFERENCES app_user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE employee_cost_mode (
    employee_id INTEGER NOT NULL REFERENCES employee(id),
    period TEXT NOT NULL,
    mode TEXT NOT NULL,
    updated_by INTEGER REFERENCES app_user(id),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    PRIMARY KEY(employee_id, period)
);

ALTER TABLE period_labor_result
ADD COLUMN allocation_mode TEXT NOT NULL DEFAULT 'delivery';
ALTER TABLE period_cost_allocation
ADD COLUMN allocation_mode TEXT NOT NULL DEFAULT 'delivery';

CREATE INDEX idx_maintenance_task_contract
ON maintenance_task(contract_id,status);
CREATE INDEX idx_maintenance_workload_employee_date
ON maintenance_task_workload(employee_id,work_date);
""",
    ),
]

