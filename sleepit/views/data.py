from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import FormView, TemplateView

from sleepit.forms import CsvImportForm, SleepProfileForm
from sleepit.models import SleepNight
from sleepit.services import csv_io, extraction

from .base import SleepitMixin

# A download triggers no navigation, so the page cannot tell when the file has
# been handed over. The response drops a short-lived marker cookie and the page
# polls for it. The client sends nothing: an earlier version echoed a token
# back from the query string, which works but reflects user input into a
# Set-Cookie header for no benefit — the page only needs to know *that* the
# download started, not which one.
DOWNLOAD_COOKIE = 'download_started'


class ExportView(SleepitMixin, View):
    """Download every night as CSV."""

    def get(self, request, *args, **kwargs):
        payload = csv_io.export_csv(request.user)
        response = HttpResponse(payload, content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="sleepit_notti.csv"'
        # Readable by the page on purpose: that is what stops the spinner.
        response.set_cookie(
            DOWNLOAD_COOKIE, '1', max_age=60,
            samesite='Lax', httponly=False, secure=not settings.DEBUG,
        )
        return response


class ImportView(SleepitMixin, FormView):
    template_name = 'sleepit/data.html'
    form_class = CsvImportForm

    def get_success_url(self):
        return reverse('sleepit:data')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['profile_form'] = SleepProfileForm(instance=self.get_profile())
        ctx['night_count'] = self.get_queryset().count()
        ctx['columns'] = csv_io.COLUMNS
        return ctx

    def form_valid(self, form):
        result = csv_io.import_csv(
            self.request.user,
            form.cleaned_data['file'],
            replace=form.cleaned_data['replace'],
        )
        if not result['total']:
            messages.error(self.request, _('No valid rows found in the file.'))
        else:
            messages.success(self.request, _(
                '%(created)d nights added, %(updated)d updated, '
                '%(classified)d causes assigned.'
            ) % result)
        return super().form_valid(form)


class SettingsView(SleepitMixin, TemplateView):
    template_name = 'sleepit/data.html'

    def post(self, request, *args, **kwargs):
        form = SleepProfileForm(request.POST, instance=self.get_profile())
        if form.is_valid():
            form.save()
            messages.success(request, _('Settings saved.'))
        else:
            messages.error(request, _('Check the values and try again.'))
        return redirect('sleepit:data')


class ReclassifyView(SleepitMixin, View):
    """Re-run the deterministic extraction over every note."""

    def post(self, request, *args, **kwargs):
        touched = 0
        nights = SleepNight.objects.filter(user=request.user).exclude(note='')
        for night in nights:
            extraction.apply_to_night(night)
            touched += 1
        messages.success(request, _('%(n)d notes re-parsed.') % {'n': touched})
        return redirect('sleepit:causes')
