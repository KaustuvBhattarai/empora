"""
Weekly offs and holidays charged to unpaid leave now count as loss of pay (B8): the attendance day gets an UnpaidDayOff
flag, which payroll counts. The flag is set when a day is recalculated, so this queues the days that approved unpaid
leave already charged: every day of a request that charged its whole range (the sandwich rule, or a type counted in
calendar days). The worker recalculates them; a locked day is never rewritten. No schema change.
"""
from django.db import migrations

FORWARD = r"""
INSERT INTO public.recompute_queue (employee_id, local_date, reason)
SELECT DISTINCT lr.employee_id, g::date, 'unpaid_days_off'
FROM public.leave_request lr
JOIN public.leave_type t ON t.id = lr.leave_type_id
CROSS JOIN LATERAL generate_series(lr.from_date, lr.to_date, interval '1 day') g
WHERE lr.status = 'approved' AND lr.from_time IS NULL AND NOT t.paid
  AND lr.days_requested >= (lr.to_date - lr.from_date + 1)
ON CONFLICT (employee_id, local_date) DO UPDATE SET enqueued_at = now(), reason = EXCLUDED.reason;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0041_employee_master_fields'),
    ]

    operations = [
        migrations.RunSQL(FORWARD, migrations.RunSQL.noop),
    ]
