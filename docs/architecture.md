# Architecture

This document describes the proposed structure of the Syllabus Schedule Organizer. It builds on the workflow in [`syll_schema.mmd`](../syll_schema.mmd) and the stack in the [README](../README.md). Sections marked **(built)** match the current Django starter in `schedule/`; sections marked **(planned)** describe parsing work that is not implemented yet.

## 1. System components

```mermaid
flowchart LR
    subgraph Browser
        UI[HTML / CSS / JS pages]
    end

    subgraph Django["Django project"]
        direction TB
        URLS[urls.py] --> VIEWS[views.py]
        VIEWS --> FORMS[forms.py<br/>course + item forms]
        VIEWS --> SVC[parsing/ service]
        VIEWS --> MODELS[models.py<br/>Course, ScheduleItem]
        SVC --> EXT[extractors<br/>pdf.py / docx.py]
        SVC --> DATES[date_finder.py<br/>regex + dateparser]
    end

    DB[(SQLite)]
    FILES[[Uploaded file<br/>temp storage]]

    UI -- HTTP request --> URLS
    VIEWS -- rendered templates --> UI
    MODELS <--> DB
    EXT -- reads --> FILES
```

| Component | Responsibility |
| --- | --- |
| `views.py` | Handles upload, review, schedule list, and add/edit/delete/complete actions |
| `parsing/extractors` | Turns a PDF (PyMuPDF) or DOCX (python-docx) file into plain text |
| `parsing/date_finder.py` | Finds dates and labels in the text and returns `{title, date, type, course}` records |
| `models.py` | Defines the database tables and how they relate |
| Templates | Upload page, review/preview page, schedule page |

## 2. Data model (built)

```mermaid
erDiagram
    COURSE ||--o{ SCHEDULE_ITEM : "schedule_items"
    COURSE {
        int id PK
        string code "unique, e.g. CS 222"
        string name
    }
    SCHEDULE_ITEM {
        int id PK
        int course_id FK "on delete: cascade"
        string title
        date date
        string type "assignment, exam, quiz, class, other"
        bool completed "default false"
    }
```

Courses are ordered by `code`; schedule items by `date`, then `id`. Deleting a course deletes its items.

Possible future fields once parsing lands: an optional `time`, and a `from_parser` flag so the UI can mark auto-extracted items for a second look.

## 3. Upload and review flow (planned)

```mermaid
sequenceDiagram
    actor S as Student
    participant V as Django view
    participant P as Parser service
    participant DB as SQLite

    S->>V: POST /upload (syllabus file, course)
    V->>V: Validate file type and size
    alt invalid or empty file
        V-->>S: Show error message
    else valid file
        V->>P: extract_text(file)
        P->>P: find_items(text)
        P-->>V: list of {title, date, type}
        V-->>S: Review page (editable table)
        S->>V: POST /review (confirmed items)
        V->>DB: INSERT ScheduleItem rows
        V-->>S: Redirect to /schedule
    end
```

Nothing is saved until the student confirms the review page. This keeps parser mistakes out of the database.

## 4. URL routes

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| GET | `/` | Dashboard: all items sorted by date | built |
| GET, POST | `/courses/add/` | Add a course | built |
| GET, POST | `/items/add/` | Add an item by hand | built |
| GET, POST | `/items/<id>/edit/` | Edit an item | built |
| GET, POST | `/items/<id>/delete/` | Confirm and delete an item | built |
| POST | `/items/<id>/toggle/` | Mark an item complete or not complete | built |
| GET, POST | `/upload/` | Upload a syllabus | planned |
| GET, POST | `/review/` | Confirm or fix extracted items before saving | planned |
| GET | `/?course=<id>` | Filter by course | stretch |
| GET | `/week/` | Weekly summary | stretch |

## 5. Folder layout

```text
Cs222-Syllabus-Organize/
├── manage.py
├── config/                  # Django project settings and root urls   (built)
├── schedule/                # main Django app                         (built)
│   ├── models.py            # Course, ScheduleItem
│   ├── views.py, forms.py, urls.py, tests.py
│   ├── templates/schedule/  # base, dashboard, form, confirm_delete
│   └── parsing/             # extractors.py, date_finder.py           (planned)
├── tests/fixtures/          # sample syllabi: PDF, DOCX, empty, corrupt (planned)
└── docs/
```

Keeping parsing in its own `parsing/` package means it can be tested with pytest without starting the web server or touching the database.
