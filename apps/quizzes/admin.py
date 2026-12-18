from django.contrib import admin

from .models import Attempt, QuizSession


class ReadOnlyMixin:
    """Quiz results are records of what happened. Look, filter, delete; never edit."""

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class AttemptInline(ReadOnlyMixin, admin.TabularInline):
    model = Attempt
    extra = 0
    fields = ("position", "question", "selected_option", "is_correct", "answered_at", "received_at")
    readonly_fields = fields
    can_delete = False


@admin.register(QuizSession)
class QuizSessionAdmin(ReadOnlyMixin, admin.ModelAdmin):
    list_display = ("id", "user", "topic", "score", "started_at", "finished_at")
    list_filter = ("topic__course", "topic", ("finished_at", admin.EmptyFieldListFilter))
    search_fields = ("user__email", "user__username", "topic__title")
    date_hierarchy = "started_at"
    list_select_related = ("user", "topic")
    inlines = [AttemptInline]


@admin.register(Attempt)
class AttemptAdmin(ReadOnlyMixin, admin.ModelAdmin):
    list_display = ("question", "session", "is_correct", "answered_at")
    list_filter = ("is_correct", "session__topic")
    search_fields = ("question__text", "session__user__email")
    list_select_related = ("question", "session__user")
