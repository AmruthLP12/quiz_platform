# Quiz Platform

A learning app with quizzes and explanations. It starts as a personal project, but anyone should be able to sign in with Google and use it. It will be improved over the long term.

**Status:** roadmap steps 1, 4, 5 and 6 work locally on SQLite: models, admin and file import (CSV, Excel, JSON), quiz service and pages, progress page. Not done: Google login credentials, Neon database, first deploy, backups.

## Working with me

- Explain things in simple language.
- Build in small steps and explain each one before moving on.
- Agree on the model fields with me before writing the models.

## Decisions

- **Web first, mobile later.** Start Flutter only after the website has been used for 3 to 4 weeks and the quiz flow and models are stable.
- Django is the single source of truth for answers, scores and progress.
- Online only for now. Offline quizzes may come later.
- Everything must run on free plans.
- First course: Python (assumed, not confirmed).
- First question type: multiple choice with one correct answer (assumed, not confirmed).

## Stack

| Part | Choice |
|---|---|
| Backend and web pages | Django 6 (Python 3.13) with Django Templates, packages managed by uv |
| Styling | Tailwind CSS v4 (npm CLI, no config file) |
| Look | Name is `SITE_NAME` in settings (now "Markbook"). Fonts Bricolage Grotesque (headings) and Atkinson Hyperlegible Next (body), served from `static/fonts`. Cool paper background, pen-blue actions, highlighter yellow used only for marking. |
| Components | Our own shadcn-style components with django-cotton, in `templates/cotton/`. Colours are tokens in `assets/input.css`. No daisyUI. |
| Quiz interactions | HTMX and Alpine.js, added only when a feature needs them |
| Database | PostgreSQL on Neon (free) |
| Login | Google, using django-allauth |
| Hosting | Render free web service, deployed from GitHub |
| Static files | WhiteNoise |
| Backups | Scheduled GitHub Actions job running pg_dump |
| Later | Django REST Framework, then Flutter (Riverpod, Dio) |

## Structure

```
quiz_platform/
├── config/              settings and main URLs
├── apps/
│   ├── accounts/        user model, Google login
│   ├── courses/         Course, Topic
│   ├── questions/       Question, Option, bulk import
│   ├── quizzes/         QuizSession, Attempt, quiz logic
│   └── dashboard/       home page, score history
├── templates/
├── static/
├── .env                 secrets, never committed
├── build.sh             steps Render runs on each deploy
├── requirements.txt
└── manage.py
```

Add `progress` and `gamification` apps later, when they are needed.

## Data model

```
Course -> Topic -> Question -> Option
User -> QuizSession -> Attempt (each Attempt links to a Question)
```

Exact fields are still to be decided.

## Rules for the code

1. Put quiz logic in `services.py`, never in views. The future API will call the same functions, such as `submit_answer()`.
2. Create a custom user model before the first migration.
3. Never send the correct answer to the browser before the user has answered.
4. A repeated submission must not count twice.
5. Give each Attempt a UUID, and store both when it was answered and when the server received it.
6. Give questions an `updated_at` field.
7. Editing a question must not change the result of old attempts.
8. Keep secrets and the database URL in environment variables.
9. Write tests for the quiz rules.
10. Pages must work well on a phone screen.

## Hosting limits to design around

- Render's free service sleeps after 15 minutes without traffic and takes about a minute to wake.
- Files saved on Render's disk are lost on restart, redeploy or sleep. Keep all data in Neon.
- Neon free plan: 1 GB storage and 100 CU-hours per project each month.

Checked December 2026. Free plans change, so check again before relying on these.

## Roadmap

1. Setup: Django, PostgreSQL, custom user model, Tailwind
2. Google login
3. First deploy: homepage and login live on Render in week one
4. Content: courses, topics, questions, Django Admin, bulk import (CSV or JSON)
5. Quiz: start a session, answer, see the explanation, get a result
6. Progress: history, weak topics, dashboard
7. Backups, then daily use
8. XP, streaks, achievements
9. REST API, then the Flutter app

**First goal:** sign in with Google, answer 10 questions on one topic, and see the score with explanations.

## Models agreed

Course also has `level` (beginner, intermediate, advanced). Question also has `difficulty` (easy, medium, hard) plus four texts shown only after answering: `use_case`, `code_example`, `interview_question`, `interview_answer`. Course also has `color` (blue, violet, teal, green, orange, slate), which tints its card, chips and buttons. The home page has search (topic and course titles and descriptions) and filters (course, course level, question difficulty, and, when signed in, new, needs practice, practised). Starting a quiz with a difficulty chosen gives only questions of that difficulty.

All Course, Topic and Question models share `is_published`, `is_on_hold`, `start_at`, `end_at` (hidden courses hide their topics and questions). Attempts are created when a session starts and filled in when answered. See the chat history for the full field list; copy it here when the models are written.

Options are shown in a random order that is fixed per attempt (`shuffled_options` in `quizzes/services.py`), and a test fails if a sample question's correct answer is more than 1.25x longer than the longest wrong one. The progress page has a streak, charts (questions per day, quiz scores, accuracy by difficulty, each with a table view) and a contents list per course with a "Next up" topic. A topic counts as done after 3 answers with at least 70% right.

Sign-up asks for first name (required) and last name (optional); Google fills both. `/profile/` shows the user's name, a GitHub-style calendar of the last year (shades 1-4, 5-9, 10-19, 20+ answers a day), streaks, a name form, and a link to change or set a password (Google-only users have no password until they set one). The header shows an initials circle linking to it. Run tests with `DATABASE_URL=sqlite:///:memory: uv run manage.py test`, because `.env` may hold the Neon URL.

Layout is full width (capped at 110rem on huge screens) with responsive padding and column grids; quiz pages (question, feedback, result) keep a 4xl reading width and sign-in forms stay narrow on purpose. Sign out goes through a confirmation page and then lands on the sign-in page. The progress page lists only courses the user has started (all topics of those courses), and shows a "Choose a topic" button to brand-new users.

## Deploy (prepared, not yet live)

`build.sh` (pip install, npm build, collectstatic, migrate), `render.yaml` (free web service, gunicorn), `requirements.txt` (regenerate with `uv export --no-hashes --no-dev --no-emit-project -o requirements.txt` after adding packages). Production-only safety settings in `config/settings.py` switch on when `DEBUG` is off and tests are not running. Tailwind's source is `assets/input.css` (not in `static/`, or collectstatic fails). Env vars on Render: `SECRET_KEY` (generated), `DEBUG=False`, `DATABASE_URL` (Neon). The superuser and sample content are created from the laptop against the Neon URL, so no password is stored on Render. Mail is still console-only, so password reset does not send email yet.

## Next step

Agree on the exact fields for User, Course, Topic, Question, Option, QuizSession and Attempt. Then start roadmap step 1.
