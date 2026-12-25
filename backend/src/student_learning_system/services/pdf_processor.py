"""Render and extract text from uploaded PDFs."""

import base64
import binascii


def decode_pdf(value: str) -> bytes:
    value = value.removeprefix("data:application/pdf;base64,")
    try:
        data = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("PDF base64 无效") from exc
    validate_pdf(data)
    return data


def validate_pdf(data: bytes):
    if not data.startswith(b"%PDF-"):
        raise ValueError("PDF 文件格式无效")


def extract_pdf_pages(pdf_bytes: bytes, *, dpi: int = 200, max_pages: int | None = None) -> dict:
    validate_pdf(pdf_bytes)
    import pymupdf as fitz

    dpi = min(300, max(200, dpi))
    images, texts, warnings = [], [], []
    try:
        with fitz.open(stream=pdf_bytes, filetype="pdf") as document:
            if document.needs_pass or not document.page_count:
                raise ValueError("PDF 已加密或没有可用页面")
            page_count = document.page_count
            used_pages = page_count if max_pages is None else min(page_count, max(1, max_pages))
            if used_pages < page_count:
                warnings.append(f"PDF 共 {page_count} 页，仅分析前 {used_pages} 页")
            for index in range(used_pages):
                page = document[index]
                pixmap = page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB, alpha=False)
                encoded = base64.b64encode(pixmap.tobytes("jpeg", jpg_quality=90))
                images.append("data:image/jpeg;base64," + encoded.decode("ascii"))
                texts.append(page.get_text("text"))
    except (RuntimeError, fitz.FileDataError) as exc:
        raise ValueError("PDF 无法解析，请检查文件后重试") from exc
    return dict(
        images=images,
        paper_text="\n".join(texts).strip(),
        page_count=page_count,
        used_pages=used_pages,
        warnings=warnings,
    )
