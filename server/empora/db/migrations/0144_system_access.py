"""
System access register, as Rigo's Systems and Access (docs/rigo-parity/02-core-hr-events.md EV-28): systems with an
owner who approves access, their roles, access groups (roles granted together), and each access change for an
employee (give or remove), which waits for the owner. One change waits per person, system and role at a time.
"""
import django.contrib.postgres.fields
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.access_system (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    name text NOT NULL,
    description text,
    owner_user_id uuid REFERENCES public.app_user(id),
    active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT access_system_name_check CHECK (((length(name) >= 1) AND (length(name) <= 120))),
    CONSTRAINT access_system_description_check CHECK ((length(description) <= 2000))
);
CREATE UNIQUE INDEX access_system_name_idx ON public.access_system (company_id, lower(name));

CREATE TABLE public.access_system_role (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    system_id uuid NOT NULL REFERENCES public.access_system(id),
    name text NOT NULL,
    description text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT access_system_role_name_check CHECK (((length(name) >= 1) AND (length(name) <= 80))),
    CONSTRAINT access_system_role_description_check CHECK ((length(description) <= 2000))
);
CREATE UNIQUE INDEX access_system_role_name_idx ON public.access_system_role (system_id, lower(name));

CREATE TABLE public.access_group (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    name text NOT NULL,
    description text,
    role_ids uuid[] DEFAULT '{}'::uuid[] NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT access_group_name_check CHECK (((length(name) >= 1) AND (length(name) <= 80))),
    CONSTRAINT access_group_description_check CHECK ((length(description) <= 2000)),
    CONSTRAINT access_group_role_ids_check CHECK ((cardinality(role_ids) <= 100))
);
CREATE UNIQUE INDEX access_group_name_idx ON public.access_group (company_id, lower(name));

CREATE TABLE public.employee_access (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    system_id uuid NOT NULL REFERENCES public.access_system(id),
    role_id uuid REFERENCES public.access_system_role(id),
    group_id uuid REFERENCES public.access_group(id) ON DELETE SET NULL,
    action text NOT NULL,
    status text DEFAULT 'pending' NOT NULL,
    reason text,
    requested_by_id uuid REFERENCES public.app_user(id),
    decided_by_id uuid REFERENCES public.app_user(id),
    decided_at timestamp with time zone,
    decision_note text,
    workflow_instance_id uuid REFERENCES public.workflow_instance(id),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT employee_access_action_check CHECK ((action = ANY (ARRAY['grant'::text, 'revoke'::text]))),
    CONSTRAINT employee_access_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text,
                                                                         'cancelled'::text]))),
    CONSTRAINT employee_access_reason_check CHECK ((length(reason) <= 1000)),
    CONSTRAINT employee_access_note_check CHECK ((length(decision_note) <= 1000)),
    CONSTRAINT employee_access_decided_check CHECK (((status = 'pending'::text) = (decided_at IS NULL)))
);
CREATE INDEX employee_access_employee_idx ON public.employee_access (employee_id, system_id);
CREATE INDEX employee_access_system_idx ON public.employee_access (system_id, status);
CREATE UNIQUE INDEX employee_access_pending_idx ON public.employee_access
    (employee_id, system_id, COALESCE(role_id, '00000000-0000-0000-0000-000000000000'::uuid)) WHERE (status = 'pending'::text);
"""

REVERSE = """
DROP TABLE public.employee_access;
DROP TABLE public.access_group;
DROP TABLE public.access_system_role;
DROP TABLE public.access_system;
"""


def _id():
    return ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True,
                                   serialize=False))


def _fk(to, null=False):
    return models.ForeignKey(blank=null, null=null, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to=to)


def _now():
    return models.DateTimeField(db_default=django.db.models.functions.datetime.Now())


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0143_organization_resources'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='AccessSystem',
                    fields=[
                        _id(),
                        ('name', models.TextField()),
                        ('description', models.TextField(blank=True, null=True)),
                        ('active', models.BooleanField(db_default=True)),
                        ('created_at', _now()),
                        ('updated_at', _now()),
                        ('company', _fk('empora.company')),
                        ('owner_user', _fk('empora.appuser', null=True)),
                    ],
                    options={'db_table': 'access_system'},
                ),
                migrations.CreateModel(
                    name='AccessSystemRole',
                    fields=[
                        _id(),
                        ('name', models.TextField()),
                        ('description', models.TextField(blank=True, null=True)),
                        ('created_at', _now()),
                        ('company', _fk('empora.company')),
                        ('system', _fk('empora.accesssystem')),
                    ],
                    options={'db_table': 'access_system_role'},
                ),
                migrations.CreateModel(
                    name='AccessGroup',
                    fields=[
                        _id(),
                        ('name', models.TextField()),
                        ('description', models.TextField(blank=True, null=True)),
                        ('role_ids', django.contrib.postgres.fields.ArrayField(base_field=models.UUIDField(), db_default=[],
                                                                               size=None)),
                        ('created_at', _now()),
                        ('company', _fk('empora.company')),
                    ],
                    options={'db_table': 'access_group'},
                ),
                migrations.CreateModel(
                    name='EmployeeAccess',
                    fields=[
                        _id(),
                        ('action', models.TextField(choices=[('grant', 'Give access'), ('revoke', 'Remove access')])),
                        ('status', models.TextField(choices=[('pending', 'Waiting'), ('approved', 'Approved'), ('rejected', 'Rejected'),
                                                             ('cancelled', 'Cancelled')], db_default='pending')),
                        ('reason', models.TextField(blank=True, null=True)),
                        ('decided_at', models.DateTimeField(blank=True, null=True)),
                        ('decision_note', models.TextField(blank=True, null=True)),
                        ('created_at', _now()),
                        ('company', _fk('empora.company')),
                        ('employee', _fk('empora.employee')),
                        ('system', _fk('empora.accesssystem')),
                        ('role', _fk('empora.accesssystemrole', null=True)),
                        ('group', _fk('empora.accessgroup', null=True)),
                        ('requested_by', _fk('empora.appuser', null=True)),
                        ('decided_by', _fk('empora.appuser', null=True)),
                        ('workflow_instance', _fk('empora.workflowinstance', null=True)),
                    ],
                    options={'db_table': 'employee_access'},
                ),
            ],
        ),
    ]
