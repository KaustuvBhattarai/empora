"""
Indexes for foreign keys read on per-employee and per-request paths (DB-008, PERF-005):

* approval_action (instance_id): every approval timeline and inbox check reads one request's actions.
* payroll_input (run_id, employee_id): payroll calculation reads one employee's inputs of a run.
* payslip (employee_id): an employee's own payslips (the unique (run_id, employee_id) index cannot serve it).
* employee_assignment (manager_id): team and approver lookups, the line manager's people.
* notification_outbox (employee_id): an employee's notices.

Built CONCURRENTLY so writes go on while they build. That cannot run inside a transaction, so the migration is not
atomic and runs one statement at a time; IF NOT EXISTS lets an interrupted run be repeated. Add-only. Reversible:
going back drops the five indexes.
"""
from django.db import migrations

INDEXES = [
    ('approval_action_instance_idx', 'approval_action', '(instance_id)'),
    ('payroll_input_run_employee_idx', 'payroll_input', '(run_id, employee_id)'),
    ('payslip_employee_idx', 'payslip', '(employee_id)'),
    ('employee_assignment_manager_idx', 'employee_assignment', '(manager_id) WHERE (manager_id IS NOT NULL)'),
    ('notification_outbox_employee_idx', 'notification_outbox', '(employee_id) WHERE (employee_id IS NOT NULL)'),
]


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ('hajiri', '0043_leave_sandwich_policy_hourly'),
    ]

    operations = [
        migrations.RunSQL(f'CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON public.{table} USING btree {columns};',
                          f'DROP INDEX CONCURRENTLY IF EXISTS public.{name};')
        for name, table, columns in INDEXES
    ]
