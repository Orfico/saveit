# core/views/transactions.py
import csv
import io
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    ListView,
    UpdateView,
)

from ..forms import TransactionForm
from ..models import Category, Transaction
from ..utils.transaction_import import (
    is_duplicate_transaction,
    resolve_category,
)
from .helpers import _add_propagation_messages, is_family

logger = logging.getLogger(__name__)



# ===========================================================================
# TRANSACTIONS

# ===========================================================================

class TransactionListView(LoginRequiredMixin, ListView):
    model = Transaction
    template_name = 'core/transaction_list.html'
    context_object_name = 'transactions'
    paginate_by = 20

    def get_queryset(self):
        queryset = Transaction.objects.filter(user=self.request.user).select_related('category')
        search_query = self.request.GET.get('search', '').strip()
        if search_query:
            queryset = queryset.filter(
                Q(description__icontains=search_query) |
                Q(notes__icontains=search_query) |
                Q(category__name__icontains=search_query)
            )
        category_id = self.request.GET.get('category')
        if category_id:
            queryset = queryset.filter(category_id=category_id)
        date_from = self.request.GET.get('date_from')
        date_to = self.request.GET.get('date_to')
        if date_from:
            queryset = queryset.filter(date__gte=date_from)
        if date_to:
            queryset = queryset.filter(date__lte=date_to)
        return queryset.order_by('-date', '-created_at')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['categories'] = Category.objects.filter(user=self.request.user)
        context['search_query'] = self.request.GET.get('search', '')
        context['date_from'] = self.request.GET.get('date_from', '')
        context['date_to'] = self.request.GET.get('date_to', '')
        context['category_id'] = self.request.GET.get('category', '')
        context['search'] = self.request.GET.get('search', '')
        context['is_family'] = is_family(self.request.user)
        qs = self.get_queryset()
        context['filtered_count'] = qs.count()
        has_search = any([
            context['search_query'],
            context['date_from'],
            context['date_to'],
            context['category_id'],
        ])
        context['has_active_search'] = has_search
        if has_search:
            agg = qs.aggregate(
                total_income=Sum('amount', filter=Q(amount__gt=0)),
                total_expense=Sum('amount', filter=Q(amount__lt=0)),
            )
            context['search_income']  = agg['total_income']  or 0
            context['search_expense'] = abs(agg['total_expense'] or 0)
            context['search_net']     = (agg['total_income'] or 0) + (agg['total_expense'] or 0)
        if context['is_family']:
            context['family_profile'] = self.request.user.family_profile
        else:
            context['family_memberships'] = (
                self.request.user.family_memberships
                .select_related('family_profile__user')
                .all()
            )
        return context


class TransactionCreateView(LoginRequiredMixin, CreateView):
    model = Transaction
    form_class = TransactionForm
    template_name = 'core/transaction_form.html'
    success_url = reverse_lazy('core:transaction_list')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        new_category_name = form.cleaned_data.get('new_category_name')
        if new_category_name:
            category = Category.objects.get_or_create(
                name=new_category_name,
                user=self.request.user,
                type=form.cleaned_data.get('category_type', Category.EXPENSE),
                defaults={'scope': Category.PERSONAL, 'color': form.cleaned_data.get('category_color', '#3B82F6')},
            )[0]
            form.instance.category = category
        form.instance.user = self.request.user
        response = super().form_valid(form)
        _add_propagation_messages(self.request, self.object)
        return response

    def form_invalid(self, form):
        logger.warning(f"Transaction form invalid: {form.errors}")
        return super().form_invalid(form)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['is_family'] = is_family(self.request.user)
        if ctx['is_family']:
            ctx['family_profile'] = self.request.user.family_profile
        return ctx


