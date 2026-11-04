# Architecture

This document describes the proposed structure of the Syllabus Schedule Organizer. It builds on the workflow in [`syll_schema.mmd`](../syll_schema.mmd) and the stack in the [README](../README.md). It is a plan, not a description of finished code.

## 1. System components

```mermaid
flowchart LR
    subgraph Browser
        UI[HTML / CSS / JS pages]
    end

    subgraph Django["Django project"]
        direction TB
        URLS[urls.py] --> VIEWS[views.py]
        VIEWS --> FORMS[forms.py<br/>upload + item edit forms]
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

## 2. Data model

```mermaid
erDiagram
    COURSE ||--o{ SCHEDULE_ITEM : has
    COURSE {
        int id PK
        string code "e.g. CS 222"
        string name
        string semester "e.g. Fall 2026"
    }
    SCHEDULE_ITEM {
        int id PK
        int course_id FK
        string title
        date date
        time time "optional"
        string type "lecture, homework, quiz, exam, project, other"
        bool completed
        bool from_parser "true if extracted, false if added by hand"
    }
```

`from_parser` lets the UI mark items that came from automatic extraction so students know to double-check them.

## 3. Upload and review flow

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

## 4. Proposed URL routes

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/` | Schedule page: all items, sorted by date |
| GET | `/?course=<id>` | Schedule filtered by course (stretch goal) |
| GET, POST | `/upload/` | Upload a syllabus |
| GET, POST | `/review/` | Confirm or fix extracted items before saving |
| GET, POST | `/items/new/` | Add an item by hand |
| GET, POST | `/items/<id>/edit/` | Edit an item |
| POST | `/items/<id>/delete/` | Delete an item |
| POST | `/items/<id>/toggle/` | Mark an item complete or not complete |
| GET | `/week/` | Weekly summary (stretch goal) |

## 5. Proposed folder layout

```text
Cs222-Syllabus-Organize/
├── manage.py
├── syllabus_organizer/      # Django project settings
│   ├── settings.py
│   └── urls.py
├── schedule/                # main Django app
│   ├── models.py
│   ├── views.py
│   ├── forms.py
│   ├── urls.py
│   ├── templates/schedule/
│   └── parsing/
│       ├── extractors.py
│       └── date_finder.py
├── tests/
│   ├── fixtures/            # sample syllabi (PDF, DOCX, empty, corrupt)
│   ├── test_parsing.py
│   ├── test_models.py
│   └── test_views.py
└── docs/
```

Keeping parsing in its own `parsing/` package means it can be tested with pytest without starting the web server or touching the database.
