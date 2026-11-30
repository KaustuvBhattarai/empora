"""Contractor payments (empora/contractors): the directory's new fields, agreed rates, bills with VAT and TDS from the
approved rules, the second person's signed approval, paying, corrections, the bank list, and who may do what."""
from __future__ import annotations

import csv
import io
from datetime import date, timedelta

import pytest

from empora.contractors import rates as rates_mod
from empora.core.clock import npt_today
from empora.db.models import (AuditLog, Contractor, ContractorPayment, ContractorPaymentLine, EmployeeAssignment, RuleVersion,
                              SecurityAlert)
from empora.payroll.services import approve_rule_version
from tests.web.factories import make_company, make_employee, set_features_off, signed_in_client

pytestmark = pytest.mark.django_db
J = 'application/json'
TODAY = npt_today()
P = '/api/v1/contractors'


@pytest.fixture
def co():
    return make_company('PLANT', 'Plant Pvt. Ltd.')


@pytest.fixture
def hr(co):
    return signed_in_client(co, roles=('hr',))


@pytest.fixture
def hr2(co):
    return signed_in_client(co, roles=('hr',))


@pytest.fixture
def payroll(co):
    return signed_in_client(co, roles=('payroll_admin',))


def _ok(r, status=200):
    assert r.status_code == status, r.content
    return r.json()


def _post(c, url, body=None, status=200):
    return _ok(c.post(url, body or {}, content_type=J), status)


def _rule(key: str, value: dict) -> None:
    r = RuleVersion.objects.create(rule_key=key, jurisdiction='NP', valid_from_ad=date(2020, 1, 1), valid_from_bs='2076-09-16',
                                   value=value, source_url='https://example.org/test', note='test')
    approve_rule_version(r.id, actor_id=None, source=RuleVersion.ApprovalSource.CLI)


@pytest.fixture
def tax_rules():
    _rule('vat.rate', {'rate': '0.13'})
    _rule('contractor.tds', {'categories': {
        'service': {'label': 'Service fee', 'rate': '0.15', 'vatRegisteredRate': '0.015'},
        'labour': {'label': 'Labour supply', 'rate': '0.015', 'noPanRate': '0.15'}}})


def _contractor(hr_client, **kw) -> dict:
    body = {'code': kw.pop('code', 'SUP1'), 'name': kw.pop('name', 'Everest Manpower'), 'pan': '123456789', **kw}
    return _post(hr_client, '/api/v1/workforce/contractors', body, 201)['contractor']


def _bill(client, contractor_id, *, lines=None, status=201, **kw) -> dict:
    body = {'contractorId': contractor_id, 'from': str(TODAY - timedelta(days=30)), 'to': str(TODAY - timedelta(days=1)),
            'lines': lines or [{'description': 'Loading work', 'quantity': '10', 'unit': 'day', 'rate': '1000'}], **kw}
    got = _ok(client.post(f'{P}/payments', body, content_type=J), status)
    return got['payment'] if status == 201 else got


# ---------------------------------------------------------------- the directory

def test_directory_keeps_the_bank_account_encrypted_and_out_of_the_audit_log(co, hr):
    c = _contractor(hr[0], kind='individual', vatRegistered=True, vatNo='600000001', tdsCategory='service', bankName='NIC Asia',
                    bankAccount='0123456789012')
    assert c['kind'] == 'individual' and c['vat_registered'] and c['bank_account_last4'] == '9012'
    assert 'bank_account_enc' not in c and '0123456789012' not in str(c)
    row = Contractor.objects.get(pk=c['id'])
    assert row.bank_account_enc and b'0123456789012' not in bytes(row.bank_account_enc)
    logged = AuditLog.objects.filter(table_name='contractor', row_id=c['id']).values_list('after', flat=True)
    assert all('0123456789012' not in str(a) for a in logged)
    # Payroll administrators see who it is, not the PAN or bank details.
    seen = _ok(signed_in_client(co, roles=('payroll_admin',))[0].get('/api/v1/workforce/contractors'))['contractors'][0]
    assert seen['kind'] == 'individual' and 'pan' not in seen and 'bank_account_last4' not in seen


def test_an_individual_contractor_has_no_workers_and_is_not_paid_through_payroll(co, hr):
    ind = _contractor(hr[0], code='IND', kind='individual')
    emp = make_employee(co)
    r = hr[0].put(f'/api/v1/workforce/employees/{emp.id}/placement', {'from': str(TODAY), 'contractorId': ind['id']},
                   content_type=J)
    assert r.status_code == 400
    assert hr[0].post('/api/v1/workforce/contractors', {'code': 'IND2', 'name': 'X', 'kind': 'individual',
                                                        'payrollIncluded': True}, content_type=J).status_code == 400
    sup = _contractor(hr[0], code='SUP')
    EmployeeAssignment.objects.filter(employee=emp).update(engagement_type='contract_labour', contractor_id=sup['id'])
    assert hr[0].patch(f"/api/v1/workforce/contractors/{sup['id']}", {'kind': 'individual'},
                       content_type=J).status_code == 409


