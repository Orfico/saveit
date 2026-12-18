"""Project-level template context.

Feature flags live here rather than in an app, so no app has to know about
another app's existence just to decide whether to show a link to it.
"""
from django.conf import settings


def feature_flags(request):
    return {'sleepit_enabled': settings.SLEEPIT_ENABLED}
