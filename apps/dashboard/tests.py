from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.courses.models import Course, Topic
from apps.dashboard.services import progress_summary
from apps.quizzes.services import start_session, submit_answer
from apps.quizzes.tests import make_questions


class ProgressTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", "u@example.com", "pw")
        self.course = Course.objects.create(title="Py", slug="py", is_published=True)

    def topic(self, slug, n):
        t = Topic.objects.create(course=self.course, title=slug.upper(), slug=slug, is_published=True)
        make_questions(t, n)
        return t

    def play(self, topic, pattern, user=None):
        """Take a quiz, answering each question right or wrong as the pattern says."""
        user = user or self.user
        session = start_session(user, topic, count=len(pattern))
        for attempt, right in zip(session.attempts.select_related("question"), pattern):
            option = attempt.question.options.get(is_correct=right)
            submit_answer(user, attempt.pk, option.pk)
        return session

    def test_empty_user(self):
        s = progress_summary(self.user)
        self.assertEqual((s["quizzes"], s["answered"], s["accuracy"], s["topics"], s["history"]), (0, 0, 0, [], []))
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("progress")), "Finish a quiz and your scores")

    def test_numbers_and_weakest_first(self):
        a, b, c = self.topic("a", 4), self.topic("b", 3), self.topic("c", 2)
        self.play(a, [True, True, True, False])  # 75%
        self.play(b, [False, False, True])  # 33%
        self.play(c, [False, False])  # only 2 answers: too few to judge
        s = progress_summary(self.user)
        self.assertEqual((s["quizzes"], s["answered"], s["accuracy"]), (3, 9, 44))  # 4 right of 9
        self.assertEqual([t["title"] for t in s["topics"]], ["B", "A"])
        self.assertEqual([t["pct"] for t in s["topics"]], [33, 75])
        self.assertEqual([t["weak"] for t in s["topics"]], [True, False])
        self.assertEqual(len(s["history"]), 3)
        self.assertEqual(s["history"][0].total, 2)  # newest first

    def test_other_users_results_not_counted(self):
        t = self.topic("a", 3)
        self.play(t, [True, True, True], user=User.objects.create_user("x", "x@example.com", "pw"))
        self.assertEqual(progress_summary(self.user)["answered"], 0)

    def test_unfinished_quiz_not_in_history_but_answers_count(self):
        t = self.topic("a", 4)
        session = start_session(self.user, t)
        attempt = session.attempts.first()
        submit_answer(self.user, attempt.pk, attempt.question.options.get(is_correct=True).pk)
        s = progress_summary(self.user)
        self.assertEqual((s["quizzes"], s["answered"], s["history"]), (0, 1, []))

    def test_practice_hidden_when_topic_unavailable(self):
        t = self.topic("a", 3)
        self.play(t, [False, False, False])
        Topic.objects.update(is_on_hold=True)
        self.assertFalse(progress_summary(self.user)["topics"][0]["available"])

    def test_page_needs_login_and_renders(self):
        self.assertEqual(self.client.get(reverse("progress")).status_code, 302)
        t = self.topic("a", 3)
        self.play(t, [True, False, False])
        self.client.force_login(self.user)
        r = self.client.get(reverse("progress"))
        self.assertContains(r, "Needs practice")
        self.assertContains(r, "1/3")
        self.assertContains(r, "Practise")


    # ---- charts, streak and contents ----

    def set_day(self, session, days_ago):
        """Move a finished quiz's answers to a day in the past."""
        from datetime import timedelta

        from django.utils import timezone

        when = timezone.now() - timedelta(days=days_ago)
        session.attempts.update(answered_at=when)

    def test_streak_counts_consecutive_days_and_survives_an_empty_today(self):
        for ago in (1, 2, 3, 5):  # a gap at 4 days ago ends the run
            t = self.topic(f"t{ago}", 1)
            self.set_day(self.play(t, [True]), ago)
        s = progress_summary(self.user)
        self.assertEqual(s["streak"], 3)  # yesterday, 2 and 3 days ago; nothing yet today
        self.assertEqual(s["active_days"], 4)

    def test_today_counts_and_no_activity_means_zero(self):
        self.assertEqual(progress_summary(self.user)["streak"], 0)
        self.play(self.topic("a", 1), [True])
        self.assertEqual(progress_summary(self.user)["streak"], 1)

    def test_daily_series_has_fourteen_days_ending_today(self):
        self.play(self.topic("a", 2), [True, False])
        days = progress_summary(self.user)["days"]
        self.assertEqual(len(days), 14)
        self.assertEqual((days[-1]["n"], days[-1]["right"], days[-1]["height"]), (2, 1, 100))
        self.assertEqual(days[0]["height"], 0)

    def test_trend_is_oldest_first_and_positions_fit_the_chart(self):
        a, b = self.topic("a", 2), self.topic("b", 2)
        self.play(a, [True, True])
        self.play(b, [False, False])
        trend = progress_summary(self.user)["trend"]
        self.assertEqual([p["pct"] for p in trend], [100, 0])
        self.assertEqual([(p["x"], p["y"]) for p in trend], [(0, 0), (100, 100)])

    def test_difficulty_bars_in_natural_order_and_skip_unanswered(self):
        from apps.questions.models import Question

        t = self.topic("a", 3)
        for q, d in zip(Question.objects.filter(topic=t).order_by("id"), ["hard", "easy", "easy"]):
            Question.objects.filter(pk=q.pk).update(difficulty=d)
        self.play(t, [True, True, True])
        bars = progress_summary(self.user)["difficulty_bars"]
        self.assertEqual([(b["label"], b["n"]) for b in bars], [("Easy", 2), ("Hard", 1)])

    def test_contents_counts_done_topics_and_picks_next_up(self):
        a, b, c = self.topic("a", 3), self.topic("b", 3), self.topic("c", 3)
        self.play(a, [True, True, True])  # done
        self.play(b, [False, False, False])  # needs practice
        contents = progress_summary(self.user)["contents"]
        group = contents["groups"][0]
        self.assertEqual((group["done"], group["total"]), (1, 3))
        self.assertEqual(contents["next_up"]["topic"], b)  # weak beats new
        self.assertEqual(contents["next_up"]["reason"], "Needs practice")

    def test_next_up_continues_the_started_course_before_a_new_one(self):
        other = Course.objects.create(title="Other", slug="other", is_published=True)
        mine = self.topic("a", 3)
        self.play(mine, [True, True, True])
        later = self.topic("z", 3)
        new_topic = Topic.objects.create(course=other, title="AA", slug="aa", is_published=True)
        make_questions(new_topic, 3)
        nxt = progress_summary(self.user)["contents"]["next_up"]
        self.assertEqual(nxt["topic"], later)
        self.assertEqual(nxt["reason"], "Pick up where you left off")

    def test_brand_new_user_sees_no_courses_and_is_pointed_to_the_home_page(self):
        self.topic("a", 3)
        contents = progress_summary(self.user)["contents"]
        self.assertEqual((contents["groups"], contents["next_up"], contents["all_done"]), ([], None, False))
        self.client.force_login(self.user)
        r = self.client.get(reverse("progress"))
        self.assertContains(r, "Choose a topic")
        self.assertNotContains(r, "Your courses")
        self.assertNotContains(r, "Questions per day")  # charts wait for the first answers

    def test_only_started_courses_are_listed_but_all_their_topics_are(self):
        other = Course.objects.create(title="Other", slug="other", is_published=True)
        untouched = Topic.objects.create(course=other, title="Never opened", slug="no", is_published=True)
        make_questions(untouched, 3)
        a = self.topic("a", 3)
        self.topic("b", 3)  # same course, not started: still listed as the next thing to do
        self.play(a, [True, True, True])
        groups = progress_summary(self.user)["contents"]["groups"]
        self.assertEqual([g["course"].slug for g in groups], ["py"])
        self.assertEqual([t.title for t in groups[0]["topics"]], ["A", "B"])
        self.client.force_login(self.user)
        r = self.client.get(reverse("progress"))
        self.assertContains(r, "Your courses")
        self.assertNotContains(r, "Never opened")

    def test_all_done_message(self):
        self.play(self.topic("a", 3), [True, True, True])
        self.assertTrue(progress_summary(self.user)["contents"]["all_done"])

    def test_hidden_topics_are_not_in_the_contents(self):
        t = self.topic("a", 3)
        Topic.objects.filter(pk=t.pk).update(is_published=False)
        self.assertEqual(progress_summary(self.user)["contents"]["groups"], [])

    def test_page_shows_charts_after_two_quizzes(self):
        a = self.topic("a", 2)
        self.play(a, [True, False])
        self.play(a, [True, True])
        self.client.force_login(self.user)
        r = self.client.get(reverse("progress"))
        for text in ("Questions per day", "Quiz scores", "Right answers by difficulty", "View as table", "Day in a row", "<polyline"):
            self.assertContains(r, text)


    # ---- profile calendar ----

    def test_calendar_shape_and_shades(self):
        from apps.dashboard.services import calendar

        t = self.topic("a", 12)
        self.play(t, [True] * 10)  # 10 answers today -> shade 3 (10 to 19)
        cal = calendar(self.user)
        self.assertEqual(len(cal["calendar"]), 53)
        self.assertTrue(all(len(c["cells"]) == 7 for c in cal["calendar"]))
        last = cal["calendar"][-1]["cells"]
        today_cell = [c for c in last if c and c["n"]][0]
        self.assertEqual((today_cell["n"], today_cell["level"]), (10, 3))
        self.assertEqual((cal["year_total"], cal["year_active_days"]), (10, 1))

    def test_calendar_has_no_future_days(self):
        from django.utils import timezone

        from apps.dashboard.services import calendar

        cells = [c for col in calendar(self.user)["calendar"] for c in col["cells"] if c]
        self.assertEqual(max(c["date"] for c in cells), timezone.localdate())

    def test_shade_thresholds(self):
        from apps.dashboard.services import LEVEL_STARTS

        self.assertEqual([sum(n >= t for t in LEVEL_STARTS) for n in (0, 1, 4, 5, 9, 10, 19, 20, 99)], [0, 1, 1, 2, 2, 3, 3, 4, 4])

    def test_longest_streak_survives_a_later_gap(self):
        from apps.dashboard.services import calendar

        for ago in (1, 2, 3, 4, 8, 9):  # a run of 4, a gap, then a run of 2
            self.set_day(self.play(self.topic(f"t{ago}", 1), [True]), ago)
        cal = calendar(self.user)
        self.assertEqual((cal["current_streak"], cal["longest_streak"]), (4, 4))

    def test_longest_streak_is_zero_without_activity(self):
        from apps.dashboard.services import calendar

        cal = calendar(self.user)
        self.assertEqual((cal["current_streak"], cal["longest_streak"], cal["year_total"]), (0, 0, 0))

    def test_profile_page_draws_the_calendar(self):
        self.play(self.topic("a", 2), [True, False])
        self.client.force_login(self.user)
        r = self.client.get(reverse("profile"))
        for text in ("2 questions in the last year", "View as table", "Darker means more"):
            self.assertContains(r, text)


