"""
B10: importing the corrected BS 2083 list (as a draft calendar, then published, or straight into a published one),
the differences shown to a company that imported the earlier list, and applying them (audited, recomputed where
attendance is not locked; locked days stay as they are). Days limited to some districts or to employees with
disabilities apply by that scope, never to everyone.
"""
from __future__ import annotations

import json

import pytest
from django.test import Client

from empora.attendance.repo import latest_days
from empora.attendance.service import recompute_day
from empora.db.models import AuditLog, Branch, Employee, Holiday, HolidayApplicability, HolidayCalendar, RecomputeQueue
from tests.support.sql import execute
from tests.web.factories import bearer

# The five national days the list shipped before B10 had as optional (audit 07 section 5 rows 3, 25, 27, 32, 37).
EARLIER_OPTIONAL = [('2026-05-28', 'Bakar Eid'), ('2026-12-24', 'Udhauli Parva'), ('2026-12-30', 'Tamu Lhosar'),
                    ('2027-02-07', 'Sonam Lhosar'), ('2027-03-09', 'Gyalpo Lhosar')]
FIVE = {'bakar_eid', 'udhauli', 'tamu_lhosar', 'sonam_lhosar', 'gyalpo_lhosar'}
VALLEY = [{'dimension': 'district', 'value': d} for d in ('Bhaktapur', 'Kathmandu', 'Lalitpur')]


@pytest.fixture
def api(demo, login_as):
    def make(roles, employee_id=None):
        login = login_as(roles, employee_id)
        c, h = Client(), bearer(login.token)

        def call(method, path, body=None, **query):
            url = f'/api/v1/shifts{path}'
            if method == 'get':
                return c.get(url, query, **h)
            return getattr(c, method)(url, json.dumps(body if body is not None else {}), content_type='application/json', **h)
        return call
    return make


def _earlier_list(company_id):
    for d, name in EARLIER_OPTIONAL:
        Holiday.objects.create(company_id=company_id, local_date=d, name_en=name, optional=True)
    # From a commercial calendar: the notice gives Guru Nanak Jayanti "on the day", without a date.
    Holiday.objects.create(company_id=company_id, local_date='2026-11-24', name_en='Guru Nanak Jayanti', optional=True)
    # Imported as optional for everyone, although the notice gives it to the Kathmandu valley only.
    Holiday.objects.create(company_id=company_id, local_date='2026-09-25', name_en='Indra Jatra', optional=True)


def test_import_makes_a_draft_that_applies_once_published(api, demo):
    hr = api(['hr'])
    r = hr('post', '/holidays/import-default', {'bsYear': 2083})
    assert r.status_code == 200 and r.json() == {'inserted': 48, 'total': 48, 'calendarStatus': 'draft'}
    assert hr('post', '/holidays/import-default', {'bsYear': 2083}).json() == {'inserted': 0, 'total': 48, 'calendarStatus': 'draft'}
    rows = {h['name_en']: h for h in hr('get', '/holidays').json()['holidays']}
    kartik_30 = rows['Day after Chhath']
    assert (kartik_30['local_date'], kartik_30['bs_date'], kartik_30['optional'], kartik_30['calendar_status']) == (
        '2026-11-16', '2083-07-30', False, 'draft')
    assert (kartik_30['source'], kartik_30['kind'], kartik_30['status'], kartik_30['catalog_key']) == (
        'moha_notice', 'extra_notice', 'confirmed', 'day_after_chhath')
    assert kartik_30['source_ref'].startswith('MoHA notice 2083/07/27') and kartik_30['source_date'] == '2026-11-13'
    assert rows['Buddha Jayanti and Labour Day']['observances'] == ['buddha_jayanti', 'may_day']
    assert rows["Martyrs' Day"]['local_date'] == '2027-01-30' and not rows["Martyrs' Day"]['optional']
    for _d, name in EARLIER_OPTIONAL:
        assert rows[name]['optional'] is False, name
    assert rows['Jitiya']['optional'] and rows['Jitiya']['gender_scope'] == 'female'
    # Days limited to some districts or to employees with disabilities carry that scope and are not optional.
    assert (rows['Indra Jatra']['optional'], rows['Indra Jatra']['applicability']) == (False, VALLEY)
    disability = rows['International Day of Persons with Disabilities']
    assert (disability['optional'], disability['applicability']) == (False, [{'dimension': 'disability', 'value': 'true'}])
    assert 'Eid ul-Fitr' not in rows and 'Guru Nanak Jayanti' not in rows      # wait for a MoHA notice
    # A draft applies to nobody: employees do not see it, attendance does not count it.
    assert api(['employee'], demo['sita'])('get', '/holidays').json()['holidays'] == []
    assert not RecomputeQueue.objects.filter(local_date='2026-11-16').exists()
    assert recompute_day(demo['sita'], '2026-11-16').day.status != 'Holiday'
    # Published, today's new holiday reaches today's attendance.
    pub = hr('post', '/holiday-calendars/2083/publish', {'note': 'Checked against the Rajpatra'})
    # 48 holidays on 44 days (four days have two), for both employees.
    assert pub.status_code == 200 and pub.json() == {'ok': True, 'bsYear': 2083, 'holidays': 48, 'recomputeQueued': 88}
    assert RecomputeQueue.objects.filter(employee_id=demo['sita'], local_date='2026-11-16').exists()
    assert recompute_day(demo['sita'], '2026-11-16').day.status == 'Holiday'
    assert hr('post', '/holiday-calendars/2083/publish').status_code == 409


