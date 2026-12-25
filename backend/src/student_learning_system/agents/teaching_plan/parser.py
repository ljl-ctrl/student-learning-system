import base64
import re
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

MAX_BYTES = 8 * 1024 * 1024
MAX_TEXT = 80000


@dataclass
class Source:
    markdown: str = ""
    images: list[str] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)

    def numbered_lesson_count(self):
        """Count explicit lesson rows when the source has recognizable table headers."""
        count = 0
        columns = None
        for line in self.markdown.splitlines():
            line = line.strip()
            if not (line.startswith("|") and line.endswith("|")):
                columns = None
                continue
            cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", line[1:-1])]
            number = next((i for i, cell in enumerate(cells) if cell in {"序号", "课次", "课次序号"}), None)
            topic = next((i for i, cell in enumerate(cells) if cell in {"主题", "授课主题", "课次主题", "教学主题", "授课内容", "课程内容"}), None)
            if number is not None and topic is not None:
                columns = number, topic
                continue
            if columns is None:
                continue
            number, topic = columns
            if max(number, topic) < len(cells) and cells[topic] and re.fullmatch(
                r"(?:第\s*)?[1-9]\d*(?:\s*(?:次|节|课|次课|节课))?", cells[number]
            ):
                count += 1
        return count

    def table(self, rows):
        data = []
        for row in rows:
            cells = [str(x if x is not None else "").strip() for x in row]
            if any(cells):
                data.append(cells)
            if len(data) > 1500 or len(cells) > 150:
                raise ValueError("表格过大，请仅保留教学计划区域")
        if not data:
            return
        self.tables.append(data)
        width = max(map(len, data))
        lines = []
        for row in data:
            values = [v.replace("|", r"\|").replace("\n", "<br>") for v in row]
            lines.append("| " + " | ".join(values + [""] * (width - len(row))) + " |")
        lines.insert(1, "| " + " | ".join(["---"] * width) + " |")
        self.markdown += "\n" + "\n".join(lines) + "\n"


def _office(source, raw, ext):
    with ZipFile(BytesIO(raw)) as archive:
        if sum(i.file_size for i in archive.infolist()) > 48 * 1024**2:
            raise ValueError("文档解压后过大，请拆分文件")
    if ext == ".docx":
        from docx import Document
        from docx.table import Table

        for block in Document(BytesIO(raw)).iter_inner_content():
            if isinstance(block, Table):
                source.table(
                    [""] * row.grid_cols_before
                    + [cell.text for cell in row.cells]
                    + [""] * row.grid_cols_after
                    for row in block.rows
                )
            else:
                source.markdown += block.text + "\n"
    else:
        from openpyxl import load_workbook

        book = load_workbook(BytesIO(raw), read_only=True, data_only=True)
        try:
            for sheet in book:
                if (sheet.max_row or 0) > 3000 or (sheet.max_column or 0) > 150:
                    raise ValueError("工作表过大，请仅保留教学计划区域")
                source.markdown += f"\n## {sheet.title}\n"
                source.table(sheet.values)
                if len(source.markdown) > MAX_TEXT:
                    raise ValueError("工作簿过长，请拆分文件")
        finally:
            book.close()


def _image(data):
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")


def _pdf(source, raw):
    import pymupdf

    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        if doc.needs_pass or len(doc) > 40:
            raise ValueError("请上传未加密且不超过 40 页的 PDF")
        for page in doc:
            content = page.get_text(sort=True).strip()
            usable = "".join(c for c in content if c.isalnum())
            if usable and (len(usable) >= 8 or not page.get_images()):
                source.markdown += f"\n第 {page.number + 1} 页\n{content}\n"
            else:
                if len(source.images) >= 12:
                    raise ValueError("扫描页超过 12 页，请拆分上传")
                zoom = 1800 / max(page.rect.width, page.rect.height)
                pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
                source.images.append(_image(pix.tobytes("jpeg")))
                source.markdown += f"\n第 {page.number + 1} 页见图片 {len(source.images)}\n"


def parse(filename="", raw=b"", text=""):
    source = Source(text.strip())
    if filename:
        if not raw or len(raw) > MAX_BYTES or source.markdown:
            raise ValueError("请选择一个非空文件（最多 8 MB）或粘贴文字")
        ext = Path(filename).suffix.lower()
        try:
            if ext in {".docx", ".xlsx"}:
                _office(source, raw, ext)
            elif ext == ".pdf":
                _pdf(source, raw)
            elif ext in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
                from PIL import Image, ImageOps

                with Image.open(BytesIO(raw)) as img:
                    if img.width * img.height > 25000000:
                        raise ValueError("图片分辨率过高，请缩小后上传")
                    img.thumbnail((2400, 2400))
                    buf = BytesIO()
                    ImageOps.exif_transpose(img).convert("RGB").save(buf, "JPEG", quality=92)
                    source.images.append(_image(buf.getvalue()))
            else:
                raise ValueError("仅支持 DOCX、XLSX、PDF 和 PNG/JPG/WebP/BMP 图片")
        except ImportError as exc:
            raise ValueError(f"缺少解析依赖 {exc.name}，请安装后端项目依赖") from exc
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"无法解析 {ext}，请检查文件格式、内容或加密设置") from exc
    if not source.markdown.strip() and not source.images:
        raise ValueError("未发现可用内容，请粘贴文字或上传扫描图片")
    if len(source.markdown) > MAX_TEXT:
        raise ValueError("计划文本超过 8 万字，请拆分")
    return source
