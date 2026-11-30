"""
Reset income on transfer (docs/rigo-parity/08-payroll-setup.md PS-26), as Rigo's Reset Income Rule: a branch transfer
sends a request that stops the rule's heads from the transfer month, and nothing changes until another HR user
approves it.
"""
from __future__ import annotations

import json

from django.test import Client

from empora.core.clock import npt_today

from .helpers import execute, get, one, put
from .test_payroll_exceptions import w  # noqa: F401 (fixture)


def branch(cid, code):
    return str(one('INSERT INTO branch (company_id, code, name_en) VALUES (%s, %s, %s) RETURNING id', [cid, code, code])['id'])


def disabled(emp):
    return one('SELECT disabled_codes FROM salary_assignment WHERE employee_id = %s AND upper_inf(valid)', [emp])['disabled_codes']


def test_a_branch_transfer_sends_a_request_that_stops_the_heads_once_approved(w):
    demo = w['demo']
    sita, ram, cid = demo['sita'], demo['ram'], demo['company_id']
    ktm, pkr = branch(cid, 'KTM'), branch(cid, 'PKR')
    execute('UPDATE employee_assignment SET branch_id = %s WHERE employee_id = ANY(%s::uuid[])', [ktm, [sita, ram]])
    r = get(w['hr'], '/reset-rules').body
    assert r['rules'] == [{'event': 'branch_transfer', 'label': 'Branch Transfer', 'codes': []}]
    assert 'BASIC' not in {h['code'] for h in r['heads']}
    assert put(w['hr'], '/reset-rules', {'rules': [{'event': 'branch_transfer', 'codes': ['BASIC']}]}).status == 400
    assert put(w['hr'], '/reset-rules', {'rules': [{'event': 'branch_transfer', 'codes': ['ALLOWANCE', 'DA']}]}).status == 200

    tr = Client().post(f'/api/v1/people/{sita}/career', json.dumps({'kind': 'transfer', 'effectiveDate': npt_today().isoformat(),
                                                                    'details': {'branchId': pkr}}),
                       content_type='application/json', HTTP_AUTHORIZATION=f"Bearer {w['hr']}")
    assert tr.status_code == 201, tr.content
    req = one("SELECT id, summary, status FROM profile_change_request WHERE employee_id = %s AND section = 'salary'", [sita])
    # Sita is paid Allowance, not DA: one request stopping Allowance from the transfer month, and nothing changed yet.
    heads = [(c['field'], c['to']) for c in req['summary']['changes'] if c['field'] not in ('from', 'note')]
    assert (req['status'], heads) == ('pending', [('ALLOWANCE', 'Disabled')])
    assert disabled(sita) == []
    inst = one("SELECT id FROM workflow_instance WHERE object_type = 'profile_change' AND object_id = %s", [req['id']])['id']
    ok = Client().post(f'/api/v1/workflow/{inst}/approve', '{}', content_type='application/json',
                       HTTP_AUTHORIZATION=f"Bearer {w['hr2']}")
    assert ok.status_code == 200, ok.content
    assert disabled(sita) == ['ALLOWANCE']
    # Moving within the same branch, or a head the person is not paid: no request.
    tr = Client().post(f'/api/v1/people/{ram}/career', json.dumps({'kind': 'transfer', 'effectiveDate': npt_today().isoformat(),
                                                                   'details': {'branchId': ktm}}),
                       content_type='application/json', HTTP_AUTHORIZATION=f"Bearer {w['hr']}")
    assert tr.status_code == 201, tr.content
    assert one("SELECT count(*)::int AS n FROM profile_change_request WHERE employee_id = %s AND section = 'salary'", [ram])['n'] == 0
