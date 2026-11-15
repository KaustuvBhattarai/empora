"""
Pay figures outside HR and payroll (WP9, SEC-A-20; docs/security/remediation/WP9-scoping.md): an executive sees no pay
where the company hides pay from executives, and otherwise no figure about fewer than five people, in insights, its
exports and the Overview's payroll tile. HR keeps every figure. Managers no longer reach the Overview (note 6).
"""
import pytest

from hajiri.insights.services import MIN_PAY_GROUP
from tests.insights.helpers import client_for, engage_world
from tests.support.sql import execute, one


@pytest.fixture
def w(demo, login_as):
    w = engage_world(demo, login_as)
    execute("UPDATE employee SET join_date = '2020-01-01' WHERE join_date IS NULL")
    w['exec'] = login_as(['executive'])
    return w


def _pay(demo, month: dict, people: list[str], *, status: str = 'locked', run_type: str = 'regular', gross: str = '40000') -> None:
    y, m = (int(x) for x in month['key'].split('-'))
    period = one("""INSERT INTO payroll_period (company_id, bs_year, bs_month, start_ad, end_ad, days)
                    VALUES (%s, %s, %s, %s, %s, 30) ON CONFLICT (company_id, bs_year, bs_month) DO UPDATE SET days = 30
                    RETURNING id""", [demo['company_id'], y, m, month['startAd'], month['endAd']])
    run = one('INSERT INTO payroll_run (company_id, period_id, run_type, status) VALUES (%s, %s, %s, %s) RETURNING id',
              [demo['company_id'], period['id'], run_type, status])
    for e in people:
        execute("""INSERT INTO payslip (run_id, employee_id, inputs_snapshot, bs_days_in_month, paid_days, gross, taxable, tds,
                                        employer_statutory, total_deductions, net)
                   VALUES (%s, %s, '{}', 30, 30, %s, %s, 1000, 4000, 5000, 35000)""", [run['id'], e, gross, gross])


def _hide_pay(demo, hide: bool) -> None:
    execute("""INSERT INTO company_setting (company_id, key, value) VALUES (%s, 'group.policy', %s::jsonb)
               ON CONFLICT (company_id, key) DO UPDATE SET value = EXCLUDED.value""",
            [demo['company_id'], '{"hidePayFromExecutives": %s}' % ('true' if hide else 'false')])


def test_small_groups_are_not_shown_to_an_executive(w, demo):
    hr, ex = client_for(w['hr']), client_for(w['exec'])
    months = hr.get('/api/v1/insights').json()['months']
    everyone = [demo['sita'], demo['ram'], *w['extra']]                   # ENG: 5 people, OPS: 2
    _pay(demo, months[-3], everyone)
    _pay(demo, months[-2], [demo['sita'], demo['ram']])                  # two people paid: their pay is not shown
    full = hr.get('/api/v1/insights').json()
    assert full['pay'] == 'shown' and full['cost'][-2]['totalCost'] == 88000.0
    assert sorted(d['people'] for d in full['costByDepartment']) == [2, 5]
    b = ex.get('/api/v1/insights').json()
    assert b['pay'] == 'grouped' and MIN_PAY_GROUP == 5
    assert b['cost'][-3]['totalCost'] == 7 * 44000.0 and b['cost'][-3]['suppressed'] is False
    assert b['cost'][-2] | {'people': 2} == b['cost'][-2] and b['cost'][-2]['totalCost'] is None and b['cost'][-2]['suppressed']
    assert next(k for k in b['kpis'] if k['key'] == 'cost')['value'] is None       # the last locked month is hidden
    # OPS (2 people) is joined with ENG so neither department's cost can be worked out from the other.
    assert b['costByDepartment'] == [{'label': '2 smaller departments', 'totalCost': 5 * 44000.0 + 2 * 44000.0 + 2 * 44000.0,
                                      'people': 7}]
    # One department filtered: under five people paid, so nothing about them.
    ops = ex.get('/api/v1/insights', {'orgUnitId': w['dept_b']}).json()
    assert [m['totalCost'] for m in ops['cost'] if m['people']] == [None] and ops['costByDepartment'] == []
    assert ex.get('/api/v1/insights/export/cost').status_code == 200


def test_an_executive_sees_no_pay_where_the_company_hides_it(w, demo):
    hr, ex = client_for(w['hr']), client_for(w['exec'])
    months = hr.get('/api/v1/insights').json()['months']
    _pay(demo, months[-2], [demo['sita'], demo['ram'], *w['extra']])
    _hide_pay(demo, True)
    b = ex.get('/api/v1/insights').json()
    assert b['pay'] == 'hidden' and all(m['totalCost'] is None and m['tds'] is None for m in b['cost'])
    assert b['costByDepartment'] == [] and next(k for k in b['kpis'] if k['key'] == 'cost')['value'] is None
    assert ex.get('/api/v1/insights/export/cost').status_code == 403
    assert ex.get('/api/v1/insights/export/costByDepartment').status_code == 403
    assert ex.get('/api/v1/dashboard/executive').json()['lastPayrollRun'] is None
    assert hr.get('/api/v1/insights').json()['cost'][-2]['totalCost'] == 7 * 44000.0     # HR always sees pay
    assert hr.get('/api/v1/dashboard/executive').json()['lastPayrollRun']['headcount'] == 7
    _hide_pay(demo, False)
    assert ex.get('/api/v1/dashboard/executive').json()['lastPayrollRun']['headcount'] == 7


def test_the_overview_payroll_tile_shows_an_executive_only_a_locked_regular_run_of_five_or_more(w, demo):
    hr, ex = client_for(w['hr']), client_for(w['exec'])
    months = hr.get('/api/v1/insights').json()['months']
    _pay(demo, months[-3], [demo['sita'], demo['ram'], *w['extra']])
    _pay(demo, months[-2], [demo['sita']], run_type='final_settlement')         # one person's settlement
    _pay(demo, months[-2], [demo['sita'], demo['ram'], *w['extra']], status='draft')
    tile = ex.get('/api/v1/dashboard/executive').json()['lastPayrollRun']
    assert (tile['status'], tile['run_type'], tile['headcount']) == ('locked', 'regular', 7)
    execute("UPDATE payroll_run SET status = 'draft' WHERE run_type = 'regular' AND status = 'locked'")
    _pay(demo, months[-1], [demo['sita'], demo['ram']])                          # locked, but two people
    assert ex.get('/api/v1/dashboard/executive').json()['lastPayrollRun'] is None
    assert client_for(w['ram']).get('/api/v1/dashboard/executive').status_code == 403   # managers: not company-wide
