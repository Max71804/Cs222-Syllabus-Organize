"""Find dates and deadlines in syllabus text.

Syllabi usually write dates without a year ("Oct 5") and sometimes in a form
with two possible readings ("5/1" is May 1 in the US but January 5 in
day-first countries). Instead of letting a date library guess silently, this
module lists every possible reading of a date, filters them with what we know,
and reports how confident it is:

1. The date must be real (no Feb 30).
2. It must fall inside the semester window, which also decides the year.
3. If a weekday is written ("Mon 10/5"), the date must fall on that weekday.
4. For numeric dates, the order used elsewhere in the document breaks ties.

Pure Python with no Django imports, so it can be tested on its own.
"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum


class Confidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NEEDS_INPUT = "needs_input"


class Reason(str, Enum):
    AMBIGUOUS_ORDER = "Could be read as month/day or day/month."
    ORDER_CONFLICT = "This syllabus mixes month/day and day/month dates."
    WEEKDAY_MISMATCH = (
        "The weekday doesn't match this date. The syllabus may be from a "
        "previous year."
    )
    OUTSIDE_TERM = "This date falls outside the semester."


class Order(Enum):
    MDY = "month/day"
    DMY = "day/month"
    UNKNOWN = "unknown"
    CONFLICT = "conflict"


@dataclass(frozen=True)
class TermWindow:
    """Semester dates. Detected dates must fall inside, with some slack."""

    start: date
    end: date
    slack_before: timedelta = timedelta(days=14)
    slack_after: timedelta = timedelta(days=7)

    def __post_init__(self):
        if self.end < self.start:
            raise ValueError("The semester must end after it starts.")

    @property
    def years(self):
        return range(self.start.year, self.end.year + 1)

    def contains(self, day: date) -> bool:
        return self.start - self.slack_before <= day <= self.end + self.slack_after


@dataclass
class DetectedItem:
    title: str
    date: date | None
    type: str
    raw: str
    confidence: Confidence
    reason: Reason | None = None
    alternatives: list[date] = field(default_factory=list)


MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}  # fmt: skip
WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}

_WEEKDAY = r"(?:(?P<weekday>mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+)?"
_MONTH_NAME = (
    r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|"
    r"july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|"
    r"dec(?:ember)?)\.?"
)
_NAMED = (
    _MONTH_NAME + r"\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?\b"
    r"(?:,?\s+(?P<year>\d{4})\b)?"
)
# Numeric dates use slashes only. Dashes and dots are too often times
# ("2-3 PM"), ranges, or section numbers ("10.5").
_NUMERIC = r"(?P<a>\d{1,2})/(?P<b>\d{1,2})(?:/(?P<nyear>\d{2}|\d{4}))?\b"
_ISO = r"(?P<iyear>\d{4})-(?P<imonth>\d{2})-(?P<iday>\d{2})\b"

DATE_PATTERN = re.compile(rf"\b{_WEEKDAY}(?:{_ISO}|{_NAMED}|{_NUMERIC})", re.IGNORECASE)
WEEK_LABEL = re.compile(
    r"\bweek\s+\d{1,2}\s*:?\s*$|^\s*week\s+\d{1,2}\b", re.IGNORECASE
)

TYPE_KEYWORDS = [
    ("exam", r"\b(?:exams?|midterms?|finals?|tests?)\b"),
    ("quiz", r"\bquiz(?:zes)?\b"),
    (
        "assignment",
        (
            r"\b(?:homework|hw\s*\d*|assignments?|projects?|essays?|papers?"
            r"|labs?|due|reports?|presentations?|mp\s*\d*)\b"
        ),
    ),
    ("class", r"\b(?:lectures?|class(?:es)?|no class|discussion)\b"),
]

MAX_TITLE_LENGTH = 80


def detect_deadlines(text: str, term: TermWindow) -> list[DetectedItem]:
    """Return every date found in the text, in the order they appear."""
    matches = list(DATE_PATTERN.finditer(text))
    order = _document_order(matches)

    items = []
    for index, match in enumerate(matches):
        next_start = (
            matches[index + 1].start() if index + 1 < len(matches) else len(text)
        )
        previous_end = matches[index - 1].end() if index > 0 else 0
        title = _title_for(text, match, previous_end, next_start)
        day, confidence, reason, alternatives = _resolve(match, term, order)
        items.append(
            DetectedItem(
                title=title,
                date=day,
                type=classify(title),
                raw=match.group(0).strip(),
                confidence=confidence,
                reason=reason,
                alternatives=alternatives,
            )
        )
    return items


def classify(title: str) -> str:
    """Guess a ScheduleItem type from words in the title."""
    for item_type, pattern in TYPE_KEYWORDS:
        if re.search(pattern, title, re.IGNORECASE):
            return item_type
    return "other"


def _document_order(matches) -> Order:
    """Find whether numeric dates in this document are month- or day-first.

    "5/13" can only be month-first and "13/5" can only be day-first. Dates
    like "5/1" give no evidence either way.
    """
    month_first = day_first = False
    for match in matches:
        if match.group("a"):
            a, b = int(match.group("a")), int(match.group("b"))
            month_first |= b > 12 and a <= 12
            day_first |= a > 12 and b <= 12
    if month_first and day_first:
        return Order.CONFLICT
    if month_first:
        return Order.MDY
    if day_first:
        return Order.DMY
    return Order.UNKNOWN


def _candidates(match, term: TermWindow) -> list[tuple[date, Order | None]]:
    """List every real calendar date this match could mean."""
    if match.group("iyear"):
        parts = [
            (
                int(match.group("imonth")),
                int(match.group("iday")),
                [int(match.group("iyear"))],
                None,
            )
        ]
    elif match.group("month"):
        year = match.group("year")
        parts = [
            (
                MONTHS[match.group("month")[:3].lower()],
                int(match.group("day")),
                [int(year)] if year else list(term.years),
                None,
            )
        ]
    else:
        a, b = int(match.group("a")), int(match.group("b"))
        year = match.group("nyear")
        if year:
            years = [int(year) + 2000 if len(year) == 2 else int(year)]
        else:
            years = list(term.years)
        parts = [(a, b, years, Order.MDY), (b, a, years, Order.DMY)]

    found = []
    for month, day, years, order in parts:
        for year in years:
            try:
                candidate = date(year, month, day)
            except ValueError:
                continue
            if (candidate, order) not in found:
                found.append((candidate, order))
    return found


def _resolve(match, term: TermWindow, order: Order):
    """Pick a date for one match and say how sure we are."""
    candidates = _candidates(match, term)
    in_term = [c for c in candidates if term.contains(c[0])]

    weekday = match.group("weekday")
    if weekday:
        wanted = WEEKDAYS[weekday[:3].lower()]
        matching_weekday = [c for c in in_term if c[0].weekday() == wanted]
        if in_term and not matching_weekday:
            return None, Confidence.LOW, Reason.WEEKDAY_MISMATCH, _dates(in_term)
        in_term = matching_weekday

    if not in_term:
        return None, Confidence.NEEDS_INPUT, Reason.OUTSIDE_TERM, _dates(candidates)

    if len(in_term) == 1:
        confidence = Confidence.HIGH if weekday else Confidence.MEDIUM
        if order is Order.CONFLICT and in_term[0][1] is not None:
            return in_term[0][0], Confidence.LOW, Reason.ORDER_CONFLICT, []
        return in_term[0][0], confidence, None, []

    # Several readings fit the semester. Prefer the document's own order.
    preferred = order if order in (Order.MDY, Order.DMY) else Order.MDY
    chosen = next((c for c in in_term if c[1] is preferred), in_term[0])
    others = [c[0] for c in in_term if c is not chosen]
    if order in (Order.MDY, Order.DMY):
        return chosen[0], Confidence.MEDIUM, None, others
    reason = Reason.ORDER_CONFLICT if order is Order.CONFLICT else None
    return chosen[0], Confidence.LOW, reason or Reason.AMBIGUOUS_ORDER, others


def _dates(candidates) -> list[date]:
    return sorted({c[0] for c in candidates})


def _title_for(text: str, match, previous_end: int, next_start: int) -> str:
    """Describe a date using the words around it.

    Syllabi usually put the date first ("Oct 5  Midterm 1"), so use the text
    after the date, up to the next date or line break. Fall back to the text
    before the date ("Midterm 1: Oct 5") when nothing useful follows.
    """
    after = text[match.end() : next_start].split("\n", 1)[0]
    after = _clean(WEEK_LABEL.sub("", _clean(after)))
    if _has_words(after):
        return _shorten(after)

    before = text[previous_end : match.start()].rsplit("\n", 1)[-1]
    before = _clean(WEEK_LABEL.sub("", _clean(before)))
    if _has_words(before):
        return _shorten(before)
    return "Untitled item"


def _clean(fragment: str) -> str:
    fragment = re.sub(r"[|*#_`]+", " ", fragment)  # Markdown table/format marks
    fragment = re.sub(r"\s+", " ", fragment).strip(" :-–—,;.(")
    # Drop a closing parenthesis only if it has no opening partner,
    # e.g. "Midterm 2 (Nov 4)" leaves "Midterm 2" plus a stray ")".
    while fragment.endswith(")") and fragment.count(")") > fragment.count("("):
        fragment = fragment[:-1].rstrip(" :-–—,;.")
    while fragment.startswith(")"):
        fragment = fragment[1:].lstrip(" :-–—,;.")
    return fragment


def _has_words(fragment: str) -> bool:
    return bool(re.search(r"[A-Za-z]{2,}", fragment))


def _shorten(fragment: str) -> str:
    if len(fragment) <= MAX_TITLE_LENGTH:
        return fragment
    cut = fragment[:MAX_TITLE_LENGTH].rsplit(" ", 1)[0]
    return cut + "…"


def guess_term(today: date) -> TermWindow:
    """A default semester window based on when the syllabus was uploaded.

    Students can change it on the page. Uploads from July to December default
    to fall; January to June default to spring.
    """
    if today.month >= 7:
        return TermWindow(date(today.year, 8, 20), date(today.year, 12, 20))
    return TermWindow(date(today.year, 1, 10), date(today.year, 5, 20))
