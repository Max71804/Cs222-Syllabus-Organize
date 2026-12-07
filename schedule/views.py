from collections import defaultdict
from datetime import timedelta

from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import CourseForm, ScheduleItemForm
from .models import Course, ScheduleItem


WORKLOAD_WEIGHTS = {
    ScheduleItem.ItemType.ASSIGNMENT: 1,
    ScheduleItem.ItemType.QUIZ: 2,
    ScheduleItem.ItemType.EXAM: 3,
    ScheduleItem.ItemType.PROJECT: 3,
}
MAJOR_TYPES = {ScheduleItem.ItemType.EXAM, ScheduleItem.ItemType.PROJECT}
LOOKAHEAD_DAYS = 14


def dashboard(request):
    today = timezone.localdate()
    dates = [today + timedelta(days=offset) for offset in range(LOOKAHEAD_DAYS)]
    items = list(ScheduleItem.objects.select_related("course"))
    deadlines = defaultdict(list)
    for item in items:
        if not item.completed and today <= item.date <= dates[-1] and item.type in WORKLOAD_WEIGHTS:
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
            "workload_weeks": [days[:7], days[7:]],
            "conflicts": conflicts,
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


def item_create(request):
    form = ScheduleItemForm(request.POST or None)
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
