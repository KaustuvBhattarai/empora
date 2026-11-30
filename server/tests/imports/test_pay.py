"""
Pay information import (docs/rigo-parity EV-3) and the salary import for the go-live load and mass changes (PS-7):
one row per person with the structure, the start and an amount per head, written as effective-dated salary versions.
"""
from __future__ import annotations

from datetime import date

import pytest
from django.test import Client

from empora.core.errors import BadRequestError, ConflictError
from empora.db.models import Employee, ImportJob, SalaryAssignment, SalaryComponent
from empora.imports import service
from empora.imports.xlsx import read_xlsx
from empora.payroll import salary_history
from tests.payroll.helpers import attendance_for, get, master_data, one, post

from .conftest import csv_of, upload

HEAD = ['EID', 'Employee Name', 'Salary structure', 'Effective from', 'Basic salary', 'Dearness allowance']
LOAD = [['E001', 'Sita Sharma', 'STD', '2026-01-01', '40000', '5000'],
        ['E002', 'Ram Thapa', 'STD', '2026-01-01', '30000', '']]


def timeline(emp_id):
    return [(a.valid.lower, a.valid.upper, a.base_amounts)
            for a in SalaryAssignment.objects.filter(employee_id=emp_id).order_by('valid__startswith')]


def load(w, user=None, rows=LOAD, options=None):
    job = upload(user or w.payroll, 'pay', csv_of([HEAD, *rows]), options or {'reason': 'Go-live load'})['job']
    assert (job['ok'], job['issues']) == (len(rows), 0), service.get_job(w.payroll, job['id'])['rows']
    return service.apply(user or w.payroll, job['id'])['job']


def test_go_live_load_revision_keeps_blank_heads_and_reupload_is_no_change(w):
    assert load(w)['status'] == 'imported'
    assert timeline(w.sita) == [(date(2026, 1, 1), None, {'BASIC': '40000.00', 'DA': '5000.00'})]
    assert timeline(w.ram) == [(date(2026, 1, 1), None, {'BASIC': '30000.00'})]

    # The template lists each person with their current amounts per head; uploading it again changes nothing.
    _, data, _ = service.template(w.payroll, 'pay', {'heads': 'BASIC,DA'})
    sheet = [row for _, row in read_xlsx(data, 'Pay information').rows]
    assert sheet[0][-2:] == ['Basic salary', 'Dearness allowance']
    assert sheet[1][0] == 'E001' and sheet[1][6:9] == ['STD', '1', '2026-01-01'] and sheet[1][-2:] == ['40000.00', '5000.00']
    tok = {'HTTP_AUTHORIZATION': f'Bearer {w.payroll_token}'}
    r = Client().get('/api/v1/payroll/assignments.csv', {'heads': 'BASIC,DA'}, **tok)
    assert r.status_code == 200 and r['Content-Disposition'].endswith('"salaries.csv"')
    r = Client().post('/api/v1/payroll/assignments/import', r.content.decode('utf-8-sig'), content_type='text/csv', **tok)
    assert r.status_code == 200 and r.json()['message'] == 'No changes' and r.json()['unchanged'] == 2

    # A revision from Shrawan with only Basic: Dearness allowance keeps its amount, the earlier version is kept.
    rows = [['E001', '', '', '2026-07-17', '45000', '']]
    job = upload(w.payroll, 'pay', csv_of([HEAD, *rows]), {'reason': 'Annual increment'})['job']
    changes = service.get_job(w.payroll, job['id'])['rows'][0]['changes']
    assert {'field': 'BASIC', 'label': 'BASIC', 'from': '40000.00', 'to': '45000.00'} in changes
    service.apply(w.payroll, job['id'])
    assert timeline(w.sita) == [(date(2026, 1, 1), date(2026, 7, 17), {'BASIC': '40000.00', 'DA': '5000.00'}),
                                (date(2026, 7, 17), None, {'BASIC': '45000.00', 'DA': '5000.00'})]
    h = salary_history.history(w.company_id, w.sita)['changes'][0]
    assert (h['reason'], h['importJobId'], h['baseAmounts']) == ('Annual increment', job['id'], {'BASIC': '45000.00', 'DA': '5000.00'})


def test_one_bad_row_stops_the_whole_batch(w):
    head = [*HEAD, 'Gym allowance']
    rows = [['E001', '', 'STD', '2026-01-01', '40000', '', ''], ['E002', '', 'STD', '2026-01-01', '30000', '', '500'],
            ['E003', '', 'STD', '2026-01-01', '30000', '', '']]
    job = upload(w.payroll, 'pay', csv_of([head, *rows]))['job']
    assert (job['total'], job['ok'], job['issues']) == (3, 1, 2)
    got = service.get_job(w.payroll, job['id'], 'issues')['rows']
    assert [(r['row'], r['issues']) for r in got] == [(3, ['"Gym allowance" is not a pay head in Empora']),
                                                      (4, ['EID "E003" is not an employee in Empora'])]
    with pytest.raises(ConflictError, match='2 rows have issues'):
        service.apply(w.payroll, job['id'])
    assert not SalaryAssignment.objects.filter(employee_id__in=[w.sita, w.ram]).exists()
    service.cancel(w.payroll, job['id'])

    # The CSV API reports every row and keeps no job.
    tok = {'HTTP_AUTHORIZATION': f'Bearer {w.payroll_token}'}
    r = Client().post('/api/v1/payroll/assignments/import?dryRun=true', csv_of([head, *rows]), content_type='text/csv', **tok)
    assert r.status_code == 400 and [e['row'] for e in r.json()['errors']] == [3, 4]
    r = Client().post('/api/v1/payroll/assignments/import', csv_of([head, *rows]), content_type='text/csv', **tok)
    assert r.status_code == 400 and r.json()['issues'] == 2
    assert not ImportJob.objects.filter(kind='pay', status__in=['verified', 'submitted']).exists()
    assert not SalaryAssignment.objects.filter(employee_id__in=[w.sita, w.ram]).exists()


