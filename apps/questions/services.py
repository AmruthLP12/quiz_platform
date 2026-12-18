from django.db import transaction

from apps.courses.models import Course, Topic

from .models import Option, Question

# The text fields an author can improve without touching answers or old results (rule 7).
NOTE_FIELDS = ("explanation", "use_case", "code_example", "interview_question", "interview_answer", "difficulty")


class ImportValidationError(Exception):
    def __init__(self, errors):
        self.errors = errors
        super().__init__("\n".join(errors))


def validate_import_data(data):
    errors = []
    course = data.get("course") or {}
    if not (course.get("slug") and course.get("title")):
        errors.append("course needs 'slug' and 'title'")
    if course.get("color", Course.Color.BLUE) not in Course.Color.values:
        errors.append(f"course color must be one of: {', '.join(Course.Color.values)}")
    if course.get("level", Course.Level.BEGINNER) not in Course.Level.values:
        errors.append(f"course level must be one of: {', '.join(Course.Level.values)}")
    for t, topic in enumerate(data.get("topics") or [], 1):
        if not (topic.get("slug") and topic.get("title")):
            errors.append(f"topic {t}: needs 'slug' and 'title'")
        for q, question in enumerate(topic.get("questions") or [], 1):
            where = f"topic {t}, question {q}"
            if not (question.get("text") or "").strip():
                errors.append(f"{where}: empty text")
            if question.get("difficulty", Question.Difficulty.MEDIUM) not in Question.Difficulty.values:
                errors.append(f"{where}: difficulty must be one of: {', '.join(Question.Difficulty.values)}")
            options = question.get("options") or []
            if len(options) < 2:
                errors.append(f"{where}: needs at least 2 options")
            if not all((o.get("text") or "").strip() for o in options):
                errors.append(f"{where}: an option has empty text")
            if sum(bool(o.get("correct")) for o in options) != 1:
                errors.append(f"{where}: needs exactly 1 correct option")
    if not data.get("topics"):
        errors.append("no topics found")
    return errors


def import_questions(data, publish=False, update_notes=False):
    """Import courses, topics and questions from parsed JSON. All or nothing.

    A question that already exists (same topic and text) is skipped, never overwritten (rule 7).
    With update_notes=True its explanation, use case, code, interview and difficulty fields are
    refreshed from the file instead; its options and old results are never touched.
    New items are unpublished unless publish=True; existing items are left as they are.
    """
    errors = validate_import_data(data)
    if errors:
        raise ImportValidationError(errors)

    added = skipped = updated = 0
    with transaction.atomic():
        c = data["course"]
        course, _ = Course.objects.get_or_create(
            slug=c["slug"],
            defaults={
                "title": c["title"], "description": c.get("description", ""),
                "color": c.get("color", Course.Color.BLUE), "level": c.get("level", Course.Level.BEGINNER),
                "is_published": publish,
            },
        )
        for order, t in enumerate(data["topics"]):
            topic, _ = Topic.objects.get_or_create(
                course=course,
                slug=t["slug"],
                defaults={"title": t["title"], "description": t.get("description", ""), "order": order, "is_published": publish},
            )
            for q in t.get("questions", []):
                existing = Question.objects.filter(topic=topic, text=q["text"]).first()
                if existing:
                    if update_notes:
                        for field in NOTE_FIELDS:
                            if field in q:
                                setattr(existing, field, q[field])
                        existing.save()
                        updated += 1
                    else:
                        skipped += 1
                    continue
                question = Question.objects.create(
                    topic=topic, text=q["text"], is_published=publish,
                    **{f: q[f] for f in NOTE_FIELDS if f in q},
                )
                Option.objects.bulk_create(
                    Option(question=question, text=o["text"], is_correct=bool(o.get("correct")), order=i)
                    for i, o in enumerate(q["options"])
                )
                added += 1
    return {"added": added, "skipped": skipped, "updated": updated}
