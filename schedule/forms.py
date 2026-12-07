from pathlib import Path

from django import forms

from .extraction import ALLOWED_EXTENSIONS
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


class CalendarExportForm(forms.Form):
    REMINDER_CHOICES = (
        ("", "No reminder"),
        ("1", "1 day before (9:00 AM)"),
        ("2", "2 days before (9:00 AM)"),
        ("7", "1 week before (9:00 AM)"),
    )

    courses = forms.ModelMultipleChoiceField(
        queryset=Course.objects.all(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="Leave all unchecked to export every course.",
    )
    types = forms.MultipleChoiceField(
        choices=ScheduleItem.ItemType.choices,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Item types",
        help_text="Leave all unchecked to export every type.",
    )
    include_completed = forms.BooleanField(
        required=False, label="Include completed items"
    )
    reminder_days = forms.TypedChoiceField(
        choices=REMINDER_CHOICES,
        coerce=int,
        empty_value=None,
        required=False,
        label="Reminder",
    )

    def filtered_items(self):
        """Schedule items matching the cleaned filters, ordered by date."""
        items = ScheduleItem.objects.select_related("course")
        if self.cleaned_data["courses"]:
            items = items.filter(course__in=self.cleaned_data["courses"])
        if self.cleaned_data["types"]:
            items = items.filter(type__in=self.cleaned_data["types"])
        if not self.cleaned_data["include_completed"]:
            items = items.filter(completed=False)
        return items.order_by("date", "id")
