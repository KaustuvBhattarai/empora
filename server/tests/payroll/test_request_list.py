"""Request lists with history, HR assign and posting (PP-17): HR sees every request of a type with its state and
"Step x of y waiting"; a request HR raises follows the employee's chain and HR never decides it; an approved request
posted to a later month stays out of this month's run, and unposting makes it Approved again; with the payroll policy
'postRequests' on, an approved request waits to be posted; the CSV holds the filtered rows."""
from __future__ import annotations

import csv
import io
import json

from django.core import mail
from django.test import Client, override_settings

from empora.core.settings_store import get_setting, put_setting
from empora.db.models import AllowanceRequest

from .helpers import Res, attendance_for, line
from .test_allowance_requests import setup_types
from .test_payroll_exceptions import P5, P6, computed, locked, period, slip, w  # noqa: F401  (w is the fixture)


def get(tok, path, query=None) -> Res:
    return Res(Client().get('/api/v1' + path, query or {}, HTTP_AUTHORIZATION=f'Bearer {tok}'))


def post(tok, path, body=None) -> Res:
    return Res(Client().post('/api/v1' + path, json.dumps(body or {}), content_type='application/json',
                             HTTP_AUTHORIZATION=f'Bearer {tok}'))


def rows(tok, **q):
    r = get(tok, '/requests', q)
    assert r.status == 200, r
    return r.body['rows']


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
def test_list_steps_assign_post_and_unpost(w, login_as):
    demo = w['demo']
    ram = demo['ram']
    tid = setup_types(w)
    hr3 = login_as(['hr']).token
    # Ram's allowance requests go through two HR steps.
    f = post(w['hr'], '/workflow/flows', {'objectType': 'allowance_request', 'name': 'Two steps',
                                          'conditions': {'employeeIds': [ram]},
                                          'steps': [{'kind': 'role', 'role': 'hr'}, {'kind': 'role', 'role': 'hr'}]})
    assert f.status == 201, f
    body = {'employeeId': ram, 'allowanceTypeId': tid, 'fromDate': '2026-08-18', 'toDate': '2026-08-19', 'units': 2,
            'reason': 'site visit'}
    assert post(w['hr'], '/requests/leave_request', body).status == 404
    a = post(w['hr'], '/requests/allowance_request', body)
    assert a.status == 201, a
    req = AllowanceRequest.objects.get(pk=a.body['id'])
    inst = str(req.workflow_instance_id)

    # The employee's chain: two steps; the HR user who raised it decides neither.
    [r] = rows(w['hr'], type='allowance_request')
    assert (r['instanceId'], r['state'], r['stepText'], r['empCode']) == (inst, 'pending', 'Step 1 of 2 waiting', r['empCode'])
    assert post(w['hr'], f'/workflow/{inst}/approve', {}).status in (403, 409)
    assert post(w['hr2'], f'/workflow/{inst}/approve', {}).status == 200
    [r] = rows(w['hr'], state='pending')
    assert r['stepText'] == 'Step 2 of 2 waiting' and r['decidedBy'] is not None and r['lastDecision'] == 'approve'
    assert post(hr3, f'/workflow/{inst}/approve', {}).status == 200
    assert rows(w['hr'], state='pending') == []
    [r] = rows(w['hr'], state='approved', type='allowance_request')
    assert r['state'] == 'approved' and r['postable'] and r['stepText'] == ''
    employee = login_as(['employee'], demo['sita']).token
    assert get(employee, '/requests').status == 403

    # Posted to Ashwin: Bhadra's run leaves it out; unposting makes it Approved again.
    p = post(w['hr'], '/requests/post', {'ids': [inst], 'bsYear': P6[0], 'bsMonth': P6[1]})
    assert p.status == 200 and p.body == {'posted': 1}, p
    [r] = rows(w['hr'], state='posted')
    assert (r['state'], r['postedText']) == ('posted', 'Ashwin 2083')
    assert rows(w['hr'], state='approved') == []
    attendance_for(demo['sita'], P5[2], P5[3])
    attendance_for(ram, P5[2], P5[3])
    run = computed(w, {'periodId': period(w, P5)})
    assert line(slip(w, run, ram)['lines'], 'SITE_ALW') is None
    assert post(w['hr'], f'/requests/{inst}/unpost').status == 200
    assert AllowanceRequest.objects.get(pk=req.pk).status == 'approved'
    assert post(w['hr'], f'/requests/{inst}/unpost').status == 409

    # With posting switched on, an approved request waits for a month; posted to Bhadra, Bhadra's run pays it.
    policy = get_setting(demo['company_id'], 'payroll.policy', {}) or {}
    put_setting(demo['company_id'], 'payroll.policy', {**policy, 'postRequests': ['allowance_request']})
    assert post(w['hr'], f'/payroll/runs/{run}/compute').status == 200
    assert line(slip(w, run, ram)['lines'], 'SITE_ALW') is None
    assert post(w['hr'], '/requests/post', {'ids': [inst], 'bsYear': P5[0], 'bsMonth': P5[1]}).status == 200
    assert post(w['hr'], f'/payroll/runs/{run}/compute').status == 200
    assert line(slip(w, run, ram)['lines'], 'SITE_ALW') == '1000.00'
    locked(w, run)
    assert AllowanceRequest.objects.get(pk=req.pk).status == 'paid'
    # A locked month takes no more posts.
    assert post(w['hr'], '/requests/post', {'ids': [inst], 'bsYear': P5[0], 'bsMonth': P5[1]}).status == 409

    # The CSV holds the same rows as the filtered list.
    c = Client().get('/api/v1/requests', {'type': 'allowance_request', 'format': 'csv'},
                     HTTP_AUTHORIZATION=f"Bearer {w['hr']}")
    assert c.status_code == 200 and c['Content-Type'].startswith('text/csv')
    got = list(csv.DictReader(io.StringIO(c.content.decode('utf-8-sig'))))
    assert [(x['Type'], x['State'], x['Posted to']) for x in got] == [('Allowance', 'Paid', 'Bhadra 2083')]
    assert len(got) == len(rows(w['hr'], type='allowance_request'))
    assert mail.outbox == []
