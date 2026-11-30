"""
Family members as RigoHR's profile Family and Nominee forms keep them (docs/rigo-parity/03-core-hr-reports.md RP-12):
nationality, whether the member is covered by health insurance, and an address with the shape of the employee's
addresses (province, district, municipality, ward, street), filled in for nominees. Add-only. Reversible.
"""
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.employee_family
    ADD COLUMN nationality text,
    ADD COLUMN health_insurance boolean NOT NULL DEFAULT false,
    ADD COLUMN address jsonb;
"""

REVERSE = """
ALTER TABLE public.employee_family DROP COLUMN address, DROP COLUMN health_insurance, DROP COLUMN nationality;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0070_time_request_lines'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='employeefamily', name='nationality',
                                    field=models.TextField(blank=True, null=True)),
                migrations.AddField(model_name='employeefamily', name='health_insurance',
                                    field=models.BooleanField(db_default=False)),
                migrations.AddField(model_name='employeefamily', name='address',
                                    field=models.JSONField(blank=True, null=True)),
            ],
        ),
    ]
