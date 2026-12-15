from collections import defaultdict
from datetime import timedelta

from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .calendar_export import build_calendar
from .deadlines import Confidence, TermWindow, detect_deadlines, guess_term
from .extraction import ExtractionError, extract_text
from .forms import (
    CalendarExportForm,
    CourseForm,
    ReviewFormSet,
    ScheduleItemForm,
    SyllabusUploadForm,
    TermWindowForm,
)
from .models import Course, ScheduleItem, Syllabus

WORKLOAD_WEIGHTS = {
    ScheduleItem.ItemType.ASSIGNMENT: 1,
    ScheduleItem.ItemType.QUIZ: 2,
    ScheduleItem.ItemType.EXAM: 3,
    ScheduleItem.ItemType.PROJECT: 3,
}
MAJOR_TYPES = {ScheduleItem.ItemType.EXAM, ScheduleItem.ItemType.PROJECT}
LOOKAHEAD_DAYS = 14


def dashboard(request):
    courses = Course.objects.all()
    items = ScheduleItem.objects.select_related("course")
    selected_course = None
    course_param = request.GET.get("course", "")
    if course_param.isdigit():
        selected_course = courses.filter(pk=int(course_param)).first()
    if selected_course is not None:
        items = items.filter(course=selected_course)
    today = timezone.localdate()
    dates = [today + timedelta(days=offset) for offset in range(LOOKAHEAD_DAYS)]
    deadlines = defaultdict(list)
    # The heatmap and conflict warnings follow the course filter too.
    for item in items:
        if (
            not item.completed
            and today <= item.date <= dates[-1]
            and item.type in WORKLOAD_WEIGHTS
        ):
            deadlines[item.date].append(item)

    days = []
    conflicts = []
    for day in dates:
        due = deadlines[day]
        score = sum(WORKLOAD_WEIGHTS[item.type] for item in due)
        days.append({"date": day, "score": score, "level": min(score, 3), "items": due})
        major = [item for item in due if item.type in MAJOR_TYPES]
        if len(major) > 1:
            conflicts.append({"date": day, "items": major})

    return render(
        request,
        "schedule/dashboard.html",
        {
            "courses": Course.objects.all(),
            "items": items,
            "selected_course": selected_course,
            "workload_weeks": [days[:7], days[7:]],
            "conflicts": conflicts,
            "syllabi": Syllabus.objects.select_related("course")[:5],
        },
    )


def course_create(request):
    form = CourseForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("schedule:dashboard")
    return render(
        request, "schedule/form.html", {"form": form, "heading": "Add course"}
    )


ITEM_PREFILL_FIELDS = ("course", "title", "date", "type")


def item_create(request):
    # Detected deadlines link here with their details in the query string.
    initial = {
        name: request.GET[name] for name in ITEM_PREFILL_FIELDS if name in request.GET
    }
    form = ScheduleItemForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("schedule:dashboard")
    return render(
        request, "schedule/form.html", {"form": form, "heading": "Add schedule item"}
    )


def item_edit(request, pk):
    item = get_object_or_404(ScheduleItem, pk=pk)
    form = ScheduleItemForm(request.POST or None, instance=item)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("schedule:dashboard")
    return render(
        request, "schedule/form.html", {"form": form, "heading": "Edit schedule item"}
    )


def item_delete(request, pk):
    item = get_object_or_404(ScheduleItem, pk=pk)
    if request.method == "POST":
        item.delete()
        return redirect("schedule:dashboard")
    return render(request, "schedule/confirm_delete.html", {"item": item})


@require_POST
def item_toggle(request, pk):
    item = get_object_or_404(ScheduleItem, pk=pk)
    item.completed = not item.completed
    item.save(update_fields=["completed"])
    return redirect("schedule:dashboard")


def syllabus_upload(request):
    form = SyllabusUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        upload = form.cleaned_data["file"]
        try:
            text = extract_text(upload)
        except ExtractionError as exc:
            form.add_error("file", str(exc))
        else:
            syllabus = Syllabus.objects.create(
                course=form.cleaned_data["course"],
                original_filename=upload.name,
                extracted_text=text,
            )
            return redirect("schedule:syllabus_detail", pk=syllabus.pk)
    return render(
        request,
        "schedule/syllabus_upload.html",
        {"form": form, "has_courses": Course.objects.exists()},
    )


