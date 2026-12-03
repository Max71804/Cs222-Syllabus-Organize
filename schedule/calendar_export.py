"""Build iCalendar (.ics) files from schedule items.

Each ScheduleItem becomes one all-day event. The builder is a pure function so it
can be tested without the web layer.
"""

from collections.abc import Iterable
from datetime import datetime, timedelta, timezone

from icalendar import Alarm, Calendar, Event

from .models import ScheduleItem

PRODID = "-//Syllabus Schedule Organizer//CS 222//EN"
CALENDAR_NAME = "Syllabus Deadlines"
UID_DOMAIN = "syllabus-organizer"
# Reminders fire at 9:00 AM local time, N days before the item's date.
REMINDER_HOUR = 9


def event_uid(item: ScheduleItem) -> str:
    """Stable ID so re-importing an edited item can update the same event."""
    return f"scheduleitem-{item.pk}@{UID_DOMAIN}"


def event_summary(item: ScheduleItem) -> str:
    prefix = "EXAM: " if item.type == ScheduleItem.ItemType.EXAM else ""
    return f"{prefix}{item.course.code} · {item.title}"


def build_calendar(
    items: Iterable[ScheduleItem],
    reminder_days: int | None = None,
    now: datetime | None = None,
) -> bytes:
    """Return the bytes of an .ics file with one all-day event per item."""
    stamp = now or datetime.now(timezone.utc)

    cal = Calendar()
    cal.add("prodid", PRODID)
    cal.add("version", "2.0")
    cal.add("calscale", "GREGORIAN")
    cal.add("x-wr-calname", CALENDAR_NAME)

    for item in items:
        event = Event()
        event.add("uid", event_uid(item))
        event.add("dtstamp", stamp)
        event.add("summary", event_summary(item))
        # All-day event: DTEND is exclusive, so it is the following day.
        event.add("dtstart", item.date)
        event.add("dtend", item.date + timedelta(days=1))
        event.add(
            "description",
            f"{item.get_type_display()} for {item.course.code} "
            f"({item.course.name}). Exported from Syllabus Schedule Organizer.",
        )
        # Deadlines should not mark the student as busy.
        event.add("transp", "TRANSPARENT")

        if reminder_days:
            alarm = Alarm()
            alarm.add("action", "DISPLAY")
            alarm.add("description", event_summary(item))
            alarm.add("trigger", timedelta(days=-reminder_days, hours=REMINDER_HOUR))
            event.add_component(alarm)

        cal.add_component(event)

    return cal.to_ical()
