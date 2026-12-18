from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet

from import_export.admin import ImportMixin
from import_export.formats import base_formats

from apps.courses.admin import publish_selected

from .models import Option, Question
from .resources import QuestionResource


class OptionFormSet(BaseInlineFormSet):
    """A question needs at least 2 options and exactly 1 correct one."""

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        kept = [f.cleaned_data for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        if len(kept) < 2:
            raise ValidationError("Add at least 2 options.")
        if sum(1 for o in kept if o.get("is_correct")) != 1:
            raise ValidationError("Mark exactly 1 option as correct.")


class OptionInline(admin.TabularInline):
    model = Option
    formset = OptionFormSet
    extra = 4


@admin.register(Question)
class QuestionAdmin(ImportMixin, admin.ModelAdmin):
    resource_classes = [QuestionResource]
    import_formats = [base_formats.CSV, base_formats.XLSX, base_formats.JSON]
    actions = [publish_selected]
    list_display = ("text", "topic", "difficulty", "is_published", "is_on_hold", "updated_at")
    list_filter = ("topic__course", "topic", "difficulty", "is_published", "is_on_hold")
    fieldsets = [
        (None, {"fields": ("topic", "text", "difficulty")}),
        ("Shown after the user answers", {"fields": ("explanation", "use_case", "code_example", "interview_question", "interview_answer")}),
        ("Availability", {"fields": ("is_published", "is_on_hold", "start_at", "end_at")}),
    ]
    search_fields = ("text",)
    inlines = [OptionInline]
