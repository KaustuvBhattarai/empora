"""
Tax certificate income groups (PS-22, Rigo's Tax Certificate Income Groups): salary_component.certificate_group. Heads
in one group print as one line on the tax certificate; ungrouped heads print on their own (as before).
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.salary_component ADD COLUMN certificate_group text
    CHECK (certificate_group IS NULL OR length(certificate_group) BETWEEN 1 AND 80);
"""

REVERSE = r"""
ALTER TABLE public.salary_component DROP COLUMN certificate_group;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0099_deemed_income'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField('salarycomponent', 'certificate_group', models.TextField(blank=True, null=True)),
            ],
        ),
    ]
