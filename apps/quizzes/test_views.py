from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.courses.models import Course, Topic
from apps.quizzes.models import Attempt, QuizSession
from apps.quizzes.tests import make_questions


class QuizPagesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", "u@example.com", "pw")
        course = Course.objects.create(title="Python", slug="p", is_published=True)
        self.topic = Topic.objects.create(course=course, title="Basics", slug="b", is_published=True)
        make_questions(self.topic, 3)

    def start(self):
        r = self.client.post(reverse("quizzes:start", args=[self.topic.pk]))
        self.assertEqual(r.status_code, 302)
        return QuizSession.objects.get()

    def answer(self, attempt, correct):
        option = attempt.question.options.get(is_correct=correct)
        return self.client.post(reverse("quizzes:answer", args=[attempt.pk]), {"option": option.pk})

    def test_home_lists_topics_and_hides_empty_ones(self):
        Topic.objects.create(course=self.topic.course, title="Empty", slug="e", is_published=True)
        r = self.client.get("/")
        self.assertContains(r, "Basics")
        self.assertContains(r, "3 questions")
        self.assertNotContains(r, "Empty")

    def test_anonymous_cannot_start_or_play(self):
        r = self.client.post(reverse("quizzes:start", args=[self.topic.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertIn("/accounts/login/", r["Location"])
        self.assertEqual(QuizSession.objects.count(), 0)

    def test_full_quiz_flow(self):
        self.client.force_login(self.user)
        session = self.start()
        for i in range(3):
            page = self.client.get(reverse("quizzes:question", args=[session.pk]))
            self.assertContains(page, f"Question {i + 1} of 3")
            attempt = session.attempts.get(position=i + 1)
            r = self.answer(attempt, correct=i != 1)  # second one wrong
            self.assertRedirects(r, reverse("quizzes:feedback", args=[attempt.pk]))
            self.assertContains(self.client.get(r["Location"]), "E" + attempt.question.text[1:])
        result = self.client.get(reverse("quizzes:question", args=[session.pk]), follow=True)
        self.assertContains(result, "2/3")

    def test_question_page_does_not_leak_answer_or_explanation(self):
        self.client.force_login(self.user)
        session = self.start()
        attempt = session.attempts.get(position=1)
        page = self.client.get(reverse("quizzes:question", args=[session.pk])).content.decode()
        self.assertNotIn(attempt.question.explanation, page)
        self.assertNotIn("Correct", page)
        # the feedback page of an unanswered attempt just sends you back
        r = self.client.get(reverse("quizzes:feedback", args=[attempt.pk]))
        self.assertRedirects(r, reverse("quizzes:question", args=[session.pk]))

    def test_double_post_counts_once(self):
        self.client.force_login(self.user)
        session = self.start()
        attempt = session.attempts.get(position=1)
        self.answer(attempt, correct=True)
        self.answer(attempt, correct=False)
        attempt.refresh_from_db()
        self.assertTrue(attempt.is_correct)

    def test_missing_or_bad_option_shows_message_not_crash(self):
        self.client.force_login(self.user)
        session = self.start()
        attempt = session.attempts.get(position=1)
        for bad in ({}, {"option": "abc"}, {"option": "999999"}):
            r = self.client.post(reverse("quizzes:answer", args=[attempt.pk]), bad)
            self.assertEqual(r.status_code, 302)
        attempt.refresh_from_db()
        self.assertIsNone(attempt.selected_option)

    def test_other_users_session_is_404(self):
        self.client.force_login(self.user)
        session = self.start()
        stranger = User.objects.create_user("x", "x@example.com", "pw")
        self.client.force_login(stranger)
        self.assertEqual(self.client.get(reverse("quizzes:question", args=[session.pk])).status_code, 404)
        attempt = Attempt.objects.first()
        self.assertEqual(self.client.post(reverse("quizzes:answer", args=[attempt.pk]), {"option": 1}).status_code, 404)

    def test_result_page_before_finish_redirects_back(self):
        self.client.force_login(self.user)
        session = self.start()
        r = self.client.get(reverse("quizzes:result", args=[session.pk]))
        self.assertRedirects(r, reverse("quizzes:question", args=[session.pk]))
