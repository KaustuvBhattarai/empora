"""Education & Training records as Rigo keeps them (docs/rigo-parity CH-11): education with faculty, country, passed
month, % or GPA, subjects and a file; experience with place and country; skills with a level and languages with
fluency; references, seminars, publications, extra activities and awards; a past training with a bond."""
from empora.db.models import Employee, StoredFile
from empora.workflow import services as wf
from tests.support.sql import one

from .conftest import PDF, upload
from .test_api_people import apis


def test_each_of_rigos_forms_has_its_fields_and_files_stay_with_the_record(world):
    a = apis(world)
    w = world
    cert = upload(w.hr, 'profile_record', PDF, 'bbs.pdf')
    edu = {'items': [{'level': 'bachelor', 'degree': 'BBS', 'institution': 'Shanker Dev Campus', 'board': 'Tribhuvan University',
                      'faculty': 'Management', 'country': 'Nepal', 'endYear': 2015, 'passedMonth': 6, 'gradeType': 'percent',
                      'result': '72', 'majorSubjects': 'Accounting, Finance', 'fileId': cert}]}
    assert a['hr'].put(f'/people/{w.sita_id}/profile/education', edu).status_code == 200
    exp = {'items': [{'organisation': 'Chaudhary Group', 'designation': 'Officer', 'place': 'Kathmandu', 'country': 'Nepal',
                      'fromDate': '2016-01-01', 'toDate': '2018-12-31'}]}
    assert a['hr'].put(f'/people/{w.sita_id}/profile/experience', exp).status_code == 200
    # Skills and languages: structured, and a plain name (as earlier requests sent it) still works.
    skills = {'skills': [{'name': 'Communication', 'level': 'advanced'}, 'Excel'],
              'languages': [{'language': 'Nepali', 'speaking': 'fluent', 'writing': 'excellent', 'motherTongue': True},
                            {'language': 'English', 'speaking': 'good', 'writing': 'very_good'}]}
    assert a['hr'].put(f'/people/{w.sita_id}/profile/skills', skills).status_code == 200
    award_file = upload(w.hr, 'profile_record', PDF, 'award.pdf')
    sections = {
        'references': {'items': [{'name': 'Hari KC', 'organisation': 'NIC Asia', 'jobTitle': 'Manager',
                                  'email': 'hari@example.com', 'phone': '9800000000'}]},
        'seminars': {'items': [{'organiser': 'FNCCI', 'country': 'Nepal', 'place': 'Kathmandu', 'duration': 2,
                                'durationUnit': 'day', 'fromDate': '2024-03-01', 'toDate': '2024-03-02', 'note': 'Exports'}]},
        'publications': {'items': [{'type': 'research_paper', 'name': 'Wheat yields', 'publisher': 'NARC',
                                    'country': 'Nepal', 'year': 2023}]},
        'activities': {'items': [{'name': 'Football', 'level': 'advanced', 'note': 'Club captain'}]},
        'awards': {'items': [{'name': 'Best employee', 'givenBy': 'HKU', 'month': 6, 'year': 2024, 'cashPrize': 25000,
                              'note': 'Plant', 'fileId': award_file}]},
    }
    for section, value in sections.items():
        r = a['hr'].put(f'/people/{w.sita_id}/profile/{section}', value)
        assert r.status_code == 200, (section, r.json())
    p = a['sita'].get(f'/people/{w.sita_id}/profile').json()['profile']
    e = p['education']['items'][0]
    assert (e['faculty'], e['country'], e['passedMonth'], e['gradeType'], e['result'], e['majorSubjects'], e['fileId']) == (
        'Management', 'Nepal', 6, 'percent', '72', 'Accounting, Finance', cert)
    assert (p['experience']['items'][0]['place'], p['experience']['items'][0]['country']) == ('Kathmandu', 'Nepal')
    assert p['skills']['skills'] == [{'name': 'Communication', 'level': 'advanced', 'fileId': None},
                                     {'name': 'Excel', 'fileId': None}]
    assert p['skills']['languages'][0] == {'language': 'Nepali', 'speaking': 'fluent', 'writing': 'excellent',
                                           'motherTongue': True}
    assert list(Employee.objects.filter(pk=w.sita_id).values_list('skills', 'languages').get()) == [
        ['Communication', 'Excel'], ['Nepali', 'English']]
    for section, value in sections.items():
        got = p[section]['items']
        assert len(got) == 1 and all(got[0].get(k) == v for k, v in value['items'][0].items()), (section, got)
    # Saving the same again changes nothing; the files are the person's records'.
    assert a['hr'].put(f'/people/{w.sita_id}/profile/awards', sections['awards']).json()['changes'] == []
    assert StoredFile.objects.get(pk=cert).attached_to == f'employee_record:{w.sita_id}'
    assert a['sita'].get(f'/people/{w.sita_id}/record-files/{award_file}').status_code == 200
    assert a['hr'].get(f'/people/{w.sita_id}/record-files/{cert}').status_code == 200
    assert a['peer'].get(f'/people/{w.sita_id}/record-files/{cert}').status_code == 403
    assert a['foreign_hr'].get(f'/people/{w.sita_id}/record-files/{cert}').status_code == 404
    # A file attached to someone else's records cannot be borrowed.
    stolen = {'items': [{**sections['awards']['items'][0]}]}
    assert a['hr'].put(f'/people/{w.ram_id}/profile/awards', stolen).status_code == 400


