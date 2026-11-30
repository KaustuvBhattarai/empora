"""Overtime paid by type (AT-17): approved overtime whose day has a request with an overtime type posts to that type's
earning at its multiplier (Rigo: Festival Overtime on its own income head); other overtime is paid as before. A manual
attendance record's overtime hours by type are paid the same way."""
from __future__ import annotations

from decimal import Decimal

from empora.db.models import EmployeeAttendanceRule, ManualAttendanceMonth, OtRequest, OtSlip, OtType

from .helpers import attendance_for, execute, line, one
from .test_ot_pay import ot_slip
from .test_payroll_exceptions import P5, computed, period, slip, w  # noqa: F401  (w is the fixture)


def festival(w) -> str:
    company = w['demo']['company_id']
    execute('UPDATE employee SET ot_eligible = true WHERE company_id = %s', [company])
    execute("""INSERT INTO salary_component (company_id, code, type, name_en, taxable, active)
               VALUES (%s, 'FESTIVAL_OT', 'earning', 'Festival overtime pay', true, true)""", [company])
    return str(OtType.objects.create(company_id=company, code='FESTIVAL_OVERTIME', name='Festival Overtime',
                                     multiplier=Decimal('2'), component_code='FESTIVAL_OT').pk)


def test_festival_overtime_posts_to_its_own_earning_at_its_multiplier(w):
    demo = w['demo']
    ram = demo['ram']
    fid = festival(w)
    attendance_for(demo['sita'], P5[2], P5[3])
    attendance_for(ram, P5[2], P5[3])
    OtRequest.objects.create(employee_id=ram, local_date='2026-08-20', requested_min=120, approved_min=120,
                             status='approved', assigned=True, ot_type_id=fid)
    ot_slip(ram, '2026-08-20', 120, 'working')            # Festival Overtime
    ot_slip(ram, '2026-08-21', 60, 'working')             # no type: paid as before
    run = computed(w, {'periodId': period(w, P5)})
    d = slip(w, run, ram)
    # 30,000/208 an hour: the untyped hour at 1.5 on OT (rupee), the 2 festival hours at 2 on FESTIVAL_OT.
    assert d['payslip']['ot_hours'] == '1.00'
    assert line(d['lines'], 'OT') == '216.00'
    assert line(d['lines'], 'FESTIVAL_OT') == '576.92'
    snap = one('SELECT inputs_snapshot FROM payslip WHERE run_id = %s AND employee_id = %s', [run, ram])['inputs_snapshot']
    assert sorted((s['date'], s.get('otTypeId')) for s in snap['otSlips']) == [('2026-08-20', fid), ('2026-08-21', None)]
    assert snap['otTypes'] == [{'otTypeId': fid, 'name': 'Festival Overtime', 'code': 'FESTIVAL_OT', 'minutes': 120,
                                'multiplier': '2.00', 'fixedRate': None, 'amount': '576.92'}]
    assert any(e['code'] == 'FESTIVAL_OT' and e['text'].startswith('Festival Overtime: 2.00 h') for e in d['payslip']['explain'])


def test_a_manual_records_overtime_hours_are_paid_by_type(w):
    demo = w['demo']
    sita = demo['sita']
    fid = festival(w)
    attendance_for(sita, P5[2], P5[3])
    attendance_for(demo['ram'], P5[2], P5[3])
    EmployeeAttendanceRule.objects.create(employee_id=sita, attendance_mode='manual')
    ManualAttendanceMonth.objects.create(employee_id=sita, bs_year=P5[0], bs_month=P5[1], deducted_days=Decimal('0'),
                                         ot_minutes={fid: 180})
    run = computed(w, {'periodId': period(w, P5)})
    d = slip(w, run, sita)
    # 40,000/208 an hour x 3 h x 2.
    assert line(d['lines'], 'FESTIVAL_OT') == '1153.85' and line(d['lines'], 'OT') in (None, '0.00')


def test_a_fixed_rate_type_pays_hours_times_the_rate_also_from_an_automatic_rule(w):
    """PS-18: Calculation "Fixed rate per hour": the hours times the rate, whatever the wage; a slip an automatic
    overtime rule typed is paid by its type as a request's is."""
    demo = w['demo']
    ram = demo['ram']
    festival(w)
    company = demo['company_id']
    execute("""INSERT INTO salary_component (company_id, code, type, name_en, taxable, active)
               VALUES (%s, 'CASUAL_OT', 'earning', 'Casual overtime pay', true, true)""", [company])
    cid = str(OtType.objects.create(company_id=company, code='CASUAL_WORKER', name='Casual worker', rate_method='fixed',
                                    fixed_rate=Decimal('150'), component_code='CASUAL_OT').pk)
    attendance_for(demo['sita'], P5[2], P5[3])
    attendance_for(ram, P5[2], P5[3])
    OtRequest.objects.create(employee_id=ram, local_date='2026-08-20', requested_min=120, approved_min=120,
                             status='approved', assigned=True, ot_type_id=cid)
    ot_slip(ram, '2026-08-20', 120, 'working')            # Casual worker by request
    ot_slip(ram, '2026-08-21', 90, 'working')
    OtSlip.objects.filter(employee_id=ram, local_date='2026-08-21').update(auto_ot_type_id=cid)   # by automatic rule
    run = computed(w, {'periodId': period(w, P5)})
    d = slip(w, run, ram)
    # (2.00 + 1.50) h x 150 = 525.00 on CASUAL_OT; nothing on OT.
    assert line(d['lines'], 'CASUAL_OT') == '525.00' and line(d['lines'], 'OT') in (None, '0.00')
    assert any(e['code'] == 'CASUAL_OT' and 'fixed rate 150.00 per hour' in e['text'] for e in d['payslip']['explain'])
