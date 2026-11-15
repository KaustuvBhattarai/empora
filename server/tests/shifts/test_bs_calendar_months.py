"""
BS month lengths with their provenance, projected-month overrides and calendar corrections (audit 07 section 6 item 5,
B11; hajiri/core/bs_months.py, bs_corrections.py; docs/calendar-holidays.md section 5).

The corrections below are test data (a made-up gazette reference), not a claim about the real 2083 Chaitra.
"""
from __future__ import annotations

import importlib
import json
from datetime import date
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import DatabaseError, connection, transaction
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from engines.bs_calendar import BsDate, BsRangeError, bs_to_ad, days_in_bs_month, shipped_month_days, use_month_days
from hajiri.core import bs_months
from hajiri.core.errors import ForbiddenError, HttpError
from hajiri.db.models import (
    AttendanceDay, AuditLog, BsCalendar, BsCalendarCorrection, BsCalendarMonth, NotificationOutbox, PayrollPeriod,
    RecomputeQueue, WorkflowInstance,
)
from hajiri.shifts.holiday_catalog import catalog_for, dated
from hajiri.workflow.service import decide
from tests.payroll.helpers import get as pay_get, master_data, post as pay_post
from tests.web.factories import bearer, make_platform_admin

migration = importlib.import_module('hajiri.db.migrations.0034_bs_calendar_month')
CHAITRA_2083 = '2027-03-15'
FAKE_SOURCE = 'Test gazette (made up for this test)'


@pytest.fixture(autouse=True)
def shipped_engine():
    """Every test starts and ends with the shipped month lengths in this process."""
    use_month_days(shipped_month_days())
    bs_months._sync.update(version=None, checked=0.0)
    yield
    use_month_days(shipped_month_days())
    bs_months._sync.update(version=None, checked=0.0)


def call(token, method, path, body=None, **query):
    c, h = Client(), bearer(token)
    if method == 'get':
        return c.get(path, query, **h)
    return getattr(c, method)(path, json.dumps(body if body is not None else {}), content_type='application/json', **h)


# ---------------------------------------------------------------- the table and its provenance

def test_the_migration_ships_the_engine_lengths_with_the_audited_provenance(db):
    rows = migration.month_rows()
    assert len(rows) == 91 * 12
    assert {(r['bs_year'], r['bs_month']): r['days'] for r in rows} == {
        (y, m): d for y, months in shipped_month_days().items() for m, d in enumerate(months, start=1)}
    assert rows == bs_months.shipped_rows()        # the frozen copy and the code agree for this release
    bs_months.ensure_rows()
    migration.seed(apps, SimpleNamespace(connection=connection))           # idempotent: the table is not empty
    assert BsCalendarMonth.objects.count() == 91 * 12
    starts = {(r['bs_year'], r['bs_month']): r['start_ad'] for r in rows}
    assert starts[(2082, 1)] == date(2025, 4, 14) and starts[(2083, 12)] == date(2027, 3, 15)
    assert starts[(2080, 1)] == date(2023, 4, 14) and starts[(2084, 1)] == date(2027, 4, 14)


def test_each_month_says_whether_it_is_official_secondary_or_projected(db):
    falgun = bs_months.month_status(2083, 11)
    assert falgun['status'] == 'official' and not falgun['projected'] and falgun['verifiedAt'].startswith('2026-11-15')
    assert 'Vol 75 No 67' in falgun['sourceRef'] and falgun['sourceUrl'].startswith('https://www.moha.gov.np/')
    chaitra_82 = bs_months.month_status(2082, 12)
    assert 'Vol 74 No 59' in chaitra_82['sourceRef'] and 'Vol 75 No 67' in chaitra_82['sourceRef']
    chaitra = bs_months.month_status(2083, 12)
    assert chaitra['projected'] and chaitra['startAd'] == CHAITRA_2083 and chaitra['days'] == 30
    assert '2084 notice' in chaitra['note'] and chaitra['verifiedAt'] is None
    baisakh = bs_months.month_status(2084, 1)
    assert baisakh['projected'] and baisakh['startAd'] == '2027-04-14' and 'audit 07 section 4.2' in baisakh['note']
    assert bs_months.month_status(2062, 1)['status'] == 'secondary' and 'py-nepali' in bs_months.month_status(2062, 1)['note']
    assert bs_months.month_status(2079, 5)['status'] == 'secondary'
    with pytest.raises(BsRangeError):
        bs_months.month_status(2091, 1)


