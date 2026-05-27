# -*- coding: utf-8 -*-
"""
文件解析与文本分块模块
支持 md/txt/pdf/docx/csv/json/xlsx/pptx 格式的解析，以及递归文本分块策略
"""

import csv
import json
from pathlib import Path
from typing import Optional


# ==================== 文档解析 ====================


def parse_markdown(file_path: str) -> str:
    """解析 Markdown 文件"""
    with open(file_path, "r", encoding="utf-8") as f:
        return f.read()


def parse_txt(file_path: str) -> str:
    """解析纯文本文件"""
    with open(file_path, "r", encoding="utf-8") as f:
        return f.read()


def parse_pdf(file_path: str) -> str:
    """解析 PDF 文件"""
    try:
        from PyPDF2 import PdfReader
    except ImportError:
        raise ImportError("需要安装 PyPDF2: pip install PyPDF2")

    reader = PdfReader(file_path)
    text_parts = []
    for page in reader.pages:
        page_text = page.extract_text()
        if page_text:
            text_parts.append(page_text)
    return "\n\n".join(text_parts)


def parse_docx(file_path: str) -> str:
    """解析 Word 文档"""
    try:
        from docx import Document
    except ImportError:
        raise ImportError("需要安装 python-docx: pip install python-docx")

    doc = Document(file_path)
    paragraphs = []
    for para in doc.paragraphs:
        if para.text.strip():
            paragraphs.append(para.text)
    return "\n\n".join(paragraphs)


def parse_csv(file_path: str) -> str:
    """解析 CSV 文件，每行转为 key=value 格式"""
    rows = []
    with open(file_path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []
        for i, row in enumerate(reader):
            cells = [f"{h}={row[h]}" for h in headers if row.get(h)]
            rows.append(f"行{i+1}: " + ", ".join(cells))
    return "\n".join(rows)


def parse_json(file_path: str) -> str:
    """解析 JSON 文件"""
    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return json.dumps(data, ensure_ascii=False, indent=2)


def parse_xlsx(file_path: str) -> str:
    """解析 Excel 文件"""
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise ImportError("需要安装 openpyxl: pip install openpyxl")

    wb = load_workbook(file_path, read_only=True, data_only=True)
    parts = []
    for sheet in wb.sheetnames:
        ws = wb[sheet]
        lines = [f"[Sheet: {sheet}]"]
        for row in ws.iter_rows(values_only=True):
            cells = [str(c) for c in row if c is not None]
            if cells:
                lines.append(", ".join(cells))
        if len(lines) > 1:
            parts.append("\n".join(lines))
    wb.close()
    return "\n\n".join(parts)


def parse_pptx(file_path: str) -> str:
    """解析 PowerPoint 文件"""
    try:
        from pptx import Presentation
    except ImportError:
        raise ImportError("需要安装 python-pptx: pip install python-pptx")

    prs = Presentation(file_path)
    slides_text = []
    for i, slide in enumerate(prs.slides):
        texts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    if para.text.strip():
                        texts.append(para.text)
        if texts:
            slides_text.append(f"[Slide {i+1}]\n" + "\n".join(texts))
    return "\n\n".join(slides_text)


def parse_doc(file_path: str) -> str:
    """解析旧版 Word 文档 (.doc)，先转换为 .docx 再解析"""
    try:
        from doc2docx import convert
    except ImportError:
        raise ImportError("需要安装 doc2docx: pip install doc2docx")

    import tempfile
    import os

    # 转换 .doc 为 .docx
    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
        tmp_docx = tmp.name

    try:
        convert(file_path, tmp_docx)
        return parse_docx(tmp_docx)
    finally:
        if os.path.exists(tmp_docx):
            os.unlink(tmp_docx)


PARSERS = {
    ".md": parse_markdown,
    ".txt": parse_txt,
    ".pdf": parse_pdf,
    ".doc": parse_doc,
    ".docx": parse_docx,
    ".csv": parse_csv,
    ".json": parse_json,
    ".xlsx": parse_xlsx,
    ".pptx": parse_pptx,
}


def parse_file(file_path: str) -> str:
    """根据文件扩展名选择解析器"""
    ext = Path(file_path).suffix.lower()
    parser = PARSERS.get(ext)
    if not parser:
        raise ValueError(f"不支持的文件格式: {ext}，支持: {list(PARSERS.keys())}")
    return parser(file_path)


# ==================== 递归分块 ====================


def recursive_split(
    text: str,
    chunk_size: int = 512,
    chunk_overlap: int = 50,
    separators: Optional[list[str]] = None,
) -> list[str]:
    """
    递归文本分块策略

    按照 separators 列表的优先级依次尝试分割，
    直到每个块的大小 <= chunk_size。

    Args:
        text: 原始文本
        chunk_size: 每个块的最大字符数
        chunk_overlap: 块之间的重叠字符数
        separators: 分隔符列表，按优先级排序

    Returns:
        分块后的文本列表
    """
    if separators is None:
        separators = ["\n\n", "\n", "。", ".", "！", "!", "？", "?", "；", ";", "，", ",", " "]

    if len(text) <= chunk_size:
        return [text.strip()] if text.strip() else []

    # 尝试用当前层级的分隔符分割
    for sep in separators:
        if sep in text:
            chunks = _split_by_separator(text, sep, chunk_size, chunk_overlap, separators)
            if chunks:
                return chunks

    # 所有分隔符都无法有效分割，强制按字符切割
    return _force_split(text, chunk_size, chunk_overlap)


def _split_by_separator(
    text: str,
    separator: str,
    chunk_size: int,
    chunk_overlap: int,
    separators: list[str],
) -> list[str]:
    """使用指定分隔符分割文本"""
    parts = text.split(separator)
    if len(parts) <= 1:
        return []

    chunks = []
    current_chunk = ""

    for part in parts:
        part = part.strip()
        if not part:
            continue

        # 如果单个 part 就超过 chunk_size，递归处理
        if len(part) > chunk_size:
            if current_chunk:
                chunks.append(current_chunk.strip())
                current_chunk = ""
            # 用下一级分隔符递归
            sub_separators = separators[separators.index(separator) + 1:] if separator in separators else []
            sub_chunks = recursive_split(part, chunk_size, chunk_overlap, sub_separators)
            chunks.extend(sub_chunks)
            continue

        # 尝试合并
        candidate = f"{current_chunk}{separator}{part}" if current_chunk else part
        if len(candidate) <= chunk_size:
            current_chunk = candidate
        else:
            if current_chunk:
                chunks.append(current_chunk.strip())
            current_chunk = part

    if current_chunk.strip():
        chunks.append(current_chunk.strip())

    # 添加重叠
    if chunk_overlap > 0 and len(chunks) > 1:
        chunks = _add_overlap(chunks, chunk_overlap, separator)

    return chunks


def _force_split(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """强制按字符数切割"""
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start = end - chunk_overlap
    return chunks


def _add_overlap(chunks: list[str], overlap: int, separator: str) -> list[str]:
    """为块之间添加重叠"""
    if len(chunks) <= 1:
        return chunks

    result = [chunks[0]]
    for i in range(1, len(chunks)):
        prev = chunks[i - 1]
        overlap_text = prev[-overlap:] if len(prev) > overlap else prev
        result.append(f"{overlap_text}{separator}{chunks[i]}")
    return result
