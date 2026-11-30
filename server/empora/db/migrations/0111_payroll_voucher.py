"""
The payroll voucher setting (docs/rigo-parity/08-payroll-setup.md PS-11), as Rigo's Voucher Setting: Account Groups,
Association and Employee Ledger Codes. The salary journal (PR-5) is built from it for locked runs.

* gl_account: an account of the company: code, name, kind (Pay = debit, Deduction = credit, Net Pay = balance) and
  level of detail (SUM Company, SUM Branch, SUM Department, SUM Cost Centre or Employee-wise).
* gl_mapping: which account a pay head or system line goes to. Heads are the company's salary components; the system
  lines are SST (the 1% part of TDS), NET_PAY (net salary) and <code>_PAYABLE, the credit side of an employer
  contribution (SSF_ER_PAYABLE: the employer's SSF share, owed to the fund).
* employee_ledger_code: an employee's sub-ledger code, for every Employee-wise account (no account) or for one.

Every company gets Rigo's voucher setting at Hulas as it is (Rigo's setting is tenant-wide): its 8 accounts and the
associations that have an Empora head. Gross Salary takes basic, dearness, house rent, other allowance, overtime,
festival allowance, leave encashment and the employer's SSF, PF and gratuity shares (Rigo maps SSF Contribution,
RF Contribution and Gratuity to it), plus any pay component named as one of Rigo's mapped heads (Site Allowance, Fuel
Allowance, ...). SSF Deduction takes the employee's and the employer's SSF (31% of basic, as Rigo's SSF Deduction).
Heads Rigo leaves unmapped (Food Allowances, Communication, Grade, Mess Expense, Advance, PENALTY, Retention Amount,
Dashain Allowances) stay unmapped. Reversible.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

ACCOUNTS = """(VALUES
    ('IEX131010', 'Gross Salary', 'pay', 'sum_branch'),
    ('CAS121014', 'Vehicle Scheme', 'deduction', 'employee'),
    ('CAS121010', 'Salary Advance', 'deduction', 'employee'),
    ('CLI141112', 'CIT', 'deduction', 'employee'),
    ('CLI141113', 'SSF Deduction', 'deduction', 'employee'),
    ('LA2061104', 'SST', 'deduction', 'employee'),
    ('CLI141313', 'TDS', 'deduction', 'employee'),
    ('CLI141111', 'Net Salary', 'net_pay', 'employee')) AS a(code, name, kind, detail)"""

BY_CODE = """(VALUES
    ('BASIC', 'IEX131010'), ('DA', 'IEX131010'), ('HRA', 'IEX131010'), ('ALLOWANCE', 'IEX131010'), ('OT', 'IEX131010'),
    ('FESTIVAL', 'IEX131010'), ('LEAVE_ENCASH', 'IEX131010'), ('SSF_ER', 'IEX131010'), ('PF_ER', 'IEX131010'),
    ('GRATUITY', 'IEX131010'), ('OYVS', 'CAS121014'), ('SALA', 'CAS121010'), ('CIT', 'CLI141112'),
    ('SSF_EE', 'CLI141113'), ('SSF_ER_PAYABLE', 'CLI141113'), ('SST', 'LA2061104'), ('TDS', 'CLI141313'),
    ('NET_PAY', 'CLI141111')) AS m(head, account)"""

BY_NAME = """(VALUES
    ('basic salary', 'IEX131010', 'pay'), ('ssf contribution', 'IEX131010', 'pay'),
    ('dearness allowance', 'IEX131010', 'pay'), ('rf contribution', 'IEX131010', 'pay'),
    ('other allowance', 'IEX131010', 'pay'), ('house rent allowance', 'IEX131010', 'pay'),
    ('site allowance', 'IEX131010', 'pay'), ('fuel allowance', 'IEX131010', 'pay'),
    ('dashain allowance', 'IEX131010', 'pay'), ('income adjustment', 'IEX131010', 'pay'),
    ('overtime', 'IEX131010', 'pay'), ('skilled manpower', 'IEX131010', 'pay'),
    ('social security fund', 'IEX131010', 'pay'), ('gratuity', 'IEX131010', 'pay'),
    ('fuel and maintenance', 'IEX131010', 'pay'), ('leave encashment', 'IEX131010', 'pay'),
    ('own your vehicle scheme', 'CAS121014', 'deduction'), ('salary advance deduction', 'CAS121010', 'deduction'),
    ('ssf deduction', 'CLI141113', 'deduction')) AS n(name, account, side)"""

FORWARD = f"""
CREATE TABLE public.gl_account (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    code text NOT NULL,
    name text NOT NULL,
    kind text NOT NULL,
    detail text NOT NULL,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT gl_account_pkey PRIMARY KEY (id),
    CONSTRAINT gl_account_company_code_key UNIQUE (company_id, code),
    CONSTRAINT gl_account_kind_check CHECK ((kind = ANY (ARRAY['pay'::text, 'deduction'::text, 'net_pay'::text]))),
    CONSTRAINT gl_account_detail_check CHECK ((detail = ANY (ARRAY['sum_company'::text, 'sum_branch'::text,
        'sum_department'::text, 'sum_cost_centre'::text, 'employee'::text]))),
    CONSTRAINT gl_account_code_check CHECK ((length(btrim(code)) >= 1)),
    CONSTRAINT gl_account_name_check CHECK ((length(btrim(name)) >= 1)),
    CONSTRAINT gl_account_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id)
);

