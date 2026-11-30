"""
Bank transfer history (docs/rigo-parity/07-payroll-processing.md PP-26; Rigo's Fund Transfer History): each stored bank
file is a transfer batch with a category (Monthly salary or Expense claim), its rows and amount, and a status
(Processing until HR records the bank's answer: Success, Failed or Partial Transfer), with who recorded it, when and
why. No bank is connected yet (PR-24), so HR records the status by hand.

Files made before this keep a NULL rows and amount (their content is encrypted; nothing is decrypted here) and start
as Processing.

Reversible: going back drops the columns.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.bank_file
    ADD COLUMN category text NOT NULL DEFAULT 'salary' CHECK (category IN ('salary', 'expense')),
    ADD COLUMN rows integer,
    ADD COLUMN amount numeric(14,2),
    ADD COLUMN status text NOT NULL DEFAULT 'processing' CHECK (status IN ('processing', 'success', 'failed', 'partial')),
    ADD COLUMN status_note text,
    ADD COLUMN status_by uuid REFERENCES public.app_user(id),
    ADD COLUMN status_at timestamptz;
CREATE INDEX bank_file_history_idx ON public.bank_file (category, created_at);
"""

REVERSE = r"""
DROP INDEX IF EXISTS public.bank_file_history_idx;
ALTER TABLE public.bank_file DROP COLUMN category, DROP COLUMN rows, DROP COLUMN amount, DROP COLUMN status,
    DROP COLUMN status_note, DROP COLUMN status_by, DROP COLUMN status_at;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0122_component_retirement_fund'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='bankfile', name='category',
                                    field=models.TextField(choices=[('salary', 'Monthly salary'), ('expense', 'Expense claim')],
                                                           db_default='salary')),
                migrations.AddField(model_name='bankfile', name='rows', field=models.IntegerField(blank=True, null=True)),
                migrations.AddField(model_name='bankfile', name='amount',
                                    field=models.DecimalField(max_digits=14, decimal_places=2, blank=True, null=True)),
                migrations.AddField(model_name='bankfile', name='status',
                                    field=models.TextField(choices=[('processing', 'Processing'), ('success', 'Success'),
                                                                    ('failed', 'Failed'), ('partial', 'Partial Transfer')],
                                                           db_default='processing')),
                migrations.AddField(model_name='bankfile', name='status_note', field=models.TextField(blank=True, null=True)),
                migrations.AddField(model_name='bankfile', name='status_by',
                                    field=models.ForeignKey(blank=True, null=True, db_column='status_by', on_delete=models.DO_NOTHING,
                                                            related_name='bank_files_as_status_by', to='empora.appuser')),
                migrations.AddField(model_name='bankfile', name='status_at', field=models.DateTimeField(blank=True, null=True)),
            ],
        ),
    ]
