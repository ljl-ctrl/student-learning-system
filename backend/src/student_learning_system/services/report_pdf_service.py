from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pymupdf

LOGGER = logging.getLogger(__name__)
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")
_ROOT = Path(__file__).resolve().parents[4]


def storage_root() -> Path:
    configured = os.environ.get("REPORT_STORAGE_DIR")
    return Path(configured).expanduser() if configured else _ROOT / "data" / "reports"


def validate_asset_id(value: str, field: str = "id") -> str:
    if not isinstance(value, str) or not _SAFE_ID.fullmatch(value):
        raise ValueError(f"invalid {field}")
    return value


def asset_directory(student_id: str, report_id: str) -> Path:
    student_id = validate_asset_id(student_id, "student_id")
    report_id = validate_asset_id(report_id, "report_id")
    root = storage_root().resolve()
    directory = (root / student_id / report_id).resolve()
    if directory != root / student_id / report_id or root not in directory.parents:
        raise ValueError("report asset path escapes storage root")
    return directory


def _browser_candidates() -> list[str]:
    candidates = [
        shutil.which("msedge"),
        shutil.which("microsoft-edge"),
        shutil.which("chrome"),
        shutil.which("google-chrome"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    return [item for item in candidates if item and Path(item).exists()]


def _playwright_pdf(html_path: Path, pdf_path: Path) -> bool:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(html_path.as_uri(), wait_until="load")
            page.pdf(path=str(pdf_path), format="A4", print_background=True)
            browser.close()
        return pdf_path.exists() and pdf_path.stat().st_size > 0
    except Exception as exc:
        LOGGER.info("Playwright PDF rendering unavailable: %s", type(exc).__name__)
        return False


def _browser_pdf(html_path: Path, pdf_path: Path) -> bool:
    browser = next(iter(_browser_candidates()), None)
    if browser is None:
        return False
    # Edge can keep a short-lived lock on its profile directory after printing.
    # Ignore that cleanup race because the PDF has already been written and verified.
    with tempfile.TemporaryDirectory(prefix="report-browser-", ignore_cleanup_errors=True) as profile_dir:
        base = [
            browser,
            f"--user-data-dir={profile_dir}",
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path}",
            html_path.as_uri(),
        ]
        try:
            completed = subprocess.run(base, check=False, capture_output=True, timeout=100)
            if completed.returncode != 0 and not pdf_path.exists():
                legacy = base[:2] + ["--headless"] + base[3:]
                subprocess.run(legacy, check=False, capture_output=True, timeout=100)
        except OSError as exc:
            LOGGER.info("Local browser PDF rendering unavailable: %s", type(exc).__name__)
    return pdf_path.exists() and pdf_path.stat().st_size > 0


def _render_pngs(pdf_path: Path, directory: Path) -> list[dict]:
    previews = []
    with pymupdf.open(pdf_path) as document:
        for page_no, page in enumerate(document, start=1):
            pixmap = page.get_pixmap(dpi=160, colorspace=pymupdf.csRGB, alpha=False)
            filename = f"page_{page_no}.png"
            target = directory / filename
            pixmap.save(str(target))
            previews.append(
                {
                    "page": page_no,
                    "filename": filename,
                    "width": pixmap.width,
                    "height": pixmap.height,
                }
            )
    return previews


class AssetError(RuntimeError):
    pass


def _previews(pdf_path, directory):
    try:
        previews = _render_pngs(pdf_path, directory)
        if not previews or any(
            not (directory / item["filename"]).stat().st_size for item in previews
        ):
            raise ValueError("Incomplete PNG preview")
        return {"pdf_path": str(pdf_path), "preview_images": previews}
    except Exception as exc:
        LOGGER.exception("PDF preview rendering failed")
        raise AssetError("PDF 逐页预览生成失败，请检查存储空间并重试") from exc


def generate_report_assets(html: str, student_id: str, report_id: str) -> dict:
    directory = asset_directory(student_id, report_id)
    directory.mkdir(parents=True, exist_ok=True)
    html_path = directory / "report.html"
    pdf_path = directory / "report.pdf"
    if not html.strip():
        raise AssetError("缺少报告原文，无法生成预览")
    html_path.write_text(html, encoding="utf-8")
    try:
        rendered = _playwright_pdf(html_path, pdf_path) or _browser_pdf(html_path, pdf_path)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AssetError("PDF 导出失败或超时，请重试") from exc
    if not rendered:
        raise AssetError("未检测到可用的 Playwright Chromium 或本机 Edge/Chrome，无法生成 PDF")
    return _previews(pdf_path, directory)


def ensure_report_assets(html: str, student_id: str, report_id: str) -> dict:
    directory = asset_directory(student_id, report_id)
    pdf_path = directory / "report.pdf"
    if pdf_path.resolve().parent != directory:
        raise AssetError("报告文件路径无效")
    if pdf_path.exists() and pdf_path.stat().st_size > 0:
        return _previews(pdf_path, directory)
    return generate_report_assets(html, student_id, report_id)
