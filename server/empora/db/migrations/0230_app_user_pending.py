"""
Accounts made from employee records (AD-7, Rigo's RigoHR Users: Pending, then "Activate & Invite").

* app_user.status gains 'pending': an account made for an employee that nobody can sign in to until HR invites the
  person (resolve_session and every sign-in accept 'active' only).
* app_user.invited_at: when HR last sent the invitation (a set-password link by e-mail, or a sign-in PIN to print).
* app_user.password_changed_at: when the password was last chosen or reset (Rigo's "Last Password Change"); NULL for
  accounts whose password has not changed since this column was added.
* password_reset_token.purpose gains 'invite': the set-password link of an invitation (issued by HR, valid a day).

Schema only: no existing row changes, no company's settings change.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.app_user DROP CONSTRAINT app_user_status_check;
ALTER TABLE public.app_user ADD CONSTRAINT app_user_status_check
    CHECK ((status = ANY (ARRAY['active'::text, 'disabled'::text, 'pending'::text])));
ALTER TABLE public.app_user ADD COLUMN invited_at timestamp with time zone;
ALTER TABLE public.app_user ADD COLUMN password_changed_at timestamp with time zone;

ALTER TABLE public.password_reset_token DROP CONSTRAINT password_reset_token_purpose_check;
ALTER TABLE public.password_reset_token ADD CONSTRAINT password_reset_token_purpose_check
    CHECK ((purpose = ANY (ARRAY['self'::text, 'admin'::text, 'invite'::text])));
"""

REVERSE = r"""
UPDATE public.password_reset_token SET purpose = 'admin' WHERE purpose = 'invite';
ALTER TABLE public.password_reset_token DROP CONSTRAINT password_reset_token_purpose_check;
ALTER TABLE public.password_reset_token ADD CONSTRAINT password_reset_token_purpose_check
    CHECK ((purpose = ANY (ARRAY['self'::text, 'admin'::text])));

ALTER TABLE public.app_user DROP COLUMN password_changed_at;
ALTER TABLE public.app_user DROP COLUMN invited_at;
UPDATE public.app_user SET status = 'disabled' WHERE status = 'pending';
ALTER TABLE public.app_user DROP CONSTRAINT app_user_status_check;
ALTER TABLE public.app_user ADD CONSTRAINT app_user_status_check
    CHECK ((status = ANY (ARRAY['active'::text, 'disabled'::text])));
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0199_merge_2100'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AlterField(
                    model_name='appuser', name='status',
                    field=models.TextField(choices=[('active', 'Active'), ('disabled', 'Disabled'), ('pending', 'Pending')],
                                           db_default='active'),
                ),
                migrations.AddField(model_name='appuser', name='invited_at',
                                    field=models.DateTimeField(blank=True, null=True)),
                migrations.AddField(model_name='appuser', name='password_changed_at',
                                    field=models.DateTimeField(blank=True, null=True)),
                migrations.AlterField(
                    model_name='passwordresettoken', name='purpose',
                    field=models.TextField(choices=[
                        ('self', 'Asked for by the account holder (e-mailed link)'),
                        ('admin', 'Issued by HR or an administrator'),
                        ('invite', 'Invitation to a new account, sent by HR')]),
                ),
            ],
        ),
    ]
