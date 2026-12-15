# Local development setup

This project is a **local-only CS 222 prototype**. It is not hardened for
deployment and does not have user accounts or authorization. Do not upload
private student syllabi or publish this app to the internet.

## Requirements

- Python 3.10+ (Python 3.12 recommended)
- Git

## Run locally

```bash
git clone https://github.com/Max71804/Cs222-Syllabus-Organize.git
cd Cs222-Syllabus-Organize
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

On Windows PowerShell use `.venv\Scripts\Activate.ps1` instead of `source`.
Visit http://127.0.0.1:8000/.

If you are reviewing the starter PR before merge, check out its feature branch
after cloning. Use `git branch -a` to see branch names.

## Current functionality

- Create and list courses
- Create, list, edit, and delete schedule items
- Mark items complete or pending
- Persist records with SQLite
- Admin models registered (admin account optional)
- Upload a PDF or DOCX syllabus for a course and view its extracted text (Docling). The first upload downloads Docling's layout models and can take a minute; the uploaded file is deleted after extraction and only the text is saved
- Find dates and deadlines in an uploaded syllabus: enter the semester dates, review what was found with a confidence level for each, and add any of them as schedule items
- Review page: edit every detected deadline in one table, check the ones to keep, and save them all at once (duplicates already on the schedule are skipped)
- Export schedule items to a calendar file (.ics) for Google Calendar, Apple Calendar, or Outlook, filtered by course, item type, and completion status, with optional reminders
- Home page at `/` that introduces the problem, how the app works, and the team; the schedule is at `/schedule/`
- Light and dark themes with a toggle in the nav bar
- Add a new course while uploading a syllabus
- Sample syllabi in `docs/sample_syllabi/` that parse cleanly. `cs357_syllabus_*.pdf` is a full three-page syllabus with 25 dates; `stat107_syllabus_*.pdf` is a short one-page version. Use the Fall 2026 files through December and the Spring 2027 files from January
- `python manage.py load_sample_data` fills the schedule with 11 courses and about 390 deadlines dated around today; it is safe to run more than once


## Run checks

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

## Next milestones (NOT yet implemented)

1. Upload PDF/DOCX syllabi and extract their text.
2. Recognize assignment/exam dates; handle ambiguous or relative dates.
3. Preview and allow users to correct parsed items before saving.
4. Add test fixtures for messy documents, empty files and corrupt inputs.
5. Add authentication and security review before any real student data.

The parser is intentionally not represented as working functionality yet.
