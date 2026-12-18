from datetime import timedelta

from django.contrib import messages
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from sleepit.forms import SleepNightForm
from sleepit.models import SleepNight
from sleepit.services import extraction

from .base import SleepitMixin


class NightFormMixin(SleepitMixin):
    model = SleepNight
    form_class = SleepNightForm
    template_name = 'sleepit/night_form.html'
    success_url = reverse_lazy('sleepit:dashboard')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        response = super().form_valid(form)
        if self.object.note and not form.cleaned_data.get('causes'):
            extraction.apply_to_night(self.object)
        messages.success(self.request, _('Night saved.'))
        return response


class NightCreateView(NightFormMixin, CreateView):
    def get_initial(self):
        return {
            'date': timezone.localdate() - timedelta(days=1),
            'drops': self.get_profile().default_drops,
        }


class NightUpdateView(NightFormMixin, UpdateView):
    pass


class NightDeleteView(SleepitMixin, DeleteView):
    model = SleepNight
    template_name = 'sleepit/night_confirm_delete.html'
    success_url = reverse_lazy('sleepit:dashboard')

    def form_valid(self, form):
        messages.success(self.request, _('Night deleted.'))
        return super().form_valid(form)


class NightListView(SleepitMixin, ListView):
    model = SleepNight
    template_name = 'sleepit/night_list.html'
    context_object_name = 'nights'
    paginate_by = 50

    def get_queryset(self):
        qs = super().get_queryset().prefetch_related('cause_links__cause', 'strategies')
        cause = self.request.GET.get('cause')
        if cause:
            qs = qs.filter(cause_links__cause__key=cause)
        onset = self.request.GET.get('onset')
        if onset in dict(SleepNight.ONSET_TYPES):
            qs = qs.filter(onset_type=onset)
        return qs.distinct().order_by('-date')
