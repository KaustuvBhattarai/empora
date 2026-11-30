"""Education, training and reference records from Rigo's Employee Education, Employee Trainings and Employee Reference
reports (docs/rigo-parity CH-11)."""
from empora.db.models import LrnEnrollment
from empora.imports import service
from empora.imports.records import grade_of, passed_on
from empora.people.profile import read_profile

from .conftest import csv_of, upload

EDUCATION = ['Employee name', 'EID', 'Name of the degree', 'Qualification level', 'Faculty', 'Institution name',
             'University or board', 'Country', 'Pass year/month', 'Grade', 'Major subjects']
TRAINING = ['Employee name', 'EID', 'Training name', 'Year', 'Start date', 'Duration (days)', 'Institution name', 'Country']
REFERENCE = ['Employee Name', 'EID', 'Branch', 'Department', 'Level', 'Job Title', 'Status', 'Referrer Name', 'Organization',
             'Referrer Postion', 'Referrer Phone', 'Referrer Email']


def imported(w, kind, rows, options=None):
    job = upload(w.hr, kind, csv_of(rows), options)['job']
    return job, service.get_job(w.hr, job['id'])['rows']


def test_pass_years_and_grades_read_as_rigo_writes_them():
    assert passed_on('2015') == (2015, None)
    assert passed_on('2015/06') == (2015, 6)
    assert passed_on('June 2015') == (2015, 6)
    assert passed_on('2072 Asar') == (2015, 6)          # 1 Asar 2072 is 16 June 2015
    assert grade_of('72%') == ('percent', '72')
    assert grade_of('3.6') == ('gpa', '3.6')
    assert grade_of('GPA 3.25') == ('gpa', '3.25')
    assert grade_of('First division') == (None, 'First division')


def test_education_rows_land_on_the_profile_and_rerun_changes_nothing(w):
    sheet = [EDUCATION,
             ['Sita', 'E001', 'BBS', "Graduates/ Bachelor's Degree", 'Managment', 'Shanker Dev Campus', 'Tribhuvan University',
              'Nepal', '2072 Asar', '72%', 'Accounting'],
             ['Sita', 'E001', '', '10+2', 'Science', 'St. Xavier', 'NEB', 'Nepal', '2012', '3.2', ''],
             ['Ram', 'E002', 'Diploma in Civil', 'Polytechnic', '', '', '', '', '', '', ''],
             ['Ram', 'E999', 'BA', 'Graduates', '', 'Campus', '', '', '', '', '']]
    job, rows = imported(w, 'education', sheet)
    assert rows[2]['issues'] == ['Institution name is required']
    assert rows[3]['issues'][0].startswith('EID "E999" is not an employee')
    assert (job['ok'], job['issues']) == (2, 2)
    service.apply(w.hr, job['id'])
    items = read_profile(w.sita)['education']['items']
    assert [(x['level'], x['degree'], x['faculty'], x['endYear'], x['passedMonth'], x['gradeType'], x['result']) for x in items] == [
        ('bachelor', 'BBS', 'Managment', 2015, 6, 'percent', '72'),
        ('plus_two', None, 'Science', 2012, None, 'gpa', '3.2'),
    ]
    job, rows = imported(w, 'education', sheet[:3])
    assert (job['ok'], job['unchanged']) == (0, 2)


def test_trainings_become_recorded_courses_once(w):
    sheet = [TRAINING,
             ['Sita', 'E001', 'Food safety (HACCP)', '2025', '2025-01-10', '5', 'Nepal Bureau of Standards', 'Nepal'],
             ['Sita', 'E001', 'Fire drill', '2024', '', '', 'Plant', '']]
    job, rows = imported(w, 'trainings', sheet, {'dateSystem': 'ad'})
    assert (job['ok'], job['issues']) == (2, 0), rows
    service.apply(w.hr, job['id'])
    got = sorted(LrnEnrollment.objects.filter(employee_id=w.sita, source='record')
                 .values_list('course__title', 'started_on', 'days', 'status'))
    assert [(t, s and s.isoformat(), d, st) for t, s, d, st in got] == [
        ('Fire drill', None, None, 'completed'), ('Food safety (HACCP)', '2025-01-10', 5, 'completed')]
    job, rows = imported(w, 'trainings', sheet, {'dateSystem': 'ad'})
    assert (job['ok'], job['unchanged']) == (0, 2)


def test_references_land_on_the_profile(w):
    sheet = [REFERENCE, ['Sita', 'E001', 'HO', 'Accounts', 'Officer', 'Accountant', 'Permanent', 'Hari KC', 'NIC Asia',
                         'Manager', '9800000000', 'hari@example.com']]
    job, rows = imported(w, 'references', sheet)
    assert job['ok'] == 1, rows
    service.apply(w.hr, job['id'])
    assert read_profile(w.sita)['references']['items'] == [
        {'name': 'Hari KC', 'organisation': 'NIC Asia', 'jobTitle': 'Manager', 'phone': '9800000000', 'email': 'hari@example.com'}]
