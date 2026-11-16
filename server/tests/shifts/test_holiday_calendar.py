"""
Holidays as a reviewed calendar with provenance and scope (audit 07 section 6 items 1-2): sources and status checked,
cancelling keeps the row and adding it again restores it, full rows audited, draft calendars apply to nobody until
published, applicability by place, disability and employment type, and what all of it does to overtime by day type.
"""
from __future__ import annotations

import importlib
import json
from datetime import date

import pytest
from django.apps import apps
from django.db import connection
from django.db.backends.postgresql.psycopg_any import DateRange
from django.test import Client
from django.utils import timezone

from hajiri.attendance.service import recompute_day
from hajiri.core import audit_chain
from hajiri.db.models import AuditLog, EmployeeAssignment, Holiday, HolidayCalendar, OtSlip, RecomputeQueue, WorkerCategory
from tests.core.punches import insert_punch
from tests.support.sql import execute, one
from tests.web.factories import bearer

KATHMANDU = [{'dimension': 'district', 'value': 'Kathmandu'}]


@pytest.fixture
def api(demo, login_as):
    def make(roles, employee_id=None, prefix='/api/v1/shifts'):
        login = login_as(roles, employee_id)
        c, h = Client(), bearer(login.token)

        def call(method, path, body=None, **query):
            url = f'{prefix}{path}'
            if method == 'get':
                return c.get(url, query, **h)
            return getattr(c, method)(url, json.dumps(body if body is not None else {}), content_type='application/json', **h)
        return call
    return make


def _add(hr, day, name, **body):
    r = hr('post', '/holidays', {'localDate': day, 'nameEn': name, **body})
    assert r.status_code == 201, r.content
    return r.json()['id']


def test_sources_status_and_scope_are_checked(api, demo):
    hr = api(['hr'])
    bad = [({'source': 'rajpatra'}, 'sourceRef is required'),
           ({'dateRule': 'tentative'}, 'cannot be confirmed'),
           ({'applicability': [{'dimension': 'religion', 'value': 'any'}]}, 'unknown applicability dimension: religion'),
           ({'applicability': [{'dimension': 'gender', 'value': 'women'}]}, 'gender must be one of'),
           ({'applicability': [{'dimension': 'disability', 'value': 'false'}]}, 'disability must be one of'),
           ({'source': 'existing'}, None), ({'status': 'cancelled'}, None), ({'observances': ['May Day']}, None)]
    for body, message in bad:
        r = hr('post', '/holidays', {'localDate': '2026-12-31', 'nameEn': 'Check', **body})
        assert r.status_code == 400, body
        if message:
            assert message in r.json()['error'], (body, r.json())
    hid = _add(hr, '2026-12-31', 'Eid ul-Fitr', kind='national_festival', source='moha_notice', status='provisional',
               dateRule='tentative', sourceRef='expected; awaiting the MoHA notice', observances=['eid_ul_fitr'],
               applicability=[{'dimension': 'employment_type', 'value': 'regular'}, {'dimension': 'district', 'value': ' Kathmandu  Metro '}])
    row = next(h for h in hr('get', '/holidays').json()['holidays'] if h['id'] == hid)
    assert (row['status'], row['date_rule'], row['source'], row['calendar_status']) == ('provisional', 'tentative', 'moha_notice', 'published')
    assert row['applicability'] == [{'dimension': 'district', 'value': 'Kathmandu Metro'},
                                    {'dimension': 'employment_type', 'value': 'regular'}]
    # Confirming needs the fixed date the notice gives.
    assert hr('patch', f'/holidays/{hid}', {'status': 'confirmed'}).status_code == 400
    assert hr('patch', f'/holidays/{hid}', {'status': 'confirmed', 'dateRule': 'fixed', 'localDate': '2027-01-01',
                                            'sourceRef': 'MoHA notice 2083/09/15'}).json() == {'ok': True}
    log = AuditLog.objects.filter(table_name='holiday', action='update', row_id=hid).get()
    assert (log.before['status'], log.before['local_date'], log.after['status'], log.after['local_date']) == (
        'provisional', '2026-12-31', 'confirmed', '2027-01-01')
    assert log.after['applicability'] == row['applicability'] and log.after['source_ref'] == 'MoHA notice 2083/09/15'


