"""Busy states in SaveIt, using the loader shared with SleepIt."""
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import Category, Transaction

SCRIPT = Path(settings.BASE_DIR) / 'static' / 'js' / 'loading.js'


class SharedScriptTests(TestCase):
    def test_the_loader_lives_at_project_level(self):
        """Neither app reaches into the other's static files for it."""
        self.assertTrue(SCRIPT.is_file(), SCRIPT)
        self.assertIn(settings.BASE_DIR / 'static', settings.STATICFILES_DIRS)

    def test_the_source_directory_is_tracked(self):
        """'/static/' used to be gitignored, which would swallow shared assets."""
        ignored = (Path(settings.BASE_DIR) / '.gitignore').read_text(encoding='utf-8')
        self.assertNotIn('\n/static/\n', ignored)


class DownloadMarkerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')
        category = Category.objects.create(name='Food', user=cls.user)
        Transaction.objects.create(
            user=cls.user, category=category,
            amount=Decimal('-10.00'), date=date(2026, 12, 1))

    def setUp(self):
        self.client.login(username='luka', password='pw')

    def test_the_export_leaves_a_marker(self):
        response = self.client.get(reverse('core:transactions_export'))
        self.assertEqual(response.cookies['download_started'].value, '1')

    def test_the_marker_is_readable_and_short_lived(self):
        response = self.client.get(reverse('core:transactions_export'))
        cookie = response.cookies['download_started']
        self.assertFalse(cookie['httponly'])
        self.assertEqual(cookie['max-age'], 60)

    def test_the_file_is_still_served(self):
        response = self.client.get(reverse('core:transactions_export'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/csv')


class MarkupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')

    def setUp(self):
        self.client.login(username='luka', password='pw')

    def test_the_script_is_loaded(self):
        response = self.client.get(reverse('core:dashboard'))
        self.assertContains(response, 'js/loading.js')

    def test_a_default_label_is_available(self):
        response = self.client.get(reverse('core:dashboard'))
        self.assertContains(response, 'data-loading-label=')

    def test_the_export_link_is_marked_as_a_download(self):
        response = self.client.get(reverse('core:transaction_list'))
        self.assertContains(response, 'data-download')

    def test_key_actions_carry_a_label(self):
        for name in ['transaction_create', 'categories_list', 'settings']:
            with self.subTest(name=name):
                response = self.client.get(reverse(f'core:{name}'))
                self.assertContains(response, 'data-loading=')

    def test_the_loyalty_modal_keeps_its_own_handling(self):
        """It submits through fetch from a button outside the form."""
        response = self.client.get(reverse('core:loyalty_cards_list'))
        self.assertContains(response, 'data-no-loading')

    def test_the_sync_modal_no_longer_rolls_its_own_spinner(self):
        """Two handlers on one submit would fight over the button's contents."""
        response = self.client.get(reverse('core:transaction_list'))
        self.assertNotContains(response, "btn.innerHTML = spinner")


class ScriptBehaviourTests(TestCase):
    """Things a refactor would quietly drop."""

    def setUp(self):
        self.source = SCRIPT.read_text(encoding='utf-8')

    def test_a_cancelled_confirm_leaves_the_button_alone(self):
        """Several SaveIt forms use onsubmit="return confirm(...)". The submit
        event still fires when the user says no."""
        self.assertIn('defaultPrevented', self.source)

    def test_icon_only_buttons_get_no_text(self):
        """The inline delete button in the transaction list is a 36px square."""
        self.assertIn('iconOnly', self.source)

    def test_no_markup_is_assembled_from_strings(self):
        self.assertNotIn('innerHTML', self.source)

    def test_the_back_button_clears_the_spinner(self):
        self.assertIn('persisted', self.source)