def test_heads_are_checked_against_the_structure(w):
    SalaryComponent.objects.for_company(w.company_id).filter(code='HRA').update(formula='BASIC * 0.1')
    head = ['EID', 'Salary structure', 'Effective from', 'BASIC', 'House rent allowance', 'Wage basis']
    rows = [['E001', 'STD', '2083-04', '40000', '4000', ''], ['E002', 'NOPE', '2026-01-01', '30000', '', ''],
            ['E002', 'STD', '2026-01-01', '30000', '', 'Daily']]
    got = service.get_job(w.payroll, upload(w.payroll, 'pay', csv_of([head, *rows]))['job']['id'])['rows']
    assert got[0]['issues'] == [] and got[0]['warnings'] == [
        'House rent allowance is calculated by its formula; the amount in the sheet is not used']
    assert got[0]['display']['from'] == '2083-04'
    assert any(c['field'] == 'from' and c['to'] == '2026-07-17' for c in got[0]['changes'])   # BS month 2083-04 starts 17 July
    assert got[1]['issues'] == ['Salary structure "NOPE" is not a salary structure in Empora']
    assert got[2]['issues'] == ['EID "E002" is in this sheet more than once (rows 3 and 4)']
    with pytest.raises(BadRequestError, match='not pay heads: GYM'):
        service.template(w.payroll, 'pay', {'heads': 'GYM'})


def test_a_backdated_row_waits_for_a_second_approval(w, monkeypatch):
    load(w)
    import empora.imports.pay as pay
    monkeypatch.setattr(pay, '_locked_through', lambda cid, ids: {str(i): date(2026, 9, 16) for i in ids})
    job = upload(w.payroll, 'pay', csv_of([HEAD, ['E001', '', '', '2026-08-17', '42000', '']]), {'reason': 'Correction'})['job']
    row = service.get_job(w.payroll, job['id'])['rows'][0]
    assert row['warnings'][0].startswith('Starts on or before 2026-09-16, inside pay already locked')
    out = service.apply(w.payroll, job['id'])['job']
    assert out['status'] == 'submitted'                       # maker-checker is off in DEMO, yet it waits
    assert timeline(w.sita)[-1][2]['BASIC'] == '40000.00'
    done = service.apply(w.hr, job['id'])['job']              # another HR or payroll user approves the batch
    assert done['status'] == 'imported' and timeline(w.sita)[-1][2]['BASIC'] == '42000.00'
    h = salary_history.history(w.company_id, w.sita)['changes'][0]
    assert h['requestedBy'] == w.payroll.name and h['reason'] == 'Correction'


def test_template_filters_and_roles(w):
    load(w)
    Employee.objects.for_company(w.company_id).filter(emp_code='E001').update(job_level='Officer')

    def codes(**q):
        _, data, _ = service.template(w.payroll, 'pay', q)
        return [row[0] for _, row in read_xlsx(data, 'Pay information').rows][1:]
    assert codes() == ['E001', 'E002']
    assert codes(branchId=w.branch_id) == ['E001', 'E002']
    assert codes(level='Officer') == ['E001']
    assert codes(orgUnitId=w.prod) == [] and codes(category=w.contract) == []
    with pytest.raises(BadRequestError, match='branchId must be an id'):
        service.template(w.payroll, 'pay', {'branchId': 'HQ'})
    emp = {'HTTP_AUTHORIZATION': f'Bearer {w.employee_token}'}
    assert Client().get('/api/v1/imports/pay/template', **emp).status_code == 403
    assert Client().get('/api/v1/payroll/assignments.csv', **emp).status_code == 403


def test_a_pay_run_after_the_import_uses_the_new_amounts(w, demo):
    master_data(demo)
    load(w)
    tok = w.payroll_token
    for emp in (w.sita, w.ram):
        attendance_for(emp, '2026-08-17', '2026-09-16')
    pid = post(tok, '/periods', {'bsYear': 2083, 'bsMonth': 5}).body['period']['id']
    run = post(tok, '/runs', {'periodId': pid}).body['id']
    assert post(tok, f'/runs/{run}/compute', {}).status == 200
    line = one("""SELECT l.amount::text AS a FROM payslip_line l JOIN payslip p ON p.id = l.payslip_id
                  WHERE p.run_id = %s AND p.employee_id = %s AND l.component_code = 'BASIC'""", [run, w.sita])
    assert line['a'] == '40000.00'
    assert get(tok, f'/runs/{run}').status == 200
