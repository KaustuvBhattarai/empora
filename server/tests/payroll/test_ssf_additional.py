"""Additional SSF and SSF requests (docs/rigo-parity/07-payroll-processing.md PP-3; empora/payroll/ssf_additional.py)."""
from __future__ import annotations

import json
from decimal import Decimal as D

import pytest
from django.test import Client

from empora.payroll import ssf_additional

from .helpers import attendance_for, execute, get, line, master_data, one, post

# Bhadra 2083 (17 Aug to 16 Sep 2026) and Ashwin 2083 (17 Sep to 17 Oct 2026).
BHADRA, ASHWIN = ('2026-08-17', '2026-09-16'), ('2026-09-17', '2026-10-17')


def call(method, token, path, body=None):
    c = Client()
    kw = {'HTTP_AUTHORIZATION': f'Bearer {token}'}
    if method == 'get':
        return c.get(path, body or {}, **kw)
    return getattr(c, method)(path, json.dumps(body or {}), content_type='application/json', **kw)


@pytest.fixture
def setup(demo, login_as):
    hr = login_as(['hr']).token
    master_data(demo)
    std = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    assert post(hr, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': std, 'from': '2026-01-01',
                                     'baseAmounts': {'BASIC': '40000.00'}}).status == 201
    for span in (BHADRA, ASHWIN):
        attendance_for(demo['sita'], *span)
    return {'hr': hr, 'demo': demo}


def _run(hr, sita, y, m):
    period = post(hr, '/periods', {'bsYear': y, 'bsMonth': m}).body['period']['id']
    run = post(hr, '/runs', {'periodId': period, 'employeeIds': [sita]})
    assert run.status == 201, run
    assert post(hr, f"/runs/{run.body['id']}/compute").status == 200
    ps = one('SELECT id FROM payslip WHERE run_id = %s', [run.body['id']])['id']
    return run.body['id'], get(hr, f'/payslips/{ps}').body


def test_additional_ssf_from_a_month_on(setup):
    hr, demo = setup['hr'], setup['demo']
    # HR sets NPR 2,000 a month from Ashwin 2083.
    r = call('post', hr, '/api/v1/payroll/ssf-additional', {'employeeId': demo['sita'], 'amount': '2000.00',
                                                            'fromBsYear': 2083, 'fromBsMonth': 6})
    assert r.status_code == 201, r.content
    assert ssf_additional.amount_for(demo['company_id'], demo['sita'], 2083, 5) is None
    assert ssf_additional.amount_for(demo['company_id'], demo['sita'], 2083, 6) == D('2000.00')
    # Shrawan 2083 to Asar 2084: Ashwin to Asar is 10 months.
    assert ssf_additional.fy_total(demo['company_id'], demo['sita'], 2083) == D('20000.00')

    # Bhadra's run is unchanged: no additional line.
    bhadra_run, bhadra = _run(hr, demo['sita'], 2083, 5)
    assert line(bhadra['lines'], 'SSF_ADD') is None
    assert D(line(bhadra['lines'], 'SSF_EE')) == D('4400.00')
    execute("UPDATE payroll_run SET status = 'locked', locked_at = now() WHERE id = %s", [bhadra_run])

    # Ashwin's run deducts 11% of Basic plus the additional amount, on its own line, and the year's retirement deduction
    # counts it.
    run_id, ashwin = _run(hr, demo['sita'], 2083, 6)
    assert D(line(ashwin['lines'], 'SSF_EE')) == D('4400.00')
    add = next(ln for ln in ashwin['lines'] if ln['code'] == 'SSF_ADD')
    assert add['type'] == 'deduction' and D(add['amount']) == D('2000.00') and add['name_en'] == 'Additional SSF'
    snap = one('SELECT inputs_snapshot FROM payslip WHERE run_id = %s', [run_id])['inputs_snapshot']
    assert D(snap['input']['declaration']['otherRetirementAnnual']) == D('20000.00')

    # The SSF sheet has it in its own column; the salary sheet has its column.
    rows = [ln.split(',') for ln in get(hr, f'/runs/{run_id}/ssf-sheet.csv').text.strip().split('\r\n')]
    col = rows[0].index('additional_ssf')
    assert D(rows[1][col]) == D('2000.00') and rows[0][-1] == 'employer_ssf_id'
    sheet = get(hr, f'/runs/{run_id}/salary-sheet').body
    assert D(sheet['rows'][0]['deductions']['SSF_ADD']) == D('2000.00')

    listed = call('get', hr, '/api/v1/payroll/ssf-additional', {'has': 'yes'}).json()['rows']
    assert [x['empCode'] for x in listed] == ['E001'] and listed[0]['additional'] == '2000.00'


