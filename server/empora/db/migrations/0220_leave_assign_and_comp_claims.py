"""
HR-assigned leave, compensatory leave claims and edited approved leave (LV-9, LV-10, LV-11).

leave_request:
* kind: 'take' (leave taken, as always) or 'add' (a claim for compensatory leave earned by work on a day, RigoHR's
  "Add Balance"). Every existing row is 'take'.
* assigned: HR assigned it and it was approved at once, without the approval chain.
* replaces_id: the request this one replaced when HR edited an approved request (cancel and replace in one step).

leave_type, the compensatory settings RigoHR holds on the type: credit for a full day worked (1) and a half day
(0.5), the most credited in a month and in one request (null = no limit), and whether a day without attendance may
be claimed. The defaults change nothing for a company that does not use claims.

Columns are added only if missing. No company's data or settings change. Reversible.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.leave_request
    ADD COLUMN IF NOT EXISTS kind text DEFAULT 'take'::text NOT NULL,
    ADD COLUMN IF NOT EXISTS assigned boolean DEFAULT false NOT NULL,
    ADD COLUMN IF NOT EXISTS replaces_id uuid REFERENCES public.leave_request(id) ON DELETE SET NULL;
DO $$ BEGIN
    ALTER TABLE public.leave_request ADD CONSTRAINT leave_request_kind_check
        CHECK ((kind = ANY (ARRAY['take'::text, 'add'::text])));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
ALTER TABLE public.leave_type
    ADD COLUMN IF NOT EXISTS comp_full_credit numeric(5,3) DEFAULT 1 NOT NULL,
    ADD COLUMN IF NOT EXISTS comp_half_credit numeric(5,3) DEFAULT 0.5 NOT NULL,
    ADD COLUMN IF NOT EXISTS comp_monthly_cap numeric(6,2),
    ADD COLUMN IF NOT EXISTS comp_max_per_request numeric(6,2),
    ADD COLUMN IF NOT EXISTS comp_without_attendance boolean DEFAULT false NOT NULL;
"""

REVERSE = r"""
ALTER TABLE public.leave_type DROP COLUMN IF EXISTS comp_without_attendance, DROP COLUMN IF EXISTS comp_max_per_request,
    DROP COLUMN IF EXISTS comp_monthly_cap, DROP COLUMN IF EXISTS comp_half_credit, DROP COLUMN IF EXISTS comp_full_credit;
ALTER TABLE public.leave_request DROP CONSTRAINT IF EXISTS leave_request_kind_check;
ALTER TABLE public.leave_request DROP COLUMN IF EXISTS replaces_id, DROP COLUMN IF EXISTS assigned,
    DROP COLUMN IF EXISTS kind;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0199_merge_2100'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='leaverequest', name='kind',
                                    field=models.TextField(choices=[('take', 'Take'), ('add', 'Add')], db_default='take')),
                migrations.AddField(model_name='leaverequest', name='assigned',
                                    field=models.BooleanField(db_default=False)),
                migrations.AddField(model_name='leaverequest', name='replaces',
                                    field=models.ForeignKey(blank=True, null=True, on_delete=models.deletion.DO_NOTHING,
                                                            related_name='replaced_by', to='empora.leaverequest')),
                migrations.AddField(model_name='leavetype', name='comp_full_credit',
                                    field=models.DecimalField(max_digits=5, decimal_places=3, db_default=1)),
                migrations.AddField(model_name='leavetype', name='comp_half_credit',
                                    field=models.DecimalField(max_digits=5, decimal_places=3, db_default=0.5)),
                migrations.AddField(model_name='leavetype', name='comp_monthly_cap',
                                    field=models.DecimalField(max_digits=6, decimal_places=2, blank=True, null=True)),
                migrations.AddField(model_name='leavetype', name='comp_max_per_request',
                                    field=models.DecimalField(max_digits=6, decimal_places=2, blank=True, null=True)),
                migrations.AddField(model_name='leavetype', name='comp_without_attendance',
                                    field=models.BooleanField(db_default=False)),
            ],
        ),
    ]
