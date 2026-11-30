"""The employee master (apps/api/src/modules/employees/routes.ts) at service level."""
import pytest

from empora.core.clock import npt_today
from tests.support.sql import execute, one, rows
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError, ValidationError
from empora.employees import service as emp
from tests.people.conftest import build_world
from tests.web.factories import make_user


@pytest.fixture
def world(db):
    return build_world()


def test_list_scoping_hr_read_all_manager_and_self(world):
    w = world
    assert {e['id'] for e in emp.list_employees(w.hr)} >= {w.sita_id, w.ram_id, w.peer_id}
    payroll = make_user(w.company, roles=['payroll_admin'])
    assert len(emp.list_employees(payroll)) == 3
    mine = {e['id'] for e in emp.list_employees(w.ram)}
    assert mine == {w.ram_id, w.sita_id}
    with pytest.raises(ForbiddenError, match='requires role hr or manager or payroll_admin or attendance_admin'):
        emp.list_employees(w.sita)
    assert emp.list_employees(w.foreign_hr) == []
    assert [e['id'] for e in emp.list_employees(w.hr, {'search': 'sita'})] == [w.sita_id]
    assert emp.list_employees(w.hr, {'search': 'si%a'}) == []
    assert emp.list_employees(w.hr, {'status': 'exited'}) == []


def test_pan_lookup_is_hr_only_and_audited(world):
    w = world
    emp.update_employee(w.hr, w.sita_id, {'pan': '123456789'})
    assert [e['id'] for e in emp.list_employees(w.hr, {'pan': '123456789'})] == [w.sita_id]
    assert rows("SELECT after FROM audit_log WHERE action = 'pan_lookup'")[0]['after'] == {'matches': 1}
    with pytest.raises(ForbiddenError, match='PAN lookup requires HR'):
        emp.list_employees(w.ram, {'pan': '123456789'})


def test_get_employee_scoping(world):
    w = world
    assert emp.get_employee(w.ram, w.sita_id)['name_en'] == 'Sita Sharma'
    with pytest.raises(ForbiddenError, match='not allowed to access this employee'):
        emp.get_employee(w.sita, w.peer_id)
    with pytest.raises(NotFoundError):
        emp.get_employee(w.foreign_hr, w.sita_id)
    payroll = make_user(w.company, roles=['payroll_admin'])
    assert emp.get_employee(payroll, w.peer_id)['emp_code'] == 'E077'


def test_create_validates_refs_pan_and_encrypts(world):
    w = world
    with pytest.raises(BadRequestError, match='branch does not exist in your company'):
        emp.create_employee(w.hr, {'gender': 'male', 'dob': '1990-01-01', 'empCode': 'X1', 'nameEn': 'X', 'branchId': str(one('SELECT gen_random_uuid() AS id')['id'])})
    with pytest.raises(BadRequestError, match='probation end cannot be before join date'):
        emp.create_employee(w.hr, {'gender': 'male', 'dob': '1990-01-01', 'empCode': 'X1', 'nameEn': 'X', 'joinDate': '2026-01-10', 'probationEnd': '2026-01-01'})
    with pytest.raises(ValidationError):
        emp.create_employee(w.hr, {'gender': 'male', 'dob': '1990-01-01', 'empCode': 'X1', 'nameEn': 'X', 'pan': '12'})
    new_id = emp.create_employee(w.hr, {'gender': 'male', 'dob': '1990-01-01', 'empCode': 'X1', 'nameEn': 'Xavier', 'pan': '987654321', 'bankAccount': '00112233445566'})
    row = one('SELECT pan_enc, bank_account_last4, regime, ot_eligible, weekly_off_days FROM employee WHERE id = %s', [new_id])
    assert b'987654321' not in bytes(row['pan_enc']) and row['bank_account_last4'] == '5566'
    assert row['regime'] == 'ssf' and row['ot_eligible'] is True and list(row['weekly_off_days']) == [6]
    assert emp.sensitive(w.hr, new_id) == {'pan': '987654321', 'bankAccount': '00112233445566'}
    assert 'read_sensitive' in [r['action'] for r in rows('SELECT action FROM audit_log WHERE row_id = %s', [new_id])]
    a = rows("SELECT after FROM audit_log WHERE action = 'create' AND table_name = 'employee' AND row_id = %s", [new_id])[0]['after']
    # Field names only, never values (WP6 part 1): the audit log is immutable.
    assert a == {'fields': ['bankAccount', 'dob', 'empCode', 'gender', 'nameEn', 'pan']}
    with pytest.raises(ConflictError, match='this PAN is already recorded for employee X1'):
        emp.create_employee(w.hr, {'gender': 'male', 'dob': '1990-01-01', 'empCode': 'X2', 'nameEn': 'Y', 'pan': '987654321'})
    with pytest.raises(ForbiddenError):
        emp.sensitive(w.ram, new_id)
    with pytest.raises(ForbiddenError):
        emp.create_employee(w.ram, {'gender': 'male', 'dob': '1990-01-01', 'empCode': 'X3', 'nameEn': 'Z'})


