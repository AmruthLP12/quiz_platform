from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.courses.models import Course, Topic
from apps.questions.models import Option, Question
from apps.quizzes.models import Attempt, QuizSession
from apps.quizzes.services import QuizError, next_attempt, start_session, submit_answer


def make_questions(topic, n, published=True):
    for i in range(n):
        q = Question.objects.create(topic=topic, text=f"Q{i}", explanation=f"E{i}", is_published=published)
        Option.objects.create(question=q, text="right", is_correct=True, order=0)
        Option.objects.create(question=q, text="wrong", order=1)


class QuizServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", "u@example.com", "pw")
        self.course = Course.objects.create(title="P", slug="p", is_published=True)
        self.topic = Topic.objects.create(course=self.course, title="T", slug="t", is_published=True)

    def answer(self, attempt, correct=True, **kw):
        option = attempt.question.options.get(is_correct=correct)
        return submit_answer(self.user, attempt.pk, option.pk, **kw)

    def test_start_creates_distinct_empty_attempts(self):
        make_questions(self.topic, 12)
        s = start_session(self.user, self.topic)
        self.assertEqual(s.attempts.count(), 10)
        self.assertEqual(s.attempts.values("question").distinct().count(), 10)
        self.assertFalse(s.attempts.exclude(selected_option=None).exists())

    def test_fewer_questions_than_ten(self):
        make_questions(self.topic, 3)
        self.assertEqual(start_session(self.user, self.topic).attempts.count(), 3)

    def test_hidden_questions_never_used(self):
        make_questions(self.topic, 2, published=False)
        with self.assertRaises(QuizError):
            start_session(self.user, self.topic)

    def test_hidden_topic_cannot_start(self):
        make_questions(self.topic, 2)
        Topic.objects.update(is_on_hold=True)
        with self.assertRaises(QuizError):
            start_session(self.user, self.topic)

    def test_answer_reports_result_and_explanation(self):
        make_questions(self.topic, 2)
        a = next_attempt(start_session(self.user, self.topic))
        r = self.answer(a, correct=False)
        self.assertFalse(r.is_correct)
        self.assertEqual(r.correct_option_id, a.question.options.get(is_correct=True).pk)
        self.assertTrue(r.explanation.startswith("E"))

    def test_repeated_submission_counts_once(self):
        make_questions(self.topic, 2)
        s = start_session(self.user, self.topic)
        a = next_attempt(s)
        self.answer(a, correct=True)
        second = self.answer(a, correct=False)  # tries to change the answer
        self.assertTrue(second.already_answered)
        a.refresh_from_db()
        self.assertTrue(a.is_correct)
        self.assertEqual(s.attempts.exclude(selected_option=None).count(), 1)

    def test_score_set_when_last_answered(self):
        make_questions(self.topic, 3)
        s = start_session(self.user, self.topic)
        self.answer(next_attempt(s), correct=True)
        self.answer(next_attempt(s), correct=False)
        self.assertIsNone(s.__class__.objects.get(pk=s.pk).score)
        r = self.answer(next_attempt(s), correct=True)
        s.refresh_from_db()
        self.assertTrue(r.session_finished)
        self.assertEqual((s.score, s.finished_at is not None), (2, True))
        self.assertIsNone(next_attempt(s))

    def test_option_from_another_question_rejected(self):
        make_questions(self.topic, 2)
        a = next_attempt(start_session(self.user, self.topic))
        other = Option.objects.exclude(question=a.question).first()
        with self.assertRaises(QuizError):
            submit_answer(self.user, a.pk, other.pk)

    def test_other_users_attempt_rejected(self):
        make_questions(self.topic, 1)
        a = next_attempt(start_session(self.user, self.topic))
        stranger = User.objects.create_user("x", "x@example.com", "pw")
        with self.assertRaises(PermissionDenied):
            submit_answer(stranger, a.pk, a.question.options.first().pk)

    def test_times_stored_and_future_device_time_clamped(self):
        make_questions(self.topic, 1)
        a = next_attempt(start_session(self.user, self.topic))
        self.answer(a, answered_at=timezone.now() + timedelta(days=1))
        a.refresh_from_db()
        self.assertLessEqual(a.answered_at, a.received_at)

    def test_editing_question_does_not_change_old_result(self):
        make_questions(self.topic, 1)
        a = next_attempt(start_session(self.user, self.topic))
        self.answer(a, correct=True)
        Option.objects.filter(question=a.question).update(is_correct=False)  # author changes mind
        a.refresh_from_db()
        self.assertTrue(a.is_correct)


class WithCodeFilterTests(TestCase):
    def test_backticks_become_code_and_html_is_escaped(self):
        from apps.quizzes.templatetags.quiz_extras import with_code

        self.assertEqual(with_code("Run `len(x)` now"), "Run <code>len(x)</code> now")
        self.assertEqual(with_code("`<b>`"), "<code>&lt;b&gt;</code>")
        self.assertEqual(with_code("<script>"), "&lt;script&gt;")