def test_an_employee_asks_for_an_award_with_its_certificate_and_hr_approves(world):
    a = apis(world)
    w = world
    f = upload(w.sita, 'profile_record', PDF, 'award.pdf')
    r = a['sita'].post('/people/me/change-requests', {
        'section': 'awards', 'value': {'items': [{'name': 'Safety champion', 'givenBy': 'Plant', 'year': 2025, 'fileId': f}]}})
    assert r.status_code == 201, r.json()
    # HR can open the file while the request waits.
    assert a['hr'].get(f'/people/{w.sita_id}/record-files/{f}').status_code == 200
    item = next(i for i in wf.inbox_for(w.hr) if i['objectId'] == r.json()['request']['id'])
    assert wf.decide(w.hr, item['instanceId'], 'approve') == 'approved'
    awards = a['sita'].get(f'/people/{w.sita_id}/profile').json()['profile']['awards']['items']
    assert [(x['name'], x['fileId']) for x in awards] == [('Safety champion', f)]


def test_a_past_training_with_a_bond_shows_when_the_bond_ends(world):
    a = apis(world)
    w = world
    body = {'employeeId': w.sita_id, 'name': 'Food safety (HACCP)', 'provider': 'Nepal Bureau of Standards',
            'country': 'Nepal', 'startDate': '2025-01-10', 'days': 5, 'fundedBy': 'company', 'cost': '15000',
            'bondMonths': 12}
    assert a['sita'].post('/learning/enrollments/record', body).status_code == 403
    r = a['hr'].post('/learning/enrollments/record', body)
    assert r.status_code == 201, r.json()
    assert a['hr'].post('/learning/enrollments/record', body).status_code == 409
    rows = a['hr'].get('/learning/enrollments', scope='all', employeeId=w.sita_id).json()['enrollments']
    t = rows[0]
    assert (t['title'], t['provider'], t['status'], t['source'], t['started_on'], t['days'], t['funded_by'], t['country'],
            t['bond_months'], t['ends_on'], t['bond_ends']) == (
        'Food safety (HACCP)', 'Nepal Bureau of Standards', 'completed', 'record', '2025-01-10', 5, 'company', 'Nepal', 12,
        '2025-01-14', '2026-01-14')
    # The person sees their own list; a colleague does not.
    assert a['sita'].get('/learning/enrollments', scope='all', employeeId=w.sita_id).status_code == 200
    assert a['peer'].get('/learning/enrollments', scope='all', employeeId=w.sita_id).status_code == 403
    assert one("SELECT active FROM lrn_course WHERE title = 'Food safety (HACCP)'")['active'] is False
