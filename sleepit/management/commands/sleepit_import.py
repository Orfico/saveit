"""Import a SleepIt CSV for one user.

    python manage.py sleepit_import --user luka --file sonirem_dati.csv

Accepts the legacy 3-column diary export as well as the full column set.
"""
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from sleepit.services import csv_io, taxonomy


class Command(BaseCommand):
    help = 'Import nights from a CSV file into a user’s SleepIt diary.'

    def add_arguments(self, parser):
        parser.add_argument('--user', required=True, help='Username to import into.')
        parser.add_argument('--file', required=True, help='Path to the CSV file.')
        parser.add_argument(
            '--replace', action='store_true',
            help='Delete the user’s existing nights first.',
        )
        parser.add_argument(
            '--no-extraction', action='store_true',
            help='Do not parse notes for causes, times or insomnia type.',
        )
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Parse and report without writing anything.',
        )

    def handle(self, *args, **options):
        try:
            user = User.objects.get(username=options['user'])
        except User.DoesNotExist:
            raise CommandError(f'No user named {options["user"]!r}.')

        try:
            with open(options['file'], encoding='utf-8-sig') as handle:
                text = handle.read()
        except OSError as exc:
            raise CommandError(f'Cannot read {options["file"]}: {exc}')

        rows = csv_io.parse_rows(text)
        if not rows:
            raise CommandError('No valid rows found.')

        if options['dry_run']:
            self.stdout.write(f'{len(rows)} valid rows:')
            for row in rows[:5]:
                self.stdout.write(f'  {row["date"]}  {row["drops"]} gocce  '
                                  f'{row["onset_type"]}  causes={row["causes"]}')
            if len(rows) > 5:
                self.stdout.write(f'  … and {len(rows) - 5} more')
            return

        taxonomy.seed()
        result = csv_io.import_rows(
            user, rows,
            replace=options['replace'],
            run_extraction=not options['no_extraction'],
        )
        self.stdout.write(self.style.SUCCESS(
            f'{result["created"]} created, {result["updated"]} updated, '
            f'{result["classified"]} causes assigned.'
        ))
