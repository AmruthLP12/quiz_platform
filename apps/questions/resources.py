"""Spreadsheet import (CSV, Excel, JSON) for the admin, using django-import-export.

One row = one question. Columns: course, topic, text, difficulty (easy, medium or hard),
explanation, use_case, code_example, interview_question, interview_answer,
option_1 ... option_6, correct (the number 1-6, or a letter A-F).
"""
from django.core.exceptions import ValidationError
from django.utils.text import slugify
from import_export import resources
from import_export.fields import Field

from apps.courses.models import Course, Topic

from .models import Option, Question
from .services import validate_import_data

OPTION_COLUMNS = [f"option_{i}" for i in range(1, 7)]
MODEL_COLUMNS = ["text", "difficulty", "explanation", "use_case", "code_example", "interview_question", "interview_answer"]
COLUMNS = ["course", "topic", *MODEL_COLUMNS, *OPTION_COLUMNS, "correct"]


def _cell(value):
    # Excel gives numbers and None, CSV gives strings.
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _correct_index(value):
    value = _cell(value)
    if len(value) == 1 and value.upper() in "ABCDEF":
        return ord(value.upper()) - 64
    return int(value) if value.isdigit() else None


def row_to_question(row):
    """Flat row -> the same nested shape the JSON import uses."""
    correct = _correct_index(row.get("correct"))
    options = []
    for i, column in enumerate(OPTION_COLUMNS, 1):
        text = _cell(row.get(column))
        if text:
            options.append({"text": text, "correct": i == correct})
    question = {name: _cell(row.get(name)) for name in MODEL_COLUMNS}
    question["difficulty"] = question["difficulty"].lower() or "medium"
    question["options"] = options
    return question


class QuestionResource(resources.ModelResource):
    # Columns that are not model fields. They only exist to be listed on the import page.
    locals().update({name: Field(column_name=name) for name in COLUMNS if name not in MODEL_COLUMNS})

    class Meta:
        model = Question
        fields = COLUMNS
        import_id_fields = ()

    def before_import_row(self, row, **kwargs):
        question = row_to_question(row)
        course, topic = _cell(row.get("course")), _cell(row.get("topic"))
        errors = validate_import_data({
            "course": {"slug": slugify(course), "title": course},
            "topics": [{"slug": slugify(topic), "title": topic, "questions": [question]}],
        })
        if errors:
            raise ValidationError([e.split(": ", 1)[-1] for e in errors])
        # New courses and topics start unpublished; existing ones are left alone.
        course_obj, _ = Course.objects.get_or_create(slug=slugify(course), defaults={"title": course})
        self._topic, _ = Topic.objects.get_or_create(
            course=course_obj, slug=slugify(topic), defaults={"title": topic}
        )
        self._options = question["options"]
        for name in MODEL_COLUMNS:  # cleaned values (trimmed, difficulty lower-cased) are what gets saved
            row[name] = question[name]

    def get_instance(self, instance_loader, row):
        return Question.objects.filter(topic=self._topic, text=row["text"]).first()

    def init_instance(self, row=None):
        return Question(topic=self._topic)

    def skip_row(self, instance, original, row, import_validation_errors=None):
        return instance.pk is not None  # already exists: never overwrite (rule 7)

    def after_save_instance(self, instance, row, **kwargs):
        if instance.pk:  # no pk on a dry run without transactions
            Option.objects.bulk_create(
                Option(question=instance, text=o["text"], is_correct=o["correct"], order=i)
                for i, o in enumerate(self._options)
            )
