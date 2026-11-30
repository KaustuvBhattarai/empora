"""
Updates of people already in Empora (docs/rigo-parity EV-2): Rigo's Employee Account & Codes import and the Selective
Data Import. A blank cell keeps what is on file; what changes is written with its field history.
"""
from __future__ import annotations

import pytest

from empora.core.errors import BadRequestError, ConflictError, ForbiddenError
from empora.db.models import Employee, EmployeeFieldHistory, NotificationOutbox
from empora.imports import service
from empora.imports.xlsx import read_xlsx
from tests.web.factories import set_safeguards

from .conftest import csv_of, upload

HEAD = ['EID', 'Name', 'PAN No', 'Payment Mode', 'Bank Name', 'Bank Account No', 'PF No', 'SSF No', 'CIT No', 'CIT Code',
        'CIT Amount', 'CIT Rate']


def emp(w, code):
    return Employee.objects.for_company(w.company_id).get(emp_code=code)


def test_account_and_codes_update_existing_people_with_history(w):
    rows = [['E001', 'Sita Sharma', '123456789', 'Bank Deposit', 'Himalayan Bank Limited', '01234567890123', '', '1001', '',
             'C-7', '1500', ''],
            ['E002', 'Ram Thapa', '987654321', 'Cash', '', '', '', '', '', '', '', '10'],
            ['E999', 'Nobody', '111222333', 'Cash', '', '', '', '', '', '', '', '']]
    job = upload(w.hr, 'accounts', csv_of([HEAD, *rows]))['job']
    assert (job['total'], job['ok'], job['issues']) == (3, 2, 1)
    got = service.get_job(w.hr, job['id'])['rows']
    assert got[2]['issues'] == ['EID "E999" is not an employee in Empora']
    labels = {c['label']: c['to'] for c in got[0]['changes']}
    assert labels['Bank account'] == '•••• 0123' and labels['PAN'] == '•••• 6789' and labels['Payment Mode'] == 'Bank Deposit'

    service.apply(w.hr, job['id'])
    sita, ram = emp(w, 'E001'), emp(w, 'E002')
    assert (sita.pay_mode, sita.bank_code, sita.bank_account_last4, sita.ssf_id, sita.cit_code, str(sita.cit_amount)) == \
        ('bank', 'Himalayan Bank Limited', '0123', '1001', 'C-7', '1500.00')
    assert sita.pan_enc and sita.pan_bidx
    assert (ram.pay_mode, ram.bank_code, str(ram.cit_rate)) == ('cash', None, '10.00')
    h = EmployeeFieldHistory.objects.get(employee_id=sita.id, field='Bank account')
    assert (h.old_value, h.new_value, h.source, str(h.ref_id)) == (None, '•••• 0123', 'import', job['id'])
    assert EmployeeFieldHistory.objects.get(employee_id=sita.id, field='PAN').new_value == '•••• 6789'

    # The same sheet again changes nothing: every known row is "unchanged".
    again = upload(w.hr, 'accounts', csv_of([HEAD, *rows]))['job']
    assert (again['ok'], again['unchanged'], again['issues']) == (0, 2, 1)
    with pytest.raises(ConflictError, match='nothing to import'):
        service.apply(w.hr, again['id'])
    service.cancel(w.hr, again['id'])

    # A blank cell keeps what is on file; a changed account shows old and new, masked.
    third = upload(w.hr, 'accounts', csv_of([HEAD, ['E001', '', '', '', '', '99887766554433', '', '', '', '', '', '']]))['job']
    assert third['ok'] == 1
    service.apply(w.hr, third['id'])
    sita = emp(w, 'E001')
    assert (sita.bank_code, sita.bank_account_last4, sita.ssf_id) == ('Himalayan Bank Limited', '4433', '1001')
    h = EmployeeFieldHistory.objects.filter(employee_id=sita.id, field='Bank account').order_by('-id').first()
    assert (h.old_value, h.new_value) == ('•••• 0123', '•••• 4433')


def test_pan_and_bank_are_required_unless_paid_in_cash(w):
    rows = [['E001', '', '', 'Bank Deposit', '', '', '', '', '', '', '', ''],
            ['E002', '', '123456789', 'Cheque', '', '', '', '', '', '', '', '']]
    got = service.get_job(w.hr, upload(w.hr, 'accounts', csv_of([HEAD, *rows]))['job']['id'])['rows']
    assert got[0]['issues'] == ['PAN No is required', 'Bank Name is required (or set the Payment Mode to Cash)',
                                'Bank Account No is required (or set the Payment Mode to Cash)']
    assert got[1]['issues'] == ['Payment Mode must be Bank Deposit or Cash']


def test_with_maker_checker_the_uploader_cannot_apply(w):
    set_safeguards(w.company_id, maker_checker=True)
    text = csv_of([HEAD, ['E002', '', '987654321', 'Cash', '', '', '', '', '', '', '', '']])
    job = upload(w.hr, 'accounts', text)['job']
    out = service.apply(w.hr, job['id'])['job']
    assert (out['status'], out['statusLabel'], out['canApply']) == ('submitted', 'Waiting for approval', False)
    assert emp(w, 'E002').pay_mode is None
    assert NotificationOutbox.objects.filter(user_id=w.hr2.id, template='imports.approval').exists()
    with pytest.raises(ForbiddenError, match='another user must approve it'):
        service.apply(w.hr, job['id'])
    done = service.apply(w.hr2, job['id'])['job']
    assert (done['status'], done['decidedBy']['id']) == ('imported', str(w.hr2.id))
    assert emp(w, 'E002').pay_mode == 'cash'
    assert NotificationOutbox.objects.filter(user_id=w.hr.id, template='imports.applied').exists()


def test_selective_import_holds_only_the_chosen_fields(w):
    fields = [f['key'] for f in service.selective_fields(w.hr, 'personal')['fields']]
    assert {'phone', 'email', 'marital_status'} <= set(fields)
    heads = [f['key'] for f in service.selective_fields(w.payroll, 'fixed_income')['fields']]
    assert 'BASIC' in heads
    with pytest.raises(BadRequestError):
        service.template(w.hr, 'selective', {'category': 'payroll'})
    Employee.objects.for_company(w.company_id).filter(emp_code='E001').update(phone='9800000000')
    name, data, _ = service.template(w.hr, 'selective', {'category': 'personal', 'fields': 'phone,email'})
    sheet = [row for _, row in read_xlsx(data, 'Employees').rows]
    assert sheet[0] == ['EID', 'Name', 'Mobile', 'Office e-mail']
    assert ['E001', 'Sita Sharma', '9800000000'] == sheet[1][:3]
    job = upload(w.hr, 'selective', csv_of([sheet[0], ['E001', '', '9811111111', 'sita@example.com']]),
                 {'category': 'personal', 'fields': ['phone', 'email']})['job']
    assert job['optionText'][:2] == ['Personal Information', 'Mobile, Office e-mail']
    service.apply(w.hr, job['id'])
    sita = emp(w, 'E001')
    assert (sita.phone, sita.email) == ('9811111111', 'sita@example.com')
    assert EmployeeFieldHistory.objects.filter(employee_id=sita.id, source='import').count() == 2


def test_own_record_is_an_issue(w, login_as):
    me = login_as(['hr'], employee_id=w.sita).user
    got = service.get_job(me, upload(me, 'accounts', csv_of([HEAD, ['E001', '', '123456789', 'Cash', '', '', '', '', '', '',
                                                                      '', '']]))['job']['id'])['rows']
    assert got[0]['issues'] == ['This is your own record: another HR user must import changes to it']
