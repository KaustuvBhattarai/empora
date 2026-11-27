"""
Employee master fields that group HR exports carry and the record had no place for: a second employee number, the
business unit, cluster and work location, the level (with the date it was reached) and a functional title, and the
national ID number (encrypted, like the other ID numbers) and the driving licence category.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.employee
    ADD COLUMN alt_code text,
    ADD COLUMN business_unit text,
    ADD COLUMN cluster text,
    ADD COLUMN work_location text,
    ADD COLUMN job_level text,
    ADD COLUMN job_level_since date,
    ADD COLUMN functional_title text,
    ADD COLUMN national_id_enc bytea,
    ADD COLUMN licence_category text;
"""

REVERSE = r"""
ALTER TABLE public.employee
    DROP COLUMN licence_category, DROP COLUMN national_id_enc, DROP COLUMN functional_title, DROP COLUMN job_level_since,
    DROP COLUMN job_level, DROP COLUMN work_location, DROP COLUMN cluster, DROP COLUMN business_unit, DROP COLUMN alt_code;
"""

_TEXT = ('alt_code', 'business_unit', 'cluster', 'work_location', 'job_level', 'functional_title', 'licence_category')


class Migration(migrations.Migration):

    dependencies = [
        ('hajiri', '0040_direct_contract_workers'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                *[migrations.AddField(model_name='employee', name=n, field=models.TextField(blank=True, null=True)) for n in _TEXT],
                migrations.AddField(model_name='employee', name='job_level_since', field=models.DateField(blank=True, null=True)),
                migrations.AddField(model_name='employee', name='national_id_enc', field=models.BinaryField(blank=True, null=True)),
            ],
        ),
    ]
