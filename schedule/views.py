from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .calendar_export import build_calendar
from .forms import CalendarExportForm, CourseForm, ScheduleItemForm
from .models import Course, ScheduleItem


def dashboard(request):
    courses = Course.objects.all()
    items = ScheduleItem.objects.select_related("course")
    selected_course = None
    course_param = request.GET.get("course", "")
    if course_param.isdigit():
        selected_course = courses.filter(pk=int(course_param)).first()
    if selected_course is not None:
        items = items.filter(course=selected_course)
    return render(
        request,
        "schedule/dashboard.html",
        {
            "courses": Course.objects.all(),
            "items": ScheduleItem.objects.select_related("course"),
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
