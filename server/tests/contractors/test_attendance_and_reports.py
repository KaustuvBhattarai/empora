"""Contractor payments, steps 2-4: bills priced from attendance, the attendance cross-check on a supplier's bill, the
company's own contract workers (excluded from pay runs, paid by wage sheet), and the reports."""
from __future__ import annotations

import csv
import io
from datetime import date, timedelta

import pytest
from django.utils import timezone

from engines.bs_calendar import ad_to_bs
from empora.contractors import attendance as att
from empora.core.clock import npt_today
from empora.core.crypto import field_cipher
from empora.db.models import (AttendanceDay, ContractorPayment, ContractorPaymentLine, CostCentre, Employee, EmployeeAssignment,
                              RuleVersion)
from empora.payroll.services import approve_rule_version
from empora.workforce.eligibility import payroll_exclusions
from tests.web.factories import make_company, make_employee, signed_in_client

pytestmark = pytest.mark.django_db
J = 'application/json'
P = '/api/v1/contractors'
TODAY = npt_today()
D1 = TODAY - timedelta(days=20)      # the billed period: D1 .. D1 + 9
END = D1 + timedelta(days=9)


@pytest.fixture
def co():
    return make_company('PLANT', 'Plant Pvt. Ltd.')


@pytest.fixture
def hr(co):
    return signed_in_client(co, roles=('hr',))


@pytest.fixture
def hr2(co):
    return signed_in_client(co, roles=('hr',))


def _ok(r, status=200):
    assert r.status_code == status, r.content
    return r.json()


def _post(c, url, body=None, status=200):
    return _ok(c.post(url, body or {}, content_type=J), status)


def _day(emp, offset, status='Present', worked=480, ot=0, version=1, locked=False):
    AttendanceDay.objects.create(employee=emp, local_date=D1 + timedelta(days=offset), version=version, status=status,
                                 worked_min=worked, ot_min=ot, inputs_hash=f't{version}',
                                 locked_at=timezone.now() if locked else None)


def _place(emp, **sets):
    EmployeeAssignment.objects.filter(employee=emp).update(**sets)


def _supplier(c, code='SUP1'):
    return _post(c, '/api/v1/workforce/contractors', {'code': code, 'name': f'Manpower {code}', 'pan': '123456789'}, 201)['contractor']


def _rate(c, status=201, **body):
    return _ok(c.post(f'{P}/rates', {'basis': 'day', 'from': str(D1 - timedelta(days=30)), **body}, content_type=J), status)


@pytest.fixture
def crew(co, hr):
    """A supplier with two workers: Asha on the supplier's day rate, Bikash on his own hour rate."""
    sup = _supplier(hr[0])
    a = make_employee(co, code='A1', name='Asha')
    b = make_employee(co, code='B1', name='Bikash')
    for e in (a, b):
        _place(e, engagement_type='contract_labour', contractor_id=sup['id'])
    _rate(hr[0], contractorId=sup['id'], rate='1000', otRate='150', serviceChargePct='10')
    _rate(hr[0], employeeId=str(b.id), basis='hour', rate='125')
    # Asha: 3 present days (one with an hour of overtime), a half day, a day of leave (not billed), and a weekly off
    # she worked (billed as a day). Her first day was recomputed: only the newest version counts.
    _day(a, 0, worked=300, version=1)
    _day(a, 0, worked=540, ot=60, version=2)
    _day(a, 1)
    _day(a, 2)
    _day(a, 3, status='HalfDay', worked=240)
    _day(a, 4, status='OnLeave', worked=0)
    _day(a, 5, status='WeeklyOff', worked=300)
    # Bikash: two 9-hour days with an hour of overtime each; his own rate has no overtime rate.
    _day(b, 0, worked=540, ot=60, locked=True)
    _day(b, 1, worked=540, ot=60, locked=True)
    return {'sup': sup, 'a': a, 'b': b}


def _from_attendance(c, contractor_id, status=201, **kw):
    got = _ok(c.post(f'{P}/payments/from-attendance', {'contractorId': contractor_id, 'from': str(D1), 'to': str(END), **kw},
                     content_type=J), status)
    return got['payment'] if status == 201 else got


# ---------------------------------------------------------------- step 2: bills from attendance

