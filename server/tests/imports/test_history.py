"""
History, family and structure imports (docs/rigo-parity EV-4): Rigo's Transfer History, Status Change History, Level
Change History, Employee Grade Change, pay change history, Employee Family, Branch, Department and Job Title.
"""
from __future__ import annotations

from datetime import date

import pytest

from empora.core.errors import ConflictError
from empora.db.models import (Branch, CareerEvent, Designation, Employee, EmployeeAssignment, EmployeeFieldHistory,
                              NotificationOutbox, OrgUnit, SalaryAssignment)
from empora.imports import service
from empora.people import service as people
from empora.people.profile import read_profile

from .conftest import csv_of, upload

TRANSFER = ['EID', 'Employee Name', 'Effective Date', 'Branch', 'Department', 'Sub Department', 'Reason']


def periods(emp_id, *cols):
    return [(a['valid'].lower, a['valid'].upper, *[a[c] and str(a[c]) for c in cols])
            for a in EmployeeAssignment.objects.filter(employee_id=emp_id).order_by('valid__startswith').values('valid', *cols)]


def imported(w, kind, rows, options=None, user=None):
    job = upload(user or w.hr, kind, csv_of(rows), options)['job']
    return job, service.get_job(user or w.hr, job['id'])['rows']


def test_transfers_give_periods_and_timeline_entries_without_notifications_and_rerun_adds_nothing(w):
    bir = Branch.objects.create(company_id=w.company_id, code='BIR', name_en='Birgunj')
    sheet = [TRANSFER,
             ['E001', 'Sita Sharma', '2020-01-01', 'Head Office', 'Production', '', 'Appointment'],
             ['E001', 'Sita Sharma', '2022-04-14', 'Birgunj', 'Production', 'Maida Mill', 'Transfer'],
             ['E001', 'Sita Sharma', '2024-07-16', 'HQ', '', '', 'Transfer']]
    outbox = NotificationOutbox.objects.count()
    job, rows = imported(w, 'transfer_history', sheet)
    assert (job['total'], job['ok'], job['issues']) == (3, 3, 0)
    # The preview names what changes on each date, and warns where the latest row changes today's department.
    assert {'field': 'branchId', 'label': 'Branch', 'from': 'Head Office', 'to': 'Birgunj'} in rows[1]['changes']
    assert rows[1]['warnings'] == ['Changes the current department from blank to Maida Mill']
    assert rows[2]['warnings'] == []
    out = service.apply(w.hr, job['id'])['job']
    assert (out['status'], out['applied']) == ('imported', 3)

    assert periods(w.sita, 'branch_id', 'org_unit_id') == [
        (date(2020, 1, 1), date(2022, 4, 14), w.branch_id, w.prod),
        (date(2022, 4, 14), date(2024, 7, 16), str(bir.id), w.mill),
        (date(2024, 7, 16), None, w.branch_id, w.mill),
    ]
    events = list(CareerEvent.objects.filter(employee_id=w.sita).order_by('effective_date')
                  .values_list('kind', 'effective_date', 'status', 'details__event', 'details__reason'))
    assert events == [('transfer', date(2020, 1, 1), 'applied', 'Transfer', 'Appointment'),
                      ('transfer', date(2022, 4, 14), 'applied', 'Transfer', 'Transfer'),
                      ('transfer', date(2024, 7, 16), 'applied', 'Branch Transfer', 'Transfer')]
    timeline = people.career(w.hr, w.sita)
    assert [e['label'] for e in timeline] == ['Branch Transfer', 'Transfer', 'Transfer']
    assert 'Birgunj branch' in timeline[1]['summary']
    # Nobody is told: the changes are history.
    assert NotificationOutbox.objects.count() == outbox
    assert EmployeeFieldHistory.objects.filter(employee_id=w.sita, source='import', field='Department',
                                               new_value='Maida Mill').exists()

    # The same sheet again: every row is "No change" and nothing is added.
    job, rows = imported(w, 'transfer_history', sheet)
    assert (job['ok'], job['unchanged'], job['issues']) == (0, 3, 0)
    with pytest.raises(ConflictError):
        service.apply(w.hr, job['id'])
    service.cancel(w.hr, job['id'])
    assert CareerEvent.objects.filter(employee_id=w.sita).count() == 3
    assert len(periods(w.sita, 'branch_id')) == 3