class TransactionUpdateView(LoginRequiredMixin, UpdateView):
    model = Transaction
    form_class = TransactionForm
    template_name = 'core/transaction_form.html'
    success_url = reverse_lazy('core:transaction_list')

    def get_queryset(self):
        return Transaction.objects.filter(user=self.request.user)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        new_category_name = form.cleaned_data.get('new_category_name')
        if new_category_name:
            category = Category.objects.get_or_create(
                name=new_category_name,
                user=self.request.user,
                type=form.cleaned_data.get('category_type', Category.EXPENSE),
                defaults={'scope': Category.PERSONAL, 'color': form.cleaned_data.get('category_color', '#3B82F6')},
            )[0]
            form.instance.category = category
        response = super().form_valid(form)
        if is_family(self.request.user):
            _add_propagation_messages(self.request, self.object)
        else:
            messages.success(self.request, _('Transaction updated.'))
        return response

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['is_family'] = is_family(self.request.user)
        if ctx['is_family']:
            ctx['family_profile'] = self.request.user.family_profile
        return ctx


class TransactionDeleteView(LoginRequiredMixin, DeleteView):
    model = Transaction
    template_name = 'core/transaction_confirm_delete.html'
    success_url = reverse_lazy('core:transaction_list')

    def get_queryset(self):
        return Transaction.objects.filter(user=self.request.user)


# ===========================================================================
# CSV EXPORT / IMPORT / BULK DELETE

# ===========================================================================

class ExportTransactionsView(LoginRequiredMixin, View):
    def get(self, request):
        qs = Transaction.objects.select_related('category').filter(user=request.user)
        date_from = request.GET.get('date_from')
        date_to = request.GET.get('date_to')
        category_id = request.GET.get('category')
        search = request.GET.get('search', '').strip()
        if date_from:
            qs = qs.filter(date__gte=date_from)
        if date_to:
            qs = qs.filter(date__lte=date_to)
        if category_id:
            qs = qs.filter(category_id=category_id)
        if search:
            qs = qs.filter(
                Q(description__icontains=search) |
                Q(notes__icontains=search) |
                Q(category__name__icontains=search)
            )
        qs = qs.order_by('-date', '-created_at')
        response = HttpResponse(content_type='text/csv')
        # Tells the page the download started: see static/js/loading.js.
        response.set_cookie(
            'download_started', '1', max_age=60,
            samesite='Lax', httponly=False, secure=not settings.DEBUG,
        )
        response['Content-Disposition'] = 'attachment; filename="transactions.csv"'
        writer = csv.writer(response)
        writer.writerow(['id', 'date', 'description', 'amount', 'category', 'notes', 'is_recurring', 'paid_by'])
        for t in qs:
            writer.writerow([
                t.pk, t.date, t.description, t.amount, t.category.name,
                t.notes, t.is_recurring, t.paid_by or '',
            ])
        return response


