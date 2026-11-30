"""
Holiday groups and multi-day holidays (LV-7), as Rigo's Organization Holidays: a holiday can be for a group of branches
(or named employees), and one festival entered once can span several days.

* holiday_group (company, name, note) and holiday_group_member (a branch or an employee).
* holiday.series_id: the days of one festival share it (still one row per day).

New tables and a nullable column only: no holiday changes, and nothing is created for any company.
Reversible (the tables and the column are dropped).
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.holiday_group (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    name text NOT NULL,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid REFERENCES public.app_user(id),
    CONSTRAINT holiday_group_company_id_name_key UNIQUE (company_id, name)
);
CREATE TABLE public.holiday_group_member (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    group_id uuid NOT NULL REFERENCES public.holiday_group(id),
    branch_id uuid REFERENCES public.branch(id),
    employee_id uuid REFERENCES public.employee(id),
    CONSTRAINT holiday_group_member_one_check CHECK (((branch_id IS NOT NULL)::int + (employee_id IS NOT NULL)::int) = 1)
);
CREATE UNIQUE INDEX holiday_group_member_branch_key ON public.holiday_group_member (group_id, branch_id) WHERE branch_id IS NOT NULL;
CREATE UNIQUE INDEX holiday_group_member_employee_key ON public.holiday_group_member (group_id, employee_id) WHERE employee_id IS NOT NULL;
CREATE INDEX holiday_group_member_branch_idx ON public.holiday_group_member (branch_id) WHERE branch_id IS NOT NULL;
ALTER TABLE public.holiday ADD COLUMN IF NOT EXISTS series_id uuid;
CREATE INDEX holiday_series_idx ON public.holiday (series_id) WHERE series_id IS NOT NULL;
"""

REVERSE = """
DROP INDEX IF EXISTS public.holiday_series_idx;
ALTER TABLE public.holiday DROP COLUMN IF EXISTS series_id;
DROP TABLE public.holiday_group_member;
DROP TABLE public.holiday_group;
"""

_ID = models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0210_leave_type_setup_and_request_rules'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField('holiday', 'series_id', models.UUIDField(blank=True, null=True)),
                migrations.CreateModel(
                    name='HolidayGroup',
                    fields=[
                        ('id', _ID),
                        ('name', models.TextField()),
                        ('note', models.TextField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='holiday_groups',
                                                      to='empora.company')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True,
                                                         on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                         to='empora.appuser')),
                    ],
                    options={'db_table': 'holiday_group', 'unique_together': {('company', 'name')}},
                ),
                migrations.CreateModel(
                    name='HolidayGroupMember',
                    fields=[
                        ('id', _ID),
                        ('group', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='members',
                                                    to='empora.holidaygroup')),
                        ('branch', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                                                     related_name='+', to='empora.branch')),
                        ('employee', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                                                       related_name='+', to='empora.employee')),
                    ],
                    options={'db_table': 'holiday_group_member'},
                ),
            ],
        ),
    ]
