"""
Employee events register (EV-9): a career event can carry one document (RigoHR's New Event "Upload document": the
letter or order behind a promotion or transfer). career_event.file_id is that stored file; while the event waits for a
second HR user the file is the change request's proof file, and it moves onto the event when it is approved.

Add-only: existing events have no file. Reversible.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.career_event ADD COLUMN file_id uuid
    CONSTRAINT career_event_file_id_fkey REFERENCES public.stored_file(id);
"""

REVERSE = r"""
ALTER TABLE public.career_event DROP COLUMN file_id;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0133_exit_rehired_on'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='careerevent', name='file',
                                    field=models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING,
                                                            related_name='career_events', to='empora.storedfile')),
            ],
        ),
    ]
