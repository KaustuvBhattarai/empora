"""
The payroll voucher setting and the salary journal (docs/rigo-parity/08-payroll-setup.md PS-11,
09-payroll-reports.md PR-5), as Rigo's Voucher Setting and Salary Journal at Hulas: Rigo's accounts and associations,
a balanced journal of the locked run (debits equal credits), each loan head and SST on their own accounts, branch
lines from the placement kept with the payslip, employee ledger codes, and the download refused while a head with an
amount has no account.
"""
from __future__ import annotations

import pytest

from engines.payroll.numeric import D

from .helpers import attendance_for, delete, execute, get, one, patch, post, put
from .test_payroll_exceptions import P5, computed, period, regular, w  # noqa: F401  (w is the fixture)

Q5 = {'bsYear': P5[0], 'bsMonth': P5[1]}


@pytest.fixture(autouse=True)
def rigo_setting(w):
    # Hulas's setting is company-specific: no company is given it (0111 writes none, a new company starts without
    # accounts). HR loads it, as the lead does for HKU.
    assert get(w['hr'], '/gl-accounts').body['accounts'] == []
    r = post(w['hr'], '/gl-accounts/rigo')
    assert r.status == 200 and r.body['accounts'] == 8, r


def advance(w, code='SALA', principal='8000.00', installments=4):
    s = next(x for x in get(w['hr'], '/loan-schemes').body['schemes'] if x['code'] == code)
    r = post(w['hr2'], '/loans', {'employeeId': w['demo']['ram'], 'schemeId': s['id'], 'principal': principal,
                                  'installments': installments, 'startBsYear': P5[0], 'startBsMonth': P5[1]})
    assert r.status == 201, r
    return r.body['id']


def journal(w, **q) -> dict:
    r = get(w['hr'], '/reports/journal', {**Q5, **q})
    assert r.status == 200, r
    return r.body


def lines_of(j, account_code) -> list[dict]:
    return [x for x in j['lines'] if x['accountCode'] == account_code]


def test_rigo_voucher_setting_is_there(w):
    accounts = {a['code']: (a['name'], a['kindLabel'], a['detailLabel']) for a in get(w['hr'], '/gl-accounts').body['accounts']}
    assert accounts == {
        'IEX131010': ('Gross Salary', 'Pay (debit)', 'SUM Branch'), 'CAS121014': ('Vehicle Scheme', 'Deduction (credit)', 'Employee-wise'),
        'CAS121010': ('Salary Advance', 'Deduction (credit)', 'Employee-wise'), 'CLI141112': ('CIT', 'Deduction (credit)', 'Employee-wise'),
        'CLI141113': ('SSF Deduction', 'Deduction (credit)', 'Employee-wise'), 'LA2061104': ('SST', 'Deduction (credit)', 'Employee-wise'),
        'CLI141313': ('TDS', 'Deduction (credit)', 'Employee-wise'), 'CLI141111': ('Net Salary', 'Net Pay (balance)', 'Employee-wise')}
    heads = {h['head']: h['accountCode'] for h in get(w['hr'], '/gl-mappings').body['heads']}
    assert (heads['BASIC'], heads['SSF_ER'], heads['SSF_EE'], heads['SSF_ER_PAYABLE'], heads['SALA'], heads['OYVS'], heads['SST'],
            heads['TDS'], heads['NET_PAY']) == ('IEX131010', 'IEX131010', 'CLI141113', 'CLI141113', 'CAS121010', 'CAS121014',
                                                'LA2061104', 'CLI141313', 'CLI141111')
    # Heads Rigo leaves without an account stay so.
    assert heads['ADVAN'] is None
    # Applying Rigo's setting again adds nothing and changes nothing.
    assert post(w['hr'], '/gl-accounts/rigo').body == {'accounts': 0, 'mappings': 0}


