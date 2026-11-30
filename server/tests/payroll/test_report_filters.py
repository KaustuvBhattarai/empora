"""PR-11 (docs/rigo-parity/09-payroll-reports.md): every payroll report takes the shared filters, applied to the
placement saved with each payslip, and the employee group (All, Active, Retired) by exit date."""
from __future__ import annotations

from engines.payroll.numeric import D

from .helpers import execute, get, one
from .test_report_placement import ACCOUNTS, FACTORY, PLANT, transfer_after_lock, w  # noqa: F401  (the fixture)

MONTH = {'bsYear': 2083, 'bsMonth': 5}
SST = {**MONTH, 'sheet': 'sst'}


def ids(rows):
    return sorted(r['employeeId'] for r in rows)


def test_month_sheets_filter_on_the_saved_placement_and_keep_their_totals(w):  # noqa: F811
    demo = w['demo']
    transfer_after_lock(w)
    everyone = get(w['hr'], '/reports/tax-deposit', SST).body['rows']
    assert len(everyone) == 2
    saved = get(w['hr'], '/reports/tax-deposit', {**SST, 'orgUnitId': ACCOUNTS}).body['rows']
    assert len(saved) == 2
    assert get(w['hr'], '/reports/tax-deposit', {**SST, 'orgUnitId': PLANT}).body['rows'] == []
    assert get(w['hr'], '/reports/tax-deposit', {**SST, 'branchId': FACTORY}).body['rows'] == []
    # A filtered report's totals equal the unfiltered totals for the same people.
    code = one('SELECT emp_code FROM employee WHERE id = %s', [demo['sita']])['emp_code']
    sita_all = next(r for r in everyone if r['empCode'] == code)
    sita_only = get(w['hr'], '/reports/tax-deposit', {**SST, 'employeeId': demo['sita']}).body['rows']
    assert sita_only == [sita_all]
    lvl = get(w['hr'], '/reports/retirement-deposit', {**MONTH, 'jobLevel': 'L4'}).body['rows']
    assert [r['empCode'] for r in lvl] == [code]
    assert get(w['hr'], '/reports/retirement-deposit', {**MONTH, 'bank': 'nmb'}).body['rows'] != []
    assert get(w['hr'], '/reports/retirement-deposit', {**MONTH, 'bank': 'NABIL'}).body['rows'] == []


def test_the_employee_group_follows_the_exit_date(w):  # noqa: F811
    demo = w['demo']
    # Ram left on 25 Bhadra (10 Sep 2026), before the period's last day.
    execute("UPDATE employee SET exit_date = '2026-09-10' WHERE id = %s", [demo['ram']])
    retired = get(w['hr'], '/reports/backdated-changes', {**MONTH, 'population': 'retired'})
    assert retired.status == 200
    ram_code = one('SELECT emp_code FROM employee WHERE id = %s', [demo['ram']])['emp_code']
    rf = get(w['hr'], '/reports/retirement-deposit', {**MONTH, 'population': 'retired'}).body['rows']
    assert [r['empCode'] for r in rf] == [ram_code]
    active = get(w['hr'], '/reports/retirement-deposit', {**MONTH, 'population': 'active'}).body['rows']
    assert ram_code not in [r['empCode'] for r in active] and len(active) == 1
    assert get(w['hr'], '/reports/tax-deposit', {**SST, 'population': 'nobody'}).status == 400


def test_annual_tax_and_leave_liability_take_the_filters(w):  # noqa: F811
    demo = w['demo']
    annual = get(w['hr'], '/reports/annual-tax', {'fiscalYearStart': 2083, 'employeeId': demo['ram']}).body['rows']
    assert ids(annual) == [demo['ram']]
    assert get(w['hr'], '/reports/annual-tax', {'fiscalYearStart': 2083, 'orgUnitId': PLANT}).body['rows'] == []
    home = one("SELECT id FROM leave_type WHERE company_id = %s AND code = 'HOME'", [demo['company_id']])
    execute("INSERT INTO leave_ledger (employee_id, leave_type_id, effective_date, delta_days, reason) VALUES (%s, %s, '2026-09-01', 10, 'allocation')",
            [demo['ram'], home['id']])
    r = get(w['hr'], '/reports/leave-liability', {'asOf': '2026-10-01', 'orgUnitId': ACCOUNTS}).body
    # Days to three places, as the leave encashment report (PR-6) writes them.
    assert any(x['leaveType'] == 'Home leave' and x['balance'] == '10.000' for x in r['rows'])
    assert get(w['hr'], '/reports/leave-liability', {'asOf': '2026-10-01', 'orgUnitId': PLANT}).body['rows'] == []
    assert D(get(w['hr'], '/reports/leave-liability', {'asOf': '2026-10-01', 'employeeId': demo['sita']}).body['total']) == 0


def test_pay_variance_takes_the_filters(w):  # noqa: F811
    demo = w['demo']
    rows = get(w['hr'], '/reports/pay-variance', {'runId': w['run'], 'employeeId': demo['sita']}).body['rows']
    assert len(rows) == 1
    assert get(w['hr'], '/reports/pay-variance', {'runId': w['run'], 'branchId': FACTORY}).body['rows'] == []


def test_bad_filters_are_refused(w):  # noqa: F811
    assert get(w['hr'], '/reports/backdated-changes', {**MONTH, 'branchId': 'nope'}).status == 400
    assert get(w['hr'], '/reports/annual-tax', {'from': '2083-13'}).status == 400
    assert get(w['hr'], '/reports/annual-tax', {'from': '2083-06', 'to': '2083-04'}).status == 400
