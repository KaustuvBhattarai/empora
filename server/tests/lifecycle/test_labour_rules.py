"""
The Labour Act 2074 in leaving (hajiri.people.labour): the notice a resignation or termination needs by length of
service (Sec 144), and the fifteen days an employer has to accept a resignation, after which it counts as accepted
(Sec 141(3)); a last working day that has already passed is left to HR (Sec 141(5)).
"""
from datetime import timedelta

import pytest

from hajiri.core.clock import npt_today
from hajiri.core.errors import ConflictError
from hajiri.lifecycle import api
from hajiri.lifecycle.service import lifecycle_daily
from hajiri.workflow import services as wf
from tests.people.conftest import build_world
from tests.support.labour import withdraw_labour_rules
from tests.support.sql import execute, one, rows
from tests.web.factories import set_safeguards


def plus(n: int) -> str:
    return (npt_today() + timedelta(days=n)).isoformat()


@pytest.fixture
def world(db):
    return build_world(join_days_ago=200)       # seeds the company defaults, the Labour Act rules approved among them


def _item(user, object_id):
    return next((i for i in wf.inbox_for(user) if i['objectId'] == str(object_id)), None)


def _submitted(exit_id: str, days_ago: int, **extra) -> None:
    sets = ', '.join(['submitted_on = %s', *[f'{k} = %s' for k in extra]])
    execute(f'UPDATE employee_exit SET {sets} WHERE id = %s', [plus(-days_ago), *extra.values(), exit_id])


@pytest.mark.parametrize('days_ago, days', [(20, 1), (200, 7), (800, 30)])
def test_a_resignation_records_the_notice_the_act_asks_for_the_length_of_service(world, days_ago, days):
    w = world
    execute('UPDATE employee SET join_date = %s WHERE id = %s', [plus(-days_ago), w.sita_id])
    assert api.my_exits(w.sita)['notice']['days'] == days
    r = api.resign(w.sita, {'proposedLastWorkingDay': plus(3)})
    assert (r['noticeDays'], r['shortfallDays']) == (days, max(0, days - 3))
    assert one('SELECT notice_days FROM employee_exit WHERE id = %s', [r['id']])['notice_days'] == days


def test_a_resignation_not_answered_in_fifteen_days_is_accepted_by_law(world):
    w = world
    r = api.resign(w.sita, {'proposedLastWorkingDay': plus(30)})
    _submitted(r['id'], 15)                     # the fifteenth day: still the approvers' to answer
    assert lifecycle_daily()['resignationsAccepted'] == 0
    _submitted(r['id'], 16)
    assert lifecycle_daily()['resignationsAccepted'] == 1
    x = one('SELECT status, accepted_lwd FROM employee_exit WHERE id = %s', [r['id']])
    assert x['status'] == 'accepted' and x['accepted_lwd'].isoformat() == plus(30)
    assert one('SELECT exit_date FROM employee WHERE id = %s', [w.sita_id])['exit_date'].isoformat() == plus(30)
    inst = one("SELECT id, state, routing FROM workflow_instance WHERE object_type = 'resignation' AND object_id = %s", [r['id']])
    assert inst['state'] == 'approved'
    assert inst['routing'][-1]['notes'] == [f'Accepted by law on {plus(0)}: not accepted within 15 days (Labour Act 2074 Sec 141(3))']
    assert rows('SELECT 1 FROM approval_action WHERE instance_id = %s', [inst['id']]) == []     # no person decided it
    trail = one("SELECT actor_id, after FROM audit_log WHERE table_name = 'employee_exit' AND action = 'deemed_accept' AND row_id = %s",
                [r['id']])
    assert trail['actor_id'] is None and trail['after']['rule'] == 'Labour Act 2074 Sec 141(3)'
    assert rows("SELECT 1 FROM notification_outbox WHERE template = 'lifecycle.resignation.deemed' AND user_id = %s", [w.hr.id])
    assert rows("SELECT 1 FROM notification_outbox WHERE template = 'lifecycle.exit.accepted' AND user_id = %s", [w.sita.id])
    assert _item(w.ram, r['id']) is None
    assert lifecycle_daily()['resignationsAccepted'] == 0


def test_after_the_fifteen_days_a_resignation_can_be_accepted_but_not_rejected(world):
    w = world
    r = api.resign(w.sita, {'proposedLastWorkingDay': plus(30)})
    _submitted(r['id'], 16)
    item = _item(w.ram, r['id'])
    with pytest.raises(ConflictError, match=r'counts as accepted since .* \(Labour Act 2074 Sec 141\(3\)\)'):
        wf.decide(w.ram, item['instanceId'], 'reject', reason='Please stay')
    assert one('SELECT status FROM employee_exit WHERE id = %s', [r['id']])['status'] == 'pending'
    assert wf.decide(w.ram, item['instanceId'], 'approve') == 'pending'
    assert wf.decide(w.hr, _item(w.hr, r['id'])['instanceId'], 'approve') == 'approved'
    assert one('SELECT status FROM employee_exit WHERE id = %s', [r['id']])['status'] == 'accepted'


