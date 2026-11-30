"""
Apply infra/db/provision-roles.sql (SEC-B-13) over the owner connection (MIGRATE_DATABASE_URL), with the role names
taken from the configured URLs: the owner from MIGRATE_DATABASE_URL, the runtime role from DATABASE_URL and the gateway
role from GATEWAY_DATABASE_URL. The Docker entrypoint runs it after `migrate`, where the owner is the container's
superuser; on other installs use scripts/provision-db-roles.sh as a PostgreSQL superuser.

    manage.py provision_db_roles                 grants, default privileges, ownership and DDL alerts (idempotent)
    manage.py provision_db_roles --create-roles  also create a missing runtime or gateway role with the password in its
                                                 URL (sent as a SCRAM verifier, never in clear); existing roles and
                                                 their passwords are left alone
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

SQL = Path(settings.BASE_DIR).parent / 'infra' / 'db' / 'provision-roles.sql'


def scram_verifier(password: str, iterations: int = 4096) -> str:
    """The SCRAM-SHA-256 verifier PostgreSQL stores for a password (RFC 7677), so the password never reaches the server
    or its logs in clear."""
    salt = os.urandom(16)
    salted = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
    client = hmac.new(salted, b'Client Key', hashlib.sha256).digest()
    server = hmac.new(salted, b'Server Key', hashlib.sha256).digest()
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return f'SCRAM-SHA-256${iterations}:{b64(salt)}${b64(hashlib.sha256(client).digest())}:{b64(server)}'


def _user(url: str) -> tuple[str, str]:
    u = urlparse(url)
    return unquote(u.username or ''), unquote(u.password or '')


class Command(BaseCommand):
    help = 'Apply the least-privileged role grants (infra/db/provision-roles.sql) over the owner connection.'

    def add_arguments(self, parser):
        parser.add_argument('--create-roles', action='store_true', help='Create a missing runtime or gateway role.')

    def handle(self, *args, **o):
        if settings.DATABASE_ROLE != 'owner' or not os.environ.get('MIGRATE_DATABASE_URL'):
            raise CommandError('MIGRATE_DATABASE_URL (the owner role) is not set: nothing to provision')
        owner = connection.settings_dict['USER']
        runtime, runtime_pw = _user(os.environ.get('DATABASE_URL', ''))
        gateway, gateway_pw = _user(os.environ.get('GATEWAY_DATABASE_URL', ''))
        if not runtime or runtime == owner:
            raise CommandError('DATABASE_URL must name the runtime role, a different role from the owner')
        for name in filter(None, (owner, runtime, gateway)):
            if not re.fullmatch(r'[a-z_][a-z0-9_]{0,62}', name):
                raise CommandError(f'role names are lower-case letters, digits and _ only, not {name!r}')
        with connection.cursor() as cur:
            if o['create_roles']:
                for name, pw in ((runtime, runtime_pw), (gateway, gateway_pw)):
                    if not name:
                        continue
                    cur.execute('SELECT 1 FROM pg_roles WHERE rolname = %s', [name])
                    if cur.fetchone():
                        continue
                    if not pw:
                        raise CommandError(f'no password for the new role {name} in its URL')
                    cur.execute(f'CREATE ROLE "{name}" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION '
                                'NOBYPASSRLS NOINHERIT PASSWORD %s', [scram_verifier(pw)])
                    self.stdout.write(f'created role {name}')
            cur.execute("SELECT set_config('empora.owner_role', %s, false), set_config('empora.runtime_role', %s, false), "
                        "set_config('empora.gateway_role', %s, false)", [owner, runtime, gateway])
            cur.execute(SQL.read_text())
        self.stdout.write(self.style.SUCCESS(f'roles provisioned: owner {owner}, runtime {runtime}'
                                             + (f', gateway {gateway}' if gateway else '')))
