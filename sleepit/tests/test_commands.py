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


class TaxonomyMigrationTests(TestCase):
    """The data migration has already run by the time any test starts."""

    def test_the_taxonomy_ships_with_the_migrations(self):
        self.assertTrue(SleepCause.objects.filter(key='caldo', user=None).exists())
        self.assertTrue(CauseAlias.objects.filter(pattern='afa', user=None).exists())
        self.assertTrue(
            SleepStrategy.objects.filter(key='meditazione_guidata', user=None).exists())

    def test_domain_constants_match_the_model(self):
        """taxonomy.py spells the domains out so it stays migration-safe."""
        declared = {taxonomy.E, taxonomy.B, taxonomy.P, taxonomy.F}
        self.assertEqual(declared, {key for key, _label in SleepCause.DOMAINS})

    def test_every_declared_cause_uses_a_real_domain(self):
        valid = {key for key, _label in SleepCause.DOMAINS}
        for key, _label, domain, _aliases in taxonomy.CAUSES:
            with self.subTest(key=key):
                self.assertIn(domain, valid)

    def test_cause_keys_are_unique(self):
        keys = [key for key, _l, _d, _a in taxonomy.CAUSES]
        self.assertEqual(len(keys), len(set(keys)))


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
