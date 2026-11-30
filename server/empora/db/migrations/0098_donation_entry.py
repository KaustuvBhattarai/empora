"""
Donations (PP-20, Rigo's Charity and Donation): donation_entry holds each donation of an employee (date, type, the
institution paid to, amount, receipt) with its review. A new table only: no company's numbers change until a donation
is approved.
"""
from django.db import migrations, models
from django.db.models.functions import Now

FORWARD = r"""
CREATE TABLE public.donation_entry (
    id uuid PRIMARY KEY DEFAULT uuidv7(),
    company_id uuid NOT NULL REFERENCES public.company(id),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    fiscal_year_start integer NOT NULL,
    donation_date date NOT NULL,
    kind text NOT NULL CHECK (kind IN ('exempt_entity', 'pm_relief_fund')),
    institution text NOT NULL CHECK (length(institution) BETWEEN 1 AND 200),
    amount numeric(12,2) NOT NULL CHECK (amount > 0),
    note text,
    file_id uuid,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    requested_by uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    reviewed_by uuid REFERENCES public.app_user(id),
    reviewed_at timestamptz,
    review_note text
);
CREATE INDEX donation_entry_employee_fy ON public.donation_entry (employee_id, fiscal_year_start);
CREATE INDEX donation_entry_company_fy ON public.donation_entry (company_id, fiscal_year_start);
"""

REVERSE = r"""
DROP TABLE public.donation_entry;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0097_medical_register'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='DonationEntry',
                    fields=[
                        ('id', models.UUIDField(primary_key=True, serialize=False,
                                                db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='+', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='donations', to='empora.employee')),
                        ('fiscal_year_start', models.IntegerField()),
                        ('donation_date', models.DateField()),
                        ('kind', models.TextField(choices=[('exempt_entity', 'Tax-exempt organisation'),
                                                           ('pm_relief_fund', 'PM Disaster Relief Fund')])),
                        ('institution', models.TextField()),
                        ('amount', models.DecimalField(max_digits=12, decimal_places=2)),
                        ('note', models.TextField(blank=True, null=True)),
                        ('file_id', models.UUIDField(blank=True, null=True)),
                        ('status', models.TextField(choices=[('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected')],
                                                    db_default='pending')),
                        ('requested_by', models.UUIDField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=Now())),
                        ('reviewed_by', models.ForeignKey(blank=True, null=True, db_column='reviewed_by', on_delete=models.DO_NOTHING,
                                                          related_name='+', to='empora.appuser')),
                        ('reviewed_at', models.DateTimeField(blank=True, null=True)),
                        ('review_note', models.TextField(blank=True, null=True)),
                    ],
                    options={'db_table': 'donation_entry'},
                ),
            ],
        ),
    ]
