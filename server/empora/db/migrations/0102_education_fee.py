"""
Children's education fees and housing insurance for income tax (docs/rigo-parity/07-payroll-processing.md PP-4 and
09-payroll-reports.md PR-9; Income Tax Act 2058 Sch. 1 s.1(16A) and s.1(16B) as amended by Finance Act 2083).

- education_fee_entry: Rigo's Children Education Fee entry, one per child (a family record of the employee) and fiscal
  year, with its proofs and its state: an employee's request goes through the approvals inbox (request type
  education_fee), an entry HR makes is "Assigned" and counts at once. education_fee_payment: its payment lines.
- tax_declaration and tax_declaration_request get housing_premium (the private building insurance premium of the year).
- A tax.deductions version from 2026-07-17 (FY 2083/84) with housingInsuranceCap and educationFee is PROPOSED, pending a
  platform administrator's approval, as migration 0015 does; until it is approved neither deduction applies. A fresh
  install has no rule versions when this runs and gets nothing here (a platform administrator adds the version in
  Payroll setup > Tax & SSF rules).

Reversible: going back drops the tables and columns and deletes the proposal while it is still pending.
"""
from datetime import date

import django.contrib.postgres.fields
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models
from django.db.models import Q

FORWARD = """
CREATE TABLE public.education_fee_entry (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    family_id uuid NOT NULL,
    fiscal_year_start integer NOT NULL,
    note text,
    proof_file_ids uuid[] DEFAULT '{}'::uuid[] NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    assigned boolean DEFAULT false NOT NULL,
    workflow_instance_id uuid,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    decided_by uuid,
    decided_at timestamp with time zone,
    decision_note text,
    CONSTRAINT education_fee_entry_pkey PRIMARY KEY (id),
    CONSTRAINT education_fee_entry_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text, 'cancelled'::text]))),
    CONSTRAINT education_fee_entry_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT education_fee_entry_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT education_fee_entry_family_id_fkey FOREIGN KEY (family_id) REFERENCES public.employee_family(id),
    CONSTRAINT education_fee_entry_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id),
    CONSTRAINT education_fee_entry_decided_by_fkey FOREIGN KEY (decided_by) REFERENCES public.app_user(id)
);
CREATE INDEX education_fee_entry_company_fy_idx ON public.education_fee_entry USING btree (company_id, fiscal_year_start);
CREATE INDEX education_fee_entry_employee_idx ON public.education_fee_entry USING btree (employee_id, fiscal_year_start);

CREATE TABLE public.education_fee_payment (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    entry_id uuid NOT NULL,
    paid_on date NOT NULL,
    amount numeric(14,2) NOT NULL,
    CONSTRAINT education_fee_payment_pkey PRIMARY KEY (id),
    CONSTRAINT education_fee_payment_amount_check CHECK ((amount > (0)::numeric)),
    CONSTRAINT education_fee_payment_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT education_fee_payment_entry_id_fkey FOREIGN KEY (entry_id) REFERENCES public.education_fee_entry(id) ON DELETE CASCADE
);
CREATE INDEX education_fee_payment_entry_idx ON public.education_fee_payment USING btree (entry_id);

ALTER TABLE public.tax_declaration ADD COLUMN housing_premium numeric(14,2) DEFAULT 0 NOT NULL;
ALTER TABLE public.tax_declaration_request ADD COLUMN housing_premium numeric(14,2) DEFAULT 0 NOT NULL;
"""

REVERSE = """
ALTER TABLE public.tax_declaration_request DROP COLUMN housing_premium;
ALTER TABLE public.tax_declaration DROP COLUMN housing_premium;
DROP TABLE public.education_fee_payment;
DROP TABLE public.education_fee_entry;
"""

PROPOSED = ('Proposed by the upgrade (migration 0102; docs/rigo-parity PR-9 and PP-4), pending a platform administrator\'s '
            'approval. ')
FY_2083 = date(2026, 7, 17)
ADDED = {'housingInsuranceCap': '10000', 'educationFee': {'rate': '0.25', 'cap': '25000'}}
NOTE = ('Finance Act 2083 amending Income Tax Act 2058 Schedule 1: s.1(16A) private building insurance premium up to '
        'Rs 10,000 (was 5,000); new s.1(16B) children\'s education fees paid to resident institutions, 25% up to Rs 25,000 '
        'a year (docs/audit/07-nepal-compliance-calendar.md T7, T8; the same 25% and 25,000 are what RigoHR applies at '
        'Hulas). The cap is applied per employee, as RigoHR does; whether it is per child, and what counts as a fee, is for '
        'a tax professional to confirm. Every other value as in the version it builds on.')