def test_a_supplier_bill_is_priced_from_attendance_at_the_agreed_rates(co, hr, crew):
    p = _from_attendance(hr[0], crew['sup']['id'])
    assert p['source'] == 'attendance' and p['payeeKind'] == 'contractor'
    lines = {ln['employeeCode']: ln for ln in p['lines']}
    # Asha: 1 + 1 + 1 + 0.5 + 1 (worked weekly off) = 4.5 days x 1000, plus 1 h overtime x 150.
    assert (lines['A1']['quantity'], lines['A1']['unit'], lines['A1']['otHours'], lines['A1']['amount']) == \
        ('4.50', 'day', '1.00', '4650.00')
    # Bikash: 16 normal hours x 125 on his own rate; his 2 overtime hours have no overtime rate.
    assert (lines['B1']['quantity'], lines['B1']['unit'], lines['B1']['amount']) == ('16.00', 'hour', '2000.00')
    assert all(ln['origin'] == 'attendance' for ln in p['lines'])
    # The supplier's 10 % service charge applies to the work at its rate only.
    assert (p['gross'], p['serviceCharge']) == ('6650.00', '465.00')
    codes = {i['code'] for i in p['issues']}
    assert {'no_ot_rate', 'attendance_unlocked'} <= codes


def test_a_rate_change_inside_the_period_gives_one_line_per_rate(co, hr, crew):
    rates = _ok(hr[0].get(f'{P}/rates'))['rates']
    sup_rate = next(r for r in rates if r['contractor'])
    _post(hr[0], f"{P}/rates/{sup_rate['id']}/end", {'to': str(D1 + timedelta(days=1))})
    _rate(hr[0], contractorId=crew['sup']['id'], rate='1100', otRate='150', **{'from': str(D1 + timedelta(days=2))})
    p = _from_attendance(hr[0], crew['sup']['id'])
    asha = [ln for ln in p['lines'] if ln['employeeCode'] == 'A1']
    assert [(ln['quantity'], ln['rate']) for ln in asha] == [('2.00', '1000.00'), ('2.50', '1100.00')]
    assert 'from' in asha[1]['description']


def test_a_changed_attendance_line_needs_its_reason(co, hr, crew):
    p = _from_attendance(hr[0], crew['sup']['id'])
    body = [{k: ln[k] for k in ('employeeId', 'description', 'quantity', 'unit', 'rate', 'otHours', 'otRate')}
            for ln in p['lines']]
    # Sent back unchanged (as the web form does, without the amounts): still attendance lines.
    same = _ok(hr[0].patch(f"{P}/payments/{p['id']}", {'lines': body, 'from': p['from'], 'to': p['to']},
                           content_type=J))['payment']
    assert hr[0].patch(f"{P}/payments/{p['id']}", {'to': str(END - timedelta(days=1))}, content_type=J).status_code == 400
    assert [ln['origin'] for ln in same['lines']] == ['attendance', 'attendance']
    body[0]['quantity'] = '4.00'
    assert hr[0].patch(f"{P}/payments/{p['id']}", {'lines': body}, content_type=J).status_code == 400
    body[0]['adjustReason'] = 'Half day was a site visit, not billable'
    got = _ok(hr[0].patch(f"{P}/payments/{p['id']}", {'lines': body}, content_type=J))['payment']
    assert got['lines'][0]['origin'] == 'manual' and got['lines'][0]['adjustReason'].startswith('Half day')
    assert got['lines'][1]['origin'] == 'attendance'
    # Refreshing prices it from attendance again.
    fresh = _post(hr[0], f"{P}/payments/{p['id']}/refresh")['payment']
    assert [ln['origin'] for ln in fresh['lines']] == ['attendance', 'attendance'] and fresh['gross'] == '6650.00'


def test_the_same_days_are_not_paid_twice(co, hr, hr2, crew):
    first = _from_attendance(hr[0], crew['sup']['id'])
    _post(hr[0], f"{P}/payments/{first['id']}/submit")
    second = _from_attendance(hr[0], crew['sup']['id'])
    assert 'period_overlap' in {i['code'] for i in second['issues'] if i['level'] == 'block'}
    assert hr[0].post(f"{P}/payments/{second['id']}/submit", content_type=J).status_code == 400