def test_the_form_cannot_change_placement_or_the_exit_date_it_points_to_career_events_and_exits(world):
    """Audit 04 §1 and §13 A1: job, placement and exit go through effective-dated career events and the exit flow, for
    everyone (not only with maker-checker on). Values sent back unchanged are fine and write nothing."""
    w = world
    with pytest.raises(BadRequestError, match='an employee cannot be their own manager'):
        emp.update_employee(w.hr, w.peer_id, {'managerId': w.peer_id})
    for change in ({'managerId': w.ram_id}, {'employmentType': 'casual'}, {'designation': 'Lead'}, {'grade': 'G9'},
                   {'branchId': None}):
        with pytest.raises(ConflictError, match="changed in the employee's career history"):
            emp.update_employee(w.hr, w.peer_id, change)
    with pytest.raises(ConflictError, match='recording an exit under Exits'):
        emp.update_employee(w.hr, w.peer_id, {'exitDate': '2026-12-31'})
    assert len(emp.assignments(w.hr, w.peer_id)) == 1
    current = emp.get_employee(w.hr, w.peer_id)
    same = emp.update_employee(w.hr, w.peer_id, {'branchId': current['branch_id'], 'employmentType': current['employment_type'],
                                                 'managerId': None, 'exitDate': None, 'designation': current['designation'] or ''})
    assert same['status'] == 'active' and len(emp.assignments(w.hr, w.peer_id)) == 1
    assert rows('SELECT 1 FROM employee_field_history WHERE employee_id = %s', [w.peer_id]) == []
    with pytest.raises(NotFoundError):
        emp.update_employee(w.foreign_hr, w.peer_id, {'phone': '1'})


def test_a_save_that_changes_nothing_writes_nothing_and_fields_can_be_cleared(world):
    """Audit 04 §13 A1/A2: no history, assignment or shift periods from a no-op save; '' and null both clear a field."""
    w = world
    from tests.support.sql import execute
    shift = str(one("INSERT INTO shift (company_id, code, name_en, start_time, end_time) VALUES (%s, 'GEN', 'General', '09:00', '17:00') "
                    'RETURNING id', [w.company.id])['id'])
    execute("INSERT INTO shift_assignment (employee_id, shift_id, valid) VALUES (%s, %s, daterange('2025-01-01', NULL))", [w.peer_id, shift])
    execute("UPDATE employee SET phone = '9800000000', grade = NULL, gender = 'female', probation_end = '2025-07-01' WHERE id = %s",
            [w.peer_id])
    execute("UPDATE employee_assignment SET probation_end = '2025-07-01' WHERE employee_id = %s", [w.peer_id])
    audits = len(rows("SELECT 1 FROM audit_log WHERE table_name = 'employee' AND row_id = %s", [w.peer_id]))
    cur = emp.get_employee(w.hr, w.peer_id)
    form = {'empCode': cur['emp_code'], 'nameEn': cur['name_en'], 'phone': cur['phone'], 'gender': cur['gender'],
            'branchId': cur['branch_id'], 'employmentType': cur['employment_type'], 'shiftId': shift, 'weeklyOffDays': [6]}
    emp.update_employee(w.hr, w.peer_id, form)
    assert rows('SELECT 1 FROM employee_field_history WHERE employee_id = %s', [w.peer_id]) == []
    assert len(rows('SELECT 1 FROM shift_assignment WHERE employee_id = %s', [w.peer_id])) == 1
    assert len(rows("SELECT 1 FROM audit_log WHERE table_name = 'employee' AND row_id = %s", [w.peer_id])) == audits
    # Clearing: '' for text, null for choices and dates; the shift ends today.
    out = emp.update_employee(w.hr, w.peer_id, {'phone': '', 'gender': None, 'probationEnd': None, 'shiftId': None})
    assert (out['phone'], out['gender'], out['probation_end'], out['shift_id']) == (None, None, None, None)
    fields = {h['field'] for h in rows('SELECT field FROM employee_field_history WHERE employee_id = %s', [w.peer_id])}
    assert fields == {'Phone', 'Gender', 'Probation end', 'Shift'}
    # The assignment was never closed and reopened, so it keeps its probation end.
    a = rows('SELECT probation_end FROM employee_assignment WHERE employee_id = %s', [w.peer_id])
    assert len(a) == 1 and str(a[0]['probation_end']) == '2025-07-01'
    with pytest.raises(BadRequestError, match='probation end cannot be before join date'):
        emp.update_employee(w.hr, w.peer_id, {'probationEnd': '2024-06-01'})