def test_the_month_table_is_append_only(db):
    bs_months.ensure_rows()
    row = BsCalendarMonth.objects.filter(bs_year=2083, bs_month=12).order_by('-id').first()
    for sql in ('UPDATE bs_calendar_month SET days = 31 WHERE id = %s', 'DELETE FROM bs_calendar_month WHERE id = %s'):
        with pytest.raises(DatabaseError, match='append-only'), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(sql, [row.id])
    assert BsCalendarMonth.objects.get(pk=row.id).days == 30


def test_days_not_fixed_by_official_months(db):
    # Chaitra 2083 starts on a date the official months fix; its first 29 days cannot move, its 30th can.
    assert bs_months.unfixed_days(['2026-11-16', '2027-03-21', '2027-04-12']) == []
    assert [d['ad'] for d in bs_months.unfixed_days(['2027-04-13', '2027-04-14', '2027-05-01'])] == [
        '2027-04-13', '2027-04-14', '2027-05-01']


def test_the_api_serves_the_table_and_a_years_provenance(demo, login_as):
    tok = login_as(['employee']).token
    r = call(tok, 'get', '/api/v1/shifts/bs-calendar')
    assert r.status_code == 200
    body = r.json()
    assert body['months']['2083'] == list(shipped_month_days()[2083]) and len(body['months']) == 91
    assert body['status']['2083'][10] == 'official' and body['status']['2083'][11] == 'projected'
    assert body['status']['2084'] == ['projected'] * 12 and body['canCorrect'] is False
    months = call(tok, 'get', '/api/v1/shifts/bs-calendar/months', year=2083).json()['months']
    assert [m['status'] for m in months] == ['official'] * 11 + ['projected']
    assert call(tok, 'get', '/api/v1/shifts/bs-calendar/months', year=1999).status_code == 404
    assert call(tok, 'get', '/api/v1/shifts/bs-calendar/corrections').status_code == 403


# ---------------------------------------------------------------- projected months need an audited override

def _overrides(action):
    return [a.after for a in AuditLog.objects.filter(table_name='bs_calendar_month', action='override_projected').order_by('id')
            if a.after.get('action') == action]


def test_payroll_periods_and_runs_in_a_projected_month_need_an_audited_reason(demo, login_as):
    hr = login_as(['hr']).token
    master_data(demo)
    std = pay_get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    pay_post(hr, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': std, 'from': '2026-01-01',
                                  'baseAmounts': {'BASIC': '40000.00'}})
    falgun = pay_post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 11})
    assert falgun.status in (200, 201) and falgun.body['period']['calendar']['status'] == 'official'

    refused = pay_post(hr, '/periods', {'bsYear': 2084, 'bsMonth': 1})
    assert refused.status == 409 and refused.body['details']['code'] == 'projected_calendar_month'
    assert 'projected month' in refused.body['error'] and not PayrollPeriod.objects.filter(bs_year=2084).exists()
    assert pay_post(hr, '/periods', {'bsYear': 2084, 'bsMonth': 1, 'projectedOverride': {'reason': 'ok'}}).status == 400
    why = 'Baishakh salaries are due before the 2084 patro is out'
    period = pay_post(hr, '/periods', {'bsYear': 2084, 'bsMonth': 1, 'projectedOverride': {'reason': why}}).body['period']
    assert period['calendar']['projected'] is True and period['start_ad'] == '2027-04-14'
    assert [(a['bsYear'], a['bsMonth'], a['reason']) for a in _overrides('payroll_period')] == [(2084, 1, why)]
    listed = {(p['bs_year'], p['bs_month']): p['calendar']['status'] for p in pay_get(hr, '/periods').body['periods']}
    assert listed == {(2083, 11): 'official', (2084, 1): 'projected'}

    assert pay_post(hr, '/runs', {'periodId': period['id']}).status == 409
    run = pay_post(hr, '/runs', {'periodId': period['id'], 'projectedOverride': {'reason': why}}).body['id']
    assert _overrides('payroll_run')[0]['periodId'] == period['id']
    warn = [w for w in pay_post(hr, f'/runs/{run}/preflight').body['warnings'] if w['code'] == 'projected_calendar']
    assert 'BS 2084-01 (Baishakh 2084) is a projected month' in warn[0]['message'] and '2027-04-14' in warn[0]['message']

    # Chaitra 2083 (official start, unverified length) is projected too; an official month needs nothing.
    chaitra = pay_post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 12, 'projectedOverride': {'reason': why}}).body['period']
    assert chaitra['calendar']['projected'] and chaitra['days'] == 30
    falgun_run = pay_post(hr, '/runs', {'periodId': falgun.body['period']['id']}).body['id']
    pf = pay_post(hr, f'/runs/{falgun_run}/preflight').body
    assert not [w for w in pf['warnings'] if w['code'] == 'projected_calendar']