class ImportTransactionsView(LoginRequiredMixin, View):
    def post(self, request):
        csv_file = request.FILES.get('csv_file')
        if not csv_file or not csv_file.name.endswith('.csv'):
            messages.error(request, _('Please upload a valid CSV file.'))
            return redirect('core:transaction_list')

        imported = skipped = errors = 0
        try:
            decoded = csv_file.read().decode('utf-8')
            try:
                dialect = csv.Sniffer().sniff(decoded[:2048], delimiters=',;\t')
            except csv.Error:
                dialect = csv.excel
            reader = csv.DictReader(io.StringIO(decoded), dialect=dialect)

            from datetime import datetime as dt
            DATE_FORMATS = ['%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y', '%d-%m-%Y', '%Y/%m/%d']

            def parse_date(raw):
                raw = raw.strip()
                for fmt in DATE_FORMATS:
                    try:
                        return dt.strptime(raw, fmt).date().isoformat()
                    except ValueError:
                        continue
                raise ValueError(f'Unrecognised date format: {raw}')

            paid_by_map = {}
            if is_family(request.user):
                fp = request.user.family_profile
                paid_by_map = {
                    fp.member_1.strip().lower(): Transaction.MEMBER_1,
                    fp.member_2.strip().lower(): Transaction.MEMBER_2,
                    Transaction.MEMBER_1: Transaction.MEMBER_1,
                    Transaction.MEMBER_2: Transaction.MEMBER_2,
                }

            for row_num, row in enumerate(reader, start=2):
                try:
                    amount_val = float(row['amount'].strip())
                    if paid_by_map:
                        amount_val = -abs(amount_val)

                    cat_name = row['category'].strip()
                    category = resolve_category(cat_name, amount_val, request.user)

                    parsed_date = parse_date(row['date'])
                    row_id = row.get('id', '').strip()

                    if row_id:
                        # UPDATE existing transaction by id
                        try:
                            existing = Transaction.objects.get(pk=int(row_id), user=request.user)
                            existing.date         = parsed_date
                            existing.description  = row.get('description', '').strip()
                            existing.amount       = amount_val
                            existing.category     = category
                            existing.notes        = row.get('notes', '').strip()
                            existing.is_recurring = row.get('is_recurring', 'False').strip() == 'True'
                            raw_pb = row.get('paid_by', '').strip()
                            existing.paid_by = paid_by_map.get(raw_pb.lower()) if paid_by_map else (raw_pb or None)
                            existing.save()
                            imported += 1
                        except Transaction.DoesNotExist:
                            logger.warning(
                                f'CSV import row {row_num}: id={row_id} non trovato o '
                                f'non appartiene all\'utente — riga saltata.'
                            )
                            errors += 1
                        continue

                    # INSERT — duplicate check solo per nuovi record
                    if is_duplicate_transaction(request.user, parsed_date, amount_val, category):
                        logger.info(
                            f'CSV import row {row_num}: duplicato ignorato — '
                            f'{row["date"]} {amount_val} {category.name}'
                        )
                        skipped += 1
                        continue

                    raw_paid_by = row.get('paid_by', '').strip()
                    if paid_by_map:
                        paid_by = paid_by_map.get(raw_paid_by.lower()) or None
                        if raw_paid_by and not paid_by:
                            logger.warning(
                                f'CSV import row {row_num}: paid_by "{raw_paid_by}" '
                                f'non riconosciuto — impostato a None.'
                            )
                    else:
                        paid_by = raw_paid_by or None

                    Transaction.objects.create(
                        user=request.user,
                        date=parsed_date,
                        description=row.get('description', '').strip(),
                        amount=amount_val,
                        category=category,
                        notes=row.get('notes', '').strip(),
                        is_recurring=row.get('is_recurring', 'False').strip() == 'True',
                        paid_by=paid_by,
                    )
                    imported += 1
                except Exception as e:
                    logger.error(f'CSV import row {row_num}: errore — {e}')
                    errors += 1

        except Exception as e:
            logger.error(f'CSV import: errore lettura file — {e}')
            messages.error(request, _('Error reading the file.'))
            return redirect('core:transaction_list')

        parts = [_('%(count)d transaction(s) imported/updated') % {'count': imported}]
        if skipped:
            parts.append(_('%(count)d duplicate(s) skipped') % {'count': skipped})
        if errors:
            parts.append(_('%(count)d row(s) skipped due to errors') % {'count': errors})
        messages.success(request, ' · '.join(parts) + '.')
        return redirect('core:transaction_list')


class BulkDeleteTransactionsView(LoginRequiredMixin, View):
    def post(self, request):
        qs = Transaction.objects.filter(user=request.user)
        date_from   = request.POST.get('date_from', '').strip()
        date_to     = request.POST.get('date_to', '').strip()
        category_id = request.POST.get('category', '').strip()
        search      = request.POST.get('search', '').strip()
        if date_from:
            qs = qs.filter(date__gte=date_from)
        if date_to:
            qs = qs.filter(date__lte=date_to)
        if category_id:
            qs = qs.filter(category_id=category_id)
        if search:
            qs = qs.filter(
                Q(description__icontains=search) |
                Q(notes__icontains=search) |
                Q(category__name__icontains=search)
            )
        count = qs.delete()[0]
        messages.success(request, _('%(count)d transaction(s) deleted.') % {'count': count})
        return redirect('core:transaction_list')
