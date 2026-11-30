"""The employer's SSF shown inside gross, as Rigo shows it (docs/rigo-parity/08-payroll-setup.md PS-12;
empora/payroll/ssf_presentation.py). Only the presentation changes: stored payslips, net, taxable pay, TDS and the
SSF sheet are the same either way."""
from __future__ import annotations

import json
from decimal import Decimal as D

import pytest
from django.test import Client

from .helpers import attendance_for, execute, get, line, master_data, one, post, set_policy


@pytest.fixture
def calculated(demo, login_as):
    hr = login_as(['hr']).token
    master_data(demo)
    std = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    assert post(hr, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': std, 'from': '2026-01-01',
                                     'baseAmounts': {'BASIC': '40000.00'}}).status == 201
    attendance_for(demo['sita'], '2026-08-17', '2026-09-16')
    period = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 5}).body['period']['id']
    run = post(hr, '/runs', {'periodId': period, 'employeeIds': [demo['sita']]}).body['id']
    assert post(hr, f'/runs/{run}/compute').status == 200
    ps = one('SELECT id, gross, net, taxable, tds, total_deductions FROM payslip WHERE run_id = %s', [run])
    set_policy(demo['company_id'], ssfPresentation='in_gross')
    return {'hr': hr, 'run': run, 'ps': ps, 'company_id': demo['company_id']}


def _ssf_deduction(lines):
    return next(ln for ln in lines if ln['code'] == 'SSF_EE' and ln['type'] == 'deduction')


def test_in_gross_like_rigo(calculated):
    hr, ps = calculated['hr'], calculated['ps']
    stored = {r['component_code']: r['amount'] for r in
              [one('SELECT component_code, amount FROM payslip_line WHERE payslip_id = %s AND component_code = %s', [ps['id'], c])
               for c in ('SSF_EE', 'SSF_ER')]}
    ssf_csv = get(hr, f"/runs/{calculated['run']}/ssf-sheet.csv").text

    shown = get(hr, f"/payslips/{ps['id']}").body
    lines = shown['lines']
    basic = D(line(lines, 'BASIC'))
    assert basic == D('40000.00')
    earning = next(ln for ln in lines if ln['code'] == 'SSF_ER')
    assert earning['type'] == 'earning' and earning['name_en'] == 'SSF Contribution' and D(earning['amount']) == basic * D('0.20')
    ded = _ssf_deduction(lines)
    assert ded['name_en'] == 'SSF Deduction' and D(ded['amount']) == basic * D('0.31')
    assert D(ded['amount']) == D(stored['SSF_EE']) + D(stored['SSF_ER'])
    assert not any(ln['type'] == 'employer_contribution' and ln['code'] == 'SSF_ER' for ln in lines)
    assert D(shown['payslip']['gross']) == ps['gross'] + basic * D('0.20')
    assert D(shown['payslip']['total_deductions']) == ps['total_deductions'] + basic * D('0.20')
    assert D(shown['payslip']['net']) == ps['net'] and D(shown['payslip']['taxable']) == ps['taxable']
    assert D(shown['payslip']['tds']) == ps['tds']

    sheet = get(hr, f"/runs/{calculated['run']}/salary-sheet").body
    row = sheet['rows'][0]
    assert D(row['gross']) == D(shown['payslip']['gross']) and D(row['net']) == ps['net']
    assert D(row['earnings']['SSF_ER']) == basic * D('0.20') and D(row['deductions']['SSF_EE']) == basic * D('0.31')
    assert 'SSF_ER' not in row['employer'] and 'SSF_ER' not in [c['code'] for c in sheet['columns']['employer']]
    assert D(sheet['totals']['gross']) == D(row['gross'])
    html = get(hr, f"/payslips/{ps['id']}/html").text
    assert 'SSF Contribution' in html and 'SSF Deduction' in html

    # The stored payslip and the SSF sheet are untouched.
    assert one('SELECT gross FROM payslip WHERE id = %s', [ps['id']])['gross'] == ps['gross']
    assert get(hr, f"/runs/{calculated['run']}/ssf-sheet.csv").text == ssf_csv


def test_outside_gross_when_chosen(calculated):
    hr, ps = calculated['hr'], calculated['ps']
    in_gross = get(hr, f"/payslips/{ps['id']}").body
    ssf_csv = get(hr, f"/runs/{calculated['run']}/ssf-sheet.csv").text
    set_policy(calculated['company_id'], ssfPresentation='employer_outside')
    shown = get(hr, f"/payslips/{ps['id']}").body
    assert D(shown['payslip']['gross']) == ps['gross']
    assert any(ln['type'] == 'employer_contribution' and ln['code'] == 'SSF_ER' for ln in shown['lines'])
    assert D(_ssf_deduction(shown['lines'])['amount']) == D('40000.00') * D('0.11')
    for k in ('net', 'taxable', 'tds'):
        assert D(shown['payslip'][k]) == D(in_gross['payslip'][k])
    sheet = get(hr, f"/runs/{calculated['run']}/salary-sheet").body
    assert 'SSF_ER' in sheet['rows'][0]['employer'] and D(sheet['rows'][0]['gross']) == ps['gross']
    assert get(hr, f"/runs/{calculated['run']}/ssf-sheet.csv").text == ssf_csv


def test_the_setting_takes_only_the_two_choices(calculated, login_as):
    admin = login_as(['admin', 'hr']).token
    put = lambda body: Client().put('/api/v1/settings/payroll.policy', json.dumps(body), content_type='application/json',  # noqa: E731
                                    HTTP_AUTHORIZATION=f'Bearer {admin}')
    assert put({'ssfPresentation': 'sometimes'}).status_code == 400
    assert put({'ssfPresentation': 'employer_outside'}).status_code == 200
    v = one("SELECT value FROM company_setting WHERE company_id = %s AND key = 'payroll.policy'", [calculated['company_id']])['value']
    assert v['ssfPresentation'] == 'employer_outside'


def test_reports_and_lists_follow_the_payslip(calculated, demo):
    from empora.dashboard.services import _last_run
    from empora.payroll.compliance import annual_summaries, last_payslip
    from empora.payroll.ssf_presentation import IN_GROSS
    hr, ps, cid = calculated['hr'], calculated['ps'], calculated['company_id']
    shown = D(get(hr, f"/payslips/{ps['id']}").body['payslip']['gross'])
    er = shown - ps['gross']
    assert er == D('8000.00')
    run = next(r for r in get(hr, '/runs').body['runs'] if r['id'] == calculated['run'])
    assert D(run['totals']['gross']) == shown and D(run['totals']['net']) == ps['net']
    listed = get(hr, '/payslips', {'employeeId': demo['sita']}).body['payslips'][0]
    assert D(listed['gross']) == shown and D(listed['total_deductions']) == ps['total_deductions'] + er
    assert D(_last_run(cid)['gross']) == shown
    # The stored run totals (what the approval signs) are untouched.
    stored = one('SELECT totals FROM payroll_run WHERE id = %s', [calculated['run']])['totals']
    assert D(stored['gross']) == ps['gross']
    # Locked: the annual statement's month and the salary certificate show the same gross, with SSF Contribution as
    # an income head.
    execute("UPDATE payroll_run SET status = 'locked', locked_at = now() WHERE id = %s", [calculated['run']])
    s = annual_summaries(cid, 2083, [demo['sita']])[0]
    assert D(s['months'][0]['gross']) == shown and D(s['totals']['gross']) == shown
    assert any(h['name'] == 'SSF Contribution' and D(h['amount']) == er for h in s['incomeHeads'])
    assert D(last_payslip(demo['sita'], how=IN_GROSS)['gross']) == shown
