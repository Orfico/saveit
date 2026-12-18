"""Turn a free-text note into structured fields.

Three layers, cheapest first:

1. deterministic  — segment, normalise, match against the alias dictionary
2. approximate    — RapidFuzz, for typos; never auto-confirmed
3. model-assisted — out of scope here on purpose: an LLM is used once, offline,
                    to *propose aliases*, which then land in CauseAlias and make
                    this module handle the same text deterministically forever.

Notes come in two shapes in real data: short tag-like ones ("Caldo/attivazione")
and narrative diary entries. Segmentation works on the first and produces
nonsense on the second, so the shape is detected and handled differently.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import time

from django.db.models import Q
from rapidfuzz import fuzz, process

from sleepit.models import (
    CauseAlias,
    NightCause,
    SleepNight,
    SleepStrategy,
    UnmatchedSegment,
)

FUZZY_THRESHOLD = 85
NARRATIVE_MIN_LENGTH = 60

SEGMENT_SPLIT = re.compile(r'\s*(?:[/+;,]|\s-\s|\be\b)\s*')

# Words that stand in for a clock time.
WORD_HOURS = {
    'mezzanotte': 0, "l'una": 1, 'una': 1, 'due': 2, 'tre': 3, 'quattro': 4,
    'cinque': 5, 'sei': 6, 'sette': 7, 'mezzogiorno': 12,
}

# "alle 02:45", "verso le 23.30", "intorno a mezzanotte", bare "01:20"
TIME_RE = re.compile(
    r"(?:(?P<prep>alle|all'|verso le|verso l'|verso|intorno alle|intorno a|dalle|fino alle|fino a)\s*)?"
    r"(?P<h>\b\d{1,2})[:.](?P<m>\d{2})\b"
    r"|(?:(?:alle|all'|verso le|verso l'|verso|intorno alle|intorno a|fino alle|fino a)\s*)"
    r"(?P<word>mezzanotte|mezzogiorno|l'una|una|due|tre|quattro|cinque|sei|sette)\b"
)

INITIAL_MARKERS = (
    'non riuscivo ad addormentarmi', 'ancora sveglio', 'tentativo di addormentarmi',
    'percezione di veglia', 'non riuscivo a dormire', 'faticato ad addormentarmi',
)
MAINTENANCE_MARKERS = (
    'risveglio', 'svegliato', 'mi sono svegliato', 'risvegli',
)
INTAKE_MARKERS = ('sonirem', 'assunzione', 'assunto', 'gocce')


def strip_accents(text):
    decomposed = unicodedata.normalize('NFKD', text)
    return ''.join(c for c in decomposed if not unicodedata.combining(c))


def normalize(text):
    """Lowercase, strip accents, collapse whitespace."""
    return re.sub(r'\s+', ' ', strip_accents(str(text)).lower()).strip()


def is_narrative(text):
    """True when the note reads as prose rather than as a tag."""
    norm = (text or '').strip()
    if len(norm) >= NARRATIVE_MIN_LENGTH:
        return True
    return bool(re.search(r'[.!?]\s+\S', norm))


def split_segments(text):
    """Break a tag-style note into its parts."""
    parts = (p.strip(' .-') for p in SEGMENT_SPLIT.split(text or ''))
    return [p for p in parts if p]


def _parse_hm(hour, minute):
    hour, minute = int(hour), int(minute)
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return time(hour, minute)
    return None


def extract_times(text):
    """Return every clock time in *text*, in order, as ``(time, context)``."""
    found = []
    norm = normalize(text)
    for m in TIME_RE.finditer(norm):
        if m.group('word'):
            value = time(WORD_HOURS[m.group('word')], 0)
        else:
            value = _parse_hm(m.group('h'), m.group('m'))
        if value is None:
            continue
        start = max(0, m.start() - 60)
        found.append((value, norm[start:m.end() + 40]))
    return found


def assign_times(text):
    """Map the clock times in a narrative note onto bedtime/intake/wake."""
    times = extract_times(text)
    if not times:
        return {}

    norm = normalize(text)
    result = {}

    for value, context in times:
        if 'a letto' in context or 'addormentarmi' in context or 'coricato' in context:
            result.setdefault('bedtime', value)
        elif 'sveglia alle' in context or 'sveglia verso' in context:
            result['final_wake'] = value
        elif any(marker in context for marker in INTAKE_MARKERS):
            result['intake_time'] = value

    # A trailing "sveglia alle 07:45" is the morning, whatever else matched.
    tail = re.search(r'sveglia (?:alle|verso le|verso)\s*(\d{1,2})[:.](\d{2})', norm)
    if tail:
        value = _parse_hm(tail.group(1), tail.group(2))
        if value:
            result['final_wake'] = value

    return result


def detect_onset_type(text):
    norm = normalize(text)
    initial = any(m in norm for m in INITIAL_MARKERS)
    maintenance = any(m in norm for m in MAINTENANCE_MARKERS)
    if initial and maintenance:
        return SleepNight.MIXED
    if initial:
        return SleepNight.INITIAL
    if maintenance:
        return SleepNight.MAINTENANCE
    return SleepNight.UNKNOWN


def count_night_wakes(text):
    norm = normalize(text)
    hits = len(re.findall(r'risveglio|svegliato|risvegliato', norm))
    return hits or None


def _alias_index(user):
    """Alias patterns visible to *user*: their own plus the system ones."""
    pk = getattr(user, 'pk', None)
    aliases = (
        CauseAlias.objects
        .filter(Q(user__isnull=True) | Q(user_id=pk))
        .select_related('cause')
    )
    index = {}
    for alias in aliases:
        if alias.cause.user_id not in (None, pk):
            continue
        index.setdefault(normalize(alias.pattern), []).append(alias)
    return index


def match_causes(text, user):
    """Return ``[(cause, source, confidence)]`` plus the fragments left over."""
    if not text:
        return [], []

    index = _alias_index(user)
    if not index:
        return [], split_segments(text)

    matches, unmatched = {}, []
    patterns = list(index)

    def record(alias, source, confidence):
        cause = alias.cause
        current = matches.get(cause.pk)
        if current is None or confidence > current[2]:
            matches[cause.pk] = (cause, source, confidence)

    if is_narrative(text):
        # Spot patterns anywhere in the prose; do not segment.
        norm = normalize(text)
        for pattern in patterns:
            if pattern in norm:
                for alias in index[pattern]:
                    record(alias, NightCause.RULE, 1.0)
    else:
        for segment in split_segments(text):
            norm = normalize(segment)
            hit = next((p for p in patterns if p == norm), None)
            if hit is None:
                hit = next((p for p in patterns if p in norm or norm in p), None)
            if hit is not None:
                for alias in index[hit]:
                    record(alias, NightCause.RULE, 1.0)
                continue

            best = process.extractOne(norm, patterns, scorer=fuzz.ratio)
            if best and best[1] >= FUZZY_THRESHOLD:
                for alias in index[best[0]]:
                    record(alias, NightCause.FUZZY, round(best[1] / 100, 2))
            else:
                unmatched.append(segment)

    return list(matches.values()), unmatched


def match_strategies(text, user):
    if not text:
        return []
    norm = normalize(text)
    found = []
    strategies = SleepStrategy.objects.filter(
        Q(user__isnull=True) | Q(user_id=getattr(user, 'pk', None))
    )
    for strategy in strategies:
        words = normalize(strategy.label).split()
        if all(w in norm for w in words if len(w) > 3):
            found.append(strategy)
    return found


@dataclass
class Extraction:
    """Everything a note yields, ready to be written onto a SleepNight."""

    causes: list = field(default_factory=list)       # (SleepCause, source, confidence)
    strategies: list = field(default_factory=list)
    unmatched: list = field(default_factory=list)
    onset_type: str = SleepNight.UNKNOWN
    bedtime: time = None
    intake_time: time = None
    final_wake: time = None
    night_wakes: int = None

    @property
    def times(self):
        return {
            'bedtime': self.bedtime,
            'intake_time': self.intake_time,
            'final_wake': self.final_wake,
        }


def extract(text, user):
    """Full pipeline over one note."""
    causes, unmatched = match_causes(text, user)
    result = Extraction(
        causes=causes,
        strategies=match_strategies(text, user),
        unmatched=unmatched,
    )
    # Times and onset markers are read from every note. Only cause matching
    # cares whether the note is prose or a tag: "Risveglio per naso tappato"
    # is short, but it still says the awakening happened mid-night.
    times = assign_times(text)
    result.bedtime = times.get('bedtime')
    result.intake_time = times.get('intake_time')
    result.final_wake = times.get('final_wake')
    result.onset_type = detect_onset_type(text)
    if result.onset_type in (SleepNight.MAINTENANCE, SleepNight.MIXED):
        result.night_wakes = count_night_wakes(text)
    return result


def apply_to_night(night, text=None, confirm=False):
    """Run extraction over *night* and persist what it finds.

    Fields already filled in by hand are never overwritten; causes entered
    manually keep their provenance.
    """
    text = night.note if text is None else text
    result = extract(text, night.user)

    for attr in ('bedtime', 'intake_time', 'final_wake', 'night_wakes'):
        if getattr(night, attr) is None and getattr(result, attr) is not None:
            setattr(night, attr, getattr(result, attr))
    if night.onset_type == SleepNight.UNKNOWN:
        night.onset_type = result.onset_type
    night.save()

    for cause, source, confidence in result.causes:
        NightCause.objects.get_or_create(
            night=night, cause=cause,
            defaults={'source': source, 'confidence': confidence, 'confirmed': confirm},
        )
    if result.strategies:
        night.strategies.add(*result.strategies)

    for segment in result.unmatched:
        row, made = UnmatchedSegment.objects.get_or_create(
            user=night.user, text=segment[:120]
        )
        if not made:
            row.occurrences += 1
            row.save(update_fields=['occurrences', 'last_seen'])

    return result
