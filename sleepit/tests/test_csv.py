"""Import and export, including the legacy diary format."""
from datetime import date, time

from django.contrib.auth.models import User
from django.test import TestCase

from sleepit.models import NightCause, SleepCause, SleepNight
from sleepit.services import csv_io, taxonomy

LEGACY_3 = """data,gocce,nota
11/05/2026,16,Stress nuovo lavoro
05/09/2026,16,Viaggio/sonnellino/iperarousal base
16/08/2026,16,Umidità
"""

FULL = """data,gocce,a_letto,assunzione,sveglia,risvegli,tipologia,strategie,cause,nota
21/11/2026,16,23:30,02:15,07:45,1,maintenance,alzarsi_dal_letto;suoni_rilassanti,cena_fuori;ansia_notturna,"Cena fuori, a letto verso le 23:30"
04/12/2026,16,23:00,00:00,07:30,0,initial,,iperarousal,"Verso le 23:00 a letto"
"""


class ParseTests(TestCase):
    def test_legacy_three_column_file(self):
        rows = csv_io.parse_rows(LEGACY_3)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]['date'], date(2026, 5, 11))
        self.assertEqual(rows[0]['drops'], 16)
        self.assertEqual(rows[0]['note'], 'Stress nuovo lavoro')
        self.assertEqual(rows[0]['causes'], [])

    def test_full_column_file(self):
        rows = csv_io.parse_rows(FULL)
        self.assertEqual(rows[0]['bedtime'], time(23, 30))
        self.assertEqual(rows[0]['intake_time'], time(2, 15))
        self.assertEqual(rows[0]['final_wake'], time(7, 45))
        self.assertEqual(rows[0]['night_wakes'], 1)
        self.assertEqual(rows[0]['onset_type'], 'maintenance')
        self.assertEqual(rows[0]['causes'], ['cena_fuori', 'ansia_notturna'])
        self.assertEqual(rows[0]['strategies'], ['alzarsi_dal_letto', 'suoni_rilassanti'])

    def test_bom_is_stripped(self):
        rows = csv_io.parse_rows('\ufeff' + LEGACY_3)
        self.assertEqual(len(rows), 3)

    def test_iso_dates_are_accepted(self):
        rows = csv_io.parse_rows('data,gocce,nota\n2026-05-11,16,x\n')
        self.assertEqual(rows[0]['date'], date(2026, 5, 11))

    def test_headerless_file(self):
        rows = csv_io.parse_rows('11/05/2026,16,Stress\n')
        self.assertEqual(rows[0]['note'], 'Stress')

    def test_bad_rows_are_skipped(self):
        rows = csv_io.parse_rows(
            'data,gocce,nota\n'
            '# commento\n'
            'non-una-data,16,x\n'
            '11/05/2026,,x\n'
            '11/05/2026,16,ok\n'
        )
        self.assertEqual(len(rows), 1)

    def test_empty_file(self):
        self.assertEqual(csv_io.parse_rows(''), [])


class ImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='x')

    def setUp(self):
        taxonomy.seed()

    def test_legacy_import_classifies_from_the_note(self):
        result = csv_io.import_csv(self.user, LEGACY_3)
        self.assertEqual(result['created'], 3)

        night = SleepNight.objects.get(user=self.user, date=date(2026, 9, 5))
        keys = sorted(link.cause.key for link in night.cause_links.all())
        self.assertEqual(keys, ['fuori_casa', 'iperarousal', 'sonnellino_diurno'])

    def test_causes_from_the_file_are_trusted_and_confirmed(self):
        csv_io.import_csv(self.user, FULL)
        night = SleepNight.objects.get(user=self.user, date=date(2026, 11, 21))
        links = night.cause_links.all()
        self.assertEqual(links.count(), 2)
        self.assertTrue(all(link.confirmed for link in links))
        self.assertTrue(all(link.source == NightCause.IMPORTED for link in links))

    def test_strategies_are_resolved(self):
        csv_io.import_csv(self.user, FULL)
        night = SleepNight.objects.get(user=self.user, date=date(2026, 11, 21))
        self.assertEqual(
            sorted(s.key for s in night.strategies.all()),
            ['alzarsi_dal_letto', 'suoni_rilassanti'],
        )

    def test_reimport_updates_in_place(self):
        csv_io.import_csv(self.user, LEGACY_3)
        result = csv_io.import_csv(self.user, LEGACY_3)
        self.assertEqual(result['created'], 0)
        self.assertEqual(result['updated'], 3)
        self.assertEqual(SleepNight.objects.filter(user=self.user).count(), 3)

    def test_replace_wipes_first(self):
        SleepNight.objects.create(user=self.user, date=date(2020, 1, 1), drops=5)
        csv_io.import_csv(self.user, LEGACY_3, replace=True)
        self.assertEqual(SleepNight.objects.filter(user=self.user).count(), 3)

    def test_unknown_onset_value_falls_back(self):
        csv_io.import_csv(
            self.user, 'data,gocce,tipologia\n01/12/2026,16,nonsense\n')
        night = SleepNight.objects.get(user=self.user, date=date(2026, 12, 1))
        self.assertEqual(night.onset_type, SleepNight.UNKNOWN)

    def test_unknown_cause_key_creates_a_personal_category(self):
        csv_io.import_csv(
            self.user,
            'data,gocce,cause,nota\n01/12/2026,16,gatto_sul_cuscino,x\n')
        cause = SleepCause.objects.get(key='gatto_sul_cuscino')
        self.assertEqual(cause.user, self.user)

    def test_import_is_scoped_to_one_user(self):
        other = User.objects.create_user('altro', password='x')
        csv_io.import_csv(self.user, LEGACY_3)
        self.assertEqual(SleepNight.objects.filter(user=other).count(), 0)


class ExportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='x')

    def setUp(self):
        taxonomy.seed()

    def test_header_and_bom(self):
        payload = csv_io.export_csv(self.user)
        self.assertTrue(payload.startswith('\ufeff'))
        self.assertIn(','.join(csv_io.COLUMNS), payload)

    def test_round_trip_preserves_every_field(self):
        csv_io.import_csv(self.user, FULL)
        exported = csv_io.export_csv(self.user)

        other = User.objects.create_user('copia', password='x')
        csv_io.import_csv(other, exported)

        original = SleepNight.objects.get(user=self.user, date=date(2026, 11, 21))
        copy = SleepNight.objects.get(user=other, date=date(2026, 11, 21))

        for attr in ('drops', 'bedtime', 'intake_time', 'final_wake',
                     'night_wakes', 'onset_type', 'note'):
            self.assertEqual(getattr(original, attr), getattr(copy, attr), attr)
        self.assertEqual(
            sorted(link.cause.key for link in original.cause_links.all()),
            sorted(link.cause.key for link in copy.cause_links.all()),
        )

    def test_export_only_contains_the_users_own_nights(self):
        other = User.objects.create_user('altro', password='x')
        SleepNight.objects.create(user=other, date=date(2026, 1, 1), drops=99)
        self.assertNotIn('99', csv_io.export_csv(self.user))
