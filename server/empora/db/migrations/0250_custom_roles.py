"""
Custom roles (docs/rigo-parity/10-admin.md AD-10, Rigo's RigoHR Roles):
- company_role: a role a company defines from the rights catalogue (empora.core.rights), active or disabled;
- company_role_member: who holds it. Its company is tied to the role's by a two-column foreign key, so a role of one
  company can never be held in another.

Add-only: no existing company gets a role, and every account keeps exactly the roles it has.
"""
import django.contrib.postgres.fields
from django.db import migrations, models
from django.db.models.functions import Now

FORWARD = r"""
CREATE TABLE public.company_role (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    name text NOT NULL,
    description text,
    rights text[] DEFAULT '{}'::text[] NOT NULL,
    status text DEFAULT 'active' NOT NULL,
    created_by uuid REFERENCES public.app_user(id) ON DELETE SET NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT company_role_name_check CHECK (length(btrim(name)) >= 1 AND length(name) <= 80),
    CONSTRAINT company_role_description_check CHECK (description IS NULL OR length(description) <= 500),
    CONSTRAINT company_role_status_check CHECK (status IN ('active', 'disabled')),
    CONSTRAINT company_role_rights_check CHECK (cardinality(rights) <= 50),
    CONSTRAINT company_role_company_id_id_key UNIQUE (company_id, id)
);
CREATE UNIQUE INDEX company_role_name_idx ON public.company_role (company_id, lower(btrim(name)));

CREATE TABLE public.company_role_member (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    role_id uuid NOT NULL,
    user_id uuid NOT NULL REFERENCES public.app_user(id) ON DELETE CASCADE,
    assigned_by uuid REFERENCES public.app_user(id) ON DELETE SET NULL,
    assigned_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT company_role_member_role_fkey FOREIGN KEY (company_id, role_id)
        REFERENCES public.company_role (company_id, id) ON DELETE CASCADE,
    CONSTRAINT company_role_member_role_id_user_id_key UNIQUE (role_id, user_id)
);
CREATE INDEX company_role_member_user ON public.company_role_member (user_id, company_id);
CREATE INDEX company_role_member_company ON public.company_role_member (company_id);
"""

REVERSE = r"""
DROP TABLE public.company_role_member;
DROP TABLE public.company_role;
"""


def _id():
    return models.UUIDField(primary_key=True, serialize=False,
                            db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0199_merge_2100'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='CompanyRole',
                    fields=[
                        ('id', _id()),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='+', to='empora.company')),
                        ('name', models.TextField()),
                        ('description', models.TextField(blank=True, null=True)),
                        ('rights', django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), db_default=[],
                                                                             size=None)),
                        ('status', models.TextField(choices=[('active', 'Active'), ('disabled', 'Disabled')],
                                                    db_default='active')),
                        ('created_by', models.ForeignKey(blank=True, null=True, db_column='created_by',
                                                         on_delete=models.DO_NOTHING, related_name='+', to='empora.appuser')),
                        ('created_at', models.DateTimeField(db_default=Now())),
                        ('updated_at', models.DateTimeField(db_default=Now())),
                    ],
                    options={'db_table': 'company_role'},
                ),
                migrations.CreateModel(
                    name='CompanyRoleMember',
                    fields=[
                        ('id', _id()),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='+', to='empora.company')),
                        ('role', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='members',
                                                   to='empora.companyrole')),
                        ('user', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='+', to='empora.appuser')),
                        ('assigned_by', models.ForeignKey(blank=True, null=True, db_column='assigned_by',
                                                          on_delete=models.DO_NOTHING, related_name='+',
                                                          to='empora.appuser')),
                        ('assigned_at', models.DateTimeField(db_default=Now())),
                    ],
                    options={'db_table': 'company_role_member', 'unique_together': {('role', 'user')}},
                ),
            ],
        ),
    ]