def test_a_holiday_import_holds_back_days_not_fixed_by_official_months(demo, login_as):
    hr = login_as(['hr']).token
    # As shipped, the 2083 list is fixed by official months (Chaitra's holidays fall in its first 29 days).
    assert call(hr, 'post', '/api/v1/shifts/holidays/import-default', {'bsYear': 2083}).json()['inserted'] == 48

    # Elsewhere, with Falgun 2083 made projected (test data), Chaitra's start is no longer fixed.
    other = login_as(['hr'], company_id=_second_company().id).token
    bs_months.ensure_rows()
    falgun = BsCalendarMonth.objects.filter(bs_year=2083, bs_month=11).order_by('-id').values().first()
    BsCalendarMonth.objects.create(**{**{k: falgun[k] for k in ('bs_year', 'bs_month', 'days', 'start_ad')},
                                      'status': 'projected', 'note': 'test'})
    chaitra = sorted(e.key for e in dated(catalog_for(2083)) if e.ad >= CHAITRA_2083)
    r = call(other, 'post', '/api/v1/shifts/holidays/import-default', {'bsYear': 2083}).json()
    assert r['inserted'] == 48 - len(chaitra) and sorted(h['key'] for h in r['heldProjected']) == chaitra
    assert all(h['localDate'] >= CHAITRA_2083 for h in r['heldProjected'])
    why = 'The holiday notice gives these dates; confirmed with HR'
    again = call(other, 'post', '/api/v1/shifts/holidays/import-default',
                 {'bsYear': 2083, 'projectedOverride': {'reason': why}}).json()
    assert again['inserted'] == len(chaitra) and 'heldProjected' not in again
    logged = _overrides('holiday_import')
    assert logged and logged[0]['reason'] == why and sorted(logged[0]['holidays']) == chaitra


def _second_company():
    from hajiri.db.models import Company
    return Company.objects.create(code='BETA', name_en='Beta Pvt. Ltd.')


# ---------------------------------------------------------------- corrections

CORRECTION = {'months': [{'bsYear': 2083, 'bsMonth': 12, 'days': 31, 'status': 'official', 'sourceRef': FAKE_SOURCE}],
              'reason': 'Test: the gazette gives Chaitra 2083 thirty-one days'}


def _periods(company_id):
    locked = PayrollPeriod.objects.create(company_id=company_id, bs_year=2084, bs_month=1, start_ad=date(2027, 4, 14),
                                          end_ad=date(2027, 5, 14), days=31, attendance_locked_at=timezone.now())
    unlocked = PayrollPeriod.objects.create(company_id=company_id, bs_year=2084, bs_month=2, start_ad=date(2027, 5, 15),
                                            end_ad=date(2027, 6, 14), days=31)
    return locked, unlocked


