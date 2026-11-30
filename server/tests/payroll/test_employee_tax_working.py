"""PR-14: Rigo's Employee Tax Summary (one payslip's tax line by line, from what it stored) and Employee Annual Tax
Details (Actual months as stored, Forecast months repeating the latest projection)."""
from __future__ import annotations

from decimal import Decimal

from .helpers import attendance_for, execute, get
from .test_payroll_exceptions import P5, P6, computed, period, regular, slip, w  # noqa: F401  (w is the fixture)


def _rows(r) -> dict:
    return {x['key']: x for x in r.body['rows']}


def _setup(w):
    ram = w['demo']['ram']
    execute("UPDATE employee SET regime = 'none' WHERE id = %s", [ram])
    execute("""UPDATE salary_assignment SET base_amounts = '{"BASIC": "150000.00", "DA": "7380.00"}'::jsonb WHERE employee_id = %s""", [ram])
    return ram


def test_the_summary_works_out_the_months_tax_from_what_the_payslip_stored(w):
    ram, sita = _setup(w), w['demo']['sita']
    run = regular(w, P5)
    r = get(w['hr'], '/reports/employee-tax', {'employeeId': ram, 'bsYear': 2083, 'bsMonth': 5})
    assert r.status == 200, r
    assert r.body['status'] == 'Actual'
    rows = _rows(r)
    s = slip(w, run, ram)
    assert Decimal(rows['tdsThisMonth']['amount']) == Decimal(s['payslip']['tds'])
    bands = [Decimal(v['amount']) for k, v in rows.items() if k.startswith('band')]
    assert abs(sum(bands) - Decimal(rows['grossTax']['amount'])) <= Decimal('0.05')
    assert rows['head:BASIC']['description'] == 'Regular: 150000.00 now + 150000.00 × 10 months'
    assert Decimal(rows['sstThisMonth']['amount']) + Decimal(rows['incomeTaxThisMonth']['amount']) == Decimal(s['payslip']['tds'])
    # Sita contributes to the SSF: the retirement rows show the actual amount, the limit, one third and the smallest used.
    rows = _rows(get(w['hr'], '/reports/employee-tax', {'employeeId': sita, 'bsYear': 2083, 'bsMonth': 5}))
    parts = [Decimal(rows[k]['amount']) for k in ('rfActual', 'rfLimit', 'rfThird')]
    assert parts[0] > 0 and Decimal(rows['rfUsed']['amount']) == min(parts)
    assert get(w['hr'], '/reports/employee-tax', {'employeeId': ram, 'bsYear': 2083, 'bsMonth': 9}).status == 404


def test_the_year_is_actual_up_to_the_last_locked_month_and_forecast_after(w):
    ram = _setup(w)
    run = regular(w, P5)
    stored = slip(w, run, ram)
    attendance_for(w['demo']['sita'], P6[2], P6[3])
    attendance_for(ram, P6[2], P6[3])
    computed(w, {'periodId': period(w, P6)})     # calculated, not locked: still a forecast
    r = get(w['hr'], '/reports/employee-annual-tax', {'employeeId': ram, 'fiscalYearStart': 2083})
    assert r.status == 200, r
    months = r.body['months']
    assert [m['kind'] for m in months] == ['Actual', 'Actual'] + ['Forecast'] * 10
    assert months[0]['values']['tds'] == '0.00'
    bhadra = months[1]['values']
    assert bhadra['tds'] == stored['payslip']['tds'] and bhadra['projected'] == stored['tax']['projectedAnnualTaxable']
    t = stored['tax']
    expected = Decimal(t['sstThisMonth']) + Decimal(t['incomeTaxThisMonth'])
    assert all(Decimal(m['values']['tds']) == expected for m in months[2:])
