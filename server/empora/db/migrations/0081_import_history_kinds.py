"""
History, family and structure imports (docs/rigo-parity 02 EV-4): import_job takes Rigo's other import types.

* History: transfer, status change (job status and employment type), level change (level and job title), grade change
  and pay change history.
* Employee family.
* Structure: branch, department and job title.

Only the kind check widens. Reversible while no job of a new kind exists.
"""
from django.db import migrations, models

KINDS = ['basic', 'accounts', 'selective', 'pay', 'transfer_history', 'status_history', 'level_history', 'grade_history',
         'pay_history', 'family', 'branch', 'department', 'job_title']
OLD = ['basic', 'accounts', 'selective', 'pay']


def _check(kinds: list[str]) -> str:
    values = ', '.join(f"'{k}'::text" for k in kinds)
    return (f'ALTER TABLE public.import_job DROP CONSTRAINT import_job_kind_check;\n'
            f'ALTER TABLE public.import_job ADD CONSTRAINT import_job_kind_check CHECK ((kind = ANY (ARRAY[{values}])));')


CHOICES = [('basic', 'Employee basic info'), ('accounts', 'Employee account & codes'), ('selective', 'Selective data import'),
           ('pay', 'Pay information'), ('transfer_history', 'Transfer history'), ('status_history', 'Status change history'),
           ('level_history', 'Level change history'), ('grade_history', 'Employee grade change'),
           ('pay_history', 'Pay change history'), ('family', 'Employee family'), ('branch', 'Branch'),
           ('department', 'Department'), ('job_title', 'Job title')]


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0080_import_jobs'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(_check(KINDS), _check(OLD))],
            state_operations=[
                migrations.AlterField(model_name='importjob', name='kind', field=models.TextField(choices=CHOICES)),
            ],
        ),
    ]
