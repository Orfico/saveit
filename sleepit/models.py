"""SleepIt data model.

Compartmentalisation rule: this module imports nothing from ``core``.
The only shared object with SaveIt is ``django.contrib.auth``'s User.
"""
from datetime import datetime, timedelta

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

# Clock hour below which an intake/wake time is taken to belong to the
# civil day *after* SleepNight.date (02:45 belongs to the night before it).
NEXT_DAY_HOUR_CUTOFF = 12


class SleepProfile(models.Model):
    """Per-user SleepIt settings."""

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name='sleep_profile'
    )
    acute_phase_end = models.DateField(
        null=True, blank=True,
        verbose_name=_('End of acute phase'),
        help_text='Nights up to this date are shaded in the trend chart.',
    )
    default_drops = models.PositiveSmallIntegerField(
        default=16, verbose_name=_('Default drops')
    )

    class Meta:
        verbose_name = 'Sleep Profile'
        verbose_name_plural = 'Sleep Profiles'

    def __str__(self):
        return f'SleepIt settings for {self.user.username}'


class SleepCause(models.Model):
    """A cause category. ``user=None`` marks a system-wide category."""

    ENVIRONMENTAL = 'environmental'
    BEHAVIOURAL = 'behavioural'
    PSYCHOLOGICAL = 'psychological'
    PHYSIOLOGICAL = 'physiological'
    DOMAINS = [
        (ENVIRONMENTAL, _('Environmental')),
        (BEHAVIOURAL, _('Behavioural')),
        (PSYCHOLOGICAL, _('Psychological')),
        (PHYSIOLOGICAL, _('Physiological')),
    ]

    key = models.SlugField(max_length=60)
    label = models.CharField(max_length=80)
    domain = models.CharField(max_length=20, choices=DOMAINS, default=ENVIRONMENTAL)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, null=True, blank=True,
        related_name='sleep_causes',
        help_text='NULL for system categories shared by every user.',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('key', 'user')
        ordering = ['domain', 'label']
        verbose_name = 'Sleep Cause'
        verbose_name_plural = 'Sleep Causes'
        indexes = [models.Index(fields=['user', 'domain'])]

    def __str__(self):
        return self.label

    @property
    def is_global(self):
        return self.user_id is None


class CauseAlias(models.Model):
    """Dictionary entry mapping a text pattern onto a cause."""

    EXACT = 'exact'
    SUBSTRING = 'substring'
    REGEX = 'regex'
    MATCH_TYPES = [
        (EXACT, _('Exact')),
        (SUBSTRING, _('Substring')),
        (REGEX, _('Regular expression')),
    ]

    cause = models.ForeignKey(
        SleepCause, on_delete=models.CASCADE, related_name='aliases'
    )
    pattern = models.CharField(max_length=80)
    match_type = models.CharField(max_length=10, choices=MATCH_TYPES, default=SUBSTRING)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, null=True, blank=True,
        related_name='sleep_cause_aliases',
    )

    class Meta:
        unique_together = ('cause', 'pattern', 'user')
        ordering = ['pattern']
        verbose_name = 'Cause Alias'
        verbose_name_plural = 'Cause Aliases'

    def __str__(self):
        return f'{self.pattern} → {self.cause.key}'


class SleepStrategy(models.Model):
    """Something tried before (or instead of) the medication."""

    key = models.SlugField(max_length=60)
    label = models.CharField(max_length=80)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, null=True, blank=True,
        related_name='sleep_strategies',
    )

    class Meta:
        unique_together = ('key', 'user')
        ordering = ['label']
        verbose_name = 'Sleep Strategy'
        verbose_name_plural = 'Sleep Strategies'

    def __str__(self):
        return self.label


