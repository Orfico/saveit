"""Metrics over SleepNight rows.

Pure functions taking a user (and sometimes a queryset) so the dashboard, the
analytics page and the tests all compute the same numbers the same way.
"""
from collections import Counter, defaultdict
from datetime import timedelta

from django.db.models import Avg, Count
from django.db.models.functions import TruncMonth, TruncWeek
from django.utils import timezone

from sleepit.models import SleepNight

MOVING_AVERAGE_WINDOW = 5
WEEKDAYS = ['lun', 'mar', 'mer', 'gio', 'ven', 'sab', 'dom']
MONTHS = ['gen', 'feb', 'mar', 'apr', 'mag', 'giu',
          'lug', 'ago', 'set', 'ott', 'nov', 'dic']


def medication_nights(user):
    """Nights where the medication was actually taken, oldest first."""
    return user.sleep_nights.filter(drops__gt=0).order_by('date')


def _window(nights, start, end):
    """Nights with ``start < date <= end``."""
    subset = [n for n in nights if start < n.date <= end]
    drops = [n.drops for n in subset]
    return {
        'count': len(subset),
        'avg': round(sum(drops) / len(drops), 1) if drops else None,
    }


def summary(user, today=None):
    """Headline figures for the dashboard."""
    today = today or timezone.localdate()
    nights = list(medication_nights(user))
    out = {'total': len(nights), 'today': today}
    if not nights:
        return out

    dates = [n.date for n in nights]
    last = dates[-1]
    out['last_date'] = last
    out['last_drops'] = nights[-1].drops
    out['days_since_last'] = (today - last).days

    # Longest run of nights with no medication.
    current_free = max(0, (today - last).days - 1)
    record = {'length': current_free, 'start': last + timedelta(days=1),
              'end': today - timedelta(days=1), 'ongoing': True}
    for earlier, later in zip(dates, dates[1:]):
        gap = (later - earlier).days - 1
        if gap > record['length']:
            record = {'length': gap, 'start': earlier + timedelta(days=1),
                      'end': later - timedelta(days=1), 'ongoing': False}
    out['current_free_streak'] = current_free
    out['record_free_streak'] = record

    # Longest run of consecutive nights *with* medication.
    best = run = {'length': 1, 'start': dates[0], 'end': dates[0]}
    for previous, current in zip(dates, dates[1:]):
        if (current - previous).days == 1:
            run = {'length': run['length'] + 1, 'start': run['start'], 'end': current}
        else:
            run = {'length': 1, 'start': current, 'end': current}
        if run['length'] > best['length']:
            best = dict(run)
    out['longest_run'] = best

    current_run = 0
    if (today - last).days <= 1:
        current_run = 1
        for previous, current in zip(reversed(dates[:-1]), reversed(dates[1:])):
            if (current - previous).days == 1:
                current_run += 1
            else:
                break
    out['current_run'] = current_run

    out['last_30'] = _window(nights, today - timedelta(days=30), today)
    out['previous_30'] = _window(nights, today - timedelta(days=60), today - timedelta(days=30))
    out['last_7'] = _window(nights, today - timedelta(days=7), today)
    out['avg_drops'] = round(sum(n.drops for n in nights) / len(nights), 1)

    out['free_90'] = free_nights(user, days=90, today=today)
    out['free_90_previous'] = free_nights(user, days=90, today=today, shift=90)

    return out


def free_nights(user, days=90, today=None, shift=0):
    """Share of nights without medication over a window of completed nights.

    Replaces the median gap between intakes, which read 0 on a diary that was
    80% medication-free: intakes come in runs, every run adds a row of zero
    gaps, and more than half the gaps were zero.

    The window ends last night — tonight has not happened yet — and *shift*
    moves it back to give the comparison period. It never starts before the
    first recorded night: nights before the diary existed are not free
    nights, they are nights nobody wrote down.
    """
    today = today or timezone.localdate()
    first = user.sleep_nights.order_by('date').values_list('date', flat=True).first()
    end = today - timedelta(days=1 + shift)
    if first is None or first > end:
        return None
    start = max(end - timedelta(days=days - 1), first)
    total = (end - start).days + 1
    used = medication_nights(user).filter(date__gte=start, date__lte=end).count()
    free = total - used
    return {
        'free': free,
        'total': total,
        'share': round(100 * free / total),
        'start': start,
        'end': end,
    }


def trend(user, days=None, today=None):
    """Points for the drops chart, with a moving average over intakes."""
    today = today or timezone.localdate()
    nights = list(medication_nights(user))
    if not nights:
        return {'points': [], 'moving_average': []}

    averages = []
    for index, night in enumerate(nights):
        window = nights[max(0, index - MOVING_AVERAGE_WINDOW + 1):index + 1]
        averages.append(round(sum(n.drops for n in window) / len(window), 2))

    if days:
        cutoff = today - timedelta(days=days)
        keep = [i for i, n in enumerate(nights) if n.date >= cutoff]
    else:
        keep = range(len(nights))

    return {
        'points': [
            {'date': nights[i].date.isoformat(), 'drops': nights[i].drops,
             'onset': nights[i].onset_type}
            for i in keep
        ],
        'moving_average': [
            {'date': nights[i].date.isoformat(), 'value': averages[i]} for i in keep
        ],
    }


