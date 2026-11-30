"""PR-1 and PR-3 (docs/rigo-parity/09-payroll-reports.md): the Tax Deposit Report (IRD e-TDS sheets, TDS type 20 and
SST type 33) and the Retirement Fund Deposit (one sheet per fund, each in its portal's layout), as Rigo gives them to
HKU, from every locked run of the month."""
from __future__ import annotations

import pytest

from engines.payroll.numeric import D

from empora.payroll.compliance import sst_share
from empora.payroll.deposits import etds_codes, slip_tax_parts, t_date

from .helpers import execute, get, one, post, rows
from .test_report_placement import ACCOUNTS, PLANT, locked_month, lock

MONTH = {'bsYear': 2083, 'bsMonth': 5}
ETDS = ['PAN', 'Name', 'T Date', 'Date Type', 'Payment Amount', 'TDS Amount', 'TDS Type']


@pytest.fixture
def taxed(demo, login_as):
    """Bhadra 2083 with a locked regular run and a locked bonus run. Sita (SSF, so no SST) earns enough to pay income
    tax and puts 5,000 a month into CIT; Ram is in no fund, so his first band is social security tax."""
    execute("UPDATE employee SET regime = 'none' WHERE id = %s", [demo['ram']])
    execute("UPDATE employee SET cit_id = 'CIT-77' WHERE id = %s", [demo['sita']])
    execute("INSERT INTO tax_declaration (employee_id, fiscal_year_start, cit_monthly, status) VALUES (%s, 2083, 5000, 'verified')",
            [demo['sita']])
    w = locked_month(demo, login_as, basic=(('sita', '150000.00'), ('ram', '30000.00')))
    b = post(w['hr'], '/runs/bonus', {'periodId': w['periodId'], 'fiscalYearStart': 2083, 'netProfit': '1000000.00'})
    assert b.status == 201, b
    assert post(w['hr'], f"/runs/{b.body['id']}/compute").status == 200
    lock(w['hr'], b.body['id'])
    return {**w, 'bonus': b.body['id']}


def withheld(run_ids):
    """Per employee: (SST, income tax) of every payslip of the runs, read the way the report reads each payslip."""
    out: dict[str, list] = {}
    for s in rows('SELECT id, employee_id, tds, inputs_snapshot #> \'{result,tax}\' AS tax FROM payslip WHERE run_id = ANY(%s::uuid[])',
                  [list(run_ids)]):
        lines = {r['component_code']: D(r['amount']) for r in rows(
            "SELECT component_code, amount FROM payslip_line WHERE payslip_id = %s AND component_code IN ('TDS', 'SST')", [s['id']])}
        sst, income = slip_tax_parts({'tds': s['tds'], 'tax': s['tax']}, lines)
        cur = out.setdefault(str(s['employee_id']), [D(0), D(0), D(0)])
        cur[0], cur[1], cur[2] = cur[0] + sst, cur[1] + income, cur[2] + D(s['tds'])
    return out


