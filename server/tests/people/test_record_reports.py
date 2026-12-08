"""Employee record reports (RP-18): the structured references table, and the education, experience and references
reports (company-scoped lists with placement, filters and a Bikram Sambat CSV)."""
from empora.db.models import EmployeeBackground, EmployeeReference
from tests.web.factories import make_employee, make_user

from .test_api_people import apis

EDU = {'items': [{'level': 'bachelor', 'degree': 'BBS', 'institution': 'Shanker Dev Campus',
                  'board': 'Tribhuvan University', 'faculty': 'Management', 'country': 'Nepal', 'endYear': 2015,
                  'passedMonth': 6, 'gradeType': 'percent', 'result': '72', 'majorSubjects': 'Accounting, Finance'}]}
EXP = {'items': [{'organisation': 'Chaudhary Group', 'designation': 'Officer', 'place': 'Kathmandu', 'country': 'Nepal',
                  'fromDate': '2016-01-01', 'toDate': '2018-12-31', 'responsibilities': 'Ledgers'}]}
REFS = {'items': [{'name': 'Hari KC', 'organisation': 'NIC Asia', 'jobTitle': 'Manager', 'email': 'hari@example.com',
                   'phone': '9800000000'}]}


def test_references_are_stored_as_a_structured_table_not_a_background_record(world):
    a = apis(world)
    w = world
    assert a['hr'].put(f'/people/{w.sita_id}/profile/references', REFS).status_code == 200
    # The row lives in employee_reference, with the API's jobTitle in the position column; none left in employee_background.
    row = EmployeeReference.objects.get(employee_id=w.sita_id)
    assert (row.name, row.organisation, row.position, row.email, row.phone) == (
        'Hari KC', 'NIC Asia', 'Manager', 'hari@example.com', '9800000000')
    assert not EmployeeBackground.objects.filter(employee_id=w.sita_id, kind='reference').exists()
    # It round-trips through the profile with the unchanged contract keys.
    got = a['sita'].get(f'/people/{w.sita_id}/profile').json()['profile']['references']['items']
    assert got == [{'name': 'Hari KC', 'organisation': 'NIC Asia', 'jobTitle': 'Manager', 'email': 'hari@example.com',
                    'phone': '9800000000'}]
    # Saving a shorter list replaces the whole list (like the other profile sub-records).
    assert a['hr'].put(f'/people/{w.sita_id}/profile/references', {'items': []}).status_code == 200
    assert EmployeeReference.objects.filter(employee_id=w.sita_id).count() == 0


def test_education_report_shows_the_rp18_fields_with_placement(world):
    a = apis(world)
    w = world
    assert a['hr'].put(f'/people/{w.sita_id}/profile/education', EDU).status_code == 200
    r = a['hr'].get('/people/record-reports/education')
    assert r.status_code == 200
    body = r.json()
    assert body['total'] == 1 and body['page'] == 1 and body['pageSize'] == 50
    row = body['items'][0]
    assert (row['emp_code'], row['employee'], row['branch']) == ('E001', 'Sita Sharma', 'Kathmandu')
    assert (row['level'], row['country'], row['passed_month'], row['passed_year'], row['major_subjects']) == (
        'Bachelor', 'Nepal', 6, 2015, 'Accounting, Finance')


def test_experience_report_shows_the_city_and_dates(world):
    a = apis(world)
    w = world
    assert a['hr'].put(f'/people/{w.sita_id}/profile/experience', EXP).status_code == 200
    row = a['hr'].get('/people/record-reports/experience').json()['items'][0]
    assert (row['organisation'], row['city'], row['country']) == ('Chaudhary Group', 'Kathmandu', 'Nepal')
    assert (row['from_date'], row['to_date']) == ('2016-01-01', '2018-12-31')


def test_references_report_lists_referees(world):
    a = apis(world)
    w = world
    assert a['hr'].put(f'/people/{w.sita_id}/profile/references', REFS).status_code == 200
    row = a['hr'].get('/people/record-reports/references').json()['items'][0]
    assert (row['reference'], row['organisation'], row['position'], row['phone'], row['email']) == (
        'Hari KC', 'NIC Asia', 'Manager', '9800000000', 'hari@example.com')


def test_filters_narrow_the_rows(world):
    a = apis(world)
    w = world
    a['hr'].put(f'/people/{w.sita_id}/profile/education', EDU)
    a['hr'].put(f'/people/{w.ram_id}/profile/education',
                {'items': [{'level': 'master', 'institution': 'TU'}]})
    all_rows = a['hr'].get('/people/record-reports/education').json()
    assert all_rows['total'] == 2
    # Search by name or code.
    assert a['hr'].get('/people/record-reports/education', q='Sita').json()['total'] == 1
    assert a['hr'].get('/people/record-reports/education', q='E002').json()['items'][0]['employee'] == 'Ram Bahadur'
    # Branch filter keeps the people placed there; another branch keeps nobody.
    assert a['hr'].get('/people/record-reports/education', branchId=w.branch_id).json()['total'] == 2
    assert a['hr'].get('/people/record-reports/education', branchId=w.sita_id).json()['total'] == 0
    # Everyone here is active, so "exited" is empty.
    assert a['hr'].get('/people/record-reports/education', status='exited').json()['total'] == 0


def test_csv_has_bikram_sambat_dates(world):
    a = apis(world)
    w = world
    a['hr'].put(f'/people/{w.sita_id}/profile/experience', EXP)
    r = a['hr'].get('/people/record-reports/experience.csv')
    assert r.status_code == 200
    assert r['Content-Type'].startswith('text/csv')
    text = r.content.decode('utf-8-sig')
    # RigoHR shows a date column twice: as Bikram Sambat and as AD.
    assert 'From (BS)' in text and 'From (AD)' in text
    assert 'Chaudhary Group' in text and '2016-01-01' in text


def test_report_needs_hr_and_a_known_kind(world):
    a = apis(world)
    assert a['sita'].get('/people/record-reports/education').status_code == 403
    assert a['peer'].get('/people/record-reports/references').status_code == 403
    assert a['hr'].get('/people/record-reports/nonsense').status_code == 404


def test_reports_are_scoped_to_the_active_company(world):
    a = apis(world)
    w = world
    a['hr'].put(f'/people/{w.sita_id}/profile/references', REFS)
    # A reference on an employee of another company, filed by that company's HR.
    other_emp = make_employee(w.other, code='O001', name='Other Person')
    other_hr = apis_of(make_user(w.other, roles=['hr'], email='hr2@other.people'))
    assert other_hr.put(f'/people/{other_emp.id}/profile/references',
                        {'items': [{'name': 'Foreign Referee'}]}).status_code == 200
    mine = a['hr'].get('/people/record-reports/references').json()
    assert [x['reference'] for x in mine['items']] == ['Hari KC']
    theirs = other_hr.get('/people/record-reports/references').json()
    assert [x['reference'] for x in theirs['items']] == ['Foreign Referee']


def apis_of(user):
    from .conftest import Api
    return Api(user)
