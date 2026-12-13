# core/views/dashboard.py
import calendar
import json
import logging
from datetime import date as date_type
from decimal import Decimal

from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, Sum
from django.utils import timezone
from django.views.generic import (
    ListView,
)

from ..models import Transaction
from .helpers import is_family

logger = logging.getLogger(__name__)



# ===========================================================================
# DASHBOARD

# ===========================================================================

class DashboardView(LoginRequiredMixin, ListView):
    template_name = 'core/dashboard.html'
    context_object_name = 'transactions'

    def get_queryset(self):
        queryset = Transaction.objects.filter(user=self.request.user).select_related('category')
        today = timezone.now().date()
        raw_start = self.request.GET.get('start_date', '').strip()
        raw_end   = self.request.GET.get('end_date', '').strip()
        try:
            self.start_date = date_type.fromisoformat(raw_start) if raw_start else today.replace(day=1)
        except ValueError:
            self.start_date = today.replace(day=1)
        try:
            self.end_date = date_type.fromisoformat(raw_end) if raw_end else today.replace(day=calendar.monthrange(today.year, today.month)[1])
        except ValueError:
            self.end_date = today.replace(day=calendar.monthrange(today.year, today.month)[1])
        return queryset.filter(date__range=[self.start_date, self.end_date])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        qs = self.get_queryset()
        context['start_date'] = self.start_date
        context['end_date'] = self.end_date
        if is_family(self.request.user):
            context.update(self._family_context(self.request.user, qs))
        else:
            context.update(self._standard_context(qs))
        return context

    def _standard_context(self, qs):
        income = qs.filter(amount__gt=0).aggregate(total=Sum('amount'))['total'] or Decimal('0')
        expenses = qs.filter(amount__lt=0).aggregate(total=Sum('amount'))['total'] or Decimal('0')
        pie_data_raw = (
            qs.filter(amount__lt=0)
            .values('category__name', 'category__color')
            .annotate(total=Sum('amount'), count=Count('id'))
            .filter(total__lt=0)
            .order_by('total')
        )
        pie_list = [
            {
                'category__name': item['category__name'],
                'category__color': item['category__color'] or '#3B82F6',
                'total': float(item['total']),
                'count': item['count'],
            }
            for item in pie_data_raw
        ]
        return {
            'is_family': False,
            'total_income': income,
            'total_expenses': abs(expenses),
            'total_balance': income + expenses,
            'pie_data_json': json.dumps(pie_list),
            'pie_data': pie_list,
        }

    def _family_context(self, user, qs):
        fp = user.family_profile
        expenses = qs.filter(amount__lt=0)
        m1_total = abs(float(expenses.filter(paid_by=Transaction.MEMBER_1).aggregate(t=Sum('amount'))['t'] or 0))
        m2_total = abs(float(expenses.filter(paid_by=Transaction.MEMBER_2).aggregate(t=Sum('amount'))['t'] or 0))
        total = m1_total + m2_total
        fair_share = total / 2
        balance = round(m1_total - fair_share, 2)
        if balance > 0:
            debtor, creditor, debt = fp.member_2, fp.member_1, balance
        elif balance < 0:
            debtor, creditor, debt = fp.member_1, fp.member_2, abs(balance)
        else:
            debtor = creditor = None
            debt = 0
        pie_data_raw = (
            expenses.values('category__name', 'category__color')
            .annotate(total=Sum('amount'), count=Count('id'))
            .order_by('total')
        )
        pie_list = [
            {
                'category__name': item['category__name'],
                'category__color': item['category__color'] or '#3B82F6',
                'total': float(item['total']),
                'count': item['count'],
            }
            for item in pie_data_raw
        ]
        return {
            'is_family': True,
            'family_profile': fp,
            'total_expenses': total,
            'm1_total': m1_total,
            'm2_total': m2_total,
            'fair_share': fair_share,
            'debtor': debtor,
            'creditor': creditor,
            'debt': debt,
            'pie_data_json': json.dumps(pie_list),
            'pie_data': pie_list,
        }
