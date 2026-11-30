"""
Import jobs and the employee basic info import (docs/rigo-parity EV-1, CH-1): upload, verify, import; Rigo's own
column names; placement with branch, department and manager; BS dates; one open job per kind; retired employees.
"""
from __future__ import annotations

import io
import json
import zipfile
from datetime import date

import pytest
from django.test import Client

from empora.core.errors import BadRequestError, ConflictError
from empora.db.models import (AuditLog, CareerEvent, Employee, EmployeeAssignment, EmployeeExit, EmployeeFamily, ImportJob,
                              ImportRow, LifecycleCase)
from empora.imports import service
from empora.imports.xlsx import Sheet, read_xlsx, write_xlsx
from engines.bs_calendar import BsDate, bs_to_ad

from .conftest import csv_of, upload

HEAD = ['EID', 'Name', 'Branch', 'Department', 'Sub Department', 'Manager', 'Appointment Date', 'Job Status', 'Level',
        'Designation', 'Unit', 'Location']


def good_rows() -> list[list]:
    rows = [['0100', 'Hari Prasad', 'Head Office', 'Production', '', 'E002', '2026-01-05', 'Contract', 'Officer', 'Accountant',
             'Maida', 'Hetauda']]
    for i in range(1, 10):
        rows.append([f'01{i:02d}', f'Person {i}', 'HQ', 'PROD', 'Maida Mill' if i % 2 else '', '0100', '2026-02-01',
                     'Permanent', 'Jr.Officer', 'Operator', '', ''])
    return rows


BAD = [['0200', 'Bad Date', 'HQ', 'PROD', '', 'E002', '2026-13-40', 'Contract', '', '', '', ''],
       ['0201', 'Bad Branch', 'Pokhara', 'PROD', '', 'E002', '2026-02-01', 'Contract', '', '', '', '']]


def by_code(w, code):
    return Employee.objects.for_company(w.company_id).get(emp_code=code)


def placement(emp_id):
    return EmployeeAssignment.objects.filter(employee_id=emp_id).values('branch_id', 'org_unit_id', 'manager_id',
                                                                        'worker_category_id').get()


def test_twelve_rows_ten_ok_two_issues_and_import_places_each_person(w):
    text = csv_of([HEAD, *good_rows()[:5], *BAD, *good_rows()[5:]])
    job = upload(w.hr, 'basic', text)['job']
    assert (job['total'], job['ok'], job['issues'], job['status']) == (12, 10, 2, 'verified')
    issues = service.get_job(w.hr, job['id'], 'issues')['rows']
    assert [r['row'] for r in issues] == [7, 8]
    assert any('Appointment Date' in m or 'Join date' in m for m in issues[0]['issues'])
    assert any('"Pokhara" is not a branch' in m for m in issues[1]['issues'])
    assert len(service.get_job(w.hr, job['id'], 'ok')['rows']) == 10

    out = service.apply(w.hr, job['id'])['job']
    assert (out['status'], out['applied']) == ('imported', 10)
    codes = [r[0] for r in good_rows()]
    assert sorted(Employee.objects.for_company(w.company_id).filter(emp_code__in=codes).values_list('emp_code', flat=True)) == codes
    head = by_code(w, '0100')                       # Rigo's ID exactly as it is: leading zeros kept
    assert (head.job_level, head.designation, head.business_unit, head.work_location) == ('Officer', 'Accountant', 'Maida', 'Hetauda')
    assert placement(head.id) == {'branch_id': head_branch(w), 'org_unit_id': uuid(w.prod), 'manager_id': uuid(w.ram),
                                  'worker_category_id': uuid(w.contract)}
    p1, p2 = by_code(w, '0101'), by_code(w, '0102')
    assert placement(p1.id)['org_unit_id'] == uuid(w.mill) and placement(p2.id)['org_unit_id'] == uuid(w.prod)
    assert placement(p1.id)['manager_id'] == head.id    # a manager further up the same sheet
    assert p1.join_date == date(2026, 2, 1) and p1.job_level == 'Jr.Officer'
    ids = list(Employee.objects.for_company(w.company_id).filter(emp_code__in=codes).values_list('id', flat=True))
    assert CareerEvent.objects.filter(employee_id__in=ids, kind='hire').count() == 10
    audits = AuditLog.objects.filter(table_name='employee', action='create', row_id__in=[str(i) for i in ids])
    assert audits.count() == 10 and all(a.after['importJobId'] == job['id'] for a in audits)
    assert AuditLog.objects.filter(table_name='import_job', row_id=job['id'], action__in=['upload', 'import']).count() == 2
    assert ImportRow.objects.filter(job_id=job['id'], status='applied').count() == 10

    # Running the same file again adds nobody twice.
    again = upload(w.hr, 'basic', text)['job']
    assert (again['total'], again['ok'], again['issues']) == (12, 0, 12)
    assert 'is already in Empora' in service.get_job(w.hr, again['id'], 'issues')['rows'][0]['issues'][0]
    with pytest.raises(ConflictError, match='nothing to import'):
        service.apply(w.hr, again['id'])
    assert Employee.objects.for_company(w.company_id).filter(emp_code__in=codes).count() == 10


