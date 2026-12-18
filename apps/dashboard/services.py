"""Numbers and lists for the home and progress pages. Only reads data; never changes it."""
from datetime import timedelta

from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.courses.models import Topic, visible_q
from apps.questions.models import Question
from apps.quizzes.models import Attempt, QuizSession

MIN_ANSWERED = 3  # a topic needs this many answers before its accuracy means anything
WEAK_BELOW = 70  # accuracy (%) under this is flagged "needs practice"
HISTORY_LIMIT = 10
ACTIVITY_DAYS = 14

STATUSES = {"new": "New to me", "weak": "Needs practice", "practised": "Practised"}


def _pct(part, whole):
    return round(100 * part / whole) if whole else 0


def user_topic_stats(user):
    """{topic_id: {"answered": n, "pct": percent right}} for every topic the user has answered in."""
    rows = (
        Attempt.objects.filter(session__user=user, selected_option__isnull=False)
        .order_by()
        .values("session__topic")
        .annotate(answered=Count("id"), correct=Count("id", filter=Q(is_correct=True)))
    )
    return {r["session__topic"]: {"answered": r["answered"], "pct": _pct(r["correct"], r["answered"])} for r in rows}


def topic_status(stats):
    if not stats:
        return "new"
    if stats["answered"] >= MIN_ANSWERED and stats["pct"] < WEAK_BELOW:
        return "weak"
    return "practised"


def _daily_counts(user):
    """{date: {"n": answered, "right": right}} for every day the user answered something.

    ponytail: one row per active day, all time. Fine for years of daily use.
    """
    rows = (
        Attempt.objects.filter(session__user=user, selected_option__isnull=False)
        .annotate(day=TruncDate("answered_at"))
        .order_by()
        .values("day")
        .annotate(n=Count("id"), right=Count("id", filter=Q(is_correct=True)))
    )
    return {r["day"]: r for r in rows}


def _streaks(by_day, today):
    """(current, longest) run of days in a row.

    The current run counts back from today, or from yesterday if nothing is answered yet today,
    so the day is not "lost" before the user has had a chance to practise.
    """
    cursor = today if today in by_day else today - timedelta(days=1)
    current = 0
    while cursor in by_day:
        current += 1
        cursor -= timedelta(days=1)
    longest = run = 0
    previous = None
    for day in sorted(by_day):
        run = run + 1 if previous and day - previous == timedelta(days=1) else 1
        longest = max(longest, run)
        previous = day
    return current, longest


def activity(user, days=ACTIVITY_DAYS):
    """Questions answered per day for the last `days` days, plus the current streak."""
    by_day = _daily_counts(user)
    today = timezone.localdate()
    streak, _ = _streaks(by_day, today)

    series = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        r = by_day.get(d, {"n": 0, "right": 0})
        series.append({"date": d, "n": r["n"], "right": r["right"]})
    top = max((d["n"] for d in series), default=0)
    for d in series:  # column height in %, with a small floor so a single answer is still visible
        d["height"] = max(round(100 * d["n"] / top), 6) if d["n"] else 0
    return {"days": series, "streak": streak, "active_days": sum(1 for d in series if d["n"]), "best_day": top}


CALENDAR_WEEKS = 53
LEVEL_STARTS = (1, 5, 10, 20)  # answers in a day needed for the calendar shades 1 to 4


def calendar(user, weeks=CALENDAR_WEEKS):
    """A GitHub-style year of practice: columns are weeks (Monday first), cells are days.

    Each day carries a shade 0 to 4. Days after today are None so the grid ends where the year does.
    """
    by_day = _daily_counts(user)
    today = timezone.localdate()
    first_monday = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks - 1)
    year_start = today - timedelta(days=364)

    columns, months = [], {}
    prev_month, last_label = None, -99
    year_total = active = 0
    for w in range(weeks):
        monday = first_monday + timedelta(weeks=w)
        cells = []
        for i in range(7):
            d = monday + timedelta(days=i)
            if d > today:
                cells.append(None)
                continue
            n = by_day[d]["n"] if d in by_day else 0
            cells.append({"date": d, "n": n, "level": sum(n >= t for t in LEVEL_STARTS)})
            if d >= year_start:
                year_total += n
                active += 1 if n else 0
                m = months.setdefault((d.year, d.month), {"label": d, "days": 0, "answered": 0})
                m["days"] += 1 if n else 0
                m["answered"] += n
        label = ""
        if monday.month != prev_month and w - last_label >= 3:  # skip labels that would overlap
            label, last_label = monday.strftime("%b"), w
        prev_month = monday.month
        columns.append({"cells": cells, "label": label})

    current, longest = _streaks(by_day, today)
    return {
        "calendar": columns,
        "calendar_months": [months[k] for k in sorted(months)],
        "year_total": year_total,
        "year_active_days": active,
        "current_streak": current,
        "longest_streak": longest,
    }


def by_difficulty(user):
    """Accuracy per question difficulty, in easy, medium, hard order (skips ones never answered)."""
    rows = {
        r["question__difficulty"]: r
        for r in Attempt.objects.filter(session__user=user, selected_option__isnull=False)
        .order_by()
        .values("question__difficulty")
        .annotate(n=Count("id"), right=Count("id", filter=Q(is_correct=True)))
    }
    return [
        {"label": label, "n": rows[key]["n"], "pct": _pct(rows[key]["right"], rows[key]["n"])}
        for key, label in Question.Difficulty.choices
        if key in rows
    ]


