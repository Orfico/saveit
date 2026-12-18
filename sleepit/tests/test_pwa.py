"""PWA assets and the way into the app from SaveIt."""
import json
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

STATIC = Path(settings.BASE_DIR) / 'sleepit' / 'static' / 'sleepit'


class ManifestTests(TestCase):
    def setUp(self):
        self.manifest = json.loads((STATIC / 'manifest.json').read_text(encoding='utf-8'))

    def test_scope_and_start_url_are_the_app(self):
        """A separate scope is what earns SleepIt its own home-screen icon."""
        self.assertEqual(self.manifest['start_url'], '/sleep/')
        self.assertEqual(self.manifest['scope'], '/sleep/')

    def test_standalone_display(self):
        self.assertEqual(self.manifest['display'], 'standalone')

    def test_declared_icons_actually_exist(self):
        """SaveIt's manifest declares a 512 icon that is not in the repo."""
        for icon in self.manifest['icons']:
            with self.subTest(src=icon['src']):
                relative = icon['src'].removeprefix('/static/sleepit/')
                self.assertTrue((STATIC / relative).is_file(), icon['src'])

    def test_icons_cover_both_required_sizes(self):
        sizes = {icon['sizes'] for icon in self.manifest['icons']}
        self.assertEqual(sizes, {'192x192', '512x512'})

    def test_icons_are_maskable(self):
        for icon in self.manifest['icons']:
            self.assertIn('maskable', icon['purpose'])

    def test_shortcut_targets_resolve(self):
        for shortcut in self.manifest.get('shortcuts', []):
            with self.subTest(url=shortcut['url']):
                response = self.client.get(shortcut['url'])
                self.assertNotEqual(response.status_code, 404)

    def test_theme_colour_matches_the_template(self):
        base = (Path(settings.BASE_DIR) / 'sleepit' / 'templates' / 'sleepit' /
                'base.html').read_text(encoding='utf-8')
        self.assertIn(f'content="{self.manifest["theme_color"]}"', base)


class ServiceWorkerTests(TestCase):
    def test_root_service_worker_is_served(self):
        response = self.client.get('/sw.js')
        self.assertEqual(response.status_code, 200)

    def test_sleepit_registers_the_same_root_worker(self):
        """One worker at the root already covers /sleep/; a second would fight it."""
        script = (STATIC / 'js' / 'register-sw.js').read_text(encoding='utf-8')
        self.assertIn("register('/sw.js')", script)


class EntryPointTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')

    def setUp(self):
        self.client.login(username='luka', password='pw')

    def test_saveit_nav_links_to_sleepit(self):
        """Without this an existing user has to type /sleep/ by hand."""
        response = self.client.get(reverse('core:dashboard'))
        self.assertContains(response, reverse('sleepit:dashboard'))

    @override_settings(SLEEPIT_ENABLED=False)
    def test_saveit_still_renders_with_the_flag_off(self):
        """The guard is what stops a disabled app from breaking SaveIt.

        Asserts on the link, not on the word: "SleepIt" also appears in a
        comment in the base template, which says nothing about the nav.
        """
        response = self.client.get(reverse('core:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'href="/sleep/"')

    def test_an_existing_saveit_user_needs_no_enabling(self):
        """Same auth table: one account, both apps, nothing to switch on."""
        response = self.client.get(reverse('sleepit:dashboard'))
        self.assertEqual(response.status_code, 200)

    def test_the_profile_is_created_on_first_visit(self):
        from sleepit.models import SleepProfile

        self.assertFalse(SleepProfile.objects.filter(user=self.user).exists())
        self.client.get(reverse('sleepit:dashboard'))
        self.assertTrue(SleepProfile.objects.filter(user=self.user).exists())

    def test_sleepit_links_back_to_saveit(self):
        response = self.client.get(reverse('sleepit:dashboard'))
        self.assertContains(response, reverse('core:dashboard'))