def test_probation_ends_at_most_six_months_after_joining(world):
    """Labour Act 2074 Sec 13 (empora.people.labour): checked on create and when either date changes, so a probation end
    recorded before the rule never blocks other edits."""
    w = world
    with pytest.raises(ValidationError) as e:
        emp.create_employee(w.hr, {'gender': 'male', 'dob': '1990-01-01', 'empCode': 'P1', 'nameEn': 'P', 'joinDate': '2026-01-10', 'probationEnd': '2026-08-01'})
    assert e.value.issues[0]['path'] == 'probationEnd' and e.value.issues[0]['message'].endswith('(Labour Act 2074 Sec 13)')
    pid = emp.create_employee(w.hr, {'gender': 'male', 'dob': '1990-01-01', 'empCode': 'P1', 'nameEn': 'P', 'joinDate': '2026-01-10', 'probationEnd': '2026-07-10'})
    execute("UPDATE employee SET probation_end = '2026-12-31' WHERE id = %s", [pid])
    emp.update_employee(w.hr, pid, {'phone': '9800000001'})
    with pytest.raises(ValidationError):
        emp.update_employee(w.hr, pid, {'probationEnd': '2026-12-30'})
    with pytest.raises(ValidationError):
        emp.update_employee(w.hr, pid, {'joinDate': '2026-01-11'})
    assert emp.update_employee(w.hr, pid, {'probationEnd': '2026-07-01'})['probation_end'].isoformat() == '2026-07-01'


def test_the_employee_page_names_the_current_branch_department_and_manager(world):
    """Audit 04 §13 B9: names, not ids, and the current manager and department; a new employee can be given both."""
    w = world
    unit = str(one("INSERT INTO org_unit (company_id, kind, code, name_en) VALUES (%s, 'department', 'ENG', 'Engineering') "
                   'RETURNING id', [w.company.id])['id'])
    sita = emp.get_employee(w.hr, w.sita_id)
    assert (sita['branch_name'], sita['manager_name'], sita['org_unit_name']) == ('Kathmandu', 'Ram Bahadur', None)
    new_id = emp.create_employee(w.hr, {'gender': 'male', 'dob': '1990-01-01', 'empCode': 'E900', 'nameEn': 'New Joiner', 'nameNe': 'नयाँ कर्मचारी', 'joinDate': '2026-01-01',
                                        'branchId': w.branch_id, 'orgUnitId': unit, 'managerId': w.ram_id, 'probationEnd': '2026-06-30'})
    e = emp.get_employee(w.hr, new_id)
    assert (e['name_ne'], e['org_unit_name'], e['manager_name']) == ('नयाँ कर्मचारी', 'Engineering', 'Ram Bahadur')
    assert [a['manager_name'] for a in emp.assignments(w.hr, new_id)] == ['Ram Bahadur']
    # A foreign manager or department is refused, not named.
    with pytest.raises(BadRequestError, match='org unit does not exist in your company'):
        emp.create_employee(w.foreign_hr, {'gender': 'male', 'dob': '1990-01-01', 'empCode': 'X9', 'nameEn': 'Other', 'orgUnitId': unit})