SOURCE = 'https://lawcommission.gov.np/content/13588/economic-ann--2083/'


def forward(apps, schema_editor):
    RuleVersion = apps.get_model('empora', 'RuleVersion')
    AuditLog = apps.get_model('empora', 'AuditLog')
    versions = RuleVersion.objects.filter(jurisdiction='NP', rule_key='tax.deductions')
    if not versions.exists():
        return  # a fresh install
    # The newest version covering FY 2083/84, approved or still proposed (0015's donation cap): this one adds to it.
    base = (versions.filter(valid_from_ad__lte=FY_2083).filter(Q(valid_to_ad__isnull=True) | Q(valid_to_ad__gte=FY_2083))
            .order_by('-valid_from_ad', '-created_at').first())
    if base is None or not isinstance(base.value, dict) or 'educationFee' in base.value:
        return
    r = RuleVersion.objects.create(
        rule_key='tax.deductions', jurisdiction='NP', valid_from_ad=FY_2083, valid_from_bs='2083-04-01',
        value={**base.value, **ADDED}, source_url=SOURCE, note=PROPOSED + NOTE,
        # A version starting the same day wins by being newer; an earlier one is closed the day before on approval.
        supersedes_id=base.pk if base.valid_from_ad < FY_2083 else None)
    AuditLog.objects.create(actor_id=None, action='create', table_name='rule_version', row_id=str(r.pk), before=None,
                            after={'source': 'migration 0102', 'ruleKey': r.rule_key, 'validFromAd': FY_2083.isoformat(),
                                   'status': 'pending', 'why': 'Housing insurance and education fee deductions (PR-9)'},
                            prev_hash='', row_hash='')


def backward(apps, schema_editor):
    RuleVersion = apps.get_model('empora', 'RuleVersion')
    (RuleVersion.objects.filter(approved_at__isnull=True, created_by__isnull=True, note__startswith=PROPOSED,
                                rule_key='tax.deductions', valid_from_ad=FY_2083).delete())


_FK = django.db.models.deletion.DO_NOTHING


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0101_employee_pay_profile'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='EducationFeeEntry',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('fiscal_year_start', models.IntegerField()),
                        ('note', models.TextField(blank=True, null=True)),
                        ('proof_file_ids', django.contrib.postgres.fields.ArrayField(base_field=models.UUIDField(), db_default=[], size=None)),
                        ('status', models.TextField(choices=[('pending', 'Request'), ('approved', 'Approved'), ('rejected', 'Rejected'), ('cancelled', 'Cancelled')], db_default='pending')),
                        ('assigned', models.BooleanField(db_default=False)),
                        ('workflow_instance_id', models.UUIDField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('decided_at', models.DateTimeField(blank=True, null=True)),
                        ('decision_note', models.TextField(blank=True, null=True)),
                        ('company', models.ForeignKey(on_delete=_FK, related_name='education_fee_entries', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=_FK, related_name='education_fee_entries', to='empora.employee')),
                        ('family', models.ForeignKey(on_delete=_FK, related_name='education_fee_entries', to='empora.employeefamily')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=_FK, related_name='education_fee_entries_as_created_by', to='empora.appuser')),
                        ('decided_by', models.ForeignKey(blank=True, db_column='decided_by', null=True, on_delete=_FK, related_name='education_fee_entries_as_decided_by', to='empora.appuser')),
                    ],
                    options={'db_table': 'education_fee_entry'},
                ),
                migrations.CreateModel(
                    name='EducationFeePayment',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('paid_on', models.DateField()),
                        ('amount', models.DecimalField(decimal_places=2, max_digits=14)),
                        ('company', models.ForeignKey(on_delete=_FK, related_name='education_fee_payments', to='empora.company')),
                        ('entry', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='payments', to='empora.educationfeeentry')),
                    ],
                    options={'db_table': 'education_fee_payment'},
                ),
                migrations.AddField(
                    model_name='taxdeclaration', name='housing_premium',
                    field=models.DecimalField(db_default=0, decimal_places=2, max_digits=14),
                ),
                migrations.AddField(
                    model_name='taxdeclarationrequest', name='housing_premium',
                    field=models.DecimalField(db_default=0, decimal_places=2, max_digits=14),
                ),
            ],
        ),
        migrations.RunPython(forward, backward),
    ]
