"""
Expense claim bank batches (docs/rigo-parity/07-payroll-processing.md PP-26; Rigo's Fund Transfer History, category
Expense claim): a bank file can be made from approved expense claims waiting to be paid, outside any pay run.

- bank_file.company_id: the company of a batch that has no pay run (an expense batch). A salary batch keeps its run
  (and its run's company); a batch has a run or a company.
- expense_payout.bank_file_id: the expense batch that paid the payout.

Existing rows keep their values: the new columns start empty and nothing is filled in.

Reversible while no expense batch exists: going back drops the columns and makes the run required again.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.bank_file
    ADD COLUMN company_id uuid REFERENCES public.company(id),
    ALTER COLUMN run_id DROP NOT NULL,
    ADD CONSTRAINT bank_file_run_or_company CHECK (run_id IS NOT NULL OR company_id IS NOT NULL);
CREATE INDEX bank_file_company_idx ON public.bank_file (company_id) WHERE company_id IS NOT NULL;
ALTER TABLE public.expense_payout ADD COLUMN bank_file_id uuid REFERENCES public.bank_file(id);
CREATE INDEX expense_payout_bank_file_idx ON public.expense_payout (bank_file_id) WHERE bank_file_id IS NOT NULL;
"""

REVERSE = r"""
DROP INDEX IF EXISTS public.expense_payout_bank_file_idx;
ALTER TABLE public.expense_payout DROP COLUMN bank_file_id;
DROP INDEX IF EXISTS public.bank_file_company_idx;
ALTER TABLE public.bank_file DROP CONSTRAINT bank_file_run_or_company, DROP COLUMN company_id, ALTER COLUMN run_id SET NOT NULL;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0260_festival_rule_deductions'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AlterField(model_name='bankfile', name='run',
                                      field=models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING,
                                                              related_name='bank_files', to='empora.payrollrun')),
                migrations.AddField(model_name='bankfile', name='company',
                                    field=models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING, related_name='+',
                                                            to='empora.company')),
                migrations.AddField(model_name='expensepayout', name='bank_file',
                                    field=models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING,
                                                            related_name='expense_payouts', to='empora.bankfile')),
            ],
        ),
    ]
