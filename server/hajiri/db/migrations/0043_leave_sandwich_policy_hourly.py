"""
Per-type sandwich policy and hourly leave as RigoHR has them (LV-1, LV-5):

* leave_type.sandwich_policy: how weekly offs, public holidays and festival holidays between, before and after a leave
  are treated, per type (leave/sandwich.py has the shape). NULL keeps the type's old on/off sandwich_rule.
* leave_request.charged_off_days: the weekly offs and holidays a request charged as leave, inside its dates or just
  before or after them, so attendance and payroll know which days off an unpaid leave took (B8).
* leave_request.substitute_id: who covers the work while the employee is away (RigoHR "Substitute in my absence").
* Leave days to three decimals: an hour of an 8-hour day is 0.125 day. The ledger, the days a request holds and the
  days it bridges are widened; existing values are unchanged.

Add-only apart from the widening. Reversible: going back drops the three columns and rounds days to two decimals.
"""
from django.contrib.postgres.fields import ArrayField
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.leave_type ADD COLUMN sandwich_policy jsonb;
ALTER TABLE public.leave_request ADD COLUMN charged_off_days date[] DEFAULT '{}'::date[] NOT NULL;
ALTER TABLE public.leave_request ADD COLUMN substitute_id uuid;
ALTER TABLE public.leave_request ADD CONSTRAINT leave_request_substitute_id_fkey FOREIGN KEY (substitute_id)
    REFERENCES public.employee(id);
ALTER TABLE public.leave_ledger ALTER COLUMN delta_days TYPE numeric(9,3);
ALTER TABLE public.leave_request ALTER COLUMN days_requested TYPE numeric(9,3);
ALTER TABLE public.leave_request ALTER COLUMN bridge_days TYPE numeric(8,3);
"""

REVERSE = r"""
ALTER TABLE public.leave_request ALTER COLUMN bridge_days TYPE numeric(5,2);
ALTER TABLE public.leave_request ALTER COLUMN days_requested TYPE numeric(6,2);
ALTER TABLE public.leave_ledger ALTER COLUMN delta_days TYPE numeric(6,2);
ALTER TABLE public.leave_request DROP COLUMN substitute_id;
ALTER TABLE public.leave_request DROP COLUMN charged_off_days;
ALTER TABLE public.leave_type DROP COLUMN sandwich_policy;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('hajiri', '0042_unpaid_days_off_recompute'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='leavetype', name='sandwich_policy',
                                    field=models.JSONField(blank=True, null=True)),
                migrations.AddField(model_name='leaverequest', name='charged_off_days',
                                    field=ArrayField(models.DateField(), db_default=models.Value([]), default=list, blank=True)),
                migrations.AddField(model_name='leaverequest', name='substitute',
                                    field=models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING,
                                                            related_name='leave_substitutions', to='hajiri.employee')),
                migrations.AlterField(model_name='leaveledger', name='delta_days',
                                      field=models.DecimalField(max_digits=9, decimal_places=3)),
                migrations.AlterField(model_name='leaverequest', name='days_requested',
                                      field=models.DecimalField(max_digits=9, decimal_places=3)),
                migrations.AlterField(model_name='leaverequest', name='bridge_days',
                                      field=models.DecimalField(max_digits=8, decimal_places=3, db_default=0)),
            ],
        ),
    ]
