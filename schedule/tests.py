from datetime import date

from django.test import TestCase
from django.urls import reverse

from .models import Course, ScheduleItem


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
