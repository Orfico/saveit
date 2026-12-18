"""Create the system-wide cause taxonomy and strategy list. Idempotent."""
from django.core.management.base import BaseCommand

from sleepit.services import taxonomy


class Command(BaseCommand):
    help = 'Seed the shared SleepIt cause categories, aliases and strategies.'

    def handle(self, *args, **options):
        causes, aliases, strategies = taxonomy.seed(stdout=self.stdout)
        self.stdout.write(self.style.SUCCESS(
            f'Taxonomy ready: +{causes} causes, +{aliases} aliases, '
            f'+{strategies} strategies.'
        ))
