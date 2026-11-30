"""
Family members as RigoHR's profile Family and Nominee forms keep them (docs/rigo-parity/03-core-hr-reports.md RP-12):
nationality, whether the member is eligible for health insurance, and a nominee's address with the shape of the
employee's addresses (province, district, municipality, ward, street).

CH-10's 0083 adds the same three columns with the same names and types. Each is added only if it is not there yet, so
the two migrations apply in either order; for the same reason going back leaves them in place (the other migration may
own them). Add-only.
"""
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.employee_family
    ADD COLUMN IF NOT EXISTS nationality text,
    ADD COLUMN IF NOT EXISTS insurance_eligible boolean DEFAULT false NOT NULL,
    ADD COLUMN IF NOT EXISTS nominee_address jsonb;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0070_time_request_lines'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, migrations.RunSQL.noop)],
            state_operations=[
                migrations.AddField(model_name='employeefamily', name='nationality',
                                    field=models.TextField(blank=True, null=True)),
                migrations.AddField(model_name='employeefamily', name='insurance_eligible',
                                    field=models.BooleanField(db_default=False)),
                migrations.AddField(model_name='employeefamily', name='nominee_address',
                                    field=models.JSONField(blank=True, null=True)),
            ],
        ),
    ]
