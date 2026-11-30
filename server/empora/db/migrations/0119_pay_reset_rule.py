"""
Reset income on transfer (docs/rigo-parity/08-payroll-setup.md PS-26), as Rigo's Reset Income Rule: per company and
event (Branch Transfer), the income heads stopped through an approval when the event applies.
"""
import django.contrib.postgres.fields
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.pay_reset_rule (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    event text NOT NULL,
    codes text[] DEFAULT '{}'::text[] NOT NULL,
    updated_by uuid REFERENCES public.app_user(id),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT pay_reset_rule_company_event_key UNIQUE (company_id, event),
    CONSTRAINT pay_reset_rule_event_check CHECK ((event = ANY (ARRAY['branch_transfer'::text])))
);
"""

REVERSE = """
DROP TABLE public.pay_reset_rule;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0118_salary_advance'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='PayResetRule',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True,
                                                serialize=False)),
                        ('event', models.TextField(choices=[('branch_transfer', 'Branch Transfer')])),
                        ('codes', django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), db_default=[], size=None)),
                        ('updated_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.company')),
                        ('updated_by', models.ForeignKey(blank=True, db_column='updated_by', null=True,
                                                         on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                         to='empora.appuser')),
                    ],
                    options={'db_table': 'pay_reset_rule', 'unique_together': {('company', 'event')}},
                ),
            ],
        ),
    ]
