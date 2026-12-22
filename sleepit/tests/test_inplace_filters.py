"""Filters switch in the page instead of reloading it.

A reload sent the reader back to the top every time a chart filter changed.
"""
import json
from datetime import date
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from sleepit.models import SleepNight

JS = Path(settings.BASE_DIR) / 'sleepit' / 'static' / 'sleepit' / 'js'


def payload(response, element_id):
    body = response.content.decode()
    start = body.index(f'id="{element_id}" type="application/json">') 
    start = body.index('>', start) + 1
    return json.loads(body[start:body.index('</script>', start)])


class DashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')
        for day in (1, 2, 20):
            SleepNight.objects.create(user=cls.user, date=date(2026, 12, day), drops=16)
        SleepNight.objects.create(user=cls.user, date=date(2026, 6, 1), drops=20)

    def setUp(self):
        self.client.login(username='luka', password='pw')

    def test_both_period_variants_are_sent(self):
        data = payload(self.client.get(reverse('sleepit:dashboard')), 'sleepitData')
        self.assertEqual(set(data['period']), {'week', 'month'})
        self.assertTrue(data['period']['week'])
        self.assertTrue(data['period']['month'])

    def test_the_whole_trend_is_sent_for_the_client_to_cut(self):
        data = payload(self.client.get(reverse('sleepit:dashboard') + '?range=30'), 'sleepitData')
        self.assertEqual(len(data['trend']['points']), 4)

    def test_the_server_date_is_sent(self):
        """The range must cut where stats.trend() would, not on the browser's clock."""
        data = payload(self.client.get(reverse('sleepit:dashboard')), 'sleepitData')
        self.assertRegex(data['today'], r'^\d{4}-\d{2}-\d{2}$')

    def test_the_query_string_still_sets_the_initial_state(self):
        data = payload(self.client.get(reverse('sleepit:dashboard') + '?period=week&range=90'),
                       'sleepitData')
        self.assertEqual(data['selected'], {'period': 'week', 'range': 90})

    def test_the_filters_no_longer_reset_each_other(self):
        """Without JavaScript the links still work, and keep the other filter."""
        response = self.client.get(reverse('sleepit:dashboard') + '?period=week&range=90')
        self.assertContains(response, 'href="?period=month&amp;range=90"')
        self.assertContains(response, 'href="?range=30&amp;period=week"')

    def test_controls_are_marked_for_the_script(self):
        response = self.client.get(reverse('sleepit:dashboard'))
        self.assertContains(response, 'data-period="week"')
        self.assertContains(response, 'data-range="30"')
        self.assertContains(response, 'aria-pressed=')

    def test_empty_states_exist_and_start_hidden(self):
        response = self.client.get(reverse('sleepit:dashboard'))
        self.assertContains(response, 'id="chartTrendEmpty" hidden')
        self.assertContains(response, 'id="chartPeriodEmpty" hidden')


class AnalyticsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')
        SleepNight.objects.create(user=cls.user, date=date(2026, 12, 1), drops=16)
        SleepNight.objects.create(user=cls.user, date=date(2025, 11, 3), drops=20)

    def setUp(self):
        self.client.login(username='luka', password='pw')

    def test_every_year_is_sent(self):
        data = payload(self.client.get(reverse('sleepit:analytics')), 'sleepitAnalytics')
        self.assertEqual(set(data['heatmap']), {'2026', '2025'})
        self.assertEqual(data['heatmap']['2025'], {'2025-11-03': 20})

    def test_the_select_no_longer_submits_on_change(self):
        response = self.client.get(reverse('sleepit:analytics'))
        self.assertNotContains(response, 'this.form.submit()')
        self.assertContains(response, 'id="yearSelect"')

    def test_without_javascript_the_form_still_works(self):
        response = self.client.get(reverse('sleepit:analytics'))
        self.assertContains(response, '<noscript><button type="submit"')

    def test_the_year_parameter_still_works(self):
        data = payload(self.client.get(reverse('sleepit:analytics') + '?year=2025'),
                       'sleepitAnalytics')
        self.assertEqual(data['year'], 2025)


class ScriptTests(TestCase):
    def setUp(self):
        self.charts = (JS / 'charts.js').read_text(encoding='utf-8')
        self.analytics = (JS / 'analytics.js').read_text(encoding='utf-8')
        self.base = (JS / 'chart-base.js').read_text(encoding='utf-8')

    def test_switching_keeps_the_url_in_sync_without_navigating(self):
        for source in (self.charts, self.analytics):
            self.assertIn('replaceState', source)
            self.assertNotIn('location.href =', source)
            self.assertNotIn('location.reload', source)

    def test_the_filter_links_are_intercepted(self):
        self.assertIn('preventDefault', self.charts)

    def test_a_canvas_can_be_redrawn(self):
        """Chart.js refuses a second chart on a canvas in use."""
        self.assertIn('Chart.getChart', self.base)
        self.assertIn('previous.destroy()', self.base)

    def test_destroyed_charts_leave_the_registry(self):
        """Otherwise retheme() would call update() on a destroyed chart."""
        self.assertIn('function forget', self.base)

    def test_the_calendar_is_not_built_from_markup(self):
        """The year now comes from the page, so no string goes into innerHTML."""
        self.assertNotIn('.innerHTML =', self.analytics)
        self.assertIn('createElementNS', self.analytics)

    def test_only_years_the_server_sent_are_drawn(self):
        self.assertIn('hasOwnProperty.call(d.heatmap', self.analytics)

    def test_the_calendar_follows_the_theme_toggle(self):
        self.assertIn('base.onRetheme(renderHeatmap)', self.analytics)
