from collections import defaultdict
from datetime import date, timedelta
from math import ceil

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
LOOKAHEAD_DAYS = 28
# Choices for how far ahead or back the schedule table reaches.
RANGE_WEEKS = (1, 2, 4, 8)
HEAVY_DAY_SCORE = 6


TEAM = [
    {
        "name": "Max Situ",
        "netid": "hsitu5",
        "blurb": "Set up the Django app and the dashboard, then built the "
        "four-week workload heatmap and the warnings for exams and projects that "
        "land on the same day.",
    },
    {
        "name": "Mihir Dharmadhikari",
        "netid": "mihirsd2",
        "blurb": "Got text out of PDF and DOCX syllabi using Docling, and drew "
        "the schema and workflow the rest of the project follows.",
    },
    {
        "name": "Sriram Natarajan",
        "netid": "sriram6",
        "blurb": "Built the path from a file to a schedule: the upload page, "
        "date detection, the review step, calendar export and the course filter.",
    },
]

SAMPLE_UP_NEXT = [
    {"date": date(2026, 9, 9), "course": "MATH 241", "title": "Quiz 1", "type": "quiz"},
    {
        "date": date(2026, 9, 14),
        "course": "CS 222",
        "title": "Team checkpoint 1",
        "type": "assignment",
    },
    {
        "date": date(2026, 9, 30),
        "course": "MATH 241",
        "title": "Midterm 1",
        "type": "exam",
    },
    {
        "date": date(2026, 10, 2),
        "course": "PHYS 212",
        "title": "Lab report 3",
        "type": "assignment",
    },
    {
        "date": date(2026, 10, 9),
        "course": "CS 222",
        "title": "Design review",
        "type": "project",
    },
]


def home(request):
    """Landing page. Shows the visitor's own upcoming items when there are any."""
    upcoming = ScheduleItem.objects.select_related("course").filter(
        completed=False, date__gte=timezone.localdate()
    )[:5]
    up_next = [
        {"date": i.date, "course": i.course.code, "title": i.title, "type": i.type}
        for i in upcoming
    ]
    return render(
        request,
        "schedule/home.html",
        {
            "team": TEAM,
            "up_next": up_next or SAMPLE_UP_NEXT,
            "is_sample": not up_next,
        },
    )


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
    due_on = defaultdict(list)
    # The heatmap and conflict warnings follow the course filter too.
    for item in items:
        if not item.completed and today <= item.date <= dates[-1]:
            due_on[item.date].append(item)

    days = []
    conflicts = []
    for day in dates:
        # Everything pending is listed for the day; only graded work is scored.
        due = due_on[day]
        score = sum(WORKLOAD_WEIGHTS.get(item.type, 0) for item in due)
        days.append({"date": day, "score": score, "items": due})
        major = [item for item in due if item.type in MAJOR_TYPES]
        if len(major) > 1:
            conflicts.append({"date": day, "items": major})

    # Shade each day against the busiest one, so a packed schedule still shows
    # which days are worst. The floor keeps one quiz from looking like a crisis.
    busiest = max(HEAVY_DAY_SCORE, *(day["score"] for day in days))
    for day in days:
        day["level"] = ceil(3 * day["score"] / busiest)

    pending = [item for item in items if not item.completed]
    upcoming = [item for item in pending if item.date >= today]
    total = len(items)
    stats = {
        "pending": len(pending),
        "done": total - len(pending),
        "total": total,
        "percent": round(100 * (total - len(pending)) / total) if total else 0,
        "next": upcoming[0] if upcoming else None,
        "next_days": (upcoming[0].date - today).days if upcoming else None,
    }

    # The table shows one side of today at a time: what is still ahead
    # (soonest first) or what has already passed (most recent first).
    view = "past" if request.GET.get("view") == "past" else "upcoming"
    # Optional range: only the next N weeks (upcoming) or the last N weeks (past).
    weeks = request.GET.get("weeks", "")
    weeks = int(weeks) if weeks.isdigit() and int(weeks) in RANGE_WEEKS else None
    span = timedelta(weeks=weeks) if weeks else None
    past_items = [
        item
        for item in items
        if item.date < today and (span is None or item.date >= today - span)
    ]
    upcoming_items = [
        item
        for item in items
        if item.date >= today and (span is None or item.date < today + span)
    ]
    shown = past_items[::-1] if view == "past" else upcoming_items

    return render(
        request,
        "schedule/dashboard.html",
        {
            "courses": courses,
            "items": shown,
            "view": view,
            "weeks": weeks,
            "range_weeks": RANGE_WEEKS,
            "upcoming_count": len(upcoming_items),
            "past_count": len(past_items),
            "has_items": bool(total),
            "stats": stats,
            "today": today,
            "selected_course": selected_course,
            "workload_weeks": [days[i : i + 7] for i in range(0, len(days), 7)],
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
                course=form.get_course(),
                original_filename=upload.name,
                extracted_text=text,
            )
            return redirect("schedule:syllabus_detail", pk=syllabus.pk)
    return render(
        request,
        "schedule/syllabus_upload.html",
        {
            "form": form,
            "has_courses": Course.objects.exists(),
            "adding_course": bool(
                form["new_course_code"].value() or form["new_course_name"].value()
            ),
        },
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
