"""
Stored bank files (docs/rigo-parity/09-payroll-reports.md PR-4): a salary transfer file holds full account numbers,
so it is kept encrypted with the field cipher (content_enc, AAD bank_file:<run id>:<checksum>; listed in
empora/core/encrypted_columns.py for key rotation) instead of as plain text. The table was never written to, so the
plain-text column only loses its NOT NULL; nothing is copied.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.bank_file ADD COLUMN content_enc bytea, ALTER COLUMN content DROP NOT NULL;
CREATE INDEX bank_file_run_idx ON public.bank_file (run_id, created_at);
"""

REVERSE = r"""
DROP INDEX IF EXISTS public.bank_file_run_idx;
DELETE FROM public.bank_file WHERE content IS NULL;
ALTER TABLE public.bank_file DROP COLUMN content_enc, ALTER COLUMN content SET NOT NULL;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0046_placeholder_sign_in_domain'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AlterField(model_name='bankfile', name='content', field=models.TextField(blank=True, null=True)),
                migrations.AddField(model_name='bankfile', name='content_enc', field=models.BinaryField(blank=True, null=True)),
            ],
        ),
    ]
