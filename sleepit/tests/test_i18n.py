"""Translation catalogue checks.

The placeholder test is the one that matters: a %(name)s that differs between
msgid and msgstr raises only when that particular message fires, which in
practice means in production, on an error path.
"""
import gettext as gettext_module
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import translation

LOCALES = ['it', 'fr']
PLACEHOLDER = re.compile(r'%\([^)]+\)[sd]|%[sd]')

# A sample of SleepIt's own interface, spread across templates and Python.
SAMPLE = [
    'Sleep diary', 'Record a night', 'At a glance', 'Nights of use per period',
    'Drops per night', 'Most frequent causes', 'Recent nights', 'Night of',
    'Insomnia type', 'Cause taxonomy', 'Unrecognised fragments', 'Timings',
    'Data and backup', 'Download CSV', 'Night saved.', 'Trouble falling asleep',
    'Please wait…', 'Preparing the file…', 'Importing…', 'Saving…',
    # Not 'Minutes': it is spelt the same in French, so an untranslated
    # entry and a correct one look identical to this check.
    'Hour', 'Year', 'No intakes in this period.',
]


def catalogue(lang):
    return gettext_module.translation(
        'django', localedir=str(Path(settings.BASE_DIR) / 'locale'),
        languages=[lang],
    )


class CatalogueTests(TestCase):
    def test_compiled_catalogues_exist(self):
        """The .mo files are committed: the deploy never runs compilemessages."""
        for lang in LOCALES:
            path = Path(settings.BASE_DIR) / 'locale' / lang / 'LC_MESSAGES' / 'django.mo'
            with self.subTest(lang=lang):
                self.assertTrue(path.is_file(), path)

    def test_sleepit_strings_are_translated(self):
        for lang in LOCALES:
            cat = catalogue(lang)
            for msgid in SAMPLE:
                with self.subTest(lang=lang, msgid=msgid):
                    self.assertNotEqual(
                        cat.gettext(msgid), msgid,
                        f'{msgid!r} is still untranslated in {lang}',
                    )

    def test_placeholders_survive_translation(self):
        for lang in LOCALES:
            cat = catalogue(lang)
            for msgid, msgstr in cat._catalog.items():
                if not isinstance(msgid, str) or not msgid or not msgstr:
                    continue
                with self.subTest(lang=lang, msgid=msgid):
                    self.assertEqual(
                        sorted(PLACEHOLDER.findall(msgid)),
                        sorted(PLACEHOLDER.findall(msgstr)),
                        f'placeholders differ in {lang}: {msgid!r} -> {msgstr!r}',
                    )

    def test_a_message_with_placeholders_formats(self):
        with translation.override('it'):
            rendered = translation.gettext(
                '%(created)d nights added, %(updated)d updated, '
                '%(classified)d causes assigned.'
            ) % {'created': 2, 'updated': 1, 'classified': 3}
        self.assertIn('2', rendered)
        self.assertIn('3', rendered)


class RenderedPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')

    def setUp(self):
        self.client.login(username='luka', password='pw')

    def test_dashboard_is_italian_for_an_italian_browser(self):
        response = self.client.get(reverse('sleepit:dashboard'),
                                   headers={'accept-language': 'it'})
        body = response.content.decode()
        self.assertIn('Diario del sonno', body)
        self.assertIn('Registra una notte', body)
        self.assertNotIn('Sleep diary', body)

    def test_dashboard_is_french_for_a_french_browser(self):
        response = self.client.get(reverse('sleepit:dashboard'),
                                   headers={'accept-language': 'fr'})
        body = response.content.decode()
        self.assertIn('Journal du sommeil', body)
        self.assertNotIn('Sleep diary', body)

    def test_english_is_untouched(self):
        response = self.client.get(reverse('sleepit:dashboard'),
                                   headers={'accept-language': 'en'})
        self.assertContains(response, 'Sleep diary')
