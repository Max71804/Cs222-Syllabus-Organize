import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import TestCase
from django.urls import reverse

from .models import Course, ScheduleItem
from .parser import FolderParser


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

#Test Syllabus Extractor
class FolderParserTests(TestCase):
    EXTRACTION_ACCURACY_CASES = (
        {
            "document": "MACS_203_F26_Syllabus.pdf",
            "expected_content": (
                "Contemporary Movies",
                "SCREENING JOURNALS",
                "GROUP PROJECT",
            ),
        },
        # Add DOCX cases with the same fields, for example:
        # {
        #     "document": "sample_syllabus.docx",
        #     "expected_content": ("Course title", "Assignment name", "Due date"),
        # },
    )

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.input_dir = Path(self.temp_dir.name) / "input"
        self.output_dir = Path(self.temp_dir.name) / "output"
        self.input_dir.mkdir()
        self.converter = Mock()

    def make_parser(self):
        with patch("schedule.parser.DocumentConverter", return_value=self.converter):
            return FolderParser(str(self.input_dir), str(self.output_dir))

    def test_extracts_supported_files_to_markdown(self):
        expected_markdown = {
            "course.PDF": "# Course schedule\n\nMidterm: October 20, 2026",
            "final.docx": "# Course schedule\n\nFinal paper: December 1, 2026",
        }
        for filename in ("course.PDF", "final.docx", "ignore.txt"):
            (self.input_dir / filename).write_text("fixture content", encoding="utf-8")

        def convert(file_path):
            markdown = expected_markdown[Path(file_path).name]
            return SimpleNamespace(
                document=SimpleNamespace(
                    export_to_markdown=Mock(return_value=markdown)
                )
            )

        self.converter.convert.side_effect = convert

        self.make_parser().process_all_files()

        self.assertEqual(self.converter.convert.call_count, 2)
        self.assertEqual(
            (self.output_dir / "course.md").read_text(encoding="utf-8"),
            expected_markdown["course.PDF"],
        )
        self.assertEqual(
            (self.output_dir / "final.md").read_text(encoding="utf-8"),
            expected_markdown["final.docx"],
        )
        self.assertFalse((self.output_dir / "ignore.md").exists())

    def test_logs_conversion_failure_and_continues(self):
        (self.input_dir / "broken.pdf").write_text("fixture content", encoding="utf-8")
        (self.input_dir / "valid.docx").write_text("fixture content", encoding="utf-8")

        def convert(file_path):
            if Path(file_path).name == "broken.pdf":
                raise RuntimeError("conversion failed")
            return SimpleNamespace(
                document=SimpleNamespace(
                    export_to_markdown=Mock(return_value="# Valid syllabus")
                )
            )

        self.converter.convert.side_effect = convert

        with self.assertLogs("schedule.parser", level="ERROR") as logs:
            self.make_parser().process_all_files()

        self.assertIn("Failed to process broken.pdf", logs.output[0])
        self.assertTrue((self.output_dir / "valid.md").exists())
        self.assertFalse((self.output_dir / "broken.md").exists())

    @unittest.skipUnless(
        os.environ.get("RUN_DOCLING_INTEGRATION_TESTS") == "1",
        "Set RUN_DOCLING_INTEGRATION_TESTS=1 to run the real Docling extraction test.",
    )
    def test_documents_retain_expected_content(self):
        fixture_dir = Path(__file__).parent / "input_files"
        for case in self.EXTRACTION_ACCURACY_CASES:
            fixture = fixture_dir / case["document"]
            with self.subTest(document=case["document"]):
                self.assertIn(
                    fixture.suffix.lower(),
                    {".pdf", ".docx"},
                    f"Unsupported fixture type: {fixture.name}",
                )
                self.assertTrue(fixture.is_file(), f"Missing test fixture: {fixture}")
                (self.input_dir / fixture.name).write_bytes(fixture.read_bytes())

        FolderParser(str(self.input_dir), str(self.output_dir)).process_all_files()

        for case in self.EXTRACTION_ACCURACY_CASES:
            output = self.output_dir / f"{Path(case['document']).stem}.md"
            with self.subTest(document=case["document"]):
                self.assertTrue(output.is_file(), f"No Markdown output for {case['document']}")
                extracted = output.read_text(encoding="utf-8")
                for expected in case["expected_content"]:
                    with self.subTest(expected_content=expected):
                        self.assertIn(expected, extracted)
