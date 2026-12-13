# core/views/settings.py
import logging
from datetime import date as date_type
from decimal import ROUND_HALF_UP, Decimal

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.shortcuts import get_object_or_404, redirect
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import (
    TemplateView,
)

from ..models import FamilyMember, FamilyProfile, Transaction
from ..utils.transaction_import import (
    is_duplicate_transaction,
    resolve_category_home_fallback,
)
from .helpers import is_family

logger = logging.getLogger(__name__)



# ===========================================================================
# SETTINGS & ACCOUNT SWITCHING

# ===========================================================================

class SettingsView(LoginRequiredMixin, TemplateView):
    template_name = 'core/settings.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        family = is_family(user)
        ctx['is_family'] = family
        if family:
            fp = user.family_profile
            ctx['family_profile'] = fp
            ctx['linked_members'] = fp.linked_members.select_related('user').all()
        ctx['family_memberships'] = user.family_memberships.select_related('family_profile__user').all()
        return ctx


class EnableFamilyModeView(LoginRequiredMixin, View):
    def post(self, request):
        if is_family(request.user):
            messages.info(request, _('This account is already a family account.'))
            return redirect('core:settings')

        member_1 = request.POST.get('member_1', '').strip()
        member_2 = request.POST.get('member_2', '').strip()
        if not member_1 or not member_2:
            messages.error(request, _('Enter both member names to activate family mode.'))
            return redirect('core:settings')

        FamilyProfile.objects.create(user=request.user, member_1=member_1, member_2=member_2)
        messages.success(request, _('Family mode activated. You can now add individual members.'))
        return redirect('core:settings')


class AddFamilyMemberView(LoginRequiredMixin, View):
    def post(self, request):
        if not is_family(request.user):
            messages.error(request, _('Only family accounts can add members.'))
            return redirect('core:settings')

        username = request.POST.get('username', '').strip()
        if not username:
            messages.error(request, _('Please enter a username.'))
            return redirect('core:settings')

        try:
            target_user = User.objects.get(username=username)
        except User.DoesNotExist:
            messages.error(request, _('No user found with that username.'))
            return redirect('core:settings')

        if target_user == request.user:
            messages.error(request, _('You cannot add yourself as a member.'))
            return redirect('core:settings')

        if is_family(target_user):
            messages.error(request, _('Only individual accounts can be added as members.'))
            return redirect('core:settings')

        fp = request.user.family_profile
        fm, created = FamilyMember.objects.get_or_create(family_profile=fp, user=target_user)
        if created:
            messages.success(request, _('%(username)s has been added as a member.') % {'username': username})
        else:
            messages.info(request, _('%(username)s is already a member of this family account.') % {'username': username})
        return redirect('core:settings')


class RemoveFamilyMemberView(LoginRequiredMixin, View):
    def post(self, request, pk):
        if not is_family(request.user):
            messages.error(request, _('Only family accounts can remove members.'))
            return redirect('core:settings')

        fm = get_object_or_404(FamilyMember, pk=pk, family_profile=request.user.family_profile)
        username = fm.user.username
        fm.delete()
        messages.success(request, _('%(username)s has been removed from your family account.') % {'username': username})
        return redirect('core:settings')


class SwitchAccountView(LoginRequiredMixin, View):
    def post(self, request, user_pk):
        try:
            target_user = User.objects.get(pk=user_pk)
        except User.DoesNotExist:
            messages.error(request, _('Account not found.'))
            return redirect('core:settings')

        current_user = request.user

        # Only individual → family switching is permitted.
        # Family accounts must not access individual members' private data.
        can_switch = (
            not is_family(current_user)
            and is_family(target_user)
            and current_user.family_memberships.filter(family_profile__user=target_user).exists()
        )

        if not can_switch:
            messages.error(request, _('You are not authorized to switch to this account.'))
            return redirect('core:settings')

        # Capture before login() potentially flushes the session when switching users.
        # Don't overwrite if already in a switched state (e.g. switching again from
        # a member account to a different member).
        already_switched = '_switch_from' in request.session
        original_pk = request.session.get('_switch_from', current_user.pk)

        # login() calls session.flush() when the user changes, clearing all data.
        login(request, target_user, backend='django.contrib.auth.backends.ModelBackend')

        # Re-set after login() so it survives the session flush.
        if not already_switched:
            request.session['_switch_from'] = original_pk
        messages.success(request, _('Switched to %(username)s\'s account.') % {'username': target_user.username})
        return redirect('core:dashboard')


class SyncFamilyTransactionsView(LoginRequiredMixin, View):
    def post(self, request):
        if is_family(request.user):
            messages.error(request, _('This feature is only available to individual accounts.'))
            return redirect('core:transaction_list')

        memberships = request.user.family_memberships.select_related('family_profile__user').all()
        if not memberships.exists():
            messages.error(request, _('You are not a member of any family account.'))
            return redirect('core:transaction_list')

        family_pk = request.POST.get('family_pk', '').strip()
        try:
            fm = memberships.get(family_profile__user_id=int(family_pk))
            family_user = fm.family_profile.user
        except (FamilyMember.DoesNotExist, ValueError, TypeError):
            messages.error(request, _('Invalid family account.'))
            return redirect('core:transaction_list')

        date_from_raw = request.POST.get('date_from', '').strip()
        date_to_raw = request.POST.get('date_to', '').strip()
        if not date_from_raw or not date_to_raw:
            messages.error(request, _('Please specify both a start and end date.'))
            return redirect('core:transaction_list')

        try:
            date_from_obj = date_type.fromisoformat(date_from_raw)
            date_to_obj = date_type.fromisoformat(date_to_raw)
        except ValueError:
            messages.error(request, _('Invalid date format.'))
            return redirect('core:transaction_list')

        if date_from_obj > date_to_obj:
            messages.error(request, _('The start date must not be after the end date.'))
            return redirect('core:transaction_list')

        family_txns = Transaction.objects.filter(
            user=family_user,
            date__gte=date_from_obj,
            date__lte=date_to_obj,
        ).select_related('category').order_by('date')

        total = family_txns.count()
        created = 0

        for txn in family_txns:
            halved = (Decimal(str(txn.amount)) / 2).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            category = resolve_category_home_fallback(txn.category.name, float(halved), request.user)
            if not is_duplicate_transaction(request.user, txn.date, halved, category):
                Transaction.objects.create(
                    user=request.user,
                    date=txn.date,
                    description=txn.description,
                    amount=halved,
                    category=category,
                    notes=txn.notes,
                    is_recurring=False,
                    paid_by=None,
                    source_transaction=txn,
                )
                created += 1

        messages.success(
            request,
            _('%(created)s of %(total)s transactions imported from the family account.') % {
                'created': created,
                'total': total,
            },
        )
        return redirect('core:transaction_list')


class SwitchBackView(LoginRequiredMixin, View):
    def post(self, request):
        original_pk = request.session.get('_switch_from')
        if not original_pk:
            messages.error(request, _('No account to switch back to.'))
            return redirect('core:dashboard')

        try:
            original_user = User.objects.get(pk=original_pk)
        except User.DoesNotExist:
            del request.session['_switch_from']
            messages.error(request, _('The original account no longer exists.'))
            return redirect('core:dashboard')

        del request.session['_switch_from']
        login(request, original_user, backend='django.contrib.auth.backends.ModelBackend')
        messages.success(request, _('Switched back to %(username)s\'s account.') % {'username': original_user.username})
        return redirect('core:dashboard')
