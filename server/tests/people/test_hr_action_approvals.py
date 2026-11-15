"""
Approvals for HR's high-impact actions (audit 04 §1 "Control", §3; SEC-C-03): career events with a pay, status or
reporting effect, exits and terminations recorded by HR, disciplinary decisions and direct probation confirmations wait
for a different HR user while people.policy.makerChecker is on. Each kind has its own request type, so a company can
give it its own chain, and the HR user who raised a request never decides it, is not asked to and withdraws it instead.

(Calibration overrides: tests/performance/test_four_eyes_calibration.py.)
"""
import pytest

from hajiri.core.clock import npt_today
from hajiri.core.errors import ConflictError, ForbiddenError
from hajiri.db.models import CareerEvent, DisciplinaryCase, EmployeeConfirmation, EmployeeExit, LifecycleCase, ProfileChangeRequest
from hajiri.lifecycle import api as lc
from hajiri.people import service as ppl
from hajiri.relations import services as rel
from hajiri.workflow import service as wf
from tests.support.sql import execute, one, rows
from tests.web.factories import make_employee, make_user, set_safeguards

from .conftest import Api, add_days, build_world, switch_off


@pytest.fixture
def world(db):
    w = build_world()
    set_safeguards(w.company, maker_checker=True)
    return w


def _inst(object_type: str, request_id: str) -> str:
    r = one('SELECT id FROM workflow_instance WHERE object_type = %s AND object_id = %s', [object_type, request_id])
    assert r, f'no {object_type} approval for {request_id}'
    return str(r['id'])


def _inbox(user) -> list[str]:
    return [i['instanceId'] for i in wf.inbox_for(user)]


def test_each_career_kind_has_its_own_request_type_and_a_manager_change_waits_too(world):
    w = world
    today = npt_today().isoformat()
    cases = [('promotion', {'grade': 'G7'}), ('transfer', {'branchId': w.branch_id}), ('manager_change', {'managerId': w.ram_id}),
             ('employment_type_change', {'employmentType': 'casual'}), ('salary_revision', {'revisionPercent': 5})]
    for kind, details in cases:
        r = ppl.record_career(w.hr, w.peer_id, {'kind': kind, 'effectiveDate': today, 'details': details})
        assert r['pending'] is True and r['request']['sectionLabel'] != 'Job and status'
        _inst(kind, r['requestId'])
        assert not CareerEvent.objects.filter(employee_id=w.peer_id, kind=kind).exists()
        ppl.cancel_my_request(w.hr, r['requestId'])            # the maker withdraws it; the next kind can be raised
        assert one('SELECT state FROM workflow_instance WHERE object_id = %s', [r['requestId']])['state'] == 'cancelled'
    sep = ppl.record_career(w.hr, w.peer_id, {'kind': 'separation', 'effectiveDate': add_days(npt_today(), 30),
                                              'details': {'separationType': 'termination'}})
    _inst('termination', sep['requestId'])                       # a termination has its own chain
    assert ProfileChangeRequest.objects.get(pk=sep['requestId']).section == 'exit'


def test_the_maker_never_decides_is_not_asked_and_withdraws_instead(world):
    w = world
    execute('DELETE FROM notification_outbox')
    r = ppl.record_career(w.hr, w.peer_id, {'kind': 'grade_change', 'effectiveDate': npt_today().isoformat(), 'details': {'grade': 'G9'}})
    inst = _inst('grade_change', r['requestId'])
    told = {str(x['user_id']) for x in rows("SELECT user_id FROM notification_outbox WHERE template = 'grade_change.pending'")}
    assert w.hr.id not in told and w.hr2.id in told
    assert inst not in _inbox(w.hr) and inst in _inbox(w.hr2)
    with pytest.raises(ForbiddenError, match='you made this request'):
        wf.decide(w.hr, inst, 'approve')
    with pytest.raises(ForbiddenError, match='you made this request'):
        wf.decide(w.hr, inst, 'reject', reason='changed my mind')
    # An administrator who did not raise it may decide it; the maker, even as an administrator, may not.
    admin = make_user(w.company, roles=['admin'])
    assert wf.can_act(admin, wf.get_instance(inst)) is True
    assert wf.decide(w.hr2, inst, 'approve') == 'approved'
    ev = CareerEvent.objects.get(employee_id=w.peer_id, kind='grade_change')
    assert str(ev.created_by_id) == w.hr2.id
    assert one("SELECT title FROM notification_outbox WHERE template = 'grade_change.approved' AND user_id = %s", [w.hr.id])['title'] \
        == 'Grade change approved'


