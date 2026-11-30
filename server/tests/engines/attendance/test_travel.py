"""AT-1: a working day of an approved trip counts as attendance (RigoHR's Daily Attendance status "Travel")."""
import itertools

from engines.attendance import DEFAULT_POLICY, ComputeDayInput, DayContext, Flag, Punch, Shift, compute_day, local_time_ms

D = '2026-11-23'  # Monday
TRIP = '01900000-0000-7000-8000-0000000000aa'

# HKU's Regular shift as Rigo has it: 09:30-17:30.
SHIFT = Shift(
    code='REGULAR', start='09:30', end='17:30', grace_in_min=15, grace_out_min=0, early_in_window_min=60,
    late_out_window_min=120, break_minutes=45, half_day_threshold_min=240, absent_threshold_min=120,
    pairing_mode='alternating', rounding_min=0, rounding_direction='nearest',
)

_seq = itertools.count(1)


def punch(hhmm: str) -> Punch:
    return Punch(f't{next(_seq)}', local_time_ms(D, hhmm), 'unknown', 'fingerprint', 'zkteco')


def ctx(trip=TRIP, **over) -> DayContext:
    base = dict(holiday=False, weekly_off=False, leave='none', wfh=False, ot_eligible=True, ot_preapproved_min=None,
                ot_minutes_this_week=0, on_travel=trip)
    return DayContext(**{**base, **over})


def run(punches, c):
    return compute_day(ComputeDayInput('E1', D, SHIFT, tuple(punches), c, DEFAULT_POLICY))


def test_a_trip_day_without_punches_is_travel_not_absent():
    day = run([], ctx())
    assert day.status == 'Travel'
    assert Flag('Travel', trip_id=TRIP) in day.flags
    assert run([], ctx(trip=None)).status == 'Absent'


def test_punching_on_a_trip_day_keeps_the_worked_status_with_the_travel_flag():
    day = run([punch('09:30'), punch('17:30')], ctx())
    assert day.status == 'Present'
    assert Flag('Travel', trip_id=TRIP) in day.flags
    late = run([punch('10:00'), punch('17:30')], ctx())
    assert late.status == 'Present' and late.late_min == 15


def test_a_single_punch_or_a_short_visit_on_a_trip_day_is_travel():
    assert run([punch('09:30')], ctx()).status == 'Travel'                         # Incomplete otherwise
    assert run([punch('09:30'), punch('10:00')], ctx()).status == 'Travel'         # Absent otherwise (30 min)


def test_days_off_and_full_leave_keep_their_status():
    off = run([], ctx(weekly_off=True))
    assert off.status == 'WeeklyOff' and not any(f.kind == 'Travel' for f in off.flags)
    assert run([], ctx(holiday=True)).status == 'Holiday'
    assert run([], ctx(leave='full')).status == 'OnLeave'


def test_half_day_leave_on_a_trip_day_is_travel_with_both_flags():
    day = run([], ctx(leave='first_half'))
    assert day.status == 'Travel'
    assert Flag('HalfDayLeave', half='first_half') in day.flags and Flag('Travel', trip_id=TRIP) in day.flags


def test_the_trip_is_only_in_the_hash_when_set():
    ps = [punch('09:30'), punch('17:30')]
    a = run(ps, ctx(trip=None))
    b = run(ps, DayContext(holiday=False, weekly_off=False, leave='none', wfh=False, ot_eligible=True,
                           ot_preapproved_min=None, ot_minutes_this_week=0))
    assert a.inputs_hash == b.inputs_hash
    assert run(ps, ctx()).inputs_hash != a.inputs_hash
    assert 'onTravel' in ctx().to_dict() and 'onTravel' not in ctx(trip=None).to_dict()
    assert DayContext.from_dict(ctx().to_dict()) == ctx()