def uuid(s):
    import uuid as u
    return u.UUID(str(s))


def head_branch(w):
    return uuid(w.branch_id)


def test_bs_dates_from_an_xlsx_are_stored_as_ad(w):
    head = ['EID', 'First Name', 'Last Name', 'Branch', 'Join Date', 'Date of Birth', "Father's Name"]
    data = write_xlsx([Sheet('Notes', [['ignored']]),
                       Sheet('Employees', [head, ['0042', 'Gita', 'Rai', 'HQ', '2082-10-01', '2055-01-15', 'Ram Rai']])])
    job = upload(w.hr, 'basic', data, {'dateSystem': 'bs'}, name='basic.xlsx')['job']
    assert (job['ok'], job['issues']) == (1, 0), service.get_job(w.hr, job['id'])['rows']
    service.apply(w.hr, job['id'])
    e = by_code(w, '0042')
    assert e.name_en == 'Gita Rai'
    assert e.join_date == date.fromisoformat(bs_to_ad(BsDate(2082, 10, 1)))
    assert e.dob == date.fromisoformat(bs_to_ad(BsDate(2055, 1, 15)))
    assert EmployeeFamily.objects.filter(employee_id=e.id, relation='father', name='Ram Rai').exists()
    # A date that does not exist is a row issue.
    bad = upload(w.hr, 'basic', csv_of([head, ['0043', 'A', 'B', 'HQ', '2026-13-01', '', '']]))['job']
    assert bad['issues'] == 1


def test_one_open_job_per_kind_and_cancel_frees_it(w):
    text = csv_of([HEAD, good_rows()[0]])
    first = upload(w.hr, 'basic', text)['job']
    with pytest.raises(ConflictError, match='already in progress'):
        upload(w.hr2, 'basic', text)
    kinds = {k['key']: k for k in service.list_kinds(w.hr2)['kinds']}
    assert kinds['basic']['openJob']['id'] == first['id'] and kinds['accounts']['openJob'] is None
    service.cancel(w.hr2, first['id'])
    assert ImportJob.objects.get(pk=first['id']).status == 'cancelled'
    with pytest.raises(ConflictError, match='cancelled'):
        service.apply(w.hr, first['id'])
    second = upload(w.hr2, 'basic', text)['job']
    assert second['status'] == 'verified'


def test_retired_rows_create_exited_people_without_an_offboarding_case(w):
    head = ['EID', 'Name', 'Branch', 'Join Date', 'Separation Date', 'Separation Type', 'Remarks']
    text = csv_of([head, ['0300', 'Old Timer', 'HQ', '2020-01-01', '2025-06-30', 'Retired', 'Long service'],
                   ['0301', 'No Exit', 'HQ', '2020-01-01', '', 'Resignation', '']])
    job = upload(w.hr, 'basic', text, {'employees': 'retired'})['job']
    assert (job['ok'], job['issues']) == (1, 1)
    rows = service.get_job(w.hr, job['id'], 'issues')['rows']
    assert rows[0]['issues'] == ['Separation date is required for a retired employee']
    service.apply(w.hr, job['id'])
    e = by_code(w, '0300')
    assert (e.status, e.exit_date) == ('exited', date(2025, 6, 30))
    x = EmployeeExit.objects.get(employee_id=e.id)
    assert (x.status, x.kind, x.accepted_lwd, x.voluntary) == ('completed', 'retirement', date(2025, 6, 30), True)
    assert not LifecycleCase.objects.filter(employee_id=e.id).exists()
    assert set(CareerEvent.objects.filter(employee_id=e.id).values_list('kind', flat=True)) == {'hire', 'separation'}


def test_template_has_lookup_sheets(w):
    from empora.db.models import Designation
    Designation.objects.create(company_id=w.company_id, code='ACC', name_en='Accountant')
    r = Client().get('/api/v1/imports/basic/template', {'dateSystem': 'bs'}, HTTP_AUTHORIZATION=f'Bearer {w.hr_token}')
    assert r.status_code == 200 and r['Content-Type'].startswith('application/vnd.openxmlformats')
    data = r.content
    workbook = zipfile.ZipFile(io.BytesIO(data)).read('xl/workbook.xml').decode()
    for name in ('Employees', 'Instructions', 'Branches', 'Departments', 'Job statuses', 'Designations'):
        assert f'name="{name}"' in workbook
    first = read_xlsx(data, 'Employees').rows[0][1]
    assert first[:3] == ['Employee code', 'Custom employee ID (EIN)', 'Name']
    depts = [row for _, row in read_xlsx(data, 'Departments').rows]
    assert ['Production › Maida Mill', 'MILL'] in depts
    assert ['Head Office', 'HQ'] in [row for _, row in read_xlsx(data, 'Branches').rows]
    assert ['Accountant'] in [row for _, row in read_xlsx(data, 'Designations').rows]
    assert any('BS date' in ' '.join(map(str, row)) for _, row in read_xlsx(data, 'Instructions').rows)


