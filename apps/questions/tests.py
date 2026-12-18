from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.courses.models import Course, Topic
from apps.questions.models import Option, Question


class VisibilityTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(title="Python", slug="python", is_published=True)
        self.topic = Topic.objects.create(course=self.course, title="Lists", slug="lists", is_published=True)
        self.q = Question.objects.create(topic=self.topic, text="?", is_published=True)

    def test_published_question_is_visible(self):
        self.assertEqual(list(Question.objects.visible()), [self.q])

    def test_unpublished_hidden(self):
        Question.objects.update(is_published=False)
        self.assertFalse(Question.objects.visible().exists())

    def test_on_hold_hidden(self):
        Question.objects.update(is_on_hold=True)
        self.assertFalse(Question.objects.visible().exists())

    def test_not_started_or_ended_hidden(self):
        now = timezone.now()
        Question.objects.update(start_at=now + timedelta(days=1))
        self.assertFalse(Question.objects.visible().exists())
        Question.objects.update(start_at=None, end_at=now - timedelta(days=1))
        self.assertFalse(Question.objects.visible().exists())

    def test_hidden_course_hides_topic_and_question(self):
        Course.objects.update(is_on_hold=True)
        self.assertFalse(Topic.objects.visible().exists())
        self.assertFalse(Question.objects.visible().exists())


class OptionTests(TestCase):
    def test_only_one_correct_option_per_question(self):
        c = Course.objects.create(title="P", slug="p")
        t = Topic.objects.create(course=c, title="L", slug="l")
        q = Question.objects.create(topic=t, text="?")
        Option.objects.create(question=q, text="a", is_correct=True)
        Option.objects.create(question=q, text="b")  # several wrong ones are fine
        with self.assertRaises(IntegrityError), transaction.atomic():
            Option.objects.create(question=q, text="c", is_correct=True)


class AdminOptionRulesTests(TestCase):
    def setUp(self):
        from apps.accounts.models import User

        self.client.force_login(User.objects.create_superuser("root", "root@example.com", "pw"))
        c = Course.objects.create(title="P", slug="p")
        self.topic = Topic.objects.create(course=c, title="L", slug="l")

    def post(self, correct_flags):
        data = {"topic": self.topic.pk, "text": "What?", "difficulty": "medium", "explanation": "", "is_published": "on",
                "options-TOTAL_FORMS": len(correct_flags), "options-INITIAL_FORMS": 0,
                "options-MIN_NUM_FORMS": 0, "options-MAX_NUM_FORMS": 1000}
        for i, correct in enumerate(correct_flags):
            data[f"options-{i}-text"] = f"opt{i}"
            data[f"options-{i}-order"] = i
            if correct:
                data[f"options-{i}-is_correct"] = "on"
        return self.client.post("/admin/questions/question/add/", data)

    def test_valid_question_saved(self):
        self.assertEqual(self.post([True, False, False]).status_code, 302)
        self.assertEqual(Option.objects.count(), 3)

    def test_no_correct_option_rejected(self):
        self.assertEqual(self.post([False, False]).status_code, 200)
        self.assertEqual(Question.objects.count(), 0)

    def test_two_correct_options_rejected(self):
        self.assertEqual(self.post([True, True]).status_code, 200)
        self.assertEqual(Question.objects.count(), 0)

    def test_single_option_rejected(self):
        self.assertEqual(self.post([True]).status_code, 200)
        self.assertEqual(Question.objects.count(), 0)


class ImportTests(TestCase):
    def data(self, options=None):
        options = options or [{"text": "a", "correct": True}, {"text": "b"}]
        return {"course": {"slug": "py", "title": "Python"},
                "topics": [{"slug": "t", "title": "T", "questions": [{"text": "Q1?", "options": options}]}]}

    def test_import_and_rerun_does_not_duplicate(self):
        from apps.questions.services import import_questions

        self.assertEqual(import_questions(self.data()), {"added": 1, "skipped": 0, "updated": 0})
        self.assertEqual(import_questions(self.data()), {"added": 0, "skipped": 1, "updated": 0})
        self.assertEqual(Question.objects.count(), 1)
        self.assertFalse(Question.objects.get().is_published)  # unpublished by default

    def test_bad_data_imports_nothing(self):
        from apps.questions.services import ImportValidationError, import_questions

        bad = self.data([{"text": "a"}, {"text": "b"}])  # no correct option
        with self.assertRaises(ImportValidationError):
            import_questions(bad)
        self.assertEqual(Course.objects.count(), 0)