def test_a_career_event_that_changes_nothing_adds_no_history_period_and_a_change_keeps_probation_end(world):
    """Audit 04 §13 A1, through the career path the placement fields now take."""
    from empora.people import service as ppl
    from tests.support.sql import execute
    w = world
    execute("UPDATE employee_assignment SET probation_end = '2025-07-01' WHERE employee_id = %s", [w.peer_id])
    today = npt_today().isoformat()
    ppl.record_career(w.hr, w.peer_id, {'kind': 'transfer', 'effectiveDate': today, 'details': {'branchId': w.branch_id}})
    assert len(rows('SELECT 1 FROM employee_assignment WHERE employee_id = %s', [w.peer_id])) == 1
    ppl.record_career(w.hr, w.peer_id, {'kind': 'manager_change', 'effectiveDate': today, 'details': {'managerId': w.ram_id}})
    periods = rows('SELECT branch_id, manager_id, probation_end FROM employee_assignment WHERE employee_id = %s '
                   'ORDER BY lower(valid)', [w.peer_id])
    assert len(periods) == 2 and str(periods[1]['manager_id']) == w.ram_id and str(periods[1]['branch_id']) == w.branch_id
    assert all(str(p['probation_end']) == '2025-07-01' for p in periods)


def test_update_pan_history_masks_it(world):
    w = world
    emp.update_employee(w.hr, w.sita_id, {'pan': '111222333'})
    h = one("SELECT old_value, new_value FROM employee_field_history WHERE employee_id = %s AND field = 'PAN'", [w.sita_id])
    assert h == {'old_value': None, 'new_value': '•••• 2333'}
    assert len(rows("SELECT 1 FROM employee_field_history WHERE employee_id = %s AND field = 'PAN'", [w.sita_id])) == 1


def test_import_csv_dry_run_errors_and_import(world):
    w = world
    with pytest.raises(BadRequestError, match='send CSV as text/csv body'):
        emp.import_csv(w.hr, '')
    with pytest.raises(BadRequestError, match='CSV needs a header row and at least one data row'):
        emp.import_csv(w.hr, 'emp_code,name_en\n')
    with pytest.raises(BadRequestError, match='missing column name_en'):
        emp.import_csv(w.hr, 'emp_code\nE1\n')
    bad = 'emp_code,name_en,email,pan\nE10,Hari,not-an-email,\nE11,Gita,,123456789\nE11,Gita again,,123456789\n'
    status, body = emp.import_csv(w.hr, bad, dry_run=True)
    assert status == 400 and body['imported'] == 0
    msgs = [e['message'] for e in body['errors']]
    assert any(m.startswith('email:') for m in msgs)
    assert 'duplicate emp_code in file: E11' in msgs and 'duplicate PAN in file: *****6789' in msgs
    ok = '﻿emp_code,name_en,join_date,designation,work_from_home\nE010,"Lal, Hari",2026-01-01,Accountant,yes\nE011,Sita B,,,\n'
    status, body = emp.import_csv(w.hr, ok, dry_run=True)
    assert (status, body) == (200, {'imported': 0, 'valid': 2, 'errors': []})
    status, body = emp.import_csv(w.hr, ok)
    assert status == 201 and body['imported'] == 2
    r = one("SELECT name_en, work_from_home FROM employee WHERE emp_code = 'E010' AND company_id = %s", [w.company.id])
    assert r == {'name_en': 'Lal, Hari', 'work_from_home': True}
    assert one("SELECT count(*)::int AS n FROM career_event c JOIN employee e ON e.id = c.employee_id WHERE e.emp_code IN ('E010', 'E011')")['n'] == 2
    status, body = emp.import_csv(w.hr, ok)
    assert status == 201 and body['imported'] == 0 and body['errors'][0]['message'] == 'emp_code E010 already exists; skipped'


def test_parse_csv_quotes_and_crlf():
    assert emp.parse_csv('a,b\r\n"x ""y""",z\n\n') == [['a', 'b'], ['x "y"', 'z']]


def test_audit_trail_for_self_and_hr(world):
    w = world
    emp.update_employee(w.hr, w.sita_id, {'phone': '9800'})
    assert emp.audit_events(w.sita, w.sita_id)[0]['action'] == 'update'
    with pytest.raises(ForbiddenError):
        emp.audit_events(w.peer, w.sita_id)