class CatalogTests(TestCase):
    def setUp(self):
        from apps.dashboard.services import catalog

        self.catalog = catalog
        self.user = User.objects.create_user("u", "u@example.com", "pw")
        self.py = Course.objects.create(title="Python", slug="py", description="A friendly language", color="violet", is_published=True)
        self.js = Course.objects.create(title="JavaScript", slug="js", is_published=True)
        self.lists = self._topic(self.py, "Lists", "Ordered collections")
        self.loops = self._topic(self.py, "Loops", "Repeat things")
        self.dom = self._topic(self.js, "The DOM", "Web pages")

    def _topic(self, course, title, description=""):
        t = Topic.objects.create(course=course, title=title, slug=title.lower().replace(" ", "-"), description=description, is_published=True)
        make_questions(t, 3)
        return t

    def titles(self, **kw):
        return [t.title for g in self.catalog(self.user, **kw)["groups"] for t in g["topics"]]

    def test_search_matches_title_description_and_course(self):
        self.assertEqual(self.titles(q="lists"), ["Lists"])
        self.assertEqual(self.titles(q="repeat"), ["Loops"])  # description
        self.assertEqual(self.titles(q="friendly"), ["Lists", "Loops"])  # course description
        self.assertEqual(self.titles(q="python loops"), ["Loops"])  # every word must match
        self.assertEqual(self.titles(q="nothing like this"), [])

    def test_course_filter(self):
        self.assertEqual(self.titles(course_slug="js"), ["The DOM"])
        self.assertEqual(len(self.catalog(self.user)["courses"]), 2)  # chips always list every course

    def test_status_filter(self):
        ProgressTests.play(self, self.loops, [False, False, False])  # weak
        ProgressTests.play(self, self.dom, [True, True, True])  # practised
        self.assertEqual(self.titles(status="new"), ["Lists"])
        self.assertEqual(self.titles(status="weak"), ["Loops"])
        self.assertEqual(self.titles(status="practised"), ["The DOM"])

    def test_course_totals_do_not_change_while_filtering(self):
        group = self.catalog(self.user, q="lists")["groups"][0]
        self.assertEqual((group["topic_total"], group["question_total"]), (2, 6))

    def test_hidden_topics_never_listed(self):
        Topic.objects.filter(pk=self.dom.pk).update(is_on_hold=True)
        self.assertNotIn("The DOM", self.titles())

    def test_home_page_search_filter_and_anonymous_status(self):
        r = self.client.get("/", {"q": "lists", "status": "weak"})  # status is ignored when signed out
        self.assertContains(r, "Lists")
        self.assertNotContains(r, "The DOM")
        self.assertContains(r, "tone-violet")
        self.assertContains(r, "A friendly language")
        self.assertNotContains(r, 'name="status"')  # personal filters only for signed-in users
        self.client.force_login(self.user)
        self.assertContains(self.client.get("/"), 'name="status"')
        self.assertContains(self.client.get("/", {"q": "zzz"}), "No topics match.")

    def test_bad_status_value_is_ignored(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get("/", {"status": "<script>"}), "The DOM")



