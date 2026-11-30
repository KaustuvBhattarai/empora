"""
Four eyes in the approval engine (SEC-A-05, SEC-A-10 swap parties, SEC-A-27 note 2).

- Nobody decides two steps of one request: not by approving twice, not through a repeated id in bulk approval, and not
  by acting for an approver who already decided an earlier step.
- HR (or an administrator) deciding a step that belongs to a line manager is an override: it needs a reason, is marked
  on the decision and in the audit log, and the inbox says so (and leaves it out of "approve all").
- A request type with no flow goes to HR, not the line manager.
- The colleague of a shift swap never approves it, even as the requester's manager; HR is asked (and reminded)
  instead.
- A request that is HR's alone (an HR-raised salary or career change) is never decided by a line manager.

Every test here fails on the code before the fix.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from empora.core.clock import npt_today
from empora.workflow import flows, service
from tests.support.sql import execute, one, rows

from .helpers import api, file_leave

pytestmark = pytest.mark.usefixtures('leave_handler')


def _two_steps(company_id: str, object_type: str = 'leave_request', steps: str = '[{"role":"manager"},{"role":"hr"}]') -> None:
    execute('UPDATE workflow_definition SET steps = %s::jsonb WHERE company_id = %s AND object_type = %s',
            [steps, company_id, object_type])


@pytest.fixture
def w(demo, login_as):
    execute('UPDATE employee_assignment SET manager_id = %s WHERE employee_id = %s', [demo['ram'], demo['sita']])
    return {'demo': demo, 'hr': login_as(['hr']), 'hr2': login_as(['hr']), 'admin': login_as(['admin']),
            'sita': login_as(['employee'], demo['sita']), 'ram': login_as(['employee', 'manager'], demo['ram'])}


def _state(instance_id: str) -> str:
    return one('SELECT state FROM workflow_instance WHERE id = %s', [instance_id])['state']


def test_one_person_never_decides_two_steps_of_a_request(w):
    d = w['demo']
    _two_steps(d['company_id'])
    f = file_leave(d['company_id'], d['sita'], '2026-11-23')
    hr = api(w['hr'].token)
    # HR takes the manager's step (an override, with a reason), then may not take the HR step as well.
    assert hr.post(f"/api/v1/workflow/{f['instanceId']}/approve", {'reason': 'Ram is on leave'}).json()['state'] == 'pending'
    r = hr.post(f"/api/v1/workflow/{f['instanceId']}/approve", {})
    assert r.status_code == 403 and r.json()['error'] == 'you already decided an earlier step of this request; someone else must decide this step'
    assert f['instanceId'] not in [i['instanceId'] for i in hr.get('/api/v1/workflow/inbox').json()['items']]
    # The same for an administrator, and for the line manager after their own step.
    g = file_leave(d['company_id'], d['sita'], '2026-11-24')
    adm = api(w['admin'].token)
    assert adm.post(f"/api/v1/workflow/{g['instanceId']}/approve", {'reason': 'covering for Ram'}).status_code == 200
    assert adm.post(f"/api/v1/workflow/{g['instanceId']}/approve", {}).status_code == 403
    # A second HR user completes both.
    assert api(w['hr2'].token).post(f"/api/v1/workflow/{f['instanceId']}/approve", {}).json()['state'] == 'approved'
    assert api(w['hr2'].token).post(f"/api/v1/workflow/{g['instanceId']}/approve", {}).json()['state'] == 'approved'
    actors = rows('SELECT step, actor_id FROM approval_action WHERE instance_id = %s ORDER BY step', [f['instanceId']])
    assert [str(a['actor_id']) for a in actors] == [w['hr'].user_id, w['hr2'].user_id]


def test_a_repeated_id_in_bulk_approval_counts_once(w):
    d = w['demo']
    _two_steps(d['company_id'])
    f = file_leave(d['company_id'], d['sita'], '2026-11-25')
    # The line manager: one step, not two.
    bulk = api(w['ram'].token).post('/api/v1/workflow/bulk-approve', {'ids': [f['instanceId'], f['instanceId']]}).json()
    assert bulk['results'] == [{'id': f['instanceId'], 'state': 'pending'}]
    # HR: the repeated id used to approve both steps; now the manager step needs a reason, so nothing is decided.
    g = file_leave(d['company_id'], d['sita'], '2026-11-26')
    bulk = api(w['hr'].token).post('/api/v1/workflow/bulk-approve', {'ids': [g['instanceId'], g['instanceId']]}).json()
    assert len(bulk['results']) == 1 and 'give a reason' in bulk['results'][0]['error']
    assert _state(g['instanceId']) == 'pending'
    assert rows('SELECT 1 FROM approval_action WHERE instance_id = %s', [g['instanceId']]) == []


def test_hr_deciding_a_managers_step_is_a_recorded_override(w):
    d = w['demo']
    _two_steps(d['company_id'], steps='[{"role":"manager"}]')
    f = file_leave(d['company_id'], d['sita'], '2026-11-27')
    hr = api(w['hr'].token)
    item = next(i for i in hr.get('/api/v1/workflow/inbox').json()['items'] if i['instanceId'] == f['instanceId'])
    assert item['override'] is True and item['stepLabel'] == 'Line manager'
    mine = next(i for i in api(w['ram'].token).get('/api/v1/workflow/inbox').json()['items'] if i['instanceId'] == f['instanceId'])
    assert mine['override'] is False
    r = hr.post(f"/api/v1/workflow/{f['instanceId']}/approve", {})
    assert r.status_code == 400 and 'give a reason' in r.json()['error']
    assert hr.post(f"/api/v1/workflow/{f['instanceId']}/approve", {'reason': 'Ram is away'}).json()['state'] == 'approved'
    act = one('SELECT override, reason FROM approval_action WHERE instance_id = %s', [f['instanceId']])
    assert act == {'override': True, 'reason': 'Ram is away'}
    logged = one("SELECT after FROM audit_log WHERE action = 'approve' AND row_id = %s AND after ? 'signature'",
                 [f['requestId']])['after']
    assert logged['override'] is True and logged['reason'] == 'Ram is away'
    timeline = hr.get(f"/api/v1/workflow/{f['instanceId']}").json()['actions']
    assert timeline[0]['override'] is True
    # The line manager's own decision is not an override.
    g = file_leave(d['company_id'], d['sita'], '2026-11-30')
    assert api(w['ram'].token).post(f"/api/v1/workflow/{g['instanceId']}/approve", {}).json()['state'] == 'approved'
    assert one('SELECT override FROM approval_action WHERE instance_id = %s', [g['instanceId']])['override'] is False


def test_acting_for_an_approver_who_decided_an_earlier_step_is_refused(w):
    d = w['demo']
    _two_steps(d['company_id'], steps='[{"role":"manager"},{"role":"manager"}]')
    f = file_leave(d['company_id'], d['sita'], '2026-12-01')
    ram = api(w['ram'].token)
    assert ram.post(f"/api/v1/workflow/{f['instanceId']}/approve", {}).json()['state'] == 'pending'
    assert ram.post(f"/api/v1/workflow/{f['instanceId']}/approve", {}).status_code == 403
    r = api(w['hr'].token).post(f"/api/v1/workflow/{f['instanceId']}/approve", {'onBehalfOf': w['ram'].user_id})
    assert r.status_code == 403 and 'that approver already decided an earlier step' in r.json()['error']
    assert _state(f['instanceId']) == 'pending'


def test_a_request_type_without_a_flow_goes_to_hr_not_the_line_manager(w):
    d = w['demo']
    execute("DELETE FROM workflow_definition WHERE company_id = %s AND object_type IN ('tax_declaration', 'expense_claim')",
            [d['company_id']])
    execute("DELETE FROM approval_flow WHERE company_id = %s AND object_type IN ('tax_declaration', 'expense_claim')", [d['company_id']])
    assert flows.choose_flow(d['company_id'], 'tax_declaration', d['sita']).steps == flows.DEFAULT_STEPS == [{'kind': 'role', 'role': 'hr'}]
    assert [s['role'] for s in flows.choose_flow(d['company_id'], 'expense_claim', d['sita']).steps] == ['manager', 'hr']
    assert flows.FlowChooser(d['company_id']).choose('tax_declaration', d['sita']).steps == flows.DEFAULT_STEPS


def _swap_with_own_manager(w) -> str:
    """Sita asks her manager Ram to swap shifts and he accepts: the instance id of the swap's approval."""
    from empora.field import services as field
    d = w['demo']
    day = npt_today() + timedelta(days=5)
    execute('DELETE FROM roster')
    # Sita works the day shift and Ram is off (rostered, so neither one's weekly off decides it).
    execute('INSERT INTO roster (employee_id, local_date, shift_id) VALUES (%s, %s, %s), (%s, %s, NULL)',
            [d['sita'], day, d['shift_id'], d['ram'], day])
    execute('DELETE FROM notification_outbox')
    swap = field.request_swap(w['sita'].user, {'colleagueId': d['ram'], 'localDate': day.isoformat(), 'reason': 'Family event'})
    field.accept_swap(w['ram'].user, swap['id'], {'note': 'Fine'})
    return str(one("SELECT id FROM workflow_instance WHERE object_type = 'shift_swap' AND object_id = %s", [swap['id']])['id'])