def test_importing_into_a_published_year_applies_at_once(api, demo):
    _earlier_list(demo['company_id'])           # the company already has 2083 holidays (the calendar migration publishes them)
    cal = HolidayCalendar.objects.create(company_id=demo['company_id'], bs_year=2083, status='published',
                                         published_at='2026-04-01T00:00:00Z')
    Holiday.objects.filter(company_id=demo['company_id']).update(calendar=cal)
    r = api(['hr'])('post', '/holidays/import-default', {'bsYear': 2083})
    assert r.json() == {'inserted': 42, 'total': 48, 'calendarStatus': 'published'}
    assert recompute_day(demo['sita'], '2026-11-16').day.status == 'Holiday'


def test_district_and_disability_days_apply_by_their_scope(api, demo):
    hr = api(['hr'])
    hr('post', '/holidays/import-default', {'bsYear': 2083})
    hr('post', '/holiday-calendars/2083/publish')
    # Indra Jatra (Kathmandu valley): nobody while the branch district is not recorded, then the branch's employees.
    assert recompute_day(demo['ram'], '2026-09-25').day.status != 'Holiday'
    Branch.objects.filter(pk=demo['branch_id']).update(district='  lalitpur ')
    assert recompute_day(demo['ram'], '2026-09-25').day.status == 'Holiday'
    Branch.objects.filter(pk=demo['branch_id']).update(district='Morang')
    assert recompute_day(demo['ram'], '2026-09-25').day.status != 'Holiday'
    # The disability day is for employees with a disability only.
    assert recompute_day(demo['sita'], '2026-12-03').day.status != 'Holiday'
    Employee.objects.filter(pk=demo['sita']).update(disability=True)
    assert recompute_day(demo['sita'], '2026-12-03').day.status == 'Holiday'
    assert recompute_day(demo['ram'], '2026-12-03').day.status != 'Holiday'


