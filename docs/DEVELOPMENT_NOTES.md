# Starter implementation notes

The initial code introduces a real Django application without claiming that
the planned syllabus parsing workflow exists yet.

## Models

- `Course`: unique short code and name.
- `ScheduleItem`: title, date, item type, course reference and completed flag.

Deleting a course cascades to its schedule items. The current interface
supports creating courses; course editing/deletion can be added later.

## Web interface

The starter implements local, unauthenticated CRUD routes for schedule items.
Mutations use POST with Django CSRF tokens. Deleting an item requires an
additional confirmation page. The dashboard sorts items by date.

## Responsibilities for follow-up work

- Document extraction: use PyMuPDF and python-docx with test fixtures.
- Parsing: turn text into structured dates and item types; preserve ambiguity.
- Review: show a preview/edit step before saving parsed results.
- Privacy: evaluate accounts, authorization, upload limits and file handling
  before introducing real academic data.

## Scope

No PDF/DOCX upload, parsing, production authentication, workload estimation,
course filters or weekly summary are included in this first commit.
