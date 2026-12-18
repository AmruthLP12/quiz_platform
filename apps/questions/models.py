from django.db import models

from apps.courses.models import Availability, Topic, visible_q


class QuestionQuerySet(models.QuerySet):
    def visible(self):
        # A hidden topic or course hides its questions too.
        return self.filter(visible_q() & visible_q("topic__") & visible_q("topic__course__"))


class Question(Availability):
    topic = models.ForeignKey(Topic, on_delete=models.PROTECT, related_name="questions")
    class Difficulty(models.TextChoices):
        EASY = "easy", "Easy"
        MEDIUM = "medium", "Medium"
        HARD = "hard", "Hard"

    text = models.TextField()
    difficulty = models.CharField(max_length=10, choices=Difficulty, default=Difficulty.MEDIUM)
    # Everything below is shown only after the user has answered (rule 3).
    explanation = models.TextField(blank=True, help_text="Why the answer is right.")
    use_case = models.TextField(blank=True, help_text="Where this shows up in real work.")
    code_example = models.TextField(blank=True, help_text="A short code sample.")
    interview_question = models.TextField(blank=True, help_text="A related question an interviewer might ask.")
    interview_answer = models.TextField(blank=True, help_text="A short model answer. Hidden behind a button until the user asks.")

    objects = QuestionQuerySet.as_manager()

    class Meta:
        permissions = [("import_question", "Can import questions from a file")]

    def __str__(self):
        return self.text[:60]


class Option(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="options")
    text = models.CharField(max_length=500)
    is_correct = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["question", "order"]
        constraints = [
            # At most one correct option per question. "At least one" is checked in services.
            models.UniqueConstraint(
                fields=["question"], condition=models.Q(is_correct=True), name="one_correct_option_per_question"
            ),
        ]

    def __str__(self):
        return self.text[:60]
