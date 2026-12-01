"""
Rigo's five position and transfer events Empora had no kind for (docs/rigo-parity/10-admin.md AD-13): level change,
functional title change, status change (the job status, Empora's worker category), unit transfer and location transfer.

* career_event.kind accepts the five new kinds.
* employee_assignment gets job_level, business_unit and work_location, so a level, unit or location is dated on the
  placement like the branch and the job status. NULL means "as on the employee record": an event fills the periods
  before its date with the value they had, so payroll for an earlier month keeps it. The functional title stays on the
  employee record only (employee.functional_title); its event sets it there.

Existing rows keep their values: the new columns start empty and nothing is filled in. Reversible while no event of a
new kind exists.
"""
from django.db import migrations, models

OLD_KINDS = ('hire', 'confirmation', 'promotion', 'transfer', 'designation_change', 'grade_change', 'manager_change',
             'employment_type_change', 'salary_revision', 'separation', 'rehire', 'note', 'suspension', 'leave_of_absence',
             'acting', 'deputation')
NEW_KINDS = ('level_change', 'functional_title_change', 'status_change', 'unit_transfer', 'location_transfer')


def _check(kinds) -> str:
    return ('ALTER TABLE public.career_event DROP CONSTRAINT career_event_kind_check, ADD CONSTRAINT career_event_kind_check '
            f"CHECK ((kind = ANY (ARRAY[{', '.join(f'{k!r}::text' for k in kinds)}])));")


FORWARD = _check(OLD_KINDS + NEW_KINDS) + """
ALTER TABLE public.employee_assignment
    ADD COLUMN job_level text,
    ADD COLUMN business_unit text,
    ADD COLUMN work_location text;
"""

REVERSE = """
ALTER TABLE public.employee_assignment
    DROP COLUMN job_level,
    DROP COLUMN business_unit,
    DROP COLUMN work_location;
""" + _check(OLD_KINDS)

KIND_CHOICES = [
    ('hire', 'Hire'), ('confirmation', 'Confirmation'), ('promotion', 'Promotion'), ('transfer', 'Transfer'),
    ('designation_change', 'Designation change'), ('grade_change', 'Grade change'), ('manager_change', 'Manager change'),
    ('employment_type_change', 'Employment type change'), ('salary_revision', 'Salary revision'), ('separation', 'Separation'),
    ('rehire', 'Rehire'), ('note', 'Note'), ('suspension', 'Suspension'), ('leave_of_absence', 'Leave of absence'),
    ('acting', 'Acting'), ('deputation', 'Deputation'), ('level_change', 'Level change'),
    ('functional_title_change', 'Functional title change'), ('status_change', 'Status change'),
    ('unit_transfer', 'Unit transfer'), ('location_transfer', 'Location transfer'),
]


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0299_merge_0101'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AlterField(model_name='careerevent', name='kind', field=models.TextField(choices=KIND_CHOICES)),
                migrations.AddField(model_name='employeeassignment', name='job_level', field=models.TextField(blank=True, null=True)),
                migrations.AddField(model_name='employeeassignment', name='business_unit',
                                    field=models.TextField(blank=True, null=True)),
                migrations.AddField(model_name='employeeassignment', name='work_location',
                                    field=models.TextField(blank=True, null=True)),
            ],
        ),
    ]
