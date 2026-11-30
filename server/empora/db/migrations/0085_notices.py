"""
Notices as Rigo manages them (docs/rigo-parity 02 EV-12): a notice is saved as a draft, published (when its audience is
told) and unpublished (it leaves the feed and the sign-in pop-ups), goes out by the mediums chosen, may carry an
attachment, and may be for several branches or departments, user groups, levels or named employees.

* announcement.status: draft, published or unpublished. Every existing notice is published, on the day it was posted.
* announcement.published_at: when it was last published.
* announcement.channels: the mediums besides the in-app notice (email, personal_email, sms, push).
* announcement.file_id: the attachment.
* announcement.audience_ids: the branches, departments, user groups, levels or employees it is for.
* audience_kind gains user_group, level and employees.

Add-only and reversible.
"""
from django.contrib.postgres.fields import ArrayField
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.announcement
    ADD COLUMN status text NOT NULL DEFAULT 'published',
    ADD COLUMN published_at timestamp with time zone,
    ADD COLUMN channels text[] NOT NULL DEFAULT '{}'::text[],
    ADD COLUMN file_id uuid REFERENCES public.stored_file(id) ON DELETE SET NULL,
    ADD COLUMN audience_ids uuid[] NOT NULL DEFAULT '{}'::uuid[],
    ADD CONSTRAINT announcement_status_check
        CHECK (status = ANY (ARRAY['draft'::text, 'published'::text, 'unpublished'::text])),
    ADD CONSTRAINT announcement_channels_check
        CHECK (channels <@ ARRAY['email'::text, 'personal_email'::text, 'sms'::text, 'push'::text]),
    ADD CONSTRAINT announcement_audience_ids_check CHECK (cardinality(audience_ids) <= 1000);
UPDATE public.announcement SET published_at = created_at;
UPDATE public.announcement SET audience_ids = ARRAY[audience_id] WHERE audience_id IS NOT NULL;
ALTER TABLE public.announcement DROP CONSTRAINT announcement_audience_kind_check;
ALTER TABLE public.announcement ADD CONSTRAINT announcement_audience_kind_check CHECK (audience_kind = ANY (ARRAY[
    'all'::text, 'branch'::text, 'department'::text, 'reports'::text, 'user_group'::text, 'level'::text, 'employees'::text]));
CREATE INDEX announcement_company_status_idx ON public.announcement (company_id, status, created_at DESC);
"""

REVERSE = r"""
DROP INDEX public.announcement_company_status_idx;
DELETE FROM public.announcement WHERE audience_kind IN ('user_group', 'level', 'employees');
ALTER TABLE public.announcement DROP CONSTRAINT announcement_audience_kind_check;
ALTER TABLE public.announcement ADD CONSTRAINT announcement_audience_kind_check
    CHECK (audience_kind IN ('all', 'branch', 'department', 'reports'));
ALTER TABLE public.announcement
    DROP COLUMN audience_ids,
    DROP COLUMN file_id,
    DROP COLUMN channels,
    DROP COLUMN published_at,
    DROP COLUMN status;
"""

KINDS = [('all', 'All'), ('branch', 'Branch'), ('department', 'Department'), ('reports', 'Reports'),
         ('user_group', 'User group'), ('level', 'Level'), ('employees', 'Employees')]
STATUS = [('draft', 'Draft'), ('published', 'Published'), ('unpublished', 'Unpublished')]


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0084_appointment_details'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AlterField('announcement', 'audience_kind', models.TextField(choices=KINDS, db_default='all')),
                migrations.AddField('announcement', 'status', models.TextField(choices=STATUS, db_default='published')),
                migrations.AddField('announcement', 'published_at', models.DateTimeField(blank=True, null=True)),
                migrations.AddField('announcement', 'channels', ArrayField(models.TextField(), db_default=[])),
                migrations.AddField('announcement', 'file', models.ForeignKey(
                    'empora.storedfile', models.DO_NOTHING, related_name='announcements', blank=True, null=True)),
                migrations.AddField('announcement', 'audience_ids', ArrayField(models.UUIDField(), db_default=[])),
            ],
        ),
    ]
