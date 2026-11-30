"""
Sign-in addresses on the placeholder domain follow the rename to Empora: an account whose email ends in @hajiri.local
(the default of setup.sh and deploy-vm.sh before the rename, e.g. admin@hajiri.local) signs in as the same name at
@empora.local from now on. The password, roles and everything else stay. An address whose new form is already taken is
left as it is. Each change is in the audit log. Going back restores the old addresses.
"""
from django.db import migrations

OLD = '@hajiri.local'
NEW = '@empora.local'


def _move(apps, schema_editor, old: str, new: str) -> None:
    # The audit row goes through the audit helper (hj_audit_append, with the keyed MAC), never a direct insert.
    from empora.core.audit import audit
    AppUser = apps.get_model('empora', 'AppUser')
    using = schema_editor.connection.alias
    for u in AppUser.objects.using(using).filter(email__iendswith=old).order_by('email'):
        target = u.email[: -len(old)] + new
        if AppUser.objects.using(using).filter(email__iexact=target).exists():
            continue
        before = u.email
        AppUser.objects.using(using).filter(pk=u.pk).update(email=target)
        audit('update', 'app_user', actor_id=None, row_id=str(u.pk), before={'email': before},
              after={'email': target, 'source': 'migration 0046', 'why': 'sign-in domain renamed with the product'},
              using=using)


def forward(apps, schema_editor):
    _move(apps, schema_editor, OLD, NEW)


def backward(apps, schema_editor):
    _move(apps, schema_editor, NEW, OLD)


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0045_truncate_setting_renamed'),
    ]

    operations = [
        migrations.RunPython(forward, backward),
    ]
