# core/views/helpers.py
"""Shared helpers and constants for the views package."""

from django.contrib import messages
from django.utils.translation import gettext as _

ANALYTICS_STOPWORDS = {
    'di', 'da', 'in', 'su', 'per', 'con', 'tra', 'fra',
    'del', 'della', 'dello', 'dei', 'degli', 'delle',
    'al', 'alla', 'allo', 'ai', 'agli', 'alle',
    'il', 'la', 'lo', 'i', 'gli', 'le',
    'un', 'una', 'uno', 'e', 'o', 'ma', 'se', 'che', 'non',
    'a', 'è', 'ho', 'ha', 'the', 'and', 'or', 'at', 'to',
    'of', 'for', 'on', 'by', 'with',
}


def is_family(user):
    return hasattr(user, 'family_profile')


def _add_propagation_messages(request, transaction):
    """Add per-member success/error messages after a family transaction is saved."""
    if not is_family(request.user):
        return
    try:
        fp = request.user.family_profile
    except Exception:
        return
    members = list(fp.linked_members.select_related('user').all())
    if not members:
        return
    propagated_ids = set(transaction.derived_transactions.values_list('user_id', flat=True))
    success = [fm.user.username for fm in members if fm.user_id in propagated_ids]
    failed  = [fm.user.username for fm in members if fm.user_id not in propagated_ids]
    if success:
        messages.success(request, _('Propagated to: %(users)s') % {'users': ', '.join(success)})
    if failed:
        messages.error(request, _('Propagation failed for: %(users)s') % {'users': ', '.join(failed)})