def test_when_the_last_working_day_has_passed_hr_records_what_happened(world):
    w = world
    r = api.resign(w.sita, {'proposedLastWorkingDay': plus(5)})
    _submitted(r['id'], 20, proposed_lwd=plus(-2))
    assert lifecycle_daily()['resignationsFlagged'] == 1
    lifecycle_daily()
    assert one('SELECT status FROM employee_exit WHERE id = %s', [r['id']])['status'] == 'pending'
    n = rows("SELECT body FROM notification_outbox WHERE template = 'lifecycle.resignation.deemed_flag' AND user_id = %s", [w.hr.id])
    assert len(n) == 1 and 'cancel it if they kept working (Sec 141(5))' in n[0]['body']


def test_approvers_are_reminded_three_days_before_and_on_the_fifteenth_day(world):
    w = world
    r = api.resign(w.sita, {'proposedLastWorkingDay': plus(30)})
    _submitted(r['id'], 12)
    assert lifecycle_daily()['resignationReminders'] == 1
    assert lifecycle_daily()['resignationReminders'] == 0
    _submitted(r['id'], 15)
    assert lifecycle_daily()['resignationReminders'] == 1
    titles = sorted(n['title'] for n in rows("SELECT title FROM notification_outbox WHERE template = 'lifecycle.resignation.accept_by' "
                                             "AND user_id = %s AND channel = 'in_app'", [w.ram.id]))
    assert len(titles) == 2 and "'s resignation by " in titles[0] and titles[1].endswith("'s resignation today")
    assert not rows("SELECT 1 FROM notification_outbox WHERE template = 'lifecycle.resignation.accept_by' AND user_id = %s", [w.sita.id])


def test_hr_sees_the_notice_a_termination_needs_and_it_is_recorded(world):
    w = world
    set_safeguards(w.company, maker_checker=True)
    # The peer joined on 2025-01-01: more than a year, so 30 days (Sec 144(1)(c)); 10 given.
    r = api.create_exit(w.hr, {'employeeId': w.peer_id, 'kind': 'termination', 'lastWorkingDay': plus(10)})
    assert r['pending'] is True and (r['notice']['requiredDays'], r['notice']['shortfallDays']) == (30, 20)
    changes = one('SELECT summary FROM profile_change_request WHERE id = %s', [r['requestId']])['summary']['changes']
    line = next(c for c in changes if c['field'] == 'notice')['to']
    assert line == ('10 days given; the Labour Act asks 30 for service of more than 1 year (Labour Act 2074 Sec 144(1)). 20 days '
                    'short: the remuneration for them is paid in lieu (144(2)), unless the employment ends for misconduct')
    inst = one("SELECT id FROM workflow_instance WHERE object_type = 'termination' AND object_id = %s", [r['requestId']])['id']
    assert wf.decide(w.hr2, str(inst), 'approve') == 'approved'
    x = one('SELECT id, notice_days FROM employee_exit WHERE employee_id = %s', [w.peer_id])
    assert x['notice_days'] == 30
    assert next(e for e in api.exits(w.hr) if e['id'] == str(x['id']))['notice_short_days'] == 20


def test_an_exit_the_notice_does_not_cover_carries_none(world):
    w = world
    r = api.create_exit(w.hr, {'employeeId': w.peer_id, 'kind': 'contract_end', 'lastWorkingDay': plus(3)})
    assert r['notice'] is None
    assert one('SELECT notice_days FROM employee_exit WHERE id = %s', [r['id']])['notice_days'] == 0


def test_until_the_rules_are_approved_a_resignation_keeps_the_companys_notice_and_waits_for_people(world):
    """An upgraded install before a platform administrator approves the proposals of migration 0022."""
    w = world
    withdraw_labour_rules()
    r = api.resign(w.sita, {'proposedLastWorkingDay': plus(10)})
    assert (r['noticeDays'], r['shortfallDays'], r['notice'], r['acceptBy']) == (30, 20, None, None)
    mine = api.my_exits(w.sita)
    assert mine['notice'] is None and mine['acceptWithinDays'] is None and mine['exits'][0]['accept_by'] is None
    assert _item(w.ram, r['id'])['summary']['detail'] == 'Notice short by 20 days'
    _submitted(r['id'], 40)
    out = lifecycle_daily()
    assert (out['resignationsAccepted'], out['resignationsFlagged'], out['resignationReminders']) == (0, 0, 0)
    wf.decide(w.ram, _item(w.ram, r['id'])['instanceId'], 'reject', reason='Please stay')
    assert one('SELECT status FROM employee_exit WHERE id = %s', [r['id']])['status'] == 'rejected'
