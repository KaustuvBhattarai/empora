"""Rigo's Overtime Summary (PP-24): the details by OT date or payroll period, posted or not posted, with the amount
from the locked payslips; the summary by month, branch and department, whose hours are the details' approved hours and
whose amounts are the OT lines of the month's locked payslips."""
from __future__ import annotations

from decimal import Decimal

from empora.db.models import OtRequest, PayslipLine
from tests.punch.api import get as api_get

from .helpers import attendance_for
from .test_ot_pay import ot_slip
from .test_ot_types_pay import festival
from .test_payroll_exceptions import P5, computed, locked, period, w  # noqa: F401  (w is the fixture)


def report(w, name, **q):
    r = api_get(w['hr'], f'/reports/{name}', q)
    assert r.status == 200, r.body
    return r.body


def test_details_and_summary_match_the_locked_payslips(w, login_as):
    demo = w['demo']
    ram, sita = demo['ram'], demo['sita']
    fid = festival(w)
    attendance_for(sita, P5[2], P5[3])
    attendance_for(ram, P5[2], P5[3])
    OtRequest.objects.create(employee_id=ram, local_date='2026-08-20', requested_min=120, approved_min=120,
                             status='approved', assigned=True, ot_type_id=fid)
    ot_slip(ram, '2026-08-20', 120, 'working')            # Festival Overtime
    ot_slip(ram, '2026-08-21', 60, 'working')
    ot_slip(sita, '2026-08-22', 90, 'weekly_off')
    run = locked(w, computed(w, {'periodId': period(w, P5)}))
    ot_slip(sita, '2026-09-20', 30, 'working')            # Ashwin: approved, not paid yet

    paid = sum(PayslipLine.objects.filter(payslip__run_id=run, component_code__in=('OT', 'FESTIVAL_OT'))
               .values_list('amount', flat=True))
    assert paid > 0

    # Details by payroll period: the three slips Bhadra's run paid, with amounts adding up to its OT lines.
    d = report(w, 'ot', view='period', bsYear=2083, bsMonth=5)
    assert [c['key'] for c in d['columns']][-4:] == ['status', 'posted', 'payroll_month', 'amount']
    assert len(d['rows']) == 3 and {r['posted'] for r in d['rows']} == {'Posted'}
    assert {r['payroll_month'] for r in d['rows']} == {'Bhadra 2083'}
    assert sum(Decimal(r['amount']) for r in d['rows']) == paid
    fest = next(r for r in d['rows'] if r['local_date'] == '2026-08-20')
    assert fest['ot_type'] == 'Festival Overtime' and fest['amount'] == '576.92'

    # By OT date, not posted only: Sita's Ashwin hour, no amount yet.
    d = report(w, 'ot', **{'from': '2026-08-17', 'to': '2026-09-30', 'posted': 'not_posted'})
    assert [(r['local_date'], r['posted'], r['amount']) for r in d['rows']] == [('2026-09-20', 'Not posted', '')]
    assert [r['local_date'] for r in report(w, 'ot', **{'from': '2026-08-17', 'to': '2026-09-30', 'otTypeId': fid})['rows']] \
        == ['2026-08-20']

    # The summary: hours = the details' approved hours, amount = the OT lines of the locked payslips.
    s = report(w, 'ot-summary', bsYear=2083, bsMonth=5)
    assert sum(r['ot_min'] for r in s['rows']) == 120 + 60 + 90
    assert sum(Decimal(r['amount']) for r in s['rows']) == paid
    assert sum(r['employees'] for r in s['rows']) == 2 and {r['month'] for r in s['rows']} == {'Bhadra 2083'}
    by_date = report(w, 'ot-summary', bsYear=2083, view='date')
    assert {r['month']: r['ot_min'] for r in by_date['rows']} == {'Bhadra 2083': 270, 'Ashwin 2083': 30}
    assert report(w, 'ot-summary', bsYear=2083, bsMonth=5, format='csv') is not None

    # A manager sees the hours of their team, never the amounts.
    mgr = login_as(['manager'], sita).token
    m = api_get(mgr, '/reports/ot-summary', {'bsYear': 2083})
    assert m.status == 200 and 'amount' not in [c['key'] for c in m.body['columns']]
