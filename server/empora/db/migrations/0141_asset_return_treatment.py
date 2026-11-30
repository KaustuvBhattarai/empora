"""
Assets as Rigo keeps them with employees (docs/rigo-parity/02-core-hr-events.md EV-24): a return records what became of
the asset. Returned: back in the store (or retired when it came back lost, as before). Personal use: the person keeps
it, the hand-over is closed and the asset is marked given away. Disposed: the asset leaves service (retired).
Returns recorded before this are taken as returned.
"""
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.asset_assignment ADD COLUMN return_treatment text,
    ADD CONSTRAINT asset_assignment_return_treatment_check CHECK ((return_treatment IS NULL) OR (return_treatment = ANY
        (ARRAY['returned'::text, 'personal_use'::text, 'disposed'::text]))),
    ADD CONSTRAINT asset_assignment_return_treatment_closed CHECK ((return_treatment IS NULL) OR (returned_on IS NOT NULL));
UPDATE public.asset_assignment SET return_treatment = 'returned' WHERE returned_on IS NOT NULL;
ALTER TABLE public.asset DROP CONSTRAINT asset_status_check,
    ADD CONSTRAINT asset_status_check CHECK ((status = ANY (ARRAY['available'::text, 'assigned'::text, 'retired'::text,
                                                                 'given_away'::text])));
"""

REVERSE = """
UPDATE public.asset SET status = 'retired' WHERE status = 'given_away';
ALTER TABLE public.asset DROP CONSTRAINT asset_status_check,
    ADD CONSTRAINT asset_status_check CHECK ((status = ANY (ARRAY['available'::text, 'assigned'::text, 'retired'::text])));
ALTER TABLE public.asset_assignment DROP COLUMN return_treatment;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0140_leave_adjustment_request'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(
                    model_name='assetassignment',
                    name='return_treatment',
                    field=models.TextField(blank=True, null=True, choices=[('returned', 'Returned'), ('personal_use', 'Personal use'),
                                                                           ('disposed', 'Disposed')]),
                ),
                migrations.AlterField(
                    model_name='asset',
                    name='status',
                    field=models.TextField(choices=[('available', 'Available'), ('assigned', 'Assigned'), ('retired', 'Retired'),
                                                    ('given_away', 'Given away')], db_default='available'),
                ),
            ],
        ),
    ]
