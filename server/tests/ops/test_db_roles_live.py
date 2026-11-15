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
    for sql in ("INSERT INTO audit_log (action, table_name, prev_hash, row_hash) VALUES ('probe', 'probe', '', '')",
                "INSERT INTO security_alert (kind) VALUES ('probe')", 'DELETE FROM security_alert WHERE false',
                'UPDATE security_alert SET kind = kind WHERE false', 'DELETE FROM audit_chain_checkpoint WHERE false',
                "INSERT INTO audit_chain_checkpoint (kind, audit_id) VALUES ('accepted', 1)",
                # SEC-B-16: a signing key the runtime role could record would make punches it forged verify.
                "INSERT INTO punch_signing_key (key_id, public_key) VALUES ('probe', 'probe')",
                'UPDATE punch_signing_key SET public_key = public_key WHERE false',
                'DELETE FROM punch_signing_key WHERE false'):
        assert refused(sql), sql
    # What it may do instead: append through the owner's functions, add an alert, mark alerts notified.
    assert not refused("SELECT public.hj_security_alert('probe', '{}')")
    assert not refused('UPDATE security_alert SET notified_at = now() WHERE false')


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
                'UPDATE audit_log SET action = action WHERE false', 'CREATE TABLE public.probe (id int)',
                'SELECT 1 FROM audit_log', 'SELECT * FROM public.hj_audit_head()', 'SELECT 1 FROM security_alert',
                'SELECT action FROM gateway_audit_event', 'SELECT 1 FROM kiosk_ticket_use',
                'SELECT 1 FROM sign_in_pin', 'SELECT 1 FROM employee_badge', 'SELECT created_by FROM branch_device_user'):
        assert gateway_refused(sql), sql
    gateway = unquote(urlparse(GATEWAY_URL).username)
    assert one(f"SELECT has_table_privilege('{gateway}', 'punch_signing_key', 'INSERT'), "      # only the gateway records
               f"has_table_privilege('{gateway}', 'punch_signing_key', 'UPDATE'), "            # its key, once
               "has_table_privilege(current_user, 'punch_signing_key', 'INSERT')") == (True, False, False)
    for sql in ('SELECT id, company_id, status FROM employee LIMIT 1', 'SELECT serial_no FROM device LIMIT 1',
                'SELECT key_id, public_key FROM punch_signing_key LIMIT 1',
                'SELECT id, device_user_pin, key_version FROM biometric_template LIMIT 1',
                'SELECT employee_id, local_date, version, locked_at FROM attendance_day LIMIT 1',
                'SELECT branch_id, device_user_pin, valid, employee_id FROM branch_device_user LIMIT 1'):
        assert not gateway_refused(sql), sql


def test_ddl_by_the_owner_on_the_audit_tables_raises_an_alert(db):
    """The event triggers the provisioning script created as a superuser fire for the owner too, which cannot drop
    them. Checked inside a transaction that is rolled back."""
    with psycopg.connect(OWNER_URL) as owner:
        owner.execute('ALTER TABLE audit_log DISABLE TRIGGER audit_log_immutable')
        got = owner.execute("SELECT command_tag, object_identity, actor FROM security_alert WHERE kind = 'ddl' "
                            'ORDER BY id DESC LIMIT 1').fetchone()
        owner.rollback()
    assert got[:2] == ('ALTER TABLE', 'public.audit_log') and got[2] == unquote(urlparse(OWNER_URL).username)


def test_the_runtime_role_shows_no_privilege_drift(db):
    from hajiri.core.audit_chain import privilege_drift
    assert privilege_drift() == []


def test_every_table_grants_the_runtime_role_exactly_its_decision(db):
    """hajiri/db/privileges.py against the database: a table the runtime role cannot use as decided (a migration's
    table created by another role, a grant missing) or may do more with (a narrower table left at the default) is
    named."""
    from hajiri.db.privileges import runtime_privileges
    from tests.support.sql import rows
    got = rows("SELECT c.relname AS t, has_table_privilege(c.oid, 'SELECT') AS s, "
               "has_table_privilege(c.oid, 'INSERT') AS i, has_table_privilege(c.oid, 'UPDATE') AS u, "
               "has_table_privilege(c.oid, 'DELETE') AS d, has_table_privilege(c.oid, 'TRUNCATE') AS tr "
               "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
               "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relispartition ORDER BY 1")
    wrong = []
    for r in got:
        have = {p for p, ok in (('SELECT', r['s']), ('INSERT', r['i']), ('UPDATE', r['u']), ('DELETE', r['d']),
                                ('TRUNCATE', r['tr'])) if ok}
        want = runtime_privileges(r['t'])
        if want is not None and have != want:
            wrong.append((r['t'], sorted(have), sorted(want)))
    assert wrong == [], wrong

