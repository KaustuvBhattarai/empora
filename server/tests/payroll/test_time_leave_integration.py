"""
Payroll with the overtime and attendance changes of the time-leave work (docs/payroll-corrections.md §9):

- overtime approved on the overtime screens after its period's pay run was calculated or locked stays an approved slip,
  which late_ot_slips picks up: the next run pays it and that run's lock posts it;
- with holidayWork = substitute_leave a public-holiday slip ends as comp_off with the leave credited, and no run pays
  it; with 'pay' it is approved and paid at the holiday rate of ot.multiplier;
- a slip HR turns into substitute leave after the calculation stops the lock until the run is calculated again;
- pre-flight says when hand-entered attendance for the run's people and days waits for a second approval.
"""
from __future__ import annotations

import json
from datetime import date

from django.test import Client

from empora.core.settings_store import get_setting, put_setting
from empora.db.models import AttendanceChangeRequest, LeaveType, OtSlip, RuleVersion
from empora.leave.services import ledger_balance
from empora.payroll.services import approve_rule_version

from .helpers import Res, _h, attendance_for, line, one, post
from .test_payroll_exceptions import P5, P6, computed, locked, period, slip, w  # noqa: F401  (w is the fixture)

OT = '/api/v1/ot'


def ot_post(tok, path, body=None) -> Res:
    return Res(Client().post(OT + path, json.dumps(body or {}), content_type='application/json', **_h(tok)))


def detected(emp, day, minutes, day_type='working') -> str:
    """A slip as attendance detects it; the overtime screens decide it."""
    return str(OtSlip.objects.create(employee_id=emp, local_date=day, detected_min=minutes, day_type=day_type).id)


def holiday_work(company_id, value):
    put_setting(company_id, 'attendance.policy', {**(get_setting(company_id, 'attendance.policy') or {}), 'holidayWork': value})


def holiday_rate(rate='2.0'):
    """An approved ot.multiplier version with its own holiday rate (as a collective agreement might set)."""
    base = RuleVersion.objects.filter(rule_key='ot.multiplier').order_by('-valid_from_ad').first()
    rule = RuleVersion.objects.create(rule_key='ot.multiplier', jurisdiction='NP', valid_from_ad=date(2026, 7, 17), valid_from_bs='2083-04-01',
                                      value={'working': '1.5', 'weekly_off': '1.5', 'holiday': rate},
                                      source_url='https://example.org/collective-agreement', note='test', supersedes_id=base.pk)
    approve_rule_version(rule.id, actor_id=None, source=RuleVersion.ApprovalSource.CLI)


def substitute_balance(w) -> float:
    sub = LeaveType.objects.for_company(w['demo']['company_id']).values_list('id', flat=True).get(code='SUBSTITUTE')
    return ledger_balance(w['demo']['ram'], str(sub))


def full_month(w, p):
    attendance_for(w['demo']['sita'], p[2], p[3])
    attendance_for(w['demo']['ram'], p[2], p[3])


def ot_lines(d) -> list[str]:
    return [x['amount'] for x in d['lines'] if x['code'] == 'OT']


def test_overtime_approved_after_the_calculation_or_the_lock_is_paid_by_the_next_run(w):
    ram = w['demo']['ram']
    full_month(w, P5)
    after_calc = detected(ram, '2026-08-20', 120)
    after_lock = detected(ram, '2026-08-21', 60)
    run5 = computed(w, {'periodId': period(w, P5)})
    r = ot_post(w['hr'], f'/slips/{after_calc}/approve')
    assert r.status == 200 and r.body['nextRun'] is True and 'already calculated' in r.body['message'], r
    locked(w, run5)
    r = ot_post(w['hr'], f'/slips/{after_lock}/approve')
    assert r.status == 200 and r.body['nextRun'] is True and 'locked' in r.body['message'], r
    # The locked run paid neither: both are approved slips waiting for the next run.
    assert sorted(OtSlip.objects.filter(pk__in=[after_calc, after_lock]).values_list('status', flat=True)) == ['approved', 'approved']
    assert slip(w, run5, ram)['payslip']['ot_hours'] == '0.00'

    full_month(w, P6)
    run6 = computed(w, {'periodId': period(w, P6)})
    d = slip(w, run6, ram)
    assert d['payslip']['ot_hours'] == '3.00' and 'LateOvertime' in d['payslip']['flags']
    assert line(d['lines'], 'OT') == '649.00'      # 3 h x 30,000/208 x 1.5
    locked(w, run6)
    paid_by = one('SELECT id FROM payslip WHERE run_id = %s AND employee_id = %s', [run6, ram])['id']
    assert set(OtSlip.objects.filter(pk__in=[after_calc, after_lock]).values_list('status', 'posted_payslip_id')) == {('posted', paid_by)}