class SpreadsheetImportTests(TestCase):
    HEAD = "course,topic,text,explanation,option_1,option_2,option_3,option_4,option_5,option_6,correct\n"

    def run_import(self, dataset):
        from apps.questions.resources import QuestionResource

        return QuestionResource().import_data(dataset, raise_errors=False)

    def csv(self, *rows):
        from import_export.formats import base_formats

        return base_formats.CSV().create_dataset(self.HEAD + "\n".join(rows) + "\n")

    def test_csv_import_creates_hidden_content(self):
        result = self.run_import(self.csv("Python,Lists,What is 1+1?,Basic maths,1,2,3,,,,B"))
        self.assertFalse(result.has_errors() or result.has_validation_errors())
        q = Question.objects.get()
        self.assertEqual(q.options.get(is_correct=True).text, "2")
        self.assertEqual(q.options.count(), 3)
        self.assertFalse(q.is_published)
        self.assertFalse(q.topic.is_published or q.topic.course.is_published)

    def test_excel_import(self):
        import tablib
        from import_export.formats import base_formats

        ds = tablib.Dataset(headers=self.HEAD.strip().split(","))
        ds.append(["Python", "Lists", "Pick one", "", "a", "b", None, None, None, None, 1])  # number, not text
        raw = base_formats.XLSX().export_data(ds)
        result = self.run_import(base_formats.XLSX().create_dataset(raw))
        self.assertFalse(result.has_errors() or result.has_validation_errors())
        self.assertEqual(Question.objects.get().options.get(is_correct=True).text, "a")

    def test_bad_row_reported_and_not_saved(self):
        result = self.run_import(self.csv("Python,Lists,No right answer,,x,y,,,,,"))
        self.assertTrue(result.has_validation_errors())
        self.assertEqual(Question.objects.count(), 0)

    def test_existing_question_is_skipped_not_changed(self):
        row = "Python,Lists,Same?,,a,b,,,,,A"
        self.run_import(self.csv(row))
        self.run_import(self.csv("Python,Lists,Same?,new explanation,a,b,,,,,B"))
        q = Question.objects.get()
        self.assertEqual((q.explanation, q.options.get(is_correct=True).text), ("", "a"))

    def test_json_rows_work_too(self):
        from import_export.formats import base_formats

        data = ('[{"course":"P","topic":"T","text":"Q?","explanation":"","option_1":"x","option_2":"y",'
                '"option_3":"","option_4":"","option_5":"","option_6":"","correct":"A"}]')
        result = self.run_import(base_formats.JSON().create_dataset(data))
        self.assertFalse(result.has_errors() or result.has_validation_errors())
        self.assertEqual(Question.objects.count(), 1)


class ImportPermissionTests(TestCase):
    URL = "/admin/questions/question/import/"

    def manager(self, perms):
        from django.contrib.auth.models import Permission

        from apps.accounts.models import User

        u = User.objects.create_user("m", "m@example.com", "pw", is_staff=True)
        u.user_permissions.set(Permission.objects.filter(codename__in=perms))
        return u

    def test_manager_without_permission_cannot_import(self):
        self.client.force_login(self.manager(["view_question"]))
        self.assertEqual(self.client.get(self.URL).status_code, 403)

    def test_manager_with_permission_can_import(self):
        self.client.force_login(self.manager(["view_question", "import_question"]))
        self.assertEqual(self.client.get(self.URL).status_code, 200)
        self.assertContains(self.client.get("/admin/questions/question/"), "Import")


class AdminUploadFlowTests(TestCase):
    def test_upload_preview_confirm(self):
        import re

        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.accounts.models import User

        self.client.force_login(User.objects.create_superuser("root", "r@example.com", "pw"))
        csv = SpreadsheetImportTests.HEAD + "Python,Lists,Pick?,Because,a,b,,,,,2\n"
        r = self.client.post("/admin/questions/question/import/", {
            "import_file": SimpleUploadedFile("q.csv", csv.encode()), "format": "0", "resource": "0"})
        self.assertContains(r, "Pick?")  # preview page
        self.assertEqual(Question.objects.count(), 0)  # nothing saved yet
        hidden = dict(re.findall(r'name="(\w+)" value="([^"]*)"', r.content.decode()))
        hidden.pop("csrfmiddlewaretoken", None)
        r = self.client.post("/admin/questions/question/process_import/", hidden)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Question.objects.get().options.get(is_correct=True).text, "b")


class CourseColorImportTests(TestCase):
    def test_json_import_sets_color_and_rejects_unknown(self):
        from apps.questions.services import ImportValidationError, import_questions

        data = {"course": {"slug": "c", "title": "C", "color": "teal"},
                "topics": [{"slug": "t", "title": "T", "questions": [
                    {"text": "Q?", "options": [{"text": "a", "correct": True}, {"text": "b"}]}]}]}
        import_questions(data)
        self.assertEqual(Course.objects.get().color, "teal")
        data["course"] = {"slug": "c2", "title": "C2", "color": "pink"}
        with self.assertRaises(ImportValidationError):
            import_questions(data)