# ---------------------------------------------------------------- rates

def test_rates_do_not_overlap_and_the_most_specific_applies(co, hr):
    sup = _contractor(hr[0])
    emp = make_employee(co)
    base = {'contractorId': sup['id'], 'basis': 'day', 'rate': '900', 'from': str(TODAY - timedelta(days=60))}
    first = _post(hr[0], f'{P}/rates', base, 201)['rate']
    assert _ok(hr[0].post(f'{P}/rates', {**base, 'from': str(TODAY)}, content_type=J), 409)
    ended = _post(hr[0], f"{P}/rates/{first['id']}/end", {'to': str(TODAY - timedelta(days=1))})['rate']
    assert ended['to'] == str(TODAY - timedelta(days=1))
    _post(hr[0], f'{P}/rates', {**base, 'rate': '950', 'from': str(TODAY)}, 201)
    _post(hr[0], f'{P}/rates', {'employeeId': str(emp.id), 'basis': 'hour', 'rate': '150', 'otRate': '225', 'from': str(TODAY)}, 201)
    cid = str(co.id)
    assert rates_mod.rate_for(cid, contractor_id=sup['id'], category_id=None, employee_id=None, day=TODAY)['rate'] == 950
    assert rates_mod.rate_for(cid, contractor_id=sup['id'], category_id=None, employee_id=None,
                              day=TODAY - timedelta(days=5))['rate'] == 900
    assert rates_mod.rate_for(cid, contractor_id=sup['id'], category_id=None, employee_id=str(emp.id), day=TODAY)['rate'] == 150
    # A started rate is ended, not deleted.
    assert hr[0].delete(f"{P}/rates/{first['id']}").status_code == 409
    assert _ok(hr[0].post(f'{P}/rates', {'contractorId': sup['id'], 'employeeId': str(emp.id), 'basis': 'day', 'rate': '1',
                                         'from': str(TODAY)}, content_type=J), 400)


# ---------------------------------------------------------------- bills, VAT and TDS

def test_a_bill_gets_vat_and_tds_from_the_approved_rules(co, hr, tax_rules):
    sup = _contractor(hr[0], vatRegistered=True, vatNo='600000002', tdsCategory='service')
    p = _bill(hr[0], sup['id'], serviceCharge='500', invoiceNo='INV-7')
    # 10 days x 1000 + 500 service charge = 10,500; VAT 13% = 1,365; TDS 1.5% (VAT-registered) of 10,500 = 157.50.
    assert (p['gross'], p['serviceCharge'], p['vat'], p['tds'], p['net']) == ('10000.00', '500.00', '1365.00', '157.50', '11707.50')
    assert p['tax']['vatRate'] == '13' and p['tax']['tdsRate'] == '1.5' and p['tax']['tdsBasis'] == 'VAT-registered'
    # Without a PAN the labour category's no-PAN rate applies; an individual who is not VAT-registered pays no VAT.
    ind = _contractor(hr[0], code='IND', kind='individual', tdsCategory='labour')
    Contractor.objects.filter(pk=ind['id']).update(pan=None)
    q = _bill(hr[0], ind['id'], lines=[{'description': 'Electrical repair', 'amount': '20000'}])
    assert (q['vat'], q['tds'], q['net']) == ('0.00', '3000.00', '17000.00')
    assert {i['code'] for i in q['issues']} >= {'no_pan', 'no_invoice_file'}


def test_without_approved_rules_the_bill_says_so(co, hr):
    sup = _contractor(hr[0], vatRegistered=True, tdsCategory='service')
    p = _bill(hr[0], sup['id'])
    assert (p['vat'], p['tds'], p['net']) == ('0.00', '0.00', '10000.00')
    assert {'no_vat_rule', 'no_tds_rule'} <= {i['code'] for i in p['issues']}


def test_line_rules(co, hr):
    sup = _contractor(hr[0])
    _bill(hr[0], sup['id'], lines=[{'description': 'No figures'}], status=400)
    _bill(hr[0], sup['id'], lines=[{'description': 'Negative', 'amount': '-5'}], status=400)
    p = _bill(hr[0], sup['id'], lines=[{'description': 'Shift work', 'quantity': '8', 'rate': '150', 'otHours': '2',
                                        'otRate': '225'}])
    assert p['lines'][0]['amount'] == '1650.00' and p['gross'] == '1650.00'