def test_defaults_show_what_is_missing_waiting_and_different(api, demo):
    _earlier_list(demo['company_id'])
    hr = api(['hr'])
    d = hr('get', '/holidays/defaults', bsYear=2083).json()
    assert (d['available'], d['years'], d['total'], d['missing']) == (True, [2083], 48, 42)
    assert [a['key'] for a in d['awaitingNotice']] == ['guru_nanak_jayanti', 'eid_ul_fitr', 'siruwa_pawani', 'bhoto_jatra']
    assert {c['key'] for c in d['corrections']} == FIVE | {'indra_jatra'}
    bakar = next(c for c in d['corrections'] if c['key'] == 'bakar_eid')
    assert bakar['changes'] == [{'field': 'optional', 'from': True, 'to': False}]
    assert bakar['sourceRef'].startswith('MoHA notice 2083/02/08') and bakar['localDate'] == '2026-05-28'
    indra = next(c for c in d['corrections'] if c['key'] == 'indra_jatra')
    assert indra['changes'] == [{'field': 'optional', 'from': True, 'to': False},
                                {'field': 'applicability', 'from': [], 'to': VALLEY}]
    assert hr('get', '/holidays/defaults', bsYear=2084).json() == {
        'bsYear': 2084, 'years': [2083], 'available': False, 'total': 0, 'missing': 0, 'awaitingNotice': [], 'corrections': []}
    # Importing adds the missing days and never touches the existing ones.
    assert hr('post', '/holidays/import-default', {'bsYear': 2083}).json()['inserted'] == 42
    assert Holiday.objects.filter(company_id=demo['company_id'], name_en='Bakar Eid', optional=True).count() == 1
    assert Holiday.objects.filter(company_id=demo['company_id'], local_date='2026-11-24').exists()


def test_applying_corrections_is_audited_and_reaches_people_who_left_since(api, demo):
    _earlier_list(demo['company_id'])
    Employee.objects.filter(pk=demo['ram']).update(status='exited', exit_date='2026-12-31')
    hr = api(['hr'])
    r = hr('post', '/holidays/defaults/apply', {'bsYear': 2083, 'keys': ['bakar_eid', 'udhauli', 'indra_jatra']})
    assert r.status_code == 200 and r.json() == {'applied': 3, 'recomputeQueued': 6}
    udhauli = Holiday.objects.get(company_id=demo['company_id'], name_en='Udhauli Parva')
    assert not udhauli.optional and (udhauli.source, udhauli.catalog_key, udhauli.kind) == ('rajpatra', 'udhauli', 'national_festival')
    assert Holiday.objects.get(company_id=demo['company_id'], name_en='Tamu Lhosar').optional        # not chosen
    indra = Holiday.objects.get(company_id=demo['company_id'], name_en='Indra Jatra')
    assert sorted(HolidayApplicability.objects.filter(holiday=indra).values_list('value', flat=True)) == [
        'Bhaktapur', 'Kathmandu', 'Lalitpur']
    hid = str(Holiday.objects.get(company_id=demo['company_id'], name_en='Bakar Eid').id)
    log = AuditLog.objects.get(table_name='holiday', action='update', row_id=hid)
    assert log.before == {'optional': True, 'local_date': '2026-05-28', 'name_en': 'Bakar Eid'}
    assert log.after['optional'] is False and log.after['sourceRef'].startswith('MoHA notice 2083/02/08')
    assert RecomputeQueue.objects.filter(employee_id=demo['ram'], local_date='2026-12-24').exists()
    again = hr('post', '/holidays/defaults/apply', {'bsYear': 2083, 'keys': ['bakar_eid']})
    assert again.status_code == 400 and again.json() == {'error': 'nothing to correct for: bakar_eid'}
    assert hr('post', '/holidays/defaults/apply', {'bsYear': 2083, 'keys': ['Bad Key']}).status_code == 400
    assert api(['employee'], demo['sita'])('post', '/holidays/defaults/apply',
                                           {'bsYear': 2083, 'keys': ['tamu_lhosar']}).status_code == 403


def test_a_correction_never_rewrites_a_locked_day(api, demo):
    _earlier_list(demo['company_id'])
    before = recompute_day(demo['sita'], '2026-05-28')
    assert before.changed and before.day.status != 'Holiday'
    execute("UPDATE attendance_day SET locked_at = now() WHERE employee_id = %s AND local_date = '2026-05-28'", [demo['sita']])
    api(['hr'])('post', '/holidays/defaults/apply', {'bsYear': 2083, 'keys': ['bakar_eid']})
    after = recompute_day(demo['sita'], '2026-05-28')
    assert (after.locked, after.changed, after.day.status) == (True, False, 'Holiday')   # what it would be now ...
    stored = latest_days().get(employee_id=demo['sita'], local_date='2026-05-28')
    assert (stored.status, stored.version) == (before.day.status, before.version)        # ... but the stored day stays