def contents(user):
    """The courses the user has started, each as a syllabus: topics with their status, how many are
    done, and what to do next. Courses never touched are left out (they live on the home page)."""
    groups = catalog(user)["groups"]
    for g in groups:
        g["done"] = sum(1 for t in g["topics"] if t.status == "practised")
        g["total"] = len(g["topics"])
    started_groups = [g for g in groups if any(t.stats for t in g["topics"])]
    if not started_groups:
        return {"groups": [], "next_up": None, "all_done": False}
    pairs = [(g, t) for g in groups for t in g["topics"]]
    started = {g["course"].pk for g in started_groups}
    # weak topics first, then new topics in a course already begun, then any new topic
    picks = (
        [p for p in pairs if p[1].status == "weak"]
        or [p for p in pairs if p[1].status == "new" and p[0]["course"].pk in started]
        or [p for p in pairs if p[1].status == "new"]
    )
    next_up = None
    if picks:
        g, t = picks[0]
        t.is_next = True
        reason = "Needs practice" if t.status == "weak" else ("Pick up where you left off" if g["course"].pk in started else "Start something new")
        next_up = {"topic": t, "course": g["course"], "reason": reason}
    return {"groups": started_groups, "next_up": next_up, "all_done": not picks}


def progress_summary(user):
    answered_attempts = Attempt.objects.filter(session__user=user, selected_option__isnull=False)
    totals = answered_attempts.aggregate(answered=Count("id"), correct=Count("id", filter=Q(is_correct=True)))

    stats = {tid: s for tid, s in user_topic_stats(user).items() if s["answered"] >= MIN_ANSWERED}
    titles = dict(Topic.objects.filter(pk__in=stats).values_list("pk", "title"))
    topics = [{"id": tid, "title": titles[tid], **s} for tid, s in stats.items()]
    topics.sort(key=lambda t: (t["pct"], -t["answered"]))
    available = set(Topic.objects.visible().filter(pk__in=stats).values_list("pk", flat=True))
    for t in topics:
        t["weak"] = t["pct"] < WEAK_BELOW
        t["available"] = t["id"] in available

    finished = QuizSession.objects.filter(user=user, finished_at__isnull=False)
    history = list(
        finished.select_related("topic").annotate(total=Count("attempts")).order_by("-finished_at")[:HISTORY_LIMIT]
    )
    for s in history:
        s.pct = _pct(s.score, s.total)

    trend = [{"pct": s.pct, "date": s.finished_at, "title": s.topic.title, "score": f"{s.score}/{s.total}"} for s in reversed(history)]
    for i, p in enumerate(trend):  # position in % of the chart box: x along, y from the top
        p["x"] = round(100 * i / (len(trend) - 1), 1) if len(trend) > 1 else 50
        p["y"] = 100 - p["pct"]

    return {
        "quizzes": finished.count(),
        "answered": totals["answered"],
        "accuracy": _pct(totals["correct"], totals["answered"]),
        "topics": topics,
        "history": history,
        "trend": trend,
        "weak_below": WEAK_BELOW,
        "threshold_top": 100 - WEAK_BELOW,
        "difficulty_bars": by_difficulty(user),
        "contents": contents(user),
        **activity(user),
    }


def catalog(user, q="", course_slug="", status="", level="", difficulty=""):
    """Courses with their topics for the home page, after search and filters.

    difficulty limits which questions count: a topic shows how many questions of that
    difficulty it has, and is hidden when it has none.

    ponytail: everything is fetched, then filtered in Python. Fine for hundreds of topics;
    move the filters into the query if the catalogue grows into thousands.
    """
    topics = (
        Topic.objects.visible()
        .select_related("course")
        .annotate(
            question_count=Count("questions", filter=visible_q("questions__")),
            difficulty_count=Count(
                "questions", filter=visible_q("questions__") & Q(questions__difficulty=difficulty or "")
            ),
        )
        .filter(question_count__gt=0)
        .order_by("course__title", "order")
    )
    stats = user_topic_stats(user) if user.is_authenticated else {}

    groups = {}  # course id -> card; totals count ALL topics, so they don't change while filtering
    for t in topics:
        g = groups.setdefault(t.course_id, {"course": t.course, "topics": [], "topic_total": 0, "question_total": 0})
        g["topic_total"] += 1
        g["question_total"] += t.question_count
        t.match_count = t.difficulty_count if difficulty else t.question_count
        t.stats = stats.get(t.pk)
        t.status = topic_status(t.stats) if user.is_authenticated else ""
        g["topics"].append(t)
    courses = [g["course"] for g in groups.values()]

    words = q.lower().split()
    shown = []
    for g in groups.values():
        if (course_slug and g["course"].slug != course_slug) or (level and g["course"].level != level):
            continue
        kept = [
            t for t in g["topics"]
            if t.match_count
            and (not status or t.status == status)
            and all(w in f"{t.title} {t.description} {t.course.title} {t.course.description}".lower() for w in words)
        ]
        if kept:
            shown.append({**g, "topics": kept})

    return {
        "groups": shown,
        "courses": courses,
        "shown_count": sum(len(g["topics"]) for g in shown),
        "total_count": len(topics),
        "filtered": bool(q or course_slug or status or level or difficulty),
    }