def test_the_handler_checks_the_same_rules_again_where_the_change_is_applied(world):
    """Defence in depth, as attendance_tools.second_approval does: even called directly, the decision handler applies
    nothing for the maker, someone who is not HR, or the person the change is about."""
    from types import SimpleNamespace
    from hajiri.people import change_requests as cr
    w = world
    officer = make_employee(w.company, code='E090', name='HR Officer', branch=w.branch_id)
    officer_account = make_user(w.company, roles=['hr'], employee=officer)
    r = ppl.record_career(w.hr, str(officer.id), {'kind': 'grade_change', 'effectiveDate': npt_today().isoformat(),
                                                  'details': {'grade': 'G8'}})
    manager = make_user(w.company, roles=['manager'])
    for actor, message in ((w.hr, 'a different HR person'), (manager, 'only HR or an administrator'),
                           (officer_account, 'this change is about you')):
        with pytest.raises(ForbiddenError, match=message):
            cr.decided(r['requestId'], 'approved', SimpleNamespace(actor_id=actor.id, reason=None, payload={}))
    assert ProfileChangeRequest.objects.get(pk=r['requestId']).status == 'pending'
    assert not CareerEvent.objects.filter(employee_id=officer.id, kind='grade_change').exists()


def test_hr_actions_are_hidden_from_the_subject_and_their_manager_while_they_wait(world):
    w = world
    r = ppl.record_career(w.hr, w.sita_id, {'kind': 'promotion', 'effectiveDate': npt_today().isoformat(), 'details': {'grade': 'G5'}})
    inst = _inst('promotion', r['requestId'])
    assert Api(w.ram).get(f'/workflow/{inst}').status_code == 404       # Sita's manager
    assert Api(w.sita).get(f'/workflow/{inst}').status_code == 404
    assert Api(w.sita).get('/people/me/change-requests').json()['requests'] == []
    assert ppl.profile(w.sita, w.sita_id)['pending'] == []                # not even as a pending section of her profile
    assert [p['section'] for p in ppl.profile(w.hr2, w.sita_id)['pending']] == ['career']
    listed = next(x for x in ppl.change_requests(w.hr2) if x['id'] == r['requestId'])
    assert listed['instance_id'] == inst and listed['sectionLabel'] == 'Promotion'


def test_an_exit_recorded_by_hr_waits_and_then_starts_clearance_with_the_maker_as_initiator(world):
    w = world
    lwd = add_days(npt_today(), 25)
    resp = Api(w.hr).post('/lifecycle/exits', {'employeeId': w.peer_id, 'kind': 'resignation', 'lastWorkingDay': lwd,
                                               'reasonCategory': 'Further studies'})
    assert resp.status_code == 202 and resp.json()['pending'] is True
    rid = resp.json()['requestId']
    assert not EmployeeExit.objects.filter(employee_id=w.peer_id).exists()
    assert one('SELECT exit_date FROM employee WHERE id = %s', [w.peer_id])['exit_date'] is None
    changes = ProfileChangeRequest.objects.get(pk=rid).summary['changes']
    assert {'field': 'lastWorkingDay', 'label': 'Last working day', 'from': None, 'to': lwd} in changes
    # One exit at a time, whichever way it is raised.
    with pytest.raises(ConflictError, match='an exit for this employee is already waiting for approval'):
        lc.create_exit(w.hr2, {'employeeId': w.peer_id, 'kind': 'termination', 'lastWorkingDay': lwd})
    with pytest.raises(ConflictError, match='an exit for this employee is already waiting for approval'):
        ppl.record_career(w.hr2, w.peer_id, {'kind': 'separation', 'effectiveDate': lwd, 'details': {'separationType': 'other'}})
    assert wf.decide(w.hr2, _inst('separation', rid), 'approve') == 'approved'
    x = EmployeeExit.objects.get(employee_id=w.peer_id)
    assert (x.status, x.accepted_lwd.isoformat(), str(x.initiated_by_id)) == ('accepted', lwd, w.hr.id)
    assert LifecycleCase.objects.filter(exit_id=x.pk, kind='offboarding', status='active').exists()
    e = one('SELECT exit_date, status FROM employee WHERE id = %s', [w.peer_id])
    assert e['exit_date'].isoformat() == lwd and e['status'] == 'active'    # active until clearance and completion
    trail = one("SELECT actor_id, after FROM audit_log WHERE table_name = 'employee_exit' AND action = 'create' AND row_id = %s", [str(x.pk)])
    assert str(trail['actor_id']) == w.hr2.id and trail['after']['requestedBy'] == w.hr.id


