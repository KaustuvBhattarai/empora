"""
PR-20 (docs/rigo-parity/09-payroll-reports.md): Rigo's Pay Analytics in Insights. Monthly basic, gross, taxes,
retirement fund and other deductions, and net, for the organisation and each branch and department where the payslip
was paid; the change from the month before (latest less previous, % x 100: a fall is negative); each chart's CSV in the
chart's unit. HR and payroll admins only.
"""
import csv
import io
import json

import pytest

from tests.insights.helpers import client_for, engage_world
from tests.support.sql import execute, one


@pytest.fixture
def w(demo, login_as):
    w = engage_world(demo, login_as)
    w['exec'] = login_as(['executive'])
    return w


def _pay(demo, month: dict, people: list[str], *, gross: int, basic: int, tds: int, ssf: int, deductions: int,
         placement: dict | None = None) -> None:
    y, m = (int(x) for x in month['key'].split('-'))
    period = one("""INSERT INTO payroll_period (company_id, bs_year, bs_month, start_ad, end_ad, days)
                    VALUES (%s, %s, %s, %s, %s, 30) ON CONFLICT (company_id, bs_year, bs_month) DO UPDATE SET days = 30
                    RETURNING id""", [demo['company_id'], y, m, month['startAd'], month['endAd']])
    run = one("INSERT INTO payroll_run (company_id, period_id, run_type, status) VALUES (%s, %s, 'regular', 'locked') RETURNING id",
              [demo['company_id'], period['id']])
    for e in people:
        snap = json.dumps({'placement': placement[e]} if placement and e in placement else {})
        slip = one("""INSERT INTO payslip (run_id, employee_id, inputs_snapshot, bs_days_in_month, paid_days, gross, taxable, tds,
                                          employer_statutory, total_deductions, net)
                      VALUES (%s, %s, %s::jsonb, 30, 30, %s, %s, %s, 0, %s, %s) RETURNING id""",
                   [run['id'], e, snap, gross, gross, tds, deductions, gross - deductions])
        for code, kind, amount in (('BASIC', 'earning', basic), ('TDS', 'deduction', tds), ('SSF_EE', 'deduction', ssf)):
            execute('INSERT INTO payslip_line (payslip_id, component_code, type, name_en, amount) VALUES (%s, %s, %s, %s, %s)',
                    [slip['id'], code, kind, code, amount])


def _csv(r) -> list[dict]:
    assert r.status_code == 200, r.content
    return list(csv.DictReader(io.StringIO(r.content.decode('utf-8-sig'))))


def test_pay_analytics_split_by_component_branch_and_department(w, demo):
    hr = client_for(w['hr'])
    months = hr.get('/api/v1/insights').json()['months']
    eng = [demo['sita'], demo['ram'], *w['extra'][:3]]
    ops = w['extra'][3:]
    _pay(demo, months[-3], eng + ops, gross=40000, basic=30000, tds=1000, ssf=2000, deductions=5000)
    # Ram was paid in Operations in the later month (the placement saved with his payslip), though he sits in
    # Engineering today.
    _pay(demo, months[-2], [demo['sita'], demo['ram']], gross=50000, basic=36000, tds=1500, ssf=2400, deductions=6000,
         placement={demo['ram']: {'branchId': demo['branch_id'], 'orgUnitId': w['dept_b']}})
    pa = hr.get('/api/v1/insights').json()['payAnalytics']
    assert [m['key'] for m in pa['months']] == [months[-3]['key'], months[-2]['key']]
    org = pa['organization']['components']
    assert org['gross'] == {'values': [280000.0, 100000.0], 'change': -180000.0, 'pct': -64.29}
    assert org['basic']['values'] == [210000.0, 72000.0] and org['net']['values'] == [245000.0, 88000.0]
    assert org['taxes']['values'] == [7000.0, 3000.0] and org['rf']['values'] == [14000.0, 4800.0]
    # Other deductions: everything deducted that is neither tax nor a retirement fund.
    assert org['other']['values'] == [14000.0, 4200.0]
    assert [c['label'] for c in pa['components']] == ['Basic Salary', 'Gross Salary', 'Taxes', 'RF Deduction',
                                                      'Other Deduction', 'Net Pay']
    depts = {g['label']: g['components']['gross'] for g in pa['departments']}
    assert depts == {'Engineering': {'values': [200000.0, 50000.0], 'change': -150000.0, 'pct': -75.0},
                     'Operations': {'values': [80000.0, 50000.0], 'change': -30000.0, 'pct': -37.5}}
    assert [g['components']['gross']['values'] for g in pa['branches']] == [[280000.0, 100000.0]]

    # Each chart's CSV holds the chart's numbers in its unit.
    q = {'unit': 'thousands'}
    var = _csv(hr.get('/api/v1/insights/export/payVariance', q))
    gross = next(r for r in var if r['Component'] == 'Gross Salary')
    first, second = (f"{m['label']} (Rs thousand)" for m in pa['months'])
    assert (gross[first], gross[second], gross['Change'], gross['Change %']) == ('280', '100', '-180', '-64.29')
    by_dept = _csv(hr.get('/api/v1/insights/export/payDepartments', {'metric': 'net', 'unit': 'lakhs'}))
    lakh = [f"{m['label']} (Rs lakh)" for m in pa['months']]
    assert [(r['Department'], r[lakh[0]], r[lakh[1]]) for r in by_dept] == [('Engineering', '1.75', '0.44'), ('Operations', '0.7', '0.44')]
    comp = _csv(hr.get('/api/v1/insights/export/payComponents', {'scope': f"department:{w['dept_b']}", 'unit': 'thousands'}))
    assert [r['Component'] for r in comp] == ['Gross Salary', 'Net Pay', 'Other Deduction', 'RF Deduction', 'Taxes']
    assert (comp[0][first], comp[0][second]) == ('80', '50')
    dv = _csv(hr.get('/api/v1/insights/export/payDepartmentVariance', {'unit': 'thousands'}))
    assert [(r['Department'], r['Change'], r['Change %']) for r in dv] == [('Engineering', '-150', '-75'), ('Operations', '-30', '-37.5')]
    assert hr.get('/api/v1/insights/export/payComponents', {'scope': 'department:none'}).status_code == 400
    assert hr.get('/api/v1/insights/export/payBranches', {'metric': 'basic'}).status_code == 400


def test_pay_analytics_are_for_hr_and_payroll_only(w, demo):
    ex = client_for(w['exec'])
    assert ex.get('/api/v1/insights').json()['payAnalytics'] is None
    assert ex.get('/api/v1/insights/export/payVariance').status_code == 403
    hr = client_for(w['hr'])
    assert hr.get('/api/v1/insights').json()['payAnalytics']['months'] == []
