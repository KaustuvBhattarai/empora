"""
Named employee feedback (EV-23, Rigo's Employee Feedback, "Voices"): a company setting lets employees send a
suggestion with their name; the sender is stored only when the employee chooses it. The setting starts off, so every
suggestion stays anonymous until HR switches it on.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.engage_setting ADD COLUMN named_suggestions boolean NOT NULL DEFAULT false;
ALTER TABLE public.suggestion ADD COLUMN sender_employee_id uuid REFERENCES public.employee(id);
CREATE INDEX suggestion_sender ON public.suggestion (sender_employee_id) WHERE sender_employee_id IS NOT NULL;
"""

REVERSE = r"""
ALTER TABLE public.suggestion DROP COLUMN sender_employee_id;
ALTER TABLE public.engage_setting DROP COLUMN named_suggestions;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0151_job_descriptions'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='engagesetting', name='named_suggestions', field=models.BooleanField(db_default=False)),
                migrations.AddField(model_name='suggestion', name='sender_employee',
                                    field=models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING,
                                                            related_name='suggestions_sent', to='empora.employee')),
            ],
        ),
    ]
