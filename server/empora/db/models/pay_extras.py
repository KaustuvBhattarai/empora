"""
Pay records beside the salary structure, as Rigo keeps them (docs/rigo-parity/07-payroll-processing.md):
- Additional SSF (PP-3): a voluntary monthly amount an employee pays into SSF on top of the 11%, from a BS month, and
  the employee's requests to start or change it.
- Accounts & Tax (PS-13, docs/rigo-parity/08-payroll-setup.md): the employee's pay and tax fields as Rigo holds them.
- Children's education fees (PP-4): an entry per child and fiscal year with its payment lines, for the income tax
  deduction (Sch. 1 s.1(16B)).
"""
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models.functions import Now

from .base import CompanyQuerySet

__all__ = ['EducationFeeEntry', 'EducationFeePayment', 'EmployeePayProfile', 'SsfAdditional', 'SsfAdditionalRequest']


class SsfAdditionalRequest(models.Model):
    """An employee's request to start, change or stop (amount 0) their additional SSF from a BS month."""
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'
        CANCELLED = 'cancelled', 'Cancelled'

    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='ssf_additional_requests')
    employee = models.ForeignKey('empora.Employee', models.DO_NOTHING, related_name='ssf_additional_requests')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    from_bs_year = models.SmallIntegerField()
    from_bs_month = models.SmallIntegerField()
    note = models.TextField(blank=True, null=True)
    status = models.TextField(choices=Status, db_default='pending')
    workflow_instance_id = models.UUIDField(blank=True, null=True)
    created_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='ssf_additional_requests_as_created_by',
                                   db_column='created_by', blank=True, null=True)
    created_at = models.DateTimeField(db_default=Now())
    decided_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='ssf_additional_requests_as_decided_by',
                                   db_column='decided_by', blank=True, null=True)
    decided_at = models.DateTimeField(blank=True, null=True)
    decision_note = models.TextField(blank=True, null=True)

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'ssf_additional_request'

    def __str__(self):
        return f'SsfAdditionalRequest {self.id}'


class SsfAdditional(models.Model):
    """A monthly additional SSF amount from a BS month until a later month (open-ended when to_* is null)."""
    class State(models.TextChoices):
        ACTIVE = 'active', 'Active'
        STOPPED = 'stopped', 'Stopped'

    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='ssf_additionals')
    employee = models.ForeignKey('empora.Employee', models.DO_NOTHING, related_name='ssf_additionals')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    from_bs_year = models.SmallIntegerField()
    from_bs_month = models.SmallIntegerField()
    to_bs_year = models.SmallIntegerField(blank=True, null=True)
    to_bs_month = models.SmallIntegerField(blank=True, null=True)
    state = models.TextField(choices=State, db_default='active')
    request = models.ForeignKey(SsfAdditionalRequest, models.DO_NOTHING, related_name='ssf_additionals', blank=True, null=True)
    note = models.TextField(blank=True, null=True)
    created_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='ssf_additionals_as_created_by',
                                   db_column='created_by', blank=True, null=True)
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'ssf_additional'

    def __str__(self):
        return f'SsfAdditional {self.id}'


