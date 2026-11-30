"""
Project pay distribution (docs/rigo-parity/09-payroll-reports.md PR-26; Rigo: Project Pay Distribution): each employee's
pay shared between the company's projects (Timesheets' time_project) from a BS month, until a later set replaces it. A
set with no project (one row, project_id NULL, share 0) leaves the pay unallocated from that month.
"""
from django.db import migrations, models
from django.db.models.functions import Now

FORWARD = r"""
CREATE TABLE public.project_allocation (
    id uuid PRIMARY KEY DEFAULT uuidv7(),
    company_id uuid NOT NULL REFERENCES public.company(id),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    from_bs_year smallint NOT NULL CHECK (from_bs_year BETWEEN 2000 AND 2200),
    from_bs_month smallint NOT NULL CHECK (from_bs_month BETWEEN 1 AND 12),
    project_id uuid REFERENCES public.time_project(id),
    share numeric(5,2) NOT NULL CHECK (share >= 0 AND share <= 100 AND (project_id IS NOT NULL OR share = 0)),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (company_id, employee_id, from_bs_year, from_bs_month, project_id)
);
CREATE INDEX project_allocation_employee_idx ON public.project_allocation (company_id, employee_id, from_bs_year, from_bs_month);
"""

REVERSE = r"""
DROP TABLE public.project_allocation;
"""


class Migration(migrations.Migration):
    dependencies = [
        ('empora', '0107_pay_matrix'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='ProjectAllocation',
                    fields=[
                        ('id', models.UUIDField(primary_key=True, serialize=False,
                                                db_default=models.Func(function='uuidv7', output_field=models.UUIDField()))),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='project_allocations', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='project_allocations', to='empora.employee')),
                        ('from_bs_year', models.SmallIntegerField()),
                        ('from_bs_month', models.SmallIntegerField()),
                        ('project', models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING, related_name='pay_allocations',
                                                      to='empora.timeproject')),
                        ('share', models.DecimalField(max_digits=5, decimal_places=2)),
                        ('created_at', models.DateTimeField(db_default=Now())),
                    ],
                    options={'db_table': 'project_allocation'},
                ),
            ],
        ),
    ]
