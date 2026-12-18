"""CSV import and export.

Export always writes the full column set. Import accepts three shapes so older
files keep working:

  * 3 columns  ``data,gocce,nota``                      (the original diary)
  * 4 columns  ``data,gocce,cause,nota``
  * full       ``data,gocce,a_letto,assunzione,sveglia,risvegli,tipologia,
                 strategie,cause,nota``

Dates are written as ``dd/mm/yyyy`` with a UTF-8 BOM, matching the convention
already used for transaction imports.
"""
import csv
import io
import re
from datetime import datetime

from django.db import transaction
from django.db.models import Q

from sleepit.models import (
    CauseAlias,
    NightCause,
    SleepCause,
    SleepNight,
    SleepStrategy,
)
from sleepit.services import extraction

COLUMNS = [
    'data', 'gocce', 'a_letto', 'assunzione', 'sveglia',
    'risvegli', 'tipologia', 'strategie', 'cause', 'nota',
]

LEGACY_3 = ['data', 'gocce', 'nota']
LEGACY_4 = ['data', 'gocce', 'cause', 'nota']

MULTI_SPLIT = re.compile(r'\s*[;|]\s*')


def _fmt_time(value):
    return value.strftime('%H:%M') if value else ''


def export_rows(user):
    """Yield one list per night, header first."""
    yield COLUMNS
    nights = (
        user.sleep_nights
        .order_by('date')
        .prefetch_related('cause_links__cause', 'strategies')
    )
    for night in nights:
        yield [
            night.date.strftime('%d/%m/%Y'),
            night.drops,
            _fmt_time(night.bedtime),
            _fmt_time(night.intake_time),
            _fmt_time(night.final_wake),
            '' if night.night_wakes is None else night.night_wakes,
            night.onset_type,
            ';'.join(s.key for s in night.strategies.all()),
            ';'.join(link.cause.key for link in night.cause_links.all()),
            night.note,
        ]


def export_csv(user):
    """Return the whole export as a BOM-prefixed UTF-8 string."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator='\n')
    for row in export_rows(user):
        writer.writerow(row)
    return '\ufeff' + buffer.getvalue()


def _parse_date(raw):
    raw = (raw or '').strip()
    for pattern in ('%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y'):
        try:
            return datetime.strptime(raw, pattern).date()
        except ValueError:
            continue
    return None


def _parse_time(raw):
    raw = (raw or '').strip()
    if not raw:
        return None
    for pattern in ('%H:%M', '%H.%M', '%H:%M:%S'):
        try:
            return datetime.strptime(raw, pattern).time()
        except ValueError:
            continue
    return None


def _parse_int(raw):
    raw = (raw or '').strip()
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _header_map(row):
    """Return ``{column name: index}`` when *row* looks like a header."""
    lowered = [c.strip().lower() for c in row]
    if 'data' not in lowered:
        return None
    return {name: i for i, name in enumerate(lowered) if name in COLUMNS}


def parse_rows(text):
    """Turn CSV text into dicts. Unknown shapes and bad dates are skipped."""
    text = text.lstrip('\ufeff')
    sample = text[:1024]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=',;')
    except csv.Error:
        dialect = csv.excel

    reader = csv.reader(io.StringIO(text), dialect)
    rows, mapping = [], None

    for raw in reader:
        if not raw or not any(cell.strip() for cell in raw):
            continue
        if raw[0].strip().startswith('#'):
            continue

        if mapping is None:
            mapping = _header_map(raw)
            if mapping is not None:
                continue
            width = len(raw)
            names = {3: LEGACY_3, 4: LEGACY_4}.get(width, COLUMNS)
            mapping = {name: i for i, name in enumerate(names) if i < width}

        def cell(name):
            index = mapping.get(name)
            return raw[index] if index is not None and index < len(raw) else ''

        date = _parse_date(cell('data'))
        drops = _parse_int(cell('gocce'))
        if date is None or drops is None:
            continue

        rows.append({
            'date': date,
            'drops': max(0, drops),
            'bedtime': _parse_time(cell('a_letto')),
            'intake_time': _parse_time(cell('assunzione')),
            'final_wake': _parse_time(cell('sveglia')),
            'night_wakes': _parse_int(cell('risvegli')),
            'onset_type': (cell('tipologia').strip().lower()
                           or SleepNight.UNKNOWN),
            'strategies': [s for s in MULTI_SPLIT.split(cell('strategie').strip()) if s],
            'causes': [c for c in MULTI_SPLIT.split(cell('cause').strip()) if c],
            'note': cell('nota').strip(),
        })

    return rows


def _resolve_cause(key, user):
    """Find a cause by key, then by alias, creating a personal one as a last resort."""
    key = key.strip()
    if not key:
        return None
    lookup = extraction.normalize(key)

    cause = (
        SleepCause.objects
        .filter(Q(user__isnull=True) | Q(user=user), key=lookup)
        .order_by('user_id')
        .first()
    )
    if cause:
        return cause

    alias = (
        CauseAlias.objects
        .filter(Q(user__isnull=True) | Q(user=user), pattern__iexact=key)
        .select_related('cause')
        .first()
    )
    if alias:
        return alias.cause

    return SleepCause.objects.create(
        key=lookup[:60], label=key[:80], user=user, domain=SleepCause.ENVIRONMENTAL,
    )


def _resolve_strategy(key, user):
    key = key.strip()
    if not key:
        return None
    lookup = extraction.normalize(key)
    strategy = (
        SleepStrategy.objects
        .filter(Q(user__isnull=True) | Q(user=user), key=lookup)
        .order_by('user_id')
        .first()
    )
    if strategy:
        return strategy
    return SleepStrategy.objects.create(key=lookup[:60], label=key[:80], user=user)


@transaction.atomic
def import_rows(user, rows, replace=False, run_extraction=True):
    """Write *rows* for *user*. Returns a summary dict.

    ``replace=True`` wipes the user's existing nights first. Otherwise a night
    with the same date is updated in place.
    """
    if replace:
        SleepNight.objects.filter(user=user).delete()

    created = updated = classified = 0

    for row in rows:
        onset = row['onset_type']
        if onset not in dict(SleepNight.ONSET_TYPES):
            onset = SleepNight.UNKNOWN

        night, made = SleepNight.objects.update_or_create(
            user=user, date=row['date'],
            defaults={
                'drops': row['drops'],
                'bedtime': row['bedtime'],
                'intake_time': row['intake_time'],
                'final_wake': row['final_wake'],
                'night_wakes': row['night_wakes'],
                'onset_type': onset,
                'note': row['note'],
            },
        )
        created += int(made)
        updated += int(not made)

        for key in row['causes']:
            cause = _resolve_cause(key, user)
            if cause:
                NightCause.objects.update_or_create(
                    night=night, cause=cause,
                    defaults={'source': NightCause.IMPORTED,
                              'confidence': 1, 'confirmed': True},
                )
                classified += 1

        strategies = [_resolve_strategy(k, user) for k in row['strategies']]
        strategies = [s for s in strategies if s]
        if strategies:
            night.strategies.set(strategies)

        # Only fall back to parsing the note when the file carried no causes.
        if run_extraction and not row['causes'] and row['note']:
            extraction.apply_to_night(night)

    return {
        'created': created,
        'updated': updated,
        'classified': classified,
        'total': len(rows),
    }


def import_csv(user, text, replace=False, run_extraction=True):
    return import_rows(user, parse_rows(text), replace=replace,
                       run_extraction=run_extraction)
