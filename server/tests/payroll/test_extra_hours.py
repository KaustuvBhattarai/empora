"""PR-25 (docs/rigo-parity/09-payroll-reports.md): Rigo's Extra Work Hours with pay. Paid overtime per person and
overtime type (the day type) for a date range in AD or BS: days, time and the share of the OT line that paid it."""
from __future__ import annotations

from datetime import date

from engines.bs_calendar import ad_to_bs
from empora.db.models import RuleVersion
from empora.payroll.services import approve_rule_version

from .helpers import attendance_for, get, one
from .test_ot_pay import night_window, ot_slip
from .test_payroll_exceptions import P5, computed, locked, period, w  # noqa: F401  (w is the fixture)


def _bs(ad: str) -> str:
    b = ad_to_bs(ad)
    return f'{b.year}-{b.month:02d}-{b.day:02d}'


def test_each_overtime_type_has_its_days_time_and_pay(w):  # noqa: F811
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
    ot_slip(ram, '2026-08-20', 120, 'working', night=(180, 0.25))
    ot_slip(ram, '2026-08-22', 240, 'holiday')
    run = locked(w, computed(w, {'periodId': period(w, P5)}))
    ot_line = one("""SELECT l.amount::text AS a FROM payslip_line l JOIN payslip p ON p.id = l.payslip_id
                     WHERE p.run_id = %s AND p.employee_id = %s AND l.component_code = 'OT'""", [run, ram])['a']
    assert ot_line == '1659.00'

    r = get(w['hr'], '/reports/extra-hours', {'from': P5[2], 'to': P5[3]})
    assert r.status == 200, r
    assert [c['header'] for c in r.body['columns']] == [
        'EID', 'Employee Name', 'Branch', 'Department', 'Working day days', 'Working day time', 'Working day pay',
        'Holiday days', 'Holiday time', 'Holiday pay', 'Total days', 'Total time', 'Total pay']
    [row] = r.body['rows']
    assert row['empCode'] == 'E002'
    # The OT line shared by worth: working 120 min x 1.5 + night 120 min x 0.25 = 210, holiday 240 min x 2.0 = 480.
    assert (row['d:working'], row['t:working'], row['p:working']) == (1, '2:00', '504.91')
    assert (row['d:holiday'], row['t:holiday'], row['p:holiday']) == (1, '4:00', '1154.09')
    # Each person's pay equals the OT lines that paid the overtime of the range.
    assert (row['days'], row['time'], row['pay']) == (2, '6:00', ot_line)
    assert r.body['footer'][0]['pay'] == ot_line and r.body['footer'][0]['name'] == 'Grand Total'

    # The same range in BS gives the same report; a narrower range only that day's share.
    bs = get(w['hr'], '/reports/extra-hours', {'from': _bs(P5[2]), 'to': _bs(P5[3]), 'calendar': 'bs'})
    assert bs.status == 200 and bs.body['rows'] == r.body['rows']
    one_day = get(w['hr'], '/reports/extra-hours', {'from': '2026-08-20', 'to': '2026-08-20'}).body
    assert [c['key'] for c in one_day['columns'] if c['key'].startswith('p:')] == ['p:working']
    assert one_day['rows'][0]['pay'] == '504.91'
    # The shared filters work on the paying payslip's saved placement; the range is checked.
    assert get(w['hr'], '/reports/extra-hours', {'from': P5[2], 'to': P5[3], 'employeeId': demo['sita']}).body['rows'] == []
    assert get(w['hr'], '/reports/extra-hours', {'from': P5[3], 'to': P5[2]}).status == 400
    assert get(w['hr'], '/reports/extra-hours', {'from': '2083-13-01', 'to': '2083-13-05', 'calendar': 'bs'}).status == 400
    assert get(w['hr'], '/reports/extra-hours', {'from': '2026-08'}).status == 400
    csv = get(w['hr'], '/reports/extra-hours', {'from': P5[2], 'to': P5[3], 'format': 'csv'})
    assert csv.status == 200 and 'Working day pay' in csv.text and '1154.09' in csv.text
    assert one("SELECT count(*)::int AS n FROM audit_log WHERE table_name = 'payroll_extra_hours'")['n'] == 1


def test_overtime_types_have_their_own_days_time_and_pay(w):  # noqa: F811
    """The PS-18 types (HKU's Rigo has Casual worker, Festival Overtime and Saturdays, all on the Overtime head): each
    type its own columns and the pay the run paid for it; untyped overtime keeps its day type."""
    from decimal import Decimal

    from empora.db.models import OtRequest, OtType

    from .test_ot_types_pay import festival
    demo = w['demo']
    ram = demo['ram']
    fid = festival(w)   # Festival Overtime: x2 on its own earning, FESTIVAL_OT
    sid = str(OtType.objects.create(company_id=demo['company_id'], code='SATURDAYS', name='Saturdays', multiplier=Decimal('1.5'),
                                    component_code='OT').pk)   # on the OT line itself, as at HKU
    attendance_for(demo['sita'], P5[2], P5[3])
    attendance_for(ram, P5[2], P5[3])
    for day, minutes, tid in (('2026-08-20', 120, fid), ('2026-08-22', 60, sid)):
        OtRequest.objects.create(employee_id=ram, local_date=day, requested_min=minutes, approved_min=minutes, status='approved',
                                 assigned=True, ot_type_id=tid)
    ot_slip(ram, '2026-08-20', 120, 'working')
    ot_slip(ram, '2026-08-22', 60, 'weekly_off')
    ot_slip(ram, '2026-08-21', 90, 'working')      # no type
    run = locked(w, computed(w, {'periodId': period(w, P5)}))
    lines = {r['c']: Decimal(r['a']) for r in [
        one("""SELECT l.component_code AS c, sum(l.amount)::text AS a FROM payslip_line l JOIN payslip p ON p.id = l.payslip_id
               WHERE p.run_id = %s AND p.employee_id = %s AND l.component_code = %s GROUP BY 1""", [run, ram, code])
        for code in ('OT', 'FESTIVAL_OT')]}
    snap = one('SELECT inputs_snapshot FROM payslip WHERE run_id = %s AND employee_id = %s', [run, ram])['inputs_snapshot']
    paid = {t['name']: Decimal(t['amount']) for t in snap['otTypes']}
    assert paid['Festival Overtime'] == lines['FESTIVAL_OT'] == Decimal('576.92')   # 2 h x 30,000/208 x 2

    r = get(w['hr'], '/reports/extra-hours', {'from': P5[2], 'to': P5[3]})
    assert r.status == 200, r
    assert [c['header'] for c in r.body['columns'] if c['header'].endswith(' pay')] == [
        'Festival Overtime pay', 'Saturdays pay', 'Working day pay', 'Total pay']
    [row] = r.body['rows']
    assert (row[f'd:{fid}'], row[f't:{fid}'], row[f'p:{fid}']) == (1, '2:00', '576.92')
    assert (row[f'd:{sid}'], row[f't:{sid}'], row[f'p:{sid}']) == (1, '1:00', str(paid['Saturdays']))
    # Untyped overtime is what is left on the OT line once the Saturdays pay on it is taken out.
    assert (row['d:working'], row['t:working'], row['p:working']) == (1, '1:30', str(lines['OT'] - paid['Saturdays']))
    assert 'p:weekly_off' not in row
    # Each person's pay equals the overtime lines paid for the range.
    assert (row['days'], row['time'], Decimal(row['pay'])) == (3, '4:30', lines['OT'] + lines['FESTIVAL_OT'])
