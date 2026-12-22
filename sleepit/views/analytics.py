import json

from django.utils import timezone
from django.views.generic import TemplateView

from sleepit.services import stats

from .base import SleepitMixin


class AnalyticsView(SleepitMixin, TemplateView):
    """The detailed section: everything the dashboard leaves out."""

    template_name = 'sleepit/analytics.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user

        years = stats.available_years(user)
        try:
            year = int(self.request.GET.get('year', years[0]))
        except (TypeError, ValueError):
            year = years[0]
        if year not in years:
            year = years[0]

        causes = stats.cause_counts(user)
        ctx['available_years'] = years
        ctx['selected_year'] = year
        ctx['summary'] = stats.summary(user)
        ctx['causes'] = causes
        ctx['co_occurrence'] = stats.co_occurrence(user)
        ctx['drops_by_cause'] = stats.drops_by_cause(user)
        ctx['strategies'] = stats.strategy_counts(user)
        ctx['onset'] = stats.onset_distribution(user)
        ctx['chart_data'] = json.dumps({
            'weekday': stats.weekday_distribution(user),
            'histogram': stats.drops_histogram(user),
            'latency': stats.latency_series(user),
            'period': stats.by_period(user, period='month', limit=24),
            'domains': causes['domains'],
            'onset': ctx['onset'],
            # Every year at once, so changing the year redraws the calendar
            # in place instead of reloading the page and losing the scroll.
            'heatmap': {str(y): stats.calendar_heatmap(user, year=y) for y in years},
            'year': year,
            'today': timezone.localdate().isoformat(),
        })
        return ctx
