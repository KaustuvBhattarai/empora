"""AT-1: approved travel counts as attendance, not absence. The demo GEN shift is 10:00-18:00; Sita is on it."""
from __future__ import annotations

from decimal import Decimal

import pytest

from empora.attendance import api
from empora.attendance.service import date_range
from empora.attendance_tools.services import attendance_issues
from empora.company_settings.demo import DEMO
from empora.db.models import RecomputeQueue, TravelRequest
from empora.expenses import services as ex
from empora.payroll.runs import _attendance
from empora.workflow.service import DecisionContext
from tests.core.punches import insert_punch
from tests.support.sql import execute, one

# Mon 21 to Wed 23 Sep 2026: three working days.
FROM, TO = '2026-09-21', '2026-09-23'
DAYS = date_range(FROM, TO)
SITA = DEMO['sita']


@pytest.fixture
def hr(login_as):
    return login_as(['hr']).user


def _trip(demo, frm=FROM, to=TO) -> str:
    t = TravelRequest.objects.create(
        company_id=demo['company_id'], employee_id=demo['sita'], destination='Birgunj', destination_category='city',
        purpose='Plant visit', from_date=frm, to_date=to, mode='bus', days=3, nights=2, da_rate=0, lodging_rate=0,
        da_amount=0, lodging_limit=0)
    return str(t.id)


def _approve(trip_id, hr):
    ex.apply_travel_decision(trip_id, 'approved', DecisionContext(actor_id=hr.id, reason=None))


def _day(hr, d):
    return api.recompute(hr, {'employeeId': SITA, 'localDate': d})


def test_an_approved_three_day_trip_without_punches_is_three_paid_travel_days(demo, hr):
    for d in DAYS:
        assert _day(hr, d)['day']['status'] == 'Absent'
    assert _attendance(demo['sita'], FROM, TO)['lop'] == 3
    trip = _trip(demo)
    RecomputeQueue.objects.all().delete()
    _approve(trip, hr)
    queued = sorted(d.isoformat() for d in RecomputeQueue.objects.filter(employee_id=demo['sita'], reason='travel_approved')
                    .values_list('local_date', flat=True))
    assert queued == DAYS
    for d in DAYS:
        day = _day(hr, d)['day']
        assert day['status'] == 'Travel'
        assert {'kind': 'Travel', 'tripId': trip} in day['flags']
    assert _attendance(demo['sita'], FROM, TO)['lop'] == Decimal('0')


def test_punching_on_a_trip_day_is_present_with_the_travel_flag(demo, hr):
    insert_punch(demo['sita'], '2026-09-22', '10:00')
    insert_punch(demo['sita'], '2026-09-22', '18:00')
    trip = _trip(demo)
    _approve(trip, hr)
    day = _day(hr, '2026-09-22')['day']
    assert day['status'] == 'Present'
    assert {'kind': 'Travel', 'tripId': trip} in day['flags']


def test_cancelling_the_trip_recalculates_the_days_as_absent(demo, hr):
    trip = _trip(demo)
    _approve(trip, hr)
    for d in DAYS:
        assert _day(hr, d)['day']['status'] == 'Travel'
    RecomputeQueue.objects.all().delete()
    ex.cancel_trip(hr, trip)
    assert RecomputeQueue.objects.filter(employee_id=demo['sita'], reason='travel_cancelled').count() == 3
    for d in DAYS:
        assert _day(hr, d)['day']['status'] == 'Absent'
    assert _attendance(demo['sita'], FROM, TO)['lop'] == 3


def test_a_trip_approved_after_the_lock_leaves_locked_days_unchanged(demo, hr):
    execute("""INSERT INTO attendance_day (employee_id, local_date, version, status, inputs_hash, locked_at)
               VALUES (%s, %s, 1, 'Absent', 'h', now())""", [demo['sita'], '2026-09-21'])
    _approve(_trip(demo), hr)
    r = _day(hr, '2026-09-21')
    assert r['locked'] is True
    assert one("""SELECT status FROM attendance_day WHERE employee_id = %s AND local_date = '2026-09-21'
                  ORDER BY version DESC LIMIT 1""", [demo['sita']])['status'] == 'Absent'
    assert _day(hr, '2026-09-22')['day']['status'] == 'Travel'


def test_trip_days_are_not_attendance_issues(demo, hr):
    insert_punch(demo['sita'], '2026-09-23', '10:00')          # a lone punch on the last day
    for d in DAYS:
        _day(hr, d)
    before = next(r for r in attendance_issues(demo['company_id'], FROM, TO, None) if r['employeeId'] == SITA)
    assert (before['absent'], before['missing']) == (['2026-09-21', '2026-09-22'], ['2026-09-23'])
    _approve(_trip(demo), hr)
    for d in DAYS:
        _day(hr, d)
    assert not [r for r in attendance_issues(demo['company_id'], FROM, TO, None) if r['employeeId'] == SITA]


def test_pending_and_rejected_trips_change_nothing(demo, hr):
    trip = _trip(demo)
    assert _day(hr, '2026-09-21')['day']['status'] == 'Absent'
    ex.apply_travel_decision(trip, 'rejected', DecisionContext(actor_id=hr.id, reason='No budget'))
    assert _day(hr, '2026-09-21')['day']['status'] == 'Absent'
