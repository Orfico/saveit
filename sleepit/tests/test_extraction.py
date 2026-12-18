"""The parser's real specification: the notes from the actual diary.

Every case below is a verbatim note from the imported data, so a regression
here means the app stops understanding history it already understood.
"""
from datetime import date, time

from django.contrib.auth.models import User
from django.test import TestCase

from sleepit.models import NightCause, SleepNight, UnmatchedSegment
from sleepit.services import extraction, taxonomy


class NormalisationTests(TestCase):
    def test_accents_and_case(self):
        self.assertEqual(extraction.normalize('Umidità'), 'umidita')
        self.assertEqual(extraction.normalize('  Stress   LAVORO '), 'stress lavoro')

    def test_narrative_detection(self):
        self.assertFalse(extraction.is_narrative('Caldo/attivazione'))
        self.assertFalse(extraction.is_narrative('Letto + stress'))
        self.assertTrue(extraction.is_narrative(
            'Tentativo di addormentarmi verso le 23:00, ancora sveglio verso mezzanotte. '
            'Tentata meditazione guidata, assunzione Sonirem verso l\'una'
        ))

    def test_segmentation(self):
        self.assertEqual(
            extraction.split_segments('Viaggio/sonnellino/iperarousal base'),
            ['Viaggio', 'sonnellino', 'iperarousal base'],
        )
        self.assertEqual(
            extraction.split_segments('Letto + stress'), ['Letto', 'stress'],
        )
        self.assertEqual(
            extraction.split_segments('Vacanza - caldo'), ['Vacanza', 'caldo'],
        )


class TimeExtractionTests(TestCase):
    def test_explicit_times(self):
        times = [t for t, _ in extraction.extract_times('assunzione Sonirem alle 02:45')]
        self.assertIn(time(2, 45), times)

    def test_word_hours(self):
        times = [t for t, _ in extraction.extract_times('assunzione Sonirem verso l\'una')]
        self.assertIn(time(1, 0), times)
        times = [t for t, _ in extraction.extract_times('assunto sonirem intorno a mezzanotte')]
        self.assertIn(time(0, 0), times)

    def test_bedtime_and_wake_are_told_apart(self):
        note = ('Cena fuori, a letto verso le 23:30, addormentato quasi subito ma '
                'svegliato verso 01:20 provando ansia. Alzato dal letto, tentato '
                'rilassamento con suoni rilassanti, 02:15 ancora totalmente attivo, '
                'assunto Sonirem, addormentato poco dopo, sveglia alle 07:45')
        found = extraction.assign_times(note)
        self.assertEqual(found.get('bedtime'), time(23, 30))
        self.assertEqual(found.get('final_wake'), time(7, 45))

    def test_intake_wins_over_a_nearby_bedtime_word(self):
        """17/12: "non riuscivo ad addormentarmi, Sonirem assunto verso le 00:30"
        — 00:30 is when it was taken, not when he went to bed."""
        note = ('Serie TV fino alle 23, orario di caricamento ritardato di quasi '
                "un'ora. Stanco e assonnato ma non riuscivo ad addormentarmi, "
                'Sonirem assunto verso le 00:30')
        found = extraction.assign_times(note)
        self.assertEqual(found.get('intake_time'), time(0, 30))
        self.assertIsNone(found.get('bedtime'))

    def test_bedtime_still_wins_when_no_intake_marker_is_near(self):
        """19/11: the 23:00 is the attempt to sleep, the 01:00 is the intake."""
        note = ('Tentativo di addormentarmi verso le 23:00, ancora sveglio verso '
                "mezzanotte. Tentata meditazione guidata, assunzione Sonirem verso l'una")
        found = extraction.assign_times(note)
        self.assertEqual(found.get('bedtime'), time(23, 0))
        self.assertEqual(found.get('intake_time'), time(1, 0))

    def test_a_preposition_does_not_skew_the_distance(self):
        """04/12: "Verso le 23:00 a letto, 23:50 ancora sveglio" — bed at 23:00."""
        found = extraction.assign_times(
            'Verso le 23:00 a letto, 23:50 ancora sveglio. Assunto sonirem '
            'intorno a mezzanotte. Sveglia alle 07:30.')
        self.assertEqual(found.get('bedtime'), time(23, 0))
        self.assertEqual(found.get('intake_time'), time(0, 0))
        self.assertEqual(found.get('final_wake'), time(7, 30))

    def test_a_later_clause_does_not_steal_an_earlier_time(self):
        """18/11: the awakening is at 01:20, the intake at 02:45."""
        found = extraction.assign_times(
            'Risveglio a 01:20 per stimolo vescica, assunzione Sonirem alle 02:45')
        self.assertEqual(found.get('intake_time'), time(2, 45))

    def test_rejects_impossible_clock_values(self):
        self.assertEqual(extraction.extract_times('alle 99:99'), [])


