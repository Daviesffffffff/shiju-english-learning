from django.contrib.auth import views as auth
from django.http import HttpResponse
from django.urls import path

from desk import grammar_views, views

urlpatterns = [
    path("health/", lambda request: HttpResponse("ok"), name="health"),
    path("login/", auth.LoginView.as_view(template_name="desk/login.html"), name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("", views.today, name="today"),
    path("review/begin/", views.begin, name="begin"),
    path("review/free/", views.start_free, name="free"),
    path("review/free/<int:item_id>/", views.start_free, name="free_item"),
    path("review/<uuid:plan_id>/", views.plan, name="plan"),
    path("listen/<uuid:plan_id>/", views.listen, name="listen"),
    path("imports/", views.imports, name="imports"),
    path("imports/demo/", views.demo, name="demo"),
    path("imports/demo/remove/", views.remove_demo, name="remove_demo"),
    path("imports/<int:job_id>/", views.import_job, name="import_job"),
    path("imports/<int:job_id>/status/", views.import_status, name="import_status"),
    path("imports/<int:job_id>/candidate/<int:candidate_id>/", views.candidate_edit, name="candidate_edit"),
    path("imports/<int:job_id>/fragment/<int:fragment_id>/", views.candidate_edit, name="fragment_add"),
    path("private/<int:doc_id>/download/", views.download, name="download"),
    path("library/", views.library, name="library"),
    path("library/export/", views.export, name="export"),
    path("library/<int:item_id>/", views.item_detail, name="item"),
    path("library/<int:item_id>/edit/", views.item_edit, name="item_edit"),
    path("grammar/", grammar_views.overview, name="grammar"),
    path("grammar/<slug:key>/", grammar_views.lesson, name="grammar_lesson"),
    path("grammar/<slug:key>/complete/", grammar_views.complete, name="grammar_complete"),
    path("preferences/", views.preferences, name="preferences"),
    path("preferences/verify/<str:token>/", views.verify, name="verify"),
    path("preferences/pause/", views.pause_digest, name="pause_digest"),
    path("preferences/retry/<int:delivery_id>/", views.retry_delivery, name="retry_delivery"),
    path("preferences/help/", views.help_view, name="help"),
    path("stats/", views.stats, name="stats"),
    path("mistakes/", views.mistakes, name="mistakes"),
]
