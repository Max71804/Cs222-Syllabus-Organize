from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .deadlines import TermWindow, detect_deadlines, guess_term
from .extraction import ExtractionError, extract_text
from .forms import (
    CourseForm,
    ScheduleItemForm,
    SyllabusUploadForm,
    TermWindowForm,
)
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
            context["needs_review"] = sum(
                item.confidence in ("low", "needs_input") for item in items
            )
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
