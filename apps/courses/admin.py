from django.contrib import admin

from .models import Course, Topic

@admin.action(description="Publish selected")
def publish_selected(modeladmin, request, queryset):
    queryset.update(is_published=True)


AVAILABILITY = ("is_published", "is_on_hold", "start_at", "end_at")


class TopicInline(admin.TabularInline):
    model = Topic
    extra = 0
    fields = ("title", "slug", "order", *AVAILABILITY)
    prepopulated_fields = {"slug": ("title",)}


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("title", "level", "color", *AVAILABILITY[:2], "start_at", "end_at")
    list_filter = ("level", *AVAILABILITY[:2])
    search_fields = ("title",)
    prepopulated_fields = {"slug": ("title",)}
    inlines = [TopicInline]
    actions = [publish_selected]


@admin.register(Topic)
class TopicAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "order", *AVAILABILITY[:2])
    list_filter = ("course", *AVAILABILITY[:2])
    search_fields = ("title",)
    prepopulated_fields = {"slug": ("title",)}
    actions = [publish_selected]