def test_a_declined_exit_changes_nothing_and_tells_the_maker(world):
    w = world
    r = lc.create_exit(w.hr, {'employeeId': w.peer_id, 'kind': 'termination', 'lastWorkingDay': add_days(npt_today(), 10)})
    wf.decide(w.hr2, _inst('termination', r['requestId']), 'reject', reason='Talk to the line manager first')
    assert not EmployeeExit.objects.filter(employee_id=w.peer_id).exists()
    n = one("SELECT title, body FROM notification_outbox WHERE template = 'termination.rejected' AND user_id = %s", [w.hr.id])
    assert n['title'] == 'Termination not approved' and 'Talk to the line manager first' in n['body']


def test_without_the_lifecycle_module_a_separation_waits_as_a_career_request(world):
    w = world
    switch_off(w.company, 'lifecycle')
    lwd = add_days(npt_today(), 15)
    r = ppl.record_career(w.hr, w.peer_id, {'kind': 'separation', 'effectiveDate': lwd, 'details': {'separationType': 'resignation'}})
    assert ProfileChangeRequest.objects.get(pk=r['requestId']).section == 'career'
    wf.decide(w.hr2, _inst('separation', r['requestId']), 'approve')
    assert CareerEvent.objects.get(employee_id=w.peer_id, kind='separation').status == 'scheduled'


def test_a_direct_probation_confirmation_waits_for_a_second_hr_user(world):
    w = world
    resp = Api(w.hr).post('/lifecycle/probation/confirm', {'employeeId': w.sita_id, 'confirmedOn': npt_today().isoformat()})
    assert resp.status_code == 202
    assert one('SELECT confirmed_on FROM employee WHERE id = %s', [w.sita_id])['confirmed_on'] is None
    wf.decide(w.hr2, _inst('confirmation', resp.json()['requestId']), 'approve')
    c = EmployeeConfirmation.objects.get(employee_id=w.sita_id)
    assert str(c.created_by_id) == w.hr2.id and one('SELECT confirmed_on FROM employee WHERE id = %s', [w.sita_id])['confirmed_on']


def test_the_submitter_of_a_probation_review_does_not_approve_it(world):
    w = world
    execute("UPDATE employee SET probation_end = %s WHERE id = %s", [add_days(npt_today(), 10), w.peer_id])
    rid = lc.submit_review(w.hr, {'employeeId': w.peer_id, 'rating': 2, 'recommendation': 'terminate',
                                  'lastWorkingDay': add_days(npt_today(), 20), 'comments': 'Did not meet the standard'})
    inst = _inst('probation_review', rid)
    assert inst not in _inbox(w.hr)
    with pytest.raises(ForbiddenError, match='you made this request'):
        wf.decide(w.hr, inst, 'approve')
    assert wf.decide(w.hr2, inst, 'approve') == 'approved'
    assert EmployeeExit.objects.filter(employee_id=w.peer_id, kind='termination', status='accepted').exists()


