from django.urls import path

from . import views

app_name = "quizzes"
urlpatterns = [
    path("start/<int:topic_id>/", views.start, name="start"),
    path("answer/<uuid:attempt_id>/", views.answer, name="answer"),
    path("feedback/<uuid:attempt_id>/", views.feedback, name="feedback"),
    path("<uuid:session_id>/", views.question, name="question"),
    path("<uuid:session_id>/result/", views.result, name="result"),
]
