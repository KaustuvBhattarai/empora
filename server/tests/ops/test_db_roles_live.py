"""
SEC-B-13 / SEC-C-08 (WP7), live. Runs only in the least-privileged roles proof (docs/security/DATABASE_ROLES.md,
"Proving it"): the suite connected as the runtime role, HAJIRI_TEST_FLUSH_DATABASE_URL the owner and
HAJIRI_TEST_GATEWAY_DATABASE_URL the gateway role. Every refusal checked here is PostgreSQL's, not the application's.
"""
import os
from urllib.parse import unquote, urlparse

import psycopg
import pytest
from django.db import DatabaseError, connection, transaction
from psycopg import errors

OWNER_URL = os.environ.get('HAJIRI_TEST_FLUSH_DATABASE_URL', '')
GATEWAY_URL = os.environ.get('HAJIRI_TEST_GATEWAY_DATABASE_URL', '')
pytestmark = pytest.mark.skipif(not (OWNER_URL and GATEWAY_URL), reason='the least-privileged roles proof only')


def refused(sql: str) -> bool:
    """Whether PostgreSQL refuses `sql` to the runtime role for lack of privilege (in a savepoint: the test goes on, and
    anything that did run is rolled back with the test)."""
    try:
        with transaction.atomic(), connection.cursor() as cur:
            cur.execute(sql)
    except DatabaseError as e:
        return isinstance(e.__cause__, errors.InsufficientPrivilege)
    return False


def gateway_refused(sql: str) -> bool:
    with psycopg.connect(GATEWAY_URL) as gw:
        try:
            gw.execute(sql)
        except errors.InsufficientPrivilege:
            return True
    return False


def one(sql: str):
    with connection.cursor() as cur:
        cur.execute(sql)
        return cur.fetchone()


def test_the_runtime_role_is_unprivileged_and_owns_nothing(db):
    assert one("SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls FROM pg_roles "
               "WHERE rolname = current_user") == (False,)
    assert one("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
               "WHERE n.nspname = 'public' AND c.relowner = (SELECT oid FROM pg_roles WHERE rolname = current_user)") == (0,)
    assert one("SELECT count(*) FROM pg_proc WHERE proowner = (SELECT oid FROM pg_roles WHERE rolname = current_user)") == (0,)


def test_the_runtime_role_cannot_change_the_schema_or_rewrite_history(db):
    for sql in ('TRUNCATE audit_log', 'TRUNCATE punch_event', 'TRUNCATE payroll_run',
                'ALTER TABLE audit_log DISABLE TRIGGER ALL', 'ALTER TABLE punch_event DISABLE TRIGGER ALL',
                'ALTER TABLE employee ADD COLUMN probe text', 'CREATE TABLE public.probe (id int)',
                'DROP FUNCTION public.hj_ensure_punch_partition(date)', 'CREATE INDEX probe ON employee (id)',
                'SET session_replication_role = replica',
                'UPDATE audit_log SET action = action WHERE false', 'DELETE FROM audit_log WHERE false',
                'UPDATE punch_event SET raw = raw WHERE false', 'DELETE FROM punch_event WHERE false',
                "DELETE FROM django_migrations WHERE app = 'probe'"):
        assert refused(sql), sql
    if one("SELECT count(*) FROM pg_proc WHERE proname = 'hj_audit_append'") != (0,):
        assert refused("INSERT INTO audit_log (action, table_name) VALUES ('probe', 'probe')")


def test_new_punch_partitions_are_append_only_for_the_runtime_role_too(db):
    name = one("SELECT public.hj_ensure_punch_partition('2035-03-01')")[0]   # DDL only through the owner's function
    assert name == 'punch_event_2035_03'
    assert refused(f'UPDATE {name} SET raw = raw WHERE false') and refused(f'DELETE FROM {name} WHERE false')
    gateway = unquote(urlparse(GATEWAY_URL).username)
    assert one(f"SELECT has_table_privilege(current_user, '{name}', 'INSERT'), "
               f"has_table_privilege(current_user, '{name}', 'UPDATE'), "
               f"has_table_privilege('{gateway}', '{name}', 'INSERT'), "
               f"has_table_privilege('{gateway}', '{name}', 'DELETE')") == (True, False, True, False)


def test_the_gateway_role_reads_no_user_salary_or_personal_data(db):
    for sql in ('SELECT 1 FROM app_user', 'SELECT 1 FROM session', 'SELECT 1 FROM company_membership',
                'SELECT 1 FROM user_recovery_code', 'SELECT 1 FROM notification_outbox', 'SELECT 1 FROM payslip',
                'SELECT 1 FROM salary_assignment', 'SELECT 1 FROM bank_file', 'SELECT 1 FROM grievance',
                'SELECT 1 FROM disciplinary_case', 'SELECT name_en FROM employee', 'SELECT pan_enc FROM employee',
                'SELECT ciphertext FROM biometric_template', 'SELECT * FROM attendance_day',
                'TRUNCATE punch_event', 'UPDATE punch_event SET raw = raw WHERE false',
                'DELETE FROM device WHERE false', 'UPDATE device SET status = status WHERE false',
                'UPDATE audit_log SET action = action WHERE false', 'CREATE TABLE public.probe (id int)'):
        assert gateway_refused(sql), sql
    for sql in ('SELECT id, company_id, status FROM employee LIMIT 1', 'SELECT serial_no FROM device LIMIT 1',
                'SELECT id, device_user_pin, key_version FROM biometric_template LIMIT 1',
                'SELECT employee_id, local_date, version, locked_at FROM attendance_day LIMIT 1'):
        assert not gateway_refused(sql), sql
