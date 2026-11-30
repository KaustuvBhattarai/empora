"""
Where each audit row was written from (docs/rigo-parity/10-admin.md AD-8, the change log): audit_context holds the
active company, the client address, the user agent and the channel of the request, one row per audit row, written by
empora.core.audit.audit() in the same transaction.

The audit log itself, its hash chain and hj_audit_append do not change. There is no foreign key to audit_log, so the
log's TRUNCATE guards and the chain verifier work exactly as before. The runtime role reads and adds rows, never changes
or removes one (empora/db/privileges.py, infra/db/provision-roles.sql). Older audit rows simply have no context.
"""
from django.db import migrations, models

FORWARD = r"""
CREATE TABLE public.audit_context (
    audit_id bigint NOT NULL PRIMARY KEY,
    company_id uuid REFERENCES public.company(id) ON DELETE SET NULL,
    ip text,
    user_agent text,
    channel text NOT NULL,
    CONSTRAINT audit_context_channel_check CHECK (channel IN ('web', 'mobile', 'api', 'worker')),
    CONSTRAINT audit_context_ip_check CHECK (ip IS NULL OR length(ip) <= 64),
    CONSTRAINT audit_context_user_agent_check CHECK (user_agent IS NULL OR length(user_agent) <= 200)
);
CREATE INDEX audit_context_company ON public.audit_context (company_id, audit_id DESC);
"""

REVERSE = 'DROP TABLE public.audit_context;'


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0250_custom_roles'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='AuditContext',
                    fields=[
                        ('audit', models.OneToOneField(db_column='audit_id', db_constraint=False,
                                                       on_delete=models.DO_NOTHING, primary_key=True,
                                                       related_name='context', serialize=False, to='empora.auditlog')),
                        ('company', models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING,
                                                      related_name='+', to='empora.company')),
                        ('ip', models.TextField(blank=True, null=True)),
                        ('user_agent', models.TextField(blank=True, null=True)),
                        ('channel', models.TextField(choices=[('web', 'Web'), ('mobile', 'Mobile'), ('api', 'API'),
                                                              ('worker', 'Worker')])),
                    ],
                    options={'db_table': 'audit_context'},
                ),
            ],
        ),
    ]
