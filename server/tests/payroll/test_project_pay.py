"""PR-26: project pay distribution (Rigo: Project Pay Distribution). Each person's locked gross pay is split by the
allocation in force in its month; someone with no allocation is Unallocated; the summary is the detail totalled by
project."""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from .helpers import one
from .test_education_fee import call
from .test_payroll_exceptions import P5, regular, w  # noqa: F401  (w is a fixture)

ALLOC = '/api/v1/payroll/project-allocations'
REPORT = '/api/v1/payroll/reports/project-pay'


def test_pay_is_split_by_allocation_and_the_rest_is_unallocated(w):  # noqa: F811
    hr, demo = w['hr'], w['demo']
    cid = demo['company_id']
    p1 = str(one("INSERT INTO time_project (company_id, code, name) VALUES (%s, 'P1', 'Water supply') RETURNING id", [cid])['id'])
    p2 = str(one("INSERT INTO time_project (company_id, code, name) VALUES (%s, 'P2', 'Schools') RETURNING id", [cid])['id'])
    old = str(one("INSERT INTO time_project (company_id, code, name, status) VALUES (%s, 'P9', 'Closed', 'archived') RETURNING id",
                  [cid])['id'])
    listed = call('get', hr, ALLOC).json()
    assert [p['code'] for p in listed['projects']] == ['P1', 'P2'] and listed['allocations'] == []
    body = {'employeeId': demo['sita'], 'bsYear': 2083, 'bsMonth': 5,
            'lines': [{'projectId': p1, 'share': '60'}, {'projectId': p2, 'share': '33.33'}]}
    assert call('put', hr, ALLOC, {**body, 'lines': [{'projectId': p1, 'share': '60'}, {'projectId': p2, 'share': '50'}]}).status_code == 400
    assert call('put', hr, ALLOC, {**body, 'lines': [{'projectId': old, 'share': '10'}]}).status_code == 400
    assert call('put', hr, ALLOC, body).status_code == 200
    # From Ashwin all of Sita's pay goes to P2; it does not change Bhadra.
    assert call('put', hr, ALLOC, {**body, 'bsMonth': 6, 'lines': [{'projectId': p2, 'share': '100'}]}).status_code == 200
    rows = call('get', hr, ALLOC).json()['allocations']
    assert [(r['from'], r['allocated']) for r in rows] == [('Ashwin 2083', '100.00'), ('Bhadra 2083', '93.33')]

    regular(w, P5)
    gross = {r['emp_code']: Decimal(r['gross']) for r in [
        one("""SELECT e.emp_code, p.gross FROM payslip p JOIN employee e ON e.id = p.employee_id
               WHERE e.id = %s AND p.run_id IN (SELECT id FROM payroll_run WHERE locked_at IS NOT NULL)""", [emp])
        for emp in (demo['sita'], demo['ram'])]}
    detail = call('get', hr, f'{REPORT}?from=2083-05&to=2083-05&view=detail').json()
    by_person = defaultdict(Decimal)
    for r in detail['rows']:
        by_person[r['empCode']] += Decimal(r['amount'])
    # Each person's allocated amounts add up to their gross pay.
    assert dict(by_person) == gross
    sita = {r['code']: r for r in detail['rows'] if r['empCode'] == 'E001'}
    assert sita['P1']['amount'] == f"{gross['E001'] * Decimal('0.6'):.2f}" and sita['P1']['share'] == '60.00'
    assert sita['']['project'] == 'Unallocated' and sita['']['share'] == '6.67'
    # Ram has no allocation: all of his pay is Unallocated, and he is listed.
    assert [(r['project'], r['share']) for r in detail['rows'] if r['empCode'] == 'E002'] == [('Unallocated', '100.00')]
    assert [u['empCode'] for u in detail['unallocated']] == ['E001', 'E002']
    # The summary equals the detail totalled by project.
    summary = call('get', hr, f'{REPORT}?from=2083-05&to=2083-05').json()
    totals = defaultdict(Decimal)
    for r in detail['rows']:
        totals[r['code']] += Decimal(r['amount'])
    assert {r['code']: Decimal(r['amount']) for r in summary['rows']} == dict(totals)
    assert Decimal(summary['total']) == sum(gross.values())
    csv = call('get', hr, f'{REPORT}?from=2083-05&to=2083-05&view=summary&format=csv')
    assert csv.status_code == 200 and 'text/csv' in csv['Content-Type'] and b'Unallocated' in csv.content
    assert call('get', hr, f'{REPORT}?from=2083-06&to=2083-05').status_code == 400