class OnsetDetectionTests(TestCase):
    def test_initial_insomnia(self):
        self.assertEqual(
            extraction.detect_onset_type(
                'Stanco e assonnato ma non riuscivo ad addormentarmi'),
            SleepNight.INITIAL,
        )

    def test_maintenance_insomnia(self):
        self.assertEqual(
            extraction.detect_onset_type('Risveglio per naso tappato'),
            SleepNight.MAINTENANCE,
        )

    def test_both_markers_give_mixed(self):
        self.assertEqual(
            extraction.detect_onset_type(
                'ancora sveglio verso mezzanotte, poi risveglio alle 03:00'),
            SleepNight.MIXED,
        )

    def test_no_markers(self):
        self.assertEqual(extraction.detect_onset_type('Vacanza'), SleepNight.UNKNOWN)

    def test_a_remark_about_another_night_is_ignored(self):
        """04/12: "Notte precedente risveglio prima delle 5" is last night,
        not this one — it must not turn an initial insomnia into a mixed one."""
        note = ('Verso le 23:00 a letto, 23:50 ancora sveglio. Notte precedente '
                'risveglio prima delle 5. Assunto sonirem intorno a mezzanotte.')
        self.assertEqual(extraction.detect_onset_type(note), SleepNight.INITIAL)

    def test_the_cause_is_still_read_from_that_remark(self):
        """Last night's early waking says nothing about tonight's type, but it
        is why tonight was hard: the cause stays, only the type is excluded."""
        note = 'Notte precedente risveglio prima delle 5, stanco tutto il giorno.'
        self.assertEqual(extraction.detect_onset_type(note), SleepNight.UNKNOWN)

    def test_night_wakes_ignores_another_night_too(self):
        note = 'A letto alle 23. Notte precedente risveglio prima delle 5.'
        self.assertIsNone(extraction.count_night_wakes(note))


class PreviousNightTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='x')
        taxonomy.seed()

    def test_phrase_is_recognised(self):
        self.assertTrue(extraction.refers_to_previous_night(
            'Vacanza: come la notte precedente'))
        self.assertFalse(extraction.refers_to_previous_night('Vacanza: caldo'))

    def test_the_type_is_carried_over_from_the_night_before(self):
        """28/11 says only "come la notte precedente"."""
        SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 27), drops=16,
            onset_type=SleepNight.INITIAL, note='Vacanza: cambio di ambiente')
        night = SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 28), drops=16,
            note='Vacanza: come la notte precedente')

        extraction.apply_to_night(night)
        night.refresh_from_db()
        self.assertEqual(night.onset_type, SleepNight.INITIAL)

    def test_nothing_is_carried_over_across_a_gap(self):
        """Two nights apart is not "the previous night"."""
        SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 25), drops=16,
            onset_type=SleepNight.INITIAL)
        night = SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 28), drops=16,
            note='Come la notte precedente')

        extraction.apply_to_night(night)
        night.refresh_from_db()
        self.assertEqual(night.onset_type, SleepNight.UNKNOWN)

    def test_nothing_is_carried_over_when_the_night_before_is_unknown(self):
        SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 27), drops=16, note='Vacanza')
        night = SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 28), drops=16,
            note='Vacanza: come la notte precedente')

        extraction.apply_to_night(night)
        night.refresh_from_db()
        self.assertEqual(night.onset_type, SleepNight.UNKNOWN)

    def test_a_type_entered_by_hand_wins(self):
        SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 27), drops=16,
            onset_type=SleepNight.INITIAL)
        night = SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 28), drops=16,
            onset_type=SleepNight.MAINTENANCE,
            note='Vacanza: come la notte precedente')

        extraction.apply_to_night(night)
        night.refresh_from_db()
        self.assertEqual(night.onset_type, SleepNight.MAINTENANCE)


class CauseMatchingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='x')
        taxonomy.seed()

    def keys(self, note):
        matches, _ = extraction.match_causes(note, self.user)
        return sorted(cause.key for cause, _, _ in matches)

    def test_tag_note_splits_into_several_causes(self):
        self.assertEqual(
            self.keys('Viaggio/sonnellino/iperarousal base'),
            ['fuori_casa', 'iperarousal', 'sonnellino_diurno'],
        )

    def test_plus_separated_note(self):
        self.assertEqual(self.keys('Letto + stress'),
                         ['letto_condiviso', 'stress_lavoro'])

    def test_dash_separated_note(self):
        self.assertEqual(self.keys('Vacanza - caldo'), ['caldo', 'fuori_casa'])

    def test_accented_single_tag(self):
        self.assertEqual(self.keys('Umidità'), ['umidita'])

    def test_narrative_note_is_spotted_not_split(self):
        keys = self.keys('Serie TV fino alle 23, orario di caricamento ritardato di quasi '
                         "un'ora. Stanco e assonnato ma non riuscivo ad addormentarmi, "
                         'Sonirem assunto verso le 00:30')
        self.assertIn('schermi_serali', keys)

    def test_narrative_physiological_cause(self):
        keys = self.keys('Risveglio a 01:20 per stimolo vescica, assunzione Sonirem alle 02:45')
        self.assertIn('nicturia', keys)

    def test_typo_is_matched_approximately(self):
        matches, unmatched = extraction.match_causes('Umidita', self.user)
        self.assertEqual([c.key for c, _, _ in matches], ['umidita'])
        self.assertEqual(unmatched, [])

    def test_unknown_fragment_is_reported(self):
        _, unmatched = extraction.match_causes('Gatto sul cuscino', self.user)
        self.assertEqual(unmatched, ['Gatto sul cuscino'])

    def test_empty_note(self):
        self.assertEqual(extraction.match_causes('', self.user), ([], []))


class ApplyToNightTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('luka', password='x')
        taxonomy.seed()

    def test_narrative_note_fills_fields_and_causes(self):
        night = SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 19), drops=16,
            note=('Tentativo di addormentarmi verso le 23:00, ancora sveglio verso '
                  'mezzanotte. Tentata meditazione guidata, assunzione Sonirem verso '
                  "l'una"),
        )
        extraction.apply_to_night(night)
        night.refresh_from_db()

        self.assertEqual(night.bedtime, time(23, 0))
        self.assertEqual(night.onset_type, SleepNight.INITIAL)
        self.assertIn('meditazione_guidata',
                      [s.key for s in night.strategies.all()])

    def test_hand_entered_values_are_never_overwritten(self):
        night = SleepNight.objects.create(
            user=self.user, date=date(2026, 11, 21), drops=16,
            bedtime=time(22, 0), onset_type=SleepNight.MIXED,
            note='a letto verso le 23:30, sveglia alle 07:45',
        )
        extraction.apply_to_night(night)
        night.refresh_from_db()

        self.assertEqual(night.bedtime, time(22, 0))
        self.assertEqual(night.onset_type, SleepNight.MIXED)
        self.assertEqual(night.final_wake, time(7, 45))

    def test_suggested_causes_are_not_auto_confirmed(self):
        night = SleepNight.objects.create(
            user=self.user, date=date(2026, 8, 16), drops=16, note='Umidità',
        )
        extraction.apply_to_night(night)
        link = NightCause.objects.get(night=night)
        self.assertEqual(link.source, NightCause.RULE)
        self.assertFalse(link.confirmed)

    def test_unmatched_fragments_are_queued_and_counted(self):
        for day, in [(1,), (2,)]:
            night = SleepNight.objects.create(
                user=self.user, date=date(2026, 12, day), drops=16,
                note='Gatto sul cuscino',
            )
            extraction.apply_to_night(night)

        segment = UnmatchedSegment.objects.get(user=self.user, text='Gatto sul cuscino')
        self.assertEqual(segment.occurrences, 2)

    def test_rerunning_is_idempotent(self):
        night = SleepNight.objects.create(
            user=self.user, date=date(2026, 8, 16), drops=16, note='Umidità',
        )
        extraction.apply_to_night(night)
        extraction.apply_to_night(night)
        self.assertEqual(NightCause.objects.filter(night=night).count(), 1)
