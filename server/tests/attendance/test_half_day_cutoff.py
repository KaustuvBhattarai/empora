"""AT-2: half-day leave days are measured against the worked half, split at the shift's half-day leave cut-off
(RigoHR Office Time "Half day leave cut-off"; 13:00 on HKU's Regular shift). The demo GEN shift is 10:00-18:00, grace
15 min, so without a cut-off it splits at 14:00."""
from decimal import Decimal

import pytest

from empora.attendance import api
from empora.core.errors import BadRequestError
from empora.payroll.runs import _attendance
from empora.shifts import services as shifts
from tests.core.punches import insert_punch
from tests.support.sql import execute, one

D = '2026-09-23'  # a Wednesday


@pytest.fixture
def hr(login_as):
    return login_as(['hr']).user


def _half_day_leave(demo, half, paid=True, d=D):
    lt = one("SELECT id FROM leave_type WHERE company_id = %s AND paid = %s ORDER BY code LIMIT 1", [demo['company_id'], paid])
    execute("""INSERT INTO leave_request (employee_id, leave_type_id, from_date, to_date, days_requested, half_day, status,
                                          decided_at)
               VALUES (%s, %s, %s, %s, 0.5, %s, 'approved', now())""", [demo['sita'], lt['id'], d, d, half])


def recompute(user, emp, d=D):
    return api.recompute(user, {'employeeId': emp, 'localDate': d})['day']


def test_first_half_leave_is_late_only_after_the_cutoff(demo, hr):
    _half_day_leave(demo, 'first_half')
    insert_punch(demo['sita'], D, '14:10')
    insert_punch(demo['sita'], D, '18:00')
    day = recompute(hr, demo['sita'])
    # Middle of 10:00-18:00 is 14:00; 14:10 is inside the 15 min grace.
    assert day['status'] == 'HalfDayLeave'
    assert day['lateMin'] == 0
    assert _attendance(demo['sita'], D, D)['lop'] == 0

    shifts.update_shift(hr, demo['shift_id'], {'halfDayCutoff': '13:00', 'from': D})
    day = recompute(hr, demo['sita'])
    assert day['lateMin'] == 55  # 14:10 - (13:00 + 15 min)
    assert day['status'] == 'HalfDayLeave'


def test_second_half_leave_leaving_at_the_cutoff_is_not_early(demo, hr):
    shifts.update_shift(hr, demo['shift_id'], {'halfDayCutoff': '13:00', 'from': D})
    _half_day_leave(demo, 'second_half')
    insert_punch(demo['sita'], D, '10:00')
    insert_punch(demo['sita'], D, '13:00')
    day = recompute(hr, demo['sita'])
    assert day['status'] == 'HalfDayLeave'
    assert day['earlyMin'] == 0
    assert {'kind': 'EarlyOut', 'minutes': 300} not in day['flags']


def test_half_day_leave_with_no_punches_is_absent_for_half_a_day(demo, hr):
    _half_day_leave(demo, 'first_half')
    day = recompute(hr, demo['sita'])
    assert day['status'] == 'Absent'
    assert {'kind': 'HalfDayLeave', 'half': 'first_half'} in day['flags']
    assert _attendance(demo['sita'], D, D)['lop'] == Decimal('0.5')


def test_other_days_keep_their_inputs_hash(demo, hr):
    insert_punch(demo['sita'], D, '10:00')
    insert_punch(demo['sita'], D, '18:00')
    before = recompute(hr, demo['sita'])
    shifts.update_shift(hr, demo['shift_id'], {'halfDayCutoff': '13:00', 'from': D})
    assert recompute(hr, demo['sita'])['inputsHash'] == before['inputsHash']


def test_cutoff_must_fall_inside_the_shift(demo, hr):
    with pytest.raises(BadRequestError, match='inside the shift'):
        shifts.update_shift(hr, demo['shift_id'], {'halfDayCutoff': '19:00'})
    with pytest.raises(BadRequestError, match='inside the shift'):
        shifts.update_shift(hr, demo['shift_id'], {'halfDayCutoff': '10:00'})
    night = shifts.create_shift(hr, {'code': 'NIGHT', 'nameEn': 'Night Shift', 'start': '22:00', 'end': '06:00',
                                     'halfDayCutoff': '02:00'})
    row = shifts.get_shift(hr, night['id'])
    assert (row['half_day_cutoff'], row['half_day_cutoff_in_use']) == ('02:00', '02:00')


def test_the_shift_row_shows_the_cutoff_in_use(demo, hr):
    row = shifts.get_shift(hr, demo['shift_id'])
    assert (row['half_day_cutoff'], row['half_day_cutoff_in_use']) == (None, '14:00')
    shifts.update_shift(hr, demo['shift_id'], {'halfDayCutoff': '13:00'})
    row = shifts.get_shift(hr, demo['shift_id'])
    assert (row['half_day_cutoff'], row['half_day_cutoff_in_use']) == ('13:00', '13:00')
    shifts.update_shift(hr, demo['shift_id'], {'halfDayCutoff': None})
    assert shifts.get_shift(hr, demo['shift_id'])['half_day_cutoff'] is None


def test_the_settings_preview_measures_half_days_the_same_way(demo, hr):
    from empora.company_settings.service import preview_attendance
    _half_day_leave(demo, 'first_half')
    insert_punch(demo['sita'], D, '14:10')
    insert_punch(demo['sita'], D, '18:00')
    recompute(hr, demo['sita'])
    out = preview_attendance(hr, {'policy': {}, 'from': D, 'to': D, 'employeeIds': [demo['sita']]})
    assert out['proposed']['late'] == 0
    assert out['proposed']['halfDay'] == 0
