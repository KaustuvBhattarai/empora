"""Insurance policies (PP-19), as Rigo's Employee Insurance and Insurance Record Request: two active life policies add
up into the year's life premium, capped by the rule; company-paid premiums and housing (no housing rule) are not
deducted; No renew lists last year's policies without a renewal; an employee's renewal request shows in the request
list and approving it adds the new year's policy; HR renews once; CSV out and in. Nothing is e-mailed."""
from __future__ import annotations

import csv
import io
import json

from django.core import mail
from django.test import Client, override_settings

from empora.db.models import InsurancePolicy, Payslip

from .helpers import Res, attendance_for
from .test_payroll_exceptions import P5, computed, period, w  # noqa: F401  (w is the fixture)


def call(method, tok, path, body=None, **q) -> Res:
    c = Client()
    auth = {'HTTP_AUTHORIZATION': f'Bearer {tok}'}
    if method == 'get':
        return Res(c.get('/api/v1' + path, q, **auth))
    return Res(getattr(c, method)('/api/v1' + path, json.dumps(body or {}), content_type='application/json', **auth))


def policy(emp, fy=2083, kind='life', premium=25000, **kw) -> dict:
    return {'employeeId': emp, 'fiscalYearStart': fy, 'kind': kind, 'insurer': 'Nepal Life', 'policyNo': f'P-{premium}',
            'startDate': '2026-07-17', 'endDate': '2027-07-16', 'annualPremium': premium, **kw}


def tax_of(run, emp) -> tuple[dict, dict]:
    snap = Payslip.objects.get(run_id=run, employee_id=emp).inputs_snapshot
    return snap['input']['declaration'], snap['result']['tax']


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
def test_register_requests_and_tax(w, login_as):
    hr = w['hr']
    ram, sita = w['demo']['ram'], w['demo']['sita']
    base = '/payroll/insurance-policies'
    for body in (policy(sita, premium=25000), policy(sita, premium=30000),
                 policy(sita, kind='health', premium=15000, paidBy='company'), policy(sita, kind='housing', premium=10000)):
        r = call('post', hr, base, body)
        assert r.status == 201, r
    assert call('post', hr, base, policy(sita, endDate='2026-07-01')).status == 400
    sita_t = login_as(['employee'], sita).token
    assert call('get', sita_t, base).status == 403

    # Bhadra: the two life policies make 55,000, capped at 40,000; company-paid health and housing are not deducted.
    attendance_for(sita, P5[2], P5[3])
    attendance_for(ram, P5[2], P5[3])
    run = computed(w, {'periodId': period(w, P5)})
    decl, tax = tax_of(run, sita)
    assert decl['lifePremium'] == '55000.00' and decl['healthPremium'] == '0' and decl['housingPremium'] == '10000.00'
    assert tax['insuranceDeduction'] == '40000.00'

    # Last year's policy: listed under No renew until Ram's renewal request is approved.
    old = call('post', hr, base, policy(ram, fy=2082, premium=12000, startDate='2025-07-17', endDate='2026-07-16'))
    assert old.status == 201, old
    nr = call('get', hr, base, fy=2083, view='no_renew').body['policies']
    assert [p['id'] for p in nr] == [old.body['id']]
    ram_t = login_as(['employee'], ram).token
    renewal = {**policy(ram, premium=13000), 'renewedFromId': old.body['id'], 'reason': 'renewed for 2083'}
    q = call('post', ram_t, '/me/insurance-policies', renewal)
    assert q.status == 201, q
    assert call('post', ram_t, '/me/insurance-policies', renewal).status == 409
    rows = call('get', hr, '/requests', type='insurance_policy', state='pending').body['rows']
    assert len(rows) == 1 and rows[0]['stepText'].startswith('Step 1 of')
    inst = str(InsurancePolicy.objects.get(pk=q.body['id']).workflow_instance_id)
    assert call('post', hr, f'/workflow/{inst}/approve', {}).status == 200
    assert InsurancePolicy.objects.get(pk=q.body['id']).status == 'active'
    assert call('get', hr, base, fy=2083, view='no_renew').body['policies'] == []
    mine = call('get', ram_t, '/me/insurance-policies').body
    assert mine['premiums'] == {'life': '13000.00'}
    assert {p['fiscalYearStart']: p['renewed'] for p in mine['policies']} == {2083: False, 2082: True}

    # A request the employee cancels; HR renews once only.
    n = call('post', ram_t, '/me/insurance-policies', policy(ram, kind='health', premium=8000))
    assert call('post', ram_t, f"/me/insurance-policies/{n.body['id']}/cancel").status == 200
    health = next(p for p in call('get', hr, base, fy=2083, kind='health').body['policies'] if p['employeeId'] == sita)
    again = {'startDate': '2027-07-17', 'endDate': '2028-07-16', 'annualPremium': 16000}
    assert call('post', hr, f"{base}/{health['id']}/renew", again).status == 201
    assert call('post', hr, f"{base}/{health['id']}/renew", again).status == 409
    nxt = call('get', hr, base, fy=2084).body['policies']
    assert [(p['kind'], p['annualPremium'], p['paidBy']) for p in nxt] == [('health', '16000.00', 'company')]
    edited = call('patch', hr, f"{base}/{health['id']}", {**policy(sita, kind='health', premium=17000), 'paidBy': 'company'})
    assert edited.status == 200, edited

    # CSV out, and in (all rows or none).
    c = Client().get('/api/v1' + base, {'fy': 2083, 'format': 'csv'}, HTTP_AUTHORIZATION=f'Bearer {hr}')
    got = list(csv.DictReader(io.StringIO(c.content.decode('utf-8-sig'))))
    listed = call('get', hr, base, fy=2083).body['policies']
    assert len(got) == len(listed) == 5
    code = next(p['empCode'] for p in listed if p['employeeId'] == sita)
    head = 'Employee code,Fiscal year,Kind,Insurer,Policy number,Start date,End date,Annual premium,Paid by\r\n'
    bad = head + f'{code},2083,Life,Nepal Life,X-1,2026-07-17,2026-07-01,9000,Employee\r\n'
    assert Res(Client().post('/api/v1' + base + '/import', bad, content_type='text/csv',
                             HTTP_AUTHORIZATION=f'Bearer {hr}')).status == 400
    good = head + f'{code},2083,Life,Nepal Life,X-1,2026-07-17,2027-07-16,9000,Employee\r\n'
    i = Res(Client().post('/api/v1' + base + '/import', good, content_type='text/csv', HTTP_AUTHORIZATION=f'Bearer {hr}'))
    assert i.status == 200 and i.body == {'imported': 1}, i
    assert len(call('get', hr, base, fy=2083, kind='life').body['policies']) == 4
    assert mail.outbox == []
