"""Allowance types and allowance requests (PS-23), as Rigo's Allowance Types and Allowance Request: a type has an
earning, a unit, an amount or a rate per unit and Eligibility; a request goes through the approval chain (HR's
assignment follows the employee's chain and HR never decides what it raised); an approved request pays on the type's
earning in the next run, and the lock marks it Paid. Nothing e-mails anyone."""
from __future__ import annotations

import json

from django.test import Client

from empora.db.models import AllowanceRequest, NotificationOutbox, WorkflowInstance

from .helpers import Res, attendance_for, execute, line
from .test_payroll_exceptions import P5, computed, locked, period, slip, w  # noqa: F401  (w is the fixture)


def get(tok, path, query=None) -> Res:
    return Res(Client().get('/api/v1' + path, query or {}, HTTP_AUTHORIZATION=f'Bearer {tok}'))


def post(tok, path, body=None) -> Res:
    return Res(Client().post('/api/v1' + path, json.dumps(body or {}), content_type='application/json',
                             HTTP_AUTHORIZATION=f'Bearer {tok}'))


def setup_types(w):
    demo = w['demo']
    company = demo['company_id']
    execute("UPDATE employee SET job_level = 'Worker' WHERE id = %s", [demo['ram']])
    execute("UPDATE employee SET job_level = 'Officer' WHERE id = %s", [demo['sita']])
    execute("""INSERT INTO salary_component (company_id, code, type, name_en, taxable, active)
               VALUES (%s, 'SITE_ALW', 'earning', 'Site Allowance', true, true)""", [company])
    r = post(w['hr'], '/workforce/allowance-types', {'name': 'Site Allowance', 'componentCode': 'SITE_ALW', 'unit': 'day',
                                                       'calc': 'amount', 'amount': 500, 'maxUnits': 10,
                                                       'eligibleLevels': ['Worker']})
    assert r.status == 201, r.body
    return r.body['id']


def test_types_requests_and_pay(w, login_as):
    demo = w['demo']
    ram, sita = demo['ram'], demo['sita']
    tid = setup_types(w)
    ram_t = login_as(['employee'], ram).token
    sita_t = login_as(['employee'], sita).token
    assert post(sita_t, '/workforce/allowance-types', {'name': 'X', 'componentCode': 'SITE_ALW', 'amount': 1}).status == 403
    assert post(w['hr'], '/workforce/allowance-types', {'name': 'X', 'componentCode': 'BASIC', 'amount': 1}).status == 400
    assert post(w['hr'], '/workforce/allowance-types', {'name': 'X', 'componentCode': 'SITE_ALW', 'calc': 'rate'}).status == 400

    # Eligibility: only Workers are offered it and may ask for it.
    assert [t['id'] for t in get(ram_t, '/workforce/allowance-types').body['types']] == [tid]
    assert get(sita_t, '/workforce/allowance-types').body['types'] == []
    body = {'allowanceTypeId': tid, 'fromDate': '2026-08-18', 'toDate': '2026-08-20', 'units': 3, 'reason': 'site visit'}
    assert 'not eligible' in post(sita_t, '/me/allowance-requests', body).body['error']
    assert 'at most 3 days' in post(ram_t, '/me/allowance-requests', {**body, 'units': 4}).body['error']
    r = post(ram_t, '/me/allowance-requests', body)
    assert r.status == 201, r.body
    rid = r.body['id']
    assert post(ram_t, '/me/allowance-requests', {**body, 'fromDate': '2026-08-20', 'toDate': '2026-08-20', 'units': 1}).status == 409
    mine = get(ram_t, '/me/allowance-requests').body['requests']
    assert [(x['id'], x['status'], x['typeName'], x['units']) for x in mine] == [(rid, 'pending', 'Site Allowance', 3.0)]

    # The chain (no flow: HR) approves it.
    inst = str(AllowanceRequest.objects.get(pk=rid).workflow_instance_id)
    assert WorkflowInstance.objects.get(pk=inst).object_type == 'allowance_request'
    a = post(w['hr'], f'/workflow/{inst}/approve', {})
    assert a.status == 200, a.body
    assert AllowanceRequest.objects.get(pk=rid).status == 'approved'

    # The next run pays 3 days x 500 on Site Allowance; the lock marks it Paid.
    attendance_for(sita, P5[2], P5[3])
    attendance_for(ram, P5[2], P5[3])
    run = computed(w, {'periodId': period(w, P5)})
    d = slip(w, run, ram)
    assert line(d['lines'], 'SITE_ALW') == '1500.00'
    assert any(e['code'] == 'SITE_ALW' and 'approved allowance request' in e['text'] for e in d['payslip']['explain'])
    locked(w, run)
    req = AllowanceRequest.objects.get(pk=rid)
    assert (req.status, str(req.paid_amount)) == ('paid', '1500.00') and req.paid_payslip_id

    # Nobody was e-mailed about any of it.
    assert not NotificationOutbox.objects.filter(template__startswith='allowance_request', channel='email').exists()


def test_hr_assigns_for_an_employee_and_never_decides_it(w, login_as):
    demo = w['demo']
    ram = demo['ram']
    tid = setup_types(w)
    r = post(w['hr'], '/workforce/allowance-requests', {'employeeId': ram, 'allowanceTypeId': tid, 'fromDate': '2026-09-01',
                                                         'toDate': '2026-09-02', 'units': 2, 'reason': 'night shift cover'})
    assert r.status == 201, r.body
    req = AllowanceRequest.objects.get(pk=r.body['id'])
    assert req.assigned and req.status == 'pending'
    inst = str(req.workflow_instance_id)
    # The HR user who raised it cannot approve it; another HR user can.
    assert post(w['hr'], f'/workflow/{inst}/approve', {}).status in (403, 409)
    assert post(w['hr2'], f'/workflow/{inst}/approve', {}).status == 200
    assert AllowanceRequest.objects.get(pk=req.pk).status == 'approved'
    # A pending one can be cancelled; a decided one cannot.
    ram_t = login_as(['employee'], ram).token
    assert post(ram_t, f'/me/allowance-requests/{req.pk}/cancel').status == 409