# ---------------------------------------------------------------- the second person, signing and paying

def test_the_preparer_never_approves_or_pays_and_the_approval_is_signed(co, hr, hr2, tax_rules):
    sup = _contractor(hr[0], tdsCategory='labour', bankAccount='99887766')
    p = _bill(hr[0], sup['id'], invoiceNo='B-1')
    p = _post(hr[0], f"{P}/payments/{p['id']}/submit")['payment']
    assert p['status'] == 'pending' and p['can']['decide'] is False and p['can']['withdraw'] is True
    assert hr[0].post(f"{P}/payments/{p['id']}/decide", {'decision': 'approve'}, content_type=J).status_code == 403
    # The second HR user sees it in Approvals with its figures.
    inbox = _ok(hr2[0].get('/api/v1/workflow/inbox'))
    card = next(i for i in inbox['items'] if i['objectType'] == 'contractor_payment')
    assert card['summary']['amount'] == p['net'] and card['summary']['contractor'] == 'Everest Manpower'
    p = _post(hr2[0], f"{P}/payments/{p['id']}/decide", {'decision': 'approve'})['payment']
    assert p['status'] == 'approved' and p['approvalCheck']['status'] == 'valid'
    row = ContractorPayment.objects.get(pk=p['id'])
    assert row.approval_signature.startswith('ed25519:') and str(row.decided_by_id) == hr2[1].id
    # Approved payments are frozen.
    assert hr2[0].patch(f"{P}/payments/{p['id']}", {'description': 'x'}, content_type=J).status_code == 409
    paid_body = {'method': 'bank', 'reference': 'TXN-1', 'paidOn': str(TODAY)}
    assert hr[0].post(f"{P}/payments/{p['id']}/pay", paid_body, content_type=J).status_code == 403
    assert hr2[0].post(f"{P}/payments/{p['id']}/pay", {**paid_body, 'reference': None}, content_type=J).status_code == 400
    p = _post(hr2[0], f"{P}/payments/{p['id']}/pay", paid_body)['payment']
    assert p['status'] == 'paid' and p['paymentRef'] == 'TXN-1' and p['paidBy']


def test_a_payment_changed_after_approval_is_not_paid_and_raises_an_alert(co, hr, hr2):
    sup = _contractor(hr[0])
    p = _bill(hr[0], sup['id'])
    _post(hr[0], f"{P}/payments/{p['id']}/submit")
    _post(hr2[0], f"{P}/payments/{p['id']}/decide", {'decision': 'approve'})
    ContractorPaymentLine.objects.filter(payment_id=p['id']).update(amount=99999)
    alerts = SecurityAlert.objects.count()
    r = hr2[0].post(f"{P}/payments/{p['id']}/pay", {'method': 'cash', 'paidOn': str(TODAY)}, content_type=J)
    assert r.status_code == 409 and 'does not verify' in r.json()['error']
    assert SecurityAlert.objects.count() == alerts + 1
    assert ContractorPayment.objects.get(pk=p['id']).status == 'approved'


def test_submitting_needs_someone_else_who_could_approve(co, hr):
    sup = _contractor(hr[0])
    p = _bill(hr[0], sup['id'])
    r = hr[0].post(f"{P}/payments/{p['id']}/submit", content_type=J)
    assert r.status_code == 409 and 'nobody else can approve' in r.json()['error']
    assert ContractorPayment.objects.get(pk=p['id']).status == 'draft'


def test_payroll_admin_prepares_and_hr_approves(co, hr, payroll):
    sup = _contractor(hr[0])
    p = _bill(payroll[0], sup['id'])
    p = _post(payroll[0], f"{P}/payments/{p['id']}/submit")['payment']
    p = _post(hr[0], f"{P}/payments/{p['id']}/decide", {'decision': 'approve'})['payment']
    assert p['status'] == 'approved'


def test_reject_withdraw_and_cancel(co, hr, hr2):
    sup = _contractor(hr[0])
    a = _bill(hr[0], sup['id'])
    _post(hr[0], f"{P}/payments/{a['id']}/submit")
    assert hr2[0].post(f"{P}/payments/{a['id']}/decide", {'decision': 'reject'}, content_type=J).status_code == 400
    a = _post(hr2[0], f"{P}/payments/{a['id']}/decide", {'decision': 'reject', 'reason': 'wrong period'})['payment']
    assert a['status'] == 'rejected' and a['decisionNote'] == 'wrong period'
    b = _bill(hr[0], sup['id'])
    _post(hr[0], f"{P}/payments/{b['id']}/submit")
    assert hr2[0].post(f"{P}/payments/{b['id']}/cancel", {}, content_type=J).status_code == 403
    assert _post(hr[0], f"{P}/payments/{b['id']}/cancel")['payment']['status'] == 'cancelled'
    c = _bill(hr[0], sup['id'])
    _post(hr[0], f"{P}/payments/{c['id']}/submit")
    _post(hr2[0], f"{P}/payments/{c['id']}/decide", {'decision': 'approve'})
    assert hr2[0].post(f"{P}/payments/{c['id']}/cancel", {}, content_type=J).status_code == 400
    assert _post(hr2[0], f"{P}/payments/{c['id']}/cancel", {'reason': 'paid by cheque elsewhere'})['payment']['status'] == 'cancelled'


