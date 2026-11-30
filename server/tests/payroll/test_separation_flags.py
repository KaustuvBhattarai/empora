"""
RigoHR's separation flags (EV-5), through the JSON API: "Do not process pay" leaves the leaver out of the regular run
from the separation month (pre-flight names them, a run calculated before the flag cannot be locked, clearing the flag
puts them back, the final settlement pays the month); "Without settlement" ("Record only") needs no settlement. Both
are audited, carried through maker-checker and shown in the exits list.
"""
from __future__ import annotations

import json

import pytest
from django.test import Client

from tests.web.factories import set_safeguards

from .helpers import attendance_for, get, master_data, one, post, rows

P6 = (2083, 6, '2026-09-17', '2026-10-17')   # Ashwin 2083, 31 days
LWD = '2026-10-10'
L = '/api/v1/lifecycle'


def lc(tok, method, path, body=None):
    fn = getattr(Client(), method)
    kw = {'HTTP_AUTHORIZATION': f'Bearer {tok}'}
    r = fn(L + path, json.dumps(body), content_type='application/json', **kw) if body is not None else fn(L + path, **kw)
    return r.status_code, (r.json() if 'json' in r.headers.get('Content-Type', '') else r.content.decode())


@pytest.fixture
def w(demo, login_as):
    hr = login_as(['hr'])
    hr2 = login_as(['hr'])
    master_data(demo)
    std = get(hr.token, '/structures').body['structures'][0]['versions'][0]['id']
    for emp, base in ((demo['sita'], {'BASIC': '40000.00'}), (demo['ram'], {'BASIC': '30000.00'})):
        assert post(hr.token, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01', 'baseAmounts': base}).status == 201
    attendance_for(demo['sita'], P6[2], P6[3])
    attendance_for(demo['ram'], P6[2], LWD)
    pid = post(hr.token, '/periods', {'bsYear': P6[0], 'bsMonth': P6[1]}).body['period']['id']
    return {'demo': demo, 'hr': hr.token, 'hr2': hr2.token, 'pid': pid}


def record(w, **flags) -> str:
    st, b = lc(w['hr'], 'post', '/exits', {'employeeId': w['demo']['ram'], 'kind': 'resignation', 'lastWorkingDay': LWD, **flags})
    assert st == 201 and b['id'], b
    return b['id']


def regular_run(w, run_id=None) -> dict:
    if not run_id:
        r = post(w['hr'], '/runs', {'periodId': w['pid']})
        assert r.status == 201, r
        run_id = r.body['id']
    c = post(w['hr'], f"/runs/{run_id}/compute")
    assert c.status == 200, c
    return {'id': run_id, 'payslips': c.body['payslips']}


def warning(pf, code):
    return next((x for x in pf['warnings'] if x['code'] == code), None)


def lock(w, run_id):
    assert post(w['hr'], f'/runs/{run_id}/review').status == 200
    assert post(w['hr2'], f'/runs/{run_id}/approve').status == 200
    return post(w['hr'], f'/runs/{run_id}/lock')


def test_do_not_process_pay_leaves_the_leaver_out_and_preflight_names_them(w):
    xid = record(w, doNotProcessPay=True, flagsNote='Absconded')
    run_id = post(w['hr'], '/runs', {'periodId': w['pid']}).body['id']
    pf = post(w['hr'], f"/runs/{run_id}/preflight").body
    flagged = warning(pf, 'separation_pay_not_processed')
    assert flagged and flagged['employees'] == ['E002'] and 'Do not process pay' in flagged['message']
    run = regular_run(w, run_id)
    assert run['payslips'] == 1      # Sita only
    # Shown in the list in RigoHR's words, and audited.
    st, ls = lc(w['hr'], 'get', '/exits')
    row = next(x for x in ls['exits'] if x['id'] == xid)
    assert row['do_not_process_pay'] is True and row['without_settlement'] is False and row['flags_note'] == 'Absconded'
    a = one("SELECT after FROM audit_log WHERE action = 'set_separation_flags' AND row_id = %s", [xid])
    assert a['after']['doNotProcessPay'] is True


def test_clearing_the_flag_puts_the_leaver_back_into_the_run(w):
    xid = record(w, doNotProcessPay=True)
    run = regular_run(w)
    assert run['payslips'] == 1
    st, _ = lc(w['hr'], 'patch', f'/exits/{xid}', {'doNotProcessPay': False})
    assert st == 204 or st == 200
    assert post(w['hr'], f"/runs/{run['id']}/compute").body['payslips'] == 2
    trail = rows("SELECT before, after FROM audit_log WHERE action = 'set_separation_flags' AND row_id = %s ORDER BY id", [xid])
    assert trail[-1]['before'] == {'do_not_process_pay': True} and trail[-1]['after'] == {'do_not_process_pay': False}


def test_a_run_calculated_before_the_flag_cannot_be_locked(w):
    xid = record(w)
    run = regular_run(w)
    assert run['payslips'] == 2
    st, _ = lc(w['hr'], 'patch', f'/exits/{xid}', {'doNotProcessPay': True, 'flagsNote': 'Dues pending'})
    assert st in (200, 204)
    res = lock(w, run['id'])
    assert res.status == 409 and 'Do not process pay' in res.body['error']
    assert post(w['hr'], f"/runs/{run['id']}/reopen", {'reason': 'leaver flagged'}).status == 200
    assert post(w['hr'], f"/runs/{run['id']}/compute").body['payslips'] == 1
    assert lock(w, run['id']).status == 200


def test_the_final_settlement_pays_the_month_the_regular_run_left_out(w):
    record(w, doNotProcessPay=True)
    assert lock(w, regular_run(w)['id']).status == 200
    fs = post(w['hr'], '/runs', {'periodId': w['pid'], 'runType': 'final_settlement', 'employeeIds': [w['demo']['ram']]})
    assert fs.status == 201, fs
    assert post(w['hr'], f"/runs/{fs.body['id']}/compute").status == 200
    s = next(x for x in get(w['hr'], f"/runs/{fs.body['id']}").body['payslips'])
    d = get(w['hr'], f"/payslips/{s['id']}").body
    basic = next(ln['amount'] for ln in d['lines'] if ln['code'] == 'BASIC')
    assert basic == '23225.81'       # 24 of Ashwin's 31 days: the salary is paid by the settlement


def test_without_settlement_needs_no_settlement(w):
    xid = record(w, withoutSettlement=True)
    st, d = lc(w['hr'], 'get', f'/exits/{xid}')
    assert st == 200 and d['exit']['without_settlement'] is True
    assert d['settlement']['required'] is False and d['settlement']['steps'] == []


def test_flags_travel_with_the_exit_through_maker_checker(w, demo):
    set_safeguards(demo['company_id'], maker_checker=True, separate_approver=False)
    st, b = lc(w['hr'], 'post', '/exits', {'employeeId': demo['ram'], 'kind': 'retirement', 'lastWorkingDay': LWD,
                                           'doNotProcessPay': True, 'withoutSettlement': True})
    assert st == 202 and b['pending'] is True, b
    lines = {c['label']: c['to'] for c in b['request']['summary']['changes']}
    assert lines['Pay'] == 'Do not process pay' and lines['Settlement processing'] == 'Record only (without settlement)'
    inst = one("SELECT id FROM workflow_instance WHERE object_id = %s", [b['requestId']])['id']
    ok = Client().post(f'/api/v1/workflow/{inst}/approve', '{}', content_type='application/json', HTTP_AUTHORIZATION=f"Bearer {w['hr2']}")
    assert ok.status_code == 200, ok.content
    x = one('SELECT do_not_process_pay, without_settlement FROM employee_exit WHERE employee_id = %s', [demo['ram']])
    assert x == {'do_not_process_pay': True, 'without_settlement': True}
