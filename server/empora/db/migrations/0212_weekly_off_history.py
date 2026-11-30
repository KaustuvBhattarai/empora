"""
Weekly off by date (LV-15), as Rigo's Weekly Off Days and Employee Weekly Off: the company's weekly off weekdays from
a date, and per-employee weekdays from a date that win over the company's. Both keep their history, so changing
a weekly off from a date never changes the days before it.

New empty tables only: until a company sets a rule, every employee's own `weekly_off_days` decides as before. The
company's first rule is written (with the baseline for people whose own weekdays differ) by the application the first
time HR changes a weekly off, not here.
Reversible (the tables are dropped).
"""
import django.contrib.postgres.fields
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.company_weekly_off (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    effective_from date NOT NULL,
    days smallint[] NOT NULL,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid REFERENCES public.app_user(id),
    CONSTRAINT company_weekly_off_company_id_effective_from_key UNIQUE (company_id, effective_from),
    CONSTRAINT company_weekly_off_days_check CHECK (days <@ ARRAY[0,1,2,3,4,5,6]::smallint[])
);
CREATE TABLE public.employee_weekly_off (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    effective_from date NOT NULL,
    days smallint[] NOT NULL,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid REFERENCES public.app_user(id),
    CONSTRAINT employee_weekly_off_employee_id_effective_from_key UNIQUE (employee_id, effective_from),
    CONSTRAINT employee_weekly_off_days_check CHECK (days <@ ARRAY[0,1,2,3,4,5,6]::smallint[])
);
CREATE INDEX employee_weekly_off_company_idx ON public.employee_weekly_off (company_id, effective_from);
"""

REVERSE = """
DROP TABLE public.employee_weekly_off;
DROP TABLE public.company_weekly_off;
"""

_ID = models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)
_DAYS = django.contrib.postgres.fields.ArrayField(base_field=models.SmallIntegerField(), size=None)


def _fields(extra):
    return [
        ('id', _ID),
        ('effective_from', models.DateField()),
        ('days', _DAYS),
        ('note', models.TextField(blank=True, null=True)),
        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True,
                                         on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.appuser')),
    ] + extra


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0211_holiday_groups'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='CompanyWeeklyOff',
                    fields=_fields([('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING,
                                                                  related_name='weekly_offs', to='empora.company'))]),
                    options={'db_table': 'company_weekly_off', 'unique_together': {('company', 'effective_from')}},
                ),
                migrations.CreateModel(
                    name='EmployeeWeeklyOff',
                    fields=_fields([
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                      to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING,
                                                       related_name='weekly_off_history', to='empora.employee')),
                    ]),
                    options={'db_table': 'employee_weekly_off', 'unique_together': {('employee', 'effective_from')}},
                ),
            ],
        ),
    ]
