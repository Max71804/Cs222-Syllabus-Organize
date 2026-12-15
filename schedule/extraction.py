"""Turn an uploaded syllabus file into text using Docling.

This wraps the same Docling DocumentConverter used by schedule/parser.py, but
works on a single uploaded file instead of a folder. The upload is written to a
temporary file only for the length of the conversion and is always deleted.
"""

import logging
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = (".pdf", ".docx")

_converter = None


class ExtractionError(Exception):
    """Raised when a syllabus cannot be turned into text."""


def _get_converter():
    """Create the Docling converter once and reuse it.

    Creating it loads layout models (and downloads them on first use), so it is
    slow. Docling is imported here rather than at module level so the rest of
    the app, and its tests, work without Docling installed.
    """
    global _converter
    if _converter is None:
        try:
            from docling.document_converter import DocumentConverter
        except ImportError as exc:
            raise ExtractionError(
                "Text extraction is not installed. Run "
                "`pip install -r requirements.txt` and try again."
            ) from exc
        _converter = DocumentConverter()
    return _converter


def extract_text(uploaded_file) -> str:
    """Return the syllabus text as Markdown.

    Raises ExtractionError if the file type is unsupported, the conversion
    fails, or the document has no readable text.
    """
    suffix = Path(uploaded_file.name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise ExtractionError("Only PDF and DOCX files are supported.")

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir) / f"upload{suffix}"
        with tmp_path.open("wb") as tmp_file:
            for chunk in uploaded_file.chunks():
                tmp_file.write(chunk)

        try:
            result = _get_converter().convert(tmp_path)
            text = result.document.export_to_markdown()
        except ExtractionError:
            raise
        except Exception as exc:
            logger.exception("Docling failed on %s", uploaded_file.name)
            raise ExtractionError(
                "We couldn't read this file. It may be damaged or password "
                "protected."
            ) from exc

    if not text.strip():
        raise ExtractionError(
            "No text was found in this file. If it is a scanned image, try a "
            "version with selectable text."
        )
    return text
