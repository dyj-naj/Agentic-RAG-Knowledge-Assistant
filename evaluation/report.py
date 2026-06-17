# -*- coding: utf-8 -*-
"""
评测报告生成
支持 JSON 结构化报告和 Markdown 可读报告
"""

import json
from datetime import datetime
from pathlib import Path

from evaluation.schemas import EvalReport
from utils.logger import logger


class ReportGenerator:
    """评测报告生成器"""

    @staticmethod
    def generate_json(report: EvalReport, path: str):
        """
        保存完整 JSON 报告

        Args:
            report: 评测报告
            path: 输出文件路径
        """
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)

        data = report.model_dump()
        data["generated_at"] = datetime.now().isoformat()

        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info(f"JSON 报告已保存: {path}")

    @staticmethod
    def generate_markdown(report: EvalReport, path: str) -> str:
        """
        生成 Markdown 格式的评测报告

        Args:
            report: 评测报告
            path: 输出文件路径

        Returns:
            Markdown 报告内容
        """
        s = report.summary
        lines = []

        # 标题
        lines.append(f"# RAG 评测报告")
        lines.append("")
        lines.append(f"**数据集**: {report.dataset_name} | "
                      f"**问题数**: {report.total_questions} | "
                      f"**通过率**: {s.pass_rate:.1%} | "
                      f"**平均延迟**: {s.avg_latency_ms:.0f}ms | "
                      f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        lines.append("")

        # 配置信息
        if report.config_snapshot:
            lines.append("## 评测配置")
            lines.append("")
            lines.append("| 参数 | 值 |")
            lines.append("|------|-----|")
            for key, value in report.config_snapshot.items():
                lines.append(f"| {key} | {value} |")
            lines.append("")

        # 检索质量
        lines.append("## 检索质量")
        lines.append("")
        lines.append("| 指标 | 值 |")
        lines.append("|------|-----|")
        lines.append(f"| Recall@K | {s.avg_recall_at_k:.4f} |")
        lines.append(f"| MRR | {s.avg_mrr:.4f} |")
        lines.append(f"| NDCG@K | {s.avg_ndcg_at_k:.4f} |")
        lines.append(f"| Precision@K | {s.avg_precision_at_k:.4f} |")
        lines.append(f"| Hit Rate | {s.avg_hit_rate:.4f} |")
        lines.append("")

        # 生成质量
        lines.append("## 生成质量")
        lines.append("")
        lines.append("| 指标 | 值 |")
        lines.append("|------|-----|")
        lines.append(f"| 忠实度 (Faithfulness) | {s.avg_faithfulness:.4f} |")
        lines.append(f"| 相关性 (Relevancy) | {s.avg_answer_relevancy:.4f} |")
        lines.append(f"| 完整性 (Completeness) | {s.avg_completeness:.4f} |")
        lines.append(f"| 幻觉率 (Hallucination) | {s.avg_hallucination:.4f} |")
        lines.append("")

        # 按类别分组统计
        category_stats = _group_by_category(report)
        if category_stats:
            lines.append("## 按类别统计")
            lines.append("")
            lines.append("| 类别 | 数量 | 忠实度 | 相关性 | 完整性 |")
            lines.append("|------|------|--------|--------|--------|")
            for cat, stats in sorted(category_stats.items()):
                lines.append(
                    f"| {cat} | {stats['count']} | "
                    f"{stats['faithfulness']:.3f} | "
                    f"{stats['relevancy']:.3f} | "
                    f"{stats['completeness']:.3f} |"
                )
            lines.append("")

        # 按难度分组统计
        difficulty_stats = _group_by_difficulty(report)
        if difficulty_stats:
            lines.append("## 按难度统计")
            lines.append("")
            lines.append("| 难度 | 数量 | 忠实度 | 相关性 | 完整性 |")
            lines.append("|------|------|--------|--------|--------|")
            for diff, stats in sorted(difficulty_stats.items()):
                lines.append(
                    f"| {diff} | {stats['count']} | "
                    f"{stats['faithfulness']:.3f} | "
                    f"{stats['relevancy']:.3f} | "
                    f"{stats['completeness']:.3f} |"
                )
            lines.append("")

        # 低分用例
        low_score_cases = [
            r for r in report.results
            if not r.error and (
                r.generation_metrics.faithfulness < 0.5
                or r.generation_metrics.answer_relevancy < 0.5
            )
        ]
        if low_score_cases:
            lines.append("## 低分用例")
            lines.append("")
            lines.append("| ID | 问题 | 忠实度 | 相关性 | 完整性 | 延迟 |")
            lines.append("|----|------|--------|--------|--------|------|")
            for r in sorted(low_score_cases, key=lambda x: x.generation_metrics.faithfulness)[:10]:
                q_text = r.question.question[:30] + ("..." if len(r.question.question) > 30 else "")
                lines.append(
                    f"| {r.question.id} | {q_text} | "
                    f"{r.generation_metrics.faithfulness:.2f} | "
                    f"{r.generation_metrics.answer_relevancy:.2f} | "
                    f"{r.generation_metrics.completeness:.2f} | "
                    f"{r.latency_ms:.0f}ms |"
                )
            lines.append("")

        # 错误用例
        error_cases = [r for r in report.results if r.error]
        if error_cases:
            lines.append("## 错误用例")
            lines.append("")
            lines.append("| ID | 问题 | 错误信息 |")
            lines.append("|----|------|----------|")
            for r in error_cases[:10]:
                q_text = r.question.question[:30] + ("..." if len(r.question.question) > 30 else "")
                err_text = (r.error[:50] + "...") if len(r.error) > 50 else r.error
                lines.append(f"| {r.question.id} | {q_text} | {err_text} |")
            lines.append("")

        # 低检索命中用例
        low_retrieval = [
            r for r in report.results
            if not r.error and r.retrieval_metrics.recall_at_k < 0.5
        ]
        if low_retrieval:
            lines.append("## 检索未命中用例")
            lines.append("")
            lines.append("| ID | 问题 | Recall@K | Hit Rate |")
            lines.append("|----|------|----------|----------|")
            for r in sorted(low_retrieval, key=lambda x: x.retrieval_metrics.recall_at_k)[:10]:
                q_text = r.question.question[:30] + ("..." if len(r.question.question) > 30 else "")
                lines.append(
                    f"| {r.question.id} | {q_text} | "
                    f"{r.retrieval_metrics.recall_at_k:.2f} | "
                    f"{r.retrieval_metrics.hit_rate:.2f} |"
                )
            lines.append("")

        content = "\n".join(lines)

        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        logger.info(f"Markdown 报告已保存: {path}")

        return content


def _group_by_category(report: EvalReport) -> dict:
    """按类别分组统计"""
    groups = {}
    for r in report.results:
        if r.error:
            continue
        cat = r.question.category
        if cat not in groups:
            groups[cat] = {"count": 0, "faithfulness": 0, "relevancy": 0, "completeness": 0}
        groups[cat]["count"] += 1
        groups[cat]["faithfulness"] += r.generation_metrics.faithfulness
        groups[cat]["relevancy"] += r.generation_metrics.answer_relevancy
        groups[cat]["completeness"] += r.generation_metrics.completeness

    for cat in groups:
        n = groups[cat]["count"]
        groups[cat]["faithfulness"] /= n
        groups[cat]["relevancy"] /= n
        groups[cat]["completeness"] /= n

    return groups


def _group_by_difficulty(report: EvalReport) -> dict:
    """按难度分组统计"""
    groups = {}
    for r in report.results:
        if r.error:
            continue
        diff = r.question.difficulty
        if diff not in groups:
            groups[diff] = {"count": 0, "faithfulness": 0, "relevancy": 0, "completeness": 0}
        groups[diff]["count"] += 1
        groups[diff]["faithfulness"] += r.generation_metrics.faithfulness
        groups[diff]["relevancy"] += r.generation_metrics.answer_relevancy
        groups[diff]["completeness"] += r.generation_metrics.completeness

    for diff in groups:
        n = groups[diff]["count"]
        groups[diff]["faithfulness"] /= n
        groups[diff]["relevancy"] /= n
        groups[diff]["completeness"] /= n

    return groups
