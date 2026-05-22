"""sentence-transformers/hdbscan 없이도 TF-IDF+KMeans fallback 으로 동작하는지 검증.

생성된 가짜 ExtractedDoc 만으로 분류·조직화 파이프라인을 End-to-End 점검한다.
"""
from __future__ import annotations

from pathlib import Path

from lucky.classifier import classify
from lucky.extractor import ExtractedDoc, extract_pdf, set_ocr_adapter
from lucky.organizer import organize


def _doc(name: str, cover: str, body: str) -> ExtractedDoc:
    return ExtractedDoc(
        path=Path(f"/tmp/{name}.pdf"),
        title=name,
        cover_text=cover,
        body_text=body,
        filename_tokens=name.replace("_", " "),
        page_count=10,
    )


def test_classify_separates_two_topics(tmp_path):
    finance_docs = [
        _doc(
            "q1_revenue_report",
            "분기 매출 보고서 revenue earnings",
            "revenue earnings profit margin growth finance investor",
        ),
        _doc(
            "annual_finance_summary",
            "연간 재무 요약 financial statement",
            "balance sheet asset liability equity cash flow revenue",
        ),
        _doc(
            "investor_deck",
            "투자자 발표 자료 IR deck",
            "valuation revenue growth EBITDA market opportunity",
        ),
    ]
    ml_docs = [
        _doc(
            "transformer_intro",
            "트랜스포머 모델 소개 transformer",
            "attention self-attention encoder decoder neural network",
        ),
        _doc(
            "diffusion_models",
            "디퓨전 모델 개요 diffusion",
            "denoising diffusion probabilistic model image generation",
        ),
        _doc(
            "rlhf_tutorial",
            "RLHF 튜토리얼 reinforcement learning",
            "reward model policy gradient PPO human feedback",
        ),
    ]
    docs = finance_docs + ml_docs

    result = classify(docs, k=2)
    assert len(set(result.labels)) == 2

    groups = {}
    for label, d in zip(result.labels, docs):
        groups.setdefault(label, set()).add(d.path.stem)

    finance_names = {d.path.stem for d in finance_docs}
    ml_names = {d.path.stem for d in ml_docs}
    matched = sum(
        1
        for members in groups.values()
        if members == finance_names or members == ml_names
    )
    assert matched == 2, f"expected clean split, got {groups}"


def test_organize_dry_run_writes_no_files(tmp_path):
    docs = [
        _doc("a1", "topic alpha", "alpha alpha alpha gamma"),
        _doc("a2", "topic alpha", "alpha gamma alpha"),
        _doc("b1", "topic beta", "beta beta delta beta"),
        _doc("b2", "topic beta", "delta beta beta"),
    ]
    result = classify(docs, k=2)
    report = organize(docs, result, tmp_path / "out", dry_run=True)

    assert not (tmp_path / "out").exists()
    assert len(report.clusters) == 2
    assert sum(c["file_count"] for c in report.clusters) == 4


def test_ocr_adapter_invoked_for_empty_pages(tmp_path):
    from reportlab.pdfgen import canvas

    pdf_path = tmp_path / "blank.pdf"
    c = canvas.Canvas(str(pdf_path))
    c.showPage()
    c.save()

    calls: list[tuple] = []

    def fake_ocr(path, page_index):
        calls.append((path, page_index))
        return "사내 OCR 추출 텍스트 sample topic"

    set_ocr_adapter(fake_ocr)
    try:
        doc = extract_pdf(pdf_path)
    finally:
        set_ocr_adapter(None)

    assert calls, "OCR adapter should be invoked for blank pages"
    assert "OCR" in doc.body_text or "sample" in doc.body_text
