"""
The TRUNCATE guard's maintenance switch follows the rename to Empora: hj_forbid_truncate() (migration 0019) now lets a
TRUNCATE through when `empora.maintenance_truncate` is on for the transaction, in place of `hajiri.maintenance_truncate`.
The rest of the function is as it was. Going back restores the old setting's name.
"""
from django.db import migrations

FUNCTION = """
CREATE OR REPLACE FUNCTION public.hj_forbid_truncate() RETURNS trigger LANGUAGE plpgsql
    AS $$
BEGIN
  IF current_setting('{name}.maintenance_truncate', true) = 'on' THEN
    RETURN NULL;
  END IF;
  RAISE EXCEPTION '% is append-only; TRUNCATE is not allowed', TG_TABLE_NAME;
END $$;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0044_hot_path_indexes'),
    ]

    operations = [
        migrations.RunSQL(FUNCTION.format(name='empora'), reverse_sql=FUNCTION.format(name='hajiri')),
    ]