def test_cancelling_keeps_the_row_and_adding_again_restores_it(api, demo):
    hr = api(['hr'])
    hid = _add(hr, '2026-12-31', 'Company day')
    assert recompute_day(demo['sita'], '2026-12-31').day.status == 'Holiday'
    execute('DELETE FROM recompute_queue')
    assert hr('delete', f'/holidays/{hid}', {'reason': 'Moved to a working day by the board'}).json() == {'ok': True}
    h = Holiday.objects.get(pk=hid)
    assert (h.status, h.cancel_reason, h.cancelled_at is not None) == ('cancelled', 'Moved to a working day by the board', True)
    assert RecomputeQueue.objects.filter(local_date='2026-12-31', reason='holiday_removed').count() == 2
    assert recompute_day(demo['sita'], '2026-12-31').day.status != 'Holiday'
    log = AuditLog.objects.get(table_name='holiday', action='cancel', row_id=hid)
    assert (log.before['status'], log.before['name_en'], log.after['status']) == ('confirmed', 'Company day', 'cancelled')
    assert hid not in [x['id'] for x in hr('get', '/holidays').json()['holidays']]
    cancelled = [x for x in hr('get', '/holidays', includeCancelled='true').json()['holidays'] if x['id'] == hid]
    assert cancelled[0]['cancel_reason'] == 'Moved to a working day by the board'
    assert hr('delete', f'/holidays/{hid}').status_code == 404
    assert hr('patch', f'/holidays/{hid}', {'nameEn': 'x'}).status_code == 404
    again = hr('post', '/holidays', {'localDate': '2026-12-31', 'nameEn': 'Company day'})
    assert again.status_code == 201 and again.json()['id'] == hid and again.json()['restored'] is True
    assert Holiday.objects.get(pk=hid).status == 'confirmed' and Holiday.objects.get(pk=hid).cancelled_at is None
    assert AuditLog.objects.filter(table_name='holiday', action='restore', row_id=hid).exists()
    assert recompute_day(demo['sita'], '2026-12-31').day.status == 'Holiday'


def test_a_draft_calendar_applies_to_nobody_until_published(api, demo):
    hr, sita = api(['hr']), api(['employee'], demo['sita'])
    r = hr('post', '/holiday-calendars', {'bsYear': 2084, 'note': 'From the 2084 Rajpatra'})
    assert r.status_code == 201 and (r.json()['bsYear'], r.json()['status'], r.json()['holidays']) == (2084, 'draft', 0)
    assert hr('post', '/holiday-calendars', {'bsYear': 2084}).status_code == 409
    hid = _add(hr, '2027-04-20', 'Draft day')
    assert Holiday.objects.get(pk=hid).calendar.bs_year == 2084
    assert not RecomputeQueue.objects.filter(local_date='2027-04-20').exists()
    assert recompute_day(demo['sita'], '2027-04-20').day.status != 'Holiday'
    assert sita('get', '/holidays').json()['holidays'] == []
    detail = hr('get', '/holiday-calendars/2084').json()
    assert (detail['calendar']['status'], [h['name_en'] for h in detail['holidays']], detail['awaitingNotice']) == (
        'draft', ['Draft day'], [])
    assert detail['from'] == '2027-04-14'
    listed = hr('get', '/holiday-calendars').json()['calendars']
    assert [(c['bsYear'], c['status'], c['holidays']) for c in listed] == [(2084, 'draft', 1)]
    pub = hr('post', '/holiday-calendars/2084/publish').json()
    assert (pub['holidays'], pub['recomputeQueued']) == (1, 2)
    assert recompute_day(demo['sita'], '2027-04-20').day.status == 'Holiday'
    log = AuditLog.objects.get(table_name='holiday_calendar', action='publish')
    assert log.after == {'status': 'published', 'bsYear': 2084, 'holidays': 1, 'note': 'From the 2084 Rajpatra'}
    # Adding a holiday to a year without a calendar publishes one, as before calendars existed.
    _add(hr, '2026-12-31', 'Company day')
    assert HolidayCalendar.objects.get(company_id=demo['company_id'], bs_year=2083).status == 'published'
    assert hr('get', '/holiday-calendars/2090x').status_code == 404
    assert hr('get', '/holiday-calendars/2085').status_code == 404
    assert sita('get', '/holiday-calendars').status_code == 403
    assert sita('post', '/holiday-calendars/2084/publish').status_code == 403