def test_a_swap_colleague_who_manages_the_requester_does_not_approve_it(w):
    inst = _swap_with_own_manager(w)
    # Ram is Sita's manager and the step's approver, but a party to the swap: HR is asked instead.
    told = {str(r['user_id']) for r in rows("SELECT user_id FROM notification_outbox WHERE template = 'shift_swap.pending'")}
    assert w['ram'].user_id not in told and w['hr'].user_id in told
    assert inst not in [i['instanceId'] for i in api(w['ram'].token).get('/api/v1/workflow/inbox').json()['items']]
    r = api(w['ram'].token).post(f'/api/v1/workflow/{inst}/approve', {})
    assert r.status_code == 403 and 'party to this request' in r.json()['error']
    # HR decides it without an override reason: the step has nobody of its own left.
    hr_item = next(i for i in api(w['hr'].token).get('/api/v1/workflow/inbox').json()['items'] if i['instanceId'] == inst)
    assert hr_item['override'] is False
    assert api(w['hr'].token).post(f'/api/v1/workflow/{inst}/approve', {}).json()['state'] == 'approved'


def test_a_request_that_is_hrs_alone_is_never_decided_by_a_line_manager(w):
    """A custom flow puts the line manager first on profile changes; an HR-raised salary change still goes to HR."""
    from empora.people.change_requests import create_change_request
    d = w['demo']
    _two_steps(d['company_id'], object_type='profile_change', steps='[{"role":"manager"},{"role":"hr"}]')
    execute('DELETE FROM notification_outbox')
    row = create_change_request(company_id=d['company_id'], employee_id=d['sita'], requested_by=w['hr'].user_id, section='salary',
                                value={'structureVersionId': None}, reason='Annual revision', by_hr=True,
                                changes=[{'field': 'basic', 'label': 'Basic salary', 'from': '30000.00', 'to': '35000.00'}])
    inst = str(one("SELECT id FROM workflow_instance WHERE object_type = 'profile_change' AND object_id = %s", [row['id']])['id'])
    told = {str(r['user_id']) for r in rows("SELECT user_id FROM notification_outbox WHERE template = 'profile_change.pending'")}
    assert w['ram'].user_id not in told and w['hr2'].user_id in told
    ram = api(w['ram'].token)
    assert inst not in [i['instanceId'] for i in ram.get('/api/v1/workflow/inbox').json()['items']]
    assert ram.post(f'/api/v1/workflow/{inst}/approve', {}).status_code == 403
    assert ram.get(f'/api/v1/workflow/{inst}').status_code == 404
    assert service.can_act(w['hr2'].user, service.get_instance(inst)) is True


def test_approval_reminders_skip_a_party_and_go_to_hr(w):
    from empora.worker.tasks import sla_reminders
    inst = _swap_with_own_manager(w)
    execute("UPDATE workflow_instance SET created_at = now() - interval '30 hours' WHERE id = %s", [inst])
    assert sla_reminders()['reminded'] == 1
    told = {str(r['user_id']) for r in rows("SELECT user_id FROM notification_outbox WHERE template = 'workflow.sla'")}
    assert w['ram'].user_id not in told and w['hr'].user_id in told