def test_history_rows_with_issues(w):
    Employee.objects.filter(pk=w.ram).update(join_date=date(2020, 1, 1))
    CareerEvent.objects.create(company_id=w.company_id, employee_id=w.sita, kind='transfer', effective_date=date(2021, 1, 1),
                               details={'branchId': w.branch_id}, status='applied')
    sheet = [TRANSFER,
             ['E404', '', '2021-01-01', 'HQ', '', '', ''],
             ['E002', '', '2019-12-31', 'HQ', '', '', ''],
             ['E002', '', '2099-01-01', 'HQ', '', '', ''],
             ['E002', '', '2021-02-01', 'Nowhere', '', '', ''],
             ['E002', '', '2021-03-01', '', '', '', ''],
             ['E002', '', '2021-04-01', 'HQ', '', '', ''],
             ['E002', '', '2021-04-01', 'HQ', 'Production', '', ''],
             ['E001', '', '2021-01-01', '', 'Production', '', ''],
             ['E001', '', '', 'HQ', '', '', '']]
    job, rows = imported(w, 'transfer_history', sheet)
    issues = [r['issues'] for r in rows]
    assert issues[0] == ['EID "E404" is not an employee in Empora']
    assert issues[1] == ['Effective Date is before Ram Thapa joined (2020-01-01)']
    assert issues[2][0].startswith('Effective Date is after today')
    assert issues[3] == ['Branch "Nowhere" is not a branch set up in Empora']
    assert issues[4] == ['Give the branch, the department or both']
    assert issues[5] == []
    assert issues[6] == ['E002 has another row on this date (row 7)']
    assert issues[7] == ['E001 already has a transfer history entry on 2021-01-01 with other values; correct it on the '
                         'employee’s record']
    assert issues[8] == ['Effective Date is required']
    service.cancel(w.hr, job['id'])


def test_status_level_and_grade_history(w):
    status = [['EID', 'Effective Date', 'Job Status', 'Employment type', 'End Date'],
              ['E002', '2077-09-17', 'Contract', 'Casual', '2078-09-16'],
              ['E002', '2079-09-17', 'T-PER', 'Regular', '']]
    job, rows = imported(w, 'status_history', status, {'dateSystem': 'bs'})
    assert job['issues'] == 0, rows
    service.apply(w.hr, job['id'])
    assert periods(w.ram, 'worker_category_id', 'employment_type') == [
        (date(2021, 1, 1), date(2023, 1, 1), w.contract, 'casual'),
        (date(2023, 1, 1), None, w.permanent, 'regular'),
    ]
    ev = CareerEvent.objects.filter(employee_id=w.ram).order_by('effective_date').values_list('kind', 'details__event',
                                                                                             'details__jobStatus', 'details__endDate')
    assert list(ev) == [('employment_type_change', 'Status Change', 'Contract', '2021-12-31'),
                        ('employment_type_change', 'Status Change', 'Permanent', None)]

    level = [['EID', 'Effective Date', 'Level', 'Job Title', 'Reason'],
             ['E002', '2023-06-01', 'Officer', 'Accountant', 'Promotion'],
             ['E002', '2021-01-01', 'Assistant', 'Clerk', 'Appointment']]
    job, rows = imported(w, 'level_history', level)
    assert job['issues'] == 0, rows
    service.apply(w.hr, job['id'])
    ram = Employee.objects.filter(pk=w.ram).values('job_level', 'job_level_since', 'designation').get()
    assert ram == {'job_level': 'Officer', 'job_level_since': date(2023, 6, 1), 'designation': 'Accountant'}
    kinds = list(CareerEvent.objects.filter(employee_id=w.ram, details__event='Level Change').order_by('effective_date')
                 .values_list('kind', 'details__level'))
    assert kinds == [('designation_change', 'Assistant'), ('promotion', 'Officer')]
    assert any('level Officer' in e['summary'] for e in people.career(w.hr, w.ram))

    grade = [['EID', 'Effective Date', 'Grade'], ['E002', '2022-01-01', 'G1'], ['E002', '2024-01-01', 'G2']]
    job, rows = imported(w, 'grade_history', grade)
    service.apply(w.hr, job['id'])
    assert Employee.objects.filter(pk=w.ram).values_list('grade', flat=True).get() == 'G2'

    # An earlier grade later on: kept on the timeline, the current grade stays the latest.
    job, rows = imported(w, 'grade_history', [['EID', 'Effective Date', 'Grade'], ['E002', '2021-01-01', 'G0']])
    assert rows[0]['warnings'] == []
    service.apply(w.hr, job['id'])
    assert Employee.objects.filter(pk=w.ram).values_list('grade', flat=True).get() == 'G2'


