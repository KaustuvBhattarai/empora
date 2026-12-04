"""
SEC-B-13 / SEC-C-08 (WP7) static and process tests for the least-privileged database roles: which URL each command
connects with, the Docker entrypoint's switch, and what the provisioning SQL grants. The live proof (the suite run as
the runtime role, the gateway role refused user data) is tests/ops/test_db_roles_live.py.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

from empora.db.management.commands.provision_db_roles import scram_verifier

REPO = Path(__file__).resolve().parents[3]
SERVER = REPO / 'server'
SQL = (REPO / 'infra' / 'db' / 'provision-roles.sql').read_text()
OWNER = 'postgres://own:o@db:5432/empora'
APP = 'postgres://app:a@db:5432/empora'
GW = 'postgres://gw:g@db:5432/empora'


def _user_for(command: str, **env) -> list[str]:
    code = ("import sys; sys.argv = ['manage.py', %r]; import django; django.setup(); from django.conf import settings as s;"
            " import os; print(s.DATABASES['default']['USER'], s.DATABASE_ROLE, 'MIGRATE_DATABASE_URL' in os.environ)" % command)
    base = {'PATH': os.environ['PATH'], 'DJANGO_SETTINGS_MODULE': 'config.settings', 'PASSWORD_PEPPER': 'p'}
    out = subprocess.run([sys.executable, '-c', code], cwd=SERVER, env={**base, **env}, capture_output=True, text=True,
                         timeout=120)
    assert out.returncode == 0, out.stderr
    return out.stdout.split()


def test_migrate_uses_the_owner_the_gateway_its_role_and_everything_else_the_runtime_role():
    env = {'DATABASE_URL': APP, 'MIGRATE_DATABASE_URL': OWNER, 'GATEWAY_DATABASE_URL': GW}
    assert _user_for('migrate', **env) == ['own', 'owner', 'True']
    assert _user_for('provision_db_roles', **env) == ['own', 'owner', 'True']
    assert _user_for('run_gateway', **env) == ['gw', 'gateway', 'False']
    assert _user_for('run_worker', **env) == ['app', 'runtime', 'False']        # the owner URL is dropped
    # Unset: the single DATABASE_URL does everything, as before.
    assert _user_for('migrate', DATABASE_URL=APP) == ['app', 'owner', 'False']
    assert _user_for('run_gateway', DATABASE_URL=APP) == ['app', 'gateway', 'False']


def test_only_the_owner_and_the_gateway_keep_the_gateway_url():
    """provision_db_roles (the owner) creates the gateway role from GATEWAY_DATABASE_URL, so it must still see it; a
    runtime process never does."""
    env = {'DATABASE_URL': APP, 'MIGRATE_DATABASE_URL': OWNER, 'GATEWAY_DATABASE_URL': GW}
    code = ("import sys; sys.argv = ['manage.py', %r]; import django; django.setup(); import os;"
            " print('GATEWAY_DATABASE_URL' in os.environ)")
    base = {'PATH': os.environ['PATH'], 'DJANGO_SETTINGS_MODULE': 'config.settings', 'PASSWORD_PEPPER': 'p'}
    seen = {}
    for command in ('provision_db_roles', 'migrate', 'run_gateway', 'run_worker', 'runserver'):
        out = subprocess.run([sys.executable, '-c', code % command], cwd=SERVER, env={**base, **env},
                             capture_output=True, text=True, timeout=120)
        assert out.returncode == 0, out.stderr
        seen[command] = out.stdout.split()[-1]
    assert seen == {'provision_db_roles': 'True', 'migrate': 'True', 'run_gateway': 'True', 'run_worker': 'False',
                    'runserver': 'False'}


def _entrypoint_env(tmp_path, **env) -> dict:
    base = {'PATH': os.environ['PATH'], 'EMPORA_SERVER_DIR': str(tmp_path), 'PASSWORD_PEPPER': 'p'}
    r = subprocess.run(['sh', str(REPO / 'infra' / 'docker' / 'entrypoint.sh'), 'env'], capture_output=True, text=True,
                       env={**base, **env}, timeout=30)
    assert r.returncode == 0, r.stderr
    return dict(line.split('=', 1) for line in r.stdout.splitlines() if '=' in line)


def test_the_docker_entrypoint_serves_as_the_runtime_role_once_its_password_is_set(tmp_path):
    compose = {'DATABASE_URL': OWNER, 'EMPORA_RUNTIME_DATABASE_URL': APP, 'EMPORA_GATEWAY_DATABASE_URL': GW}
    off = _entrypoint_env(tmp_path, **compose, EMPORA_APP_DB_PASSWORD='', EMPORA_GATEWAY_DB_PASSWORD='')
    assert off['DATABASE_URL'] == OWNER and 'MIGRATE_DATABASE_URL' not in off                # unchanged by default
    on = _entrypoint_env(tmp_path, **compose, EMPORA_APP_DB_PASSWORD='a', EMPORA_GATEWAY_DB_PASSWORD='g')
    assert on['DATABASE_URL'] == APP
    # A process other than web holds neither the owner's URL nor the role passwords.
    assert not {'MIGRATE_DATABASE_URL', 'GATEWAY_DATABASE_URL', 'EMPORA_APP_DB_PASSWORD',
                'EMPORA_RUNTIME_DATABASE_URL'} & set(on)
    text = (REPO / 'infra' / 'docker' / 'entrypoint.sh').read_text()
    web = text.split('  web)\n', 1)[1].split('\n    ;;\n', 1)[0]
    assert web.index('migrate --noinput') < web.index('provision_db_roles') < web.index('unset MIGRATE_DATABASE_URL') \
        < web.index('waitress')


def test_a_new_install_waits_for_the_database_as_the_owner_before_the_runtime_role_exists(tmp_path):
    """The runtime role is created after the migrations, so the web container's first wait must use the owner's URL,
    or a fresh install never starts. Other services wait as their own role (web has created it by then)."""
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    fake = bin_dir / 'python'
    fake.write_text('#!/bin/sh\necho "python DATABASE_URL=$DATABASE_URL $*"\n')
    fake.chmod(0o755)
    env = {'PATH': f'{bin_dir}:{os.environ["PATH"]}', 'EMPORA_SERVER_DIR': str(tmp_path), 'PASSWORD_PEPPER': 'p',
           'DATABASE_URL': OWNER, 'EMPORA_RUNTIME_DATABASE_URL': APP, 'EMPORA_GATEWAY_DATABASE_URL': GW,
           'EMPORA_APP_DB_PASSWORD': 'a', 'EMPORA_GATEWAY_DB_PASSWORD': 'g', 'COMPANY_CODE': 'none'}

    def calls(svc):
        r = subprocess.run(['sh', str(REPO / 'infra' / 'docker' / 'entrypoint.sh'), svc], capture_output=True,
                           text=True, env=env, timeout=30)
        return [line for line in r.stdout.splitlines() if line.startswith('python ')]

    web = calls('web')
    assert 'wait-db' in web[0] and f'DATABASE_URL={OWNER} ' in web[0]
    assert any('waitress' in c and f'DATABASE_URL={APP} ' in c for c in web)     # and still serves as the runtime role
    worker = calls('worker')
    assert 'wait-db' in worker[0] and f'DATABASE_URL={APP} ' in worker[0]
    gateway = calls('gateway')
    assert 'wait-db' in gateway[0] and f'DATABASE_URL={GW} ' in gateway[0]


def test_the_provisioning_sql_grants_the_runtime_role_dml_only_and_the_gateway_its_tables():
    assert 'NOSUPERUSER NOCREATEDB NOCREATEROLE' in SQL and 'owns objects' in SQL
    assert re.search(r"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO %I', app", SQL)
    assert "REVOKE TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA public FROM %I', app" in SQL
    assert "REVOKE INSERT, UPDATE, DELETE ON public.audit_log FROM %I', app" in SQL
    assert 'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES' in SQL
    gateway = SQL.split('-- 6. Gateway role', 1)[1].split('-- 7.', 1)[0]
    for table in ('app_user', 'salary', 'payslip', 'notification_outbox', 'company_membership'):
        assert table not in gateway
    assert 'ON public.audit_log' not in gateway and 'ON public.gateway_audit_event' in gateway
    assert "REVOKE INSERT, UPDATE, DELETE ON public.security_alert FROM %I', app" in SQL
    assert 'ciphertext' not in gateway.split('SELECT (id, employee_id, device_user_pin', 1)[1].split(')', 1)[0]
    assert 'TRUNCATE' not in SQL.split('GRANT', 1)[1].split('REVOKE TRUNCATE', 1)[0]
    assert 'CREATE EVENT TRIGGER hj_ddl_alert ON ddl_command_end' in SQL


def test_role_passwords_reach_postgres_only_as_scram_verifiers():
    v = scram_verifier('a-password')
    assert re.fullmatch(r'SCRAM-SHA-256\$4096:[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+', v)
    assert 'a-password' not in v and scram_verifier('a-password') != v                  # salted
    wrapper = (REPO / 'scripts' / 'provision-db-roles.sh').read_text()
    assert subprocess.run(['bash', '-n', str(REPO / 'scripts' / 'provision-db-roles.sh')]).returncode == 0
    assert '| "${PSQL[@]}" -f -' in wrapper                                               # over stdin, not argv


def test_check_deploy_explains_how_to_enable_the_roles(settings):
    from empora.core.checks import database_roles
    settings.DATABASE_SEPARATE_ROLES = {'owner': False, 'gateway': False}
    [w] = database_roles(None)
    assert w.id == 'empora.W013' and 'MIGRATE_DATABASE_URL' in w.msg and 'provision-db-roles.sh' in w.hint
    settings.DATABASE_SEPARATE_ROLES = {'owner': True, 'gateway': False}
    assert 'GATEWAY_DATABASE_URL' in database_roles(None)[0].msg
    settings.DATABASE_SEPARATE_ROLES = {'owner': True, 'gateway': True}
    assert database_roles(None) == []


def test_every_table_has_a_decision_about_the_runtime_role(db):
    """A table a later migration adds works at once (the owner's default privileges give the runtime role SELECT,
    INSERT, UPDATE and DELETE), but someone has to decide whether that is right: empora/db/privileges.py lists every
    table, in FULL or, narrower on purpose, in NARROWER. This names the tables nobody has decided about."""
    from empora.db.privileges import FULL, NARROWER, runtime_privileges
    from tests.support.sql import rows
    tables = [r['relname'] for r in rows(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relispartition")]
    undecided = sorted(t for t in tables if runtime_privileges(t) is None)
    assert not undecided, f'add to empora/db/privileges.py (FULL, or NARROWER with the reason): {undecided}'
    assert not FULL & NARROWER.keys()
    # A narrower decision is applied by the provisioning SQL, which therefore names every such table.
    assert [t for t in NARROWER if f'public.{t}' not in SQL] == []



def test_a_change_the_grants_refuse_reads_like_the_trigger():
    """With the roles on, PostgreSQL refuses a change to an append-only table on the runtime role's grants, before the
    table's trigger runs: the response says what the trigger says. Any other refused privilege (a missing grant, DDL as
    the runtime role) stays a server fault. The run as the runtime role exercises it against PostgreSQL
    (tests/web/test_deploy_hardening.py)."""
    from psycopg import errors as pg

    from empora.core.errors import ConflictError, error_body, from_db_error
    for table in ('audit_log', 'punch_event', 'salary_assignment_history', 'punch_signing_key'):
        got = from_db_error(pg.InsufficientPrivilege(f'permission denied for table {table}'))
        assert isinstance(got, ConflictError)
        assert error_body(got) == {'error': 'This record cannot be changed or deleted. Record a correction instead.'}
    for message in ('permission denied for table company', 'must be owner of table employee',
                    'permission denied for schema public'):
        assert from_db_error(pg.InsufficientPrivilege(message)) is None
