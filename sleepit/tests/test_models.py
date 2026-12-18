from datetime import date, time

from django.contrib.auth.models import User
from django.db.utils import IntegrityError
from django.test import TestCase

from sleepit.models import NightCause, SleepCause, SleepNight


class SleepNightModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='x')

    def test_zero_drops_is_a_valid_night(self):
        night = SleepNight.objects.create(user=self.user, date=date(2026, 12, 1), drops=0)
        self.assertFalse(night.took_medication)

    def test_one_night_per_date(self):
        SleepNight.objects.create(user=self.user, date=date(2026, 12, 1), drops=16)
        with self.assertRaises(IntegrityError):
            SleepNight.objects.create(user=self.user, date=date(2026, 12, 1), drops=15)

    def test_small_hours_belong_to_the_night_before(self):
        """02:45 on the night of the 18th is the 19th by the calendar."""
        night = SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 18), drops=16, intake_time=time(2, 45),
        )
        self.assertEqual(night.intake_at.date(), date(2026, 11, 19))

    def test_evening_times_stay_on_the_same_day(self):
        night = SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 19), drops=16, bedtime=time(23, 0),
        )
        self.assertEqual(night.bedtime_at.date(), date(2026, 11, 19))

    def test_latency_crosses_midnight(self):
        """19/11: in bed at 23:00, took it around 01:00 — two hours, not minus 22."""
        night = SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 19), drops=16,
            bedtime=time(23, 0), intake_time=time(1, 0),
        )
        self.assertEqual(night.intake_latency_minutes, 120)

    def test_latency_is_none_without_both_times(self):
        night = SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 19), drops=16, bedtime=time(23, 0),
        )
        self.assertIsNone(night.intake_latency_minutes)

    def test_time_in_bed(self):
        night = SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 21), drops=16,
            bedtime=time(23, 30), final_wake=time(7, 45),
        )
        self.assertEqual(night.time_in_bed_minutes, 495)


class NightCauseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='x')
        cls.cause = SleepCause.objects.create(key='caldo', label='Caldo')

    def test_manual_links_are_confirmed_on_save(self):
        night = SleepNight.objects.create(user=self.user, date=date(2026, 12, 1), drops=16)
        link = NightCause.objects.create(
            night=night, cause=self.cause, source=NightCause.MANUAL,
        )
        self.assertTrue(link.confirmed)
        self.assertEqual(link.confidence, 1)

    def test_suggested_links_start_unconfirmed(self):
        night = SleepNight.objects.create(user=self.user, date=date(2026, 12, 2), drops=16)
        link = NightCause.objects.create(
            night=night, cause=self.cause, source=NightCause.RULE, confidence=1,
        )
        self.assertFalse(link.confirmed)