def test_a_correction_is_reported_approved_by_a_second_platform_admin_and_applied(
        demo, login_as, django_capture_on_commit_callbacks):
    hr = login_as(['hr'])
    holiday = call(hr.token, 'post', '/api/v1/shifts/holidays', {'localDate': '2027-04-14', 'nameEn': 'Test day'})
    assert holiday.status_code == 201, holiday.content
    locked, unlocked = _periods(demo['company_id'])
    AttendanceDay.objects.create(employee_id=demo['sita'], local_date=date(2027, 4, 20), version=1, status='Absent',
                                 inputs_hash='test')
    AttendanceDay.objects.create(employee_id=demo['ram'], local_date=date(2027, 4, 21), version=1, status='Absent',
                                 inputs_hash='test', locked_at=timezone.now())
    pa, pa_user = make_platform_admin(demo['company_id'])
    pb, pb_user = make_platform_admin(demo['company_id'])
    assert call(hr.token, 'post', '/api/v1/shifts/bs-calendar/corrections/preview', CORRECTION).status_code == 403

    rep = call(pa, 'post', '/api/v1/shifts/bs-calendar/corrections/preview', CORRECTION).json()['report']
    first = rep['diff'][0]
    assert (first['label'], first['before']['days'], first['after']['days']) == ('Chaitra 2083', 30, 31)
    assert first['before']['status'] == 'projected' and first['after']['status'] == 'official' and first['proposed']
    assert rep['diff'][1]['label'] == 'Baishakh 2084' and rep['diff'][1]['after']['startAd'] == '2027-04-15'
    assert rep['lengthsChanged'] and rep['relabelled']['from'] == '2027-04-14'
    assert [p['periodId'] for p in rep['periods']['locked']] == [str(locked.id)]
    assert [p['periodId'] for p in rep['periods']['unlocked']] == [str(unlocked.id)]
    assert [(h['nameEn'], h['bsBefore'], h['bsAfter']) for h in rep['holidays']] == [('Test day', '2084-01-01', '2083-12-31')]
    assert rep['attendanceDays'] == {'unlocked': 1, 'locked': 1}
    assert not BsCalendarCorrection.objects.exists()            # a preview saves nothing

    bad = {**CORRECTION, 'months': [{'bsYear': 2083, 'bsMonth': 12, 'days': 32}]}
    assert call(pa, 'post', '/api/v1/shifts/bs-calendar/corrections/preview', bad).status_code == 400   # a 367-day year
    unsourced = {**CORRECTION, 'months': [{'bsYear': 2083, 'bsMonth': 12, 'status': 'official'}]}
    assert call(pa, 'post', '/api/v1/shifts/bs-calendar/corrections/preview', unsourced).status_code == 400

    made = call(pa, 'post', '/api/v1/shifts/bs-calendar/corrections', CORRECTION)
    assert made.status_code == 201, made.content
    cid = made.json()['correction']['id']
    assert call(pa, 'post', '/api/v1/shifts/bs-calendar/corrections', CORRECTION).status_code == 409   # one at a time
    inst = WorkflowInstance.objects.get(object_type='bs_calendar_correction', object_id=cid)

    with pytest.raises(HttpError):                                  # the proposer never decides it
        decide(pa_user, str(inst.id), 'approve', reason='mine')
    admin = login_as(['admin']).user
    with pytest.raises(ForbiddenError, match='platform administrator'):
        decide(admin, str(inst.id), 'approve', reason='a company admin is not enough')
    assert BsCalendarCorrection.objects.get(pk=cid).status == 'pending' and days_in_bs_month(2083, 12) == 30

    with django_capture_on_commit_callbacks(execute=True):
        decide(pb_user, str(inst.id), 'approve', reason='Checked against the gazette')
    r = BsCalendarCorrection.objects.get(pk=cid)
    assert r.status == 'applied' and str(r.decided_by_id) == str(pb_user.id)
    now = BsCalendarMonth.objects.filter(bs_year=2083, bs_month=12).order_by('-id').first()
    assert (now.days, now.status, now.source_ref, str(now.verified_by_id)) == (31, 'official', FAKE_SOURCE, str(pb_user.id))
    assert BsCalendarMonth.objects.filter(bs_year=2083, bs_month=12).count() == 2          # the earlier value stays
    assert bs_months.month_status(2084, 1)['startAd'] == '2027-04-15'
    # The engine and the day table follow; the unlocked period moves, the locked one is only flagged.
    assert days_in_bs_month(2083, 12) == 31 and bs_to_ad(BsDate(2084, 1, 1)) == '2027-04-15'
    assert BsCalendar.objects.get(ad_date=date(2027, 4, 14)).bs_date == '2083-12-31'
    unlocked.refresh_from_db()
    locked.refresh_from_db()
    assert (unlocked.start_ad, unlocked.end_ad, unlocked.days) == (date(2027, 5, 16), date(2027, 6, 15), 31)
    assert (locked.start_ad, locked.days) == (date(2027, 4, 14), 31)
    assert [p['periodId'] for p in r.result['periodsLocked']] == [str(locked.id)]
    assert [h['nameEn'] for h in r.result['holidaysToReview']] == ['Test day']
    assert (r.result['attendanceQueued'], r.result['attendanceLocked']) == (1, 1)
    queued = RecomputeQueue.objects.filter(reason='bs_calendar_correction').values_list('employee_id', 'local_date')
    assert [(str(e), d) for e, d in queued] == [(str(demo['sita']), date(2027, 4, 20))]     # the locked day is not queued
    assert NotificationOutbox.objects.filter(template='bs_calendar_correction.applied', user_id=hr.user_id).exists()
    assert [a.action for a in AuditLog.objects.filter(table_name='bs_calendar_correction', row_id=cid).order_by('id')] == [
        'propose', 'approve', 'applied']        # the workflow's signed decision, then what was applied
    assert call(hr.token, 'get', '/api/v1/shifts/bs-calendar').json()['months']['2083'][11] == 31


