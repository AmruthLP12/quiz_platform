import uuid

from django.conf import settings
from django.db import models

from apps.courses.models import Topic
from apps.questions.models import Option, Question


class QuizSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_sessions")
    topic = models.ForeignKey(Topic, on_delete=models.PROTECT, related_name="quiz_sessions")
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    score = models.PositiveSmallIntegerField(null=True, blank=True)  # set once, when finished


class Attempt(models.Model):
    """One question in a session. Created empty at session start, filled when answered."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(QuizSession, on_delete=models.CASCADE, related_name="attempts")
    question = models.ForeignKey(Question, on_delete=models.PROTECT, related_name="attempts")
    position = models.PositiveSmallIntegerField()
    selected_option = models.ForeignKey(Option, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    is_correct = models.BooleanField(null=True, blank=True)  # frozen at answer time (rule 7)
    answered_at = models.DateTimeField(null=True, blank=True)  # from the user's device
    received_at = models.DateTimeField(null=True, blank=True)  # when the server got it

    class Meta:
        ordering = ["session", "position"]
        constraints = [
            models.UniqueConstraint(fields=["session", "question"], name="unique_question_per_session"),
            models.UniqueConstraint(fields=["session", "position"], name="unique_position_per_session"),
        ]