def test_the_tds_and_sst_sheets_add_both_runs_and_split_all_tax_withheld(taxed):
    demo, hr = taxed['demo'], taxed['hr']
    tds = get(hr, '/reports/tax-deposit', {**MONTH, 'sheet': 'tds'}).body
    sst = get(hr, '/reports/tax-deposit', {**MONTH, 'sheet': 'sst'}).body
    assert [c['header'] for c in tds['columns']] == ETDS == [c['header'] for c in sst['columns']]
    parts = withheld([taxed['run'], taxed['bonus']])
    sita, ram = parts[demo['sita']], parts[demo['ram']]
    assert sita[1] > 0 and sita[0] == 0 and ram[0] > 0
    # Both runs paid Sita, and both withheld tax from her.
    assert one('SELECT count(*)::int AS n FROM payslip WHERE employee_id = %s AND run_id IN (%s, %s) AND tds > 0',
               [demo['sita'], taxed['run'], taxed['bonus']])['n'] == 2
    by_tds = {r['employeeId']: r for r in tds['rows']}
    by_sst = {r['employeeId']: r for r in sst['rows']}
    assert D(by_tds[demo['sita']]['tdsAmount']) == sita[1]
    assert demo['ram'] not in by_tds or D(by_tds[demo['ram']]['tdsAmount']) == ram[1]
    assert D(by_sst[demo['ram']]['tdsAmount']) == ram[0]
    # Rigo lists an SSF contributor on the SST sheet with the payment amount and no SST.
    assert D(by_sst[demo['sita']]['tdsAmount']) == 0 and D(by_sst[demo['sita']]['paymentAmount']) > 0
    total = sum((p[2] for p in parts.values()), D(0))
    assert D(tds['withheld']['sst']) + D(tds['withheld']['tds']) == total
    assert D(tds['grandTotal']['tdsAmount']) + D(sst['grandTotal']['tdsAmount']) == total
    taxable = one('SELECT sum(taxable)::text AS t FROM payslip WHERE employee_id = %s AND run_id IN (%s, %s)',
                  [demo['sita'], taxed['run'], taxed['bonus']])['t']
    assert D(by_tds[demo['sita']]['paymentAmount']) == D(taxable)


def test_e_tds_columns_codes_and_dates(taxed):
    hr = taxed['hr']
    tds = get(hr, '/reports/tax-deposit', {**MONTH, 'sheet': 'tds'}).body
    sst = get(hr, '/reports/tax-deposit', {**MONTH, 'sheet': 'sst'}).body
    # Bhadra 2083 has 31 days (17 Aug to 16 Sep 2026).
    assert {r['tDate'] for r in tds['rows'] + sst['rows']} == {'2083.05.31'}
    assert {r['dateType'] for r in tds['rows'] + sst['rows']} == {'BS'}
    assert {r['tdsType'] for r in tds['rows']} == {'20'} and {r['tdsType'] for r in sst['rows']} == {'33'}
    assert tds['codesFrom'] == 'rule'
    # PAN shows its last four digits on screen; the file has it in full and is audited.
    assert all(r['pan'].startswith('*****') for r in tds['rows'])
    csv = get(hr, '/reports/tax-deposit', {**MONTH, 'sheet': 'tds', 'format': 'csv'})
    assert csv.status == 200 and csv.text.lstrip('﻿').splitlines()[0] == ','.join(ETDS)
    assert '123456789' in csv.text
    assert one("SELECT count(*)::int AS n FROM audit_log WHERE action = 'export' AND table_name = 'payroll_tax_deposit'")['n'] == 1


def test_a_person_without_a_pan_is_kept_blank_and_named(taxed):
    demo, hr = taxed['demo'], taxed['hr']
    execute('UPDATE employee SET pan_enc = NULL WHERE id = %s', [demo['ram']])
    sst = get(hr, '/reports/tax-deposit', {**MONTH, 'sheet': 'sst'}).body
    ram = next(r for r in sst['rows'] if r['employeeId'] == demo['ram'])
    assert ram['pan'] == ''
    assert [x['employeeId'] for x in sst['warnings']] == [demo['ram']] and sst['warnings'][0]['missing'] == 'PAN'


def test_the_codes_follow_the_rule_version_in_force(taxed):
    from datetime import date
    assert etds_codes(date(2026, 9, 16)) == ({'tds': '20', 'sst': '33'}, 'rule')
    execute("DELETE FROM rule_version WHERE rule_key = 'tax.etds_codes'")
    assert etds_codes(date(2026, 9, 16)) == ({'tds': '20', 'sst': '33'}, 'default')
    assert t_date(2083, 6, 31) == '2083.06.31'


def test_the_split_reads_the_stored_lines_first():
    tax = {'annualTax': '12000', 'bands': [{'rate': '0.01', 'tax': '3600', 'waived': False}]}
    assert slip_tax_parts({'tds': '1000', 'tax': tax}, {'TDS': D('700'), 'SST': D('300')}) == (D('300'), D('700'))
    assert slip_tax_parts({'tds': '1000', 'tax': tax}, {'TDS': D('1000')}) == (sst_share('1000', tax), D('1000') - sst_share('1000', tax))


