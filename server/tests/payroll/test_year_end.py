"""PP-28 (docs/rigo-parity/07-payroll-processing.md): the year-end checks of an Ashadh run's pre-flight (Rigo's Year End
Payroll Approval box), each with its count; none in other months."""
from __future__ import annotations

from engines.bs_calendar import bs_month_bounds
from empora.db.models import (CitChangeRequest, CitPlan, DonationEntry, EducationFeeEntry, PayrollOpeningBalance,
                              TaxDeclaration)

from .helpers import attendance_for, execute, get, one, post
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
                   'joiners_without_opening': (1, ['E002']), 'education_fees_pending': (0, []), 'donations_pending': (0, []),
                   'cit_plan_short': (0, []), 'cit_requests_pending': (0, [])}
    assert all(c['label'] and c['hint'] for c in ye['checks'])
    # The check is kept with the run's pre-flight, so the Approve step shows it too.
    assert post(w['hr'], f'/runs/{run}/cancel', {'reason': 'checked the year end'}).status == 200
    attendance_for(sita, ashadh[2], ashadh[3])
    attendance_for(ram, ashadh[2], ashadh[3])
    again = computed(w, {'periodId': period(w, ashadh)})
    assert {c['code'] for c in get(w['hr'], f'/runs/{again}').body['run']['preflight']['yearEnd']['checks']} == set(got)


def test_ashadh_checks_education_fees_donations_and_cit_plans(w):  # noqa: F811
    """The checks PP-4, PP-20 and PP-18 add: entries of the year still waiting (they reduce no tax until approved, and
    after Ashadh they count for no year), CIT plans the year's payslips fell short of, CIT requests not yet decided."""
    demo = w['demo']
    cid, sita, ram = demo['company_id'], demo['sita'], demo['ram']
    jestha, ashadh = _p(2083, 2), _p(2083, 3)
    regular(w, jestha)   # Jestha deducted no CIT
    kid = one("INSERT INTO employee_family (employee_id, name, relation) VALUES (%s, 'Asha', 'daughter') RETURNING id", [sita])['id']
    EducationFeeEntry.objects.create(company_id=cid, employee_id=sita, family_id=kid, fiscal_year_start=2082)
    # Approved, or of another year: not listed.
    EducationFeeEntry.objects.create(company_id=cid, employee_id=ram, family_id=kid, fiscal_year_start=2082, status='approved')
    EducationFeeEntry.objects.create(company_id=cid, employee_id=ram, family_id=kid, fiscal_year_start=2083)
    DonationEntry.objects.create(company_id=cid, employee_id=ram, fiscal_year_start=2082, donation_date='2026-06-01',
                                 kind='exempt_entity', institution='School trust', amount='5000.00')
    DonationEntry.objects.create(company_id=cid, employee_id=sita, fiscal_year_start=2082, donation_date='2026-06-01',
                                 kind='exempt_entity', institution='School trust', amount='5000.00', status='rejected')
    # Ram's plan: 2,000 in Jestha and Ashadh (nothing else); Jestha deducted none, so the plan is not met.
    months = ['0.00'] * 12
    months[10], months[11] = '2000.00', '2000.00'
    CitPlan.objects.create(employee_id=ram, fiscal_year_start=2082, method='fixed', amount='2000.00', months=months)
    # Sita's plan has nothing due before Ashadh: met by this run's own amount. Her declaration is not checked, the plan is.
    CitPlan.objects.create(employee_id=sita, fiscal_year_start=2082, method='fixed', amount='1500.00',
                           months=['0.00'] * 11 + ['1500.00'])
    TaxDeclaration.objects.create(employee_id=sita, fiscal_year_start=2082, cit_monthly='1000.00', status='verified')
    CitChangeRequest.objects.create(employee_id=sita, fiscal_year_start=2082, amount='3000.00', from_month=12, reason='more')

    run = post(w['hr'], '/runs', {'periodId': period(w, ashadh)}).body['id']
    got = {c['code']: (c['count'], c['employees'], c.get('to')) for c in post(w['hr'], f'/runs/{run}/preflight').body['yearEnd']['checks']}
    assert got['education_fees_pending'] == (1, ['E001'], '/payroll/education-fees')
    assert got['donations_pending'] == (1, ['E002'], '/payroll/declarations')
    assert got['cit_plan_short'] == (1, ['E002'], '/payroll/declarations?view=cit')
    assert got['cit_requests_pending'] == (1, ['E001'], '/payroll/declarations?view=cit')
    assert got['cit_short'][:2] == (0, [])
    # Not Ashadh: no year-end checks at all.
    assert post(w['hr'], f'/runs/{run}/cancel', {'reason': 'checked the year end'}).status == 200
    shrawan = post(w['hr'], '/runs', {'periodId': period(w, _p(2083, 4))}).body['id']
    assert 'yearEnd' not in post(w['hr'], f'/runs/{shrawan}/preflight').body
