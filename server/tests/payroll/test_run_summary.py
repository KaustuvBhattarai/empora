"""The approver's month-on-month Pay Summary (docs/rigo-parity/07-payroll-processing.md PP-10; empora/payroll/run_summary.py)."""
from __future__ import annotations

from decimal import Decimal as D

from .helpers import attendance_for, execute, get, post
from .test_payroll_exceptions import P5, P6, computed, period, regular, w  # noqa: F401  (w is the fixture)


def test_heads_month_on_month_and_counts(w):
    demo = w['demo']
    regular(w, P5)
    # Ashwin: Sita has two unpaid days and a bonus input; Ram joins (by date) this month and gets a raise.
    attendance_for(demo['sita'], P6[2], P6[3], absent=('2026-09-21', '2026-09-22'))
    attendance_for(demo['ram'], P6[2], P6[3])
    execute("UPDATE employee SET join_date = '2026-09-17' WHERE id = %s", [demo['ram']])
    run_id = post(w['hr'], '/runs', {'periodId': period(w, P6)}).body['id']
    assert post(w['hr'], f'/runs/{run_id}/inputs', {'inputs': [{'employeeId': demo['sita'], 'componentCode': 'BONUS',
                                                                'amount': '5000.00'}]}).status == 201
    assert post(w['hr'], f'/runs/{run_id}/compute').status == 200
    s = get(w['hr'], f'/runs/{run_id}/summary').body
    assert s['lastMonth'] and s['thisMonth'] != s['lastMonth']

    # Head totals equal both runs' salary-sheet totals.
    this_sheet = get(w['hr'], f'/runs/{run_id}/salary-sheet').body['totals']
    prev_id = next(r['id'] for r in get(w['hr'], '/runs').body['runs'] if r['id'] != run_id)
    last_sheet = get(w['hr'], f'/runs/{prev_id}/salary-sheet').body['totals']
    by = {(h['kind'], h['code'] or h['name']): h for h in s['heads']}
    assert by[('total', 'Net pay')]['thisMonth'] == this_sheet['net'] and by[('total', 'Net pay')]['lastMonth'] == last_sheet['net']
    assert by[('total', 'Gross pay')]['thisMonth'] == this_sheet['gross']
    assert by[('earning', 'BASIC')]['thisMonth'] == this_sheet['earnings']['BASIC']
    assert by[('earning', 'BASIC')]['lastMonth'] == last_sheet['earnings']['BASIC']
    net = by[('total', 'Net pay')]
    assert D(net['change']) == D(net['thisMonth']) - D(net['lastMonth'])
    # Change % is blank when last month is zero (the bonus is new this month).
    bonus = by[('earning', 'BONUS')]
    assert bonus['lastMonth'] == '0.00' and bonus['changePercent'] is None and bonus['thisMonth'] == '5000.00'

    # Each count's list has exactly that many people.
    counts = {c['key']: c for c in s['counts']}
    for c in s['counts']:
        assert c['count'] == len(c['people'])
    assert counts['employees']['count'] == 2
    assert [p['employeeId'] for p in counts['unpaidDays']['people']] == [demo['sita']]
    assert [p['employeeId'] for p in counts['inputs']['people']] == [demo['sita']]
    assert [p['employeeId'] for p in counts['joiners']['people']] == [demo['ram']]
    assert counts['leavers']['count'] == 0
    assert set(counts['employees']['people'][0]) == {'employeeId', 'empCode', 'name', 'designation'}


def test_first_month_has_no_last_month(w):
    attendance_for(w['demo']['sita'], P5[2], P5[3])
    attendance_for(w['demo']['ram'], P5[2], P5[3])
    run_id = computed(w, {'periodId': period(w, P5)})
    s = get(w['hr'], f'/runs/{run_id}/summary').body
    assert s['lastMonth'] is None and all(h['lastMonth'] is None and h['changePercent'] is None for h in s['heads'])