class SleepNight(models.Model):
    """One night. ``drops=0`` is a valid, medication-free record."""

    INITIAL = 'initial'
    MAINTENANCE = 'maintenance'
    MIXED = 'mixed'
    UNKNOWN = 'unknown'
    ONSET_TYPES = [
        (INITIAL, _('Trouble falling asleep')),
        (MAINTENANCE, _('Night-time awakening')),
        (MIXED, _('Both')),
        (UNKNOWN, _('Not specified')),
    ]

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='sleep_nights'
    )
    date = models.DateField(
        default=timezone.localdate,
        verbose_name=_('Night of'),
        help_text='The evening the night started, not the morning after.',
    )
    drops = models.PositiveSmallIntegerField(
        default=0, verbose_name=_('Drops'),
        help_text='0 means a night recorded without medication.',
    )
    bedtime = models.TimeField(null=True, blank=True, verbose_name=_('In bed at'))
    intake_time = models.TimeField(null=True, blank=True, verbose_name=_('Taken at'))
    final_wake = models.TimeField(null=True, blank=True, verbose_name=_('Woke up at'))
    night_wakes = models.PositiveSmallIntegerField(
        null=True, blank=True, verbose_name=_('Night-time awakenings')
    )
    onset_type = models.CharField(
        max_length=12, choices=ONSET_TYPES, default=UNKNOWN,
        verbose_name=_('Insomnia type'),
    )
    note = models.TextField(blank=True, verbose_name=_('Note'))
    causes = models.ManyToManyField(
        SleepCause, through='NightCause', related_name='nights', blank=True
    )
    strategies = models.ManyToManyField(
        SleepStrategy, related_name='nights', blank=True, verbose_name=_('Strategies tried')
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'date')
        ordering = ['-date']
        verbose_name = 'Sleep Night'
        verbose_name_plural = 'Sleep Nights'
        indexes = [models.Index(fields=['user', '-date'])]

    def __str__(self):
        return f'{self.date}: {self.drops} drops'

    # ── Derived values ───────────────────────────────────────────────────────

    def _resolve(self, value):
        """Attach *value* to the right civil day, crossing midnight when needed."""
        if value is None:
            return None
        day = self.date
        if value.hour < NEXT_DAY_HOUR_CUTOFF:
            day = day + timedelta(days=1)
        return datetime.combine(day, value)

    @property
    def bedtime_at(self):
        return self._resolve(self.bedtime)

    @property
    def intake_at(self):
        return self._resolve(self.intake_time)

    @property
    def final_wake_at(self):
        return self._resolve(self.final_wake)

    @property
    def intake_latency_minutes(self):
        """Minutes between going to bed and taking the medication."""
        bed, intake = self.bedtime_at, self.intake_at
        if bed is None or intake is None:
            return None
        return max(0, int((intake - bed).total_seconds() // 60))

    @property
    def time_in_bed_minutes(self):
        bed, wake = self.bedtime_at, self.final_wake_at
        if bed is None or wake is None:
            return None
        return max(0, int((wake - bed).total_seconds() // 60))

    @property
    def took_medication(self):
        return self.drops > 0


class NightCause(models.Model):
    """Through table carrying the provenance of each classification."""

    MANUAL = 'manual'
    RULE = 'rule'
    FUZZY = 'fuzzy'
    LLM = 'llm'
    IMPORTED = 'imported'
    SOURCES = [
        (MANUAL, _('Entered by hand')),
        (RULE, _('Matched by dictionary')),
        (FUZZY, _('Matched approximately')),
        (LLM, _('Suggested by model')),
        (IMPORTED, _('From import')),
    ]

    night = models.ForeignKey(
        SleepNight, on_delete=models.CASCADE, related_name='cause_links'
    )
    cause = models.ForeignKey(
        SleepCause, on_delete=models.CASCADE, related_name='night_links'
    )
    source = models.CharField(max_length=10, choices=SOURCES, default=MANUAL)
    confidence = models.DecimalField(
        max_digits=3, decimal_places=2, null=True, blank=True
    )
    confirmed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('night', 'cause')
        ordering = ['cause__label']
        verbose_name = 'Night Cause'
        verbose_name_plural = 'Night Causes'

    def __str__(self):
        return f'{self.night.date} · {self.cause.key} ({self.source})'

    def save(self, *args, **kwargs):
        if self.source == self.MANUAL:
            self.confirmed = True
            self.confidence = 1
        super().save(*args, **kwargs)


class UnmatchedSegment(models.Model):
    """Backlog of note fragments the dictionary could not place."""

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='sleep_unmatched'
    )
    text = models.CharField(max_length=120)
    occurrences = models.PositiveIntegerField(default=1)
    last_seen = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'text')
        ordering = ['-occurrences', 'text']
        verbose_name = 'Unmatched Segment'
        verbose_name_plural = 'Unmatched Segments'

    def __str__(self):
        return f'{self.text} (×{self.occurrences})'