def test_a_branch_district_change_reaches_place_limited_holidays(api, demo):
    hr = api(['hr'])
    _add(hr, '2026-12-31', 'Valley day', applicability=KATHMANDU)
    assert recompute_day(demo['ram'], '2026-12-31').day.status != 'Holiday'
    execute('DELETE FROM recompute_queue')
    people = api(['hr'], prefix='/api/v1/people')
    r = people('patch', f"/structure/branches/{demo['branch_id']}", {'district': 'Kathmandu', 'province': 'Bagmati'})
    assert r.status_code == 200, r.content
    assert set(RecomputeQueue.objects.filter(reason='branch_location_changed').values_list('local_date', flat=True)) == {
        date(2026, 12, 31)}
    assert recompute_day(demo['ram'], '2026-12-31').day.status == 'Holiday'
    branch = next(b for b in people('get', '/structure').json()['branches'] if b['id'] == demo['branch_id'])
    assert (branch['district'], branch['province'], branch['municipality']) == ('Kathmandu', 'Bagmati', None)


def _ot_day(emp, day):
    """Four hours worked on `day`, pre-approved, recomputed: the overtime's day type, which the OT slip payroll pays
    from carries too (when the weekly cap leaves any minutes)."""
    execute("""INSERT INTO ot_request (employee_id, local_date, requested_min, approved_min, status, decided_at)
               VALUES (%s, %s, 240, 240, 'approved', now()) ON CONFLICT DO NOTHING""", [emp, day])
    if not one('SELECT 1 AS x FROM punch_event WHERE employee_id = %s AND local_date = %s', [emp, day]):
        insert_punch(emp, day, '10:00', key_prefix=f'ot-{emp[-4:]}')
        insert_punch(emp, day, '14:00', key_prefix=f'ot-{emp[-4:]}')
    found = recompute_day(emp, day).day.ot.day_type
    slip = OtSlip.objects.filter(employee_id=emp, local_date=day).values_list('day_type', flat=True).first()
    assert slip in (None, found), (day, slip, found)
    return found


def test_holiday_status_scope_and_calendar_decide_the_overtime_day_type(api, demo):
    """What payroll pays holiday overtime on (ot_slip.day_type): a confirmed or provisional holiday that applies to the
    person; not a cancelled one, not one limited to another district, not an optional one they did not take, not one
    in a draft calendar."""
    hr, sita, ram = api(['hr']), demo['sita'], demo['ram']
    _add(hr, '2026-12-01', 'Confirmed day')
    _add(hr, '2026-12-02', 'Provisional day', status='provisional')
    cancelled = _add(hr, '2026-12-03', 'Cancelled day')
    hr('delete', f'/holidays/{cancelled}')
    _add(hr, '2026-12-07', 'Valley day', applicability=KATHMANDU)
    optional = _add(hr, '2026-12-08', 'Optional day', optional=True)
    _add(hr, '2026-12-09', 'Casual workers day', applicability=[{'dimension': 'employment_type', 'value': 'casual'}])
    hr('post', '/holiday-calendars', {'bsYear': 2084})
    _add(hr, '2027-04-20', 'Draft day')
    hr('post', '/holiday-elections', {'holidayId': optional, 'employeeId': sita})
    got = {d: _ot_day(sita, d) for d in ('2026-12-01', '2026-12-02', '2026-12-03', '2026-12-07', '2026-12-08',
                                         '2026-12-09', '2027-04-20')}
    assert got == {'2026-12-01': 'holiday', '2026-12-02': 'holiday', '2026-12-03': 'working', '2026-12-07': 'working',
                   '2026-12-08': 'holiday', '2026-12-09': 'working', '2027-04-20': 'working'}
    assert _ot_day(ram, '2026-12-08') == 'working'                            # did not take the optional day
    # Recorded as casual from December: the casual workers' day is a holiday for him.
    execute("""UPDATE employee_assignment SET valid = daterange(lower(valid), '2026-12-01') WHERE employee_id = %s""", [ram])
    EmployeeAssignment.objects.create(employee_id=ram, branch_id=demo['branch_id'], employment_type='casual',
                                      valid=DateRange(date(2026, 12, 1), None))
    assert _ot_day(ram, '2026-12-09') == 'holiday'
    hr('post', '/holiday-calendars/2084/publish')
    assert _ot_day(sita, '2027-04-20') == 'holiday'
    holiday_slips = OtSlip.objects.filter(employee_id=sita, day_type='holiday').values_list('local_date', 'multiplier')
    assert {str(d) for d, _m in holiday_slips} <= {'2026-12-01', '2026-12-02', '2026-12-08', '2027-04-20'}
    assert len({m for _d, m in holiday_slips}) <= 1                                 # one holiday multiplier


