# -*- coding: utf-8 -*-
"""
文件嵌入测试工具
支持将 md/txt/pdf/docx/csv/json/xlsx/pptx 文件通过递归分块策略嵌入到 Qdrant 向量数据库

用法:
    python -m test.test_embed_file <文件路径或URL>
    python -m test.test_embed_file ./docs/readme.md
    python -m test.test_embed_file https://example.com/document.pdf
"""

import os
import sys
import uuid
import asyncio
import tempfile
from pathlib import Path
from typing import Optional

import httpx
from dotenv import load_dotenv

# 添加项目根目录到 path，并加载 .env
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

from config.settings import settings
from core.llm_client import LLMClient
from knowledge.qdrant_store import QdrantStore
from knowledge.file_parser import parse_file, recursive_split, PARSERS
from utils.logger import logger


# ==================== 文件下载 ====================


async def download_file(url: str, save_dir: str) -> str:
    """
    从 URL 下载文件到本地临时目录

    Args:
        url: 文件 URL
        save_dir: 保存目录

    Returns:
        下载后的本地文件路径
    """
    filename = url.split("/")[-1].split("?")[0]
    if not Path(filename).suffix:
        filename += ".txt"

    local_path = os.path.join(save_dir, filename)

    async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
        response = await client.get(url)
        response.raise_for_status()
        with open(local_path, "wb") as f:
            f.write(response.content)

    logger.info(f"文件已下载: {url} -> {local_path}")
    return local_path


# ==================== 主流程 ====================


async def embed_file(
    file_source: str,
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
    source_label: Optional[str] = None,
) -> list[str]:
    """
    将文件嵌入到向量数据库

    Args:
        file_source: 文件路径或 URL
        chunk_size: 分块大小（默认使用配置值）
        chunk_overlap: 分块重叠大小（默认使用配置值）
        source_label: 来源标签（默认使用文件名）

    Returns:
        嵌入成功的文档 ID 列表
    """
    chunk_size = chunk_size or settings.chunk_size
    chunk_overlap = chunk_overlap or settings.chunk_overlap

    # 判断是 URL 还是本地文件
    is_url = file_source.startswith("http://") or file_source.startswith("https://")

    temp_dir = None
    try:
        if is_url:
            temp_dir = tempfile.mkdtemp()
            local_path = await download_file(file_source, temp_dir)
        else:
            local_path = file_source
            if not os.path.exists(local_path):
                raise FileNotFoundError(f"文件不存在: {local_path}")

        # 解析文件
        logger.info(f"正在解析文件: {local_path}")
        text = parse_file(local_path)
        if not text.strip():
            raise ValueError("文件内容为空")

        logger.info(f"文件解析完成，总字符数: {len(text)}")

        # 递归分块
        chunks = recursive_split(text, chunk_size, chunk_overlap)
        max_chunks = 500
        if len(chunks) > max_chunks:
            logger.warning(f"分块数 {len(chunks)} 超过上限 {max_chunks}，仅保留前 {max_chunks} 个块")
            chunks = chunks[:max_chunks]
        logger.info(f"递归分块完成，共 {len(chunks)} 个块")

        # 准备文档数据
        filename = Path(local_path).stem
        source = source_label or (file_source if is_url else filename)
        documents = []
        for i, chunk in enumerate(chunks):
            doc_id = str(uuid.uuid4())
            documents.append({
                "id": doc_id,
                "content": chunk,
                "source": source,
                "metadata": {
                    "file_name": Path(local_path).name,
                    "chunk_index": i,
                    "total_chunks": len(chunks),
                    "chunk_size": len(chunk),
                },
            })

        # 分批生成 Embedding（每批 10 个）
        batch_size = 10
        llm_client = LLMClient()
        embeddings = []
        total = len(documents)
        for batch_start in range(0, total, batch_size):
            batch_end = min(batch_start + batch_size, total)
            batch_texts = [doc["content"] for doc in documents[batch_start:batch_end]]
            logger.info(f"正在生成向量: {batch_start + 1}-{batch_end} / {total}")
            batch_embeddings = await llm_client.generate_embeddings_batch(batch_texts)
            embeddings.extend(batch_embeddings)
        logger.info(f"向量生成完成，共 {len(embeddings)} 个")

        # 存入 Qdrant
        qdrant_store = QdrantStore()
        doc_ids = await qdrant_store.add_documents(documents, embeddings)
        logger.info(f"成功嵌入 {len(doc_ids)} 个文档块到 Qdrant")

        return doc_ids

    finally:
        # 清理临时文件
        if temp_dir and os.path.exists(temp_dir):
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)


async def embed_multiple_files(
    file_sources: list[str],
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
) -> dict[str, list[str]]:
    """
    批量嵌入多个文件

    Args:
        file_sources: 文件路径或 URL 列表
        chunk_size: 分块大小
        chunk_overlap: 分块重叠大小

    Returns:
        {文件源: 文档ID列表} 字典
    """
    results = {}
    for source in file_sources:
        try:
            doc_ids = await embed_file(source, chunk_size, chunk_overlap)
            results[source] = doc_ids
        except Exception as e:
            logger.error(f"嵌入失败 [{source}]: {e}")
            results[source] = []
    return results


# ==================== CLI 入口 ====================


async def main():
    """命令行入口"""
    if len(sys.argv) < 2:
        print("用法: python -m test.test_embed_file <文件路径或URL> [更多文件...]")
        print()
        print("示例:")
        print("  python -m test.test_embed_file ./docs/readme.md")
        print("  python -m test.test_embed_file https://example.com/doc.pdf")
        print("  python -m test.test_embed_file file1.md file2.docx file3.txt")
        print()
        print(f"支持格式: {list(PARSERS.keys())}")
        print(f"分块大小: {settings.chunk_size} 字符 | 重叠: {settings.chunk_overlap} 字符")
        sys.exit(1)

    file_sources = sys.argv[1:]
    logger.info(f"准备嵌入 {len(file_sources)} 个文件")

    if len(file_sources) == 1:
        doc_ids = await embed_file(file_sources[0])
        print(f"\n嵌入完成！共 {len(doc_ids)} 个文档块")
    else:
        results = await embed_multiple_files(file_sources)
        print(f"\n批量嵌入完成：")
        for source, ids in results.items():
            status = f"{len(ids)} 个块" if ids else "失败"
            print(f"  {source}: {status}")


if __name__ == "__main__":
    asyncio.run(main())
