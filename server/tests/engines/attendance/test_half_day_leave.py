"""AT-2: a half-day leave day is measured against the worked half, split at the shift's half-day leave cut-off."""
import itertools
from dataclasses import replace

from engines.attendance import DEFAULT_POLICY, ComputeDayInput, DayContext, Flag, Punch, Shift, compute_day, local_time_ms

D = '2026-11-23'  # Monday

# The spec's shift: 09:30-17:30, grace 15, cut-off 13:30.
SHIFT = Shift(
    code='REG', start='09:30', end='17:30', grace_in_min=15, grace_out_min=15, early_in_window_min=60,
    late_out_window_min=120, break_minutes=0, half_day_threshold_min=240, absent_threshold_min=120,
    pairing_mode='alternating', rounding_min=0, rounding_direction='nearest',
)
# HKU's Regular shift as Rigo has it: 09:30-17:30 with the half-day leave cut-off at 13:00.
HKU_REGULAR = replace(SHIFT, code='REGULAR', grace_out_min=0, break_minutes=45)
NIGHT = replace(SHIFT, code='NIGHT', start='22:00', end='06:00')

_seq = itertools.count(1)


def punch(hhmm: str, day_offset: int = 0) -> Punch:
    return Punch(f'h{next(_seq)}', local_time_ms(D, hhmm, day_offset), 'unknown', 'fingerprint', 'zkteco')


def ctx(leave='none', cutoff=None, **over) -> DayContext:
    base = dict(holiday=False, weekly_off=False, leave=leave, wfh=False, ot_eligible=True, ot_preapproved_min=None,
                ot_minutes_this_week=0, half_day_cutoff=cutoff)
    return DayContext(**{**base, **over})


def run(shift, punches, c):
    return compute_day(ComputeDayInput('E1', D, shift, tuple(punches), c, DEFAULT_POLICY))


def test_first_half_leave_arrival_after_the_cutoff_within_grace_is_not_late():
    day = run(SHIFT, [punch('13:40'), punch('17:30')], ctx('first_half', '13:30'))
    assert day.late_min == 0
    assert day.status == 'HalfDayLeave'
    assert Flag('HalfDayLeave', half='first_half') in day.flags
    assert not any(f.kind == 'Late' for f in day.flags)


def test_first_half_leave_late_is_counted_from_the_cutoff():
    day = run(SHIFT, [punch('14:30'), punch('17:30')], ctx('first_half', '13:30'))
    assert day.late_min == 45
    assert Flag('Late', minutes=45) in day.flags
    assert day.status == 'HalfDayLeave'


def test_second_half_leave_leaving_at_the_cutoff_is_not_early():
    day = run(SHIFT, [punch('09:30'), punch('13:30')], ctx('second_half', '13:30'))
    assert day.early_min == 0
    assert day.status == 'HalfDayLeave'
    assert not any(f.kind == 'EarlyOut' for f in day.flags)


def test_second_half_leave_leaving_before_the_cutoff_is_early():
    day = run(SHIFT, [punch('09:30'), punch('12:45')], ctx('second_half', '13:30'))
    assert day.early_min == 30  # 13:30 - 15 min grace - 12:45


def test_the_leave_half_counts_toward_the_thresholds():
    # 3 h 50 min worked is under the 4 h half-day threshold, but the 4 h leave morning makes it a full day.
    day = run(SHIFT, [punch('13:40'), punch('17:30')], ctx('first_half', '13:30'))
    assert day.worked_min == 230
    assert day.status == 'HalfDayLeave'


def test_half_day_leave_with_no_punches_stays_absent():
    day = run(SHIFT, [], ctx('first_half', '13:30'))
    assert day.status == 'Absent'
    assert Flag('HalfDayLeave', half='first_half') in day.flags


def test_hku_regular_cutoff_at_13_00():
    morning_off = run(HKU_REGULAR, [punch('13:10'), punch('17:30')], ctx('first_half', '13:00'))
    assert (morning_off.status, morning_off.late_min) == ('HalfDayLeave', 0)
    afternoon_off = run(HKU_REGULAR, [punch('09:35'), punch('13:00')], ctx('second_half', '13:00'))
    assert (afternoon_off.status, afternoon_off.early_min) == ('HalfDayLeave', 0)


def test_without_a_cutoff_the_whole_shift_is_measured_as_before():
    # The recorded TS behaviour: no cut-off in the context keeps the day measured against the full shift.
    day = run(SHIFT, [punch('13:40'), punch('17:30')], ctx('first_half', None))
    assert day.late_min == 235
    assert day.status == 'HalfDay'


def test_the_cutoff_is_only_in_the_hash_when_set():
    ps = [punch('09:30'), punch('17:30')]
    a = run(SHIFT, ps, ctx())
    b = run(SHIFT, ps, DayContext(
        holiday=False, weekly_off=False, leave='none', wfh=False, ot_eligible=True, ot_preapproved_min=None,
        ot_minutes_this_week=0))
    assert a.inputs_hash == b.inputs_hash
    half = [punch('09:30'), punch('13:30')]
    c = run(SHIFT, half, ctx('second_half', '13:30'))
    d = run(SHIFT, half, ctx('second_half', '13:00'))
    assert c.inputs_hash != d.inputs_hash


def test_short_leave_on_top_of_a_half_day_leave():
    # Hourly leave 13:30-14:30 after a first-half leave: the arrival is expected at 14:30.
    from engines.attendance import ShortLeaveWindow
    c = replace(ctx('first_half', '13:30'), short_leave=(ShortLeaveWindow(from_='13:30', to='14:30'),))
    day = run(SHIFT, [punch('14:40'), punch('17:30')], c)
    assert day.late_min == 0
    assert Flag('ShortLeave', minutes=60) in day.flags
    assert day.status == 'HalfDayLeave'


def test_overnight_shift_cutoff_after_midnight():
    # 22:00-06:00 with the cut-off at 02:00 (next calendar day): a second-half leave may leave at 02:00.
    day = run(NIGHT, [punch('22:00'), punch('02:00', 1)], ctx('second_half', '02:00'))
    assert day.early_min == 0
    assert day.status == 'HalfDayLeave'
