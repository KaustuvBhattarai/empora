"""
Salary advance rule and employee advance request (docs/rigo-parity/08-payroll-setup.md PS-19), as Rigo's Salary Advance
Rule and Advance Requests: a request is refused above the status's maximum or with more instalments than the rule
allows; an approved request is a loan of the rule's advance head with its schedule; with 0 % advances are not available.
"""
from __future__ import annotations

import json

from django.test import Client

from empora.db.models import WorkerCategory
from empora.payroll.loans import seed_loan_schemes

from .helpers import execute, get, one, put
from .test_payroll_exceptions import w  # noqa: F401 (fixture)

ME = '/api/v1/me/advance-requests'


def me_get(tok):
    r = Client().get(ME, HTTP_AUTHORIZATION=f'Bearer {tok}')
    return r.status_code, r.json()


def me_post(tok, body, path=ME):
    r = Client().post(path, json.dumps(body), content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {tok}')
    return r.status_code, r.json()


def rule_body(scheme, cat, pct, **over):
    return {'schemeId': scheme, 'maxInstallments': 6, 'maxStartDeferral': 2, 'baseCodes': ['BASIC', 'ALLOWANCE'], 'serviceFrom': 'join',
            'requestsEnabled': True, 'categories': [{'categoryId': cat, 'minServiceMonths': 0, 'maxPercent': pct}], **over}


def test_an_advance_request_within_the_rule_becomes_a_loan_once_approved(w, login_as):
    demo = w['demo']
    sita, cid = demo['sita'], demo['company_id']
    seed_loan_schemes(cid)
    cat = str(WorkerCategory.objects.create(company_id=cid, code='PERM', name_en='Permanent').pk)
    execute('UPDATE employee_assignment SET worker_category_id = %s WHERE employee_id = %s', [cat, sita])
    me = login_as(['employee'], employee_id=sita).token

    # Rigo's form before HR sets a percentage: the Salary Advance Deduction head, 6 months, start put off by up to 2.
    r = get(w['hr'], '/advance-rule').body
    scheme = next(s['id'] for s in r['schemes'] if s['code'] == 'SALA')
    assert (r['rule']['schemeId'], r['rule']['maxInstallments'], r['rule']['maxStartDeferral'], r['rule']['serviceFrom']) == (
        scheme, 6, 2, 'join')
    status, body = me_get(me)
    assert status == 200 and body['eligibility']['available'] is False
    assert body['eligibility']['reason'] == 'Salary advances are not available for your status.'

    assert put(w['hr'], '/advance-rule', rule_body(scheme, cat, '50.00')).status == 200
    e = me_get(me)[1]['eligibility']
    assert (e['available'], e['eligibleSalary'], e['maxAmount'], e['maxInstallments'], len(e['startMonths'])) == (
        True, '60000.00', '30000.00', 6, 3)
    start = e['startMonths'][1]
    req = {'installments': 4, 'startBsYear': start['bsYear'], 'startBsMonth': start['bsMonth'], 'reason': 'medical bills'}
    assert me_post(me, {**req, 'amount': '30000.01'})[0] == 400                       # above the status's maximum
    assert me_post(me, {**req, 'amount': '20000.00', 'installments': 7})[0] == 400    # more instalments than the rule
    status, made = me_post(me, {**req, 'amount': '20000.00'})
    assert status == 201, made
    inst = one("SELECT id FROM workflow_instance WHERE object_type = 'advance_request' AND object_id = %s", [made['id']])['id']
    ok = Client().post(f'/api/v1/workflow/{inst}/approve', '{}', content_type='application/json',
                       HTTP_AUTHORIZATION=f"Bearer {w['hr']}")
    assert ok.status_code == 200, ok.content
    row = one('SELECT status, loan_id::text AS loan FROM advance_request WHERE id = %s', [made['id']])
    assert row['status'] == 'approved'
    s = get(w['hr'], f"/loans/{row['loan']}/schedule").body
    assert (s['loan']['emi'], s['loan']['installments'], s['loan']['start_bs_month']) == ('5000.00', 4, start['bsMonth'])
    assert len(s['schedule']) == 4
    assert me_get(me)[1]['requests'][0]['status'] == 'approved'

    # A request withdrawn while it waits; then 0 %: advances are not available.
    status, again = me_post(me, {**req, 'amount': '1000.00'})
    assert me_post(me, {}, f"{ME}/{again['id']}/cancel")[0] == 200
    assert one('SELECT status FROM advance_request WHERE id = %s', [again['id']])['status'] == 'cancelled'
    assert put(w['hr'], '/advance-rule', rule_body(scheme, cat, '0')).status == 200
    e = me_get(me)[1]['eligibility']
    assert e['available'] is False and e['reason'] == 'Salary advances are not available for your status.'
    assert me_post(me, {**req, 'amount': '1000.00'})[0] == 409
