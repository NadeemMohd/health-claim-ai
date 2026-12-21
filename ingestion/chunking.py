"""PDF text extraction and clause-aware chunking for customer handbooks (no Azure dependencies, unit-testable)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import List

from pypdf import PdfReader

# A clause starts at the beginning of a line: "HE-4.2 Diabetes. We do not cover ..."
CLAUSE_RE = re.compile(r"(?m)^(?P<id>[A-Z]{2,4}-\d+\.\d+)\s+(?P<title>[A-Z][^.\n]{2,80})\.\s")
SECTION_RE = re.compile(r"(?m)^(?P<title>Section\s+\d+\s*:\s*[^\n]+)$")


@dataclass
class Chunk:
    clause_id: str
    clause_title: str
    section_title: str
    content: str
    page_number: int


def extract_pages(pdf_path: Path) -> List[str]:
    reader = PdfReader(str(pdf_path))
    return [(page.extract_text() or "") for page in reader.pages]


def _page_for_offset(page_starts: List[int], offset: int) -> int:
    page = 1
    for i, start in enumerate(page_starts):
        if offset >= start:
            page = i + 1
    return page


def chunk_handbook(pages: List[str], fallback_size: int = 1200, overlap: int = 200) -> List[Chunk]:
    """Split a handbook into one chunk per clause. Falls back to fixed-size windows if no clause IDs exist."""
    full, page_starts = "", []
    for text in pages:
        page_starts.append(len(full))
        full += text.rstrip() + "\n"

    sections = [(m.start(), m.group("title").strip()) for m in SECTION_RE.finditer(full)]
    clauses = list(CLAUSE_RE.finditer(full))

    def section_at(offset: int) -> str:
        current = ""
        for start, title in sections:
            if start <= offset:
                current = title
        return current

    chunks: List[Chunk] = []
    if clauses:
        for i, m in enumerate(clauses):
            end = clauses[i + 1].start() if i + 1 < len(clauses) else len(full)
            body = full[m.start():end]
            # Drop any section heading that sits between this clause and the next.
            body = SECTION_RE.sub("", body)
            body = re.sub(r"\s+", " ", body).strip()
            chunks.append(Chunk(
                clause_id=m.group("id"),
                clause_title=m.group("title").strip(),
                section_title=section_at(m.start()),
                content=body,
                page_number=_page_for_offset(page_starts, m.start()),
            ))
        return chunks

    # Fallback: fixed-size windows with overlap (for documents without clause numbering).
    text = re.sub(r"\s+", " ", full).strip()
    step = max(1, fallback_size - overlap)
    for n, start in enumerate(range(0, len(text), step)):
        piece = text[start:start + fallback_size]
        chunks.append(Chunk(f"CHUNK-{n + 1:03d}", "", "", piece, 1))
    return chunks
