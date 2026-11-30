"""AT-11, RigoHR's Attendance Issues and Notifications: Notify All Employees / Managers (once a day each, e-mail to
people with an address), the filters, multi-day time requests and the step as Approvals shows it."""
from __future__ import annotations

import pytest

from empora.attendance.service import recompute_day
from empora.attendance_tools import services as tools
from empora.core.errors import ValidationError
from empora.db.models import ApprovalFlow
from empora.regularisation import services as reg_services
from empora.workflow import service as wf
from tests.regularisation.test_regularisation import workday_ago
from tests.support.sql import execute, one, rows


@pytest.fixture
def team(demo, login_as):
    """Sita reports to Ram. Sita's account has an address mail can reach, Ram's has none (a placeholder)."""
    execute('UPDATE employee_assignment SET manager_id = %s WHERE employee_id = %s', [demo['ram'], demo['sita']])
    execute("UPDATE employee SET email = NULL WHERE id IN (%s, %s)", [demo['sita'], demo['ram']])
    d1, d2 = workday_ago(3), workday_ago(2)
    for e in (demo['sita'], demo['ram']):
        for d in (d1, d2):
            recompute_day(e, d)
    return {'hr': login_as(['hr']), 'sita': login_as(['employee'], demo['sita'], email='sita.sharma@mail-nepal.net'),
            'ram': login_as(['manager'], demo['ram'], email='ram.e002@hku.invalid'), 'from': d1, 'to': d2}


def _period(t, **kw):
    return {'from': t['from'], 'to': t['to'], **kw}


def _line(d):
    return {'localDate': d, 'inTime': '09:30', 'outTime': '17:30', 'inNote': 'forgot', 'outNote': 'forgot'}


def _outbox(user_id, template):
    return rows('SELECT channel, to_email, title FROM notification_outbox WHERE user_id = %s AND template = %s ORDER BY channel',
                [user_id, template])


def test_notify_all_employees_once_a_day_with_e_mail_only_to_an_address(demo, team):
    hr = team['hr'].user
    r = tools.nudge(hr, {'target': 'employees', 'all': True, **_period(team)})
    assert r == {'sent': 2, 'alreadyToday': 0, 'noSignIn': 0, 'emails': 1}
    sita = _outbox(team['sita'].user_id, 'attendance.nudge')
    assert [x['channel'] for x in sita] == ['email', 'in_app', 'push'] and sita[0]['to_email'] == 'sita.sharma@mail-nepal.net'
    assert [x['channel'] for x in _outbox(team['ram'].user_id, 'attendance.nudge')] == ['in_app', 'push']
    # at most once a day: everyone is skipped now, the one-person button too
    assert tools.nudge(hr, {'target': 'employees', 'all': True, **_period(team)}) == \
        {'sent': 0, 'alreadyToday': 2, 'noSignIn': 0, 'emails': 0}
    assert tools.nudge(hr, {'target': 'employee', 'employeeId': demo['sita'], **_period(team)}) == {'sent': 0, 'already': True}
    assert len(_outbox(team['sita'].user_id, 'attendance.nudge')) == 3


def test_notify_all_employees_by_a_manager_reaches_the_team_and_the_chosen_ones(demo, team):
    # a manager reminds the team, never themselves
    assert tools.nudge(team['ram'].user, {'target': 'employees', 'all': True, **_period(team)})['sent'] == 1
    assert _outbox(team['ram'].user_id, 'attendance.nudge') == []
    # HR picks people: only Ram is left to send to today
    assert tools.nudge(team['hr'].user, {'target': 'employees', 'employeeIds': [demo['ram']], **_period(team)})['sent'] == 1
    with pytest.raises(ValidationError):
        tools.nudge(team['hr'].user, {'target': 'employees', **_period(team)})
    with pytest.raises(ValidationError):
        tools.nudge(team['hr'].user, {'target': 'employees', 'all': True, 'employeeIds': [demo['ram']], **_period(team)})


