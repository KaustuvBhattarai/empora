"""
Holiday changes never rewrite what payroll has locked (audit 07 section 6 item 4; BRIEF section 13): a change that would
alter a locked attendance day, or the day type of overtime already approved, becomes an adjustment item for HR and
payroll, who are told once; payroll settles it as an ARREARS one-time input of a run that is still open
(docs/payroll-corrections.md section 1.3) or dismisses it with a reason; a change that is undone closes it by itself.
Locked days, locked payslips and approved slips stay exactly as they were.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.test import Client
from django.utils import timezone

from empora.attendance.service import recompute_day
from empora.db.models import (AttendanceDay, HolidayAdjustment, NotificationOutbox, OtSlip, PayrollInput, PayrollPeriod,
                              PayrollRun, Payslip)
from empora.payroll.runs import LOSS_OF_PAY
from empora.shifts.holiday_adjustments import day_view
from empora.worker.tasks import drain_recompute_queue
from tests.core.punches import insert_punch
from tests.support.sql import execute
from tests.web.factories import audit_actions, bearer

LOCKED_DAY, OT_DAY = '2026-09-29', '2026-09-30'          # a Tuesday and a Wednesday of Ashwin 2083, in the past


@pytest.fixture
def api(demo, login_as):
    def make(roles, employee_id=None):
        login = login_as(roles, employee_id)
        c, h = Client(), bearer(login.token)

        def call(method, path, body=None, **query):
            url = f'/api/v1/shifts{path}'
            if method == 'get':
                return c.get(url, query, **h)
            return getattr(c, method)(url, json.dumps(body if body is not None else {}), content_type='application/json', **h)
        return call
    return make


def _add(hr, day, name):
    r = hr('post', '/holidays', {'localDate': day, 'nameEn': name})
    assert r.status_code == 201, r.content
    return r.json()['id']


def _ashwin_locked(company_id, employee_id):
    """Ashwin 2083 paid by a locked regular run: attendance locked, one payslip for the employee."""
    period = PayrollPeriod.objects.create(company_id=company_id, bs_year=2083, bs_month=6, start_ad=date(2026, 9, 17),
                                          end_ad=date(2026, 10, 17), days=31, attendance_locked_at=timezone.now())
    run = PayrollRun.objects.create(company_id=company_id, period=period, run_type='regular', status='computed')
    Payslip.objects.create(run=run, employee_id=employee_id, inputs_snapshot={}, bs_days_in_month=31, paid_days=30, lop_days=1,
                           gross=Decimal('29032.26'), taxable=Decimal('29032.26'), tds=Decimal('290.32'),
                           total_deductions=Decimal('290.32'), net=Decimal('28741.94'))
    PayrollRun.objects.filter(pk=run.pk).update(status='locked', locked_at=timezone.now())
    return run


def _payslip_row(run):
    return Payslip.objects.filter(run=run).values().get()


def test_a_holiday_on_a_locked_day_is_an_item_and_the_locked_records_stay(api, demo):
    hr, sita = api(['hr']), demo['sita']
    recompute_day(sita, LOCKED_DAY)
    AttendanceDay.objects.filter(employee_id=sita, local_date=LOCKED_DAY).update(locked_at=timezone.now())
    run = _ashwin_locked(demo['company_id'], sita)
    locked = AttendanceDay.objects.filter(employee_id=sita, local_date=LOCKED_DAY).values().get()
    slip_before = _payslip_row(run)
    assert locked['status'] == 'Absent'

    holiday = _add(hr, LOCKED_DAY, 'Plant foundation day')
    assert drain_recompute_queue()['holidayAdjustments'] == 1

    assert list(AttendanceDay.objects.filter(employee_id=sita, local_date=LOCKED_DAY).values()) == [locked]
    assert _payslip_row(run) == slip_before
    item = HolidayAdjustment.objects.get(employee_id=sita, local_date=LOCKED_DAY)
    assert (item.kind, item.status, item.attendance_day_id) == ('locked_day', 'open', locked['id'])
    assert (item.before['status'], item.before['lopDays'], item.after['status'], item.after['lopDays']) == ('Absent', '1', 'Holiday', '0')
    assert 'Plant foundation day' in item.reason and 'The locked day is unchanged' in item.effect
    # HR and payroll admins are told once; a drain with nothing new tells nobody again.
    told = NotificationOutbox.objects.filter(company_id=demo['company_id'], template='holiday.adjustments', channel='in_app')
    assert told.exists() and {n.payload['count'] for n in told} == {1}
    n = told.count()
    drain_recompute_queue()
    assert told.count() == n
    # The list shows what payroll locked for that day.
    listed = hr('get', '/holiday-adjustments').json()
    assert listed['counts'] == {'open': 1, 'arrears': 0, 'dismissed': 0}
    row = listed['adjustments'][0]
    assert (row['empCode'], row['lockedPayslip']['runId'], row['lockedPayslip']['lopDays']) == ('E001', str(run.id), '1.00')
    # Cancelling the holiday puts the day back as payroll has it: the item closes by itself, nothing else changes.
    hr('delete', f'/holidays/{holiday}', {'reason': 'entered by mistake'})
    drain_recompute_queue()
    item.refresh_from_db()
    assert (item.status, item.resolution['by'], item.resolved_by_id) == ('dismissed', 'undone', None)
    assert list(AttendanceDay.objects.filter(employee_id=sita, local_date=LOCKED_DAY).values()) == [locked]
    assert _payslip_row(run) == slip_before


def _salary(demo, login_as) -> None:
    """Sita on the standard structure from 1 Jan 2026, as the payroll tests set her up."""
    from tests.payroll.helpers import get, master_data, post
    master_data(demo)
    token = login_as(['hr']).token
    std = get(token, '/structures').body['structures'][0]['versions'][0]['id']
    assert post(token, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': std, 'from': '2026-01-01',
                                        'baseAmounts': {'BASIC': '40000.00', 'ALLOWANCE': '20000.00'}}).status == 201


def test_overtime_approved_as_holiday_overtime_keeps_its_day_type_and_payroll_settles_the_difference(api, demo, login_as):
    hr, sita = api(['hr']), demo['sita']
    holiday = _add(hr, OT_DAY, 'Plant anniversary')
    drain_recompute_queue()
    execute("""INSERT INTO ot_request (employee_id, local_date, requested_min, approved_min, status, decided_at)
               VALUES (%s, %s, 240, 240, 'approved', now())""", [sita, OT_DAY])
    insert_punch(sita, OT_DAY, '10:00', key_prefix='adj')
    insert_punch(sita, OT_DAY, '14:00', key_prefix='adj')
    recompute_day(sita, OT_DAY)
    slip = OtSlip.objects.get(employee_id=sita, local_date=OT_DAY)
    assert slip.day_type == 'holiday'
    OtSlip.objects.filter(pk=slip.pk).update(status='approved', approved_min=slip.detected_min)

    hr('delete', f'/holidays/{holiday}', {'reason': 'moved to a Saturday'})
    drain_recompute_queue()
    slip.refresh_from_db()
    assert (slip.status, slip.day_type) == ('approved', 'holiday')              # an approved slip is never rewritten
    item = HolidayAdjustment.objects.get(employee_id=sita, local_date=OT_DAY, kind='ot_slip')
    assert (item.status, item.ot_slip_id, item.before['otDayType'], item.after['otDayType']) == ('open', slip.id, 'holiday', 'working')
    assert 'The slip is unchanged' in item.effect

    # Payroll pays (here: recovers) the difference in the next open run, as an ARREARS one-time input.
    kartik = PayrollPeriod.objects.create(company_id=demo['company_id'], bs_year=2083, bs_month=7, start_ad=date(2026, 10, 18),
                                          end_ad=date(2026, 11, 16), days=30)
    open_run = PayrollRun.objects.create(company_id=demo['company_id'], period=kartik, run_type='regular', status='draft')
    payroll = api(['payroll_admin'])
    # The run pays Sita only with a salary; an input for someone without one is refused (B20).
    _salary(demo, login_as)
    r = payroll('post', f'/holiday-adjustments/{item.id}/settle', {'runId': str(open_run.id), 'amount': '-450.00'})
    assert r.status_code == 200, r.content
    inp = PayrollInput.objects.get(run=open_run, employee_id=sita)
    assert (inp.component_code, inp.amount, inp.note.startswith(f'Holiday adjustment {OT_DAY}')) == ('ARREARS', Decimal('-450.00'), True)
    item.refresh_from_db()
    assert (item.status, item.paid_by_run_id, item.resolution['amount']) == ('arrears', open_run.id, '-450.00')
    assert 'settle' in audit_actions(item.id)
    assert payroll('post', f'/holiday-adjustments/{item.id}/dismiss', {'reason': 'again'}).status_code == 409
    slip.refresh_from_db()
    assert (slip.status, slip.day_type) == ('approved', 'holiday')


def test_dismissing_needs_a_reason_and_a_payroll_role_and_settling_an_open_run_of_their_period(api, demo):
    hr, sita = api(['hr']), demo['sita']
    item = HolidayAdjustment.objects.create(company_id=demo['company_id'], employee_id=sita, local_date=date(2026, 9, 29),
                                            kind='locked_day', reason='A holiday now applies: Test day.',
                                            before={'status': 'Absent'}, after={'status': 'Holiday'}, effect='Locked as Absent.')
    att = api(['attendance_admin'])
    assert att('get', '/holiday-adjustments').status_code == 200
    assert att('post', f'/holiday-adjustments/{item.id}/dismiss', {'reason': 'no pay effect'}).status_code == 403
    assert api(['employee'], sita)('get', '/holiday-adjustments').status_code == 403
    assert hr('post', f'/holiday-adjustments/{item.id}/dismiss', {'reason': 'no'}).status_code == 400
    # A run of a period before the employee joined would never pay the input: refused before anything is added.
    early = PayrollPeriod.objects.create(company_id=demo['company_id'], bs_year=2082, bs_month=1, start_ad=date(2025, 4, 14),
                                         end_ad=date(2025, 5, 14), days=31)
    run = PayrollRun.objects.create(company_id=demo['company_id'], period=early, run_type='regular', status='draft')
    from empora.db.models import Employee
    Employee.objects.filter(pk=sita).update(join_date=date(2026, 1, 1))
    assert hr('post', f'/holiday-adjustments/{item.id}/settle', {'runId': str(run.id), 'amount': '100.00'}).status_code == 409
    assert not PayrollInput.objects.filter(run=run).exists()
    r = hr('post', f'/holiday-adjustments/{item.id}/dismiss', {'reason': 'paid outside Empora'})
    assert r.status_code == 200
    item.refresh_from_db()
    assert (item.status, item.resolution['reason'], item.resolved_by_id is not None) == ('dismissed', 'paid outside Empora', True)
    assert 'dismiss' in audit_actions(item.id)


def test_the_loss_of_pay_shown_is_the_one_payroll_counts(demo):
    """day_view mirrors payroll's LOSS_OF_PAY (payroll/runs.py) for every status and leave flag."""
    cases = [('Absent', []), ('Absent', [{'kind': 'HalfDayLeave'}]), ('Absent', [{'kind': 'HalfDayLeave'}, {'kind': 'UnpaidLeave'}]),
             ('HalfDay', []), ('OnLeave', []), ('OnLeave', [{'kind': 'UnpaidLeave'}]), ('HalfDayLeave', []),
             ('HalfDayLeave', [{'kind': 'UnpaidLeave'}]), ('Present', []), ('Holiday', []), ('WeeklyOff', []), ('WFH', []),
             ('Incomplete', []), ('OffShift', []),
             # B8: a day off charged to unpaid leave is a day of loss of pay; a plain UnpaidLeave flag on a day off is not.
             ('WeeklyOff', [{'kind': 'UnpaidDayOff'}]), ('Holiday', [{'kind': 'UnpaidDayOff'}]),
             ('WeeklyOff', [{'kind': 'UnpaidLeave'}])]
    for i, (status, flags) in enumerate(cases):
        d = date(2025, 1, 1) + timedelta(days=i)
        AttendanceDay.objects.create(employee_id=demo['sita'], local_date=d, version=1, status=status, flags=flags, inputs_hash='t')
        counted = AttendanceDay.objects.filter(employee_id=demo['sita'], local_date=d).aggregate(lop=LOSS_OF_PAY)['lop']
        assert Decimal(day_view(status, 0, {}, flags)['lopDays']) == counted, (status, flags)
    assert day_view('Unscheduled', 0, {}, [])['lopDays'] is None                # the company's payroll policy decides


def test_another_companys_items_are_not_found(demo, login_as):
    from tests.web.factories import make_company
    item = HolidayAdjustment.objects.create(company_id=demo['company_id'], employee_id=demo['sita'], local_date=date(2026, 9, 29),
                                            kind='locked_day', reason='A holiday now applies: Test day.',
                                            before={'status': 'Absent'}, after={'status': 'Holiday'}, effect='Locked as Absent.')
    other = login_as(['hr'], company_id=str(make_company().id))
    c, h = Client(), bearer(other.token)
    assert c.get('/api/v1/shifts/holiday-adjustments', **h).json()['adjustments'] == []
    for action, body in (('dismiss', {'reason': 'not ours to decide'}), ('settle', {'runId': str(item.id), 'amount': '1.00'})):
        r = c.post(f'/api/v1/shifts/holiday-adjustments/{item.id}/{action}', json.dumps(body), content_type='application/json', **h)
        assert r.status_code == 404, (action, r.content)
    item.refresh_from_db()
    assert item.status == 'open'
