from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from sleepit.models import (
    CauseAlias,
    NightCause,
    SleepCause,
    SleepNight,
    SleepProfile,
    UnmatchedSegment,
)
from sleepit.services import taxonomy


class AccessControlTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')
        cls.other = User.objects.create_user('altro', password='pw')
        cls.night = SleepNight.objects.create(
            user=cls.other, date=date(2026, 12, 1), drops=16,
        )

    def test_every_page_requires_login(self):
        for name in ['dashboard', 'night_list', 'night_create', 'analytics',
                     'causes', 'data', 'export']:
            with self.subTest(name=name):
                response = self.client.get(reverse(f'sleepit:{name}'))
                self.assertEqual(response.status_code, 302)
                self.assertIn('/login/', response.url)

    def test_another_users_night_is_not_reachable(self):
        self.client.login(username='luka', password='pw')
        response = self.client.get(
            reverse('sleepit:night_update', args=[self.night.pk]))
        self.assertEqual(response.status_code, 404)

    def test_another_users_night_cannot_be_deleted(self):
        self.client.login(username='luka', password='pw')
        response = self.client.post(
            reverse('sleepit:night_delete', args=[self.night.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(SleepNight.objects.filter(pk=self.night.pk).exists())


class PageRenderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')
        for day, drops in [(1, 16), (5, 16), (12, 15)]:
            SleepNight.objects.create(
                user=cls.user, date=date(2026, 12, day), drops=drops, note='Umidità',
            )

    def setUp(self):
        taxonomy.seed()
        self.client.login(username='luka', password='pw')

    def test_dashboard(self):
        response = self.client.get(reverse('sleepit:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'sleepit/dashboard.html')
        self.assertIn('chart_data', response.context)

    def test_dashboard_does_not_extend_the_saveit_base(self):
        """The boundary shows up in the templates too."""
        response = self.client.get(reverse('sleepit:dashboard'))
        self.assertTemplateUsed(response, 'sleepit/base.html')
        self.assertTemplateNotUsed(response, 'base.html')

    def test_history(self):
        response = self.client.get(reverse('sleepit:night_list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['nights']), 3)

    def test_analytics(self):
        response = self.client.get(reverse('sleepit:analytics'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(2026, response.context['available_years'])

    def test_causes(self):
        response = self.client.get(reverse('sleepit:causes'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(len(response.context['causes']) > 0)

    def test_data(self):
        response = self.client.get(reverse('sleepit:data'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['night_count'], 3)

    def test_dashboard_survives_an_empty_diary(self):
        SleepNight.objects.filter(user=self.user).delete()
        response = self.client.get(reverse('sleepit:dashboard'))
        self.assertEqual(response.status_code, 200)

    def test_range_and_period_filters_are_robust(self):
        for query in ['?range=30', '?range=90', '?range=abc', '?period=week', '?period=x']:
            with self.subTest(query=query):
                response = self.client.get(reverse('sleepit:dashboard') + query)
                self.assertEqual(response.status_code, 200)


class NightCrudTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')

    def setUp(self):
        taxonomy.seed()
        self.client.login(username='luka', password='pw')

    def test_create(self):
        response = self.client.post(reverse('sleepit:night_create'), {
            'date': '2026-12-17', 'drops': 16, 'onset_type': 'unknown',
            'note': 'Serie TV fino alle 23',
        })
        self.assertEqual(response.status_code, 302)
        night = SleepNight.objects.get(user=self.user, date=date(2026, 12, 17))
        self.assertEqual(night.drops, 16)
        # The note was parsed because no cause was picked by hand.
        self.assertTrue(night.cause_links.exists())

    def test_create_with_zero_drops(self):
        self.client.post(reverse('sleepit:night_create'), {
            'date': '2026-12-16', 'drops': 0, 'onset_type': 'unknown', 'note': '',
        })
        night = SleepNight.objects.get(user=self.user, date=date(2026, 12, 16))
        self.assertFalse(night.took_medication)

    def test_duplicate_date_is_rejected(self):
        SleepNight.objects.create(user=self.user, date=date(2026, 12, 17), drops=16)
        response = self.client.post(reverse('sleepit:night_create'), {
            'date': '2026-12-17', 'drops': 15, 'onset_type': 'unknown', 'note': '',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context['form'], 'date',
                             'A night is already recorded for this date.')

    def test_editing_keeps_its_own_date(self):
        night = SleepNight.objects.create(user=self.user, date=date(2026, 12, 17), drops=16)
        response = self.client.post(reverse('sleepit:night_update', args=[night.pk]), {
            'date': '2026-12-17', 'drops': 20, 'onset_type': 'initial', 'note': '',
        })
        self.assertEqual(response.status_code, 302)
        night.refresh_from_db()
        self.assertEqual(night.drops, 20)
        self.assertEqual(night.onset_type, 'initial')

    def test_picking_causes_by_hand_marks_them_manual(self):
        cause = SleepCause.objects.get(key='caldo', user=None)
        self.client.post(reverse('sleepit:night_create'), {
            'date': '2026-12-15', 'drops': 16, 'onset_type': 'unknown',
            'note': '', 'causes': [cause.pk],
        })
        link = NightCause.objects.get(night__date=date(2026, 12, 15))
        self.assertEqual(link.source, NightCause.MANUAL)
        self.assertTrue(link.confirmed)

    def test_removing_a_cause_on_edit(self):
        cause = SleepCause.objects.get(key='caldo', user=None)
        night = SleepNight.objects.create(user=self.user, date=date(2026, 12, 14), drops=16)
        NightCause.objects.create(night=night, cause=cause, source=NightCause.MANUAL)

        self.client.post(reverse('sleepit:night_update', args=[night.pk]), {
            'date': '2026-12-14', 'drops': 16, 'onset_type': 'unknown', 'note': '',
        })
        self.assertFalse(night.cause_links.exists())

    def test_delete(self):
        night = SleepNight.objects.create(user=self.user, date=date(2026, 12, 13), drops=16)
        self.client.post(reverse('sleepit:night_delete', args=[night.pk]))
        self.assertFalse(SleepNight.objects.filter(pk=night.pk).exists())


class TaxonomyManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')

    def setUp(self):
        taxonomy.seed()
        self.client.login(username='luka', password='pw')

    def test_add_a_personal_category(self):
        self.client.post(reverse('sleepit:cause_create'),
                         {'label': 'Gatto sul letto', 'domain': 'environmental'})
        cause = SleepCause.objects.get(label='Gatto sul letto')
        self.assertEqual(cause.user, self.user)
        self.assertEqual(cause.key, 'gatto_sul_letto')

    def test_add_an_alias(self):
        cause = SleepCause.objects.get(key='caldo', user=None)
        self.client.post(reverse('sleepit:alias_create'),
                         {'cause': cause.pk, 'pattern': 'afoso', 'match_type': 'substring'})
        self.assertTrue(
            CauseAlias.objects.filter(pattern='afoso', user=self.user).exists())

    def test_merge_moves_nights_and_drops_the_source(self):
        source = SleepCause.objects.create(key='stress_x', label='Stress X', user=self.user)
        target = SleepCause.objects.get(key='stress_lavoro', user=None)
        night = SleepNight.objects.create(user=self.user, date=date(2026, 12, 1), drops=16)
        NightCause.objects.create(night=night, cause=source, source=NightCause.MANUAL)

        self.client.post(reverse('sleepit:cause_merge'),
                         {'source': source.pk, 'target': target.pk})

        self.assertFalse(SleepCause.objects.filter(pk=source.pk).exists())
        self.assertEqual(night.cause_links.get().cause, target)

    def test_merge_refuses_a_system_category_as_source(self):
        source = SleepCause.objects.get(key='caldo', user=None)
        target = SleepCause.objects.get(key='umidita', user=None)
        self.client.post(reverse('sleepit:cause_merge'),
                         {'source': source.pk, 'target': target.pk})
        self.assertTrue(SleepCause.objects.filter(pk=source.pk).exists())

    def test_merge_collapses_a_duplicate_instead_of_crashing(self):
        source = SleepCause.objects.create(key='stress_x', label='Stress X', user=self.user)
        target = SleepCause.objects.get(key='stress_lavoro', user=None)
        night = SleepNight.objects.create(user=self.user, date=date(2026, 12, 1), drops=16)
        NightCause.objects.create(night=night, cause=source, source=NightCause.MANUAL)
        NightCause.objects.create(night=night, cause=target, source=NightCause.MANUAL)

        self.client.post(reverse('sleepit:cause_merge'),
                         {'source': source.pk, 'target': target.pk})
        self.assertEqual(night.cause_links.count(), 1)

    def test_confirming_a_suggestion(self):
        cause = SleepCause.objects.get(key='caldo', user=None)
        night = SleepNight.objects.create(user=self.user, date=date(2026, 12, 1), drops=16)
        link = NightCause.objects.create(night=night, cause=cause, source=NightCause.RULE)

        self.client.post(reverse('sleepit:cause_confirm', args=[link.pk]))
        link.refresh_from_db()
        self.assertTrue(link.confirmed)

    def test_rejecting_a_suggestion(self):
        cause = SleepCause.objects.get(key='caldo', user=None)
        night = SleepNight.objects.create(user=self.user, date=date(2026, 12, 1), drops=16)
        link = NightCause.objects.create(night=night, cause=cause, source=NightCause.RULE)

        self.client.post(reverse('sleepit:cause_confirm', args=[link.pk]),
                         {'action': 'reject'})
        self.assertFalse(NightCause.objects.filter(pk=link.pk).exists())

    def test_dismissing_an_unmatched_fragment(self):
        segment = UnmatchedSegment.objects.create(user=self.user, text='qualcosa')
        self.client.post(reverse('sleepit:segment_dismiss', args=[segment.pk]))
        self.assertFalse(UnmatchedSegment.objects.filter(pk=segment.pk).exists())

    def test_reclassify_reparses_every_note(self):
        SleepNight.objects.create(
            user=self.user, date=date(2026, 12, 1), drops=16, note='Umidità')
        self.client.post(reverse('sleepit:reclassify'))
        self.assertTrue(NightCause.objects.filter(night__user=self.user).exists())


class DataViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')
        SleepNight.objects.create(user=cls.user, date=date(2026, 12, 1), drops=16)

    def setUp(self):
        taxonomy.seed()
        self.client.login(username='luka', password='pw')

    def test_export_downloads_a_csv(self):
        response = self.client.get(reverse('sleepit:export'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertIn('01/12/2026', response.content.decode('utf-8'))

    def test_import_accepts_an_upload(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        payload = 'data,gocce,nota\n17/12/2026,16,Umidità\n'.encode('utf-8')
        upload = SimpleUploadedFile('n.csv', payload, content_type='text/csv')

        response = self.client.post(reverse('sleepit:data'),
                                    {'file': upload, 'replace': ''})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            SleepNight.objects.filter(user=self.user, date=date(2026, 12, 17)).exists())

    def test_import_rejects_non_utf8(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        upload = SimpleUploadedFile('n.csv', b'\xff\xfe\x00bad', content_type='text/csv')
        response = self.client.post(reverse('sleepit:data'), {'file': upload})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)

    def test_settings_are_saved(self):
        self.client.post(reverse('sleepit:settings'),
                         {'acute_phase_end': '2026-05-04', 'default_drops': 15})
        profile = SleepProfile.objects.get(user=self.user)
        self.assertEqual(profile.acute_phase_end, date(2026, 5, 4))
        self.assertEqual(profile.default_drops, 15)


class FreeNightsCardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='pw')
        SleepNight.objects.create(user=cls.user, date=date(2026, 6, 1), drops=16)

    def setUp(self):
        self.client.login(username='luka', password='pw')

    def test_the_card_replaces_the_median_gap(self):
        response = self.client.get(reverse('sleepit:dashboard'),
                                   headers={'accept-language': 'it'})
        self.assertContains(response, 'Notti libere, ultimi 90 giorni')
        self.assertNotContains(response, 'Notti mediane')