class EmployeePayProfile(models.Model):
    """
    Rigo's Accounts & Tax fields for one employee. Three-way flags: None is blank (never set in Rigo), kept apart from
    an explicit No. No row: every field blank, and pay follows the employee record.
    - tax_status ("Tax paid as"): the tax band used for the employee; blank follows marital status.
    - pay_through: bank deposit (blank means bank), cash or cheque; people paid in cash or by cheque need no bank account.
    - no_salary ("Do not calculate salary"): Yes leaves the employee out of pay runs.
    - fixed_tax_rate, local_employee, no_tax, other_income, gratuity_no and the CIT, SSF and PF enrolment flags are
      held as Rigo shows them.
    """
    class TaxStatus(models.TextChoices):
        SINGLE = 'single', 'Single'
        COUPLE = 'couple', 'Couple'

    class PayThrough(models.TextChoices):
        BANK = 'bank', 'Bank deposit'
        CASH = 'cash', 'Cash'
        CHEQUE = 'cheque', 'Cheque'

    employee = models.OneToOneField('empora.Employee', models.DO_NOTHING, primary_key=True, related_name='pay_profile')
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='employee_pay_profiles')
    tax_status = models.TextField(choices=TaxStatus, blank=True, null=True)
    pay_through = models.TextField(choices=PayThrough, blank=True, null=True)
    fixed_tax_rate = models.DecimalField(max_digits=5, decimal_places=2, blank=True, null=True)
    local_employee = models.BooleanField(blank=True, null=True)
    no_tax = models.BooleanField(blank=True, null=True)
    no_salary = models.BooleanField(blank=True, null=True)
    other_income = models.BooleanField(blank=True, null=True)
    gratuity_no = models.TextField(blank=True, null=True)
    cit_enabled = models.BooleanField(blank=True, null=True)
    ssf_enabled = models.BooleanField(blank=True, null=True)
    pf_enabled = models.BooleanField(blank=True, null=True)
    bank2_code = models.TextField(blank=True, null=True)
    bank2_branch = models.TextField(blank=True, null=True)
    bank2_account_enc = models.BinaryField(blank=True, null=True)
    bank2_account_last4 = models.TextField(blank=True, null=True)
    updated_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='employee_pay_profiles_as_updated_by',
                                   db_column='updated_by', blank=True, null=True)
    updated_at = models.DateTimeField(db_default=Now())

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'employee_pay_profile'

    def __str__(self):
        return f'EmployeePayProfile {self.employee_id}'


class EducationFeeEntry(models.Model):
    """
    Rigo's Children Education Fee entry: fees paid for one child (a family record) in a fiscal year, with proofs.
    pending: the employee's request in the approvals inbox (Rigo: Request, or Recommended after the first step);
    approved counts for tax; assigned: HR made it, approved at once (Rigo: Assigned).
    """
    class Status(models.TextChoices):
        PENDING = 'pending', 'Request'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'
        CANCELLED = 'cancelled', 'Cancelled'

    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='education_fee_entries')
    employee = models.ForeignKey('empora.Employee', models.DO_NOTHING, related_name='education_fee_entries')
    family = models.ForeignKey('empora.EmployeeFamily', models.DO_NOTHING, related_name='education_fee_entries')
    fiscal_year_start = models.IntegerField()
    note = models.TextField(blank=True, null=True)
    proof_file_ids = ArrayField(models.UUIDField(), db_default=[])
    status = models.TextField(choices=Status, db_default='pending')
    assigned = models.BooleanField(db_default=False)
    workflow_instance_id = models.UUIDField(blank=True, null=True)
    created_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='education_fee_entries_as_created_by',
                                   db_column='created_by', blank=True, null=True)
    created_at = models.DateTimeField(db_default=Now())
    decided_by = models.ForeignKey('empora.AppUser', models.DO_NOTHING, related_name='education_fee_entries_as_decided_by',
                                   db_column='decided_by', blank=True, null=True)
    decided_at = models.DateTimeField(blank=True, null=True)
    decision_note = models.TextField(blank=True, null=True)

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'education_fee_entry'

    def __str__(self):
        return f'EducationFeeEntry {self.id}'


class EducationFeePayment(models.Model):
    """One payment line of an education fee entry."""
    id = models.UUIDField(primary_key=True, db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))
    company = models.ForeignKey('empora.Company', models.DO_NOTHING, related_name='education_fee_payments')
    entry = models.ForeignKey(EducationFeeEntry, models.CASCADE, related_name='payments')
    paid_on = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)

    company_scope = 'company'
    objects = CompanyQuerySet.as_manager()

    class Meta:
        db_table = 'education_fee_payment'

    def __str__(self):
        return f'EducationFeePayment {self.id}'
