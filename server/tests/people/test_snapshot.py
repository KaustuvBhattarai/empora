"""The employee CV snapshot (docs/rigo-parity CH-20): HR picks Rigo's sections and gets a one-person CV; ID numbers stay
masked; every print is in the record's audit."""
from django.db import transaction

from empora.db.models import AuditLog
from empora.people.profile import apply_section
from empora.people.snapshot import DEFAULT_SECTIONS, chosen_sections

from .test_api_people import apis


def test_the_sections_come_in_rigos_order_and_default_to_the_first_four():
    assert chosen_sections('awards,personal,nonsense') == ['personal', 'awards']
    assert chosen_sections('') == list(DEFAULT_SECTIONS) == ['personal', 'job', 'contact', 'education']
    assert chosen_sections(None) == list(DEFAULT_SECTIONS)


def test_hr_prints_a_cv_with_the_chosen_sections_and_masked_ids(world):
    a = apis(world)
    w = world
    with transaction.atomic():
        apply_section(company_id=str(w.company.id), employee_id=w.sita_id, section='ids',
                      value={'pan': '123456789', 'citizenshipNo': '27-01-75-01234'}, actor_id=None, source='hr_edit')
    assert a['hr'].put(f'/people/{w.sita_id}/profile/education', {'items': [
        {'level': 'bachelor', 'degree': 'BBS', 'institution': 'Shanker Dev Campus', 'endYear': 2015}]}).status_code == 200
    assert a['hr'].put(f'/people/{w.sita_id}/profile/awards', {'items': [
        {'name': 'Best employee', 'givenBy': 'HKU', 'year': 2024}]}).status_code == 200

    r = a['hr'].get(f'/employees/{w.sita_id}/snapshot', sections='personal,education,awards')
    assert r.status_code == 200 and r['Content-Type'].startswith('text/html')
    assert r['Cache-Control'] == 'private, no-store'
    html = r.content.decode()
    for words in ('Personal info', 'Education &amp; qualification', 'Shanker Dev Campus', 'Award and recognition', 'Best employee'):
        assert words in html, words
    assert 'Job information' not in html and 'Pay changes' not in html
    # Masked, never in full.
    assert '123456789' not in html and '27-01-75-01234' not in html
    assert '6789' in html

    # No choice: Rigo's first four.
    html = a['hr'].get(f'/employees/{w.sita_id}/snapshot').content.decode()
    assert all(t in html for t in ('Personal info', 'Job information', 'Contact information', 'Education &amp; qualification'))
    assert 'Award and recognition' not in html

    # Every print is audited against the person, with the sections, and shows in the record's audit.
    prints = list(AuditLog.objects.filter(row_id=w.sita_id, action='print', table_name='employee').values_list('after', flat=True))
    assert len(prints) == 2 and prints[0]['sections'] in (['personal', 'education', 'awards'], list(DEFAULT_SECTIONS))
    events = a['hr'].get(f'/employees/{w.sita_id}/audit').json()['events']
    assert sum(1 for e in events if e['action'] == 'print') == 2


def test_only_hr_prints_and_only_its_own_people(world):
    a = apis(world)
    w = world
    assert a['sita'].get(f'/employees/{w.sita_id}/snapshot').status_code == 403
    assert a['ram'].get(f'/employees/{w.sita_id}/snapshot').status_code == 403
    assert a['foreign_hr'].get(f'/employees/{w.sita_id}/snapshot').status_code == 404
    assert not AuditLog.objects.filter(row_id=w.sita_id, action='print').exists()