def test_the_journal_balances_with_each_head_on_its_account(w):
    ram, sita = w['demo']['ram'], w['demo']['sita']
    advance(w)
    run = regular(w, P5)
    j = journal(w)
    assert j['unmapped'] == [] and j['employees'] == 2 and j['period']['label'] == 'Bhadra 2083'
    assert j['totals']['difference'] == '0.00' and j['totals']['debits'] == j['totals']['credits']
    assert sum((D(x['amount']) for x in j['lines']), D(0)) == 0
    # Gross Salary is one line for the branch (SUM Branch): every earning and the employer's contributions.
    gross = lines_of(j, 'IEX131010')
    assert [(x['groupedBy'], x['groupCode'], x['name'], x['description']) for x in gross] == [('Branch', 'HQ', 'Head Office', 'Bhadra 2083')]
    slips = get(w['hr'], f'/runs/{run}').body['payslips']
    earned = sum((D(x['amount']) for s in slips for x in get(w['hr'], f"/payslips/{s['id']}").body['lines']
                  if x['type'] in ('earning', 'employer_contribution')), D(0))
    assert D(gross[0]['amount']) == earned
    # The advance on Salary Advance for Ram alone; the SSF Deduction line is the employee's 11% and the employer's 20%.
    assert [(x['name'], x['amount']) for x in lines_of(j, 'CAS121010')] == [('Ram Thapa', '-2000.00')]
    ssf = {x['employeeId']: x['amount'] for x in lines_of(j, 'CLI141113')}
    assert ssf[sita] == '-12400.00'          # 31% of the 40,000 basic
    # Net Salary is credited per employee, grouped as Rigo's "Employee Net Pay", with the bank account on screen as ****.
    net = {x['employeeId']: x for x in lines_of(j, 'CLI141111')}
    assert net[ram]['groupedBy'] == 'Employee Net Pay' and net[ram]['groupCode'] == '****0012'
    # Rigo's order: deductions, then net pay, then expense.
    blocks = [x['accountCode'] for x in j['lines']]
    assert blocks.index('CLI141111') > blocks.index('CLI141113') and blocks[-1] == 'IEX131010'
    # The voucher of the run is the same journal.
    assert get(w['hr'], f'/runs/{run}/voucher').body['lines'] == j['lines']


def test_sst_and_tds_go_to_their_own_accounts(w):
    sita = w['demo']['sita']
    # Out of SSF, Sita pays the 1% social security tax inside her TDS.
    execute("UPDATE employee SET regime = 'none' WHERE id = %s", [sita])
    execute("""UPDATE salary_assignment SET base_amounts = '{"BASIC": "100000.00", "ALLOWANCE": "50000.00"}'
               WHERE employee_id = %s""", [sita])
    regular(w, P5)
    j = journal(w)
    assert j['totals']['difference'] == '0.00'
    # Her tax lines: TDS alone, or TDS and SST where the company shows SST as its own deduction.
    tds = D(one("""SELECT sum(l.amount) AS amount FROM payslip_line l JOIN payslip p ON p.id = l.payslip_id
                   WHERE p.employee_id = %s AND l.component_code IN ('TDS', 'SST')""", [sita])['amount'])
    sst = [D(x['amount']) for x in lines_of(j, 'LA2061104') if x['employeeId'] == sita]
    rest = [D(x['amount']) for x in lines_of(j, 'CLI141313') if x['employeeId'] == sita]
    assert tds > 0 and len(sst) == 1 and len(rest) == 1
    assert sst[0] < 0 and rest[0] < 0 and -(sst[0] + rest[0]) == tds and -sst[0] < -rest[0]


def test_an_unmapped_head_is_named_and_the_download_refused(w):
    advance(w)
    run = regular(w, P5)
    assert put(w['hr'], '/gl-mappings', {'mappings': [{'head': 'SALA', 'accountId': None}]}).body == {'changed': 1}
    j = journal(w)
    assert j['unmapped'] == [{'head': 'SALA', 'name': 'Salary Advance Deduction', 'amount': '2000.00'}]
    assert j['totals']['difference'] == '2000.00'
    r = get(w['hr'], '/reports/journal', {**Q5, 'format': 'csv'})
    assert r.status == 409 and 'Salary Advance Deduction (SALA)' in r.body['error']
    assert get(w['hr'], f'/runs/{run}/voucher', {'format': 'csv'}).status == 409
    # A head that is not a pay head is refused; mapping it back makes the file.
    assert put(w['hr'], '/gl-mappings', {'mappings': [{'head': 'NOPE', 'accountId': None}]}).status == 400
    acc = next(a['id'] for a in get(w['hr'], '/gl-accounts').body['accounts'] if a['code'] == 'CAS121010')
    assert put(w['hr'], '/gl-mappings', {'mappings': [{'head': 'SALA', 'accountId': acc}]}).body == {'changed': 1}
    f = get(w['hr'], '/reports/journal', {**Q5, 'format': 'csv'})
    assert f.status == 200 and 'salary-journal-2083-05.csv' in f.headers['Content-Disposition']
    rows = f.text.lstrip('﻿').splitlines()
    assert rows[0] == 'Grouped by,Group code,Account name,Account code,Name,Employee ledger code,Amount,Description'
    # HR's file carries the full bank account of each net-pay line, audited.
    assert sorted(r_.split(',')[1] for r_ in rows if r_.startswith('Employee Net Pay,')) == ['00123456000112', '00123456000212']
    assert one("SELECT count(*) AS n FROM audit_log WHERE table_name = 'payroll_voucher' AND action = 'read_sensitive'")['n'] == 1


