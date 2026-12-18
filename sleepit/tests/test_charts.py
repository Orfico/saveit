"""Chart rendering details that only show up on a narrow screen."""
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

JS = Path(settings.BASE_DIR) / 'sleepit' / 'static' / 'sleepit' / 'js'


class LegendTests(TestCase):
    """A legend pinned to the right is clipped by the canvas on a phone.

    "Difficoltà di addormentamento" came out as "Difficoltà di addormentam".
    """

    def setUp(self):
        self.sources = {p.name: p.read_text(encoding='utf-8') for p in JS.glob('*.js')}

    def test_no_chart_pins_its_legend_to_the_side(self):
        for name, source in self.sources.items():
            with self.subTest(name=name):
                self.assertNotIn("position: 'right'", source)

    def test_the_position_is_chosen_from_the_available_width(self):
        base = self.sources['chart-base.js']
        self.assertIn('SIDE_LEGEND_MIN_WIDTH', base)
        self.assertIn("'bottom'", base)

    def test_rotating_the_phone_is_handled(self):
        """Chart.js resizes the canvas but never moves the legend."""
        base = self.sources['chart-base.js']
        self.assertIn("addEventListener('resize'", base)
        self.assertIn('chart.update()', base)

    def test_only_the_doughnut_still_needs_a_side_legend(self):
        """Causes-by-domain became bars, which label themselves on the axis."""
        self.assertEqual(self.sources['analytics.js'].count('sideLegend: true'), 1)


class LongLabelTests(TestCase):
    def setUp(self):
        self.sources = {p.name: p.read_text(encoding='utf-8') for p in JS.glob('*.js')}

    def test_category_labels_are_capped(self):
        """A horizontal bar puts its labels on the y axis, where a name like
        'Risveglio per minzione' squeezes the bars off the canvas."""
        self.assertIn('categoryTicks', self.sources['charts.js'])
        self.assertIn('categoryTicks', self.sources['analytics.js'])

    def test_the_whole_name_survives_in_the_tooltip(self):
        """Truncation is only acceptable if the full text stays reachable."""
        self.assertIn('fullLabelTooltip', self.sources['charts.js'])
        self.assertIn('fullLabelTooltip', self.sources['analytics.js'])

    def test_the_cap_follows_the_available_width(self):
        """A desktop has room for the whole label and should truncate nothing."""
        base = self.sources['chart-base.js']
        self.assertIn('tickBudget', base)
        self.assertIn('LABEL_WIDTH_SHARE', base)
        self.assertIn('…', base)


class SetupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')

    def setUp(self):
        self.client.login(username='luka', password='pw')

    def test_the_shared_setup_loads_before_the_page_scripts(self):
        response = self.client.get(reverse('sleepit:analytics'))
        body = response.content.decode()
        self.assertLess(body.index('chart-base.js'), body.index('analytics.js'))

    def test_chartjs_loads_before_the_shared_setup(self):
        response = self.client.get(reverse('sleepit:dashboard'))
        body = response.content.decode()
        self.assertLess(body.index('chart.umd.min.js'), body.index('chart-base.js'))

    def test_the_legend_charts_get_room_for_a_bottom_legend(self):
        response = self.client.get(reverse('sleepit:analytics'))
        self.assertContains(response, 'h-64 sm:h-52')

    def test_the_theme_defaults_are_set_once(self):
        """They used to be copy-pasted into both page scripts."""
        sources = {p.name: p.read_text(encoding='utf-8') for p in JS.glob('*.js')}
        setters = sum(s.count('Chart.defaults.font.family') for s in sources.values())
        self.assertEqual(setters, 1)


class DarkThemeTests(TestCase):
    """Chart.js defaults are built for a white page and leak into dark mode."""

    def setUp(self):
        self.base = (JS / 'chart-base.js').read_text(encoding='utf-8')

    def test_arc_separators_follow_the_card(self):
        """Slices are separated with white by default: a bright outline on dark."""
        self.assertIn('surface', self.base)
        self.assertIn('Chart.defaults.elements.arc.borderColor', self.base)

    def test_the_default_grid_colour_is_themed(self):
        """Catches any scale not coloured by hand."""
        self.assertIn('Chart.defaults.borderColor', self.base)


class ChartTypeTests(TestCase):
    """Causes-by-domain was a polar area, where every slice has the same angle
    and only the radius carries the value: 24 against 21 reads as a third
    bigger. Its radial labels also sat under the slices."""

    def setUp(self):
        self.sources = {p.name: p.read_text(encoding='utf-8') for p in JS.glob('*.js')}

    def test_no_chart_is_built_on_a_radial_axis(self):
        for name, source in self.sources.items():
            with self.subTest(name=name):
                self.assertNotIn("type: 'polarArea'", source)
                self.assertNotIn("type: 'radar'", source)

    def test_domains_are_ordered_largest_first(self):
        """A ranked bar chart can be read at a glance; a polar area cannot."""
        self.assertIn('d.domains[b] - d.domains[a]', self.sources['analytics.js'])

    def test_each_domain_keeps_its_own_colour(self):
        self.assertIn('PALETTE[i % PALETTE.length]', self.sources['analytics.js'])


class ThemeToggleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')

    def setUp(self):
        self.client.login(username='luka', password='pw')

    def test_the_toggle_repaints_the_charts(self):
        """A canvas keeps the colours it was painted with; CSS cannot reach it."""
        response = self.client.get(reverse('sleepit:analytics'))
        self.assertContains(response, 'SleepItCharts.retheme()')

    def test_retheme_covers_scales_and_arcs(self):
        base = (JS / 'chart-base.js').read_text(encoding='utf-8')
        block = base[base.index('function retheme'):]
        for needle in ['grid.color', 'angleLines.color', 'ticks.color',
                       'ARC_TYPES', 'chart.update']:
            with self.subTest(needle=needle):
                self.assertIn(needle, block)
