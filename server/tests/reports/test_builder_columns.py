"""RP-2: the employee master columns of RigoHR's HR Master in the builder, grouped as its report customizer groups them."""
from datetime import date, timedelta

from empora.relations.services import add_years, milestones
from empora.reports import service
from tests.reports.test_reports import p  # noqa: F401 - the fixture
from tests.support.sql import execute, one

GROUPS = {'Who', 'Job', 'Placement', 'IDs on file', 'Contact', 'Permanent address', 'Temporary address', 'Personal', 'Career', 'Family'}


def rows(user, *columns, **d):
    r = service.run_adhoc(user, {'dataset': 'employees', 'columns': ['emp_code', *columns], **d})
    return {x['emp_code']: x for x in r['rows']}


def unit(company_id, code, name, kind, parent=None):
    return str(one('INSERT INTO org_unit (company_id, kind, code, name_en, parent_id) VALUES (%s, %s, %s, %s, %s) RETURNING id',
                   [company_id, kind, code, name, parent])['id'])


def test_every_employee_column_has_a_group_and_no_number_is_ever_returned(p):
    ds = next(d for d in service.builder_datasets(p['hr'])['datasets'] if d['key'] == 'employees')
    assert {c['group'] for c in ds['columns']} == GROUPS
    labels = {c['key']: c['label'] for c in ds['columns']}
    assert (labels['province'], labels['district']) == ('Permanent province', 'Permanent district')
    ids = [c['key'] for c in ds['columns'] if c['group'] == 'IDs on file']
    assert {'citizenship_on_file', 'national_id_on_file', 'passport_on_file', 'licence_on_file', 'pan_on_file'} <= set(ids)
    execute("""UPDATE employee SET citizenship_no_enc = '\\x01'::bytea, citizenship_district = 'Kaski', national_id_enc = '\\x02'::bytea,
                 passport_no_enc = '\\x03'::bytea, passport_expiry = '2030-01-01', licence_category = 'B', disability = true,
                 personal_phone = '9811111111' WHERE id = %s""", [p['sita']])
    sita = rows(p['hr'], *ids, 'disability', 'personal_phone')['E001']
    assert (sita['citizenship_on_file'], sita['national_id_on_file'], sita['passport_on_file'], sita['licence_on_file']) == (
        True, True, True, False)
    assert (sita['citizenship_district'], sita['passport_expiry'], sita['licence_category']) == ('Kaski', date(2030, 1, 1), 'B')
    assert sita['disability'] is True and sita['personal_phone'] == '9811111111'
    assert not any(isinstance(v, (bytes, memoryview)) for v in sita.values())


def test_addresses_fill_one_column_each(p):
    cols = ['province', 'district', 'permanent_local_body', 'permanent_ward', 'permanent_locality', 'temporary_province',
            'temporary_district', 'temporary_local_body', 'temporary_ward', 'temporary_locality']
    sita = rows(p['hr'], *cols)['E001']
    assert [sita[k] for k in cols[:4]] == ['Bagmati', 'Lalitpur', 'Lalitpur Metropolitan City', '5']
    assert all(sita[k] is None for k in cols[5:])
    execute("""UPDATE employee SET temporary_address = '{"province":"Koshi","district":"Morang","municipality":"Biratnagar",
                 "ward":3,"street":"Main Road"}' WHERE id = %s""", [p['sita']])
    sita = rows(p['hr'], *cols)['E001']
    assert [sita[k] for k in cols[5:]] == ['Koshi', 'Morang', 'Biratnagar', '3', 'Main Road']


def test_department_rolls_up_and_the_unit_below_it_is_the_sub_department(p):
    cid = p['company_id']
    production = unit(cid, 'PRD', 'Production', 'department')
    section = unit(cid, 'PRD-A', 'Assembly section', 'section', production)
    line = unit(cid, 'PRD-A1', 'Line 1', 'line', section)
    execute('UPDATE employee_assignment SET org_unit_id = %s WHERE employee_id = %s', [line, p['sita']])
    execute('UPDATE employee_assignment SET org_unit_id = %s WHERE employee_id = %s', [production, p['ram']])
    r = rows(p['hr'], 'department', 'sub_department')
    assert (r['E001']['department'], r['E001']['sub_department']) == ('Production', 'Line 1')
    assert (r['E002']['department'], r['E002']['sub_department']) == ('Production', None)
    # The other datasets' Department rolls up the same way.
    edu = service.run_adhoc(p['hr'], {'dataset': 'education', 'columns': ['emp_code', 'department', 'sub_department']})['rows']
    assert (edu[0]['department'], edu[0]['sub_department']) == ('Production', 'Line 1')


def test_job_and_placement_columns(p):
    cid = p['company_id']
    cat = one("INSERT INTO worker_category (company_id, code, name_en) VALUES (%s, 'TMP', 'Temporary') RETURNING id", [cid])['id']
    today = service.npt_today()
    execute("""UPDATE employee_assignment SET worker_category_id = %s, probation_end = %s WHERE employee_id = %s""",
            [cat, today + timedelta(days=30), p['sita']])
    execute("UPDATE branch SET province = 'Bagmati', district = 'Kathmandu' WHERE company_id = %s", [cid])
    execute("UPDATE employee SET job_level_since = '2025-01-01', contract_end = '2027-07-15' WHERE id = %s", [p['sita']])
    execute('UPDATE employee SET confirmed_on = %s WHERE id = %s', [today - timedelta(days=1), p['ram']])
    r = rows(p['hr'], 'job_status', 'on_probation', 'engagement', 'branch_province', 'branch_district', 'job_level_since',
             'contract_end')
    sita, ram = r['E001'], r['E002']
    assert (sita['job_status'], sita['on_probation'], sita['engagement']) == ('Temporary', True, 'Direct')
    assert (sita['branch_province'], sita['branch_district']) == ('Bagmati', 'Kathmandu')
    assert (sita['job_level_since'], sita['contract_end']) == (date(2025, 1, 1), date(2027, 7, 15))
    assert ram['on_probation'] is False and ram['job_status'] is None
    # After the probation end, nobody is on probation.
    later = rows(p['hr'], 'on_probation', scope='current', asOf=(today + timedelta(days=31)).isoformat())
    assert later['E001']['on_probation'] is False


def test_retirement_date_is_the_one_the_milestones_show(p):
    today = service.npt_today()
    dob = add_years(today + timedelta(days=10), -58)
    execute('UPDATE employee SET dob = %s WHERE id = %s', [dob, p['ram']])
    execute("UPDATE employee SET dob = '1996-02-29' WHERE id = %s", [p['sita']])
    r = rows(p['hr'], 'retirement_date')
    due = next(m for m in milestones(p['company_id'], today.isoformat(), 30)
               if m['kind'] == 'retirement' and m['employeeId'] == str(p['ram']))
    assert r['E002']['retirement_date'].isoformat() == due['date'] == add_years(dob, 58).isoformat()
    assert r['E001']['retirement_date'] == add_years(date(1996, 2, 29), 58) == date(2054, 2, 28)
