"""
Branch manager and department head appointments (docs/rigo-parity 01 CH-8; Rigo's Employee Events and Approval ›
Assignment).

* head_assignment: one appointment of an employee as the head of a branch or of a unit (department, team), Regular or
  Acting, from a start date to an optional end date, with the reason, letter number, an attached letter and a note. It
  is requested, then approved or rejected through the approval chain; an approved one is completed (its end recorded,
  again through the chain) or cancelled. completion_end and completion_note hold a completion that waits for approval;
  completion_ref is the approval's object id, new for each completion request (one object holds one approval, and a
  rejected completion can be asked again).
* Approved and completed appointments of one kind never overlap for one branch or unit (two exclusion constraints).
* Today's heads (branch.head_employee, org_unit.head_employee) become approved regular appointments from the day the
  branch or unit was created, so the history starts where the record does.

branch.head_employee and org_unit.head_employee stay the columns everything reads (hj_manages, hj_is_head, the head
approver kinds); the application writes them from the appointment in force (acting before regular).

Add-only and reversible.
"""
from django.contrib.postgres.fields import DateRangeField
from django.db import migrations, models

FORWARD = r"""
CREATE TABLE public.head_assignment (
    id uuid PRIMARY KEY DEFAULT uuidv7(),
    company_id uuid NOT NULL REFERENCES public.company(id),
    branch_id uuid REFERENCES public.branch(id),
    org_unit_id uuid REFERENCES public.org_unit(id),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    kind text NOT NULL CHECK (kind IN ('regular', 'acting')),
    reason text CHECK (length(reason) <= 500),
    valid daterange NOT NULL CHECK (NOT isempty(valid) AND NOT lower_inf(valid)),
    letter_no text CHECK (length(letter_no) <= 60),
    file_id uuid REFERENCES public.stored_file(id) ON DELETE SET NULL,
    note text CHECK (length(note) <= 2000),
    status text NOT NULL DEFAULT 'requested'
        CHECK (status IN ('requested', 'approved', 'rejected', 'completed', 'cancelled')),
    completion_end date,
    completion_note text CHECK (length(completion_note) <= 2000),
    completion_ref uuid UNIQUE,
    requested_by uuid REFERENCES public.app_user(id),
    created_at timestamp with time zone NOT NULL DEFAULT now(),
    updated_at timestamp with time zone NOT NULL DEFAULT now(),
    CONSTRAINT head_assignment_one_place CHECK ((branch_id IS NULL) <> (org_unit_id IS NULL)),
    CONSTRAINT head_assignment_branch_overlap EXCLUDE USING gist (branch_id WITH =, kind WITH =, valid WITH &&)
        WHERE (branch_id IS NOT NULL AND status IN ('approved', 'completed')),
    CONSTRAINT head_assignment_unit_overlap EXCLUDE USING gist (org_unit_id WITH =, kind WITH =, valid WITH &&)
        WHERE (org_unit_id IS NOT NULL AND status IN ('approved', 'completed'))
);
CREATE INDEX head_assignment_company_idx ON public.head_assignment (company_id, status, lower(valid) DESC);
CREATE INDEX head_assignment_employee_idx ON public.head_assignment (employee_id);

INSERT INTO public.head_assignment (company_id, branch_id, employee_id, kind, valid, status, note)
SELECT b.company_id, b.id, b.head_employee_id, 'regular', daterange((b.created_at AT TIME ZONE 'Asia/Kathmandu')::date, NULL),
       'approved', 'Head when appointments began'
  FROM public.branch b WHERE b.head_employee_id IS NOT NULL;
INSERT INTO public.head_assignment (company_id, org_unit_id, employee_id, kind, valid, status, note)
SELECT u.company_id, u.id, u.head_employee_id, 'regular', daterange((u.created_at AT TIME ZONE 'Asia/Kathmandu')::date, NULL),
       'approved', 'Head when appointments began'
  FROM public.org_unit u WHERE u.head_employee_id IS NOT NULL;
"""

REVERSE = 'DROP TABLE public.head_assignment;'


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0086_grievance_parity'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='HeadAssignment',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()),
                                                primary_key=True, serialize=False)),
                        ('kind', models.TextField(choices=[('regular', 'Regular'), ('acting', 'Acting')])),
                        ('reason', models.TextField(blank=True, null=True)),
                        ('valid', DateRangeField()),
                        ('letter_no', models.TextField(blank=True, null=True)),
                        ('note', models.TextField(blank=True, null=True)),
                        ('status', models.TextField(choices=[('requested', 'Requested'), ('approved', 'Approved'),
                                                             ('rejected', 'Rejected'), ('completed', 'Completed'),
                                                             ('cancelled', 'Cancelled')], db_default='requested')),
                        ('completion_end', models.DateField(blank=True, null=True)),
                        ('completion_note', models.TextField(blank=True, null=True)),
                        ('completion_ref', models.UUIDField(blank=True, null=True, unique=True)),
                        ('created_at', models.DateTimeField(db_default=models.functions.Now())),
                        ('updated_at', models.DateTimeField(db_default=models.functions.Now())),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='head_assignments',
                                                      to='empora.company')),
                        ('branch', models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING,
                                                     related_name='head_assignments', to='empora.branch')),
                        ('org_unit', models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING,
                                                       related_name='head_assignments', to='empora.orgunit')),
                        ('employee', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='head_assignments',
                                                       to='empora.employee')),
                        ('file', models.ForeignKey(blank=True, null=True, on_delete=models.SET_NULL,
                                                   related_name='head_assignments', to='empora.storedfile')),
                        ('requested_by', models.ForeignKey(blank=True, db_column='requested_by', null=True,
                                                           on_delete=models.DO_NOTHING,
                                                           related_name='head_assignments_requested', to='empora.appuser')),
                    ],
                    options={'db_table': 'head_assignment'},
                ),
            ],
        ),
    ]
