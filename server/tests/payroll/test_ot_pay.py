"""
Overtime by day type and the night premium through a run (audit 05 §6.1 #5 and #6; docs/payroll-corrections.md §6):
the run passes each approved slip's day type, and the night minutes and premium rate attendance recorded for that day
(capped at the approved minutes), to the engine.
"""
from __future__ import annotations

import json
from datetime import date

from empora.core.settings_store import get_setting, put_setting
from empora.db.models import RuleVersion
from empora.payroll.services import approve_rule_version

from .helpers import attendance_for, execute, line, one, post
from .test_payroll_exceptions import P5, computed, period, slip, w  # noqa: F401  (w is the fixture)


def ot_slip(emp, day, minutes, day_type, night=None):
    """An approved slip; with night=(minutes, rate) it points at a day version whose OT result has night minutes."""
    day_id = None
    if night:
        ot = {'status': 'Detected', 'minutes': minutes, 'rawMinutes': minutes, 'multiplier': 1.5, 'dayType': day_type,
              'nightMinutes': night[0], 'nightPremiumRate': night[1]}
        day_id = one("""INSERT INTO attendance_day (employee_id, local_date, version, status, worked_min, inputs_hash, locked_at, ot)
                        VALUES (%s, %s, 2, 'Present', 480, 'h2', now(), %s::jsonb) RETURNING id""", [emp, day, json.dumps(ot)])['id']
    execute("""INSERT INTO ot_slip (employee_id, local_date, detected_min, approved_min, status, day_type, attendance_day_id)
               VALUES (%s, %s, %s, %s, 'approved', %s, %s)""", [emp, day, minutes, minutes, day_type, day_id])


def night_window(company_id, rate):
    """The company's attendance policy with the night window on at `rate` (a run reads it when it calculates)."""
    v = get_setting(company_id, 'attendance.policy') or {}
    put_setting(company_id, 'attendance.policy', {**v, 'nightWindowEnabled': True, 'nightPremiumRate': rate})


def test_holiday_and_night_overtime_are_paid_at_their_rates(w):
    demo = w['demo']
    ram = demo['ram']
    base = RuleVersion.objects.filter(rule_key='ot.multiplier').order_by('-valid_from_ad').first()
    rule = RuleVersion.objects.create(rule_key='ot.multiplier', jurisdiction='NP', valid_from_ad=date(2026, 7, 17), valid_from_bs='2083-04-01',
                                      value={'working': '1.5', 'weekly_off': '1.5', 'holiday': '2.0'},
                                      source_url='https://example.org/collective-agreement', note='test', supersedes_id=base.pk)
    approve_rule_version(rule.id, actor_id=None, source=RuleVersion.ApprovalSource.CLI)
    night_window(demo['company_id'], 0.25)
    attendance_for(demo['sita'], P5[2], P5[3])
    attendance_for(ram, P5[2], P5[3])
    ot_slip(ram, '2026-08-20', 120, 'working', night=(180, 0.25))    # night minutes capped at the 120 approved
    ot_slip(ram, '2026-08-22', 240, 'holiday')
    pf = post(w['hr'], '/runs', {'periodId': period(w, P5)}).body['id']
    night = next(x for x in post(w['hr'], f'/runs/{pf}/preflight').body['warnings'] if x['code'] == 'night_premium')
    assert night['employees'] == ['E002'] and 'set the night premium rate to 0' in night['message']
    assert post(w['hr'], f'/runs/{pf}/cancel', {'reason': 'checked the warning'}).status == 200
    run = computed(w, {'periodId': period(w, P5)})
    d = slip(w, run, ram)
    assert d['payslip']['ot_hours'] == '6.00'
    # 30,000/208 an hour: 2 h x 1.5 + 4 h x 2.0 + night premium 2 h x 0.25 = 11.5 h x 144.2307... = 1,659 (rupee).
    assert line(d['lines'], 'OT') == '1659.00'
    ot_line = next(x for x in d['lines'] if x['code'] == 'OT')
    assert ot_line['basis']['nightPremium'] == [{'hours': '2.00', 'rate': '0.25'}]
    assert ot_line['basis']['minutesByDayType'] == {'working': 120, 'holiday': 240}
    # The slips the payslip paid are the ones posted at lock (unchanged): their snapshot carries the night minutes.
    snap = one('SELECT inputs_snapshot FROM payslip WHERE run_id = %s AND employee_id = %s', [run, ram])['inputs_snapshot']
    assert sorted((s['date'], s.get('nightMin')) for s in snap['otSlips']) == [('2026-08-20', 120), ('2026-08-22', None)]


def test_a_night_premium_rate_of_0_leaves_it_unpaid(w):
    """The advice of the pre-flight warning works: once the company sets the rate to 0 in Settings > Attendance, a run
    pays the overtime without the premium, although the approved slip still points at the day version that recorded
    0.25 (a recalculation of attendance never changes an approved slip)."""
    demo = w['demo']
    ram = demo['ram']
    night_window(demo['company_id'], 0)
    attendance_for(demo['sita'], P5[2], P5[3])
    attendance_for(ram, P5[2], P5[3])
    ot_slip(ram, '2026-08-20', 120, 'working', night=(180, 0.25))
    pf = post(w['hr'], '/runs', {'periodId': period(w, P5)}).body['id']
    assert 'night_premium' not in [x['code'] for x in post(w['hr'], f'/runs/{pf}/preflight').body['warnings']]
    assert post(w['hr'], f'/runs/{pf}/cancel', {'reason': 'checked the warnings'}).status == 200
    run = computed(w, {'periodId': period(w, P5)})
    d = slip(w, run, ram)
    # 2 h x 1.5 x (30,000 / 208) = 432.69, rounded to the rupee; no night premium.
    assert line(d['lines'], 'OT') == '433.00'
    assert 'nightPremium' not in (next(x for x in d['lines'] if x['code'] == 'OT')['basis'] or {})
    snap = one('SELECT inputs_snapshot FROM payslip WHERE run_id = %s AND employee_id = %s', [run, ram])['inputs_snapshot']
    assert [s.get('nightMin') for s in snap['otSlips']] == [None]