def test_api_upload_verify_import_and_roles(w):
    c = Client()
    auth = {'HTTP_AUTHORIZATION': f'Bearer {w.hr_token}'}
    f = io.BytesIO(csv_of([HEAD, *good_rows()[:2], BAD[1]]).encode())
    f.name = 'people.csv'
    r = c.post('/api/v1/imports', {'kind': 'basic', 'options': json.dumps({'dateSystem': 'ad'}), 'file': f}, **auth)
    assert r.status_code == 201, r.content
    jid = r.json()['job']['id']
    r = c.get(f'/api/v1/imports/{jid}', {'rows': 'issues'}, **auth)
    assert [x['row'] for x in r.json()['rows']] == [4]
    r = c.post(f'/api/v1/imports/{jid}/apply', **auth)
    assert r.status_code == 200 and r.json()['job']['applied'] == 2
    emp = {'HTTP_AUTHORIZATION': f'Bearer {w.employee_token}'}
    assert c.get('/api/v1/imports/kinds', **emp).status_code == 403
    assert c.get(f'/api/v1/imports/{jid}', **emp).status_code == 403
    pay = {'HTTP_AUTHORIZATION': f'Bearer {w.payroll_token}'}
    assert [k['key'] for k in c.get('/api/v1/imports/kinds', **pay).json()['kinds']] == ['pay', 'pay_history']
    assert c.get(f'/api/v1/imports/{jid}', **pay).status_code == 403


def test_headers_secrets_and_pan_checks(w):
    from empora.employees.service import update_employee
    update_employee(w.hr, w.sita, {'pan': '111222333'})
    with pytest.raises(BadRequestError, match='no Employee code column'):
        upload(w.hr, 'basic', 'Name,Branch\nA,HQ\n')
    head = ['emp_code', 'name_en', 'PAN No', 'Bank Account No', 'Bank Name', 'Favourite colour']
    text = csv_of([head, ['0500', 'Asha', '123456789', '00112233445566', 'Himalayan Bank Limited', 'blue'],
                   ['0501', 'Bina', '123456789', '', '', ''], ['0502', 'Chet', '111222333', '', '', '']])
    job = upload(w.hr, 'basic', text)['job']
    assert job['notes'] == ['Not imported (Empora has no such column): "Favourite colour"']
    rows = service.get_job(w.hr, job['id'])['rows']
    assert rows[0]['issues'] == rows[1]['issues'] == ['PAN No •••• 6789: duplicate PAN in file (rows 2, 3)']
    assert rows[2]['issues'] == ['PAN No •••• 2333 is already recorded for E001']
    stored = list(ImportRow.objects.filter(job_id=job['id']).values('data', 'secret_enc'))
    assert '123456789' not in json.dumps([s['data'] for s in stored]) and '00112233445566' not in json.dumps([s['data'] for s in stored])
    assert all(s['secret_enc'] for s in stored)
    service.cancel(w.hr, job['id'])
    assert not ImportRow.objects.filter(job_id=job['id'], secret_enc__isnull=False).exists()

    ok = upload(w.hr, 'basic', csv_of([head, ['0503', 'Dev', '987654321', '00112233445566', 'Himalayan Bank Limited', '']]))['job']
    service.apply(w.hr, ok['id'])
    e = by_code(w, '0503')
    assert e.pan_enc and e.bank_account_last4 == '5566' and e.bank_code == 'Himalayan Bank Limited'
    assert not ImportRow.objects.filter(job_id=ok['id'], secret_enc__isnull=False).exists()


def test_manager_checks(w):
    text = csv_of([HEAD, ['0600', 'A', 'HQ', '', '', 'X999', '2026-01-01', '', '', '', '', ''],
                   ['0601', 'B', 'HQ', '', '', '0600', '2026-01-01', '', '', '', '', ''],
                   ['0602', 'C', 'HQ', '', '', '0602', '2026-01-01', '', '', '', '', '']])
    rows = service.get_job(w.hr, upload(w.hr, 'basic', text)['job']['id'])['rows']
    assert rows[0]['issues'] == ['Manager "X999" is not an employee code in Empora or in this sheet']
    assert rows[1]['issues'] == ['Manager "0600" (row 2) has an issue itself, so this row would be added without its manager']
    assert rows[2]['issues'] == ['Manager cannot be the employee themselves']