def test_worker_category_and_engagement_limit_a_holiday(api, demo):
    """A holiday limited to a worker category (by id, one of the company's) or an engagement type applies to the people
    whose assignment that day has it, and decides the overtime day type the same way as the other dimensions."""
    hr, sita, ram = api(['hr']), demo['sita'], demo['ram']
    casual = WorkerCategory.objects.create(company_id=demo['company_id'], code='CAS', name_en='Casual (daily wage)')
    for value, message in (('nope', 'not a worker category of this company'),
                           ('0190aaaa-0000-7000-8000-000000000000', 'not a worker category of this company')):
        r = hr('post', '/holidays', {'localDate': '2026-12-10', 'nameEn': 'Check',
                                     'applicability': [{'dimension': 'worker_category', 'value': value}]})
        assert r.status_code == 400 and message in r.json()['error'], r.json()
    r = hr('post', '/holidays', {'localDate': '2026-12-10', 'nameEn': 'Check',
                                 'applicability': [{'dimension': 'engagement_type', 'value': 'agency'}]})
    assert r.status_code == 400 and 'engagement_type must be one of' in r.json()['error']
    day = _add(hr, '2026-12-10', 'Casual workers day', applicability=[{'dimension': 'worker_category', 'value': str(casual.id).upper()}])
    _add(hr, '2026-12-11', 'Contract labour day', applicability=[{'dimension': 'engagement_type', 'value': 'contract_labour'}])
    _add(hr, '2026-12-14', 'Direct staff day', applicability=[{'dimension': 'engagement_type', 'value': 'direct'}])
    row = next(h for h in hr('get', '/holidays').json()['holidays'] if h['id'] == day)
    assert row['applicability'] == [{'dimension': 'worker_category', 'value': str(casual.id)}]
    # Placed in the casual category from December.
    execute("""UPDATE employee_assignment SET valid = daterange(lower(valid), '2026-12-01') WHERE employee_id = %s""", [ram])
    EmployeeAssignment.objects.create(employee_id=ram, branch_id=demo['branch_id'], employment_type='regular',
                                      worker_category=casual, valid=DateRange(date(2026, 12, 1), None))
    assert (_ot_day(ram, '2026-12-10'), _ot_day(sita, '2026-12-10')) == ('holiday', 'working')
    assert (_ot_day(ram, '2026-12-11'), _ot_day(sita, '2026-12-11')) == ('working', 'working')   # both direct
    assert (_ot_day(ram, '2026-12-14'), _ot_day(sita, '2026-12-14')) == ('holiday', 'holiday')


def test_calendars_made_by_the_upgrade_are_audited_through_the_audit_helper(demo):
    """Migration holiday_calendar_and_scope publishes a calendar for every year that already had holidays; each gets one
    audit entry through hj_audit_append (keyed MAC), never through the historical AuditLog model."""
    step = importlib.import_module('hajiri.db.migrations.0031_holiday_calendar_and_scope')
    cal = HolidayCalendar.objects.create(company_id=demo['company_id'], bs_year=2083, status='published', published_at=timezone.now(),
                                         note=step.MIGRATED_NOTE + '; published as they were.')
    hol = Holiday.objects.create(company_id=demo['company_id'], calendar=cal, local_date=date(2026, 10, 21), bs_date='2083-07-04',
                                 name_en='Dashain (Vijaya Dashami)', source='existing')
    HolidayCalendar.objects.create(company_id=demo['company_id'], bs_year=2084, status='published', published_at=timezone.now(),
                                   note='made by HR')
    start = one('SELECT coalesce(max(id), 0)::bigint AS n FROM audit_log')['n']
    with connection.schema_editor() as editor:
        step.audit_calendars(apps, editor)
    trail = list(AuditLog.objects.filter(id__gt=start, table_name='holiday_calendar').values('row_id', 'action', 'actor_id',
                                                                                            'after', 'row_mac'))
    assert [(t['row_id'], t['action'], t['actor_id']) for t in trail] == [(str(cal.id), 'publish', None)]
    assert trail[0]['after']['holidays'] == [{'id': str(hol.id), 'localDate': '2026-10-21', 'nameEn': 'Dashain (Vijaya Dashami)',
                                             'kind': hol.kind, 'catalogKey': None, 'source': 'existing',
                                             'status': 'confirmed'}]
    assert audit_chain.MAC_RE.match(trail[0]['row_mac'] or '') and audit_chain.verify_chain(from_id=start).ok
