"""
Leave type setup and request rules, as Rigo's Leave Types and Rules form holds them (LV-4, LV-8).

* active, short_name, disabled_at, disabled_by: a type can be disabled (kept, with its history) and has a short name
  (AL, SL...). Every existing type stays active.
* max_days_ahead, max_days_back: how far ahead and back a request may start (days); empty = no limit, as before.
* min_days: the least days per request (0 = none). The most days per request is the existing max_consecutive_days.
* reason_required: off for every existing type, as before. employees_can_request and allow_on_holidays: on, as before.
* applies_to_categories: worker categories the type is for; empty = everyone, as before.

No company's data changes. Reversible (the columns are dropped).
"""
import django.contrib.postgres.fields
import django.db.models.deletion
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.leave_type
    ADD COLUMN IF NOT EXISTS active boolean DEFAULT true NOT NULL,
    ADD COLUMN IF NOT EXISTS short_name text,
    ADD COLUMN IF NOT EXISTS disabled_at timestamp with time zone,
    ADD COLUMN IF NOT EXISTS disabled_by uuid REFERENCES public.app_user(id),
    ADD COLUMN IF NOT EXISTS max_days_ahead integer,
    ADD COLUMN IF NOT EXISTS max_days_back integer,
    ADD COLUMN IF NOT EXISTS min_days numeric(6,2) DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS reason_required boolean DEFAULT false NOT NULL,
    ADD COLUMN IF NOT EXISTS employees_can_request boolean DEFAULT true NOT NULL,
    ADD COLUMN IF NOT EXISTS allow_on_holidays boolean DEFAULT true NOT NULL,
    ADD COLUMN IF NOT EXISTS applies_to_categories uuid[] DEFAULT '{}'::uuid[] NOT NULL;
DO $$ BEGIN
    ALTER TABLE public.leave_type ADD CONSTRAINT leave_type_request_window_check
        CHECK ((max_days_ahead IS NULL OR max_days_ahead >= 0) AND (max_days_back IS NULL OR max_days_back >= 0) AND min_days >= 0);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
"""

REVERSE = r"""
ALTER TABLE public.leave_type DROP CONSTRAINT IF EXISTS leave_type_request_window_check;
ALTER TABLE public.leave_type DROP COLUMN IF EXISTS applies_to_categories, DROP COLUMN IF EXISTS allow_on_holidays,
    DROP COLUMN IF EXISTS employees_can_request, DROP COLUMN IF EXISTS reason_required, DROP COLUMN IF EXISTS min_days,
    DROP COLUMN IF EXISTS max_days_back, DROP COLUMN IF EXISTS max_days_ahead, DROP COLUMN IF EXISTS disabled_by,
    DROP COLUMN IF EXISTS disabled_at, DROP COLUMN IF EXISTS short_name, DROP COLUMN IF EXISTS active;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0199_merge_2100'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField('leavetype', 'active', models.BooleanField(db_default=True)),
                migrations.AddField('leavetype', 'short_name', models.TextField(blank=True, null=True)),
                migrations.AddField('leavetype', 'disabled_at', models.DateTimeField(blank=True, null=True)),
                migrations.AddField('leavetype', 'disabled_by', models.ForeignKey(
                    blank=True, db_column='disabled_by', null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                    related_name='+', to='empora.appuser')),
                migrations.AddField('leavetype', 'max_days_ahead', models.IntegerField(blank=True, null=True)),
                migrations.AddField('leavetype', 'max_days_back', models.IntegerField(blank=True, null=True)),
                migrations.AddField('leavetype', 'min_days', models.DecimalField(decimal_places=2, max_digits=6, db_default=0)),
                migrations.AddField('leavetype', 'reason_required', models.BooleanField(db_default=False)),
                migrations.AddField('leavetype', 'employees_can_request', models.BooleanField(db_default=True)),
                migrations.AddField('leavetype', 'allow_on_holidays', models.BooleanField(db_default=True)),
                migrations.AddField('leavetype', 'applies_to_categories',
                                    django.contrib.postgres.fields.ArrayField(base_field=models.UUIDField(), db_default=[], size=None)),
            ],
        ),
    ]
