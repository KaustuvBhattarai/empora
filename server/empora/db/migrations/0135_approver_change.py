"""
Approver update history (EV-14), RigoHR's Approver Update › Update History.

approver_change: one row each time HR replaces an approver (kind 'replaced': old_user_id by new_user_id, with what
changed: flow steps, groups, delegations and waiting requests) or keeps one after a review (kind 'kept', no new user).
A review is the latest row for the approver, so a designation change after it puts them back on the review list.
Reversible (the table is dropped).
"""
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.approver_change (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    kind text NOT NULL,
    old_user_id uuid NOT NULL,
    new_user_id uuid,
    note text NOT NULL,
    changes jsonb DEFAULT '{}'::jsonb NOT NULL,
    actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT approver_change_pkey PRIMARY KEY (id),
    CONSTRAINT approver_change_kind_check CHECK ((kind = ANY (ARRAY['replaced'::text, 'kept'::text]))),
    CONSTRAINT approver_change_new_check CHECK (((kind = 'replaced'::text) = (new_user_id IS NOT NULL))),
    CONSTRAINT approver_change_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT approver_change_old_user_id_fkey FOREIGN KEY (old_user_id) REFERENCES public.app_user(id),
    CONSTRAINT approver_change_new_user_id_fkey FOREIGN KEY (new_user_id) REFERENCES public.app_user(id),
    CONSTRAINT approver_change_actor_id_fkey FOREIGN KEY (actor_id) REFERENCES public.app_user(id)
);
CREATE INDEX approver_change_company_idx ON public.approver_change USING btree (company_id, created_at DESC);
CREATE INDEX approver_change_old_user_idx ON public.approver_change USING btree (old_user_id, created_at DESC);
"""

REVERSE = """
DROP TABLE public.approver_change;
"""

UUID7 = models.Func(function='uuidv7', output_field=models.UUIDField())


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0134_career_event_file'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='ApproverChange',
                    fields=[
                        ('id', models.UUIDField(db_default=UUID7, primary_key=True, serialize=False)),
                        ('kind', models.TextField(choices=[('replaced', 'Replaced'), ('kept', 'Kept')])),
                        ('note', models.TextField()),
                        ('changes', models.JSONField(db_default={})),
                        ('created_at', models.DateTimeField(db_default=models.functions.Now())),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='approver_changes',
                                                      to='empora.company')),
                        ('old_user', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='approver_changes_as_old',
                                                       to='empora.appuser')),
                        ('new_user', models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING,
                                                       related_name='approver_changes_as_new', to='empora.appuser')),
                        ('actor', models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING,
                                                    related_name='approver_changes_as_actor', to='empora.appuser')),
                    ],
                    options={'db_table': 'approver_change'},
                ),
            ],
        ),
    ]
