"""PDF text extraction for GP letters."""
from __future__ import annotations

import io
import re
from typing import Tuple

from pypdf import PdfReader


def pdf_to_text(data: bytes) -> Tuple[str, int]:
    """Return (text, page_count). Digital PDFs only - scanned letters need OCR
    (Azure AI Document Intelligence 'prebuilt-read'), which is the recommended production upgrade."""
    reader = PdfReader(io.BytesIO(data))
    pages = [(p.extract_text() or "") for p in reader.pages]
    text = "\n".join(pages)
    text = re.sub(r"[ \t]+", " ", text).strip()
    return text, len(pages)
