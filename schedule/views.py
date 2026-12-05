from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .extraction import ExtractionError, extract_text
from .forms import CourseForm, ScheduleItemForm, SyllabusUploadForm
from .models import Course, ScheduleItem, Syllabus


def dashboard(request):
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
    return render(request, "schedule/syllabus_detail.html", {"syllabus": syllabus})


def syllabus_delete(request, pk):
    syllabus = get_object_or_404(Syllabus, pk=pk)
    if request.method == "POST":
        syllabus.delete()
        return redirect("schedule:dashboard")
    return render(
        request, "schedule/syllabus_confirm_delete.html", {"syllabus": syllabus}
    )
