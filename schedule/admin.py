from django.contrib import admin

from .models import Course, ScheduleItem


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("code", "name")
    search_fields = ("code", "name")


@admin.register(ScheduleItem)
class ScheduleItemAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "date", "type", "completed")
    list_filter = ("course", "type", "completed")
    search_fields = ("title",)