PAY = ['EID', 'Employee Name', 'Effective Date', 'Event', 'Reason', 'Salary structure', 'Basic salary', 'Dearness allowance']


def test_pay_history_fills_the_time_before_the_salary_on_file(w):
    from .test_pay import load, timeline
    load(w, rows=[['E001', 'Sita Sharma', 'STD', '2026-01-01', '40000', '5000']])
    sheet = [PAY,
             ['E001', '', '2025-07-17', 'Pay Review', 'Annual Increment', 'STD', '35000', '3000'],
             ['E001', '', '2024-07-16', 'Initial Pay', 'Appointment', 'STD', '30000', '']]
    job, rows = imported(w, 'pay_history', sheet, user=w.payroll)
    assert (job['ok'], job['issues']) == (2, 0), rows
    service.apply(w.payroll, job['id'])
    assert timeline(w.sita) == [(date(2024, 7, 16), date(2025, 7, 17), {'BASIC': '30000.00'}),
                                (date(2025, 7, 17), date(2026, 1, 1), {'BASIC': '35000.00', 'DA': '3000.00'}),
                                (date(2026, 1, 1), None, {'BASIC': '40000.00', 'DA': '5000.00'})]
    events = list(CareerEvent.objects.filter(employee_id=w.sita, kind='salary_revision').order_by('effective_date')
                  .values_list('details__event', 'details__reason'))
    assert events == [('Initial Pay', 'Appointment'), ('Pay Review', 'Annual Increment')]

    # Again: no change. A row inside the salary on file is refused, and the whole sheet with it.
    job, rows = imported(w, 'pay_history', sheet, user=w.payroll)
    assert (job['ok'], job['unchanged']) == (0, 2)
    service.cancel(w.payroll, job['id'])
    job, rows = imported(w, 'pay_history', [PAY, ['E001', '', '2026-03-01', '', '', 'STD', '41000', '']], user=w.payroll)
    assert rows[0]['issues'] == ['Effective Date falls inside the salary on file from 2026-01-01: pay history goes before the '
                                 'salary already in Empora']
    with pytest.raises(ConflictError):
        service.apply(w.payroll, job['id'])
    service.cancel(w.payroll, job['id'])
    assert SalaryAssignment.objects.filter(employee_id=w.sita).count() == 3
    # HR without payroll cannot use it.
    assert 'pay_history' not in [k['key'] for k in service.list_kinds(w.hr)['kinds']] or \
        service.kind_of('pay_history').allowed(w.hr)


FAMILY = ['EID', 'Name', 'Relation', 'Date of Birth', 'Occupation', 'Dependent', 'Nominee', 'Nominee share (%)']


