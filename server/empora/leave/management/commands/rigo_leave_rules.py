"""
Set a company's leave types the way Rigo holds them at HKU (short names, request windows, required reason, casual leave
disabled): a dry run unless --apply is given. See empora/leave/rigo_setup.py.

    manage.py rigo_leave_rules --company HKU
    manage.py rigo_leave_rules --company HKU --apply
"""
from django.core.management.base import BaseCommand

from empora.company_settings.management.commands._common import company_id
from empora.leave.rigo_setup import apply_rigo_rules


class Command(BaseCommand):
    help = "Apply Rigo's leave type setup to a company's leave types: a dry run unless --apply is given."

    def add_arguments(self, parser):
        parser.add_argument('--company', required=True, help='company code')
        parser.add_argument('--apply', action='store_true', help='write the changes (otherwise only report)')

    def handle(self, *args, company, apply=False, **options):
        changes = apply_rigo_rules(company_id(company), apply=apply)
        for c in changes:
            self.stdout.write(f"{c['code']}: {c['changes']}")
        self.stdout.write(f"{'Applied' if apply else 'Dry run'}: {len(changes)} leave type(s) {'changed' if apply else 'would change'}.")