def test_a_correction_is_refused_when_the_calendar_changed_and_can_be_withdrawn(demo, login_as):
    pa, pa_user = make_platform_admin(demo['company_id'])
    pb, pb_user = make_platform_admin(demo['company_id'])
    cid = call(pa, 'post', '/api/v1/shifts/bs-calendar/corrections', CORRECTION).json()['correction']['id']
    inst = WorkflowInstance.objects.get(object_type='bs_calendar_correction', object_id=cid)
    bs_months.ensure_rows()
    row = BsCalendarMonth.objects.filter(bs_year=2090, bs_month=1).order_by('-id').values().first()
    BsCalendarMonth.objects.create(**{k: row[k] for k in ('bs_year', 'bs_month', 'days', 'start_ad', 'status')}, note='later')
    with pytest.raises(HttpError, match='changed after this correction was proposed'):
        decide(pb_user, str(inst.id), 'approve', reason='too late')
    decide(pb_user, str(inst.id), 'reject', reason='Propose it again on the current calendar')
    assert BsCalendarCorrection.objects.get(pk=cid).status == 'rejected'
    assert NotificationOutbox.objects.filter(template='bs_calendar_correction.rejected', user_id=pa_user.id).exists()

    again = call(pa, 'post', '/api/v1/shifts/bs-calendar/corrections', CORRECTION).json()['correction']['id']
    assert call(pb, 'post', f'/api/v1/shifts/bs-calendar/corrections/{again}/cancel').status_code == 403   # not theirs
    done = call(pa, 'post', f'/api/v1/shifts/bs-calendar/corrections/{again}/cancel').json()['correction']
    assert done['status'] == 'cancelled'
    assert WorkflowInstance.objects.get(object_type='bs_calendar_correction', object_id=again).state == 'cancelled'
    assert [c['status'] for c in call(pb, 'get', '/api/v1/shifts/bs-calendar/corrections').json()['corrections']] == [
        'cancelled', 'rejected']
    assert call(pa, 'get', '/api/v1/shifts/bs-calendar/corrections/not-a-uuid').status_code in (400, 404)


def test_the_engine_follows_a_corrected_table(db):
    bs_months.ensure_rows()
    row = BsCalendarMonth.objects.filter(bs_year=2083, bs_month=12).order_by('-id').values().first()
    BsCalendarMonth.objects.create(bs_year=2083, bs_month=12, days=31, start_ad=row['start_ad'], status='projected')
    # The request and job hook never adopts lengths that are not committed, and inside a transaction runs no query.
    with CaptureQueriesContext(connection) as ctx:
        bs_months.sync_quietly()
    assert len(ctx.captured_queries) == 0 and days_in_bs_month(2083, 12) == 30
    assert bs_months.sync_engine(force=True) is True
    assert days_in_bs_month(2083, 12) == 31 and bs_to_ad(BsDate(2084, 1, 1)) == '2027-04-15'
    assert bs_months.sync_engine(force=True) is False             # nothing new
