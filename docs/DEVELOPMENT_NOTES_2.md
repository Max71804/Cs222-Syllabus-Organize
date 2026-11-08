# Syllabus Text Extraction Implementation Notes

The updated code introduces native file handling and layout-aware text extraction to the project, completing the foundational step for document intake. This implementation is not final, as it is being decided whether Docling or PyMuPDF will be used for text extraction.

## Infrastructure & Dependencies

- `docling`: added to the project's root requirements file.
- Model Caching: added rule exclusions to the local `.gitignore` to prevent committing heavy transformer weights.

Initializing the extraction pipeline automatically fetches layout analysis models locally. Processing runs synchronously within the execution thread relative to the script's directory.

## Directory Layout

The extraction process isolates its file processing pipeline into dedicated storage hubs inside the application layer:

- `schedules/input_files/`: target directory for raw incoming document uploads.
- `schedules/output_text/`: destination directory for processed, structural outputs.

Both directories are excluded from version control to maintain a clean repository footprint.

## Extraction Tool Evaluation & Decisions

During architectural planning, both **PyMuPDF** and **Docling** were evaluated for the text extraction layer.

- **PyMuPDF Pros & Cons:** While PyMuPDF offers blazing-fast execution speeds (milliseconds per page) and a negligible CPU/memory footprint, it relies entirely on raw programmatic text scraping. It strips out structural boundaries, frequently misaligns multi-column reading lists, and reads calendar grids out of order.
- **Docling Pros & Cons:** Docling uses local layout-aware vision AI models to understand document topology. While it introduces a larger infrastructure footprint and slower processing speeds (1–3 seconds per page), it successfully preserves table hierarchies, section nesting, and multi-column forms.

### Why Docling Was Chosen

Syllabi are fundamentally visual documents that rely heavily on dense multi-column calendars, tables, and nested grading breakdowns to communicate dates and weights. PyMuPDF destroys this spatial geometry, creating a corrupted stream of text that triggers high downstream hallucination rates in parsing engines and LLMs. **Docling was selected because structural layout accuracy is critical for downstream deadline extraction, justifying the added processing time.**

## Extraction Pipeline

The engine processes files by reading direct scripts relative to their disk boundaries. It enforces strict filtering constraints:

- Format support: natively parses `.pdf` and `.docx` files using layout-aware vision parsing.
- Legacy handling: explicitly ignores outdated `.doc` formats, requiring manual up-conversion.
- Output formatting: writes text structures out as standard UTF-8 Markdown (`.md`) files, preserving layout matrices, nested grading weights, and weekly syllabus grids.

## Responsibilities for Follow-up Work

- Async tasks: offload the synchronous extraction loop to a background task queue (e.g., Celery) to avoid blocking runtime threads on concurrent executions.
- Parsing layer: route the structured Markdown output to an LLM ingestion pipeline or regex engine to interpret assignment deadlines and item types.
- UI Integration: transition the command-line entry point into a Django file upload field utilizing secure file-system storage mechanisms.
- Extraction cleanup: execute post-processing deletion routines to automatically purge raw document artifacts from disk storage once extraction finishes.

## Scope

No production task queuing, downstream LLM orchestration, structured schedule generation, web-based upload fields, or automated file cleanup routines are included in this commit.
