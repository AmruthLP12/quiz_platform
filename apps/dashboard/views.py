from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from apps.courses.models import Course
from apps.questions.models import Question

from .services import STATUSES, catalog, progress_summary


def home(request):
    q = request.GET.get("q", "").strip()[:100]
    course = request.GET.get("course", "")
    status = request.GET.get("status", "")
    if status not in STATUSES or not request.user.is_authenticated:
        status = ""
    level = request.GET.get("level", "")
    difficulty = request.GET.get("difficulty", "")
    level = level if level in Course.Level.values else ""
    difficulty = difficulty if difficulty in Question.Difficulty.values else ""
    data = catalog(request.user, q=q, course_slug=course, status=status, level=level, difficulty=difficulty)
    return render(request, "dashboard/home.html", {
        **data, "q": q, "course": course, "status": status, "level": level, "difficulty": difficulty,
        "statuses": STATUSES, "levels": Course.Level.choices, "difficulties": Question.Difficulty.choices,
    })


@login_required
def progress(request):
    return render(request, "dashboard/progress.html", progress_summary(request.user))
