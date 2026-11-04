# Syllabus Schedule Organizer

**CS 222 — Software Design Project**  
**Team:** Max Situ, Mihir Dharmadhikari, and Sriram Natarajan  
**Status:** Early development — Django starter added; syllabus parsing is planned

## Overview

At the start of each semester, students must review multiple course syllabi to find class meeting times, assignment deadlines, exam dates, and other important information. Manually collecting and tracking these details is time-consuming and makes it easy to miss deadlines.

**Syllabus Schedule Organizer** is a proposed web application that will extract scheduling information from uploaded course syllabi and organize it in one editable schedule. Students will be able to review, correct, and track their academic commitments across courses.

## Planned Features

### Core (MVP)

- **Syllabus upload and parsing:** Extract meeting times, assignment deadlines, and exam or assessment dates from PDF and DOCX syllabi.
- **Schedule management:** Add, edit, and delete schedule items manually, including their dates.
- **Completion tracking:** Mark assignments and other items as complete.
- **Unified schedule:** View saved items from multiple courses in a web interface.

### Stretch Goals

- **Weekly summary:** See everything due during the current week across courses.
- **Course filtering:** Display schedule items for a selected course.
- **Workload estimator:** Calculate a rough weekly workload score using item types (for example, exams weighted higher than quizzes and homework).

These features are goals from the project proposal, not claims of completed functionality.

## Proposed Technology Stack

| Layer | Technology | Purpose |
| --- | --- | --- |
| Backend | Python, Django | Application logic, models, and web views |
| Frontend | HTML, CSS, JavaScript | Schedule display and editing interface |
| Database | SQLite | Store courses and schedule items |
| PDF extraction | PyMuPDF (or pdfplumber) | Extract syllabus text from PDFs |
| DOCX extraction | python-docx | Extract text from Word documents |
| Date parsing | python-dateutil / dateparser, regex | Recognize and normalize dates and deadlines |
| Testing | pytest | Unit and integration testing |
| Code quality | Black, Ruff, PEP 8 | Formatting and linting |

## Planned Application Workflow

```text
Upload syllabus (PDF or DOCX)
             |
             v
     Extract document text
       /             \
   PDF parser      DOCX parser
       \             /
             v
   Identify dates and items
             |
             v
  Preview and review results
             |
             v
  Save structured schedule items
        in SQLite
             |
             v
   View schedule in Django UI
             |
             v
   Add / edit / delete / complete
             |
             v
      Persist changes
```

See [docs/architecture.md](docs/architecture.md) for component, data model, request flow, and URL route diagrams.

The proposed data model includes **Course** and **ScheduleItem**, with schedule-item fields such as title, date, type, course, and completion status. The parser will aim to return structured records containing `title`, `date`, `type`, and `course`.

## Development Roadmap

| Week | Planned milestone |
| --- | --- |
| 1 | Set up repository, Django scaffold, schema, and sample syllabi |
| 2 | Implement PDF and DOCX text extraction |
| 3 | Extract and normalize assignment and assessment dates |
| 4 | Create Django models and SQLite database operations |
| 5 | Build schedule display page |
| 6 | Add manual entry, editing, deletion, and completion tracking |
| 7 | Integrate upload, parsing, review, and database storage |
| 8 | Test edge cases, handle errors, and polish the UI |
| 9 | Implement one or two stretch features if time permits |
| 10 | Finalize documentation, demo, and presentation |

## Testing and Collaboration

We plan to use **pytest** for parser, model, schedule-management, and integration tests. Test syllabi will vary in document formatting and date conventions, including relative dates. Integration tests will check that extracted items are correctly displayed and stored. We will also test invalid file types, empty documents, and corrupt PDFs.

Python code will follow **PEP 8**, with **Black** for formatting and **Ruff** for linting. Meaningful changes will go through GitHub pull requests, testing, and peer review.

All team members will contribute to testing, documentation, and the final presentation. Specific ownership of frontend/parsing/assignment management versus backend/database/conflict detection, along with Sriram's role, will be finalized during project planning.

## Risks and Considerations

- **Privacy and security:** Student academic data requires careful handling. Before using real student data, the team must assess appropriate authentication, authorization, transport security, data minimization, and other safeguards. These protections are not yet implemented or verified.
- **Parsing accuracy:** Syllabi use inconsistent formats, and ambiguous dates may require student review before saving.
- **Scope and capacity:** The MVP will remain focused on reliable extraction and schedule management; stretch features may be deferred if necessary.

## Getting Started

A local Django starter application is now available, including course and
schedule-item management backed by SQLite. The PDF/DOCX upload and automatic
syllabus parsing pipeline are **not implemented yet**.

For full setup and scope details, see [docs/SETUP.md](docs/SETUP.md).

```bash
git clone https://github.com/Max71804/Cs222-Syllabus-Organize.git
cd Cs222-Syllabus-Organize
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000/ and add a course first, then create schedule items.
Run tests with `python manage.py test`.

**Important:** This is a local-only class project prototype. The application
does not yet have user authentication or secure document handling. Do not
upload private academic data or deploy it publicly.

## Authors

- **Max Situ**
- **Mihir Dharmadhikari**
- **Sriram Natarajan**

Developed as a CS 222 course project.