CREATE TABLE public.gl_mapping (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    head text NOT NULL,
    account_id uuid NOT NULL,
    CONSTRAINT gl_mapping_pkey PRIMARY KEY (id),
    CONSTRAINT gl_mapping_company_head_key UNIQUE (company_id, head),
    CONSTRAINT gl_mapping_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT gl_mapping_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.gl_account(id)
);
CREATE INDEX gl_mapping_account_idx ON public.gl_mapping USING btree (account_id);

CREATE TABLE public.employee_ledger_code (
    id uuid DEFAULT uuidv7() NOT NULL,
    employee_id uuid NOT NULL,
    account_id uuid,
    code text NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT employee_ledger_code_pkey PRIMARY KEY (id),
    CONSTRAINT employee_ledger_code_code_check CHECK ((length(btrim(code)) >= 1)),
    CONSTRAINT employee_ledger_code_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT employee_ledger_code_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.gl_account(id)
        ON DELETE CASCADE
);
CREATE UNIQUE INDEX employee_ledger_code_every_account_key ON public.employee_ledger_code USING btree (employee_id)
    WHERE (account_id IS NULL);
CREATE UNIQUE INDEX employee_ledger_code_account_key ON public.employee_ledger_code USING btree (employee_id, account_id)
    WHERE (account_id IS NOT NULL);

INSERT INTO public.gl_account (company_id, code, name, kind, detail)
SELECT c.id, a.code, a.name, a.kind, a.detail FROM public.company c CROSS JOIN {ACCOUNTS}
ON CONFLICT (company_id, code) DO NOTHING;
INSERT INTO public.gl_mapping (company_id, head, account_id)
SELECT ga.company_id, m.head, ga.id FROM public.gl_account ga JOIN {BY_CODE} ON ga.code = m.account
ON CONFLICT (company_id, head) DO NOTHING;
INSERT INTO public.gl_mapping (company_id, head, account_id)
SELECT sc.company_id, sc.code, ga.id
  FROM public.salary_component sc
  JOIN {BY_NAME} ON lower(btrim(sc.name_en)) = n.name
       AND ((n.side = 'pay' AND sc.type = ANY (ARRAY['earning'::text, 'employer_contribution'::text]))
            OR (n.side = 'deduction' AND sc.type = 'deduction'))
  JOIN public.gl_account ga ON ga.company_id = sc.company_id AND ga.code = n.account
ON CONFLICT (company_id, head) DO NOTHING;
"""

REVERSE = """
DROP TABLE public.employee_ledger_code;
DROP TABLE public.gl_mapping;
DROP TABLE public.gl_account;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0110_loan_scheme'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='GlAccount',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('code', models.TextField()),
                        ('name', models.TextField()),
                        ('kind', models.TextField(choices=[('pay', 'Pay (debit)'), ('deduction', 'Deduction (credit)'), ('net_pay', 'Net Pay (balance)')])),
                        ('detail', models.TextField(choices=[('sum_company', 'SUM Company'), ('sum_branch', 'SUM Branch'), ('sum_department', 'SUM Department'), ('sum_cost_centre', 'SUM Cost Centre'), ('employee', 'Employee-wise')])),
                        ('note', models.TextField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='gl_accounts', to='empora.company')),
                    ],
                    options={
                        'db_table': 'gl_account',
                        'unique_together': {('company', 'code')},
                    },
                ),
                migrations.CreateModel(
                    name='GlMapping',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('head', models.TextField()),
                        ('account', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='mappings', to='empora.glaccount')),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='gl_mappings', to='empora.company')),
                    ],
                    options={
                        'db_table': 'gl_mapping',
                        'unique_together': {('company', 'head')},
                    },
                ),
                migrations.CreateModel(
                    name='EmployeeLedgerCode',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('code', models.TextField()),
                        ('updated_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('account', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='ledger_codes', to='empora.glaccount')),
                        ('employee', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='ledger_codes', to='empora.employee')),
                    ],
                    options={
                        'db_table': 'employee_ledger_code',
                    },
                ),
            ],
        ),
    ]