def test_filters_narrow_both_lists(demo, team):
    execute("UPDATE employee SET job_level = 'Officer' WHERE id = %s", [demo['sita']])
    execute("UPDATE employee_assignment SET employment_type = 'casual' WHERE employee_id = %s", [demo['ram']])
    reg_services.create_request(team['sita'].user, {'lines': [_line(team['to'])], 'reason': 'device was down'})
    reg_services.create_request(team['ram'].user, {'lines': [_line(team['to'])], 'reason': 'device was down'})
    hr = team['hr'].user

    def people(**f):
        out = tools.issues(hr, _period(team, **f))
        return {r['empCode']: (len(r['absent']), len(r['pending'])) for r in out['rows']}, out['summary']
    every, s = people()
    assert every == {'E001': (1, 1), 'E002': (1, 1)} and s['pendingTime'] == 2
    assert people(level='Officer') == ({'E001': (1, 1)}, people(employeeId=demo['sita'])[1])
    assert people(employmentType='casual')[0] == {'E002': (1, 1)}
    assert people(branchId=demo['branch_id'])[0] == every
    assert people(branchId='00000000-0000-7000-8000-00000000beef')[0] == {}
    assert 'Officer' in tools.issues(hr, _period(team))['levels']
    # Notify All follows the filter
    assert tools.nudge(hr, {'target': 'employees', 'all': True, 'employmentType': 'casual', **_period(team)})['sent'] == 1
    assert _outbox(team['sita'].user_id, 'attendance.nudge') == []


def test_a_time_request_covers_every_day_of_its_lines(demo, team):
    out = reg_services.create_request(team['sita'].user, {'lines': [_line(team['from']), _line(team['to'])],
                                                          'reason': 'device was down'})
    row = next(r for r in tools.issues(team['hr'].user, _period(team))['rows'] if r['employeeId'] == demo['sita'])
    assert row['absent'] == []
    assert [(p['requestId'], p['from'], p['to']) for p in row['pending']] == [(out['id'], team['from'], team['to'])]


def test_the_step_is_the_one_approvals_shows_and_notify_all_managers_sends_one_message(demo, team):
    ApprovalFlow.objects.create(company_id=demo['company_id'], object_type='regularisation_request', name='Time',
                                steps=[{'role': 'manager'}, {'kind': 'role', 'role': 'hr'}])
    a = reg_services.create_request(team['sita'].user, {'lines': [_line(team['from'])], 'reason': 'device was down'})
    b = reg_services.create_request(team['sita'].user, {'lines': [_line(team['to'])], 'reason': 'device was down'})
    hr, ram = team['hr'].user, team['ram'].user

    def pending():
        return {p['requestId']: p for r in tools.issues(hr, _period(team))['rows'] for p in r['pending']}

    def card(login, request_id):
        return next(i for i in wf.inbox_for(login) if str(i['objectId']) == request_id)
    p = pending()
    for rid in (a['id'], b['id']):
        c = card(ram, rid)
        assert (p[rid]['step'], p[rid]['totalSteps']) == (c['step'], c['totalSteps']) == (0, 2)
        assert [w['userId'] for w in p[rid]['waitingOn']] == [str(team['ram'].user_id)]

    # Notify All Managers: Ram gets one message naming both requests, by push and in the app (no address)
    r = tools.nudge(hr, {'target': 'approvers', 'all': True, 'type': 'time', **_period(team)})
    assert r == {'sent': 1, 'alreadyToday': 0, 'noSignIn': 0, 'emails': 0}
    msgs = _outbox(team['ram'].user_id, 'attendance.nudge_approver')
    assert [m['channel'] for m in msgs] == ['in_app', 'push'] and msgs[0]['title'] == '2 requests are waiting for you'
    assert tools.nudge(hr, {'target': 'approvers', 'all': True, **_period(team)})['alreadyToday'] == 1
    inst = one('SELECT workflow_instance_id FROM regularisation_request WHERE id = %s', [a['id']])['workflow_instance_id']
    assert tools.nudge(hr, {'target': 'approver', 'instanceId': str(inst)}) == {'sent': 0, 'already': True}
    assert tools.nudge(hr, {'target': 'approvers', 'all': True, 'type': 'leave', **_period(team)})['sent'] == 0

    # Ram approves level one: the request now shows step 2 of 2, as HR's card does
    wf.decide(ram, str(inst), 'approve')
    assert (pending()[a['id']]['step'], card(hr, a['id'])['step']) == (1, 1)