def test_employee_ledger_codes_and_the_kept_placement(w, login_as):
    ram = w['demo']['ram']
    advance(w)
    regular(w, P5)
    accounts = {a['code']: a['id'] for a in get(w['hr'], '/gl-accounts').body['accounts']}
    assert put(w['hr'], '/employee-ledger-codes', {'employeeId': ram, 'code': 'SL-RAM'}).body == {'changed': True}
    assert put(w['hr'], '/employee-ledger-codes', {'employeeId': ram, 'accountId': accounts['CLI141111'], 'code': 'NS-RAM'}).status == 200
    j = journal(w)
    mine = {x['accountCode']: x['employeeLedgerCode'] for x in j['lines'] if x.get('employeeId') == ram}
    assert mine['CAS121010'] == 'SL-RAM' and mine['CLI141111'] == 'NS-RAM'
    listed = {x['empCode']: x for x in get(w['hr'], '/employee-ledger-codes', {'withCode': 'with'}).body['employees']}
    assert list(listed) == ['E002'] and listed['E002']['code'] == 'SL-RAM'
    imp = post(w['hr'], '/employee-ledger-codes/import', {'csv': 'Employee code,Ledger code\nE001,SL-SITA\n'})
    assert imp.body == {'imported': 1, 'changed': 1}
    assert post(w['hr'], '/employee-ledger-codes/import', {'csv': 'Employee code,Ledger code\nE404,X\n'}).status == 400
    # Moved to another branch after the run was locked: the journal keeps the branch the pay was made under.
    ktm = one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'KTM', 'Kathmandu') RETURNING id", [w['demo']['company_id']])['id']
    execute('UPDATE employee_assignment SET branch_id = %s WHERE employee_id = %s', [ktm, ram])
    assert [x['groupCode'] for x in lines_of(journal(w), 'IEX131010')] == ['HQ']
    # The level of an account is a setting: one line for the company.
    patch(w['hr'], f"/gl-accounts/{accounts['IEX131010']}", {'detail': 'sum_company'})
    assert [(x['groupedBy'], x['groupCode']) for x in lines_of(journal(w), 'IEX131010')] == [('Company', 'DEMO')]
    # Rigo's employee population: Active first; nobody has retired.
    assert journal(w, population='retired')['lines'] == []
    # Payroll roles only.
    assert get(login_as(['employee'], ram).token, '/reports/journal', Q5).status == 403


def test_accounts_are_added_changed_and_removed(w):
    r = post(w['hr'], '/gl-accounts', {'code': 'IEX131020', 'name': 'Overtime', 'kind': 'pay', 'detail': 'sum_department'})
    assert r.status == 201, r
    assert post(w['hr'], '/gl-accounts', {'code': 'iex131020', 'name': 'x', 'kind': 'pay', 'detail': 'employee'}).status == 409
    assert patch(w['hr'], f"/gl-accounts/{r.body['id']}", {'name': 'Overtime Expense'}).body['name'] == 'Overtime Expense'
    gross = next(a['id'] for a in get(w['hr'], '/gl-accounts').body['accounts'] if a['code'] == 'IEX131010')
    used = get(w['hr'], '/gl-accounts').body['accounts']
    assert next(a for a in used if a['code'] == 'IEX131010')['heads'] > 0
    refused = delete(w['hr'], f'/gl-accounts/{gross}')
    assert refused.status == 409 and 'BASIC' in refused.body['details']['heads']
    assert delete(w['hr'], f"/gl-accounts/{r.body['id']}").status == 200
    # A run that is calculated but not locked makes no voucher; no locked run for the month: nothing to download.
    for emp in (w['demo']['sita'], w['demo']['ram']):
        attendance_for(emp, P5[2], P5[3])
    run = computed(w, {'periodId': period(w, P5)})
    assert get(w['hr'], f'/runs/{run}/voucher').status == 409
    assert get(w['hr'], '/reports/journal', {**Q5, 'format': 'csv'}).status == 409
