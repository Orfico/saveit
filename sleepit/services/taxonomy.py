"""Seed taxonomy: cause categories, their aliases, and strategies.

Plain data, so the same definitions can be loaded by a data migration (which
is how production gets them — Render's free tier has no shell to run a command
in), by a management command, and asserted against in tests.

The domain constants are spelled out rather than imported from the models, so
this module stays importable from a migration, where only historical models
exist. A test pins them to SleepCause.DOMAINS.
"""

E = 'environmental'
B = 'behavioural'
P = 'psychological'
F = 'physiological'

# key, label, domain, [aliases]
CAUSES = [
    ('letto_condiviso', 'Letto condiviso', E, ['letto condiviso', 'letto']),
    ('caldo', 'Caldo', E, ['caldo', 'afa', 'calore']),
    ('umidita', 'Umidità', E, ['umidita', 'umido']),
    ('luce', 'Luce', E, ['luce', 'luminosita', 'finestre']),
    ('rumore', 'Rumore', E, ['rumore', 'rumorosi', 'chiasso']),
    ('fuori_casa', 'Fuori casa', E, ['vacanza', 'viaggio', 'cambio di ambiente', 'albergo', 'hotel']),
    ('sonnellino_diurno', 'Sonnellino diurno', B, ['sonnellino', 'pisolino', 'riposino']),
    ('orario_irregolare', 'Orario irregolare', B, ['orario irregolare', 'orario di caricamento ritardato', 'tardi a letto']),
    ('schermi_serali', 'Schermi la sera', B, ['serie tv', 'schermo', 'telefono', 'televisione', 'film']),
    ('cena_fuori', 'Cena fuori', B, ['cena fuori', 'cenato fuori', 'ristorante']),
    ('caffeina', 'Caffeina', B, ['caffeina', 'caffe', 'the', 'energetica']),
    ('alcol', 'Alcol', B, ['alcol', 'vino', 'birra', 'alcolici']),
    ('allenamento_serale', 'Allenamento serale', B, ['allenamento serale', 'palestra la sera', 'corsa serale']),
    ('stress_lavoro', 'Stress lavorativo', P, ['stress lavoro', 'stress nuovo lavoro', 'stress', 'lavoro']),
    ('ansia_anticipatoria', 'Ansia anticipatoria', P, ['pre-colloquio', 'colloquio', 'ansia perche', 'il giorno dopo', 'domani']),
    ('ansia_post_evento', 'Ansia post-evento', P, ['esame svolto', 'ansia esame', 'dopo esame']),
    ('ansia_notturna', 'Ansia al risveglio', P, ['provando ansia', 'ansia al risveglio', 'svegliato con ansia']),
    ('iperarousal', 'Iperarousal', P, ['iperarousal', 'attivazione', 'totalmente attivo', 'perso la stanchezza']),
    ('ruminazione', 'Ruminazione', P, ['ruminazione', 'pensieri disfunzionali', 'rimuginio']),
    ('congestione_nasale', 'Congestione nasale', F, ['naso tappato', 'naso chiuso', 'congestione']),
    ('nicturia', 'Risveglio per minzione', F, ['stimolo vescica', 'vescica', 'bagno']),
    ('dolore', 'Dolore', F, ['dolore', 'mal di', 'dolori']),
    ('malessere', 'Malessere', F, ['febbre', 'influenza', 'raffreddore', 'malessere']),
    ('debito_sonno', 'Debito di sonno', F, ['debito di sonno', 'notte precedente risveglio', 'risveglio precoce']),
]

# key, label
STRATEGIES = [
    ('meditazione_guidata', 'Meditazione guidata'),
    ('suoni_rilassanti', 'Suoni rilassanti'),
    ('alzarsi_dal_letto', 'Alzarsi dal letto'),
    ('ristrutturazione_cognitiva', 'Ristrutturazione cognitiva'),
    ('respirazione', 'Esercizi di respirazione'),
    ('lettura', 'Lettura'),
    ('doccia_calda', 'Doccia calda'),
]


def seed(stdout=None, apps=None):
    """Create the system-wide taxonomy. Idempotent.

    Pass *apps* from inside a migration so the historical models are used.
    """
    if apps is not None:
        Cause = apps.get_model('sleepit', 'SleepCause')
        Alias = apps.get_model('sleepit', 'CauseAlias')
        Strategy = apps.get_model('sleepit', 'SleepStrategy')
    else:
        from sleepit.models import CauseAlias as Alias
        from sleepit.models import SleepCause as Cause
        from sleepit.models import SleepStrategy as Strategy

    created_causes = created_aliases = created_strategies = 0

    for key, label, domain, aliases in CAUSES:
        cause, made = Cause.objects.get_or_create(
            key=key, user=None, defaults={'label': label, 'domain': domain},
        )
        created_causes += int(made)
        for pattern in aliases:
            _, made = Alias.objects.get_or_create(
                cause=cause, pattern=pattern, user=None,
                defaults={'match_type': 'substring'},
            )
            created_aliases += int(made)

    for key, label in STRATEGIES:
        _, made = Strategy.objects.get_or_create(
            key=key, user=None, defaults={'label': label},
        )
        created_strategies += int(made)

    if stdout:
        stdout.write(
            f'Causes +{created_causes}, aliases +{created_aliases}, '
            f'strategies +{created_strategies}'
        )
    return created_causes, created_aliases, created_strategies