class NewFieldImportTests(TestCase):
    def data(self, **extra):
        q = {"text": "Q?", "options": [{"text": "a", "correct": True}, {"text": "b"}], **extra}
        return {"course": {"slug": "c", "title": "C", "level": "advanced"}, "topics": [{"slug": "t", "title": "T", "questions": [q]}]}

    def test_json_import_saves_level_difficulty_and_notes(self):
        from apps.questions.services import import_questions

        import_questions(self.data(difficulty="hard", use_case="U", code_example="x = 1", interview_question="IQ", interview_answer="IA"))
        q = Question.objects.get()
        self.assertEqual((q.difficulty, q.use_case, q.code_example, q.interview_question, q.interview_answer), ("hard", "U", "x = 1", "IQ", "IA"))
        self.assertEqual(Course.objects.get().level, "advanced")

    def test_bad_difficulty_or_level_rejected(self):
        from apps.questions.services import ImportValidationError, import_questions

        with self.assertRaises(ImportValidationError):
            import_questions(self.data(difficulty="extreme"))
        bad = self.data()
        bad["course"]["level"] = "expert"
        with self.assertRaises(ImportValidationError):
            import_questions(bad)

    def test_update_notes_refreshes_text_but_never_touches_options(self):
        from apps.questions.services import import_questions

        import_questions(self.data(explanation="old"))
        changed = self.data(explanation="new", difficulty="easy")
        changed["topics"][0]["questions"][0]["options"] = [{"text": "a"}, {"text": "b", "correct": True}]
        self.assertEqual(import_questions(changed)["skipped"], 1)  # default: nothing changes
        self.assertEqual(Question.objects.get().explanation, "old")
        self.assertEqual(import_questions(changed, update_notes=True)["updated"], 1)
        q = Question.objects.get()
        self.assertEqual((q.explanation, q.difficulty), ("new", "easy"))
        self.assertEqual(q.options.get(is_correct=True).text, "a")  # options untouched (rule 7)

    def test_spreadsheet_columns_and_default_difficulty(self):
        from import_export.formats import base_formats

        from apps.questions.resources import QuestionResource

        head = "course,topic,text,difficulty,explanation,use_case,code_example,interview_question,interview_answer,option_1,option_2,option_3,option_4,option_5,option_6,correct\n"
        csv = head + 'P,T,Q1?,HARD,why,use,"x = 1\ny = 2",IQ,IA,a,b,,,,,A\n' + "P,T,Q2?,,why,,,,,a,b,,,,,B\n"
        result = QuestionResource().import_data(base_formats.CSV().create_dataset(csv))
        self.assertFalse(result.has_errors() or result.has_validation_errors())
        q1, q2 = Question.objects.get(text="Q1?"), Question.objects.get(text="Q2?")
        self.assertEqual((q1.difficulty, q1.code_example, q1.interview_answer), ("hard", "x = 1\ny = 2", "IA"))
        self.assertEqual(q2.difficulty, "medium")  # blank means medium

    def test_spreadsheet_bad_difficulty_reported(self):
        from import_export.formats import base_formats

        from apps.questions.resources import QuestionResource

        head = "course,topic,text,difficulty,explanation,use_case,code_example,interview_question,interview_answer,option_1,option_2,option_3,option_4,option_5,option_6,correct\n"
        result = QuestionResource().import_data(base_formats.CSV().create_dataset(head + "P,T,Q?,extreme,,,,,,a,b,,,,,A\n"))
        self.assertTrue(result.has_validation_errors())
        self.assertEqual(Question.objects.count(), 0)


class SampleContentTests(TestCase):
    """The shipped sample_data files must import cleanly and be complete."""

    def test_every_sample_file_imports_and_is_complete(self):
        import json
        from pathlib import Path

        from apps.questions.services import import_questions

        files = sorted(Path(__file__).resolve().parents[2].joinpath("sample_data").glob("*.json"))
        self.assertGreaterEqual(len(files), 6)
        for f in files:
            import_questions(json.loads(f.read_text(encoding="utf-8")))
        for q in Question.objects.all():
            self.assertEqual(q.options.filter(is_correct=True).count(), 1, q.text)
            for field in ("explanation", "use_case", "code_example", "interview_question", "interview_answer"):
                self.assertTrue(getattr(q, field), f"{field} missing on: {q.text}")
            # The right answer must not give itself away by being much longer than the rest.
            right = len(q.options.get(is_correct=True).text)
            longest_wrong = max(len(o.text) for o in q.options.filter(is_correct=False))
            self.assertLessEqual(right, longest_wrong * 1.25, f"correct answer too long on: {q.text}")
