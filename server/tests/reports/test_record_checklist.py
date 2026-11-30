"""RP-11: the record checklist (RigoHR's Employee Personal Records), the document checklist (Additional Documents) and
reminders from both."""
from datetime import timedelta

import pytest
from django.test import Client

from empora.core import auth
from empora.core.clock import npt_today
from empora.core.errors import ForbiddenError
from empora.documents import services as documents
from empora.relations import services as relations
from empora.reports.people import people_report, remind
from tests.reports.test_reports import p  # noqa: F401 - the fixture
from tests.support.sql import execute, one, rows


def by_code(table):
    return {r['emp_code']: r for r in table.rows}


def test_a_column_per_check_and_missing_citizenship(p):
    execute("UPDATE employee SET citizenship_no_enc = '\\x01'::bytea WHERE id = %s", [p['sita']])
    t = people_report(p['hr'], 'record-completeness', {})
    headers = [c.header for c in t.columns]
    assert headers[:3] == ['Emp code', 'Employee', 'Department'] and headers[-2:] == ['Complete (%)', 'Missing']
    assert {'Citizenship', 'Father', 'Mother', 'Permanent address', 'Education', 'Passport'} <= set(headers)
    sita = by_code(t)['E001']
    assert (sita['c_citizenship'], sita['c_education'], sita['c_father']) == ('Yes', 'Yes', 'Missing')
    assert t.extra['checks'][0] == {'key': 'c_dob', 'id': 'dob', 'label': 'Date of birth', 'counted': True}
    # Missing = Citizenship: exactly the people with no citizenship number on file.
    without = people_report(p['hr'], 'record-completeness', {'missing': 'citizenship'})
    expected = {r['emp_code'] for r in rows("""SELECT emp_code FROM employee WHERE company_id = %s AND status = 'active'
                                               AND citizenship_no_enc IS NULL""", [p['company_id']])}
    assert {r['emp_code'] for r in without.rows} == expected and 'E001' not in expected


def test_the_report_and_know_your_employee_give_the_same_percent(p):
    report = by_code(people_report(p['hr'], 'record-completeness', {}))
    kye = {x['empCode']: x for x in relations.completeness(p['company_id'])}
    for code in ('E001', 'E002'):
        assert report[code]['complete'] == kye[code]['percent']
    # Know Your Employee names the profile sections with something missing: Sita has no father on file.
    assert 'family' in kye['E001']['missing'] and 'education' not in kye['E001']['missing']


def test_joined_in_the_last_30_days(p):
    today = npt_today()
    execute('UPDATE employee SET join_date = %s WHERE id = %s', [today - timedelta(days=10), p['sita']])
    execute('UPDATE employee SET join_date = %s WHERE id = %s', [today - timedelta(days=45), p['ram']])
    t = people_report(p['hr'], 'record-completeness', {'joinedWithinDays': '30'})
    joined = {r['emp_code'] for r in t.rows}
    assert 'E001' in joined and 'E002' not in joined
    assert all(today - timedelta(days=30) < one('SELECT join_date FROM employee WHERE emp_code = %s AND company_id = %s',
                                                 [c, p['company_id']])['join_date'] <= today for c in joined)


def test_reminders_notify_in_the_app_once_in_20_hours_and_are_audited(p, login_as):
    three = [p['sita'], p['ram']]
    third = one("INSERT INTO employee (company_id, emp_code, name_en, join_date) VALUES (%s, 'E020', 'Mina', '2025-01-01') RETURNING id",
                [p['company_id']])['id']
    login_as(['employee'], third)
    three.append(third)
    before = one('SELECT count(*)::int AS n FROM notification_outbox')['n']
    r = remind(p['hr'], {'employeeIds': [str(x) for x in three], 'kind': 'records'})
    assert (r['reminded'], r['skipped']) == (3, 0)
    sent = rows("SELECT channel, template, payload FROM notification_outbox WHERE template = 'reports.records.reminder'")
    assert len(sent) == 3 and {s['channel'] for s in sent} == {'in_app'}
    assert one('SELECT count(*)::int AS n FROM notification_outbox')['n'] == before + 3     # no mail, SMS or push queued
    assert sent[0]['payload']['link'] == '/me/profile'
    assert len(rows("SELECT 1 FROM audit_log WHERE action = 'remind' AND table_name = 'employee_record'")) == 3
    # Again within 20 hours: all three skipped, and the answer says why.
    again = remind(p['hr'], {'employeeIds': [str(x) for x in three], 'kind': 'records'})
    assert (again['reminded'], again['skipped'], again['recent']) == (0, 3, 3)
    assert len(rows("SELECT 1 FROM notification_outbox WHERE template = 'reports.records.reminder'")) == 3
    # After 20 hours they can be reminded again.
    execute("UPDATE notification_outbox SET created_at = now() - interval '21 hours' WHERE template = 'reports.records.reminder'")
    assert remind(p['hr'], {'employeeIds': [str(p['sita'])], 'kind': 'records'})['reminded'] == 1
    # Asking only about what someone has: nothing to remind.
    done = remind(p['hr'], {'employeeIds': [str(p['ram'])], 'kind': 'records', 'items': ['dob']})
    assert (done['reminded'], done['complete']) == (0, 1)
    with pytest.raises(ForbiddenError):
        remind(p['ram_user'], {'employeeIds': [str(p['sita'])], 'kind': 'records'})