def test_the_ssf_sheet_in_the_portal_layout(taxed):
    demo, hr = taxed['demo'], taxed['hr']
    r = get(hr, '/reports/retirement-deposit', {**MONTH, 'fund': 'ssf'}).body
    assert [c['header'] for c in r['columns']] == ['SSFID', 'Employee Name', 'Basic Salary', 'Remarks', 'Amount',
                                                   'Addition Contribution Fund (GAP 28.33-33%)', 'Transfer from different Pension Fund']
    lines = one("""SELECT sum(l.amount)::text AS t FROM payslip_line l JOIN payslip p ON p.id = l.payslip_id
                   WHERE p.run_id IN (%s, %s) AND l.component_code IN ('SSF_EE', 'SSF_ER')""", [taxed['run'], taxed['bonus']])['t']
    assert D(r['grandTotal']['amount']) == D(lines) > 0
    assert [x['employeeId'] for x in r['rows']] == [demo['sita']]
    assert r['rows'][0]['ssfId'] == '10000000001' and r['rows'][0]['remarks'] == '' and r['rows'][0]['transfer'] == ''
    execute('UPDATE employee SET ssf_id = NULL WHERE id = %s', [demo['sita']])
    r = get(hr, '/reports/retirement-deposit', {**MONTH, 'fund': 'ssf'}).body
    assert r['rows'][0]['ssfId'] == '' and r['warnings'][0]['missing'] == 'SSF number'
    csv = get(hr, '/reports/retirement-deposit', {**MONTH, 'fund': 'ssf', 'format': 'csv'})
    assert csv.text.lstrip('﻿').startswith('SSFID,Employee Name,Basic Salary,Remarks,Amount,')
    assert one("SELECT count(*)::int AS n FROM audit_log WHERE action = 'export' AND table_name = 'payroll_retirement_deposit'")['n'] == 1


def test_the_cit_sheet_lists_only_contributors_with_their_saved_designation(taxed):
    demo, hr = taxed['demo'], taxed['hr']
    execute("UPDATE employee SET designation = 'Plant accountant' WHERE id = %s", [demo['sita']])
    cit = get(hr, '/reports/retirement-deposit', {**MONTH, 'fund': 'cit'}).body
    assert [c['header'] for c in cit['columns']] == ['SN', 'Designation', 'Employee Name', 'CIT Number', 'Gross Salary',
                                                     'CIT Contribution', 'Code']
    assert [x['employeeId'] for x in cit['rows']] == [demo['sita']]
    row = cit['rows'][0]
    assert row['sn'] == 1 and row['designation'] == 'Accountant' and row['citId'] == 'CIT-77'
    lines = one("""SELECT sum(l.amount)::text AS t FROM payslip_line l JOIN payslip p ON p.id = l.payslip_id
                   WHERE p.employee_id = %s AND p.run_id IN (%s, %s) AND l.component_code = 'CIT'""",
                [demo['sita'], taxed['run'], taxed['bonus']])['t']
    gross = one('SELECT sum(gross)::text AS t FROM payslip WHERE employee_id = %s AND run_id IN (%s, %s)',
                [demo['sita'], taxed['run'], taxed['bonus']])['t']
    assert D(row['cit']) == D(lines) > 0 and D(row['gross']) == D(gross)
    r = get(hr, '/reports/retirement-deposit', {**MONTH, 'fund': 'other'}).body
    assert r['rows'] == [] and r['columns'][0]['header'] == 'SN'
    assert get(hr, '/reports/retirement-deposit', {**MONTH, 'fund': 'pf'}).status == 200
    assert get(hr, '/reports/retirement-deposit', {**MONTH, 'fund': 'gold'}).status == 400
    assert get(hr, '/reports/retirement-deposit', {**MONTH, 'fund': 'ssf', 'orgUnitId': PLANT}).body['rows'] == []
    assert get(hr, '/reports/retirement-deposit', {**MONTH, 'fund': 'ssf', 'orgUnitId': ACCOUNTS}).body['rows'] != []
