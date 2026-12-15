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


MAX_UPLOAD_MB = 10

# First bytes of each supported format: PDFs start with "%PDF" and DOCX files
# are ZIP archives that start with "PK".
FILE_SIGNATURES = {".pdf": b"%PDF", ".docx": b"PK\x03\x04"}


class SyllabusUploadForm(forms.Form):
    """Upload a syllabus for an existing course, or for a new one added here."""

    course = forms.ModelChoiceField(
        queryset=Course.objects.all(), required=False, empty_label="Choose a course"
    )
    new_course_code = forms.CharField(
        max_length=30,
        required=False,
        label="Course code",
        widget=forms.TextInput(attrs={"placeholder": "CS 222"}),
    )
    new_course_name = forms.CharField(
        max_length=150,
        required=False,
        label="Course name",
        widget=forms.TextInput(attrs={"placeholder": "Software Design Lab"}),
    )
    file = forms.FileField(
        label="Syllabus file",
        help_text=f"PDF or DOCX, up to {MAX_UPLOAD_MB} MB.",
        widget=forms.ClearableFileInput(attrs={"accept": ",".join(ALLOWED_EXTENSIONS)}),
    )

    def clean_file(self):
        upload = self.cleaned_data["file"]
        suffix = Path(upload.name).suffix.lower()
        if suffix not in ALLOWED_EXTENSIONS:
            raise forms.ValidationError(
                "Only PDF and DOCX files are supported. "
                "Older .doc files need to be saved as .docx first."
            )
        if upload.size == 0:
            raise forms.ValidationError("This file is empty.")
        if upload.size > MAX_UPLOAD_MB * 1024 * 1024:
            raise forms.ValidationError(f"This file is larger than {MAX_UPLOAD_MB} MB.")

        signature = FILE_SIGNATURES[suffix]
        header = upload.read(len(signature))
        upload.seek(0)
        if header != signature:
            raise forms.ValidationError(
                f"This doesn't look like a real {suffix[1:].upper()} file."
            )
        return upload

    def clean(self):
        cleaned = super().clean()
        code = " ".join(cleaned.get("new_course_code", "").split())
        name = cleaned.get("new_course_name", "").strip()
        cleaned["new_course_code"] = code
        if code:
            existing = Course.objects.filter(code__iexact=code).first()
            if existing:
                # Typing a code that already exists just picks that course.
                cleaned["course"] = existing
            elif not name:
                self.add_error("new_course_name", "Give the new course a name.")
        elif name:
            self.add_error("new_course_code", "Give the new course a code.")
        elif not cleaned.get("course"):
            self.add_error("course", "Choose a course or add a new one.")
        return cleaned

    def get_course(self):
        """The chosen course, creating the new one if that was filled in."""
        data = self.cleaned_data
        if data.get("new_course_code") and not data.get("course"):
            return Course.objects.create(
                code=data["new_course_code"], name=data["new_course_name"].strip()
            )
        return data["course"]


class TermWindowForm(forms.Form):
    """Semester dates used to work out years and check detected dates."""

    term_start = forms.DateField(
        label="Semester starts",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        input_formats=["%Y-%m-%d"],
    )
    term_end = forms.DateField(
        label="Semester ends",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        input_formats=["%Y-%m-%d"],
    )

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("term_start"), cleaned.get("term_end")
        if start and end and end < start:
            raise forms.ValidationError("The semester must end after it starts.")
        if start and end and (end - start).days > 366:
            raise forms.ValidationError("The semester can't be longer than a year.")
        return cleaned


class ReviewItemForm(forms.Form):
    """One detected deadline on the review page."""

    include = forms.BooleanField(required=False, label="Save")
    title = forms.CharField(max_length=200, required=False)
    date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        input_formats=["%Y-%m-%d"],
    )
    type = forms.ChoiceField(choices=ScheduleItem.ItemType.choices)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("include"):
            if not cleaned.get("title", "").strip():
                self.add_error("title", "Add a title or uncheck this row.")
            if not cleaned.get("date"):
                self.add_error("date", "Pick a date or uncheck this row.")
        return cleaned


ReviewFormSet = forms.formset_factory(ReviewItemForm, extra=0)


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
