# core/views/analytics.py
import json
import logging
import math

from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Sum
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.generic import (
    TemplateView,
)

from ..models import Transaction
from .helpers import is_family

logger = logging.getLogger(__name__)



# ===========================================================================
# ANALYTICS

# ===========================================================================

class AnalyticsView(LoginRequiredMixin, TemplateView):
    template_name = 'core/analytics.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        today = timezone.now()
        current_year = today.year
        current_month = today.month
        family = is_family(user)

        available_years = sorted(
            set(list(user.transactions.dates('date', 'year').values_list('date__year', flat=True)) + [current_year]),
            reverse=True,
        )
        try:
            selected_year = int(self.request.GET.get('year', current_year))
        except (ValueError, TypeError):
            selected_year = current_year
        if selected_year not in available_years:
            selected_year = current_year

        qs = user.transactions.filter(date__year=selected_year)

        expense_by_month = [0.0] * 12
        income_by_month = [0.0] * 12
        for item in qs.filter(amount__lt=0).values('date__month').annotate(t=Sum('amount')):
            expense_by_month[item['date__month'] - 1] = abs(float(item['t']))
        if not family:
            for item in qs.filter(amount__gt=0).values('date__month').annotate(t=Sum('amount')):
                income_by_month[item['date__month'] - 1] = float(item['t'])
        balance_by_month = [round(income_by_month[i] - expense_by_month[i], 2) for i in range(12)]

        # Spese per giorno della settimana
        weekday_totals = [0.0] * 7
        for t_date, t_amount in qs.filter(amount__lt=0).values_list('date', 'amount'):
            weekday_totals[t_date.weekday()] += abs(float(t_amount))

        # Mese tipo EWM
        month_vs_avg = None
        if selected_year == current_year and current_month >= 2:
            import calendar as cal
            from datetime import date as date_cls
            today_date = today.date()
            decay = math.log(2) / 180
            monthly_totals = (
                user.transactions.filter(amount__lt=0)
                .exclude(date__year=current_year, date__month=current_month)
                .values('date__year', 'date__month')
                .annotate(total=Sum('amount'))
            )
            weighted_sum = weight_total = 0.0
            for item in monthly_totals:
                y, m = item['date__year'], item['date__month']
                last_day = cal.monthrange(y, m)[1]
                ref_date = date_cls(y, m, last_day)
                days_ago = (today_date - ref_date).days
                if days_ago > 0:
                    w = math.exp(-decay * days_ago)
                    weighted_sum += abs(float(item['total'])) * w
                    weight_total += w
            if weight_total > 0:
                typical_month = weighted_sum / weight_total
                this_month_expense = expense_by_month[current_month - 1]
                diff_pct = ((this_month_expense - typical_month) / typical_month) * 100
                month_vs_avg = {
                    'this_month': this_month_expense,
                    'past_avg': round(typical_month, 2),
                    'diff_pct': round(diff_pct, 1),
                    'is_over': diff_pct > 0,
                }

        total_income = sum(income_by_month)
        total_expense = sum(expense_by_month)
        total_balance = total_income - total_expense
        savings_rate = (total_balance / total_income * 100) if total_income > 0 else 0
        months_with_expense = sum(1 for e in expense_by_month if e > 0)
        avg_monthly_expense = total_expense / months_with_expense if months_with_expense else 0

        member_breakdown = None
        if family:
            fp = user.family_profile
            m1_by_month = [0.0] * 12
            m2_by_month = [0.0] * 12
            for item in qs.filter(amount__lt=0, paid_by=Transaction.MEMBER_1).values('date__month').annotate(t=Sum('amount')):
                m1_by_month[item['date__month'] - 1] = abs(float(item['t']))
            for item in qs.filter(amount__lt=0, paid_by=Transaction.MEMBER_2).values('date__month').annotate(t=Sum('amount')):
                m2_by_month[item['date__month'] - 1] = abs(float(item['t']))
            member_breakdown = {
                'member_1_name': fp.member_1,
                'member_2_name': fp.member_2,
                'member_1_data': json.dumps(m1_by_month),
                'member_2_data': json.dumps(m2_by_month),
                'member_1_total': sum(m1_by_month),
                'member_2_total': sum(m2_by_month),
            }

        income_by_category = []
        expense_by_category = []
        if not family:
            cat_qs = (
                qs.filter(amount__gt=0)
                .values('category__name', 'category__color')
                .annotate(total=Sum('amount'))
                .order_by('-total')
            )
            income_by_category = [
                {'name': c['category__name'], 'total': float(c['total']), 'color': c['category__color'] or '#3B82F6'}
                for c in cat_qs
            ]
            exp_qs = (
                qs.filter(amount__lt=0)
                .values('category__name', 'category__color')
                .annotate(total=Sum('amount'))
                .order_by('total')
            )
            expense_by_category = [
                {'name': c['category__name'], 'total': float(abs(c['total'])), 'color': c['category__color'] or '#EF4444'}
                for c in exp_qs
            ]

        month_labels = [
            _('Jan'), _('Feb'), _('Mar'), _('Apr'), _('May'), _('Jun'),
            _('Jul'), _('Aug'), _('Sep'), _('Oct'), _('Nov'), _('Dec'),
        ]
        weekday_labels = [
            _('Mon'), _('Tue'), _('Wed'), _('Thu'), _('Fri'), _('Sat'), _('Sun'),
        ]
        ctx.update({
            'is_family': family,
            'family_profile': user.family_profile if family else None,
            'selected_year': selected_year,
            'available_years': available_years,
            'expense_data': json.dumps(expense_by_month),
            'income_data': json.dumps(income_by_month),
            'balance_data': json.dumps(balance_by_month),

            'weekday_data': json.dumps(weekday_totals),
            'weekday_labels': json.dumps(weekday_labels),
            'month_labels': json.dumps(month_labels),
            'month_vs_avg': month_vs_avg,
            'total_income': total_income,
            'total_expense': total_expense,
            'total_balance': total_balance,
            'savings_rate': round(savings_rate, 1),
            'avg_monthly_expense': avg_monthly_expense,
            'member_breakdown': member_breakdown,
            'income_by_category': json.dumps(income_by_category),
            'expense_by_category': json.dumps(expense_by_category),
        })
        return ctx
