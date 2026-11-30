"""
Images for the sign-in pop-up (docs/rigo-parity 02 EV-19; Rigo's Popup Display): a notice shown as a pop-up may carry
an image for wide screens and one for phones (PNG or JPG). Add-only and reversible.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.announcement
    ADD COLUMN popup_image_web_id uuid REFERENCES public.stored_file(id) ON DELETE SET NULL,
    ADD COLUMN popup_image_mobile_id uuid REFERENCES public.stored_file(id) ON DELETE SET NULL;
"""

REVERSE = r"""
ALTER TABLE public.announcement DROP COLUMN popup_image_web_id, DROP COLUMN popup_image_mobile_id;
"""


def _image(name):
    return migrations.AddField('announcement', name, models.ForeignKey(
        blank=True, null=True, on_delete=models.SET_NULL, related_name='+', to='empora.storedfile'))


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0089_identity_documents'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[_image('popup_image_web'), _image('popup_image_mobile')],
        ),
    ]
