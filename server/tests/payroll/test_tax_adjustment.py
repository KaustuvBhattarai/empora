"""PP-12: Rigo's Tax Adjustment. Signed inputs on TDS_ADJ and SST_ADJ, each with a reason, change this month's income tax
and SST after they are worked out, never below 0; the adjusted tax enters the year-to-date, so later months spread the
rest; removing every adjustment restores the calculated tax."""
from __future__ import annotations

from decimal import Decimal

from .helpers import attendance_for, delete, execute, get, post
from .test_payroll_exceptions import P5, P6, computed, locked, period, slip, w  # noqa: F401  (w is the fixture)


def _amount(s, code) -> Decimal:
    return Decimal(next((ln['amount'] for ln in s['lines'] if ln['code'] == code), '0'))


def _setup(w):
    ram = w['demo']['ram']
    execute("UPDATE employee SET regime = 'none' WHERE id = %s", [ram])
    execute("""UPDATE salary_assignment SET base_amounts = '{"BASIC": "150000.00", "DA": "7380.00"}'::jsonb WHERE employee_id = %s""", [ram])
    for p in (P5, P6):
        attendance_for(w['demo']['sita'], p[2], p[3])
        attendance_for(ram, p[2], p[3])
    return ram


def _adjust(w, run_id, ram, code, amount, note='Correction agreed with the tax office'):
    return post(w['hr'], f'/runs/{run_id}/inputs', {'inputs': [
        {'employeeId': ram, 'componentCode': code, 'amount': amount, **({'note': note} if note else {})}]})


def _recompute(w, run_id, ram):
    assert post(w['hr'], f'/runs/{run_id}/compute').status == 200
    return slip(w, run_id, ram)


def test_an_adjustment_changes_this_months_tax_by_exactly_its_amount_and_removing_them_restores_it(w):
    ram = _setup(w)
    run = computed(w, {'periodId': period(w, P5)})
    s = slip(w, run, ram)
    tds, sst = _amount(s, 'TDS'), _amount(s, 'SST')
    assert tds > 0 and sst > 0
    # The input picker offers both; each needs a reason; they cannot be pay heads.
    heads = get(w['hr'], f'/runs/{run}/input-heads', {'employeeId': ram}).body['codes']
    assert 'TDS_ADJ' in heads and 'SST_ADJ' in heads
    assert _adjust(w, run, ram, 'TDS_ADJ', '1000.00', note=None).status == 400
    assert post(w['hr'], '/components', {'code': 'TDS_ADJ', 'nameEn': 'x', 'type': 'deduction'}).status == 400

    assert _adjust(w, run, ram, 'TDS_ADJ', '1000.00').status == 201
    assert _adjust(w, run, ram, 'SST_ADJ', '-999999.00').status == 201
    s = _recompute(w, run, ram)
    assert _amount(s, 'TDS') == tds + 1000 and _amount(s, 'SST') == 0          # never below 0
    assert Decimal(s['payslip']['tds']) == tds + 1000
    text = next(e['text'] for e in s['payslip']['explain'] if e['code'] == 'TDS')
    assert f'{tds:.2f} adjusted by +1000.00 (tax adjustment) = {tds + 1000:.2f}' in text
    row = next(r for r in get(w['hr'], f'/runs/{run}/tax').body['rows'] if r['employeeId'] == ram)
    assert (Decimal(row['tds']), Decimal(row['sst']), row['tdsAdjustment'], row['sstAdjustment']) == (tds, sst, '1000.00', '-999999.00')
    assert (Decimal(row['adjustedTds']), Decimal(row['adjustedSst']), row['adjusted']) == (tds + 1000, 0, True)

    removed = delete(w['hr'], f'/runs/{run}/tax-adjustments')
    assert removed.status == 200 and removed.body['removed'] == 2
    s = _recompute(w, run, ram)
    assert (_amount(s, 'TDS'), _amount(s, 'SST')) == (tds, sst)


def test_the_remaining_months_spread_what_is_left_after_an_adjustment(w):
    ram = _setup(w)
    run = computed(w, {'periodId': period(w, P5)})
    tds = _amount(slip(w, run, ram), 'TDS')
    assert _adjust(w, run, ram, 'TDS_ADJ', '1100.00').status == 201
    assert _amount(_recompute(w, run, ram), 'TDS') == tds + 1100
    locked(w, run)
    nxt = _amount(slip(w, computed(w, {'periodId': period(w, P6)}), ram), 'TDS')
    # The 1,100 withheld early is spread over the 10 months left (Ashwin to Ashadh): 110 less each month.
    assert abs((tds - nxt) - 110) <= 1
