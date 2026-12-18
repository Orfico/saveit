import tempfile
from datetime import date
from io import StringIO
from pathlib import Path

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from sleepit.models import CauseAlias, SleepCause, SleepNight, SleepStrategy
from sleepit.services import taxonomy

SAMPLE = 'data,gocce,nota\n11/05/2026,16,Stress nuovo lavoro\n16/08/2026,16,Umidità\n'


class SeedTaxonomyCommandTests(TestCase):
    def test_seeding_creates_the_shared_taxonomy(self):
        out = StringIO()
        call_command('sleepit_seed_taxonomy', stdout=out)
        self.assertTrue(SleepCause.objects.filter(user=None).exists())
        self.assertTrue(CauseAlias.objects.filter(user=None).exists())
        self.assertTrue(SleepStrategy.objects.filter(user=None).exists())

    def test_seeding_twice_adds_nothing(self):
        call_command('sleepit_seed_taxonomy', stdout=StringIO())
        before = SleepCause.objects.count()
        call_command('sleepit_seed_taxonomy', stdout=StringIO())
        self.assertEqual(SleepCause.objects.count(), before)

    def test_every_declared_cause_lands(self):
        taxonomy.seed()
        for key, _label, _domain, _aliases in taxonomy.CAUSES:
            with self.subTest(key=key):
                self.assertTrue(SleepCause.objects.filter(key=key, user=None).exists())


class ImportCommandTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='x')

    def write(self, text=SAMPLE):
        handle = tempfile.NamedTemporaryFile(
            mode='w', suffix='.csv', delete=False, encoding='utf-8')
        handle.write(text)
        handle.close()
        self.addCleanup(lambda: Path(handle.name).unlink(missing_ok=True))
        return handle.name

    def test_import(self):
        out = StringIO()
        call_command('sleepit_import', '--user', 'luka', '--file', self.write(), stdout=out)
        self.assertEqual(SleepNight.objects.filter(user=self.user).count(), 2)
        self.assertIn('created', out.getvalue())

    def test_import_seeds_the_taxonomy_first(self):
        call_command('sleepit_import', '--user', 'luka', '--file', self.write(),
                     stdout=StringIO())
        night = SleepNight.objects.get(user=self.user, date=date(2026, 8, 16))
        self.assertEqual(
            [link.cause.key for link in night.cause_links.all()], ['umidita'])

    def test_dry_run_writes_nothing(self):
        out = StringIO()
        call_command('sleepit_import', '--user', 'luka', '--file', self.write(),
                     '--dry-run', stdout=out)
        self.assertEqual(SleepNight.objects.count(), 0)
        self.assertIn('2 valid rows', out.getvalue())

    def test_no_extraction_flag(self):
        call_command('sleepit_import', '--user', 'luka', '--file', self.write(),
                     '--no-extraction', stdout=StringIO())
        night = SleepNight.objects.get(user=self.user, date=date(2026, 8, 16))
        self.assertFalse(night.cause_links.exists())

    def test_unknown_user(self):
        with self.assertRaises(CommandError):
            call_command('sleepit_import', '--user', 'nessuno', '--file', self.write(),
                         stdout=StringIO())

    def test_missing_file(self):
        with self.assertRaises(CommandError):
            call_command('sleepit_import', '--user', 'luka',
                         '--file', '/does/not/exist.csv', stdout=StringIO())

    def test_file_without_valid_rows(self):
        with self.assertRaises(CommandError):
            call_command('sleepit_import', '--user', 'luka',
                         '--file', self.write('data,gocce,nota\n'), stdout=StringIO())
