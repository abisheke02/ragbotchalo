"""
Document parsers - extract text from PDF, DOCX, Excel, Images.
Handles scanned PDFs with OCR fallback.
Converts tables to Markdown format for better LLM comprehension.
"""
import io
import re
import fitz  # PyMuPDF
from docx import Document
from openpyxl import load_workbook


def normalize_text(text: str) -> str:
    """
    Clean up spaced-out characters from OCR or poorly extracted PDFs.
    E.g. "0 9 : 0 0 a . m ." → "09:00 a.m."
    """
    # Fix spaced-out time patterns: "0 9 : 0 0" → "09:00"
    text = re.sub(r'(\d) (\d) : (\d) (\d)', r'\1\2:\3\4', text)
    # Fix spaced-out "a . m ." or "p . m ." → "a.m." / "p.m."
    text = re.sub(r'([ap]) \. m \.', r'\1.m.', text)
    # Fix spaced-out "a . m" or "p . m" without trailing dot
    text = re.sub(r'([ap]) \. m\b', r'\1.m.', text)
    # Collapse multiple spaces into one
    text = re.sub(r'  +', ' ', text)
    # Fix "t o" → "to" (spaced-out common words from OCR)
    text = re.sub(r'\bt o\b', 'to', text)
    return text


def parse_file(filename: str, file_bytes: bytes) -> str:
    """Route file to appropriate parser based on extension."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""

    parsers = {
        "pdf": parse_pdf,
        "docx": parse_docx,
        "doc": parse_docx,
        "xlsx": parse_excel,
        "xls": parse_excel,
        "png": parse_image,
        "jpg": parse_image,
        "jpeg": parse_image,
        "tif": parse_image,
        "tiff": parse_image,
        "txt": parse_text,
        "md": parse_text,
    }

    parser = parsers.get(ext)
    if not parser:
        return ""  # Unsupported format - skip silently

    return parser(file_bytes)


def parse_pdf(file_bytes: bytes) -> str:
    """Extract text from PDF using PyMuPDF. Skips scanned/image-only pages."""
    doc = fitz.open(stream=file_bytes, filetype="pdf")
    pages_text = []

    for page_num, page in enumerate(doc, 1):
        text = page.get_text()

        # Extract tables and convert to Markdown
        tables = page.find_tables()
        if tables:
            for table in tables:
                md_table = table_to_markdown(table.extract())
                text += "\n\n" + md_table

        if text.strip():
            pages_text.append(f"[Page {page_num}]\n{text.strip()}")

    doc.close()
    return normalize_text("\n\n".join(pages_text))


def parse_docx(file_bytes: bytes) -> str:
    """Extract text from Word documents, including tables."""
    doc = Document(io.BytesIO(file_bytes))
    parts = []

    for element in doc.element.body:
        tag = element.tag.split("}")[-1] if "}" in element.tag else element.tag

        if tag == "p":
            # Paragraph
            para = element.text or ""
            if para.strip():
                parts.append(para.strip())

        elif tag == "tbl":
            # Table - convert to Markdown
            rows = []
            for row_elem in element.findall(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tr"):
                cells = []
                for cell_elem in row_elem.findall(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tc"):
                    cell_text = "".join(
                        node.text or ""
                        for node in cell_elem.iter()
                        if node.text
                    ).strip()
                    cells.append(cell_text)
                if cells:
                    rows.append(cells)
            if rows:
                parts.append(table_to_markdown(rows))

    return "\n\n".join(parts)


def parse_excel(file_bytes: bytes) -> str:
    """Extract text from Excel files as Markdown tables."""
    wb = load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
    parts = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = []
        for row in ws.iter_rows(values_only=True):
            cells = [str(cell) if cell is not None else "" for cell in row]
            if any(c.strip() for c in cells):  # Skip empty rows
                rows.append(cells)

        if rows:
            parts.append(f"[Sheet: {sheet_name}]")
            parts.append(table_to_markdown(rows))

    wb.close()
    return "\n\n".join(parts)


def parse_image(file_bytes: bytes) -> str:
    """Image files are not supported without OCR. Returns empty."""
    return ""


def parse_text(file_bytes: bytes) -> str:
    """Read plain text files."""
    try:
        return file_bytes.decode("utf-8").strip()
    except UnicodeDecodeError:
        return file_bytes.decode("latin-1").strip()


def table_to_markdown(rows: list[list[str]]) -> str:
    """Convert a list of rows to a Markdown table."""
    if not rows:
        return ""

    # Clean cells
    cleaned = []
    for row in rows:
        cleaned.append([str(cell).strip().replace("|", "\\|") for cell in row])

    # Normalize column count
    max_cols = max(len(row) for row in cleaned)
    for row in cleaned:
        while len(row) < max_cols:
            row.append("")

    # Build Markdown
    lines = []
    # Header
    lines.append("| " + " | ".join(cleaned[0]) + " |")
    lines.append("| " + " | ".join(["---"] * max_cols) + " |")
    # Body
    for row in cleaned[1:]:
        lines.append("| " + " | ".join(row) + " |")

    return "\n".join(lines)