class QuizAdminTests(TestCase):
    def test_sessions_and_attempts_visible_but_read_only(self):
        user = User.objects.create_superuser("root", "root@example.com", "pw")
        course = Course.objects.create(title="P", slug="p", is_published=True)
        topic = Topic.objects.create(course=course, title="T", slug="t", is_published=True)
        make_questions(topic, 2)
        session = start_session(user, topic)
        self.client.force_login(user)
        for url in ("/admin/quizzes/quizsession/", "/admin/quizzes/attempt/", f"/admin/quizzes/quizsession/{session.pk}/change/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertEqual(self.client.get("/admin/quizzes/quizsession/add/").status_code, 403)  # results are not edited by hand


class DifficultyAndExtrasTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", "u@example.com", "pw")
        course = Course.objects.create(title="P", slug="p", is_published=True)
        self.topic = Topic.objects.create(course=course, title="T", slug="t", is_published=True)
        for i, level in enumerate(["easy", "easy", "hard"]):
            q = Question.objects.create(
                topic=self.topic, text=f"Q{i}", difficulty=level, is_published=True,
                explanation="WHY-TEXT", use_case="USE-CASE-TEXT", code_example="print('CODE-TEXT')",
                interview_question="INTERVIEW-Q-TEXT", interview_answer="INTERVIEW-A-TEXT",
            )
            Option.objects.create(question=q, text="right", is_correct=True, order=0)
            Option.objects.create(question=q, text="wrong", order=1)

    def test_start_with_difficulty_only_picks_that_difficulty(self):
        s = start_session(self.user, self.topic, difficulty="easy")
        self.assertEqual(s.attempts.count(), 2)
        self.assertEqual({a.question.difficulty for a in s.attempts.select_related("question")}, {"easy"})

    def test_no_questions_of_that_difficulty(self):
        with self.assertRaisesMessage(QuizError, "no medium questions"):
            start_session(self.user, self.topic, difficulty="medium")

    def test_unknown_difficulty_rejected(self):
        with self.assertRaises(QuizError):
            start_session(self.user, self.topic, difficulty="extreme")

    def test_extras_appear_only_after_answering(self):
        from django.urls import reverse

        self.client.force_login(self.user)
        session = start_session(self.user, self.topic)
        attempt = next_attempt(session)
        before = self.client.get(reverse("quizzes:question", args=[session.pk])).content.decode()
        for secret in ("WHY-TEXT", "USE-CASE-TEXT", "CODE-TEXT", "INTERVIEW-Q-TEXT", "INTERVIEW-A-TEXT"):
            self.assertNotIn(secret, before)  # rule 3: nothing leaks before the answer
        self.client.post(reverse("quizzes:answer", args=[attempt.pk]), {"option": attempt.question.options.first().pk})
        after = self.client.get(reverse("quizzes:feedback", args=[attempt.pk]))
        for shown in ("WHY-TEXT", "USE-CASE-TEXT", "CODE-TEXT", "INTERVIEW-Q-TEXT", "INTERVIEW-A-TEXT", "Show a model answer"):
            self.assertContains(after, shown)

    def test_start_view_passes_difficulty(self):
        from django.urls import reverse

        self.client.force_login(self.user)
        self.client.post(reverse("quizzes:start", args=[self.topic.pk]), {"difficulty": "hard"})
        self.assertEqual(QuizSession.objects.get().attempts.count(), 1)


class ShuffleTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", "u@example.com", "pw")
        course = Course.objects.create(title="P", slug="p", is_published=True)
        topic = Topic.objects.create(course=course, title="T", slug="t", is_published=True)
        for i in range(12):
            q = Question.objects.create(topic=topic, text=f"Q{i}", is_published=True)
            for n in range(4):
                Option.objects.create(question=q, text=f"o{n}", is_correct=(n == 0), order=n)
        self.session = start_session(self.user, topic, count=12)

    def test_order_is_stable_for_one_attempt(self):
        from apps.quizzes.services import shuffled_options

        a = self.session.attempts.first()
        self.assertEqual([o.pk for o in shuffled_options(a)], [o.pk for o in shuffled_options(a)])

    def test_correct_answer_is_not_always_first(self):
        from apps.quizzes.services import shuffled_options

        firsts = {shuffled_options(a)[0].is_correct for a in self.session.attempts.all()}
        self.assertEqual(firsts, {True, False})  # over 12 questions it lands in different places

    def test_question_and_feedback_pages_agree_on_order(self):
        import re

        from django.urls import reverse

        self.client.force_login(self.user)
        a = next_attempt(self.session)
        page = self.client.get(reverse("quizzes:question", args=[self.session.pk])).content.decode()
        before = re.findall(r">(o\d)<", page)
        self.client.post(reverse("quizzes:answer", args=[a.pk]), {"option": a.question.options.first().pk})
        page = self.client.get(reverse("quizzes:feedback", args=[a.pk])).content.decode()
        self.assertEqual(before, re.findall(r">\s*(o\d)\s*<", page))


class ResultExtrasTests(DifficultyAndExtrasTests):
    def test_result_page_has_extras_for_every_answer(self):
        from django.urls import reverse

        self.client.force_login(self.user)
        session = start_session(self.user, self.topic)
        for a in session.attempts.all():
            submit_answer(self.user, a.pk, a.question.options.first().pk)
        r = self.client.get(reverse("quizzes:result", args=[session.pk]))
        for text in ("More on this question", "USE-CASE-TEXT", "CODE-TEXT", "INTERVIEW-Q-TEXT", "INTERVIEW-A-TEXT"):
            self.assertContains(r, text)
