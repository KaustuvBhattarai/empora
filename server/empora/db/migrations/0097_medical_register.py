"""
Medical tax credit register (PR-21, Rigo's Medical Tax Credit and its Details):
- medical_expense: each approved medical expense of an employee (date, amount, note, document), in its fiscal year;
- medical_credit_opening: the unused medical tax credit an employee brings into a fiscal year (the go-live balance, or a
  correction of the carry-forward worked out from the year before).
New tables only: no company's numbers change until HR records an expense or a balance.
"""
from django.db import migrations, models
from django.db.models.functions import Now

FORWARD = r"""
CREATE TABLE public.medical_expense (
    id uuid PRIMARY KEY DEFAULT uuidv7(),
    company_id uuid NOT NULL REFERENCES public.company(id),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    fiscal_year_start integer NOT NULL,
    expense_date date NOT NULL,
    amount numeric(12,2) NOT NULL CHECK (amount > 0),
    note text,
    file_id uuid,
    created_by uuid,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX medical_expense_employee_fy ON public.medical_expense (employee_id, fiscal_year_start);
CREATE INDEX medical_expense_company_fy ON public.medical_expense (company_id, fiscal_year_start);

CREATE TABLE public.medical_credit_opening (
    id uuid PRIMARY KEY DEFAULT uuidv7(),
    company_id uuid NOT NULL REFERENCES public.company(id),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    fiscal_year_start integer NOT NULL,
    balance numeric(12,2) NOT NULL CHECK (balance >= 0),
    note text,
    updated_by uuid,
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (employee_id, fiscal_year_start)
);
"""

REVERSE = r"""
DROP TABLE public.medical_credit_opening;
DROP TABLE public.medical_expense;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0096_retirement_options'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='MedicalExpense',
                    fields=[
                        ('id', models.UUIDField(primary_key=True, serialize=False, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))),
                        ('fiscal_year_start', models.IntegerField()),
                        ('expense_date', models.DateField()),
                        ('amount', models.DecimalField(decimal_places=2, max_digits=12)),
                        ('note', models.TextField(blank=True, null=True)),
                        ('file_id', models.UUIDField(blank=True, null=True)),
                        ('created_by', models.UUIDField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=Now())),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='+', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='medical_expenses', to='empora.employee')),
                    ],
                    options={'db_table': 'medical_expense'},
                ),
                migrations.CreateModel(
                    name='MedicalCreditOpening',
                    fields=[
                        ('id', models.UUIDField(primary_key=True, serialize=False, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))),
                        ('fiscal_year_start', models.IntegerField()),
                        ('balance', models.DecimalField(decimal_places=2, max_digits=12)),
                        ('note', models.TextField(blank=True, null=True)),
                        ('updated_by', models.UUIDField(blank=True, null=True)),
                        ('updated_at', models.DateTimeField(db_default=Now())),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='+', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='medical_credit_openings', to='empora.employee')),
                    ],
                    options={'db_table': 'medical_credit_opening', 'unique_together': {('employee', 'fiscal_year_start')}},
                ),
            ],
        ),
    ]
