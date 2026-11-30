"""
SEC-A-10: nobody rosters themselves. A day rostered off is never loss of pay, so a manager (or an HR or attendance
user with an employee record) who could edit their own row could turn their own absences into paid days off. Their
manager or HR changes it instead. Clearing a cell also respects payroll's lock, like saving one always did.

Every test here fails on the code before the fix.
"""
from __future__ import annotations

import pytest

from empora.core.errors import ConflictError, ForbiddenError
from empora.shifts import services as svc
from tests.support.sql import execute, one, rows


def _lock(employee_id: str, day: str) -> None:
    execute("""INSERT INTO attendance_day (employee_id, local_date, version, status, inputs_hash, locked_at)
               VALUES (%s, %s, 1, 'Present', 'h', now())""", [employee_id, day])


@pytest.fixture
def team(demo, login_as):
    """Ram manages Sita; HR has no employee record; an HR user and an administrator who are employees themselves."""
    execute('UPDATE employee_assignment SET manager_id = %s WHERE employee_id = %s', [demo['ram'], demo['sita']])
    me = one("INSERT INTO employee (company_id, emp_code, name_en) VALUES (%s, 'E950', 'Hari HR') RETURNING id", [demo['company_id']])
    execute("INSERT INTO employee_assignment (employee_id, valid, employment_type) VALUES (%s, daterange('2026-01-01', NULL), 'regular')",
            [me['id']])
    boss = one("INSERT INTO employee (company_id, emp_code, name_en) VALUES (%s, 'E951', 'Asha Admin') RETURNING id", [demo['company_id']])
    execute("INSERT INTO employee_assignment (employee_id, valid, employment_type) VALUES (%s, daterange('2026-01-01', NULL), 'regular')",
            [boss['id']])
    return {**demo, 'hr': login_as(['hr']).user, 'mgr': login_as(['manager'], demo['ram']).user,
            'hr_emp': str(me['id']), 'hr_self': login_as(['hr'], str(me['id'])).user,
            'admin_emp': str(boss['id']), 'admin_self': login_as(['admin'], str(boss['id'])).user}


def test_a_manager_cannot_roster_their_own_day_off(team):
    with pytest.raises(ForbiddenError) as e:
        svc.save_roster(team['mgr'], {'rows': [{'employeeId': team['ram'], 'localDate': '2026-11-02', 'shiftId': None}]})
    assert e.value.status == 403 and e.value.message == svc.OWN_ROSTER
    # All or nothing: a body that also holds a report's row changes nothing.
    with pytest.raises(ForbiddenError):
        svc.save_roster(team['mgr'], {'rows': [{'employeeId': team['sita'], 'localDate': '2026-11-02', 'shiftId': team['shift_id']},
                                               {'employeeId': team['ram'], 'localDate': '2026-11-02', 'shiftId': None}]})
    assert rows('SELECT 1 FROM roster WHERE employee_id IN (%s, %s)', [team['ram'], team['sita']]) == []
    # The report's row alone is still theirs to set.
    assert svc.save_roster(team['mgr'], {'rows': [{'employeeId': team['sita'], 'localDate': '2026-11-02',
                                                    'shiftId': team['shift_id']}]}) == {'upserted': 1}


@pytest.mark.parametrize('who', ['hr_self', 'admin_self'])
def test_hr_and_administrators_cannot_roster_themselves_either(team, who):
    user, emp = team[who], team[who.replace('_self', '_emp')]
    with pytest.raises(ForbiddenError) as e:
        svc.save_roster(user, {'rows': [{'employeeId': emp, 'localDate': '2026-11-03', 'shiftId': None}]})
    assert e.value.message == svc.OWN_ROSTER
    with pytest.raises(ForbiddenError):
        svc.assign_shift(user, {'employeeId': emp, 'shiftId': team['shift_id'], 'from': '2026-11-01'})
    assert rows('SELECT 1 FROM roster WHERE employee_id = %s', [emp]) == []
    # Somebody else's row is fine.
    assert svc.save_roster(user, {'rows': [{'employeeId': team['sita'], 'localDate': '2026-11-03', 'shiftId': None}]}) == {'upserted': 1}


def test_clearing_a_cell_is_refused_on_your_own_row_and_on_a_locked_day(team):
    execute('INSERT INTO roster (employee_id, local_date, shift_id) VALUES (%s, %s, NULL), (%s, %s, NULL)',
            [team['ram'], '2026-11-04', team['sita'], '2026-11-05'])
    with pytest.raises(ForbiddenError) as e:
        svc.clear_roster(team['mgr'], {'employeeId': team['ram'], 'localDate': '2026-11-04'})
    assert e.value.message == svc.OWN_ROSTER
    _lock(team['sita'], '2026-11-05')
    with pytest.raises(ConflictError) as e:
        svc.clear_roster(team['hr'], {'employeeId': team['sita'], 'localDate': '2026-11-05'})
    assert e.value.status == 409 and e.value.message == 'attendance for 2026-11-05 is locked by payroll'
    assert len(rows('SELECT 1 FROM roster WHERE employee_id IN (%s, %s)', [team['ram'], team['sita']])) == 2


def test_copy_last_week_never_copies_your_own_row(team):
    # Last week (rostered by someone else): a day off for Hari (HR) and for Sita.
    execute('INSERT INTO roster (employee_id, local_date, shift_id) VALUES (%s, %s, NULL), (%s, %s, NULL)',
            [team['hr_emp'], '2026-11-03', team['sita'], '2026-11-03'])
    assert svc.copy_week(team['hr_self'], {'weekStart': '2026-11-08'}) == {'copied': 1, 'skippedLocked': 0}
    got = rows("SELECT employee_id FROM roster WHERE local_date = '2026-11-10'")
    assert [str(r['employee_id']) for r in got] == [team['sita']]