class LevelAndDifficultyFilterTests(TestCase):
    def setUp(self):
        from apps.dashboard.services import catalog

        self.catalog = catalog
        self.user = User.objects.create_user("u", "u@example.com", "pw")
        self.begin = Course.objects.create(title="Basics", slug="b", level="beginner", is_published=True)
        self.adv = Course.objects.create(title="Deep", slug="d", level="advanced", is_published=True)
        self.t1 = Topic.objects.create(course=self.begin, title="One", slug="one", is_published=True)
        self.t2 = Topic.objects.create(course=self.adv, title="Two", slug="two", is_published=True)
        from apps.questions.models import Option, Question

        for topic, levels in ((self.t1, ["easy", "hard"]), (self.t2, ["hard", "hard"])):
            for i, level in enumerate(levels):
                q = Question.objects.create(topic=topic, text=f"{topic.slug}{i}", difficulty=level, is_published=True)
                Option.objects.create(question=q, text="a", is_correct=True)
                Option.objects.create(question=q, text="b")

    def shown(self, **kw):
        return {t.title: t.match_count for g in self.catalog(self.user, **kw)["groups"] for t in g["topics"]}

    def test_level_filter(self):
        self.assertEqual(self.shown(level="advanced"), {"Two": 2})
        self.assertEqual(self.shown(level="beginner"), {"One": 2})

    def test_difficulty_filter_counts_and_hides(self):
        self.assertEqual(self.shown(difficulty="hard"), {"One": 1, "Two": 2})
        self.assertEqual(self.shown(difficulty="easy"), {"One": 1})  # Two has no easy questions

    def test_course_totals_ignore_difficulty_filter(self):
        group = self.catalog(self.user, difficulty="easy")["groups"][0]
        self.assertEqual(group["question_total"], 2)

    def test_home_page_shows_level_and_keeps_difficulty_in_start_form(self):
        self.client.force_login(self.user)
        r = self.client.get("/", {"difficulty": "hard", "level": "advanced"})
        self.assertContains(r, "Advanced")
        self.assertContains(r, 'name="difficulty" value="hard"')
        self.assertContains(r, "Showing 1 of 2 topics")
        self.assertContains(r, ">Two</p>")
        self.assertNotContains(r, ">One</p>")  # the beginner course is filtered out of the list
