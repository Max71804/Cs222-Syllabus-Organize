from django.urls import path

from . import views

app_name = "schedule"

urlpatterns = [
    path("", views.home, name="home"),
    path("schedule/", views.dashboard, name="dashboard"),
    path("courses/add/", views.course_create, name="course_create"),
    path("items/add/", views.item_create, name="item_create"),
    path("items/<int:pk>/edit/", views.item_edit, name="item_edit"),
    path("items/<int:pk>/delete/", views.item_delete, name="item_delete"),
    path("items/<int:pk>/toggle/", views.item_toggle, name="item_toggle"),
    path("syllabi/upload/", views.syllabus_upload, name="syllabus_upload"),
    path("syllabi/<int:pk>/", views.syllabus_detail, name="syllabus_detail"),
    path("syllabi/<int:pk>/review/", views.syllabus_review, name="syllabus_review"),
    path("syllabi/<int:pk>/delete/", views.syllabus_delete, name="syllabus_delete"),
    path("export/", views.calendar_export, name="calendar_export"),
]
