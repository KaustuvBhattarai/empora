"""
Overtime types, the rest of Rigo's form (PS-18), and Rigo's Automatic Overtime Rules:
* ot_type: Calculation (rate_method 'multiplier', the percentage of the hourly wage, or 'fixed', a fixed rate per
  hour), Constraints (minimum and maximum minutes a day, minutes not counted before the office start and after the
  office end, allowed on leave days) and Eligibility (levels, positions, worker categories; empty = everyone);
* ot_slip.auto_ot_type_id: the type an automatic rule gave the day's overtime;
* ot_auto_rule: on a kind of day (regular, holiday, festival holiday), overtime of a type after so many worked minutes.
  Used only when the company switches Automatic Overtime on (attendance.policy.automaticOvertime, off by default).

Add-only and reversible.
"""
import django.contrib.postgres.fields
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.ot_type
    ALTER COLUMN multiplier DROP NOT NULL,
    ADD COLUMN rate_method text DEFAULT 'multiplier' NOT NULL,
    ADD COLUMN fixed_rate numeric(12,2),
    ADD COLUMN min_day_min integer,
    ADD COLUMN max_day_min integer,
    ADD COLUMN exclude_before_min integer DEFAULT 0 NOT NULL,
    ADD COLUMN exclude_after_min integer DEFAULT 0 NOT NULL,
    ADD COLUMN allow_on_leave boolean DEFAULT true NOT NULL,
    ADD COLUMN eligible_levels text[] DEFAULT '{}'::text[] NOT NULL,
    ADD COLUMN eligible_designation_ids uuid[] DEFAULT '{}'::uuid[] NOT NULL,
    ADD COLUMN eligible_category_ids uuid[] DEFAULT '{}'::uuid[] NOT NULL,
    ADD CONSTRAINT ot_type_rate_check CHECK (((rate_method = 'multiplier'::text) AND (multiplier IS NOT NULL))
                                             OR ((rate_method = 'fixed'::text) AND (fixed_rate > (0)::numeric))),
    ADD CONSTRAINT ot_type_day_min_check CHECK (((min_day_min IS NULL) OR (min_day_min BETWEEN 0 AND 1440))
                                                AND ((max_day_min IS NULL) OR (max_day_min BETWEEN 1 AND 1440))
                                                AND ((min_day_min IS NULL) OR (max_day_min IS NULL) OR (min_day_min <= max_day_min))),
    ADD CONSTRAINT ot_type_exclude_check CHECK (((exclude_before_min BETWEEN 0 AND 240) AND (exclude_after_min BETWEEN 0 AND 240)));
ALTER TABLE public.ot_slip
    ADD COLUMN auto_ot_type_id uuid,
    ADD CONSTRAINT ot_slip_auto_ot_type_id_fkey FOREIGN KEY (auto_ot_type_id) REFERENCES public.ot_type(id);
CREATE TABLE public.ot_auto_rule (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    day_kind text NOT NULL,
    ot_type_id uuid NOT NULL,
    after_min integer NOT NULL,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ot_auto_rule_pkey PRIMARY KEY (id),
    CONSTRAINT ot_auto_rule_company_kind_key UNIQUE (company_id, day_kind),
    CONSTRAINT ot_auto_rule_kind_check CHECK ((day_kind = ANY (ARRAY['regular'::text, 'holiday'::text, 'festival'::text]))),
    CONSTRAINT ot_auto_rule_after_check CHECK ((after_min BETWEEN 0 AND 1440)),
    CONSTRAINT ot_auto_rule_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT ot_auto_rule_ot_type_id_fkey FOREIGN KEY (ot_type_id) REFERENCES public.ot_type(id),
    CONSTRAINT ot_auto_rule_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id)
);
"""

REVERSE = r"""
DROP TABLE public.ot_auto_rule;
ALTER TABLE public.ot_slip DROP COLUMN auto_ot_type_id;
UPDATE public.ot_type SET multiplier = 1.5 WHERE multiplier IS NULL;
ALTER TABLE public.ot_type
    DROP CONSTRAINT ot_type_rate_check, DROP CONSTRAINT ot_type_day_min_check, DROP CONSTRAINT ot_type_exclude_check,
    DROP COLUMN eligible_category_ids, DROP COLUMN eligible_designation_ids, DROP COLUMN eligible_levels,
    DROP COLUMN allow_on_leave, DROP COLUMN exclude_after_min, DROP COLUMN exclude_before_min, DROP COLUMN max_day_min,
    DROP COLUMN min_day_min, DROP COLUMN fixed_rate, DROP COLUMN rate_method,
    ALTER COLUMN multiplier SET NOT NULL;
"""

NOW = django.db.models.functions.datetime.Now
FK = django.db.models.deletion.DO_NOTHING
Array = django.contrib.postgres.fields.ArrayField


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0066_ot_type'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AlterField(model_name='ottype', name='multiplier',
                                      field=models.DecimalField(blank=True, decimal_places=2, max_digits=4, null=True)),
                migrations.AddField(model_name='ottype', name='rate_method',
                                    field=models.TextField(choices=[('multiplier', 'Percentage of the hourly wage'), ('fixed', 'Fixed rate per hour')], db_default='multiplier')),
                migrations.AddField(model_name='ottype', name='fixed_rate',
                                    field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True)),
                migrations.AddField(model_name='ottype', name='min_day_min', field=models.IntegerField(blank=True, null=True)),
                migrations.AddField(model_name='ottype', name='max_day_min', field=models.IntegerField(blank=True, null=True)),
                migrations.AddField(model_name='ottype', name='exclude_before_min', field=models.IntegerField(db_default=0)),
                migrations.AddField(model_name='ottype', name='exclude_after_min', field=models.IntegerField(db_default=0)),
                migrations.AddField(model_name='ottype', name='allow_on_leave', field=models.BooleanField(db_default=True)),
                migrations.AddField(model_name='ottype', name='eligible_levels',
                                    field=Array(base_field=models.TextField(), db_default=[], size=None)),
                migrations.AddField(model_name='ottype', name='eligible_designation_ids',
                                    field=Array(base_field=models.UUIDField(), db_default=[], size=None)),
                migrations.AddField(model_name='ottype', name='eligible_category_ids',
                                    field=Array(base_field=models.UUIDField(), db_default=[], size=None)),
                migrations.AddField(model_name='otslip', name='auto_ot_type',
                                    field=models.ForeignKey(blank=True, null=True, on_delete=FK, related_name='auto_slips',
                                                            to='empora.ottype')),
                migrations.CreateModel(
                    name='OtAutoRule',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('day_kind', models.TextField(choices=[('regular', 'Regular days'), ('holiday', 'Holidays'), ('festival', 'Festival holidays')])),
                        ('after_min', models.IntegerField()),
                        ('created_at', models.DateTimeField(db_default=NOW())),
                        ('updated_at', models.DateTimeField(db_default=NOW())),
                        ('company', models.ForeignKey(on_delete=FK, related_name='ot_auto_rules', to='empora.company')),
                        ('ot_type', models.ForeignKey(on_delete=FK, related_name='auto_rules', to='empora.ottype')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                    ],
                    options={'db_table': 'ot_auto_rule', 'unique_together': {('company', 'day_kind')}},
                ),
            ],
        ),
    ]
