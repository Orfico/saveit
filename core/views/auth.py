# core/views/auth.py
import logging

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.utils.translation import gettext as _
from django.views.generic import (
    CreateView,
)

from ..forms import CustomAuthenticationForm, CustomUserCreationForm
from ..models import FamilyProfile

logger = logging.getLogger(__name__)



# ===========================================================================
# AUTH

# ===========================================================================

class CustomLoginView(LoginView):
    form_class = CustomAuthenticationForm
    template_name = 'core/login.html'
    redirect_authenticated_user = True

    def get_success_url(self):
        return reverse_lazy('core:dashboard')

    def form_invalid(self, form):
        messages.error(self.request, _('Invalid username or password.'))
        return super().form_invalid(form)


class RegisterView(CreateView):
    form_class = CustomUserCreationForm
    template_name = 'core/register.html'
    success_url = reverse_lazy('core:dashboard')

    def form_valid(self, form):
        response = super().form_valid(form)
        user = self.object

        if self.request.POST.get('is_family_account'):
            member_1 = self.request.POST.get('member_1', '').strip()
            member_2 = self.request.POST.get('member_2', '').strip()
            if member_1 and member_2:
                FamilyProfile.objects.create(user=user, member_1=member_1, member_2=member_2)
            else:
                messages.warning(
                    self.request,
                    _('Account created as standard: enter both members\' names to activate family mode.'),
                )

        username = form.cleaned_data.get('username')
        password = form.cleaned_data.get('password1')
        authenticated_user = authenticate(username=username, password=password)
        login(self.request, authenticated_user)
        logger.info(f"✅ User registered successfully: {user.username}")
        messages.success(self.request, _('Welcome %(username)s! Your account has been created.') % {'username': username})
        return response

    def form_invalid(self, form):
        logger.warning(f"❌ Registration failed with errors: {form.errors.as_json()}")
        messages.error(self.request, _('Registration failed. Please correct the errors below.'))
        return super().form_invalid(form)


def logout_view(request):
    logout(request)
    messages.success(request, _('Logout successful.'))
    return redirect('core:login')
