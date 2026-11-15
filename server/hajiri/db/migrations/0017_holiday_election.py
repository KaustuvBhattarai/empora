"""
Optional holidays apply per employee (B10, audit 07 section 2.2 H4 and section 6 item 2).

holiday_election: an employee's choice to take an optional holiday, by holiday or by observance code (which carries
over to later years). Before this, optional holidays were never applied to anyone (attendance/repo.py filtered
optional=False). The database allows one active election per employee and holiday (or observance), and every row
names exactly one of the two. Withdrawn elections stay (withdrawn_at).

No data changes: no election exists yet, so no attendance day changes until someone elects a holiday.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = [
    """ALTER TABLE public.holiday_election ADD CONSTRAINT holiday_election_target
         CHECK (((holiday_id IS NULL) <> (observance IS NULL)))""",
    """ALTER TABLE public.holiday_election ADD CONSTRAINT holiday_election_observance_check
         CHECK ((observance IS NULL) OR (observance ~ '^[a-z0-9_:-]{1,60}$'))""",
    """ALTER TABLE public.holiday_election ADD CONSTRAINT holiday_election_withdrawn
         CHECK ((withdrawn_at IS NOT NULL) OR (withdrawn_by IS NULL))""",
    """CREATE UNIQUE INDEX holiday_election_active_holiday ON public.holiday_election (employee_id, holiday_id)
         WHERE withdrawn_at IS NULL AND holiday_id IS NOT NULL""",
    """CREATE UNIQUE INDEX holiday_election_active_observance ON public.holiday_election (employee_id, observance)
         WHERE withdrawn_at IS NULL AND observance IS NOT NULL""",
]

BACKWARD = [
    'DROP INDEX IF EXISTS public.holiday_election_active_observance',
    'DROP INDEX IF EXISTS public.holiday_election_active_holiday',
    'ALTER TABLE public.holiday_election DROP CONSTRAINT IF EXISTS holiday_election_withdrawn',
    'ALTER TABLE public.holiday_election DROP CONSTRAINT IF EXISTS holiday_election_observance_check',
    'ALTER TABLE public.holiday_election DROP CONSTRAINT IF EXISTS holiday_election_target',
]


class Migration(migrations.Migration):

    dependencies = [
        ('hajiri', '0016_salary_structure_name_ne'),
    ]

    operations = [
        migrations.CreateModel(
            name='HolidayElection',
            fields=[
                ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                ('observance', models.TextField(blank=True, null=True)),
                ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('withdrawn_at', models.DateTimeField(blank=True, null=True)),
                ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='holiday_elections', to='hajiri.company')),
                ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='holiday_elections_as_created_by', to='hajiri.appuser')),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='holiday_elections', to='hajiri.employee')),
                ('holiday', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='holiday_elections', to='hajiri.holiday')),
                ('withdrawn_by', models.ForeignKey(blank=True, db_column='withdrawn_by', null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='holiday_elections_as_withdrawn_by', to='hajiri.appuser')),
            ],
            options={
                'db_table': 'holiday_election',
            },
        ),
        migrations.RunSQL(FORWARD, BACKWARD),
    ]
