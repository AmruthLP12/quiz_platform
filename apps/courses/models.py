from django.db import models
from django.db.models import Q
from django.utils import timezone


def visible_q(prefix=""):
    """Filter for 'users can see this'. prefix looks up a parent, e.g. 'course__'."""
    now = timezone.now()
    return (
        Q(**{f"{prefix}is_published": True, f"{prefix}is_on_hold": False})
        & (Q(**{f"{prefix}start_at__isnull": True}) | Q(**{f"{prefix}start_at__lte": now}))
        & (Q(**{f"{prefix}end_at__isnull": True}) | Q(**{f"{prefix}end_at__gt": now}))
    )


class Availability(models.Model):
    """Shared fields: when is this shown to users."""

    is_published = models.BooleanField(default=False)
    is_on_hold = models.BooleanField(default=False)
    start_at = models.DateTimeField(null=True, blank=True)
    end_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class CourseQuerySet(models.QuerySet):
    def visible(self):
        return self.filter(visible_q())


class Course(Availability):
    class Color(models.TextChoices):
        BLUE = "blue", "Blue"
        VIOLET = "violet", "Violet"
        TEAL = "teal", "Teal"
        GREEN = "green", "Green"
        ORANGE = "orange", "Orange"
        SLATE = "slate", "Slate"

    class Level(models.TextChoices):
        BEGINNER = "beginner", "Beginner"
        INTERMEDIATE = "intermediate", "Intermediate"
        ADVANCED = "advanced", "Advanced"

    title = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    level = models.CharField(max_length=15, choices=Level, default=Level.BEGINNER)
    description = models.TextField(blank=True, help_text="What this course is, in a sentence or two. Shown on the home page.")
    color = models.CharField(max_length=10, choices=Color, default=Color.BLUE)

    objects = CourseQuerySet.as_manager()

    def __str__(self):
        return self.title


class TopicQuerySet(models.QuerySet):
    def visible(self):
        # A hidden course hides its topics too.
        return self.filter(visible_q() & visible_q("course__"))


class Topic(Availability):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="topics")
    title = models.CharField(max_length=200)
    slug = models.SlugField()
    description = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)

    objects = TopicQuerySet.as_manager()

    class Meta:
        ordering = ["course", "order"]
        constraints = [
            models.UniqueConstraint(fields=["course", "slug"], name="unique_topic_slug_per_course"),
        ]

    def __str__(self):
        return f"{self.course} / {self.title}"
