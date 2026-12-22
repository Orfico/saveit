"""The hour/minute selects that replace <input type="time">.

On Android, Chrome opens its own clock dialog for a time input, sized by the
OS and unreachable from CSS. In Italian its button row is wider than the
dialog and "Imposta", the confirm button, falls off-screen.
"""
from datetime import date, time

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from sleepit.forms import SleepNightForm
from sleepit.models import SleepNight
from sleepit.widgets import SplitTimeWidget


class WidgetTests(TestCase):
    def setUp(self):
        self.widget = SplitTimeWidget()

    def read(self, **data):
        return self.widget.value_from_datadict(data, {}, 'bedtime')

    def test_both_empty_is_no_time(self):
        self.assertEqual(self.read(), '')
        self.assertEqual(self.read(bedtime_h='', bedtime_m=''), '')

    def test_hour_and_minute(self):
        self.assertEqual(self.read(bedtime_h='23', bedtime_m='20'), '23:20')

    def test_an_hour_alone_means_on_the_hour(self):
        self.assertEqual(self.read(bedtime_h='01', bedtime_m=''), '01:00')

    def test_a_minute_alone_is_not_silently_dropped(self):
        """It comes back unparseable so the field reports it."""
        self.assertEqual(self.read(bedtime_h='', bedtime_m='30'), '--:30')

    def test_decompress(self):
        self.assertEqual(self.widget.decompress(time(2, 45)), ['02', '45'])
        self.assertEqual(self.widget.decompress('23:05'), ['23', '05'])
        self.assertEqual(self.widget.decompress(None), ['', ''])

    def test_minutes_step_by_five(self):
        values = [v for v, _l in self.widget.widgets[1].choices if v]
        self.assertEqual(values[:3], ['00', '05', '10'])
        self.assertEqual(len(values), 12)

    def test_an_off_step_time_is_kept_not_rounded(self):
        """A time typed by hand or imported, e.g. 02:47, must survive an edit."""
        html = self.widget.render('intake_time', time(2, 47))
        self.assertIn('<option value="47" selected>', html)

    def test_each_select_is_labelled(self):
        html = self.widget.render('bedtime', None)
        self.assertEqual(html.count('aria-label='), 2)

    def test_no_native_time_input_is_rendered(self):
        self.assertNotIn('type="time"', self.widget.render('bedtime', time(23, 0)))


class FormTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')

    def setUp(self):
        self.client.login(username='luka', password='pw')

    def post(self, **extra):
        data = {'date': '2026-12-21', 'drops': 16, 'onset_type': 'initial', 'note': ''}
        data.update(extra)
        return self.client.post(reverse('sleepit:night_create'), data)

    def test_times_are_saved(self):
        response = self.post(bedtime_h='23', bedtime_m='20',
                             intake_time_h='00', intake_time_m='30',
                             final_wake_h='07', final_wake_m='45')
        self.assertEqual(response.status_code, 302)
        night = SleepNight.objects.get(user=self.user, date=date(2026, 12, 21))
        self.assertEqual(night.bedtime, time(23, 20))
        self.assertEqual(night.intake_time, time(0, 30))
        self.assertEqual(night.final_wake, time(7, 45))

    def test_times_stay_optional(self):
        self.assertEqual(self.post().status_code, 302)
        night = SleepNight.objects.get(user=self.user, date=date(2026, 12, 21))
        self.assertIsNone(night.bedtime)

    def test_a_minute_without_an_hour_is_an_error(self):
        response = self.post(bedtime_h='', bedtime_m='30')
        self.assertEqual(response.status_code, 200)
        self.assertIn('bedtime', response.context['form'].errors)

    def test_editing_shows_the_stored_times(self):
        night = SleepNight.objects.create(user=self.user, date=date(2026, 11, 21),
                                          drops=16, bedtime=time(23, 30))
        response = self.client.get(reverse('sleepit:night_update', args=[night.pk]))
        body = response.content.decode()
        self.assertIn('<option value="23" selected>', body)
        self.assertIn('<option value="30" selected>', body)

    def test_the_page_has_no_native_time_picker(self):
        response = self.client.get(reverse('sleepit:night_create'))
        self.assertNotContains(response, 'type="time"')

    def test_each_time_is_a_labelled_group(self):
        """One <label for> cannot point at two selects."""
        response = self.client.get(reverse('sleepit:night_create'))
        self.assertContains(response, '<fieldset', count=3)
        self.assertContains(response, '<legend class="sr-only">', count=3)

    def test_the_insomnia_type_gets_a_full_row_on_a_phone(self):
        """"Non specificato" was cut off in half a row."""
        response = self.client.get(reverse('sleepit:night_create'))
        self.assertContains(response, 'grid grid-cols-1 sm:grid-cols-2')

    def test_the_form_exposes_its_time_fields(self):
        form = SleepNightForm(user=self.user)
        self.assertEqual([f.name for f in form.time_fields],
                         ['bedtime', 'intake_time', 'final_wake'])
