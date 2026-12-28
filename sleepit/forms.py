from django import forms
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from sleepit.models import (
    CauseAlias,
    NightCause,
    SleepCause,
    SleepNight,
    SleepProfile,
    SleepStrategy,
)
from sleepit.widgets import SplitTimeWidget

INPUT = ('w-full rounded-lg border border-gray-300 px-3 py-2.5 '
         'focus:outline-none focus:ring-2 focus:ring-indigo-500')

# <input type="date"> only accepts an ISO value. Under an Italian or French
# locale Django would localise it to 17/12/2026, which the native control
# silently rejects, leaving the field blank. Pinning the widget format is the
# fix; the browser still *displays* it in the user's own format. (Times no
# longer use a native input at all: see sleepit/widgets.py.)
DATE_FORMAT = '%Y-%m-%d'


def visible_to(model, user):
    return model.objects.filter(Q(user=None) | Q(user=user))


class SleepNightForm(forms.ModelForm):
    """One night. Causes are handled by hand because of the through model."""

    causes = forms.ModelMultipleChoiceField(
        queryset=SleepCause.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label=_('Causes'),
    )

    class Meta:
        model = SleepNight
        fields = [
            'date', 'drops', 'bedtime', 'intake_time', 'final_wake',
            'night_wakes', 'onset_type', 'strategies', 'note',
        ]
        widgets = {
            'date': forms.DateInput(format=DATE_FORMAT,
                                    attrs={'type': 'date', 'class': INPUT}),
            'drops': forms.NumberInput(attrs={
                'min': 0, 'max': 60, 'inputmode': 'numeric',
                'class': 'w-24 text-center text-2xl font-bold rounded-lg '
                         'border border-gray-300 py-2',
            }),
            'bedtime': SplitTimeWidget(),
            'intake_time': SplitTimeWidget(),
            'final_wake': SplitTimeWidget(),
            'night_wakes': forms.NumberInput(attrs={'min': 0, 'max': 20, 'class': INPUT}),
            'onset_type': forms.Select(attrs={'class': INPUT}),
            'strategies': forms.CheckboxSelectMultiple(),
            'note': forms.Textarea(attrs={
                'rows': 4, 'class': INPUT,
                'placeholder': 'Com’è andata la notte? Orari, risvegli, cosa hai provato…',
            }),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields['causes'].queryset = visible_to(SleepCause, user)
        self.fields['strategies'].queryset = visible_to(SleepStrategy, user)
        self.fields['strategies'].required = False
        if self.instance.pk:
            self.fields['causes'].initial = self.instance.causes.all()

    @property
    def time_fields(self):
        """The three clock times, for the template to lay out as a group."""
        return [self['bedtime'], self['intake_time'], self['final_wake']]

    def clean_date(self):
        date = self.cleaned_data['date']
        existing = SleepNight.objects.filter(user=self.user, date=date)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise forms.ValidationError(
                _('A night is already recorded for this date.')
            )
        return date

    def save(self, commit=True):
        night = super().save(commit=False)
        night.user = self.user
        if commit:
            night.save()
            self.save_m2m()
            self._sync_causes(night)
        return night

    def _sync_causes(self, night):
        """Reconcile the selected causes, preserving provenance where possible."""
        selected = set(self.cleaned_data.get('causes', []))
        existing = {link.cause: link for link in night.cause_links.all()}

        for cause in selected - set(existing):
            NightCause.objects.create(
                night=night, cause=cause, source=NightCause.MANUAL,
                confidence=1, confirmed=True,
            )
        for cause, link in existing.items():
            if cause not in selected:
                link.delete()
            elif not link.confirmed:
                # Keeping a suggested cause is the user confirming it.
                link.confirmed = True
                link.save(update_fields=['confirmed'])


class CsvImportForm(forms.Form):
    file = forms.FileField(
        label=_('CSV file'),
        widget=forms.ClearableFileInput(attrs={
            'accept': '.csv,text/csv,text/plain',
            'data-filename-target': 'chosenFile',
            # Il file input nativo ha una larghezza intrinseca fissa che su
            # Chrome mobile (etichette localizzate) sborda dalla card.
            'class': 'block w-full max-w-full text-sm text-gray-700',
        }),
    )
    replace = forms.BooleanField(
        required=False,
        label=_('Replace all existing nights'),
        help_text=_('Leave off to merge: nights with the same date are updated.'),
    )

    def clean_file(self):
        uploaded = self.cleaned_data['file']
        if uploaded.size > 2 * 1024 * 1024:
            raise forms.ValidationError(_('File too large (max 2 MB).'))
        try:
            return uploaded.read().decode('utf-8-sig')
        except UnicodeDecodeError:
            raise forms.ValidationError(_('The file is not valid UTF-8 text.'))


class SleepProfileForm(forms.ModelForm):
    class Meta:
        model = SleepProfile
        fields = ['acute_phase_end', 'default_drops']
        widgets = {
            'acute_phase_end': forms.DateInput(
                format=DATE_FORMAT, attrs={'type': 'date', 'class': INPUT}),
            'default_drops': forms.NumberInput(attrs={'min': 0, 'max': 60, 'class': INPUT}),
        }


class SleepCauseForm(forms.ModelForm):
    class Meta:
        model = SleepCause
        fields = ['label', 'domain']
        widgets = {
            'label': forms.TextInput(attrs={'class': INPUT}),
            'domain': forms.Select(attrs={'class': INPUT}),
        }


class CauseAliasForm(forms.ModelForm):
    class Meta:
        model = CauseAlias
        fields = ['cause', 'pattern', 'match_type']
        widgets = {
            'cause': forms.Select(attrs={'class': INPUT}),
            'pattern': forms.TextInput(attrs={'class': INPUT}),
            'match_type': forms.Select(attrs={'class': INPUT}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['cause'].queryset = visible_to(SleepCause, user)
