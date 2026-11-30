"""PR-23 (docs/rigo-parity/09-payroll-reports.md): dated remote-area postings, their deduction by days in the fiscal
year, Rigo's Remote Area Employees report, and the payslip's tax working deducting the report's total."""
from __future__ import annotations

from datetime import date, timedelta

from engines.bs_calendar import bs_month_bounds, fiscal_year
from engines.payroll.numeric import D, to_dp
from empora.db.models import RuleVersion
from empora.payroll.services import approve_rule_version

from .helpers import attendance_for, delete, execute, get, one, patch, post
from .test_payroll_exceptions import computed, period, slip, w  # noqa: F401  (w is the fixture)

FY = fiscal_year(2082)


def test_postings_report_and_tax_working_agree(w):  # noqa: F811
    hr, demo = w['hr'], w['demo']
    ram, sita = demo['ram'], demo['sita']
    start, end = date.fromisoformat(FY.start_ad), date.fromisoformat(FY.end_ad)
    year_days = (end - start).days + 1
    half = (start + timedelta(days=181)).isoformat()                  # 182 days in class A
    a = post(hr, '/remote-area-postings', {'employeeId': ram, 'from': FY.start_ad, 'to': half, 'areaClass': 'A',
                                           'branchId': demo['branch_id'], 'localBody': 'Simikot'})
    assert a.status == 201, a
    assert a.body['posting']['localBody'] == 'Simikot' and a.body['posting']['areaClass'] == 'A'
    # Stints of one person never overlap.
    assert post(hr, '/remote-area-postings', {'employeeId': ram, 'from': half, 'areaClass': 'B'}).status == 409
    # A later stint in class E (Rs 10,000 in the Income Tax Rules 2059, as the code defaults have it since AT-19).
    later = (start + timedelta(days=200)).isoformat()
    e = post(hr, '/remote-area-postings', {'employeeId': ram, 'from': later, 'to': (start + timedelta(days=209)).isoformat(),
                                           'areaClass': 'E', 'province': 'Karnali', 'district': 'Humla'})
    assert e.status == 201, e
    execute("UPDATE employee SET remote_area_class = 'B' WHERE id = %s", [sita])     # a profile class, no postings
    assert [p['areaClass'] for p in get(hr, '/remote-area-postings', {'employeeId': ram}).body['postings']] == ['E', 'A']

    r = get(hr, '/reports/remote-area', {'fiscalYearStart': 2082})
    assert r.status == 200, r
    assert [c['header'] for c in r.body['columns']] == ['SN', 'EID', 'Employee Name', 'From', 'To', 'Days', 'Province',
                                                        'District', 'Local Body', 'Class', 'Amount', 'Source']
    rows = {(x['empCode'], x['areaClass']): x for x in r.body['rows']}
    half_amount = to_dp(D(50000) * D(182) / D(year_days), 2)
    e_amount = to_dp(D(10000) * D(10) / D(year_days), 2)
    # The year is pro-rated once, as the tax working does: the stretches' amounts may differ from it by a paisa.
    ram_total = to_dp((D(50000) * D(182) + D(10000) * D(10)) / D(year_days), 2)
    assert rows[('E002', 'A')]['days'] == 182 and rows[('E002', 'A')]['amount'] == f'{half_amount:.2f}'
    assert rows[('E002', 'E')]['days'] == 10 and rows[('E002', 'E')]['amount'] == f'{e_amount:.2f}'
    assert rows[('E002', 'E')]['district'] == 'Humla'
    assert rows[('E002', 'A')]['total'] == f'{ram_total:.2f}'
    assert rows[('E001', 'B')]['amount'] == '40000.00' and rows[('E001', 'B')]['source'] == 'Profile class'
    assert not any('has no amount' in n for n in r.body['notes'])
    assert r.body['footer'][0]['amount'] == f'{ram_total + 40000:.2f}'

    # The payslip's tax working deducts the report's total for each person.
    b = bs_month_bounds(2083, 3)
    attendance_for(sita, b['startAd'], b['endAd'])
    attendance_for(ram, b['startAd'], b['endAd'])
    run = computed(w, {'periodId': period(w, (2083, 3, b['startAd'], b['endAd']))})
    assert slip(w, run, ram)['tax']['remoteAreaDeduction'] == f'{ram_total:.2f}'
    assert slip(w, run, sita)['tax']['remoteAreaDeduction'] == '40000.00'

    # Changed, then removed; both audited.
    pid = a.body['posting']['id']
    ch = patch(hr, f'/remote-area-postings/{pid}', {'employeeId': ram, 'from': FY.start_ad, 'to': half, 'areaClass': 'B'})
    assert ch.status == 200 and ch.body['posting']['areaClass'] == 'B'
    assert delete(hr, f"/remote-area-postings/{e.body['posting']['id']}").status == 200
    assert one("SELECT count(*)::int AS n FROM audit_log WHERE table_name = 'remote_area_posting'")['n'] == 4

    # A rule without proration gives each stint the whole class amount.
    base = RuleVersion.objects.filter(rule_key='tax.deductions').order_by('-valid_from_ad').first()
    rule = RuleVersion.objects.create(rule_key='tax.deductions', jurisdiction='NP', valid_from_ad=date(2026, 7, 1), valid_from_bs='2083-03-17',
                                      value={**base.value, 'remoteAreaProrate': False}, source_url='https://example.org/rules',
                                      note='test', supersedes_id=base.pk)
    approve_rule_version(rule.id, actor_id=None, source=RuleVersion.ApprovalSource.CLI)
    whole = get(hr, '/reports/remote-area', {'fiscalYearStart': 2082, 'employeeId': ram}).body
    assert [(x['areaClass'], x['amount']) for x in whole['rows']] == [('B', '40000.00')]
    assert get(hr, '/reports/remote-area').status == 400
