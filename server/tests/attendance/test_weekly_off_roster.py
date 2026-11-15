"""Weekly off from the roster (05 §1.2 #11, §6.2 #11): the roster moves the weekly off, an "Off" cell is a weekly off
(not an off-shift day), and work rostered on the usual day off is an ordinary working day, not all overtime. A day with
no shift at all keeps its classification (the payroll agent owns that path)."""
from __future__ import annotations

from django.test import Client

from engines.attendance import DEFAULT_POLICY, ComputeDayInput, DayContext, compute_day

from hajiri.attendance.service import recompute_day
from hajiri.attendance.weekly_off import NOT_ROSTERED, is_weekly_off, weekly_offs
from hajiri.db.models import Employee, OtSlip, Roster, ShiftAssignment
from hajiri.leave.service import get_employee_lite, working_days_between
from tests.core.punches import insert_punch

SATURDAY, TUESDAY, MONDAY = '2026-09-19', '2026-09-15', '2026-09-14'
GEN = '00000000-0000-7000-8000-000000000003'


def test_the_one_resolution_rule():
    assert is_weekly_off(SATURDAY, [6]) is True and is_weekly_off(TUESDAY, [6]) is False
    assert is_weekly_off(SATURDAY, [6], GEN) is False          # a rostered shift on the usual day off: working
    assert is_weekly_off(TUESDAY, [6], None) is True            # a roster "Off" cell: weekly off
    assert is_weekly_off(TUESDAY, [6], NOT_ROSTERED) is False
    assert is_weekly_off(MONDAY, []) is False


def test_a_roster_off_cell_is_a_weekly_off_and_work_on_it_is_off_day_work(demo):
    sita = demo['sita']
    Roster.objects.create(employee_id=sita, local_date=TUESDAY, shift_id=None)
    day = recompute_day(sita, TUESDAY).day
    assert day.status == 'WeeklyOff' and day.ot.day_type == 'weekly_off'
    # Called in on the rostered day off: measured with the regular shift, counted as off-day work.
    insert_punch(sita, TUESDAY, '10:00')
    insert_punch(sita, TUESDAY, '14:00')
    day = recompute_day(sita, TUESDAY).day
    assert day.status == 'WeeklyOff' and day.worked_min == 240
    assert 'HolidayWork' in [f.kind for f in day.flags]


def test_a_roster_off_cell_without_any_regular_shift_is_still_a_weekly_off(demo):
    sita = demo['sita']
    ShiftAssignment.objects.filter(employee_id=sita).delete()
    Roster.objects.create(employee_id=sita, local_date=TUESDAY, shift_id=None)
    insert_punch(sita, TUESDAY, '10:00')
    day = recompute_day(sita, TUESDAY).day
    assert day.status == 'WeeklyOff' and day.worked_min == 0
    assert [(f.kind, f.count) for f in day.flags] == [('OffDayPunches', 1)]
    # A day with no shift and no roster row keeps the no-shift classification (not this module's path): a working day
    # with nothing scheduled is Unscheduled (SEC-C-05, payroll).
    assert recompute_day(sita, MONDAY).day.status == 'Unscheduled'


def test_work_rostered_on_the_usual_day_off_is_an_ordinary_working_day(demo):
    ram = demo['ram']
    # Before: Saturday is Ram's weekly off, so every minute worked is overtime at the off-day rate.
    insert_punch(ram, SATURDAY, '10:00', '2')
    insert_punch(ram, SATURDAY, '18:30', '2')
    before = recompute_day(ram, SATURDAY).day
    assert before.status == 'WeeklyOff' and before.ot.day_type == 'weekly_off'
    # Rostered to work that Saturday (and off on Tuesday instead): a working day, overtime only past the shift.
    Roster.objects.bulk_create([Roster(employee_id=ram, local_date=SATURDAY, shift_id=GEN),
                                Roster(employee_id=ram, local_date=TUESDAY, shift_id=None)])
    after = recompute_day(ram, SATURDAY).day
    assert after.status == 'Present' and after.ot.day_type == 'working'
    assert 'HolidayWork' not in [f.kind for f in after.flags]
    assert recompute_day(ram, TUESDAY).day.status == 'WeeklyOff'
    # Not turning up on a rostered Saturday is an absence like any working day.
    sita = demo['sita']
    Roster.objects.create(employee_id=sita, local_date=SATURDAY, shift_id=GEN)
    assert recompute_day(sita, SATURDAY).day.status == 'Absent'
    assert not OtSlip.objects.filter(employee_id=sita, local_date=SATURDAY).exists()


def test_rest_day_input_is_left_out_of_the_hash_when_unused():
    base = dict(holiday=False, weekly_off=True, leave='none', wfh=False, ot_eligible=True, ot_preapproved_min=None,
                ot_minutes_this_week=0)
    plain = compute_day(ComputeDayInput(employee_id='e', local_date=TUESDAY, shift=None, punches=(),
                                        ctx=DayContext(**base), policy=DEFAULT_POLICY))
    rest = compute_day(ComputeDayInput(employee_id='e', local_date=TUESDAY, shift=None, punches=(),
                                       ctx=DayContext(**base, rest_day=True), policy=DEFAULT_POLICY))
    assert plain.status == 'OffShift' and rest.status == 'WeeklyOff'
    assert 'restDay' not in DayContext(**base).to_dict() and DayContext(**base, rest_day=True).to_dict()['restDay'] is True
    assert plain.inputs_hash != rest.inputs_hash


def test_calendar_and_leave_counting_follow_the_roster(demo, login_as):
    sita = demo['sita']
    Roster.objects.bulk_create([Roster(employee_id=sita, local_date=SATURDAY, shift_id=GEN),
                                Roster(employee_id=sita, local_date=TUESDAY, shift_id=None)])
    hr = login_as(['hr'])
    r = Client().get('/api/v1/shifts/calendar', {'from': MONDAY, 'to': '2026-09-20', 'employeeId': sita},
                     HTTP_AUTHORIZATION=f'Bearer {hr.token}').json()
    off = {d['date']: d['weeklyOff'] for d in r['days']}
    assert off == {MONDAY: False, TUESDAY: True, '2026-09-16': False, '2026-09-17': False, '2026-09-18': False,
                   SATURDAY: False, '2026-09-20': False}
    assert r['weeklyOffDays'] == [6]
    # The company calendar shades the weekdays that are off for everyone it covers.
    Employee.objects.filter(pk=demo['ram']).update(weekly_off_days=[0, 6])
    company = Client().get('/api/v1/shifts/calendar', {'from': MONDAY, 'to': '2026-09-20'},
                           HTTP_AUTHORIZATION=f'Bearer {hr.token}').json()
    assert company['weeklyOffDays'] == [6]
    assert [d['date'] for d in company['days'] if d['weeklyOff']] == [SATURDAY]
    # Leave over the week: the rostered Saturday is a working day the leave covers, the rostered-off Tuesday is not.
    working, non_working = working_days_between(get_employee_lite(sita), MONDAY, '2026-09-20')
    assert TUESDAY in non_working and SATURDAY in working
    assert len(working) == 6
    assert weekly_offs([sita], [TUESDAY, SATURDAY]) == {(sita, TUESDAY): True, (sita, SATURDAY): False}
