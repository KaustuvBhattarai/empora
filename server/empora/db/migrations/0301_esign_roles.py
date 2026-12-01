"""
E-signatures: people who get a copy. signature_signer.role is 'sign' (signs and fills in their fields) or 'view' (gets
a copy: is told when the document is sent, can open it, and gets the signed copy when everyone has signed; never acts,
so stays pending and has no fields).

Add-only. Reversible.
"""
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.signature_signer ADD COLUMN role text DEFAULT 'sign' NOT NULL;
ALTER TABLE public.signature_signer ADD CONSTRAINT signature_signer_role_check
    CHECK ((role = ANY (ARRAY['sign'::text, 'view'::text])));
ALTER TABLE public.signature_signer ADD CONSTRAINT signature_signer_view_check
    CHECK (((role <> 'view'::text) OR ((status = 'pending'::text) AND (jsonb_array_length(placements) = 0))));
"""

REVERSE = """
ALTER TABLE public.signature_signer DROP CONSTRAINT signature_signer_view_check;
ALTER TABLE public.signature_signer DROP CONSTRAINT signature_signer_role_check;
ALTER TABLE public.signature_signer DROP COLUMN role;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0300_esign'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='signaturesigner', name='role', field=models.TextField(db_default='sign')),
            ],
        ),
    ]
