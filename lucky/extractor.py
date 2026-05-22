"""PDF / PPTX 문서에서 텍스트와 메타데이터를 추출한다.

기준 초안의 T1~T5, M1~M4 신호를 채집하여 ExtractedDoc 으로 묶어 반환한다.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable

import pdfplumber
from pptx import Presentation
from pptx.util import Emu


HEADING_RE = re.compile(
    r"^\s*(?:목\s*차|차\s*례|Contents?|Agenda|Index|Outline|Table\s+of\s+Contents)\s*$",
    re.IGNORECASE,
)
WHITESPACE_RE = re.compile(r"\s+")


# 사내 OCR 엔진을 주입하기 위한 훅. (path, page_index_0based) -> page_text
_OCR_ADAPTER: "callable | None" = None


def set_ocr_adapter(fn) -> None:
    """텍스트 추출이 빈 페이지에 대해 호출될 OCR 어댑터를 등록한다."""
    global _OCR_ADAPTER
    _OCR_ADAPTER = fn


@dataclass
class ExtractedDoc:
    path: Path
    title: str = ""
    cover_text: str = ""
    headings: list[str] = field(default_factory=list)
    toc_text: str = ""
    body_text: str = ""
    repeated_text: str = ""
    filename_tokens: str = ""
    meta_title: str = ""
    meta_author: str = ""
    meta_created_quarter: str = ""
    page_count: int = 0

    def signals(self) -> dict[str, str]:
        return {
            "T1_cover": self.cover_text,
            "T2_heading": " ".join(self.headings),
            "T3_toc": self.toc_text,
            "T4_body": self.body_text,
            "T5_repeated": self.repeated_text,
            "M1_filename": self.filename_tokens,
            "M2_meta_title": self.meta_title,
            "M3_meta_author": self.meta_author,
            "M4_meta_quarter": self.meta_created_quarter,
        }


def _norm(text: str) -> str:
    return WHITESPACE_RE.sub(" ", (text or "").strip())


def _filename_tokens(path: Path) -> str:
    stem = path.stem
    parts = re.split(r"[_\-\s\.\(\)\[\]]+", stem)
    return " ".join(p for p in parts if p and not p.isdigit())


def _quarter(dt: datetime | None) -> str:
    if not dt:
        return ""
    return f"{dt.year}Q{(dt.month - 1) // 3 + 1}"


def _parse_pdf_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    s = raw[2:] if raw.startswith("D:") else raw
    for fmt in ("%Y%m%d%H%M%S", "%Y%m%d"):
        try:
            return datetime.strptime(s[: len(fmt.replace("%", "")) + 4], fmt)
        except (ValueError, TypeError):
            continue
    return None


def _extract_repeated(per_page_texts: list[str], min_ratio: float = 0.5) -> str:
    if not per_page_texts:
        return ""
    line_pages: Counter[str] = Counter()
    for page in per_page_texts:
        for line in {l.strip() for l in page.splitlines() if l.strip()}:
            line_pages[line] += 1
    threshold = max(2, int(len(per_page_texts) * min_ratio))
    return " ".join(line for line, n in line_pages.items() if n >= threshold)


def _extract_toc(text: str) -> str:
    lines = text.splitlines()
    out: list[str] = []
    capture = 0
    for line in lines:
        if HEADING_RE.match(line):
            capture = 30
            continue
        if capture > 0:
            stripped = line.strip()
            if stripped:
                out.append(stripped)
            capture -= 1
    return _norm(" ".join(out))


def extract_pdf(path: Path) -> ExtractedDoc:
    doc = ExtractedDoc(path=path, filename_tokens=_filename_tokens(path))
    per_page_texts: list[str] = []
    heading_candidates: list[tuple[float, str]] = []

    with pdfplumber.open(str(path)) as pdf:
        doc.page_count = len(pdf.pages)
        meta = pdf.metadata or {}
        doc.meta_title = _norm(meta.get("Title", ""))
        doc.meta_author = _norm(meta.get("Author", ""))
        doc.meta_created_quarter = _quarter(_parse_pdf_date(meta.get("CreationDate")))

        for i, page in enumerate(pdf.pages):
            text = page.extract_text() or ""
            if not text.strip() and _OCR_ADAPTER is not None:
                try:
                    text = _OCR_ADAPTER(path, i) or ""
                except Exception:
                    text = ""
            per_page_texts.append(text)
            if i == 0:
                doc.cover_text = _norm(text)

            try:
                words = page.extract_words(extra_attrs=["size"]) or []
            except Exception:
                words = []
            for w in words:
                size = float(w.get("size", 0) or 0)
                txt = (w.get("text") or "").strip()
                if txt and size > 0:
                    heading_candidates.append((size, txt))

    if heading_candidates:
        sizes = sorted({s for s, _ in heading_candidates}, reverse=True)
        cutoff = sizes[: max(1, len(sizes) // 10)][-1]
        doc.headings = [t for s, t in heading_candidates if s >= cutoff][:200]

    full_text = "\n".join(per_page_texts)
    doc.body_text = _norm(full_text)
    doc.repeated_text = _extract_repeated(per_page_texts)
    doc.toc_text = _extract_toc(full_text)
    doc.title = doc.meta_title or doc.cover_text[:120] or path.stem
    return doc


def extract_pptx(path: Path) -> ExtractedDoc:
    doc = ExtractedDoc(path=path, filename_tokens=_filename_tokens(path))
    prs = Presentation(str(path))
    doc.page_count = len(prs.slides)

    cp = prs.core_properties
    doc.meta_title = _norm(cp.title or "")
    doc.meta_author = _norm(cp.author or "")
    doc.meta_created_quarter = _quarter(cp.created)

    per_slide_texts: list[str] = []
    heading_candidates: list[tuple[float, str]] = []

    for i, slide in enumerate(prs.slides):
        chunks: list[str] = []
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            for para in shape.text_frame.paragraphs:
                runs_text = "".join(r.text for r in para.runs).strip()
                if not runs_text:
                    continue
                chunks.append(runs_text)
                size_emu = max(
                    (r.font.size.emu for r in para.runs if r.font and r.font.size),
                    default=0,
                )
                if size_emu:
                    heading_candidates.append((float(Emu(size_emu).pt), runs_text))

        slide_text = "\n".join(chunks)
        per_slide_texts.append(slide_text)
        if i == 0:
            doc.cover_text = _norm(slide_text)

    if heading_candidates:
        sizes = sorted({s for s, _ in heading_candidates}, reverse=True)
        cutoff = sizes[: max(1, len(sizes) // 5)][-1]
        doc.headings = [t for s, t in heading_candidates if s >= cutoff][:200]

    full_text = "\n".join(per_slide_texts)
    doc.body_text = _norm(full_text)
    doc.repeated_text = _extract_repeated(per_slide_texts)
    doc.toc_text = _extract_toc(full_text)
    doc.title = doc.meta_title or doc.cover_text[:120] or path.stem
    return doc


def extract(path: Path) -> ExtractedDoc | None:
    suffix = path.suffix.lower()
    try:
        if suffix == ".pdf":
            return extract_pdf(path)
        if suffix in (".pptx", ".ppt"):
            if suffix == ".ppt":
                return None
            return extract_pptx(path)
    except Exception as e:
        return ExtractedDoc(
            path=path,
            filename_tokens=_filename_tokens(path),
            body_text=f"[EXTRACTION_ERROR] {e}",
        )
    return None


def discover(root: Path) -> Iterable[Path]:
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix.lower() in (".pdf", ".pptx"):
            yield p
