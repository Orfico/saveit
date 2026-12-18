"""SaveIt's PWA icon set.

Added after the manifest was found declaring a 512 icon that was not in the
repo, while icon-192.png was in fact a 512px file served under the 192 name.
"""
import json
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from PIL import Image

STATIC = Path(settings.BASE_DIR) / 'core' / 'static' / 'core'


class ManifestIconTests(TestCase):
    def setUp(self):
        self.manifest = json.loads((STATIC / 'manifest.json').read_text(encoding='utf-8'))

    def _path(self, src):
        return STATIC / src.removeprefix('/static/core/')

    def test_every_declared_icon_exists(self):
        for icon in self.manifest['icons']:
            with self.subTest(src=icon['src']):
                self.assertTrue(self._path(icon['src']).is_file(), icon['src'])

    def test_each_icon_is_the_size_it_claims(self):
        """A 512px file served as 192x192 makes the browser pick badly."""
        for icon in self.manifest['icons']:
            with self.subTest(src=icon['src']):
                expected = tuple(int(n) for n in icon['sizes'].split('x'))
                self.assertEqual(Image.open(self._path(icon['src'])).size, expected)

    def test_maskable_icons_are_opaque(self):
        """Android crops a maskable icon; transparency shows through the corners."""
        for icon in self.manifest['icons']:
            if 'maskable' not in icon['purpose']:
                continue
            with self.subTest(src=icon['src']):
                image = Image.open(self._path(icon['src'])).convert('RGBA')
                alpha = image.getchannel('A')
                self.assertEqual(alpha.getextrema()[0], 255,
                                 f'{icon["src"]} has transparent pixels')

    def test_both_required_sizes_are_offered_for_each_purpose(self):
        for purpose in ('any', 'maskable'):
            sizes = {i['sizes'] for i in self.manifest['icons']
                     if purpose in i['purpose']}
            with self.subTest(purpose=purpose):
                self.assertEqual(sizes, {'192x192', '512x512'})

    def test_service_worker_precaches_an_icon_that_exists(self):
        """cache.addAll rejects as a whole, so one missing asset breaks install."""
        source = (STATIC / 'js' / 'sw.js').read_text(encoding='utf-8')
        block = source.split('STATIC_ASSETS = [')[1].split(']')[0]
        for raw in block.split(','):
            asset = raw.strip().strip("'\"")
            if not asset.startswith('/static/core/'):
                continue
            with self.subTest(asset=asset):
                self.assertTrue(self._path(asset).is_file(), asset)
