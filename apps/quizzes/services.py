"""All quiz rules live here. Views and the future API call these functions."""
from dataclasses import dataclass

from django.core.exceptions import PermissionDenied
from django.db import transaction

from django.utils import timezone

from apps.courses.models import Topic
from apps.questions.models import Option, Question

from .models import Attempt, QuizSession

QUESTIONS_PER_SESSION = 10


class QuizError(Exception):
    """The request breaks a quiz rule (bad option, no questions, ...)."""


@dataclass
class AnswerResult:
    is_correct: bool
    correct_option_id: int
    explanation: str
    already_answered: bool
    session_finished: bool


def start_session(user, topic, count=QUESTIONS_PER_SESSION, difficulty=""):
    """Pick random visible questions and create all attempts, empty, up front.

    difficulty ("easy", "medium", "hard") limits the quiz to that kind of question; "" means any.
    """
    if not Topic.objects.visible().filter(pk=topic.pk).exists():
        raise QuizError("This topic is not available.")
    if difficulty and difficulty not in Question.Difficulty.values:
        raise QuizError("Unknown difficulty.")
    pool = Question.objects.visible().filter(topic=topic)
    if difficulty:
        pool = pool.filter(difficulty=difficulty)
    questions = list(pool.order_by("?")[:count])
    if not questions:
        raise QuizError(f"This topic has no {difficulty} questions yet." if difficulty else "This topic has no questions yet.")
    with transaction.atomic():
        session = QuizSession.objects.create(user=user, topic=topic)
        Attempt.objects.bulk_create(
            Attempt(session=session, question=q, position=i) for i, q in enumerate(questions, 1)
        )
    return session


def next_attempt(session):
    """The first unanswered attempt, or None when the quiz is done."""
    return session.attempts.filter(selected_option__isnull=True).select_related("question").first()


def submit_answer(user, attempt_id, option_id, answered_at=None):
    """Record an answer once. Sending the same attempt again changes nothing (rule 4)."""
    attempt = Attempt.objects.select_related("session", "question").filter(pk=attempt_id).first()
    if attempt is None or attempt.session.user_id != user.pk:
        raise PermissionDenied("This attempt is not yours.")
    if attempt.session.finished_at and attempt.selected_option_id is None:
        raise QuizError("This quiz is already finished.")
    option = Option.objects.filter(pk=option_id, question_id=attempt.question_id).first()
    if option is None:
        raise QuizError("That option does not belong to this question.")

    received_at = timezone.now()
    with transaction.atomic():
        # Only the first submission matches "still unanswered", so a repeat updates 0 rows.
        won = Attempt.objects.filter(pk=attempt.pk, selected_option__isnull=True).update(
            selected_option=option,
            is_correct=option.is_correct,
            answered_at=min(answered_at or received_at, received_at),  # device clocks can be ahead
            received_at=received_at,
        )
        finished = False
        if won and not attempt.session.attempts.filter(selected_option__isnull=True).exists():
            finish_session(attempt.session)
            finished = True

    attempt.refresh_from_db()
    correct = Option.objects.get(question_id=attempt.question_id, is_correct=True)
    return AnswerResult(
        is_correct=attempt.is_correct,
        correct_option_id=correct.pk,
        explanation=attempt.question.explanation,
        already_answered=not won,
        session_finished=finished or bool(attempt.session.finished_at),
    )


def finish_session(session):
    """Set the final score once. Unanswered questions count as wrong."""
    with transaction.atomic():
        score = session.attempts.filter(is_correct=True).count()
        QuizSession.objects.filter(pk=session.pk, finished_at__isnull=True).update(
            finished_at=timezone.now(), score=score
        )
    session.refresh_from_db()
    return session


def shuffled_options(attempt):
    """The question's options in a random order that is fixed for this attempt.

    Seeded by the attempt id, so a reload or the feedback page shows the same order,
    while every attempt gets its own. Authors cannot rely on "correct is always B".
    """
    import random

    options = list(attempt.question.options.order_by("id"))
    random.Random(attempt.pk.int).shuffle(options)
    return options
