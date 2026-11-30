"""
The settlement review of an exit (EV-6), RigoHR's Separation Process steps Cashable Leaves, Loans & Advances and Pay
Calculation.

exit_settlement: one per exit. `revision` goes up with every change, so a final-settlement run calculated before a
change cannot be locked; `settled_run_id`/`settled_at` are set when that run is locked, and the review is then frozen.

exit_settlement_line: HR's decisions, one row each:
- leave: a leave type (leave_type_id) with the days the rules allow (default_days) and the days to pay (final_days);
- loan: a loan (loan_id) with what is outstanding (default_amount), what the run deducts (final_amount) and what is
  recovered outside payroll (outside_amount, closing the loan at the lock with the receipt on received_on);
- recovery: another amount to recover through the run (final_amount, description);
- payable: an item paid outside payroll (final_amount, description), printed on the statement;
- head: a pay head (component_code) set to final_amount instead of what the run calculates.
Each has a note. Reversible (both tables are dropped).
"""
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.exit_settlement (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    exit_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    revision integer DEFAULT 0 NOT NULL,
    note text,
    settled_run_id uuid,
    settled_at timestamp with time zone,
    updated_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT exit_settlement_pkey PRIMARY KEY (id),
    CONSTRAINT exit_settlement_exit_key UNIQUE (exit_id),
    CONSTRAINT exit_settlement_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT exit_settlement_exit_id_fkey FOREIGN KEY (exit_id) REFERENCES public.employee_exit(id),
    CONSTRAINT exit_settlement_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT exit_settlement_settled_run_id_fkey FOREIGN KEY (settled_run_id) REFERENCES public.payroll_run(id),
    CONSTRAINT exit_settlement_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.app_user(id)
);
CREATE INDEX exit_settlement_employee_idx ON public.exit_settlement USING btree (employee_id);

CREATE TABLE public.exit_settlement_line (
    id uuid DEFAULT uuidv7() NOT NULL,
    settlement_id uuid NOT NULL,
    kind text NOT NULL,
    leave_type_id uuid,
    loan_id uuid,
    component_code text,
    description text,
    default_days numeric(9,3),
    final_days numeric(9,3),
    default_amount numeric(14,2),
    final_amount numeric(14,2),
    outside_amount numeric(14,2),
    received_on date,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT exit_settlement_line_pkey PRIMARY KEY (id),
    CONSTRAINT exit_settlement_line_kind_check
        CHECK ((kind = ANY (ARRAY['leave'::text, 'loan'::text, 'recovery'::text, 'payable'::text, 'head'::text]))),
    CONSTRAINT exit_settlement_line_ref_check CHECK ((
        (kind = 'leave'::text AND leave_type_id IS NOT NULL) OR (kind = 'loan'::text AND loan_id IS NOT NULL)
        OR (kind = 'head'::text AND component_code IS NOT NULL)
        OR (kind = ANY (ARRAY['recovery'::text, 'payable'::text]) AND description IS NOT NULL AND final_amount IS NOT NULL))),
    CONSTRAINT exit_settlement_line_amounts_check CHECK ((
        (final_days IS NULL OR final_days >= 0) AND (outside_amount IS NULL OR outside_amount >= 0)
        AND (kind = 'head'::text OR final_amount IS NULL OR final_amount >= 0))),
    CONSTRAINT exit_settlement_line_settlement_id_fkey FOREIGN KEY (settlement_id) REFERENCES public.exit_settlement(id)
        ON DELETE CASCADE,
    CONSTRAINT exit_settlement_line_leave_type_id_fkey FOREIGN KEY (leave_type_id) REFERENCES public.leave_type(id),
    CONSTRAINT exit_settlement_line_loan_id_fkey FOREIGN KEY (loan_id) REFERENCES public.loan(id)
);
CREATE INDEX exit_settlement_line_settlement_idx ON public.exit_settlement_line USING btree (settlement_id);
CREATE UNIQUE INDEX exit_settlement_line_leave_once ON public.exit_settlement_line USING btree (settlement_id, leave_type_id)
    WHERE (kind = 'leave'::text);
CREATE UNIQUE INDEX exit_settlement_line_loan_once ON public.exit_settlement_line USING btree (settlement_id, loan_id)
    WHERE (kind = 'loan'::text);
CREATE UNIQUE INDEX exit_settlement_line_head_once ON public.exit_settlement_line USING btree (settlement_id, component_code)
    WHERE (kind = 'head'::text);
"""

REVERSE = """
DROP TABLE public.exit_settlement_line;
DROP TABLE public.exit_settlement;
"""

UUID7 = models.Func(function='uuidv7', output_field=models.UUIDField())


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0131_leave_encashment_caps'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='ExitSettlement',
                    fields=[
                        ('id', models.UUIDField(db_default=UUID7, primary_key=True, serialize=False)),
                        ('revision', models.IntegerField(db_default=0)),
                        ('note', models.TextField(blank=True, null=True)),
                        ('settled_at', models.DateTimeField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=models.functions.Now())),
                        ('updated_at', models.DateTimeField(db_default=models.functions.Now())),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='exit_settlements', to='empora.company')),
                        ('exit', models.OneToOneField(on_delete=models.DO_NOTHING, related_name='settlement', to='empora.employeeexit')),
                        ('employee', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='exit_settlements', to='empora.employee')),
                        ('settled_run', models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING,
                                                          related_name='exit_settlements', to='empora.payrollrun')),
                        ('updated_by', models.ForeignKey(blank=True, db_column='updated_by', null=True, on_delete=models.DO_NOTHING,
                                                         related_name='exit_settlements_as_updated_by', to='empora.appuser')),
                    ],
                    options={'db_table': 'exit_settlement'},
                ),
                migrations.CreateModel(
                    name='ExitSettlementLine',
                    fields=[
                        ('id', models.UUIDField(db_default=UUID7, primary_key=True, serialize=False)),
                        ('kind', models.TextField(choices=[('leave', 'Leave'), ('loan', 'Loan or advance'), ('recovery', 'Other recovery'),
                                                           ('payable', 'Payable outside payroll'), ('head', 'Pay head')])),
                        ('component_code', models.TextField(blank=True, null=True)),
                        ('description', models.TextField(blank=True, null=True)),
                        ('default_days', models.DecimalField(blank=True, decimal_places=3, max_digits=9, null=True)),
                        ('final_days', models.DecimalField(blank=True, decimal_places=3, max_digits=9, null=True)),
                        ('default_amount', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                        ('final_amount', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                        ('outside_amount', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                        ('received_on', models.DateField(blank=True, null=True)),
                        ('note', models.TextField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=models.functions.Now())),
                        ('settlement', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='lines', to='empora.exitsettlement')),
                        ('leave_type', models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING,
                                                         related_name='exit_settlement_lines', to='empora.leavetype')),
                        ('loan', models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING,
                                                   related_name='exit_settlement_lines', to='empora.loan')),
                    ],
                    options={'db_table': 'exit_settlement_line'},
                ),
            ],
        ),
    ]
