"""Form widgets.

SplitTimeWidget exists because of the native time picker. On Android, Chrome
opens its own clock dialog for <input type="time">, sized by the OS and out of
reach of the page's CSS. In Italian its button row — keyboard icon, Cancella,
Annulla, Imposta — is wider than the dialog, and "Imposta", the button that
confirms, ends up off-screen.

Two <select> elements avoid the dialog altogether: on a phone each opens a
plain list that closes on tap, with no button row to overflow.
"""
from datetime import time

from django import forms
from django.utils.translation import gettext_lazy as _

EMPTY = ('', '–')


def _two_digits(values):
    return [(f'{v:02d}', f'{v:02d}') for v in values]


class SplitTimeWidget(forms.MultiWidget):
    """Hour and minute as two selects, rendered as HH : MM.

    Minutes step by five, which covers how sleep times get written down
    ("verso le 23:30"). A stored time that falls between steps — one typed
    by hand or imported — is still offered, so editing a night never
    silently rounds it.
    """

    template_name = 'sleepit/widgets/split_time.html'

    def __init__(self, attrs=None, minute_step=5):
        self.minute_step = minute_step
        select_attrs = {
            'class': 'rounded-lg border border-gray-300 px-2 py-2.5 text-center '
                     'focus:outline-none focus:ring-2 focus:ring-indigo-500',
        }
        widgets = {
            'h': forms.Select(
                choices=[EMPTY] + _two_digits(range(24)),
                attrs={**select_attrs, 'aria-label': _('Hour')},
            ),
            'm': forms.Select(
                choices=[EMPTY] + _two_digits(range(0, 60, minute_step)),
                attrs={**select_attrs, 'aria-label': _('Minutes')},
            ),
        }
        super().__init__(widgets, attrs)

    def decompress(self, value):
        if not value:
            return ['', '']
        if isinstance(value, str):
            hour, _sep, minute = value.partition(':')
            return [hour[:2], minute[:2]]
        if isinstance(value, time):
            return [f'{value.hour:02d}', f'{value.minute:02d}']
        return ['', '']

    def get_context(self, name, value, attrs):
        values = value if isinstance(value, (list, tuple)) else self.decompress(value)
        minute = values[1] if len(values) > 1 else ''
        minutes = self.widgets[1]
        if minute and minute not in {v for v, _label in minutes.choices}:
            # Keep an off-step value selectable instead of dropping it.
            minutes.choices = [EMPTY] + sorted(
                [c for c in minutes.choices if c[0]] + [(minute, minute)]
            )
        return super().get_context(name, value, attrs)

    def value_from_datadict(self, data, files, name):
        hour, minute = super().value_from_datadict(data, files, name)
        if not hour and not minute:
            return ''
        if not hour:
            # A minute with no hour is not a time. Returning something the
            # field cannot parse surfaces the usual "enter a valid time"
            # error instead of discarding the minute without a word.
            return f'--:{minute}'
        return f'{hour}:{minute or "00"}'
