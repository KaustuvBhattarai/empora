"""PP-28 (docs/rigo-parity/07-payroll-processing.md): the year-end checks of an Ashadh run's pre-flight (Rigo's Year End
Payroll Approval box), each with its count; none in other months."""
from __future__ import annotations

from engines.bs_calendar import bs_month_bounds
from empora.db.models import PayrollOpeningBalance, TaxDeclaration

from .helpers import attendance_for, execute, get, post
from .test_payroll_exceptions import computed, period, regular, w  # noqa: F401  (w is the fixture)


def _p(year: int, month: int) -> tuple:
    b = bs_month_bounds(year, month)
    return (year, month, b['startAd'], b['endAd'])


def test_ashadh_lists_each_year_end_check_with_its_count(w):  # noqa: F811
    demo = w['demo']
    sita, ram = demo['sita'], demo['ram']
    jestha, ashadh = _p(2083, 2), _p(2083, 3)
    earlier = regular(w, jestha)
    assert 'yearEnd' not in get(w['hr'], f'/runs/{earlier}').body['run']['preflight']
    # Ram joined during FY 2082/83 with no opening incomes; he declared CIT of 1,000 a month that Jestha did not deduct.
    execute("UPDATE employee SET join_date = '2025-10-01' WHERE id = %s", [ram])
    execute("UPDATE employee SET join_date = '2020-01-01' WHERE id = %s", [sita])
    TaxDeclaration.objects.create(employee_id=ram, fiscal_year_start=2082, cit_monthly='1000.00', status='verified')
    # Sita's tax savings wait for HR; her festival allowance came with her opening balance.
    execute('INSERT INTO tax_declaration_request (company_id, employee_id, fiscal_year_start) VALUES (%s, %s, 2082)',
            [demo['company_id'], sita])
    PayrollOpeningBalance.objects.create(company_id=demo['company_id'], employee_id=sita, fiscal_year_start=2082, festival_paid=True)

    run = post(w['hr'], '/runs', {'periodId': period(w, ashadh)}).body['id']
    pf = post(w['hr'], f'/runs/{run}/preflight').body
    ye = pf['yearEnd']
    assert ye['fiscalYear'] == '2082/83'
    got = {c['code']: (c['count'], c['employees']) for c in ye['checks']}
    assert got == {'pending_tax_savings': (1, ['E001']), 'cit_short': (1, ['E002']), 'festival_unpaid': (1, ['E002']),
                   'joiners_without_opening': (1, ['E002'])}
    assert all(c['label'] and c['hint'] for c in ye['checks'])
    # The check is kept with the run's pre-flight, so the Approve step shows it too.
    assert post(w['hr'], f'/runs/{run}/cancel', {'reason': 'checked the year end'}).status == 200
    attendance_for(sita, ashadh[2], ashadh[3])
    attendance_for(ram, ashadh[2], ashadh[3])
    again = computed(w, {'periodId': period(w, ashadh)})
    assert {c['code'] for c in get(w['hr'], f'/runs/{again}').body['run']['preflight']['yearEnd']['checks']} == set(got)