def by_period(user, period='month', limit=12):
    """Nights of use per week or per month, with the average dose."""
    trunc = TruncWeek if period == 'week' else TruncMonth
    rows = (
        medication_nights(user)
        .annotate(bucket=trunc('date'))
        .values('bucket')
        .annotate(count=Count('id'), avg_drops=Avg('drops'))
        .order_by('bucket')
    )
    rows = list(rows)[-limit:]
    out = []
    for row in rows:
        bucket = row['bucket']
        label = (f'{bucket.day:02d}/{bucket.month:02d}' if period == 'week'
                 else MONTHS[bucket.month - 1])
        out.append({
            'label': label,
            'sub': str(bucket.year)[2:],
            'count': row['count'],
            'avg_drops': round(float(row['avg_drops']), 1) if row['avg_drops'] else None,
        })
    return out


def cause_counts(user, confirmed_only=False):
    """How often each cause appears, plus a per-domain roll-up."""
    links = (
        user.sleep_nights
        .filter(drops__gt=0)
        .values('cause_links__cause__key', 'cause_links__cause__label',
                'cause_links__cause__domain')
    )
    if confirmed_only:
        links = links.filter(cause_links__confirmed=True)

    causes, domains = Counter(), Counter()
    labels = {}
    for row in links:
        key = row['cause_links__cause__key']
        if not key:
            continue
        causes[key] += 1
        domains[row['cause_links__cause__domain']] += 1
        labels[key] = row['cause_links__cause__label']

    ranked = [
        {'key': key, 'label': labels[key], 'count': count}
        for key, count in causes.most_common()
    ]
    no_cause = user.sleep_nights.filter(drops__gt=0, cause_links__isnull=True).count()
    return {'causes': ranked, 'domains': dict(domains), 'without_cause': no_cause}


def co_occurrence(user, top=8):
    """Pairs of causes recorded on the same night."""
    per_night = defaultdict(list)
    rows = (
        user.sleep_nights
        .filter(drops__gt=0, cause_links__isnull=False)
        .values_list('id', 'cause_links__cause__label')
    )
    for night_id, label in rows:
        per_night[night_id].append(label)

    pairs = Counter()
    for labels in per_night.values():
        unique = sorted(set(labels))
        for i, first in enumerate(unique):
            for second in unique[i + 1:]:
                pairs[(first, second)] += 1

    return [
        {'a': a, 'b': b, 'count': count}
        for (a, b), count in pairs.most_common(top)
    ]


def drops_by_cause(user):
    """Average dose on nights where each cause is present.

    Co-occurrence, not causation: with multiple causes per night these
    numbers describe which nights the dose was higher on, nothing more.
    """
    rows = (
        user.sleep_nights
        .filter(drops__gt=0, cause_links__isnull=False)
        .values('cause_links__cause__label')
        .annotate(count=Count('id'), avg_drops=Avg('drops'))
        .order_by('-count')
    )
    return [
        {'label': row['cause_links__cause__label'], 'count': row['count'],
         'avg_drops': round(float(row['avg_drops']), 1)}
        for row in rows
    ]


def weekday_distribution(user):
    counts = [0] * 7
    for night in medication_nights(user):
        counts[night.date.weekday()] += 1
    return {'labels': WEEKDAYS, 'counts': counts}


def drops_histogram(user):
    rows = (
        medication_nights(user)
        .values('drops')
        .annotate(count=Count('id'))
        .order_by('drops')
    )
    return [{'drops': row['drops'], 'count': row['count']} for row in rows]


def onset_distribution(user):
    rows = (
        medication_nights(user)
        .values('onset_type')
        .annotate(count=Count('id'))
        .order_by('-count')
    )
    labels = dict(SleepNight.ONSET_TYPES)
    return [
        {'key': row['onset_type'], 'label': str(labels.get(row['onset_type'], row['onset_type'])),
         'count': row['count']}
        for row in rows
    ]


def latency_series(user):
    """Minutes between going to bed and taking the medication, over time."""
    out = []
    for night in medication_nights(user):
        minutes = night.intake_latency_minutes
        if minutes is not None:
            out.append({'date': night.date.isoformat(), 'minutes': minutes})
    return out


def strategy_counts(user):
    rows = (
        user.sleep_nights
        .filter(strategies__isnull=False)
        .values('strategies__label')
        .annotate(count=Count('id'))
        .order_by('-count')
    )
    return [{'label': row['strategies__label'], 'count': row['count']} for row in rows]


def calendar_heatmap(user, year=None):
    """``{iso date: drops}`` for one year, for a calendar view."""
    year = year or timezone.localdate().year
    rows = medication_nights(user).filter(date__year=year).values_list('date', 'drops')
    return {date.isoformat(): drops for date, drops in rows}


def available_years(user):
    years = sorted(
        {d.year for d in user.sleep_nights.values_list('date', flat=True)},
        reverse=True,
    )
    return years or [timezone.localdate().year]
