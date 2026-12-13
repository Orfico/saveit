# core/views/recurring.py
import json
import logging

from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views import View
from django.views.generic import (
    ListView,
)

from ..models import Category, Transaction

logger = logging.getLogger(__name__)



# ===========================================================================
# RECURRING TRANSACTIONS

# ===========================================================================

class RecurringTransactionsView(LoginRequiredMixin, ListView):
    model = Transaction
    template_name = 'core/recurring_transactions.html'
    context_object_name = 'recurring_transactions'

    def get_queryset(self):
        return Transaction.objects.filter(
            user=self.request.user, is_recurring=True,
        ).select_related('category').order_by('-date')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['categories'] = Category.objects.filter(
            Q(user=self.request.user) | Q(scope=Category.GLOBAL)
        ).order_by('type', 'name')
        return context


class RecurringTransactionDeleteView(LoginRequiredMixin, View):
    def post(self, request, pk):
        try:
            data = json.loads(request.body)
            delete_copies = data.get('delete_copies', False)
            master = Transaction.objects.get(pk=pk, user=request.user, is_recurring=True)
            today = timezone.now().date()
            deleted_count = 0
            if delete_copies:
                copies = Transaction.objects.filter(
                    user=request.user, category=master.category,
                    description=master.description, amount=master.amount,
                    is_recurring=False, date__gt=today,
                )
                deleted_count = copies.count()
                copies.delete()
            # Preserve the master as a regular historical transaction instead of deleting it
            master.is_recurring = False
            master.save()
            return JsonResponse({
                'success': True,
                'message': f'Recurring transaction stopped. '
                           f'{"" if not delete_copies else f"{deleted_count} future copies also deleted."}',
            })
        except Transaction.DoesNotExist:
            return JsonResponse({'success': False, 'error': 'Recurring transaction not found'}, status=404)
        except Exception as e:
            logger.error(f"Error deleting recurring transaction: {e}")
            return JsonResponse({'success': False, 'error': str(e)}, status=500)


class RecurringTransactionUpdateView(LoginRequiredMixin, View):
    def post(self, request, pk):
        try:
            data = json.loads(request.body)
            update_copies = data.get('update_copies', False)
            master = Transaction.objects.get(pk=pk, user=request.user, is_recurring=True)
            old_category = master.category
            old_description = master.description
            old_amount = master.amount
            if 'amount' in data:
                master.amount = data['amount']
            if 'category_id' in data:
                master.category_id = data['category_id']
            if 'description' in data:
                master.description = data['description']
            if 'notes' in data:
                master.notes = data['notes']
            if 'recurrence_interval' in data:
                master.recurrence_interval = data['recurrence_interval']
            if 'recurrence_days' in data:
                master.recurrence_days = data.get('recurrence_days') or None
            master.save()
            updated_count = 0
            if update_copies:
                today = timezone.now().date()
                copies = Transaction.objects.filter(
                    user=request.user, category=old_category,
                    description=old_description, amount=old_amount,
                    is_recurring=False, date__gt=today,
                )
                updated_count = copies.update(
                    amount=master.amount, category=master.category,
                    description=master.description, notes=master.notes,
                )
            return JsonResponse({
                'success': True,
                'message': f'Recurring transaction updated. '
                           f'{"" if not update_copies else f"{updated_count} future copies also updated."}',
            })
        except Transaction.DoesNotExist:
            return JsonResponse({'success': False, 'error': 'Recurring transaction not found'}, status=404)
        except Exception as e:
            logger.error(f"Error updating recurring transaction: {e}")
            return JsonResponse({'success': False, 'error': str(e)}, status=500)
