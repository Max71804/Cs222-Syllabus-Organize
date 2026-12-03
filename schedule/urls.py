from django.urls import path

from . import views

app_name = "schedule"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("courses/add/", views.course_create, name="course_create"),
    path("items/add/", views.item_create, name="item_create"),
    path("items/<int:pk>/edit/", views.item_edit, name="item_edit"),
    path("items/<int:pk>/delete/", views.item_delete, name="item_delete"),
    path("items/<int:pk>/toggle/", views.item_toggle, name="item_toggle"),
    path("export/", views.calendar_export, name="calendar_export"),
]
