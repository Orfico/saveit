import json
from datetime import timedelta

from django.utils import timezone
from django.views.generic import TemplateView

from sleepit.forms import SleepNightForm
from sleepit.services import stats

from .base import SleepitMixin


class DashboardView(SleepitMixin, TemplateView):
    template_name = 'sleepit/dashboard.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        profile = ctx['profile']

        try:
            days = int(self.request.GET.get('range', 0)) or None
        except (TypeError, ValueError):
            days = None
        period = 'week' if self.request.GET.get('period') == 'week' else 'month'

        summary = stats.summary(user)
        ctx['summary'] = summary
        ctx['range_days'] = days
        ctx['period'] = period
        ctx['recent'] = (
            self.get_queryset()
            .prefetch_related('cause_links__cause')[:12]
        )
        ctx['quick_form'] = SleepNightForm(
            user=user,
            initial={
                'date': timezone.localdate() - timedelta(days=1),
                'drops': profile.default_drops,
            },
        )
        # Every variant goes out up front so switching weeks/months or the
        # 30/90/all range happens in the page: a reload sent the reader back to
        # the top. The data is a few dozen rows, and the query parameters still
        # pick the initial state, so a refresh or a bookmark keeps the choice.
        ctx['chart_data'] = json.dumps({
            'trend': stats.trend(user),
            'period': {
                'week': stats.by_period(user, period='week'),
                'month': stats.by_period(user, period='month'),
            },
            'causes': stats.cause_counts(user)['causes'][:8],
            'acute_phase_end': (
                profile.acute_phase_end.isoformat() if profile.acute_phase_end else None
            ),
            # The server's date, not the browser's: the range must cut where
            # stats.trend() would.
            'today': timezone.localdate().isoformat(),
            'selected': {'period': period, 'range': days},
        })
        return ctx
