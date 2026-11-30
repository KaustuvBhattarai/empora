"""
Create or re-provision the owner (support) account, from the deploy environment.

    EMPORA_OWNER_PASSWORD=... python manage.py seed_owner --email kaustuv@corevalley.ai

The owner role is above admin and reaches every company of the install, but is not an employee of any company and
never appears on a company's Users page (empora.core.auth). It can be created only here, never through the app, so an
engineer operating a deployment cannot grant it to themselves — but can always see it (`manage.py list_owners`,
docs/security/OWNER_ACCESS.md). The account is governed, not hidden: this command, the audit log and the docs all name it.

Idempotent. On first run it creates the account; on later runs it resets the password to the one in the environment and
makes sure the account is active and holds the owner role. It refuses to turn an existing non-owner account (an
employee's sign-in) into an owner. Two-step sign-in is required at first interactive sign-in and is set up then.

The password is read from EMPORA_OWNER_PASSWORD (or --password), never passed on the command line in a deploy, and is
not printed back. It should come from the deployment's secret store, the same way EMPORA_ADMIN_PASSWORD does.
"""
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Value
from django.db.models.functions import Lower, Now

from empora.core.audit import audit
from empora.core.auth import OWNER_ROLE, create_user, is_owner
from empora.core.crypto import hash_password, password_policy_error


class Command(BaseCommand):
    help = 'Create or re-provision the owner (support) account from EMPORA_OWNER_PASSWORD.'

    def add_arguments(self, parser):
        parser.add_argument('--email', default=os.environ.get('EMPORA_OWNER_EMAIL'))
        parser.add_argument('--password')
        parser.add_argument('--name', default='Owner (support)')

    def handle(self, *args, **o):
        from empora.db.models import AppUser

        email = (o.get('email') or '').strip().lower()
        password = o.get('password') or os.environ.get('EMPORA_OWNER_PASSWORD')
        if not email or not password:
            raise CommandError('--email (or EMPORA_OWNER_EMAIL) and EMPORA_OWNER_PASSWORD (or --password) are required')
        err = password_policy_error(password, context=(email, o['name']))
        if err:
            raise CommandError(err)

        with transaction.atomic():
            # Tenancy: across companies on purpose. The operator-only owner command finds the one sign-in by address.
            existing = AppUser.objects.select_for_update().filter(email=Lower(Value(email))).first()
            if existing is None:
                # No home company and no employee record: the account belongs to no company (empora.core.auth).
                u = create_user(company_id=None, email=email, name=o['name'], password=password,
                                roles=[OWNER_ROLE], must_change_password=False)
                audit('owner_provision', 'app_user', actor_id=None, row_id=u.id, after={'email': u.email, 'created': True})
                self.stdout.write(f'owner account {email} created ({u.id}); set up two-step sign-in at first sign-in')
                return
            if not is_owner(existing.roles):
                raise CommandError(
                    f'{email} already exists and is not an owner account; refusing to turn an existing sign-in into an '
                    'owner. Use a dedicated support address.')
            # Tenancy: the owner sign-in found above, and only it, is written.
            AppUser.objects.filter(pk=existing.pk).update(
                password_hash=hash_password(password), roles=[OWNER_ROLE], status=AppUser.Status.ACTIVE,
                company_id=None, employee_id=None, must_change_password=False, failed_logins=0, locked_until=None,
                password_expires_at=None)
            # Signing the owner out everywhere forces the new password to be used; two-step is left untouched.
            from empora.db.models import Session
            Session.objects.filter(user_id=existing.pk, revoked_at__isnull=True).update(revoked_at=Now())
            audit('owner_provision', 'app_user', actor_id=None, row_id=str(existing.pk), after={'email': email, 'passwordReset': True})
            self.stdout.write(f'owner account {email} re-provisioned ({existing.pk}); existing sessions signed out')
