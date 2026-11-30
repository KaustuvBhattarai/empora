"""
Remote-area class on work sites (AT-19; RigoHR's Work Site "Remote Area": None, Ka, Kha, Ga, Gha, Nga):

* location.remote_area_class: the site's Income Tax Rules class, A (Ka) to E (Nga), or none.
* employee.remote_area_class may also be E, the fifth class the Income Tax Rules 2059 list (Rs 10,000).

Payroll pro-rates the remote area deduction by the days of the fiscal year a person is placed at a branch with a
classed site (empora/field/remote_area.py). The shipped tax.deductions amounts (engines/payroll/defaults.py) gain E and
correct D to Rs 20,000 for new installs; rule versions already approved on an install are not changed here.

Add-only. Reversible: going back drops the column and restores the employee check (NOT VALID, so an E already stored
does not block it).
"""
from django.db import migrations, models

CLASSES = [('A', 'A (Ka)'), ('B', 'B (Kha)'), ('C', 'C (Ga)'), ('D', 'D (Gha)'), ('E', 'E (Nga)')]

FORWARD = [
    "ALTER TABLE public.location ADD COLUMN remote_area_class text "
    "CONSTRAINT location_remote_area_class_check CHECK (remote_area_class IN ('A', 'B', 'C', 'D', 'E'))",
    'ALTER TABLE public.employee DROP CONSTRAINT IF EXISTS employee_remote_area_class_check',
    "ALTER TABLE public.employee ADD CONSTRAINT employee_remote_area_class_check "
    "CHECK (remote_area_class = ANY (ARRAY['A'::text, 'B'::text, 'C'::text, 'D'::text, 'E'::text]))",
]
BACKWARD = [
    'ALTER TABLE public.location DROP COLUMN IF EXISTS remote_area_class',
    'ALTER TABLE public.employee DROP CONSTRAINT IF EXISTS employee_remote_area_class_check',
    "ALTER TABLE public.employee ADD CONSTRAINT employee_remote_area_class_check "
    "CHECK (remote_area_class = ANY (ARRAY['A'::text, 'B'::text, 'C'::text, 'D'::text])) NOT VALID",
]


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0054_void_punch'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, BACKWARD)],
            state_operations=[
                migrations.AddField(
                    model_name='location',
                    name='remote_area_class',
                    field=models.TextField(blank=True, choices=CLASSES, null=True),
                ),
                migrations.AlterField(
                    model_name='employee',
                    name='remote_area_class',
                    field=models.TextField(blank=True, choices=CLASSES, null=True),
                ),
            ],
        ),
    ]
