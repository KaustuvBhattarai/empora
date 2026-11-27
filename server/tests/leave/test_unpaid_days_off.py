"""B8 (LV-2): a weekly off or holiday that an approved unpaid leave charged is a day of loss of pay, through the attendance
day's UnpaidDayOff flag that payroll counts; a day off the leave did not charge stays unpaid-free."""
from __future__ import annotations

from decimal import Decimal

from hajiri.attendance.repo import latest_days
from hajiri.attendance.service import date_range, recompute_day
from hajiri.db.models import AttendanceDay, ShiftAssignment, Shift
from hajiri.payroll.runs import LOSS_OF_PAY
from tests.support.sql import execute

from .test_cross_module import L, _approve

FRI, SAT, SUN = '2026-07-24', '2026-07-25', '2026-07-26'      # Saturday is the demo's weekly off


def _setup(w):
    sita = w.demo['sita']
    execute('UPDATE employee SET weekly_off_days = %s WHERE id = %s', [[6], sita])
    execute("DELETE FROM holiday WHERE company_id = %s AND local_date BETWEEN '2026-07-20' AND '2026-07-31'", [w.company])
    if not ShiftAssignment.objects.filter(employee_id=sita).exists():
        shift = Shift.objects.filter(company_id=w.company).first()
        ShiftAssignment.objects.create(employee_id=sita, shift=shift, valid='[2026-01-01,)')
    return sita


def _lop(sita) -> Decimal:
    for d in date_range(FRI, SUN):
        recompute_day(sita, d)
    return latest_days().filter(employee_id=sita, local_date__range=(FRI, SUN)).aggregate(lop=LOSS_OF_PAY)['lop']


def _leave(w, code, frm, to):
    r = w.sita.post(f'{L}/requests', {'leaveTypeId': w.t(code), 'from': frm, 'to': to, 'reason': 'family'})
    assert r.status_code == 201, r.json()
    _approve(w, r.json()['id'])
    return r.json()['id']


def _flags(sita, day):
    return [f['kind'] for f in latest_days().filter(employee_id=sita, local_date=day).values_list('flags', flat=True).first()]


def test_a_weekly_off_inside_unpaid_sandwich_leave_is_loss_of_pay_and_cancelling_gives_it_back(world):
    w = world
    sita = _setup(w)
    w.hr.patch(f"{L}/types/{w.t('LWP')}", {'sandwichRule': True})
    lr = _leave(w, 'LWP', FRI, SUN)
    assert _lop(sita) == 3
    assert latest_days().filter(employee_id=sita, local_date=SAT).values_list('status', flat=True).first() == 'WeeklyOff'
    assert 'UnpaidDayOff' in _flags(sita, SAT)
    # Cancelling before the lock recalculates the three days: Saturday is a plain weekly off again (Friday and Sunday,
    # with no punches, are absences).
    assert w.sita.post(f'{L}/requests/{lr}/cancel', {}).status_code == 200
    assert _lop(sita) == 2 and 'UnpaidDayOff' not in _flags(sita, SAT)


def test_without_the_sandwich_rule_the_weekly_off_is_not_charged(world):
    w = world
    sita = _setup(w)
    w.hr.patch(f"{L}/types/{w.t('LWP')}", {'sandwichRule': False})
    _leave(w, 'LWP', FRI, SUN)          # charges Friday and Sunday only
    assert _lop(sita) == 2 and 'UnpaidDayOff' not in _flags(sita, SAT)


def test_paid_leave_over_a_weekly_off_costs_nothing(world):
    w = world
    sita = _setup(w)
    w.hr.patch(f"{L}/types/{w.t('HOME')}", {'sandwichRule': True})
    w.hr.post(f'{L}/adjust', {'employeeId': sita, 'leaveTypeId': w.t('HOME'), 'deltaDays': 5, 'reason': 'opening balance',
                              'kind': 'allocation', 'effectiveDate': '2026-07-20'})
    _leave(w, 'HOME', FRI, SUN)
    assert _lop(sita) == 0


def test_a_locked_day_is_never_rewritten(world):
    w = world
    sita = _setup(w)
    w.hr.patch(f"{L}/types/{w.t('LWP')}", {'sandwichRule': True})
    _leave(w, 'LWP', FRI, SUN)
    recompute_day(sita, SAT)
    AttendanceDay.objects.filter(employee_id=sita, local_date=SAT).update(locked_at='2026-08-01T00:00:00Z', flags=[])
    recompute_day(sita, SAT)
    assert _flags(sita, SAT) == []
