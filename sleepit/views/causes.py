from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import CreateView, TemplateView

from sleepit.forms import CauseAliasForm, SleepCauseForm
from sleepit.models import CauseAlias, NightCause, SleepCause, UnmatchedSegment

from .base import SleepitMixin


class CausesView(SleepitMixin, TemplateView):
    """Taxonomy maintenance: categories, aliases, and the unmatched backlog."""

    template_name = 'sleepit/causes.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        ctx['causes'] = (
            SleepCause.objects
            .filter(Q(user=None) | Q(user=user))
            .annotate(
                night_count=Count('night_links',
                                  filter=Q(night_links__night__user=user)),
                alias_count=Count('aliases', distinct=True),
            )
            .order_by('domain', 'label')
        )
        ctx['unmatched'] = UnmatchedSegment.objects.filter(user=user)[:30]
        ctx['unconfirmed'] = (
            NightCause.objects
            .filter(night__user=user, confirmed=False)
            .select_related('cause', 'night')
            .order_by('-night__date')[:30]
        )
        ctx['cause_form'] = SleepCauseForm()
        ctx['alias_form'] = CauseAliasForm(user=user)
        return ctx


class CauseCreateView(SleepitMixin, CreateView):
    model = SleepCause
    form_class = SleepCauseForm
    success_url = reverse_lazy('sleepit:causes')
    template_name = 'sleepit/causes.html'

    def form_valid(self, form):
        from sleepit.services.extraction import normalize

        form.instance.user = self.request.user
        form.instance.key = normalize(form.cleaned_data['label']).replace(' ', '_')[:60]
        messages.success(self.request, _('Category added.'))
        return super().form_valid(form)

    def form_invalid(self, form):
        messages.error(self.request, _('Could not add the category.'))
        return redirect('sleepit:causes')


class AliasCreateView(SleepitMixin, CreateView):
    model = CauseAlias
    form_class = CauseAliasForm
    success_url = reverse_lazy('sleepit:causes')
    template_name = 'sleepit/causes.html'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        form.instance.user = self.request.user
        messages.success(self.request, _('Alias added.'))
        return super().form_valid(form)

    def form_invalid(self, form):
        messages.error(self.request, _('Could not add the alias.'))
        return redirect('sleepit:causes')


class CauseMergeView(SleepitMixin, View):
    """Move everything from one category onto another, then drop the source."""

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        visible = SleepCause.objects.filter(Q(user=None) | Q(user=request.user))
        source = get_object_or_404(visible, pk=request.POST.get('source'))
        target = get_object_or_404(visible, pk=request.POST.get('target'))

        if source == target:
            messages.error(request, _('Pick two different categories.'))
            return redirect('sleepit:causes')
        if source.is_global:
            messages.error(request, _('System categories cannot be merged away.'))
            return redirect('sleepit:causes')

        moved = 0
        for link in NightCause.objects.filter(cause=source, night__user=request.user):
            exists = NightCause.objects.filter(night=link.night, cause=target).exists()
            if exists:
                link.delete()
            else:
                link.cause = target
                link.save(update_fields=['cause'])
                moved += 1

        CauseAlias.objects.filter(cause=source, user=request.user).update(cause=target)
        label = source.label
        source.delete()

        messages.success(request, _(
            '“%(source)s” merged into “%(target)s” (%(n)d nights moved).'
        ) % {'source': label, 'target': target.label, 'n': moved})
        return redirect('sleepit:causes')


class ConfirmCauseView(SleepitMixin, View):
    """Accept a suggested classification."""

    def post(self, request, pk, *args, **kwargs):
        link = get_object_or_404(NightCause, pk=pk, night__user=request.user)
        if request.POST.get('action') == 'reject':
            link.delete()
            messages.success(request, _('Suggestion removed.'))
        else:
            link.confirmed = True
            link.save(update_fields=['confirmed'])
            messages.success(request, _('Suggestion confirmed.'))
        return redirect('sleepit:causes')


class DismissSegmentView(SleepitMixin, View):
    def post(self, request, pk, *args, **kwargs):
        segment = get_object_or_404(UnmatchedSegment, pk=pk, user=request.user)
        segment.delete()
        messages.success(request, _('Fragment dismissed.'))
        return redirect('sleepit:causes')
