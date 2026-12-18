from django.contrib.auth.mixins import LoginRequiredMixin

from sleepit.models import SleepNight, SleepProfile


class SleepitMixin(LoginRequiredMixin):
    """Scopes every view to the signed-in user and exposes their settings."""

    def get_profile(self):
        profile, _ = SleepProfile.objects.get_or_create(user=self.request.user)
        return profile

    def get_queryset(self):
        return SleepNight.objects.filter(user=self.request.user)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['profile'] = self.get_profile()
        return ctx
