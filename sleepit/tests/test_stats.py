"""Statistics, checked against the real diary where the numbers are known."""
from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase

from sleepit.models import NightCause, SleepCause, SleepNight
from sleepit.services import stats

# (day-of-year date, drops) from the real export, April to December 2026.
REAL_NIGHTS = [
    ((2026, 4, 11), 20), ((2026, 4, 13), 20), ((2026, 4, 15), 20), ((2026, 4, 16), 20),
    ((2026, 4, 18), 20), ((2026, 4, 19), 20), ((2026, 4, 20), 20), ((2026, 4, 21), 16),
    ((2026, 4, 22), 20), ((2026, 4, 23), 20), ((2026, 4, 24), 20), ((2026, 4, 25), 10),
    ((2026, 4, 26), 20), ((2026, 4, 27), 20), ((2026, 4, 28), 20), ((2026, 4, 29), 16),
    ((2026, 4, 30), 16), ((2026, 5, 1), 16), ((2026, 5, 3), 16), ((2026, 5, 11), 16),
    ((2026, 5, 12), 16), ((2026, 6, 13), 16), ((2026, 6, 14), 16), ((2026, 6, 15), 16),
    ((2026, 6, 20), 16), ((2026, 7, 26), 16), ((2026, 7, 27), 16), ((2026, 8, 5), 16),
    ((2026, 8, 16), 16), ((2026, 8, 24), 16), ((2026, 8, 27), 16), ((2026, 9, 1), 16),
    ((2026, 9, 2), 16), ((2026, 9, 5), 16), ((2026, 9, 6), 16), ((2026, 9, 7), 16),
    ((2026, 9, 8), 16), ((2026, 9, 21), 16), ((2026, 10, 15), 15), ((2026, 10, 23), 15),
    ((2026, 10, 25), 15), ((2026, 11, 8), 16), ((2026, 11, 18), 16), ((2026, 11, 19), 16),
    ((2026, 11, 21), 16), ((2026, 11, 27), 16), ((2026, 11, 28), 16), ((2026, 11, 29), 16),
    ((2026, 12, 4), 16), ((2026, 12, 17), 16),
]

TODAY = date(2026, 12, 18)


class RealDataStatsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='x')
        SleepNight.objects.bulk_create([
            SleepNight(user=cls.user, date=date(*ymd), drops=drops)
            for ymd, drops in REAL_NIGHTS
        ])

    def test_total_nights(self):
        self.assertEqual(stats.summary(self.user, today=TODAY)['total'], 50)

    def test_record_free_streak_is_the_summer_gap(self):
        """35 nights between 20/06 and 26/07 — the longest break on record."""
        record = stats.summary(self.user, today=TODAY)['record_free_streak']
        self.assertEqual(record['length'], 35)
        self.assertEqual(record['start'], date(2026, 6, 21))
        self.assertEqual(record['end'], date(2026, 7, 25))
        self.assertFalse(record['ongoing'])

    def test_longest_consecutive_run(self):
        """18/04 through 01/05 is an unbroken run of 14 nights."""
        run = stats.summary(self.user, today=TODAY)['longest_run']
        self.assertEqual(run['length'], 14)
        self.assertEqual(run['start'], date(2026, 4, 18))
        self.assertEqual(run['end'], date(2026, 5, 1))

    def test_current_streak_is_zero_the_day_after_a_use(self):
        summary = stats.summary(self.user, today=TODAY)
        self.assertEqual(summary['last_date'], date(2026, 12, 17))
        self.assertEqual(summary['current_free_streak'], 0)
        self.assertEqual(summary['days_since_last'], 1)

    def test_free_nights_over_the_last_90(self):
        """19/09 to 17/12, ending the night before TODAY: 13 nights of use."""
        free = stats.summary(self.user, today=TODAY)['free_90']
        self.assertEqual((free['free'], free['total'], free['share']), (77, 90, 86))
        self.assertEqual(free['start'], date(2026, 9, 19))
        self.assertEqual(free['end'], date(2026, 12, 17))

    def test_free_nights_over_the_90_before(self):
        """21/06 to 18/09: 12 nights of use, 78 of 90 free."""
        previous = stats.summary(self.user, today=TODAY)['free_90_previous']
        self.assertEqual((previous['free'], previous['total'], previous['share']), (78, 90, 87))

    def test_the_median_gap_is_gone(self):
        """It read 0 on a diary that was 80% free: intakes come in runs."""
        self.assertNotIn('median_gap', stats.summary(self.user, today=TODAY))

    def test_nights_per_month_matches_the_export(self):
        counts = {row['label']: row['count'] for row in stats.by_period(self.user, limit=12)}
        self.assertEqual(counts['apr'], 17)
        self.assertEqual(counts['set'], 7)
        self.assertEqual(counts['nov'], 7)
        self.assertEqual(counts['dic'], 2)

    def test_dose_has_no_variance_since_may(self):
        """The reason the dose chart stopped being informative."""
        histogram = {row['drops']: row['count'] for row in stats.drops_histogram(self.user)}
        self.assertEqual(histogram[16], 33)
        self.assertEqual(histogram[20], 13)
        self.assertEqual(histogram[15], 3)
        self.assertEqual(histogram[10], 1)

    def test_moving_average_follows_the_intakes(self):
        trend = stats.trend(self.user, today=TODAY)
        self.assertEqual(len(trend['points']), 50)
        self.assertEqual(len(trend['moving_average']), 50)
        self.assertEqual(trend['moving_average'][0]['value'], 20)

    def test_range_filter_trims_the_series(self):
        trend = stats.trend(self.user, days=30, today=TODAY)
        self.assertTrue(all(p['date'] >= '2026-11-18' for p in trend['points']))

    def test_weekday_distribution_sums_to_total(self):
        distribution = stats.weekday_distribution(self.user)
        self.assertEqual(sum(distribution['counts']), 50)


class CauseStatsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='x')
        cls.bed = SleepCause.objects.create(key='letto_condiviso', label='Letto condiviso')
        cls.stress = SleepCause.objects.create(key='stress_lavoro', label='Stress lavorativo')

        # 01/09 and 02/09 carried both causes; 05/08 only the first.
        for day in (1, 2):
            night = SleepNight.objects.create(user=cls.user, date=date(2026, 9, day), drops=16)
            NightCause.objects.create(night=night, cause=cls.bed, source=NightCause.IMPORTED)
            NightCause.objects.create(night=night, cause=cls.stress, source=NightCause.IMPORTED)
        night = SleepNight.objects.create(user=cls.user, date=date(2026, 8, 5), drops=16)
        NightCause.objects.create(night=night, cause=cls.bed, source=NightCause.IMPORTED)
        SleepNight.objects.create(user=cls.user, date=date(2026, 6, 20), drops=16)

    def test_counts_and_nights_without_a_cause(self):
        result = stats.cause_counts(self.user)
        counts = {row['key']: row['count'] for row in result['causes']}
        self.assertEqual(counts['letto_condiviso'], 3)
        self.assertEqual(counts['stress_lavoro'], 2)
        self.assertEqual(result['without_cause'], 1)

    def test_co_occurrence_pairs_causes_on_the_same_night(self):
        pairs = stats.co_occurrence(self.user)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]['count'], 2)

    def test_drops_by_cause(self):
        rows = {row['label']: row['avg_drops'] for row in stats.drops_by_cause(self.user)}
        self.assertEqual(rows['Letto condiviso'], 16.0)


class EmptyStateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('empty', password='x')

    def test_summary_without_nights(self):
        summary = stats.summary(self.user, today=TODAY)
        self.assertEqual(summary['total'], 0)
        self.assertNotIn('last_date', summary)

    def test_trend_without_nights(self):
        self.assertEqual(stats.trend(self.user)['points'], [])

    def test_medication_free_nights_are_excluded_from_trend(self):
        SleepNight.objects.create(user=self.user, date=date(2026, 12, 1), drops=0)
        self.assertEqual(stats.trend(self.user)['points'], [])
        self.assertEqual(stats.summary(self.user, today=TODAY)['total'], 0)


class FreeNightsWindowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('nuovo', password='x')

    def test_no_diary_no_figure(self):
        self.assertIsNone(stats.free_nights(self.user, today=TODAY))

    def test_a_young_diary_counts_from_its_first_night(self):
        """Nights before the diary existed are not free, just unrecorded."""
        # First night 08/12; the window runs to 17/12, the night before TODAY.
        SleepNight.objects.create(user=self.user, date=date(2026, 12, 8), drops=16)
        SleepNight.objects.create(user=self.user, date=date(2026, 12, 11), drops=16)
        free = stats.free_nights(self.user, today=TODAY)
        self.assertEqual((free['free'], free['total'], free['share']), (8, 10, 80))

    def test_tonight_is_not_counted(self):
        """Tonight has not happened yet; an intake dated today stays outside."""
        SleepNight.objects.create(user=self.user, date=date(2026, 12, 1), drops=16)
        SleepNight.objects.create(user=self.user, date=TODAY, drops=16)
        free = stats.free_nights(self.user, today=TODAY)
        self.assertEqual(free['end'], date(2026, 12, 17))
        self.assertEqual(free['total'] - free['free'], 1)

    def test_a_medication_free_record_is_a_free_night(self):
        SleepNight.objects.create(user=self.user, date=date(2026, 12, 10), drops=16)
        SleepNight.objects.create(user=self.user, date=date(2026, 12, 11), drops=0)
        free = stats.free_nights(self.user, today=TODAY)
        self.assertEqual(free['total'] - free['free'], 1)

    def test_no_comparison_before_the_diary_began(self):
        SleepNight.objects.create(user=self.user, date=date(2026, 12, 1), drops=16)
        self.assertIsNone(stats.free_nights(self.user, today=TODAY, shift=90))
