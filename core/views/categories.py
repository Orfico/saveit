# core/views/categories.py
import logging

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import models
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import (
    ListView,
)

from ..models import Category
from .helpers import is_family

logger = logging.getLogger(__name__)



# ===========================================================================
# CATEGORIES

# ===========================================================================

class CategoryListView(LoginRequiredMixin, ListView):
    model = Category
    template_name = 'core/categories_list.html'
    context_object_name = 'categories'

    def get_queryset(self):
        qs = Category.objects.filter(
            Q(user=self.request.user) | Q(scope=Category.GLOBAL)
        ).annotate(transaction_count=models.Count('transactions')).order_by('type', 'name')
        if is_family(self.request.user):
            qs = qs.filter(type=Category.EXPENSE)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['is_family'] = is_family(self.request.user)
        if ctx['is_family']:
            ctx['family_profile'] = self.request.user.family_profile
        return ctx


class CategoryCreateView(LoginRequiredMixin, View):
    def post(self, request):
        name = request.POST.get('name', '').strip()
        color = request.POST.get('color', '#3B82F6').strip()
        if is_family(request.user):
            cat_type = Category.EXPENSE
        else:
            cat_type = request.POST.get('type', Category.EXPENSE)
            if cat_type not in (Category.INCOME, Category.EXPENSE):
                cat_type = Category.EXPENSE
        if not name:
            messages.error(request, _('Category name is required.'))
            return redirect('core:categories_list')
        cat, cat_created = Category.objects.get_or_create(
            name=name, user=request.user, type=cat_type,
            defaults={'scope': Category.PERSONAL, 'color': color},
        )
        if cat_created:
            messages.success(request, _('Category "%(name)s" created.') % {'name': name})
        else:
            messages.warning(request, _('Category "%(name)s" already exists.') % {'name': name})
        return redirect('core:categories_list')


class CategoryUpdateView(LoginRequiredMixin, View):
    def post(self, request, pk):
        try:
            category = Category.objects.get(pk=pk, user=request.user)
        except Category.DoesNotExist:
            return JsonResponse({'success': False, 'error': _('Category not found')}, status=404)

        name = request.POST.get('name', '').strip()
        color = request.POST.get('color', '').strip() or category.color

        if not name:
            return JsonResponse({'success': False, 'error': _('Name is required')}, status=400)

        if Category.objects.filter(
            user=request.user, name=name, type=category.type
        ).exclude(pk=pk).exists():
            return JsonResponse(
                {'success': False, 'error': _('A category named "%(name)s" already exists') % {'name': name}}, status=400
            )

        category.name = name
        category.color = color
        category.save()
        return JsonResponse({'success': True, 'name': category.name, 'color': category.color})


class CategoryDeleteView(LoginRequiredMixin, View):
    def post(self, request, pk):
        try:
            category = Category.objects.get(pk=pk, user=request.user)
            transaction_count = category.transactions.count()
            if transaction_count > 0:
                return JsonResponse({
                    'success': False,
                    'error': _('Cannot delete category with %(count)d transaction(s). Move or delete them first.') % {'count': transaction_count},
                }, status=400)
            category_name = category.name
            category.delete()
            return JsonResponse({'success': True, 'message': _('Category "%(name)s" deleted successfully') % {'name': category_name}})
        except Category.DoesNotExist:
            return JsonResponse({'success': False, 'error': _('Category not found')}, status=404)
        except Exception as e:
            logger.error(f"Error deleting category: {str(e)}", exc_info=True)
            return JsonResponse({'success': False, 'error': _('Error deleting category')}, status=500)