def test_holiday_overtime_credited_as_substitute_leave_is_never_paid(w):
    ram = w['demo']['ram']
    holiday_work(w['demo']['company_id'], 'substitute_leave')
    holiday_rate()
    full_month(w, P5)
    hol = detected(ram, '2026-08-22', 240, 'holiday')
    before = substitute_balance(w)
    r = ot_post(w['hr'], f'/slips/{hol}/approve')
    assert r.status == 200 and r.body['substituteLeave']['days'] == 0.5, r
    assert OtSlip.objects.get(pk=hol).status == 'comp_off' and substitute_balance(w) == before + 0.5
    run = computed(w, {'periodId': period(w, P5)})
    d = slip(w, run, ram)
    assert d['payslip']['ot_hours'] == '0.00' and ot_lines(d) in ([], ['0.00'])
    locked(w, run)
    assert OtSlip.objects.get(pk=hol).status == 'comp_off'


def test_holiday_overtime_under_pay_is_paid_at_the_holiday_rate(w):
    ram = w['demo']['ram']
    holiday_work(w['demo']['company_id'], 'pay')
    holiday_rate()
    full_month(w, P5)
    hol = detected(ram, '2026-08-22', 240, 'holiday')
    before = substitute_balance(w)
    r = ot_post(w['hr'], f'/slips/{hol}/approve')
    assert r.status == 200 and 'substituteLeave' not in r.body, r
    assert OtSlip.objects.get(pk=hol).status == 'approved' and substitute_balance(w) == before
    run = computed(w, {'periodId': period(w, P5)})
    d = slip(w, run, ram)
    assert d['payslip']['ot_hours'] == '4.00'
    assert line(d['lines'], 'OT') == '1154.00'     # 4 h x 30,000/208 x 2.0 = 1,153.85, to the rupee
    assert next(x for x in d['lines'] if x['code'] == 'OT')['basis']['minutesByDayType'] == {'holiday': 240}
    locked(w, run)
    assert OtSlip.objects.get(pk=hol).status == 'posted'


def test_substitute_leave_given_after_the_calculation_stops_the_lock(w):
    ram = w['demo']['ram']
    holiday_work(w['demo']['company_id'], 'pay')
    full_month(w, P5)
    hol = detected(ram, '2026-08-22', 240, 'holiday')
    assert ot_post(w['hr'], f'/slips/{hol}/approve').status == 200
    run = computed(w, {'periodId': period(w, P5)})
    assert slip(w, run, ram)['payslip']['ot_hours'] == '4.00'
    # HR gives substitute leave instead of pay after the run was calculated with the overtime in it.
    assert ot_post(w['hr'], f'/slips/{hol}/comp-off').status == 200
    assert post(w['hr'], f'/runs/{run}/review').status == 200
    assert post(w['hr2'], f'/runs/{run}/approve').status == 200
    res = post(w['hr'], f'/runs/{run}/lock')
    assert res.status == 409 and 'substitute leave' in res.body['error'], res
    assert post(w['hr'], f'/runs/{run}/reopen', {'reason': 'overtime became substitute leave'}).status == 200
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    assert slip(w, run, ram)['payslip']['ot_hours'] == '0.00'
    locked(w, run)
    assert OtSlip.objects.get(pk=hol).status == 'comp_off'


def test_preflight_says_when_hand_entered_attendance_waits_for_a_second_approval(w):
    demo = w['demo']

    def waiting(employee_ids, dates, status='pending'):
        AttendanceChangeRequest.objects.create(company_id=demo['company_id'], kind='upload', payload={}, reason='test', status=status,
                                               requested_by_id=w['hr_id'],
                                               summary={'rows': 30, 'employeeIds': [str(e) for e in employee_ids], 'dates': dates})

    run = post(w['hr'], '/runs', {'periodId': period(w, P5)}).body['id']
    assert 'attendance_changes_pending' not in [x['code'] for x in post(w['hr'], f'/runs/{run}/preflight').body['warnings']]
    waiting([demo['ram']], ['2026-08-20', '2026-08-21'])                     # the run's people and days: counted
    waiting([demo['ram']], ['2026-10-01'])                                   # another period
    waiting(['00000000-0000-0000-0000-000000000001'], ['2026-08-20'])        # nobody in this run
    waiting([demo['sita']], ['2026-08-25'], status='applied')                # within the limits: already applied
    warn = next(x for x in post(w['hr'], f'/runs/{run}/preflight').body['warnings'] if x['code'] == 'attendance_changes_pending')
    assert warn['count'] == 1 and warn['to'] == '/approvals?kind=attendance_change_request'
    assert 'second approval' in warn['message']
