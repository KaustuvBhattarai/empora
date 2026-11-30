"""
Pilot plant (docs/industrial-baseline.md §7): one month of a plant run the industrial way, end to end.

A plant with two production lines as org units, each with its own cost centre under the plant's. Three 8-hour shifts
(morning, afternoon, night) worked by four crews on a 2-2-2-2 rotation (two mornings, two afternoons, two nights, two
days off). The crews mix monthly staff, daily-wage casual workers and a labour supplier's worker not paid through the
company's payroll. Shift and night allowances are the company's own rules. The month is Bhadra 2083.

Asserted: the rotation covers every shift every day and its days off are weekly offs; the supplier's worker is left
out of payroll and pre-flight says so; daily wages pay the paid days; overtime is paid at each person's own rate; the
allowances follow the roster; and the labour cost adds up by cost centre.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest

from empora.attendance.weekly_off import is_weekly_off, roster_cell
from empora.core.clock import NPT
from empora.core.crypto import field_cipher
from empora.core.settings_store import get_setting, put_setting
from empora.db import models as m
from tests.core.fixtures import demo, login_as  # noqa: F401  (fixtures)
from tests.payroll.helpers import execute, get, line, one, post
from tests.web.factories import make_employee

START, END = date(2026, 8, 17), date(2026, 9, 16)      # Bhadra 2083, 31 days
DAYS = [START + timedelta(days=i) for i in range(31)]
SHIFTS = {'M': (6, 14), 'A': (14, 22), 'N': (22, 6)}
pytestmark = pytest.mark.django_db


def wf(client_token, method, path, body=None):
    import json

    from django.test import Client
    c, h = Client(), {'HTTP_AUTHORIZATION': f'Bearer {client_token}'}
    url = f'/api/v1/workforce/{path}'
    if method == 'get':
        return c.get(url, **h)
    return getattr(c, method)(url, json.dumps(body or {}), content_type='application/json', **h)


def ok(r, status=200):
    assert r.status_code == status, r.content[:400]
    return r.json()


def paperwork(emp):
    """Bank account, PAN and SSF id, which pre-flight requires of everyone paid."""
    c = field_cipher()
    execute("""UPDATE employee SET pan_enc = %s, pan_bidx = 'x', bank_account_enc = %s, bank_account_last4 = '0012',
                 bank_code = 'NMB', bank_branch = '7', ssf_id = %s, ot_eligible = true WHERE id = %s""",
            [c.encrypt('123456789', f'employee:{emp.id}:pan'), c.encrypt('001234560012', f'employee:{emp.id}:bank'),
             f'1{str(emp.id.int)[-10:]}', emp.id])


def attendance_from_roster(emp):
    """Locked attendance as the roster planned it: each shift worked in full, days off as weekly offs."""
    for r in m.Roster.objects.filter(employee=emp, local_date__range=(START, END)).values('local_date', 'shift_id', 'shift__code'):
        d, code = r['local_date'], r['shift__code']
        if code is None:
            execute("""INSERT INTO attendance_day (employee_id, local_date, version, status, worked_min, inputs_hash, locked_at)
                       VALUES (%s, %s, 1, 'WeeklyOff', 0, 'h', now())""", [emp.id, d])
            continue
        start, end = SHIFTS[code]
        first_in = datetime.combine(d, time(start), NPT)
        last_out = datetime.combine(d + timedelta(days=1) if end < start else d, time(end), NPT)
        execute("""INSERT INTO attendance_day (employee_id, local_date, version, status, worked_min, inputs_hash, locked_at,
                                               shift_id, first_in, last_out)
                   VALUES (%s, %s, 1, 'Present', 480, 'h', now(), %s, %s, %s)""", [emp.id, d, r['shift_id'], first_in, last_out])


def approved_ot(emp, day, minutes):
    execute("""INSERT INTO ot_slip (employee_id, local_date, detected_min, approved_min, status, day_type)
               VALUES (%s, %s, %s, %s, 'approved', 'working')""", [emp.id, day, minutes, minutes])


def test_a_month_at_the_pilot_plant(demo, login_as):
    hr = login_as(['hr']).token
    co = m.Company.objects.get(pk=demo['company_id'])
    # The demo's two office staff left before the month: the plant is the whole payroll.
    execute("UPDATE employee SET status = 'exited', exit_date = '2026-07-31' WHERE id = ANY(%s)", [[demo['sita'], demo['ram']]])

    # ---- the plant: two lines with their own cost centres under the plant's
    plant_cc = m.CostCentre.objects.create(company=co, code='PLANT', name_en='Pilot plant')
    line_cc = {k: m.CostCentre.objects.create(company=co, code=f'LINE-{k}', name_en=f'Line {k}', parent=plant_cc) for k in 'AB'}
    plant = m.OrgUnit.objects.create(company=co, kind='department', code='PLANT', name_en='Pilot plant', cost_centre=plant_cc)
    lines = {k: m.OrgUnit.objects.create(company=co, kind='line', code=f'L{k}', name_en=f'Line {k}', parent=plant,
                                         cost_centre=line_cc[k]) for k in 'AB'}
    shifts = {code: m.Shift.objects.create(company=co, code=code, name_en=code, start_time=time(s), end_time=time(e))
              for code, (s, e) in SHIFTS.items()}

    # ---- who works here
    casual = m.WorkerCategory.objects.create(company=co, code='CASUAL', name_en='Casual (daily wage)')
    supplier = m.Contractor.objects.create(company=co, code='SUP-1', name='Kathmandu Manpower')   # not paid through payroll
    since = date(2026, 1, 1)
    people = {
        'D1': make_employee(co, code='D1', name='Daily one', org_unit=lines['A'], since=since),
        'M1': make_employee(co, code='M1', name='Monthly one', org_unit=lines['A'], since=since),
        'M2': make_employee(co, code='M2', name='Monthly two', org_unit=lines['A'], since=since),
        'C1': make_employee(co, code='C1', name='Supplied one', org_unit=lines['A'], since=since),
        'D2': make_employee(co, code='D2', name='Daily two', org_unit=lines['B'], since=since),
        'M3': make_employee(co, code='M3', name='Monthly three', org_unit=lines['B'], since=since),
    }
    for code in ('D1', 'D2'):
        m.EmployeeAssignment.objects.filter(employee=people[code]).update(worker_category=casual)
    m.EmployeeAssignment.objects.filter(employee=people['C1']).update(engagement_type='contract_labour', contractor=supplier)
    std = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    for code, emp in people.items():
        paperwork(emp)
        daily = code.startswith('D')
        r = post(hr, '/assignments', {'employeeId': str(emp.id), 'structureVersionId': std, 'from': since.isoformat(),
                                      'baseAmounts': {} if daily else {'BASIC': '31200.00'},
                                      'wageBasis': 'daily' if daily else 'monthly', 'wageRate': '800.00' if daily else None})
        assert r.status == 201, r

    # ---- the rotation: four crews on M M A A N N - -
    pattern = ok(wf(hr, 'post', 'shift-patterns', {'code': '4C8', 'name': 'Four crews, eight days',
                                                   'days': [str(shifts[c].id) for c in 'MMAANN'] + [None, None]}), 201)['pattern']
    crews = {'A': ['D1', 'M1'], 'B': ['M2', 'C1'], 'C': ['D2'], 'D': ['M3']}
    for i, (crew_code, members) in enumerate(crews.items()):
        crew = ok(wf(hr, 'post', 'crews', {'code': crew_code, 'name': f'Crew {crew_code}', 'patternId': pattern['id'],
                                           'anchorDate': (START - timedelta(days=2 * i)).isoformat()}), 201)['crew']
        ok(wf(hr, 'post', f"crews/{crew['id']}/members", {'employeeIds': [str(people[p].id) for p in members],
                                                          'from': START.isoformat()}))
    applied = ok(wf(hr, 'post', 'rotations/apply', {'from': START.isoformat(), 'to': END.isoformat(), 'dryRun': False}))
    assert applied['written'] == 6 * 31

    # Every shift is covered every day, once, and each crew's days off are its weekly offs.
    one_per_crew = [people[c].id for c in ('D1', 'M2', 'D2', 'M3')]
    by_day: dict = {}
    for r in m.Roster.objects.filter(employee_id__in=one_per_crew).values('local_date', 'shift__code'):
        by_day.setdefault(r['local_date'], []).append(r['shift__code'])
    assert sorted(by_day) == DAYS and all(Counter(v) == Counter(['M', 'A', 'N', None]) for v in by_day.values())
    worked = Counter(m.Roster.objects.filter(employee=people['D1']).values_list('shift__code', flat=True))
    assert worked == Counter({'M': 8, 'A': 8, 'N': 8, None: 7})
    off = m.Roster.objects.filter(employee=people['D1'], shift__isnull=True).values_list('local_date', flat=True).first()
    assert is_weekly_off(off.isoformat(), [6], roster_cell(str(people['D1'].id), off.isoformat()))
    worked_saturday = next(d for d in DAYS if d.weekday() == 5 and m.Roster.objects.filter(
        employee=people['D1'], local_date=d, shift__isnull=False).exists())
    assert not is_weekly_off(worked_saturday.isoformat(), [6], roster_cell(str(people['D1'].id), worked_saturday.isoformat()))

    # ---- the month as worked, overtime approved, and the company's allowance rules
    for emp in people.values():
        attendance_from_roster(emp)
    first_morning = min(d for d, c in m.Roster.objects.filter(employee=people['D1']).values_list('local_date', 'shift__code') if c == 'M')
    approved_ot(people['D1'], first_morning, 120)
    approved_ot(people['M1'], first_morning, 60)
    put_setting(co.id, 'attendance.policy', {**(get_setting(co.id, 'attendance.policy') or {}), 'nightWindowEnabled': True})
    for rule in ({'code': 'SHIFT_ALW', 'name': 'Afternoon shift', 'kind': 'shift', 'shiftIds': [str(shifts['A'].id)],
                  'amount': '50.00', 'from': '2026-01-01'},
                 {'code': 'SHIFT_ALW', 'name': 'Night shift', 'kind': 'shift', 'shiftIds': [str(shifts['N'].id)],
                  'amount': '100.00', 'from': '2026-01-01'},
                 {'code': 'NIGHT_ALW', 'name': 'Night hours', 'kind': 'night', 'rate': '0.25', 'from': '2026-01-01'}):
        ok(wf(hr, 'post', 'allowance-rules', rule), 201)

    # ---- the pay run
    period = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 5}).body['period']['id']
    run_id = post(hr, '/runs', {'periodId': period}).body['id']
    pf = post(hr, f'/runs/{run_id}/preflight').body
    assert pf['ok'], pf['blockers']
    left_out = next(w for w in pf['warnings'] if w['code'] == 'not_paid_through_payroll')
    assert [e.split(':')[0] for e in left_out['employees']] == ['C1']
    assert post(hr, f'/runs/{run_id}/compute').status == 200
    slips = {s['emp_code']: s for s in get(hr, f'/runs/{run_id}').body['payslips']}
    assert sorted(slips) == ['D1', 'D2', 'M1', 'M2', 'M3']                # the supplier's worker is not paid here

    def lines_of(code):
        return get(hr, f"/payslips/{slips[code]['id']}").body['lines']

    d1, m1 = lines_of('D1'), lines_of('M1')
    # Daily wage: 31 paid days (weekly offs included, the default) × 800; overtime at 800 ÷ 8 an hour.
    assert line(d1, 'BASIC') == '24800.00' and line(d1, 'OT') == '300.00'
    # Monthly: 31,200 ÷ 208 = 150 an hour, overtime at 1.5 times.
    assert line(m1, 'BASIC') == '31200.00' and line(m1, 'OT') == '225.00'
    # Crew A worked 8 afternoons and 8 nights: 8 × 50 + 8 × 100 in shift allowance, and 6 night hours (22:00 to 04:00)
    # per night at a quarter of each person's own hourly wage.
    assert line(d1, 'SHIFT_ALW') == line(m1, 'SHIFT_ALW') == '1200.00'
    assert line(d1, 'NIGHT_ALW') == '1200.00'                             # 48 h × 0.25 × 100
    assert line(m1, 'NIGHT_ALW') == '1800.00'                             # 48 h × 0.25 × 150

    # ---- labour cost by cost centre, as each payslip recorded where the person worked
    totals = ok(wf(hr, 'get', f'cost-centre-totals?runId={run_id}'))
    rows = {r['costCentre']: r for r in totals['costCentres']}
    assert set(rows) == {'LINE-A Line A', 'LINE-B Line B'}
    assert (rows['LINE-A Line A']['headcount'], rows['LINE-B Line B']['headcount']) == (3, 2)
    gross = {code: Decimal(s['gross']) for code, s in slips.items()}
    assert Decimal(rows['LINE-A Line A']['gross']) == gross['D1'] + gross['M1'] + gross['M2']
    assert Decimal(rows['LINE-B Line B']['gross']) == gross['D2'] + gross['M3']
    allowances = sum((Decimal(line(lines_of(c), k) or '0') for c in ('D1', 'M1', 'M2') for k in ('SHIFT_ALW', 'NIGHT_ALW')),
                     Decimal('0'))
    assert Decimal(rows['LINE-A Line A']['allowances']) == allowances
    assert totals['total']['headcount'] == 5
    placed = one('SELECT inputs_snapshot FROM payslip WHERE run_id = %s AND employee_id = %s',
                 [run_id, people['D1'].id])['inputs_snapshot']['placement']
    assert (placed['costCentreCode'], placed['costCentreSource'], placed['workerCategory']) == ('LINE-A', 'unit', 'Casual (daily wage)')