def test_the_remind_route(p, login_as):
    c = Client()
    c.cookies[auth.SESSION_COOKIE] = login_as(['hr']).token
    r = c.post('/api/v1/reports/people/remind', {'employeeIds': [str(p['sita'])], 'kind': 'documents'},
               content_type='application/json')
    assert r.status_code == 200 and set(r.json()) >= {'reminded', 'skipped'}


def _document(p, employee, category, status='pending', expiry=None, current=True):
    f = one("""INSERT INTO stored_file (company_id, purpose, filename, mime, bytes, sha256)
               VALUES (%s, 'employee_document', 'a.pdf', 'application/pdf', 1, 'x') RETURNING id""", [p['company_id']])['id']
    execute("""INSERT INTO employee_document (company_id, employee_id, category_id, title, file_id, status, expiry_date, is_current)
               VALUES (%s, %s, %s, 'Doc', %s, %s, %s, %s)""", [p['company_id'], employee, category, f, status, expiry, current])


def test_the_document_checklist(p):
    documents.list_categories(p['hr'])          # the default categories
    # A company set up before self-onboarding: none of its categories is required (0077 changes none).
    execute("UPDATE document_category SET required = false WHERE company_id = %s", [p['company_id']])
    cats = {c['code']: c for c in documents.list_categories(p['hr'])}
    assert documents.update_category(p['hr'], str(cats['passport']['id']), {'required': True}) == {'ok': True}
    assert next(c for c in documents.list_categories(p['hr']) if c['code'] == 'passport')['required'] is True
    today = npt_today()
    _document(p, p['sita'], cats['passport']['id'], status='verified', expiry=today + timedelta(days=300))
    _document(p, p['ram'], cats['passport']['id'], status='verified', expiry=today - timedelta(days=1))
    _document(p, p['sita'], cats['citizenship']['id'], status='pending')
    _document(p, p['ram'], cats['citizenship']['id'], status='rejected')
    t = people_report(p['hr'], 'document-checklist', {})
    # A required category is a column, and comes first.
    assert [c.header for c in t.columns][3] == 'Passport (required)'
    key = {c.header: c.key for c in t.columns}
    sita, ram = by_code(t)['E001'], by_code(t)['E002']
    assert (sita[key['Passport (required)']], ram[key['Passport (required)']]) == ('Verified', 'Expired')
    assert (sita[key['Citizenship certificate']], ram[key['Citizenship certificate']]) == ('Waiting for HR', 'Missing')
    assert sita[key['PAN card']] == 'Missing'
    # Missing: the people with a required document missing or expired.
    gaps = people_report(p['hr'], 'document-checklist', {'missing': 'true'})
    assert 'E002' in by_code(gaps) and 'E001' not in by_code(gaps)
    one_cat = people_report(p['hr'], 'document-checklist', {'categoryId': str(cats['pan_card']['id'])})
    assert [c.header for c in one_cat.columns] == ['Emp code', 'Employee', 'Department', 'PAN card', 'Missing']
    # Reminders about documents: the required ones missing or expired.
    r = remind(p['hr'], {'employeeIds': [str(p['sita']), str(p['ram'])], 'kind': 'documents'})
    assert (r['reminded'], r['complete']) == (1, 1)
    body = one("SELECT body, payload FROM notification_outbox WHERE template = 'reports.documents.reminder'")
    assert 'Passport' in body['body'] and body['payload']['link'] == '/me/profile/documents'
