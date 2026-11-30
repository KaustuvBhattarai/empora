"""
Required document categories (docs/rigo-parity/03-core-hr-reports.md RP-11): a category every employee must have on
file, a column of the Document checklist (RigoHR's Employee Additional Documents). Add-only. Reversible.
"""
from django.db import migrations, models

FORWARD = "ALTER TABLE public.document_category ADD COLUMN required boolean NOT NULL DEFAULT false;"
REVERSE = "ALTER TABLE public.document_category DROP COLUMN required;"


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0075_family_details'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='documentcategory', name='required', field=models.BooleanField(db_default=False)),
            ],
        ),
    ]