def test_a_change_from_a_later_month_ends_the_earlier_amount(setup):
    cid, sita = setup['demo']['company_id'], setup['demo']['sita']
    from django.db import transaction
    with transaction.atomic():
        ssf_additional.set_amount(cid, sita, D('1000'), 2083, 4, actor_id=None)
        ssf_additional.set_amount(cid, sita, D('3000'), 2083, 9, actor_id=None)
    assert ssf_additional.amount_for(cid, sita, 2083, 8) == D('1000')
    assert ssf_additional.amount_for(cid, sita, 2083, 9) == D('3000')
    # 5 months of 1,000 (Shrawan to Mangsir) and 7 of 3,000 (Poush to Asar).
    assert ssf_additional.fy_total(cid, sita, 2083) == D('26000')
    with transaction.atomic():
        ssf_additional.set_amount(cid, sita, D('0'), 2083, 11, actor_id=None)
    assert ssf_additional.amount_for(cid, sita, 2083, 11) is None
    assert ssf_additional.fy_total(cid, sita, 2083) == D('11000')


def test_an_employee_requests_it_and_hr_approves(setup, login_as):
    demo = setup['demo']
    me = login_as(['employee'], demo['sita']).token
    y, m = ssf_additional.current_month()
    asked = call('post', me, '/api/v1/me/ssf-requests', {'amount': '1500.00', 'fromBsYear': y, 'fromBsMonth': m, 'note': 'voluntary'})
    assert asked.status_code == 201, asked.content
    rid = asked.json()['id']
    mine = call('get', me, '/api/v1/me/ssf-requests').json()
    assert mine['requests'][0]['status'] == 'pending' and mine['current']['amount'] == '0.00'

    # The request waits in HR's approvals inbox (request type ssf_additional); HR approves it there.
    inst = one("SELECT id FROM workflow_instance WHERE object_type = 'ssf_additional' AND object_id = %s", [rid])
    approver = login_as(['hr'])
    from empora.core.auth import resolve_session
    from empora.workflow.service import act
    act(instance_id=str(inst['id']), user=resolve_session(approver.token), decision='approve', reason=None)
    assert ssf_additional.amount_for(demo['company_id'], demo['sita'], y, m) == D('1500.00')
    assert call('get', me, '/api/v1/me/ssf-requests').json()['current']['amount'] == '1500.00'

    # A month already past cannot be asked for.
    py, pm = (y - 1, 12) if m == 1 else (y, m - 1)
    assert call('post', me, '/api/v1/me/ssf-requests', {'amount': '100', 'fromBsYear': py, 'fromBsMonth': pm}).status_code == 400


def test_download_import_and_the_tax_estimate(setup):
    from empora.payroll.tax_savings import estimate_input, estimate_tax
    hr, demo = setup['hr'], setup['demo']
    cid, sita = demo['company_id'], demo['sita']
    y, m = ssf_additional.current_month()
    fy = y if m >= 4 else y - 1
    execute("UPDATE employee SET regime = 'pf' WHERE id = %s", [demo['ram']])
    before = estimate_tax(cid, sita, fy, None)
    imp = '/api/v1/payroll/ssf-additional/import'

    def download():
        r = call('get', hr, '/api/v1/payroll/ssf-additional.csv')
        assert r.status_code == 200 and 'additional-ssf.csv' in r['Content-Disposition']
        return r.content.decode('utf-8-sig')
    text = download()
    header = text.splitlines()[0].split(',')
    assert header[:7] == ['emp_code', 'name', 'branch', 'basic', 'ssf_11_percent', 'additional', 'total']
    # Ram is on PF, so only Sita is listed.
    assert [ln.split(',')[0] for ln in text.splitlines()[1:]] == ['E001']

    # All rows or none: an unknown code or a PF member stops the whole file.
    bad = call('post', hr, imp, {'csv': 'emp_code,additional\nNOPE,100\nE002,100\nE001,100\n'})
    assert bad.status_code == 400, bad.content
    assert [e['row'] for e in bad.json()['details']['errors']] == [2, 3]
    assert ssf_additional.amount_for(cid, sita, y, m) is None
    ok = call('post', hr, imp, {'csv': f'emp_code,additional,from_bs_year,from_bs_month,note\nE001,"1,500",{y},{m},from the file\n'})
    assert ok.status_code == 200 and ok.json() == {'imported': 1}, ok.content
    assert ssf_additional.amount_for(cid, sita, y, m) == D('1500.00')
    # The downloaded file imports back unchanged.
    assert call('post', hr, imp, {'csv': download()}).json() == {'imported': 0}

    # The estimate counts the year's total as a retirement contribution, as a pay run does; the declaration shown is
    # as the employee made it.
    total = ssf_additional.fy_total(cid, sita, fy)
    assert total > 0
    built = estimate_input(cid, sita, fy)
    assert D(built['input']['declaration']['otherRetirementAnnual']) == total
    after = estimate_tax(cid, sita, fy, None)
    assert D(after['current']['retirementDeduction']) == D(before['current']['retirementDeduction']) + total
    assert D(after['current']['declaration']['otherRetirementAnnual']) == 0 and D(after['ssfAdditional']) == total

    # 0 stops it from the month in the file.
    assert call('post', hr, imp, {'csv': f'emp_code,additional,from_bs_year,from_bs_month\nE001,0,{y},{m}\n'}).json() == {'imported': 1}
    assert ssf_additional.amount_for(cid, sita, y, m) is None