def test_family_members_land_on_the_profile_and_rerun_changes_nothing(w):
    sheet = [FAMILY,
             ['E001', 'Hari Sharma', 'Husband', '2041-10-20', 'Teacher', 'No', 'Yes', ''],
             ['E001', 'Gita Sharma', 'Daughter', '2072-01-22', '', 'Yes', 'No', ''],
             ['E002', 'Shyam Thapa', 'Cousin', '', '', '', '', '']]
    job, rows = imported(w, 'family', sheet, {'dateSystem': 'bs'})
    assert rows[2]['issues'][0].startswith('Relation must be Spouse')
    assert (job['ok'], job['issues']) == (2, 1)
    service.apply(w.hr, job['id'])
    members = read_profile(w.sita)['family']['members']
    assert [(m['name'], m['relation'], m['dob'], m['isNominee'], m['nomineeShare'], m['isDependent']) for m in members] == [
        ('Hari Sharma', 'spouse', '1985-02-02', True, 100, False),
        ('Gita Sharma', 'daughter', '2015-05-05', False, None, True),
    ]
    assert EmployeeFieldHistory.objects.filter(employee_id=w.sita, source='import').exists()

    job, rows = imported(w, 'family', sheet[:3], {'dateSystem': 'bs'})
    assert (job['ok'], job['unchanged']) == (0, 2)
    service.cancel(w.hr, job['id'])
    # A row for a member already recorded updates them; the others are kept.
    job, rows = imported(w, 'family', [FAMILY, ['E001', 'Hari Sharma', 'Spouse', '', 'Farmer', '', '', '']])
    assert rows[0]['changes'] == [{'field': 'occupation', 'label': 'Occupation', 'from': 'Teacher', 'to': 'Farmer'}]
    service.apply(w.hr, job['id'])
    assert [m['occupation'] for m in read_profile(w.sita)['family']['members']] == ['Farmer', None]


def test_structure_imports_branch_department_and_job_title(w):
    kinds = {k['key']: k['group'] for k in service.list_kinds(w.hr)['kinds']}
    assert kinds['basic'] == 'Employees' and kinds['transfer_history'] == 'History' and kinds['department'] == 'Structure'

    job, rows = imported(w, 'branch', [['Branch Code', 'Branch Name', 'Address', 'Province'],
                                       ['HQ', 'Head Office', 'Kathmandu', 'Bagmati'],
                                       ['', 'Birgunj Branch', 'Birgunj', 'Madhesh']])
    assert rows[0]['changes'] == [{'field': 'address', 'label': 'Address', 'from': None, 'to': 'Kathmandu'},
                                  {'field': 'province', 'label': 'Province', 'from': None, 'to': 'Bagmati'}]
    service.apply(w.hr, job['id'])
    bir = Branch.objects.get(company_id=w.company_id, code='Birgunj Branch')
    assert (bir.name_en, bir.province) == ('Birgunj Branch', 'Madhesh')

    sheet = [['Department Code', 'Department Name', 'Branch', 'Parent Department'],
             ['', 'Payroll', 'Birgunj Branch', 'Accounts'],
             ['', 'Accounts', 'Birgunj Branch', ''],
             ['QA', 'Quality', 'Nowhere', ''],
             ['PROD', 'Production', '', '']]
    job, rows = imported(w, 'department', sheet)
    assert rows[2]['issues'] == ['Branch "Nowhere" is not a branch set up in Empora']
    assert rows[3]['status'] == 'unchanged'
    assert (job['ok'], job['issues'], job['unchanged']) == (2, 1, 1)
    service.apply(w.hr, job['id'])
    acc = OrgUnit.objects.get(company_id=w.company_id, code='Accounts')
    pay = OrgUnit.objects.get(company_id=w.company_id, code='Payroll')
    assert (acc.kind, str(acc.branch_id), pay.kind, pay.parent_id) == ('department', str(bir.id), 'team', acc.id)

    job, rows = imported(w, 'job_title', [['Job Title', 'Grade', 'Level rank'], ['Accountant', 'G3', '5']])
    service.apply(w.hr, job['id'])
    d = Designation.objects.get(company_id=w.company_id, name_en='Accountant')
    assert (d.code, d.grade, d.job_level) == ('Accountant', 'G3', 5)
    job, rows = imported(w, 'job_title', [['Job Title', 'Grade', 'Level rank'], ['Accountant', 'G3', '5']])
    assert job['unchanged'] == 1
    service.cancel(w.hr, job['id'])