def test_a_disciplinary_decision_waits_and_is_applied_by_the_second_hr_user(world):
    w = world
    stages = {s['code']: s for s in rel.list_stages(w.hr)['stages']}
    case = rel.open_case(w.hr, {'employeeId': w.peer_id, 'category': 'conduct', 'incidentDate': npt_today().isoformat(),
                                'incident': 'Left the line unattended'})
    lwd = add_days(npt_today(), 30)
    # The show-cause notice was served on paper: HR confirms it (Labour Act 2074 Sec 135) and the approver sees that.
    body = {'stageId': stages['termination']['id'], 'note': 'Repeated after a final warning', 'lastWorkingDay': lwd, 'force': True}
    resp = Api(w.hr).post(f"/relations/disciplinary/{case['id']}/decide", body)
    assert resp.status_code == 202 and resp.json()['pending'] is True
    rid = resp.json()['requestId']
    lines = ProfileChangeRequest.objects.get(pk=rid).summary['changes']
    assert lines[-1]['field'] == 'showCause' and 'served outside' in lines[-1]['to']
    k = DisciplinaryCase.objects.get(pk=case['id'])
    assert k.status == 'open' and k.decided_by_id is None
    # HR sees what waits (the note only in the case detail); the maker cannot decide or decide again.
    view = rel.case_detail(w.hr2, case['id'])['case']['pendingDecision']
    assert view['note'] == 'Repeated after a final warning' and view['mine'] is False and view['requestedBy']
    listed = next(c for c in rel.list_cases(w.hr)['cases'] if c['id'] == case['id'])['pendingDecision']
    assert listed['mine'] is True and 'note' not in listed
    assert 'Repeated' not in str(ProfileChangeRequest.objects.get(pk=rid).summary)     # the note stays encrypted
    with pytest.raises(ConflictError, match='already waiting for a second HR approval'):
        rel.decide_case(w.hr2, case['id'], body)
    with pytest.raises(ConflictError, match='withdraw it before sending a notice'):
        rel.show_cause(w.hr2, case['id'], {'text': 'Explain', 'responseDue': add_days(npt_today(), 7)})
    with pytest.raises(ForbiddenError, match='you made this request'):
        wf.decide(w.hr, _inst('disciplinary_decision', rid), 'approve')
    assert wf.decide(w.hr2, _inst('disciplinary_decision', rid), 'approve') == 'approved'
    k = DisciplinaryCase.objects.get(pk=case['id'])
    assert k.status == 'decided' and str(k.decided_by_id) == w.hr2.id and k.exit_id
    x = EmployeeExit.objects.get(pk=k.exit_id)
    assert (x.kind, str(x.initiated_by_id), x.accepted_lwd.isoformat()) == ('termination', w.hr.id, lwd)
    assert rel.case_detail(w.hr2, case['id'])['case']['decisionNote'] == 'Repeated after a final warning'


def test_withdrawing_a_case_ends_the_decision_waiting_on_it(world):
    w = world
    stages = {s['code']: s for s in rel.list_stages(w.hr)['stages']}
    case = rel.open_case(w.hr, {'employeeId': w.peer_id, 'category': 'attendance', 'incidentDate': npt_today().isoformat(),
                                'incident': 'Late three times'})
    r = rel.decide_case(w.hr, case['id'], {'stageId': stages['verbal_warning']['id'], 'note': 'Warned', 'force': True})
    rel.withdraw_case(w.hr2, case['id'], {'reason': 'Clock fault, not lateness'})
    assert ProfileChangeRequest.objects.get(pk=r['requestId']).status == 'cancelled'
    assert one('SELECT state FROM workflow_instance WHERE object_id = %s', [r['requestId']])['state'] == 'cancelled'


def test_a_company_chain_for_terminations_is_used(world):
    """Per-kind types: terminations can need two HR users while other exits need one."""
    w = world
    hr3 = make_user(w.company, roles=['hr'])
    execute("""INSERT INTO workflow_definition (company_id, object_type, steps) VALUES (%s, 'termination', %s)""",
            [w.company.id, '[{"kind": "role", "role": "hr"}, {"kind": "role", "role": "hr"}]'])
    r = lc.create_exit(w.hr, {'employeeId': w.peer_id, 'kind': 'termination', 'lastWorkingDay': add_days(npt_today(), 10)})
    inst = _inst('termination', r['requestId'])
    assert wf.decide(w.hr2, inst, 'approve') == 'pending'
    with pytest.raises(ForbiddenError, match='already decided an earlier step'):
        wf.decide(w.hr2, inst, 'approve')
    assert wf.decide(hr3, inst, 'approve') == 'approved'
    assert EmployeeExit.objects.filter(employee_id=w.peer_id, status='accepted').exists()
