"""05 §6.3: employees see their own correction requests for a month (the My attendance list) and withdraw the pending
ones; the item leaves the manager's inbox, and a colleague cannot withdraw someone else's request."""
from __future__ import annotations

from empora.db.models import AuditLog, RegularisationRequest
from empora.workflow import service as wf
from tests.support.sql import one

from .test_regularisation import URL, get, post, workday_ago


def test_an_employee_lists_and_withdraws_their_own_pending_correction(demo, reg, login_as):
    d = workday_ago(2)
    r, body = post(reg['sita'], {'localDate': d, 'kind': 'on_duty', 'reason': 'client site visit'})
    assert r.status_code == 201
    rid = body['id']
    _, mine = get(reg['sita'], {'scope': 'own', 'from': d, 'to': d})
    assert [(x['id'], x['status']) for x in mine['requests']] == [(rid, 'pending')]

    colleague_id = one("INSERT INTO employee (company_id, emp_code, name_en) VALUES (%s, 'E902', 'A Colleague') RETURNING id",
                       [demo['company_id']])['id']
    colleague = login_as(['employee'], str(colleague_id))
    assert post(colleague, {}, url=f'{URL}/{rid}/cancel')[0].status_code == 403
    assert RegularisationRequest.objects.get(pk=rid).status == 'pending'

    res, out = post(reg['sita'], {}, url=f'{URL}/{rid}/cancel')
    assert res.status_code == 200 and out == {'ok': True}
    assert RegularisationRequest.objects.get(pk=rid).status == 'cancelled'
    assert wf.instance_for_object('regularisation_request', rid)['state'] == 'cancelled'
    assert AuditLog.objects.filter(table_name='regularisation_request', row_id=rid, action='cancel').exists()
    _, inbox = get(reg['ram'], url='/api/v1/workflow/inbox')
    assert all(i['objectId'] != rid for i in inbox['items'])
    assert post(reg['sita'], {}, url=f'{URL}/{rid}/cancel')[0].status_code == 409