def test_nothing_to_bill_and_individuals_are_refused(co, hr, crew):
    other = _supplier(hr[0], 'SUP2')
    r = _from_attendance(hr[0], other['id'], status=400)
    assert 'nothing to bill' in r['error']
    ind = _post(hr[0], '/api/v1/workforce/contractors', {'code': 'IND', 'name': 'Ram Electric', 'kind': 'individual'},
                201)['contractor']
    _from_attendance(hr[0], ind['id'], status=400)
    _ok(hr[0].post(f'{P}/payments/from-attendance', {'contractorId': crew['sup']['id'], 'from': str(TODAY),
                                                     'to': str(TODAY + timedelta(days=3))}, content_type=J), 400)


def test_a_supplier_bill_is_checked_against_attendance(co, hr, crew):
    body = {'contractorId': crew['sup']['id'], 'from': str(D1), 'to': str(END), 'invoiceNo': 'EM-12',
            'lines': [{'description': 'Manpower supply', 'amount': '7500'}], 'serviceCharge': '465'}
    p = _post(hr[0], f'{P}/payments', body, 201)['payment']
    chk = p['attendanceCheck']
    assert chk['workers'] == 2 and chk['priced'] == '7115.00' and chk['billed'] == '7965.00' and chk['difference'] == '850.00'


def test_minimum_wage_warning(monkeypatch):
    monkeypatch.setattr(att, 'approved_value', lambda key, on: {'daily': '700', 'hourly': '90'})
    got = att.minimum_wage_issues([{'basis': 'day', 'rate': 650}, {'basis': 'hour', 'rate': 125}], TODAY)
    assert [i['code'] for i in got] == ['below_minimum_wage'] and '650.00' in got[0]['message']


# ---------------------------------------------------------------- step 3: contract workers paid by the company

def _rule(key, value):
    r = RuleVersion.objects.create(rule_key=key, jurisdiction='NP', valid_from_ad=date(2020, 1, 1), valid_from_bs='2076-09-16',
                                   value=value, source_url='https://example.org/test', note='test')
    approve_rule_version(r.id, actor_id=None, source=RuleVersion.ApprovalSource.CLI)


def _bank(emp, account):
    Employee.objects.filter(pk=emp.pk).update(bank_code='NIC', bank_branch='Birgunj', bank_account_last4=account[-4:],
                                              bank_account_enc=field_cipher().encrypt(account, f'employee:{emp.id}:bank'))


def test_direct_contract_workers_leave_pay_runs_and_are_paid_by_wage_sheet(co, hr, hr2):
    _rule('contractor.tds', {'categories': {'wages': {'label': 'Contract wages', 'rate': '0.01'}}})
    cat = _post(hr[0], '/api/v1/workforce/worker-categories', {'code': 'LOAD', 'nameEn': 'Loaders'}, 201)['category']
    w1 = make_employee(co, code='W1', name='Hari', since=D1 - timedelta(days=60))
    w2 = make_employee(co, code='W2', name='Sita', since=D1 - timedelta(days=60))
    for w in (w1, w2):
        r = hr[0].put(f'/api/v1/workforce/employees/{w.id}/placement',
                      {'from': str(D1 - timedelta(days=30)), 'engagementType': 'direct_contract', 'workerCategoryId': cat['id']},
                      content_type=J)
        assert r.status_code == 200, r.content
    reasons = payroll_exclusions(str(co.id), [{'id': str(w1.id), 'exit_date': None}], END)
    assert reasons[str(w1.id)] == 'contract worker, paid through contractor payments'
    _rate(hr[0], workerCategoryId=cat['id'], rate='900')                 # the category's rate, no contractor
    _rate(hr[0], employeeId=str(w2.id), rate='1000')                      # Sita's own rate wins
    for i in range(3):
        _day(w1, i)
        _day(w2, i)
    _bank(w1, '0101010101')
    p = _from_attendance(hr[0], None, tdsCategory='wages')
    assert p['payeeKind'] == 'direct_workers' and p['contractor'] is None and p['payee'] == 'Contract workers (wage sheet)'
    assert (p['gross'], p['tds'], p['net']) == ('5700.00', '57.00', '5643.00')
    by = {ln['employeeCode']: ln for ln in p['lines']}
    assert (by['W1']['amount'], by['W1']['tds'], by['W1']['net']) == ('2700.00', '27.00', '2673.00')
    assert (by['W2']['amount'], by['W2']['tds'], by['W2']['net']) == ('3000.00', '30.00', '2970.00')
    assert 'no_worker_bank' in {i['code'] for i in p['issues']}
    _post(hr[0], f"{P}/payments/{p['id']}/submit")
    _post(hr2[0], f"{P}/payments/{p['id']}/decide", {'decision': 'approve'})
    # The bank list has one row per worker, with their own account and their pay after TDS.
    rows = list(csv.DictReader(io.StringIO(hr2[0].get(f'{P}/payments/bank-list.csv').content.decode('utf-8-sig'))))
    mine = {r['Code']: r for r in rows if r['Payment id'] == p['id']}
    assert mine['W1']['Account number'] == '0101010101' and mine['W1']['Amount (NPR)'] == '2673.00'
    assert mine['W2']['Account number'] == '' and mine['W2']['Amount (NPR)'] == '2970.00'
    sheet = list(csv.DictReader(io.StringIO(hr2[0].get(f"{P}/payments/{p['id']}/wage-sheet.csv").content.decode('utf-8-sig'))))
    assert [(r['Code'], r['To pay']) for r in sheet] == [('W1', '2673.00'), ('W2', '2970.00')]
    # A correction of a wage sheet names no contractor.
    fix = _post(hr[0], f'{P}/payments', {'correctsId': p['id'], 'from': str(D1), 'to': str(END),
                                         'lines': [{'description': 'Hari: one day not worked', 'amount': '-900'}]}, 201)['payment']
    assert fix['payeeKind'] == 'direct_workers' and fix['net'] == '-891.00'


