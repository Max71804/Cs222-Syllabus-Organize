"""Fill the schedule with a realistic semester of courses and deadlines.

Dates are set relative to today, so the workload heatmap and the "next
deadline" card always have something to show. Running it twice adds nothing
new: courses are matched by code and items by course, title and date.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from schedule.models import Course, ScheduleItem

# (days from today, title, type). Negative days are in the past.
SAMPLE = {
    ("CS 225", "Data Structures"): [
        (-34, "MP 3: Lists", "assignment"),
        (-27, "Lab: Binary trees", "assignment"),
        (-20, "Midterm 2", "exam"),
        (-13, "MP 4: Mazes", "assignment"),
        (-6, "Lab: Hash tables", "assignment"),
        (1, "MP 5: Graphs checkpoint", "assignment"),
        (3, "Quiz 5", "quiz"),
        (8, "MP 5: Graphs", "project"),
        (15, "Lab: Dijkstra", "assignment"),
        (22, "Final exam", "exam"),
    ],
    ("PHYS 212", "University Physics: Electricity and Magnetism"): [
        (-30, "Hour exam 2", "exam"),
        (-23, "Lab report 5", "assignment"),
        (-16, "Homework 9", "assignment"),
        (-9, "Lab report 6", "assignment"),
        (-2, "Homework 10", "assignment"),
        (2, "Prelecture checkpoint 22", "quiz"),
        (5, "Homework 11", "assignment"),
        (8, "Hour exam 3", "exam"),
        (12, "Lab report 7", "assignment"),
        (24, "Final exam", "exam"),
    ],
    ("ECON 102", "Microeconomic Principles"): [
        (-28, "Problem set 4", "assignment"),
        (-21, "Midterm 2", "exam"),
        (-7, "Problem set 5", "assignment"),
        (4, "Quiz 6", "quiz"),
        (10, "Problem set 6", "assignment"),
        (17, "Policy memo", "assignment"),
        (25, "Final exam", "exam"),
    ],
    ("RHET 105", "Writing and Research"): [
        (-32, "Annotated bibliography", "assignment"),
        (-18, "Research paper draft", "assignment"),
        (-11, "Peer review", "assignment"),
        (3, "Research paper final", "project"),
        (11, "Reflection essay", "assignment"),
        (18, "Portfolio", "project"),
    ],
    ("CS 222", "Software Design Lab"): [
        (-24, "Weekly team report 9", "assignment"),
        (-10, "Weekly team report 11", "assignment"),
        (1, "Code review 4", "assignment"),
        (9, "Final demo", "project"),
        (14, "Individual reflection", "assignment"),
    ],
    ("MATH 241", "Calculus III"): [
        (-15, "Homework 10", "assignment"),
        (-8, "Quiz 8", "quiz"),
        (6, "Homework 13", "assignment"),
        (13, "Quiz 10", "quiz"),
    ],
}


# Extra one-off items for courses that only appear in WEEKLY below.
SAMPLE.update(
    {
        ("STAT 107", "Data Science Discovery"): [
            (-26, "Project 2: Exploring a dataset", "project"),
            (7, "Project 3: Final analysis", "project"),
        ],
        ("CS 173", "Discrete Structures"): [
            (-36, "Examlet 4", "exam"),
            (-22, "Examlet 5", "exam"),
            (-8, "Examlet 6", "exam"),
            (6, "Examlet 7", "exam"),
            (23, "Final exam", "exam"),
        ],
        ("CHEM 102", "General Chemistry I"): [
            (-33, "Hour exam 2", "exam"),
            (-5, "Hour exam 3", "exam"),
            (21, "Final exam", "exam"),
        ],
        ("PSYC 100", "Introduction to Psychology"): [
            (-29, "Exam 2", "exam"),
            (-12, "Research participation, part 1", "other"),
            (2, "Exam 3", "exam"),
            (16, "Research participation, part 2", "other"),
            (26, "Final exam", "exam"),
        ],
        ("HIST 172", "United States History since 1877"): [
            (-31, "Primary source essay", "assignment"),
            (-14, "Midterm", "exam"),
            (9, "Research paper", "project"),
            (24, "Final exam", "exam"),
        ],
    }
)

# Recurring work: (course code, title, type, weekday, every N weeks, first number).
# Weekday 0 is Monday. Each series runs from 12 weeks ago to 4 weeks ahead.
WEEKLY = [
    ("CS 225", "Lecture quiz {n}", "quiz", 1, 1, 3),
    ("CS 225", "Lab {n}", "assignment", 4, 1, 3),
    ("PHYS 212", "Homework {n}", "assignment", 1, 1, 2),
    ("PHYS 212", "Discussion quiz {n}", "quiz", 3, 1, 2),
    ("PHYS 212", "Lab {n}", "assignment", 2, 2, 2),
    ("ECON 102", "Reading quiz {n}", "quiz", 0, 1, 3),
    ("ECON 102", "Problem set {n}", "assignment", 3, 2, 2),
    ("RHET 105", "Reading response {n}", "assignment", 0, 1, 3),
    ("CS 222", "Weekly team meeting {n}", "class", 2, 1, 3),
    ("CS 222", "Weekly team report {n}", "assignment", 4, 1, 3),
    ("MATH 241", "Homework {n}", "assignment", 2, 1, 2),
    ("MATH 241", "Discussion quiz {n}", "quiz", 3, 2, 2),
    ("STAT 107", "Lab {n}", "assignment", 1, 1, 3),
    ("STAT 107", "Homework {n}", "assignment", 4, 2, 2),
    ("CS 173", "Homework {n}", "assignment", 3, 1, 3),
    ("CS 173", "Reading quiz {n}", "quiz", 0, 1, 3),
    ("CHEM 102", "Online homework {n}", "assignment", 1, 1, 3),
    ("CHEM 102", "Lab report {n}", "assignment", 3, 2, 2),
    ("CHEM 102", "Lecture quiz {n}", "quiz", 4, 1, 3),
    ("PSYC 100", "Chapter quiz {n}", "quiz", 2, 1, 3),
    ("HIST 172", "Discussion post {n}", "assignment", 0, 1, 3),
    ("HIST 172", "Reading quiz {n}", "quiz", 3, 2, 2),
]
WEEKS_BACK = 12
WEEKS_AHEAD = 4


def on_a_weekday(day):
    """Move Saturday and Sunday dates to the following Monday."""
    return day + timedelta(days={5: 2, 6: 1}.get(day.weekday(), 0))


def rows(today):
    """Yield (course code, course name, date, title, type) for every sample item."""
    names = {code: name for code, name in SAMPLE}
    for (code, name), one_offs in SAMPLE.items():
        for offset, title, item_type in one_offs:
            day = on_a_weekday(today + timedelta(days=offset))
            yield code, name, day, title, item_type

    monday = today - timedelta(days=today.weekday())
    for code, title, item_type, weekday, every, first in WEEKLY:
        number = first
        for week in range(-WEEKS_BACK, WEEKS_AHEAD + 1, every):
            day = monday + timedelta(weeks=week, days=weekday)
            yield code, names[code], day, title.format(n=number), item_type
            number += 1


class Command(BaseCommand):
    help = "Add sample courses and schedule items, dated around today."

    def handle(self, *args, **options):
        today = timezone.localdate()
        courses = {}
        new_courses = new_items = 0
        for code, name, day, title, item_type in rows(today):
            if code not in courses:
                courses[code], created = Course.objects.get_or_create(
                    code=code, defaults={"name": name}
                )
                new_courses += created
            _, created = ScheduleItem.objects.get_or_create(
                course=courses[code],
                title=title,
                date=day,
                defaults={"type": item_type, "completed": day < today},
            )
            new_items += created
        self.stdout.write(
            self.style.SUCCESS(
                f"Added {new_courses} courses and {new_items} schedule items."
            )
        )
