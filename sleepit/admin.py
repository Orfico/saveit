from django.contrib import admin

from sleepit.models import (
    CauseAlias,
    NightCause,
    SleepCause,
    SleepNight,
    SleepProfile,
    SleepStrategy,
    UnmatchedSegment,
)


class NightCauseInline(admin.TabularInline):
    model = NightCause
    extra = 0
    autocomplete_fields = ['cause']


class CauseAliasInline(admin.TabularInline):
    model = CauseAlias
    extra = 0


@admin.register(SleepNight)
class SleepNightAdmin(admin.ModelAdmin):
    list_display = ['date', 'user', 'drops', 'onset_type', 'intake_time', 'short_note']
    list_filter = ['onset_type', 'user']
    date_hierarchy = 'date'
    search_fields = ['note']
    inlines = [NightCauseInline]
    filter_horizontal = ['strategies']

    @admin.display(description='Note')
    def short_note(self, obj):
        return (obj.note[:60] + '…') if len(obj.note) > 60 else obj.note


@admin.register(SleepCause)
class SleepCauseAdmin(admin.ModelAdmin):
    list_display = ['label', 'key', 'domain', 'user']
    list_filter = ['domain', 'user']
    search_fields = ['key', 'label']
    inlines = [CauseAliasInline]


@admin.register(SleepStrategy)
class SleepStrategyAdmin(admin.ModelAdmin):
    list_display = ['label', 'key', 'user']
    search_fields = ['key', 'label']


@admin.register(UnmatchedSegment)
class UnmatchedSegmentAdmin(admin.ModelAdmin):
    list_display = ['text', 'occurrences', 'user', 'last_seen']
    search_fields = ['text']


admin.site.register(SleepProfile)
