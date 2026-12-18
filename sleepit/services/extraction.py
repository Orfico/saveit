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
# Sentences about a different night. "Notte precedente risveglio prima delle 5"
# says nothing about tonight, but it does bear on it (sleep debt), so these are
# removed only before reading the insomnia type — never before matching causes.
OTHER_NIGHT_RE = re.compile(
    r'[^.;]*\b(?:notte precedente|notte prima|ieri notte|la sera prima)\b[^.;]*[.;]?')
# "Vacanza: come la notte precedente" carries the whole night over instead.
SAME_AS_PREVIOUS_RE = re.compile(
    r'\bcome (?:la notte|quella) precedente\b|\bcome ieri\b|\bidem\b')
INTAKE_MARKERS = ('sonirem', 'assunzione', 'assunto', 'assunti', 'gocce')
BEDTIME_MARKERS = ('a letto', 'coricato', 'addormentarmi', 'andato a dormire')
# Word-bounded: "svegliato" contains "sveglia", and a mid-night awakening
# is not the morning wake-up.
WAKE_RE = re.compile(r'\bsveglia\b')
# How far a marker may sit from a time and still describe it, and what it
# costs to reach across a full stop to find one.
MARKER_MAX_DISTANCE = 60
CROSS_SENTENCE_PENALTY = 25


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


def find_times(text):
    """Every clock time in *text* as ``(value, position)`` in the normalised text."""
    found = []
    norm = normalize(text)
    for m in TIME_RE.finditer(norm):
        if m.group('word'):
            value = time(WORD_HOURS[m.group('word')], 0)
            position = m.start('word')
        else:
            value = _parse_hm(m.group('h'), m.group('m'))
            # Anchor on the digits, not on m.start(): the optional preposition
            # ("verso le") is part of the match and would shift one time's
            # position but not its neighbour's, skewing every distance.
            position = m.start('h')
        if value is not None:
            found.append((value, position))
    return found


def extract_times(text):
    """Every clock time in *text*, in order."""
    return [(value, normalize(text)[max(0, pos - 60):pos + 40])
            for value, pos in find_times(text)]


def _marker_positions(norm, markers):
    positions = []
    for marker in markers:
        positions.extend(m.start() for m in re.finditer(re.escape(marker), norm))
    return positions


def _sentence_of(norm):
    """Return a function mapping a character offset to its sentence number."""
    boundaries = [m.start() for m in re.finditer(r'[.;]', norm)]

    def index(position):
        return sum(1 for b in boundaries if b < position)

    return index


def assign_times(text):
    """Map the clock times in a note onto bedtime / intake / wake.

    A fixed context window around each time reaches into the neighbouring
    clause and mislabels notes like "Risveglio a 01:20 ..., assunzione Sonirem
    alle 02:45", where both times sit near the word "assunzione". So instead
    every time is scored by its distance to the nearest marker of each kind,
    and each field keeps the closest candidate.
    """
    times = find_times(text)
    if not times:
        return {}

    norm = normalize(text)
    markers = {
        'intake_time': _marker_positions(norm, INTAKE_MARKERS),
        'bedtime': _marker_positions(norm, BEDTIME_MARKERS),
        'final_wake': [m.start() for m in WAKE_RE.finditer(norm)],
    }

    sentence_of = _sentence_of(norm)

    def cost(position, marker):
        """Distance, penalised when the marker sits in another sentence.

        "... intorno a mezzanotte. Sveglia alle 07:30" puts the word "sveglia"
        twelve characters from midnight, but a full stop separates two events:
        without the penalty the intake time is filed as the wake-up time.
        """
        penalty = 0 if sentence_of(position) == sentence_of(marker) else CROSS_SENTENCE_PENALTY
        return abs(position - marker) + penalty

    best = {}
    for value, position in times:
        scored = []
        for name, places in markers.items():
            if places:
                scored.append((min(cost(position, p) for p in places), name))
        scored = [(d, n) for d, n in scored if d <= MARKER_MAX_DISTANCE]
        if not scored:
            continue
        distance, name = min(scored)
        if name not in best or distance < best[name][0]:
            best[name] = (distance, value)

    result = {name: value for name, (_distance, value) in best.items()}

    # A trailing "sveglia alle 07:45" is the morning, whatever else matched.
    tail = re.search(r'sveglia (?:alle|verso le|verso)?\s*(\d{1,2})[:.](\d{2})', norm)
    if tail:
        value = _parse_hm(tail.group(1), tail.group(2))
        if value:
            result['final_wake'] = value

    return result


def refers_to_previous_night(text):
    """True when the note just says the night went like the one before."""
    return bool(SAME_AS_PREVIOUS_RE.search(normalize(text)))


def detect_onset_type(text):
    norm = OTHER_NIGHT_RE.sub(' ', normalize(text))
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
    norm = OTHER_NIGHT_RE.sub(' ', normalize(text))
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
    if night.onset_type == SleepNight.UNKNOWN and refers_to_previous_night(text):
        previous = (
            SleepNight.objects
            .filter(user=night.user, date__lt=night.date)
            .exclude(onset_type=SleepNight.UNKNOWN)
            .order_by('-date')
            .first()
        )
        if previous and (night.date - previous.date).days == 1:
            night.onset_type = previous.onset_type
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
