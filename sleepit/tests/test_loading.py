"""Busy states for uploads, downloads and slow form submits."""
from datetime import date
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from sleepit.models import SleepNight

SCRIPT = (Path(settings.BASE_DIR) / 'sleepit' / 'static' / 'sleepit'
          / 'js' / 'loading.js')


class DownloadTokenTests(TestCase):
    """A download causes no navigation, so the server has to confirm it started."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')
        SleepNight.objects.create(user=cls.user, date=date(2026, 12, 1), drops=16)

    def setUp(self):
        self.client.login(username='luka', password='pw')

    def test_the_token_comes_back_as_a_cookie(self):
        response = self.client.get(reverse('sleepit:export'), {'t': 'abc123'})
        self.assertEqual(response.cookies['sleepit_download'].value, 'abc123')

    def test_the_cookie_is_short_lived(self):
        response = self.client.get(reverse('sleepit:export'), {'t': 'abc123'})
        self.assertEqual(response.cookies['sleepit_download']['max-age'], 60)

    def test_the_cookie_is_readable_by_the_page(self):
        """The polling that stops the spinner runs in JavaScript."""
        response = self.client.get(reverse('sleepit:export'), {'t': 'abc123'})
        self.assertFalse(response.cookies['sleepit_download']['httponly'])

    def test_a_junk_token_is_ignored_not_reflected(self):
        for token in ['a b', 'a;b', 'a\nb', 'x' * 41, '<script>', '']:
            with self.subTest(token=token):
                response = self.client.get(reverse('sleepit:export'), {'t': token})
                self.assertNotIn('sleepit_download', response.cookies)

    def test_the_file_is_served_either_way(self):
        for params in ({}, {'t': 'abc123'}):
            with self.subTest(params=params):
                response = self.client.get(reverse('sleepit:export'), params)
                self.assertEqual(response.status_code, 200)
                self.assertIn('attachment', response['Content-Disposition'])


class MarkupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')
        cls.night = SleepNight.objects.create(
            user=cls.user, date=date(2026, 12, 1), drops=16)

    def setUp(self):
        self.client.login(username='luka', password='pw')

    def test_the_script_is_loaded_on_every_page(self):
        for name, args in [('dashboard', []), ('night_list', []), ('data', []),
                           ('causes', []), ('analytics', []),
                           ('night_update', [self.night.pk])]:
            with self.subTest(name=name):
                response = self.client.get(reverse(f'sleepit:{name}', args=args))
                self.assertContains(response, 'sleepit/js/loading.js')

    def test_a_default_label_is_available_to_the_script(self):
        response = self.client.get(reverse('sleepit:dashboard'))
        self.assertContains(response, 'data-loading-label=')

    def test_the_export_link_is_marked_as_a_download(self):
        response = self.client.get(reverse('sleepit:data'))
        self.assertContains(response, 'data-download')

    def test_the_slow_actions_carry_their_own_label(self):
        response = self.client.get(reverse('sleepit:causes'))
        self.assertContains(response, 'data-loading=')

    def test_the_file_input_reports_the_chosen_name(self):
        response = self.client.get(reverse('sleepit:data'))
        self.assertContains(response, 'data-filename-target="chosenFile"')
        self.assertContains(response, 'id="chosenFile"')


class ScriptTests(TestCase):
    """Behaviours that are easy to lose in a refactor."""

    def setUp(self):
        self.source = SCRIPT.read_text(encoding='utf-8')

    def test_disabling_is_deferred_so_the_form_still_serialises(self):
        self.assertIn('setTimeout', self.source)

    def test_the_back_button_clears_the_spinner(self):
        """The bfcache restores the DOM, spinner and disabled button included."""
        self.assertIn('pageshow', self.source)
        self.assertIn('persisted', self.source)

    def test_reduced_motion_is_respected(self):
        self.assertIn('prefers-reduced-motion', self.source)

    def test_the_download_poll_gives_up(self):
        self.assertIn('DOWNLOAD_TIMEOUT', self.source)
