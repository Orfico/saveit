# sleepit/urls.py
from django.urls import path

from . import views

app_name = 'sleepit'

urlpatterns = [
    path('', views.DashboardView.as_view(), name='dashboard'),

    # Nights
    path('nights/', views.NightListView.as_view(), name='night_list'),
    path('nights/new/', views.NightCreateView.as_view(), name='night_create'),
    path('nights/<int:pk>/edit/', views.NightUpdateView.as_view(), name='night_update'),
    path('nights/<int:pk>/delete/', views.NightDeleteView.as_view(), name='night_delete'),

    # Analytics
    path('analytics/', views.AnalyticsView.as_view(), name='analytics'),

    # Taxonomy
    path('causes/', views.CausesView.as_view(), name='causes'),
    path('causes/new/', views.CauseCreateView.as_view(), name='cause_create'),
    path('causes/merge/', views.CauseMergeView.as_view(), name='cause_merge'),
    path('causes/aliases/new/', views.AliasCreateView.as_view(), name='alias_create'),
    path('causes/links/<int:pk>/', views.ConfirmCauseView.as_view(), name='cause_confirm'),
    path('causes/segments/<int:pk>/dismiss/', views.DismissSegmentView.as_view(),
         name='segment_dismiss'),
    path('causes/reclassify/', views.ReclassifyView.as_view(), name='reclassify'),

    # Data
    path('data/', views.ImportView.as_view(), name='data'),
    path('data/export/', views.ExportView.as_view(), name='export'),
    path('data/settings/', views.SettingsView.as_view(), name='settings'),
]
