"""Thin views: read the request, call services.py, render. No quiz rules here."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.courses.models import Topic

from .models import Attempt, QuizSession
from .services import QuizError, next_attempt, shuffled_options, start_session, submit_answer


def _session(request, session_id):
    return get_object_or_404(QuizSession.objects.select_related("topic__course"), pk=session_id, user=request.user)


def _attempt(request, attempt_id):
    return get_object_or_404(
        Attempt.objects.select_related("session__topic__course", "question", "selected_option"),
        pk=attempt_id, session__user=request.user,
    )


def _review(attempt):
    """Options marked for review. Only used for answered attempts (rule 3)."""
    return [
        {"text": o.text, "letter": chr(65 + i), "chosen": o.pk == attempt.selected_option_id, "correct": o.is_correct}
        for i, o in enumerate(shuffled_options(attempt))
    ]


def _steps(session, current=None):
    """One state per question for the progress segments: right, wrong, current or todo."""
    steps = []
    for a in session.attempts.all():
        if a.position == current:
            steps.append("current")
        elif a.selected_option_id is None:
            steps.append("todo")
        else:
            steps.append("right" if a.is_correct else "wrong")
    return steps


@login_required
@require_POST
def start(request, topic_id):
    topic = get_object_or_404(Topic, pk=topic_id)
    try:
        session = start_session(request.user, topic, difficulty=request.POST.get("difficulty", ""))
    except QuizError as e:
        messages.error(request, str(e))
        return redirect("home")
    return redirect("quizzes:question", session.pk)


@login_required
def question(request, session_id):
    session = _session(request, session_id)
    attempt = next_attempt(session)
    if attempt is None:
        return redirect("quizzes:result", session.pk)
    # Only option ids and text go to the browser, never which one is correct (rule 3).
    options = [{"id": o.pk, "text": o.text, "letter": chr(65 + i)} for i, o in enumerate(shuffled_options(attempt))]
    steps = _steps(session, current=attempt.position)
    return render(request, "quizzes/question.html", {
        "session": session, "attempt": attempt, "options": options, "total": len(steps), "steps": steps,
    })


@login_required
@require_POST
def answer(request, attempt_id):
    attempt = _attempt(request, attempt_id)
    option_id = request.POST.get("option", "")
    try:
        if not option_id.isdigit():
            raise QuizError("Choose an answer first.")
        submit_answer(request.user, attempt.pk, int(option_id))
    except QuizError as e:
        messages.error(request, str(e))
        return redirect("quizzes:question", attempt.session_id)
    return redirect("quizzes:feedback", attempt.pk)


@login_required
def feedback(request, attempt_id):
    attempt = _attempt(request, attempt_id)
    if attempt.selected_option_id is None:
        return redirect("quizzes:question", attempt.session_id)
    session = attempt.session
    return render(request, "quizzes/feedback.html", {
        "attempt": attempt, "session": session, "options": _review(attempt),
        "steps": _steps(session), "total": session.attempts.count(), "is_last": next_attempt(session) is None,
    })


@login_required
def result(request, session_id):
    session = _session(request, session_id)
    if session.finished_at is None:
        return redirect("quizzes:question", session.pk)
    attempts = list(
        session.attempts.select_related("question", "selected_option").prefetch_related("question__options")
    )
    for a in attempts:
        a.correct_text = next((o.text for o in a.question.options.all() if o.is_correct), "")
    total = len(attempts)
    return render(request, "quizzes/result.html", {
        "session": session, "attempts": attempts, "total": total,
        "pct": round(100 * session.score / total) if total else 0,
    })
