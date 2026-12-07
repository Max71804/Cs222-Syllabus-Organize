from datetime import date, datetime, timedelta, timezone

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from icalendar import Calendar

from .calendar_export import build_calendar, event_uid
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
