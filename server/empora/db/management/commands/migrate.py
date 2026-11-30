"""`manage.py migrate`, first moving a database from before the rename to Empora onto the new app label.

The app's label was 'hajiri'. A database made before the rename records its applied migrations and its content types
under that label, so Django would take every migration for new and try to create the schema again. This command
relabels those rows (in one transaction, once: it does nothing when the database already knows 'empora' or is new) and
then runs Django's own migrate unchanged. Every way the app migrates goes through it: the Docker entrypoint, the
scripts, `call_command('migrate')` and the test database.
"""
from django.core.management.commands.migrate import Command as DjangoMigrate
from django.db import DEFAULT_DB_ALIAS, connections, transaction

OLD_LABEL = 'hajiri'
NEW_LABEL = 'empora'


def relabel(using: str = DEFAULT_DB_ALIAS) -> bool:
    """Move the migration log and the content types from the old label to the new one. True when rows were moved."""
    connection = connections[using]
    with transaction.atomic(using=using), connection.cursor() as cur:
        tables = set(connection.introspection.table_names(cur))
        if 'django_migrations' not in tables:
            return False
        cur.execute('SELECT app FROM django_migrations WHERE app IN (%s, %s) GROUP BY app', [OLD_LABEL, NEW_LABEL])
        apps = {r[0] for r in cur.fetchall()}
        if OLD_LABEL not in apps or NEW_LABEL in apps:
            return False
        cur.execute('UPDATE django_migrations SET app = %s WHERE app = %s', [NEW_LABEL, OLD_LABEL])
        if 'django_content_type' in tables:
            cur.execute('UPDATE django_content_type SET app_label = %s WHERE app_label = %s '
                        'AND NOT EXISTS (SELECT 1 FROM django_content_type WHERE app_label = %s)',
                        [NEW_LABEL, OLD_LABEL, NEW_LABEL])
        return True


class Command(DjangoMigrate):
    help = DjangoMigrate.help + ' A database from before the rename to Empora is relabelled first.'

    def handle(self, *args, **options):
        if relabel(options['database']) and options['verbosity'] >= 1:
            self.stdout.write(f"Moved the migration log from the app label '{OLD_LABEL}' to '{NEW_LABEL}'.")
        return super().handle(*args, **options)
