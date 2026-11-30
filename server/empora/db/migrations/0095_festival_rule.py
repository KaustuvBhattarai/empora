"""
Festival allowance rules (PS-4), as Rigo's Festival income form has them: a rate of the base heads, the payment month
and eligibility date, how the service is counted (days of service up to the eligibility date, Rigo's way and HKU's
setting; or months in the fiscal year, Labour Act s.37(3)), full after N days, divided by N days, excluded under N days,
unpaid days deducted, people leaving before the eligibility date excluded, the worker categories, and whether it is
paid with the salary or separately.
"""
from django.contrib.postgres.fields import ArrayField
from django.db import migrations, models
from django.db.models.functions import Now

FORWARD = r"""
CREATE TABLE public.festival_rule (
    id uuid PRIMARY KEY DEFAULT uuidv7(),
    company_id uuid NOT NULL REFERENCES public.company(id),
    code text NOT NULL CHECK (code ~ '^[A-Z][A-Z0-9_]{1,30}$'),
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    base_codes text[] NOT NULL DEFAULT ARRAY['BASIC']::text[],
    rate numeric(7,4) NOT NULL DEFAULT 1 CHECK (rate > 0 AND rate <= 10),
    bs_month smallint NOT NULL CHECK (bs_month BETWEEN 1 AND 12),
    eligibility_day smallint NOT NULL DEFAULT 1 CHECK (eligibility_day BETWEEN 1 AND 32),
    counting text NOT NULL DEFAULT 'service_days' CHECK (counting IN ('service_days', 'fy_months')),
    full_after_days integer NOT NULL DEFAULT 365 CHECK (full_after_days BETWEEN 1 AND 3660),
    divisor_days integer NOT NULL DEFAULT 365 CHECK (divisor_days BETWEEN 1 AND 3660),
    min_days integer NOT NULL DEFAULT 0 CHECK (min_days >= 0),
    deduct_unpaid boolean NOT NULL DEFAULT false,
    exclude_leaving_before boolean NOT NULL DEFAULT true,
    category_ids uuid[] NOT NULL DEFAULT ARRAY[]::uuid[],
    pay_mode text NOT NULL DEFAULT 'separate' CHECK (pay_mode IN ('with_salary', 'separate')),
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, code)
);
"""

REVERSE = r"""
DROP TABLE public.festival_rule;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0094_sst_component'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='FestivalRule',
                    fields=[
                        ('id', models.UUIDField(primary_key=True, serialize=False,
                                                db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='festival_rules', to='empora.company')),
                        ('code', models.TextField()),
                        ('name', models.TextField()),
                        ('base_codes', ArrayField(models.TextField(), db_default=['BASIC'])),
                        ('rate', models.DecimalField(max_digits=7, decimal_places=4, db_default=1)),
                        ('bs_month', models.SmallIntegerField()),
                        ('eligibility_day', models.SmallIntegerField(db_default=1)),
                        ('counting', models.TextField(choices=[('service_days', 'Days of service'), ('fy_months', 'Months in the fiscal year')],
                                                      db_default='service_days')),
                        ('full_after_days', models.IntegerField(db_default=365)),
                        ('divisor_days', models.IntegerField(db_default=365)),
                        ('min_days', models.IntegerField(db_default=0)),
                        ('deduct_unpaid', models.BooleanField(db_default=False)),
                        ('exclude_leaving_before', models.BooleanField(db_default=True)),
                        ('category_ids', ArrayField(models.UUIDField(), db_default=[])),
                        ('pay_mode', models.TextField(choices=[('with_salary', 'With the salary'), ('separate', 'Paid separately')],
                                                      db_default='separate')),
                        ('active', models.BooleanField(db_default=True)),
                        ('created_at', models.DateTimeField(db_default=Now())),
                    ],
                    options={'db_table': 'festival_rule', 'unique_together': {('company', 'code')}},
                ),
            ],
        ),
    ]