def test_a_bill_is_paid_once_and_a_correction_may_recover(co, hr, hr2):
    sup = _contractor(hr[0])
    p = _bill(hr[0], sup['id'], invoiceNo='INV-1')
    dup = _bill(hr[0], sup['id'], invoiceNo='inv-1')
    assert 'duplicate_invoice' not in {i['code'] for i in dup['issues']}      # two drafts may repeat a bill number
    _post(hr[0], f"{P}/payments/{p['id']}/submit")
    dup = _ok(hr[0].get(f"{P}/payments/{dup['id']}"))['payment']
    assert 'duplicate_invoice' in {i['code'] for i in dup['issues']}
    assert hr[0].post(f"{P}/payments/{dup['id']}/submit", content_type=J).status_code == 400
    _bill(hr[0], sup['id'], correctsId=p['id'], status=400)        # only an approved or paid payment is corrected
    _post(hr2[0], f"{P}/payments/{p['id']}/decide", {'decision': 'approve'})
    fix = _bill(hr[0], sup['id'], correctsId=p['id'], invoiceNo='INV-1',
                lines=[{'description': 'Two days billed twice', 'amount': '-2000'}])
    assert fix['net'] == '-2000.00' and not [i for i in fix['issues'] if i['level'] == 'block']
    other = _contractor(hr[0], code='SUP2')
    _bill(hr[0], other['id'], correctsId=p['id'], status=400)


def test_bank_list_has_the_decrypted_accounts_of_approved_payments_and_is_audited(co, hr, hr2):
    sup = _contractor(hr[0], bankName='Global IME', bankAccount='12345678901', bankAccountName='Everest Manpower Pvt Ltd')
    p = _bill(hr[0], sup['id'])
    _post(hr[0], f"{P}/payments/{p['id']}/submit")
    _post(hr2[0], f"{P}/payments/{p['id']}/decide", {'decision': 'approve'})
    r = hr2[0].get(f'{P}/payments/bank-list.csv')
    assert r.status_code == 200 and r['Content-Type'].startswith('text/csv')
    rows = list(csv.DictReader(io.StringIO(r.content.decode('utf-8-sig'))))
    assert rows[0]['Account number'] == '12345678901' and rows[0]['Amount (NPR)'] == '10000.00'
    assert AuditLog.objects.filter(table_name='contractor_payment', action='export_bank_list', actor_id=hr2[1].id).exists()


# ---------------------------------------------------------------- who may do what

def test_only_hr_and_payroll_admins_and_only_when_the_module_is_on(co, hr, payroll):
    sup = _contractor(hr[0])
    p = _bill(hr[0], sup['id'])
    assert _ok(payroll[0].get(f'{P}/payments'))['payments'][0]['id'] == p['id']
    for roles in (('employee',), ('attendance_admin',), ('manager',), ('executive',)):
        c = signed_in_client(co, roles=roles)[0]
        assert c.get(f'{P}/payments').status_code == 403, roles
        assert c.get(f"{P}/payments/{p['id']}").status_code == 403, roles
    set_features_off(co, 'contractors')
    assert hr[0].get(f'{P}/payments').status_code == 404


def test_another_companys_payment_is_not_found(co, hr):
    sup = _contractor(hr[0])
    p = _bill(hr[0], sup['id'])
    other = make_company('OTHER', 'Other Pvt. Ltd.')
    them = signed_in_client(other, roles=('admin',))[0]
    for method, url in (('get', f"{P}/payments/{p['id']}"), ('post', f"{P}/payments/{p['id']}/submit"),
                        ('post', f"{P}/payments/{p['id']}/cancel"), ('get', f"{P}/payments/{p['id']}/invoice")):
        assert getattr(them, method)(url).status_code == 404, url
    assert _ok(them.get(f'{P}/payments'))['payments'] == []
    assert them.post(f'{P}/payments', {'contractorId': sup['id'], 'from': str(TODAY), 'to': str(TODAY),
                                       'lines': [{'description': 'x', 'amount': '1'}]}, content_type=J).status_code == 400
