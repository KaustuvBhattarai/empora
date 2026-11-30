"""AT-15, RigoHR's Overnight Attendance Check: the three-day view, moving a punch to the day before, Edited, locks."""
from __future__ import annotations

import pytest

from engines.attendance import Punch
from empora.attendance import overnight
from empora.attendance.service import lock_attendance, recompute_day
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError, ValidationError
from tests.core.punches import insert_punch
from tests.support.sql import execute, one

NIGHT, MORNING = '2026-09-21', '2026-09-22'      # a Monday night on the 10:00-18:00 shift, and the Tuesday morning


@pytest.fixture
def night(demo, login_as):
    """Sita worked the Monday night: in at 21:55, out at 06:10 the next morning, outside both days' windows."""
    ids = {'in': insert_punch(demo['sita'], NIGHT, '21:55'), 'out': insert_punch(demo['sita'], MORNING, '06:10')}
    for d in (NIGHT, MORNING):
        recompute_day(demo['sita'], d)
    return {**ids, 'hr': login_as(['hr']), 'sita': login_as(['employee'], demo['sita'])}


def _row(user, **q):
    return {r['date']: r for r in overnight.check(user, q)['rows']}


def test_the_three_day_view_and_moving_the_morning_punch_to_the_night_before(demo, night):
    hr = night['hr'].user
    row = _row(hr, date=NIGHT)[NIGHT]
    assert (row['empCode'], row['status'], row['state']) == ('E001', 'Incomplete', 'time_issue')
    assert [p['time'] for p in row['previous']] == [] and [p['time'] for p in row['this']] == ['21:55']
    assert [(p['id'], p['time']) for p in row['next']] == [(night['out'], '06:10')]
    assert _row(hr, date=NIGHT, state='edited') == {}

    out = overnight.move(hr, night['out'], {'localDate': NIGHT, 'direction': 'out', 'reason': 'night duty'})
    assert out['dates'] == ['2026-09-21', '2026-09-22']
    rows = _row(hr, employeeId=demo['sita'], **{'from': NIGHT, 'to': MORNING})
    assert (rows[NIGHT]['status'], rows[NIGHT]['state']) == ('Present', 'edited')
    assert rows[MORNING]['state'] == 'edited'
    moved = rows[NIGHT]['next'][0]
    assert (moved['id'], moved['time'], moved['direction'], moved['movedTo']) == (out['punchId'], '06:10', 'out', NIGHT)
    day = one("SELECT worked_min, last_out IS NOT NULL AS has_out FROM attendance_day WHERE employee_id = %s AND local_date = %s "
              'ORDER BY version DESC LIMIT 1', [demo['sita'], NIGHT])
    assert day == {'worked_min': day['worked_min'], 'has_out': True} and day['worked_min'] > 400
    assert set(_row(hr, date=NIGHT, state='edited')) == {NIGHT}

    # the audit keeps before and after; the old punch is superseded and cannot move again
    a = one("SELECT before, after FROM audit_log WHERE action = 'move_punch' ORDER BY id DESC LIMIT 1")
    assert a['before']['punchId'] == night['out'] and a['before']['localDate'] == MORNING
    assert (a['after']['punchId'], a['after']['localDate'], a['after']['direction'], a['after']['reason']) == \
        (out['punchId'], NIGHT, 'out', 'night duty')
    with pytest.raises(ConflictError):
        overnight.move(hr, night['out'], {'localDate': NIGHT, 'direction': 'out', 'reason': 'again'})

    # and back: This day check-in of the morning
    overnight.move(hr, out['punchId'], {'localDate': MORNING, 'direction': 'in', 'reason': 'was the morning'})
    assert _row(hr, employeeId=demo['sita'], **{'from': NIGHT, 'to': NIGHT})[NIGHT]['status'] == 'Incomplete'


def test_moves_are_limited_to_the_day_or_the_day_before_and_refuse_locked_days(demo, night):
    hr = night['hr'].user
    with pytest.raises(BadRequestError):
        overnight.move(hr, night['out'], {'localDate': '2026-09-19', 'direction': 'out', 'reason': 'too far'})
    with pytest.raises(ValidationError):
        overnight.move(hr, night['out'], {'localDate': NIGHT, 'direction': 'unknown', 'reason': 'no'})
    with pytest.raises(NotFoundError):
        overnight.move(hr, '00000000-0000-7000-8000-00000000dead', {'localDate': NIGHT, 'direction': 'out', 'reason': 'x y z'})
    with pytest.raises(ForbiddenError):
        overnight.move(night['sita'].user, night['out'], {'localDate': NIGHT, 'direction': 'out', 'reason': 'mine'})
    with pytest.raises(ForbiddenError):
        overnight.check(night['sita'].user, {'date': NIGHT})
    with pytest.raises(ValidationError):
        overnight.check(hr, {'employeeId': demo['sita'], 'from': '2026-07-01', 'to': '2026-09-30'})
    lock_attendance(demo['company_id'], '2026-09-01', '2026-09-30')
    with pytest.raises(ConflictError, match='locked'):
        overnight.move(hr, night['out'], {'localDate': NIGHT, 'direction': 'out', 'reason': 'night duty'})
    assert one("SELECT count(*)::int AS n FROM punch_event WHERE supersedes_id = %s", [night['out']])['n'] == 0


def test_an_assigned_day_decides_where_a_punch_belongs_and_other_hashes_stay():
    from tests.engines.attendance.test_compute_day import GENERAL, punch, run
    plain = punch(NIGHT, '09:30')
    fields = {k: getattr(plain, k) for k in ('id', 'at', 'direction', 'verify_mode', 'source')}
    # no assigned day: the hash is the one stored before days could be assigned
    assert run(GENERAL, [plain]).inputs_hash == run(GENERAL, [Punch(**fields, day=None)]).inputs_hash
    here = run(GENERAL, [Punch(**fields, day=NIGHT)])
    assert here.first_in_ms == plain.at and here.inputs_hash != run(GENERAL, [plain]).inputs_hash
    assert run(GENERAL, [Punch(**fields, day=MORNING)]).first_in_ms is None
    # a punch outside every window belongs to the day it is assigned to
    late = punch(MORNING, '06:10')
    assert run(GENERAL, [late]).last_out_ms is None
    assert run(GENERAL, [punch(NIGHT, '21:55'), Punch(**{**fields, 'at': late.at, 'direction': 'out'}, day=NIGHT)]).last_out_ms == late.at


def test_the_page_lists_night_shifts_on_the_date(demo, login_as):
    shift = one("""INSERT INTO shift (company_id, code, name_en, start_time, end_time) VALUES (%s, 'NIGHT', 'Night Shift',
                   '22:00', '06:00') RETURNING id""", [demo['company_id']])['id']
    execute('INSERT INTO roster (employee_id, local_date, shift_id) VALUES (%s, %s, %s)', [demo['ram'], NIGHT, shift])
    insert_punch(demo['ram'], NIGHT, '21:58')
    insert_punch(demo['ram'], MORNING, '06:02')
    recompute_day(demo['ram'], NIGHT)
    recompute_day(demo['sita'], NIGHT)                  # an ordinary absent day: not listed
    rows = overnight.check(login_as(['hr']).user, {'date': NIGHT})['rows']
    assert [(r['empCode'], r['status'], r['state'], r['shift']['overnight']) for r in rows] == [('E002', 'Present', None, True)]
    assert [p['time'] for p in rows[0]['next']] == ['06:02']
