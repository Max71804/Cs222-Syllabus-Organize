from django import forms

from .models import Course, ScheduleItem


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = ["code", "name"]


class ScheduleItemForm(forms.ModelForm):
    date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        input_formats=["%Y-%m-%d"],
    )

    class Meta:
        model = ScheduleItem
        fields = ["course", "title", "date", "type", "completed"]
