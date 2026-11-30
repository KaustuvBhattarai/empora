"""
The Pay master dataset of the report builder (docs/rigo-parity RP-1): job status, fund and statutory numbers, bank and
salary structure side by side for the cut-over check, for HR and payroll admins, with nothing decrypted.
"""
from __future__ import annotations

import json

import pytest
from django.test import Client

from empora.core.crypto import field_cipher
from empora.core.errors import ForbiddenError
from empora.db.models import AuditLog, Employee, EmployeeAssignment, WorkerCategory
from empora.reports import service

COLS = ['emp_code', 'worker_category', 'payroll_eligible', 'regime', 'ssf_id', 'pf_id', 'bank_code', 'bank_account',
        'account_last_digits', 'bank_on_file', 'pan_on_file', 'citizenship_on_file', 'pay_mode', 'structure', 'structure_version']


@pytest.fixture
def pm(demo, login_as):
    cid, sita, ram = demo['company_id'], demo['sita'], demo['ram']
    c = field_cipher()
    trainee = WorkerCategory.objects.create(company_id=cid, code='T-TRN', name_en='Trainee', payroll_eligible=False)
    EmployeeAssignment.objects.filter(employee_id=sita).update(worker_category=trainee)
    Employee.objects.filter(pk=sita).update(regime='ssf', ssf_id='SSF-001', bank_code='Himalayan Bank Limited', pay_mode='bank',
                                            bank_account_enc=c.encrypt('01234567890123', f'employee:{sita}:bank'),
                                            bank_account_last4='0123', pan_enc=c.encrypt('123456789', f'employee:{sita}:pan'),
                                            citizenship_no_enc=c.encrypt('12-34-5678', f'employee:{sita}:citizenship'))
    Employee.objects.filter(pk=ram).update(regime='pf', pf_id='PF-77', pay_mode='cash')
    hr, pay, mgr = login_as(['hr']), login_as(['payroll_admin']), login_as(['employee', 'manager'], employee_id=ram)
    std = Client().get('/api/v1/payroll/structures', HTTP_AUTHORIZATION=f'Bearer {hr.token}').json()['structures'][0]
    r = Client().post('/api/v1/payroll/assignments', json.dumps({'employeeId': sita, 'structureVersionId': std['versions'][0]['id'],
                                                                 'from': '2026-01-01', 'baseAmounts': {'BASIC': '40000.00'}}),
                      content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {hr.token}')
    assert r.status_code == 201
    return {'hr': hr, 'pay': pay, 'mgr': mgr, 'sita': str(sita), 'ram': str(ram)}


def test_hr_and_payroll_admins_run_pay_master_with_nothing_decrypted(pm, monkeypatch):
    def refuse(*a, **k):
        raise AssertionError('nothing is decrypted for Pay master')
    monkeypatch.setattr(type(field_cipher()), 'decrypt', refuse)
    for who in ('hr', 'pay'):
        out = service.run_adhoc(pm[who].user, {'dataset': 'pay_master', 'columns': COLS, 'sort': {'column': 'emp_code'}})
        sita, ram = out['rows']
        # Each row carries its person (not a column) so the builder can open the record.
        assert (sita.pop('employee_id'), ram.pop('employee_id')) == (pm['sita'], pm['ram'])
        assert sita == {'emp_code': 'E001', 'worker_category': 'Trainee', 'payroll_eligible': False, 'regime': 'SSF',
                        'ssf_id': 'SSF-001', 'pf_id': None, 'bank_code': 'Himalayan Bank Limited', 'bank_account': '•••• 0123',
                        'account_last_digits': '0123', 'bank_on_file': True, 'pan_on_file': True, 'citizenship_on_file': True,
                        'pay_mode': 'Bank Deposit', 'structure': 'STD', 'structure_version': 1}
        assert ram == {'emp_code': 'E002', 'worker_category': None, 'payroll_eligible': None, 'regime': 'PF', 'ssf_id': None,
                       'pf_id': 'PF-77', 'bank_code': None, 'bank_account': None, 'account_last_digits': None,
                       'bank_on_file': False, 'pan_on_file': False, 'citizenship_on_file': False, 'pay_mode': 'Cash',
                       'structure': None, 'structure_version': None}
    keys = {c['key'] for c in next(d for d in service.builder_datasets(pm['pay'].user)['datasets'] if d['key'] == 'pay_master')['columns']}
    assert not {k for k in keys if k.endswith('_enc')} and 'pan' not in keys


def test_access_and_the_export_audit(pm):
    assert [d['key'] for d in service.builder_datasets(pm['pay'].user)['datasets']] == ['pay_master']
    assert 'pay_master' in [d['key'] for d in service.builder_datasets(pm['hr'].user)['datasets']]
    with pytest.raises(ForbiddenError):
        service.run_adhoc(pm['pay'].user, {'dataset': 'employees', 'columns': ['emp_code']})
    auth = {'HTTP_AUTHORIZATION': f'Bearer {pm["mgr"].token}'}
    body = json.dumps({'dataset': 'pay_master', 'columns': ['emp_code']})
    assert Client().post('/api/v1/reports/adhoc/run', body, content_type='application/json', **auth).status_code == 403
    auth = {'HTTP_AUTHORIZATION': f'Bearer {pm["pay"].token}'}
    r = Client().post('/api/v1/reports/adhoc/run?format=csv', body, content_type='application/json', **auth)
    assert r.status_code == 200 and 'E001' in r.content.decode()
    a = AuditLog.objects.filter(table_name='adhoc_report', action='export').order_by('-id').first()
    assert (a.after['dataset'], a.after['columns']) == ('pay_master', ['emp_code'])
    # A saved Pay master report is the payroll admin's to keep; an HR-only one is not.
    saved = service.create_saved(pm['pay'].user, {'name': 'Cut-over check', 'definition': {'dataset': 'pay_master', 'columns': ['emp_code']}})
    assert [r['name'] for r in service.list_saved(pm['pay'].user)] == ['Cut-over check']
    assert service.run_saved(pm['pay'].user, str(saved['id']))['rows'][0]['emp_code'] == 'E001'
    with pytest.raises(ForbiddenError):
        service.create_saved(pm['pay'].user, {'name': 'People', 'definition': {'dataset': 'employees', 'columns': ['emp_code']}})