def test_a_rate_for_a_category_or_one_worker_only(co, hr):
    emp = make_employee(co)
    sup = _supplier(hr[0])
    _rate(hr[0], status=400, employeeId=str(emp.id), contractorId=sup['id'], rate='1')
    _rate(hr[0], status=400, rate='1')


# ---------------------------------------------------------------- step 4: reports

def test_ledger_tds_register_and_cost_by_cost_centre(co, hr, hr2, crew):
    _rule('contractor.tds', {'categories': {'labour': {'label': 'Labour supply', 'rate': '0.015'}}})
    cc = CostCentre.objects.create(company=co, code='MILL', name_en='Flour mill')
    _place(crew['a'], cost_centre_id=cc.id)
    p = _from_attendance(hr[0], crew['sup']['id'], tdsCategory='labour')
    _post(hr[0], f"{P}/payments/{p['id']}/submit")
    _post(hr2[0], f"{P}/payments/{p['id']}/decide", {'decision': 'approve'})
    q = {'from': str(D1), 'to': str(TODAY)}
    led = _ok(hr[0].get(f'{P}/reports/ledger', q))
    row = led['rows'][0]
    assert (row['code'], row['billed'], row['paid'], row['outstanding']) == ('SUP1', p['net'], '0.00', p['net'])
    _post(hr2[0], f"{P}/payments/{p['id']}/pay", {'method': 'bank', 'reference': 'T1', 'paidOn': str(TODAY)})
    row = _ok(hr[0].get(f'{P}/reports/ledger', q))['rows'][0]
    assert (row['paid'], row['outstanding']) == (p['net'], '0.00')
    one = _ok(hr[0].get(f'{P}/reports/ledger', {**q, 'contractorId': crew['sup']['id']}))
    assert [x['id'] for x in one['payments']] == [p['id']]
    bs = ad_to_bs(TODAY)
    tds = _ok(hr[0].get(f'{P}/reports/tds', {'bsYear': bs.year, 'bsMonth': bs.month}))
    # 1.5 % of the work and service charge: (6650 + 465) x 0.015 = 106.73
    assert tds['rows'][0]['tds'] == '106.73' and tds['rows'][0]['pan'] == '123456789'
    assert tds['byCategory'] == [{'category': 'Labour supply', 'count': 1, 'base': '7115.00', 'tds': '106.73'}]
    cost = _ok(hr[0].get(f'{P}/reports/cost-centres', q))
    by = {r['name']: r for r in cost['rows']}
    # Asha's 4650 plus her share of the 465 service charge (4650 / 6650 of it); Bikash has no cost centre.
    assert by['Flour mill']['amount'] == '4975.15' and by['Not allocated']['amount'] == '2139.85'
    assert cost['totals']['amount'] == '7115.00'
    r = hr[0].get(f'{P}/reports/ledger', {**q, 'format': 'csv'})
    assert r['Content-Type'].startswith('text/csv') and 'SUP1' in r.content.decode()
    assert signed_in_client(co, roles=('attendance_admin',))[0].get(f'{P}/reports/ledger', q).status_code == 403