def syllabus_detail(request, pk):
    syllabus = get_object_or_404(Syllabus.objects.select_related("course"), pk=pk)
    context = {"syllabus": syllabus}

    if "term_start" in request.GET:
        term_form = TermWindowForm(request.GET)
        if term_form.is_valid():
            term = TermWindow(
                term_form.cleaned_data["term_start"],
                term_form.cleaned_data["term_end"],
            )
            items = detect_deadlines(syllabus.extracted_text, term)
            context["detected"] = items
            context["needs_review"] = sum(needs_review(item) for item in items)
    else:
        guess = guess_term(syllabus.uploaded_at.date())
        term_form = TermWindowForm(
            initial={"term_start": guess.start, "term_end": guess.end}
        )

    context["term_form"] = term_form
    return render(request, "schedule/syllabus_detail.html", context)


def syllabus_delete(request, pk):
    syllabus = get_object_or_404(Syllabus, pk=pk)
    if request.method == "POST":
        syllabus.delete()
        return redirect("schedule:dashboard")
    return render(
        request, "schedule/syllabus_confirm_delete.html", {"syllabus": syllabus}
    )


def needs_review(item):
    return item.confidence in (Confidence.LOW, Confidence.NEEDS_INPUT)


def syllabus_review(request, pk):
    """Edit detected deadlines in one table and save the checked ones."""
    syllabus = get_object_or_404(Syllabus.objects.select_related("course"), pk=pk)

    # The semester stays in the query string, so the same detections are
    # recalculated on submit and shown next to their rows.
    term_form = TermWindowForm(request.GET)
    if not term_form.is_valid():
        return redirect("schedule:syllabus_detail", pk=pk)
    term = TermWindow(
        term_form.cleaned_data["term_start"], term_form.cleaned_data["term_end"]
    )
    detected = detect_deadlines(syllabus.extracted_text, term)

    if request.method == "POST":
        formset = ReviewFormSet(request.POST)
        if formset.is_valid():
            created, skipped = save_reviewed_items(syllabus.course, formset)
            message = (
                f"Added {created} item{'s' if created != 1 else ''} to your schedule."
            )
            if skipped:
                message += f" Skipped {skipped} already on your schedule."
            messages.success(request, message)
            return redirect("schedule:dashboard")
    else:
        formset = ReviewFormSet(
            initial=[
                {
                    # Pre-check only dates we are fairly sure about.
                    "include": item.date is not None and not needs_review(item),
                    "title": item.title,
                    "date": item.date,
                    "type": item.type,
                }
                for item in detected
            ]
        )

    return render(
        request,
        "schedule/syllabus_review.html",
        {
            "syllabus": syllabus,
            "term": term,
            "rows": list(zip(formset.forms, detected, strict=False)),
            "formset": formset,
        },
    )


@transaction.atomic
def save_reviewed_items(course, formset):
    """Create a ScheduleItem for each checked row, skipping exact duplicates."""
    created = skipped = 0
    for row in formset.cleaned_data:
        if not row.get("include"):
            continue
        _, was_created = ScheduleItem.objects.get_or_create(
            course=course,
            title=row["title"].strip(),
            date=row["date"],
            defaults={"type": row["type"]},
        )
        if was_created:
            created += 1
        else:
            skipped += 1
    return created, skipped


def calendar_export(request):
    """Show export options; download the .ics file when the form is submitted."""
    if "download" not in request.GET:
        return render(
            request, "schedule/calendar_export.html", {"form": CalendarExportForm()}
        )

    form = CalendarExportForm(request.GET)
    if not form.is_valid():
        return render(
            request, "schedule/calendar_export.html", {"form": form}, status=400
        )

    items = list(form.filtered_items())
    if not items:
        return render(
            request,
            "schedule/calendar_export.html",
            {"form": form, "empty": True},
        )

    response = HttpResponse(
        build_calendar(items, reminder_days=form.cleaned_data["reminder_days"]),
        content_type="text/calendar; charset=utf-8",
    )
    response["Content-Disposition"] = 'attachment; filename="syllabus-deadlines.ics"'
    return response
