from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from icalendar import Calendar

from . import extraction
from .calendar_export import build_calendar, event_uid
from .deadlines import Confidence, Reason, TermWindow, detect_deadlines, guess_term
from .extraction import ExtractionError, extract_text
from .models import Course, ScheduleItem, Syllabus


class ScheduleViewTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(code="CS222", name="Software Design")
        self.item = ScheduleItem.objects.create(
            course=self.course,
            title="Team checkpoint",
            date=date(2026, 11, 8),
            type=ScheduleItem.ItemType.ASSIGNMENT,
        )

    @patch("schedule.views.timezone.localdate", return_value=date(2026, 11, 1))
    def test_dashboard_shows_course_and_item(self, localdate):
        response = self.client.get(reverse("schedule:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "CS222")
        self.assertContains(response, "Team checkpoint")

    def test_add_course(self):
        response = self.client.post(
            reverse("schedule:course_create"),
            {"code": "CS233", "name": "Computer Architecture"},
        )
        self.assertRedirects(response, reverse("schedule:dashboard"))
        self.assertTrue(Course.objects.filter(code="CS233").exists())

    def test_create_item(self):
        response = self.client.post(
            reverse("schedule:item_create"),
            {
                "course": self.course.pk,
                "title": "Project demo",
                "date": "2026-11-15",
                "type": "exam",
            },
        )
        self.assertRedirects(response, reverse("schedule:dashboard"))
        self.assertTrue(ScheduleItem.objects.filter(title="Project demo").exists())

    def test_edit_item(self):
        response = self.client.post(
            reverse("schedule:item_edit", args=[self.item.pk]),
            {
                "course": self.course.pk,
                "title": "Updated checkpoint",
                "date": "2026-11-09",
                "type": "quiz",
                "completed": "on",
            },
        )
        self.assertRedirects(response, reverse("schedule:dashboard"))
        self.item.refresh_from_db()
        self.assertEqual(self.item.title, "Updated checkpoint")
        self.assertEqual(self.item.date, date(2026, 11, 9))
        self.assertTrue(self.item.completed)

    def test_toggle_requires_post(self):
        url = reverse("schedule:item_toggle", args=[self.item.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertFalse(ScheduleItem.objects.get(pk=self.item.pk).completed)
        self.client.post(url)
        self.assertTrue(ScheduleItem.objects.get(pk=self.item.pk).completed)

    def test_delete_requires_confirmation(self):
        url = reverse("schedule:item_delete", args=[self.item.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertTrue(ScheduleItem.objects.filter(pk=self.item.pk).exists())
        self.client.post(url)
        self.assertFalse(ScheduleItem.objects.filter(pk=self.item.pk).exists())

    @patch("schedule.views.timezone.localdate", return_value=date(2026, 11, 9))
    def test_workload_and_conflicts_track_pending_deadlines(self, localdate):
        today = localdate.return_value
        other_course = Course.objects.create(code="CS357", name="Numerical Methods")
        ScheduleItem.objects.create(
            course=self.course, title="Midterm", date=today, type="exam"
        )
        response = self.client.post(
            reverse("schedule:item_create"),
            {
                "course": other_course.pk,
                "title": "Final project",
                "date": today.isoformat(),
                "type": "project",
            },
            follow=True,
        )
        self.assertEqual(response.context["workload_weeks"][0][0]["score"], 6)
        self.assertContains(response, "2 major deadlines")
        self.assertContains(response, "CS357 · Final project")
        ScheduleItem.objects.create(
            course=self.course,
            title="Last day quiz",
            date=today + timedelta(days=27),
            type="quiz",
        )
        ScheduleItem.objects.create(
            course=self.course,
            title="Outside the window",
            date=today + timedelta(days=28),
            type="exam",
        )
        project = ScheduleItem.objects.get(type="project")
        response = self.client.post(
            reverse("schedule:item_toggle", args=[project.pk]), follow=True
        )
        weeks = response.context["workload_weeks"]
        self.assertEqual(
            [day["score"] for week in weeks for day in week], [3] + [0] * 26 + [2]
        )
        self.assertEqual(response.context["conflicts"], [])


PDF_BYTES = b"%PDF-1.4 fake pdf body"
DOCX_BYTES = b"PK\x03\x04 fake docx body"


def pdf_upload(name="syllabus.pdf", content=PDF_BYTES):
    return SimpleUploadedFile(name, content, content_type="application/pdf")


class SyllabusUploadViewTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(code="CS 222", name="Software Design")
        self.url = reverse("schedule:syllabus_upload")

    def post(self, upload, course=None):
        return self.client.post(
            self.url, {"course": (course or self.course).pk, "file": upload}
        )

    def test_page_renders(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Upload and extract text")
        self.assertContains(response, 'enctype="multipart/form-data"')

    def test_page_offers_to_add_a_course_when_there_are_none(self):
        Course.objects.all().delete()
        response = self.client.get(self.url)
        self.assertContains(response, "You have no courses yet")
        self.assertContains(response, 'name="new_course_code"')
        self.assertContains(response, "Upload and extract text")

    @mock.patch("schedule.views.extract_text", return_value="text")
    def test_upload_can_add_a_new_course(self, fake_extract):
        response = self.client.post(
            self.url,
            {
                "new_course_code": "  MATH  241 ",
                "new_course_name": "Calculus III",
                "file": pdf_upload(),
            },
        )
        course = Course.objects.get(code="MATH 241")
        self.assertEqual(course.name, "Calculus III")
        syllabus = Syllabus.objects.get()
        self.assertEqual(syllabus.course, course)
        self.assertRedirects(
            response, reverse("schedule:syllabus_detail", args=[syllabus.pk])
        )

    @mock.patch("schedule.views.extract_text", return_value="text")
    def test_new_course_code_that_exists_reuses_the_course(self, fake_extract):
        self.client.post(self.url, {"new_course_code": "cs 222", "file": pdf_upload()})
        self.assertEqual(Course.objects.count(), 1)
        self.assertEqual(Syllabus.objects.get().course, self.course)

    @mock.patch("schedule.views.extract_text")
    def test_upload_needs_a_course(self, fake_extract):
        response = self.client.post(self.url, {"file": pdf_upload()})
        self.assertContains(response, "Choose a course or add a new one.")
        response = self.client.post(
            self.url, {"new_course_code": "PHYS 211", "file": pdf_upload()}
        )
        self.assertContains(response, "Give the new course a name.")
        fake_extract.assert_not_called()
        self.assertFalse(Course.objects.filter(code="PHYS 211").exists())

    @mock.patch(
        "schedule.views.extract_text", side_effect=ExtractionError("Unreadable.")
    )
    def test_failed_extraction_does_not_create_the_course(self, fake_extract):
        self.client.post(
            self.url,
            {
                "new_course_code": "PHYS 211",
                "new_course_name": "Mechanics",
                "file": pdf_upload(),
            },
        )
        self.assertFalse(Course.objects.filter(code="PHYS 211").exists())

    def test_dashboard_links_to_upload(self):
        response = self.client.get(reverse("schedule:dashboard"))
        self.assertContains(response, self.url)

    @mock.patch("schedule.views.extract_text", return_value="# CS 222\nMidterm Oct 15")
    def test_successful_upload_saves_text_and_redirects(self, fake_extract):
        response = self.post(pdf_upload())
        syllabus = Syllabus.objects.get()
        self.assertRedirects(
            response, reverse("schedule:syllabus_detail", args=[syllabus.pk])
        )
        self.assertEqual(syllabus.course, self.course)
        self.assertEqual(syllabus.original_filename, "syllabus.pdf")
        self.assertEqual(syllabus.extracted_text, "# CS 222\nMidterm Oct 15")
        fake_extract.assert_called_once()

    @mock.patch("schedule.views.extract_text", return_value="text")
    def test_docx_is_accepted(self, fake_extract):
        upload = SimpleUploadedFile("syllabus.DOCX", DOCX_BYTES)
        self.post(upload)
        self.assertEqual(Syllabus.objects.count(), 1)

    @mock.patch("schedule.views.extract_text")
    def test_rejects_unsupported_extension(self, fake_extract):
        response = self.post(SimpleUploadedFile("syllabus.doc", b"old word file"))
        self.assertContains(response, "Only PDF and DOCX files are supported")
        fake_extract.assert_not_called()
        self.assertFalse(Syllabus.objects.exists())

    @mock.patch("schedule.views.extract_text")
    def test_rejects_file_with_wrong_contents(self, fake_extract):
        response = self.post(pdf_upload(content=b"this is really a text file"))
        self.assertContains(response, "doesn&#x27;t look like a real PDF file")
        fake_extract.assert_not_called()

    @mock.patch("schedule.views.extract_text")
    @mock.patch("schedule.forms.MAX_UPLOAD_MB", 0)
    def test_rejects_file_over_size_limit(self, fake_extract):
        response = self.post(pdf_upload())
        self.assertContains(response, "larger than")
        fake_extract.assert_not_called()

    @mock.patch(
        "schedule.views.extract_text",
        side_effect=ExtractionError("We couldn't read this file."),
    )
    def test_extraction_error_is_shown_and_nothing_saved(self, fake_extract):
        response = self.post(pdf_upload())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "We couldn&#x27;t read this file.")
        self.assertFalse(Syllabus.objects.exists())

    def test_detail_and_delete(self):
        syllabus = Syllabus.objects.create(
            course=self.course, original_filename="s.pdf", extracted_text="Final Dec 16"
        )
        detail = reverse("schedule:syllabus_detail", args=[syllabus.pk])
        self.assertContains(self.client.get(detail), "Final Dec 16")
        self.assertContains(self.client.get(reverse("schedule:dashboard")), "s.pdf")

        delete_url = reverse("schedule:syllabus_delete", args=[syllabus.pk])
        self.client.get(delete_url)
        self.assertTrue(Syllabus.objects.exists())
        response = self.client.post(delete_url)
        self.assertRedirects(response, reverse("schedule:dashboard"))
        self.assertFalse(Syllabus.objects.exists())


class ExtractTextTests(TestCase):
    """Tests extract_text with a fake Docling converter."""

    def fake_converter(self, text="Week 1: Intro", error=None):
        converter = mock.Mock()
        if error:
            converter.convert.side_effect = error
        else:
            document = mock.Mock()
            document.export_to_markdown.return_value = text
            converter.convert.return_value = SimpleNamespace(document=document)
        return converter

    def run_extract(self, converter, upload=None):
        with mock.patch.object(extraction, "_get_converter", return_value=converter):
            return extract_text(upload or pdf_upload())

    def test_returns_markdown_and_cleans_up_temp_file(self):
        converter = self.fake_converter()
        self.assertEqual(self.run_extract(converter), "Week 1: Intro")
        temp_path = converter.convert.call_args.args[0]
        self.assertEqual(temp_path.suffix, ".pdf")
        self.assertFalse(temp_path.exists())

    def test_empty_document_raises(self):
        with self.assertRaisesMessage(ExtractionError, "No text was found"):
            self.run_extract(self.fake_converter(text="   \n"))

    def test_converter_failure_raises_friendly_error(self):
        with self.assertRaisesMessage(ExtractionError, "couldn't read this file"):
            self.run_extract(self.fake_converter(error=RuntimeError("corrupt")))

    def test_unsupported_extension_raises(self):
        upload = SimpleUploadedFile("notes.txt", b"hello")
        with self.assertRaisesMessage(ExtractionError, "Only PDF and DOCX"):
            self.run_extract(self.fake_converter(), upload)

    def test_missing_docling_gives_install_hint(self):
        with (
            mock.patch.object(extraction, "_converter", None),
            mock.patch.dict("sys.modules", {"docling.document_converter": None}),
            self.assertRaisesMessage(ExtractionError, "pip install"),
        ):
            extraction._get_converter()


FALL_2026 = TermWindow(date(2026, 8, 24), date(2026, 12, 18))
SPRING_2027 = TermWindow(date(2027, 1, 19), date(2027, 5, 14))

# What Docling produced for a real test PDF: lines run together.
MERGED_SYLLABUS = (
    "MATH 241 - Calculus III - Fall 2026\nInstructor: Prof. Example Office hours: "
    "Tue/Thu 2-3 PM Grading: Homework 20%, Quizzes 10%, Final 30% Schedule "
    "Week 1 Aug 24 Vectors and the dot product Week 3 Sep 9 Quiz 1 Week 6 Sep 30 "
    "Midterm 1 (in class) Week 10 Oct 28 Homework 8 due Dec 16 Final exam, 8-11 AM"
)


def detect_one(text, term=FALL_2026):
    items = detect_deadlines(text, term)
    assert len(items) == 1, items
    return items[0]


class DeadlineDetectionTests(TestCase):
    def test_merged_docling_text(self):
        items = detect_deadlines(MERGED_SYLLABUS, FALL_2026)
        self.assertEqual(
            [(i.date, i.title, i.type) for i in items],
            [
                (date(2026, 8, 24), "Vectors and the dot product", "other"),
                (date(2026, 9, 9), "Quiz 1", "quiz"),
                (date(2026, 9, 30), "Midterm 1 (in class)", "exam"),
                (date(2026, 10, 28), "Homework 8 due", "assignment"),
                (date(2026, 12, 16), "Final exam, 8-11 AM", "exam"),
            ],
        )
        self.assertTrue(all(i.confidence == Confidence.MEDIUM for i in items))

    def test_ignores_times_percentages_and_ranges(self):
        text = "Office hours 2-3 PM, Tue/Thu. Homework is 20%. Read 10.5-10.7."
        self.assertEqual(detect_deadlines(text, FALL_2026), [])

    def test_year_comes_from_the_semester(self):
        item = detect_one("Dec 16 Final exam")
        self.assertEqual(item.date, date(2026, 12, 16))
        spring = detect_one("Jan 20 First day of class", SPRING_2027)
        self.assertEqual(spring.date, date(2027, 1, 20))

    def test_month_name_forms(self):
        self.assertEqual(
            detect_one("Midterm: March 3", SPRING_2027).date, date(2027, 3, 3)
        )
        self.assertEqual(detect_one("Sept. 9 Quiz").date, date(2026, 9, 9))
        self.assertEqual(
            detect_one("February 2nd, 2027 Lab 1 due", SPRING_2027).date,
            date(2027, 2, 2),
        )

    def test_parenthesized_date_keeps_clean_title(self):
        self.assertEqual(detect_one("Midterm 2 (Nov 4)").title, "Midterm 2")

    def test_title_before_date_when_nothing_follows(self):
        item = detect_one("Midterm 2: Nov 4")
        self.assertEqual(item.title, "Midterm 2")
        self.assertEqual(item.type, "exam")

    def test_matching_weekday_is_high_confidence(self):
        item = detect_one("Mon 10/5 HW 3 due")
        self.assertEqual(item.date, date(2026, 10, 5))
        self.assertEqual(item.confidence, Confidence.HIGH)

    def test_wrong_weekday_flags_stale_syllabus(self):
        item = detect_one("Sun 10/5 HW 3 due")
        self.assertIsNone(item.date)
        self.assertEqual(item.confidence, Confidence.LOW)
        self.assertEqual(item.reason, Reason.WEEKDAY_MISMATCH)
        self.assertEqual(item.alternatives, [date(2026, 10, 5)])

    def test_ambiguous_numeric_date_is_flagged(self):
        item = detect_one("5/1 Project due", SPRING_2027)
        self.assertEqual(item.date, date(2027, 5, 1))
        self.assertEqual(item.confidence, Confidence.LOW)
        self.assertEqual(item.reason, Reason.AMBIGUOUS_ORDER)
        self.assertEqual(item.alternatives, [date(2027, 1, 5)])

    def test_document_order_breaks_ties(self):
        items = detect_deadlines("5/1 Project due\n20/1 Lab", SPRING_2027)
        self.assertEqual(items[0].date, date(2027, 1, 5))
        self.assertEqual(items[0].confidence, Confidence.MEDIUM)
        self.assertEqual(items[1].date, date(2027, 1, 20))

    def test_mixed_orders_are_flagged(self):
        items = detect_deadlines("5/13 HW 1\n13/5 HW 2", SPRING_2027)
        self.assertTrue(all(i.reason == Reason.ORDER_CONFLICT for i in items))
        self.assertTrue(all(i.confidence == Confidence.LOW for i in items))

    def test_only_one_valid_reading(self):
        item = detect_one("13/5 Lab report", SPRING_2027)
        self.assertEqual(item.date, date(2027, 5, 13))
        self.assertEqual(item.confidence, Confidence.MEDIUM)

    def test_outside_semester_needs_input(self):
        item = detect_one("Jan 8 Reading")
        self.assertIsNone(item.date)
        self.assertEqual(item.confidence, Confidence.NEEDS_INPUT)
        self.assertEqual(item.reason, Reason.OUTSIDE_TERM)

    def test_explicit_old_year_needs_input(self):
        item = detect_one("10/5/25 Midterm")
        self.assertIsNone(item.date)
        self.assertEqual(item.reason, Reason.OUTSIDE_TERM)

    def test_iso_dates(self):
        self.assertEqual(detect_one("2026-12-16 Final exam").date, date(2026, 12, 16))

    def test_impossible_dates_are_skipped(self):
        item = detect_one("Feb 30 Quiz", SPRING_2027)
        self.assertIsNone(item.date)
        self.assertEqual(item.alternatives, [])

    def test_semester_across_new_year(self):
        winter = TermWindow(date(2026, 12, 14), date(2027, 1, 15))
        self.assertEqual(detect_one("Dec 20 Quiz", winter).date, date(2026, 12, 20))
        self.assertEqual(detect_one("Jan 5 Exam", winter).date, date(2027, 1, 5))

    def test_long_titles_are_shortened(self):
        item = detect_one("Oct 5 " + "very long description " * 10)
        self.assertLessEqual(len(item.title), 81)
        self.assertTrue(item.title.endswith("…"))

    def test_guess_term(self):
        self.assertEqual(guess_term(date(2026, 9, 1)).start, date(2026, 8, 20))
        self.assertEqual(guess_term(date(2027, 2, 1)).end, date(2027, 5, 20))

    def test_term_must_end_after_start(self):
        with self.assertRaises(ValueError):
            TermWindow(date(2026, 12, 1), date(2026, 8, 1))


class DeadlineDetectionViewTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(code="MATH 241", name="Calculus III")
        self.syllabus = Syllabus.objects.create(
            course=self.course,
            original_filename="math.pdf",
            extracted_text=MERGED_SYLLABUS + " Sat 10/4 Quiz 4",
        )
        self.url = reverse("schedule:syllabus_detail", args=[self.syllabus.pk])

    def test_form_is_prefilled_with_a_guessed_semester(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Find deadlines")
        self.assertContains(response, 'name="term_start"')
        self.assertNotContains(response, "Found ")

    def test_shows_detected_deadlines(self):
        response = self.client.get(
            self.url, {"term_start": "2026-08-24", "term_end": "2026-12-18"}
        )
        self.assertContains(response, "Found <strong>6</strong> dates")
        self.assertContains(response, "<strong>1</strong> of them needs")
        self.assertContains(response, "Midterm 1 (in class)")
        self.assertContains(response, "Wed, Dec 16, 2026")
        self.assertContains(response, "may be from a previous year")
        self.assertContains(response, "date=2026-12-16&amp;type=exam")

    def test_invalid_semester_shows_error(self):
        response = self.client.get(
            self.url, {"term_start": "2026-12-18", "term_end": "2026-08-24"}
        )
        self.assertContains(response, "must end after it starts")
        self.assertNotContains(response, "Found ")

    def test_no_dates_found(self):
        self.syllabus.extracted_text = "No dates in here."
        self.syllabus.save()
        response = self.client.get(
            self.url, {"term_start": "2026-08-24", "term_end": "2026-12-18"}
        )
        self.assertContains(response, "No dates were found")

    def test_add_link_prefills_item_form(self):
        response = self.client.get(
            reverse("schedule:item_create"),
            {
                "course": self.course.pk,
                "title": "Final exam",
                "date": "2026-12-16",
                "type": "exam",
            },
        )
        self.assertContains(response, 'value="Final exam"')
        self.assertContains(response, 'value="2026-12-16"')
        self.assertContains(response, '<option value="exam" selected>')


REVIEW_TEXT = (
    "Week 3 Sep 9 Quiz 1 Week 6 Sep 30 Midterm 1 (in class) "
    "Sat 10/4 Quiz 4 Dec 16 Final exam"
)


class SyllabusReviewTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(code="MATH 241", name="Calculus III")
        self.syllabus = Syllabus.objects.create(
            course=self.course, original_filename="math.pdf", extracted_text=REVIEW_TEXT
        )
        self.url = (
            reverse("schedule:syllabus_review", args=[self.syllabus.pk])
            + "?term_start=2026-08-24&term_end=2026-12-18"
        )

    def post_rows(self, rows):
        data = {
            "form-TOTAL_FORMS": str(len(rows)),
            "form-INITIAL_FORMS": str(len(rows)),
        }
        for i, row in enumerate(rows):
            for key, value in row.items():
                data[f"form-{i}-{key}"] = value
        return self.client.post(self.url, data)

    def row(self, title, day, item_type="other", include=True):
        row = {"title": title, "date": day, "type": item_type}
        if include:
            row["include"] = "on"
        return row

    def test_detail_page_links_to_review(self):
        response = self.client.get(
            reverse("schedule:syllabus_detail", args=[self.syllabus.pk]),
            {"term_start": "2026-08-24", "term_end": "2026-12-18"},
        )
        self.assertContains(response, "Review and save all")
        self.assertContains(
            response, "review/?term_start=2026-08-24&amp;term_end=2026-12-18"
        )

    def test_review_page_prefills_rows(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        forms = response.context["formset"].forms
        self.assertEqual(
            [f.initial["title"] for f in forms],
            ["Quiz 1", "Midterm 1 (in class)", "Quiz 4", "Final exam"],
        )
        # The weekday mismatch on "Sat 10/4" leaves that row unchecked.
        self.assertEqual(
            [f.initial["include"] for f in forms], [True, True, False, True]
        )
        self.assertContains(response, 'class="flagged"', count=1)
        self.assertContains(response, "Other possible date: Oct 4, 2026")

    def test_saves_checked_rows_with_edits(self):
        response = self.post_rows(
            [
                self.row("Quiz 1", "2026-09-09", "quiz"),
                self.row("Midterm 1", "2026-10-01", "exam"),  # edited
                self.row("Quiz 4", "", "quiz", include=False),
                self.row("Final exam", "2026-12-16", "exam", include=False),
            ]
        )
        self.assertRedirects(
            response, reverse("schedule:dashboard"), fetch_redirect_response=False
        )
        self.assertEqual(
            list(
                ScheduleItem.objects.order_by("date").values_list(
                    "title", "date", "type", "course"
                )
            ),
            [
                ("Quiz 1", date(2026, 9, 9), "quiz", self.course.pk),
                ("Midterm 1", date(2026, 10, 1), "exam", self.course.pk),
            ],
        )
        dashboard = self.client.get(reverse("schedule:dashboard"))
        self.assertContains(dashboard, "Added 2 items to your schedule.")

    def test_checked_row_needs_title_and_date(self):
        response = self.post_rows([self.row("  ", "", "quiz")])
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Add a title or uncheck this row.")
        self.assertContains(response, "Pick a date or uncheck this row.")
        self.assertFalse(ScheduleItem.objects.exists())

    def test_duplicates_are_skipped(self):
        ScheduleItem.objects.create(
            course=self.course, title="Quiz 1", date=date(2026, 9, 9), type="quiz"
        )
        self.post_rows(
            [
                self.row("Quiz 1", "2026-09-09", "quiz"),
                self.row("Final exam", "2026-12-16", "exam"),
            ]
        )
        self.assertEqual(ScheduleItem.objects.count(), 2)
        dashboard = self.client.get(reverse("schedule:dashboard"))
        self.assertContains(dashboard, "Added 1 item to your schedule.")
        self.assertContains(dashboard, "Skipped 1 already on your schedule.")

    def test_missing_semester_redirects_to_detail(self):
        url = reverse("schedule:syllabus_review", args=[self.syllabus.pk])
        response = self.client.get(url)
        self.assertRedirects(
            response, reverse("schedule:syllabus_detail", args=[self.syllabus.pk])
        )

    def test_no_dates_found(self):
        self.syllabus.extracted_text = "Nothing here."
        self.syllabus.save()
        self.assertContains(self.client.get(self.url), "No dates were found")


FIXED_NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def parse_events(ics_bytes):
    return Calendar.from_ical(ics_bytes).walk("VEVENT")


class CalendarBuilderTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(code="CS 222", name="Software Design")

    def make_item(self, **kwargs):
        fields = {
            "course": self.course,
            "title": "Homework 1",
            "date": date(2026, 12, 10),
            "type": ScheduleItem.ItemType.ASSIGNMENT,
        }
        fields.update(kwargs)
        return ScheduleItem.objects.create(**fields)

    def test_one_all_day_event_per_item(self):
        items = [self.make_item(), self.make_item(title="Homework 2")]
        events = parse_events(build_calendar(items, now=FIXED_NOW))
        self.assertEqual(len(events), 2)
        event = events[0]
        self.assertEqual(event.decoded("dtstart"), date(2026, 12, 10))
        self.assertEqual(event.decoded("dtend"), date(2026, 12, 11))
        self.assertEqual(str(event["summary"]), "CS 222 · Homework 1")
        self.assertEqual(str(event["transp"]), "TRANSPARENT")

    def test_end_date_rolls_over_year_and_leap_day(self):
        items = [
            self.make_item(date=date(2026, 12, 31)),
            self.make_item(date=date(2028, 2, 28)),
        ]
        events = parse_events(build_calendar(items, now=FIXED_NOW))
        self.assertEqual(events[0].decoded("dtend"), date(2027, 1, 1))
        self.assertEqual(events[1].decoded("dtend"), date(2028, 2, 29))

    def test_uid_is_stable_after_edit(self):
        item = self.make_item()
        first = parse_events(build_calendar([item], now=FIXED_NOW))[0]["uid"]
        item.title = "Homework 1 (revised)"
        item.date = date(2026, 12, 12)
        item.save()
        second = parse_events(build_calendar([item], now=FIXED_NOW))[0]["uid"]
        self.assertEqual(first, second)
        self.assertEqual(str(first), event_uid(item))

    def test_exam_titles_get_prefix(self):
        item = self.make_item(title="Midterm", type=ScheduleItem.ItemType.EXAM)
        event = parse_events(build_calendar([item], now=FIXED_NOW))[0]
        self.assertEqual(str(event["summary"]), "EXAM: CS 222 · Midterm")

    def test_special_characters_round_trip(self):
        title = "Essay; draft, part 2 — résumé\\notes"
        item = self.make_item(title=title)
        event = parse_events(build_calendar([item], now=FIXED_NOW))[0]
        self.assertEqual(str(event["summary"]), f"CS 222 · {title}")

    def test_reminder_is_9am_the_day_before(self):
        item = self.make_item()
        event = parse_events(build_calendar([item], reminder_days=1, now=FIXED_NOW))[0]
        alarms = event.walk("VALARM")
        self.assertEqual(len(alarms), 1)
        self.assertEqual(alarms[0].decoded("trigger"), timedelta(hours=-15))

    def test_no_reminder_by_default(self):
        event = parse_events(build_calendar([self.make_item()], now=FIXED_NOW))[0]
        self.assertEqual(event.walk("VALARM"), [])


class CalendarExportViewTests(TestCase):
    def setUp(self):
        self.cs = Course.objects.create(code="CS 222", name="Software Design")
        self.math = Course.objects.create(code="MATH 241", name="Calculus III")
        ScheduleItem.objects.create(
            course=self.cs, title="Checkpoint", date=date(2026, 12, 5)
        )
        ScheduleItem.objects.create(
            course=self.cs,
            title="Final exam",
            date=date(2026, 12, 15),
            type=ScheduleItem.ItemType.EXAM,
        )
        ScheduleItem.objects.create(
            course=self.math,
            title="Old quiz",
            date=date(2026, 11, 1),
            type=ScheduleItem.ItemType.QUIZ,
            completed=True,
        )
        self.url = reverse("schedule:calendar_export")

    def download(self, **params):
        return self.client.get(self.url, {"download": "1", **params})

    def test_options_page_renders(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Download .ics file")
        self.assertContains(response, "MATH 241")

    def test_dashboard_links_to_export(self):
        response = self.client.get(reverse("schedule:dashboard"))
        self.assertContains(response, self.url)

    def test_download_excludes_completed_by_default(self):
        response = self.download()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/calendar; charset=utf-8")
        self.assertIn("attachment", response["Content-Disposition"])
        titles = [str(e["summary"]) for e in parse_events(response.content)]
        self.assertEqual(titles, ["CS 222 · Checkpoint", "EXAM: CS 222 · Final exam"])

    def test_include_completed(self):
        response = self.download(include_completed="on")
        self.assertEqual(len(parse_events(response.content)), 3)

    def test_filter_by_course_and_type(self):
        response = self.download(courses=[self.cs.pk], types=["exam"])
        titles = [str(e["summary"]) for e in parse_events(response.content)]
        self.assertEqual(titles, ["EXAM: CS 222 · Final exam"])

    def test_no_matches_shows_message_instead_of_file(self):
        response = self.download(courses=[self.math.pk])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/html; charset=utf-8")
        self.assertContains(response, "nothing to export")

    def test_unknown_course_returns_400(self):
        response = self.download(courses=["9999"])
        self.assertEqual(response.status_code, 400)

    def test_invalid_reminder_returns_400(self):
        response = self.download(reminder_days="abc")
        self.assertEqual(response.status_code, 400)


class DashboardCourseFilterTests(TestCase):
    def setUp(self):
        self.cs = Course.objects.create(code="CS 222", name="Software Design Lab")
        self.math = Course.objects.create(code="MATH 241", name="Calculus III")
        ScheduleItem.objects.create(
            course=self.cs,
            title="CS project",
            date=date.today() + timedelta(days=30),
            type="assignment",
        )
        ScheduleItem.objects.create(
            course=self.math,
            title="Math midterm",
            date=date.today() + timedelta(days=31),
            type="exam",
        )

    def test_no_filter_shows_all_items(self):
        response = self.client.get(reverse("schedule:dashboard"))
        self.assertEqual(len(response.context["items"]), 2)
        self.assertIsNone(response.context["selected_course"])

    def test_filter_shows_only_that_course(self):
        response = self.client.get(
            reverse("schedule:dashboard"), {"course": self.math.pk}
        )
        self.assertEqual(response.context["selected_course"], self.math)
        self.assertEqual([i.title for i in response.context["items"]], ["Math midterm"])
        self.assertContains(response, "Schedule items for MATH 241")
        self.assertNotContains(response, "CS project")
        self.assertContains(response, "Show all")

    def test_bad_or_unknown_course_falls_back_to_all(self):
        for value in ["abc", "-1", "9999", ""]:
            response = self.client.get(reverse("schedule:dashboard"), {"course": value})
            self.assertEqual(response.status_code, 200)
            self.assertIsNone(response.context["selected_course"])
            self.assertEqual(len(response.context["items"]), 2)

    def test_filtered_empty_state(self):
        empty = Course.objects.create(code="PHYS 211", name="Mechanics")
        response = self.client.get(reverse("schedule:dashboard"), {"course": empty.pk})
        self.assertContains(response, "No schedule items for PHYS 211 yet.")


class HomePageTests(TestCase):
    def test_home_introduces_the_problem_and_the_team(self):
        response = self.client.get(reverse("schedule:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="problem"')
        for name in ["Max Situ", "Mihir Dharmadhikari", "Sriram Natarajan"]:
            self.assertContains(response, name)
        self.assertContains(response, reverse("schedule:dashboard"))

    def test_home_and_schedule_have_their_own_urls(self):
        self.assertEqual(reverse("schedule:home"), "/")
        self.assertEqual(reverse("schedule:dashboard"), "/schedule/")


class LoadSampleDataTests(TestCase):
    def test_adds_courses_and_items_once(self):
        from django.core.management import call_command

        call_command("load_sample_data", verbosity=0)
        courses, items = Course.objects.count(), ScheduleItem.objects.count()
        self.assertEqual(courses, 11)
        self.assertGreaterEqual(items, 300)
        self.assertFalse(
            ScheduleItem.objects.filter(date__week_day__in=[1, 7]).exists()
        )
        today = date.today()
        self.assertTrue(ScheduleItem.objects.filter(date__gt=today).exists())
        self.assertFalse(
            ScheduleItem.objects.filter(date__gte=today, completed=True).exists()
        )

        call_command("load_sample_data", verbosity=0)
        self.assertEqual(Course.objects.count(), courses)
        self.assertEqual(ScheduleItem.objects.count(), items)


@patch("schedule.views.timezone.localdate", return_value=date(2026, 11, 10))
class DashboardPastAndUpcomingTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(code="CS 222", name="Software Design Lab")
        self.other = Course.objects.create(code="MATH 241", name="Calculus III")
        for title, day, course in [
            ("Old quiz", date(2026, 10, 1), self.course),
            ("Yesterday homework", date(2026, 11, 9), self.course),
            ("Due today", date(2026, 11, 10), self.course),
            ("Next exam", date(2026, 11, 20), self.course),
            ("Math past", date(2026, 11, 2), self.other),
        ]:
            ScheduleItem.objects.create(course=course, title=title, date=day)
        self.url = reverse("schedule:dashboard")

    def titles(self, **params):
        return [
            item.title for item in self.client.get(self.url, params).context["items"]
        ]

    def test_default_view_is_today_and_later_soonest_first(self, localdate):
        response = self.client.get(self.url)
        self.assertEqual(response.context["view"], "upcoming")
        self.assertEqual(self.titles(), ["Due today", "Next exam"])
        self.assertContains(response, "Current and upcoming")
        self.assertContains(response, "Past items")
        self.assertNotContains(response, "Old quiz")

    def test_past_view_is_before_today_most_recent_first(self, localdate):
        self.assertEqual(
            self.titles(view="past"), ["Yesterday homework", "Math past", "Old quiz"]
        )
        response = self.client.get(self.url, {"view": "past"})
        self.assertEqual(response.context["upcoming_count"], 2)
        self.assertEqual(response.context["past_count"], 3)

    def test_views_combine_with_the_course_filter(self, localdate):
        self.assertEqual(self.titles(view="past", course=self.other.pk), ["Math past"])
        response = self.client.get(self.url, {"course": self.other.pk})
        self.assertEqual(list(response.context["items"]), [])
        self.assertContains(response, "Nothing due today or later for MATH 241.")
        self.assertContains(response, f"view=past&amp;course={self.other.pk}")

    def test_unknown_view_falls_back_to_upcoming(self, localdate):
        self.assertEqual(self.titles(view="nonsense"), ["Due today", "Next exam"])

    def test_week_range_limits_both_views(self, localdate):
        # Today is Nov 10. Upcoming +1 week is Nov 10-16; past -1 week is Nov 3-9.
        self.assertEqual(self.titles(weeks=1), ["Due today"])
        self.assertEqual(self.titles(weeks=2), ["Due today", "Next exam"])
        self.assertEqual(self.titles(view="past", weeks=1), ["Yesterday homework"])
        self.assertEqual(
            self.titles(view="past", weeks=2), ["Yesterday homework", "Math past"]
        )
        response = self.client.get(self.url, {"weeks": 1})
        self.assertEqual(response.context["upcoming_count"], 1)
        self.assertContains(response, "Looking ahead")
        self.assertContains(response, 'value="1" selected')
        self.assertContains(response, "view=past&amp;weeks=1")

    def test_week_range_combines_with_course_and_rejects_odd_values(self, localdate):
        self.assertEqual(
            self.titles(view="past", weeks=2, course=self.other.pk), ["Math past"]
        )
        self.assertEqual(self.titles(weeks=3), ["Due today", "Next exam"])
        self.assertEqual(self.titles(weeks="-1"), ["Due today", "Next exam"])
        response = self.client.get(self.url, {"weeks": 1, "course": self.other.pk})
        self.assertContains(response, "Nothing due in the next 1 week for MATH 241.")
