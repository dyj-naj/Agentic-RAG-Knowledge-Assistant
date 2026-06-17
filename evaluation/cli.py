# -*- coding: utf-8 -*-
"""
评测模块 CLI 入口

用法:
    python -m evaluation generate --from-qdrant --size 30 --output eval_dataset.yaml
    python -m evaluation generate --from-files file1.pdf file2.txt --output eval_dataset.yaml
    python -m evaluation run --dataset eval_dataset.yaml --concurrency 3
    python -m evaluation run --dataset eval_dataset.yaml --retrieval-only
    python -m evaluation report --input report.json --output report.md
"""

import argparse
import asyncio
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(
        description="Agentic-RAG 自动化评测工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 从 Qdrant 知识库自动生成评测数据集
  python -m evaluation generate --from-qdrant --size 30 --output eval_dataset.yaml

  # 从本地文件生成评测数据集
  python -m evaluation generate --from-files docs/*.pdf --output eval_dataset.yaml

  # 运行完整评测
  python -m evaluation run --dataset eval_dataset.yaml

  # 只评测检索质量
  python -m evaluation run --dataset eval_dataset.yaml --retrieval-only

  # 从 JSON 报告生成 Markdown 报告
  python -m evaluation report --input report.json --output report.md
        """,
    )

    subparsers = parser.add_subparsers(dest="command", help="子命令")

    # ===== generate =====
    gen_parser = subparsers.add_parser("generate", help="生成评测数据集")
    gen_source = gen_parser.add_mutually_exclusive_group(required=True)
    gen_source.add_argument(
        "--from-qdrant", action="store_true",
        help="从 Qdrant 知识库采样文档生成",
    )
    gen_source.add_argument(
        "--from-files", nargs="+", metavar="FILE",
        help="从本地文件生成（支持 PDF/DOCX/TXT/MD 等）",
    )
    gen_parser.add_argument(
        "--size", type=int, default=20,
        help="从 Qdrant 采样的文档数（默认 20）",
    )
    gen_parser.add_argument(
        "--questions-per-doc", type=int, default=2,
        help="每篇文档生成的问题数（默认 2）",
    )
    gen_parser.add_argument(
        "--output", "-o", default="eval_dataset.yaml",
        help="输出文件路径（默认 eval_dataset.yaml）",
    )
    gen_parser.add_argument(
        "--name", default=None,
        help="数据集名称",
    )

    # ===== run =====
    run_parser = subparsers.add_parser("run", help="运行评测")
    run_parser.add_argument(
        "--dataset", "-d", required=True,
        help="评测数据集文件路径（.yaml 或 .json）",
    )
    run_parser.add_argument(
        "--concurrency", "-c", type=int, default=3,
        help="并发数（默认 3）",
    )
    run_parser.add_argument(
        "--retrieval-only", action="store_true",
        help="只评测检索质量，跳过生成评判",
    )
    run_parser.add_argument(
        "--top-k", type=int, default=None,
        help="覆盖检索 top_k 设置",
    )
    run_parser.add_argument(
        "--output", "-o", default=None,
        help="报告输出目录（默认 ./eval_reports/）",
    )

    # ===== report =====
    report_parser = subparsers.add_parser("report", help="从 JSON 报告生成 Markdown")
    report_parser.add_argument(
        "--input", "-i", required=True,
        help="JSON 报告文件路径",
    )
    report_parser.add_argument(
        "--output", "-o", default=None,
        help="Markdown 报告输出路径（默认同目录下 .md 文件）",
    )

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    if args.command == "generate":
        asyncio.run(_cmd_generate(args))
    elif args.command == "run":
        asyncio.run(_cmd_run(args))
    elif args.command == "report":
        _cmd_report(args)


async def _cmd_generate(args):
    """生成评测数据集"""
    from core.agent import AgenticRAGAgent
    from evaluation.dataset import DatasetGenerator, DatasetManager
    from evaluation.schemas import EvalDataset
    from utils.logger import logger

    logger.info("正在初始化 Agent...")
    agent = AgenticRAGAgent()
    generator = DatasetGenerator(agent.llm_client, agent.qdrant_store)

    if args.from_qdrant:
        logger.info(f"从 Qdrant 采样 {args.size} 篇文档生成评测集...")
        dataset = await generator.generate_from_qdrant(
            sample_size=args.size,
            num_questions_per_doc=args.questions_per_doc,
            dataset_name=args.name or "qdrant-eval",
        )
    else:
        logger.info(f"从 {len(args.from_files)} 个文件生成评测集...")
        dataset = await generator.generate_from_files(
            file_paths=args.from_files,
            num_questions_per_doc=args.questions_per_doc,
            dataset_name=args.name or "file-eval",
        )

    DatasetManager.save(dataset, args.output)
    logger.info(f"评测数据集已保存: {args.output}")
    logger.info(f"共 {len(dataset.questions)} 条问题，请人工审核后使用")


async def _cmd_run(args):
    """运行评测"""
    from datetime import datetime
    from core.agent import AgenticRAGAgent
    from evaluation.dataset import DatasetManager
    from evaluation.report import ReportGenerator
    from evaluation.runner import EvalRunner
    from utils.logger import logger

    # 加载数据集
    dataset = DatasetManager.load(args.dataset)

    # 初始化 Agent
    logger.info("正在初始化 Agent...")
    agent = AgenticRAGAgent()
    runner = EvalRunner(agent)

    # 执行评测
    report = await runner.run(
        dataset=dataset,
        concurrency=args.concurrency,
        top_k=args.top_k,
        retrieval_only=args.retrieval_only,
    )

    # 保存报告
    output_dir = args.output or "./eval_reports"
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = f"{output_dir}/eval_{timestamp}.json"
    md_path = f"{output_dir}/eval_{timestamp}.md"

    ReportGenerator.generate_json(report, json_path)
    ReportGenerator.generate_markdown(report, md_path)

    logger.info(f"报告已保存:")
    logger.info(f"  JSON: {json_path}")
    logger.info(f"  Markdown: {md_path}")


def _cmd_report(args):
    """从 JSON 报告生成 Markdown"""
    import json
    from evaluation.report import ReportGenerator
    from evaluation.schemas import EvalReport
    from utils.logger import logger

    input_path = Path(args.input)
    if not input_path.exists():
        logger.error(f"文件不存在: {args.input}")
        sys.exit(1)

    data = json.loads(input_path.read_text(encoding="utf-8"))
    # 移除非模型字段
    data.pop("generated_at", None)
    report = EvalReport(**data)

    output_path = args.output or str(input_path.with_suffix(".md"))
    ReportGenerator.generate_markdown(report, output_path)
    logger.info(f"Markdown 报告已保存: {output_path}")


if __name__ == "__main__":
    main()
