"""CIT plans and CIT requests (PP-18), as Rigo's Monthly CIT Table, CIT Request and Optimum CIT's bulk Save: each month's
run deducts that month's amount; Percent deducts the rate of the chosen heads; external CIT lowers taxable income and is
never deducted; an approved CIT request changes the plan from its month only; optimum applies to many employees in one
audited action; the plan list exports and imports as CSV. Nothing is e-mailed."""
from __future__ import annotations

import csv
import io
import json

from django.core import mail
from django.test import Client, override_settings

from empora.db.models import AuditLog, CitPlan, Payslip

from .helpers import Res, line, put
from .helpers import get as pget
from .helpers import post as ppost
from .test_payroll_exceptions import P5, computed, period, slip, w  # noqa: F401  (w is the fixture)
from .helpers import attendance_for


def post(tok, path, body=None) -> Res:
    return Res(Client().post('/api/v1' + path, json.dumps(body or {}), content_type='application/json',
                             HTTP_AUTHORIZATION=f'Bearer {tok}'))


def tds_and_cit(w, run, emp):
    """(the retirement deduction the tax used, external CIT in the declaration, the CIT line)"""
    snap = Payslip.objects.get(run_id=run, employee_id=emp).inputs_snapshot
    return (float(snap['result']['tax']['retirementDeduction']), snap['input']['declaration']['otherRetirementAnnual'],
            line(slip(w, run, emp)['lines'], 'CIT'))


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
def test_plans_requests_and_optimum(w, login_as):
    demo = w['demo']
    ram, sita = demo['ram'], demo['sita']
    months = [str(500 * (i + 1)) for i in range(12)]
    r = put(w['hr'], '/cit-plans', {'employeeId': ram, 'fiscalYearStart': 2083, 'method': 'fixed', 'months': months,
                                     'accountNo': 'CIT-778899'})
    assert r.status == 200, r
    plan_id = r.body['id']
    assert put(w['hr'], '/cit-plans', {'employeeId': sita, 'fiscalYearStart': 2083, 'method': 'percent', 'rate': 0.1}).status == 400
    assert put(w['hr'], '/cit-plans', {'employeeId': sita, 'fiscalYearStart': 2083, 'method': 'percent', 'rate': 0.1,
                                        'baseCodes': ['BASIC']}).status == 200
    employee = login_as(['employee'], sita).token
    assert pget(employee, '/cit-plans').status == 403
    assert pget(w['hr'], f'/cit-plans/{plan_id}').body['accountNo'] == 'CIT-778899'
    assert CitPlan.objects.get(pk=plan_id).account_no_enc is not None

    # Bhadra is the second month of the year: Ram pays the plan's second amount; Sita 10% of her basic.
    attendance_for(sita, P5[2], P5[3])
    attendance_for(ram, P5[2], P5[3])
    run = computed(w, {'periodId': period(w, P5)})
    assert tds_and_cit(w, run, ram)[2] == '1000.00'
    before, _, cit = tds_and_cit(w, run, sita)
    assert cit == '4000.00'

    # External CIT lowers the tax and is never deducted.
    assert put(w['hr'], '/cit-plans', {'employeeId': sita, 'fiscalYearStart': 2083, 'method': 'percent', 'rate': 0.1,
                                        'baseCodes': ['BASIC'], 'externalAnnual': 30000}).status == 200
    assert ppost(w['hr'], f'/runs/{run}/compute').status == 200
    after, external, cit = tds_and_cit(w, run, sita)
    assert cit == '4000.00' and external == '30000.00' and after > before

    # Ram asks for 2,500 a month from Poush; approved, the plan changes from Poush only.
    ram_t = login_as(['employee'], ram).token
    q = post(ram_t, '/me/cit-requests', {'amount': 2500, 'fromBsMonth': 9, 'reason': 'more savings'})
    assert q.status == 201, q
    assert post(ram_t, '/me/cit-requests', {'amount': 100, 'fromBsMonth': 9, 'reason': 'again'}).status == 409
    from empora.db.models import CitChangeRequest
    inst = str(CitChangeRequest.objects.get(pk=q.body['id']).workflow_instance_id)
    assert post(w['hr'], f'/workflow/{inst}/approve', {}).status == 200
    assert CitPlan.objects.get(pk=plan_id).months == [f'{m}.00' for m in months[:5]] + ['2500.00'] * 7
    mine = Res(Client().get('/api/v1/me/cit-requests', HTTP_AUTHORIZATION=f'Bearer {ram_t}')).body
    assert [x['status'] for x in mine['requests']] == ['approved']

    # Optimum for both in one audited action.
    a = ppost(w['hr'], '/optimum-cit/apply-many', {'employeeIds': [ram, sita], 'fromBsMonth': 10})
    assert a.status == 200, a
    assert a.body['applied'] + len(a.body['skipped']) == 2
    assert AuditLog.objects.filter(action='apply_optimum_cit').count() == 1

    # CSV out, and in.
    c = Client().get('/api/v1/payroll/cit-plans', {'fy': 2083, 'format': 'csv'}, HTTP_AUTHORIZATION=f"Bearer {w['hr']}")
    got = list(csv.DictReader(io.StringIO(c.content.decode('utf-8-sig'))))
    plans = pget(w['hr'], '/cit-plans', {'fy': 2083}).body['plans']
    assert len(got) == len(plans) == 2
    code = next(p['empCode'] for p in plans if p['employeeId'] == sita)
    text = f'Employee code,Fiscal year,Method,Amount\r\n{code},2083,fixed,1200\r\n'
    i = Res(Client().post('/api/v1/payroll/cit-plans/import', text, content_type='text/csv',
                          HTTP_AUTHORIZATION=f"Bearer {w['hr']}"))
    assert i.status == 200 and i.body == {'imported': 1}, i
    assert CitPlan.objects.get(employee_id=sita, fiscal_year_start=2083).months == ['1200.00'] * 12
    assert mail.outbox == []
