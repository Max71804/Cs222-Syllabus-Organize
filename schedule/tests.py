from datetime import date
from types import SimpleNamespace
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from . import extraction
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

    def test_dashboard_shows_course_and_item(self):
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

    def test_page_asks_for_a_course_first(self):
        Course.objects.all().delete()
        response = self.client.get(self.url)
        self.assertContains(response, "Add a course first")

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
