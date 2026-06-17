# -*- coding: utf-8 -*-
"""
评测执行引擎
负责跑完所有评测用例，收集检索和生成指标
"""

import asyncio
import time
from typing import Optional

from config.settings import settings
from core.agent import AgenticRAGAgent
from core.llm_client import LLMClient
from evaluation.dataset import DatasetManager
from evaluation.judges import LLMJudge
from evaluation.metrics import calculate_retrieval_metrics, calculate_batch_retrieval_metrics
from evaluation.schemas import (
    EvalDataset,
    EvalReport,
    EvalResult,
    EvalSummary,
    GenerationMetrics,
    RetrievalMetrics,
)
from utils.logger import logger


class EvalRunner:
    """评测执行引擎"""

    def __init__(self, agent: AgenticRAGAgent):
        self.agent = agent
        self.judge = LLMJudge(agent.llm_client)

    async def run(
        self,
        dataset: EvalDataset,
        concurrency: int = 3,
        top_k: Optional[int] = None,
        retrieval_only: bool = False,
    ) -> EvalReport:
        """
        执行完整评测流程

        Args:
            dataset: 评测数据集
            concurrency: 并发数
            top_k: 覆盖检索 top_k
            retrieval_only: 只评测检索，不评生成

        Returns:
            评测报告
        """
        total = len(dataset.questions)
        logger.info(f"{'='*60}")
        logger.info(f"开始评测: {dataset.name}，共 {total} 条问题")
        logger.info(f"并发数: {concurrency}，仅检索: {retrieval_only}")
        logger.info(f"{'='*60}")

        semaphore = asyncio.Semaphore(concurrency)
        results: list[EvalResult] = []
        completed = 0

        async def _eval_one(question) -> EvalResult:
            nonlocal completed
            async with semaphore:
                result = await self._evaluate_single(question, top_k, retrieval_only)
                completed += 1
                logger.info(
                    f"[{completed}/{total}] 完成: {question.question[:30]}... "
                    f"检索={result.retrieval_metrics.recall_at_k:.2f} "
                    f"生成={result.generation_metrics.faithfulness:.2f}"
                )
                return result

        # 并发执行所有评测
        tasks = [_eval_one(q) for q in dataset.questions]
        results = await asyncio.gather(*tasks, return_exceptions=False)

        # 过滤异常结果
        valid_results = [r for r in results if isinstance(r, EvalResult)]

        # 计算汇总
        summary = self._calculate_summary(valid_results)

        # 配置快照
        model_config = {
            "llm_model": settings.openai_model,
            "embedding_model": settings.embedding_model,
            "top_k": top_k or settings.top_k,
            "relevance_threshold": settings.relevance_threshold,
            "quality_threshold": settings.quality_threshold,
            "enable_retry": settings.enable_retry,
            "max_retries": settings.max_retries,
        }

        report = EvalReport(
            dataset_name=dataset.name,
            config_snapshot=model_config,
            total_questions=total,
            results=valid_results,
            summary=summary,
        )

        logger.info(f"{'='*60}")
        logger.info(f"评测完成!")
        logger.info(f"  通过率: {summary.pass_rate:.1%}")
        logger.info(f"  检索 Recall@K: {summary.avg_recall_at_k:.3f}")
        logger.info(f"  生成 忠实度: {summary.avg_faithfulness:.3f}")
        logger.info(f"  平均延迟: {summary.avg_latency_ms:.0f}ms")
        logger.info(f"  错误数: {summary.error_count}")
        logger.info(f"{'='*60}")

        return report

    async def _evaluate_single(
        self,
        question,
        top_k: Optional[int],
        retrieval_only: bool,
    ) -> EvalResult:
        """评测单条问题"""
        start_time = time.time()

        try:
            # 1. 调用 agent 获取回答（不使用对话记忆，避免干扰评测）
            answer_result = await self.agent.process_query(question.question)

            generated_answer = answer_result.answer
            processing_time_ms = (time.time() - start_time) * 1000

            # 2. 提取检索到的文档内容
            retrieved_docs = []
            if answer_result.organized_sources:
                for source_group in answer_result.organized_sources:
                    if isinstance(source_group, dict):
                        retrieved_docs.extend(source_group.get("documents", []))
                    elif hasattr(source_group, "documents"):
                        for doc in source_group.documents:
                            retrieved_docs.append(doc.content if hasattr(doc, "content") else str(doc))

            # 如果 organized_sources 没提取到，尝试从 sources 提取
            if not retrieved_docs and answer_result.sources:
                retrieved_docs = answer_result.sources

            # 3. 计算检索指标
            k = top_k or settings.top_k
            retrieval_metrics = calculate_retrieval_metrics(
                retrieved_docs=retrieved_docs,
                ground_truth_contexts=question.contexts,
                k=k,
            )

            # 4. 计算生成指标
            if retrieval_only:
                generation_metrics = GenerationMetrics()
            else:
                generation_metrics = await self.judge.judge_all(
                    question=question.question,
                    answer=generated_answer,
                    contexts=retrieved_docs,
                    ground_truth=question.ground_truth,
                )

            return EvalResult(
                question=question,
                generated_answer=generated_answer,
                retrieved_documents=retrieved_docs,
                retrieval_metrics=retrieval_metrics,
                generation_metrics=generation_metrics,
                latency_ms=round(processing_time_ms, 2),
            )

        except Exception as e:
            logger.error(f"评测问题 [{question.id}] 失败: {e}")
            return EvalResult(
                question=question,
                generated_answer="",
                retrieval_metrics=RetrievalMetrics(),
                generation_metrics=GenerationMetrics(),
                latency_ms=round((time.time() - start_time) * 1000, 2),
                error=str(e),
            )

    def _calculate_summary(self, results: list[EvalResult]) -> EvalSummary:
        """计算汇总统计"""
        if not results:
            return EvalSummary()

        n = len(results)
        error_count = sum(1 for r in results if r.error)
        valid_results = [r for r in results if not r.error]

        if not valid_results:
            return EvalSummary(error_count=error_count)

        # 检索指标平均值
        retrieval_all = [r.retrieval_metrics for r in valid_results]
        avg_retrieval = calculate_batch_retrieval_metrics(retrieval_all)

        # 生成指标平均值
        gen_faithfulness = sum(r.generation_metrics.faithfulness for r in valid_results) / len(valid_results)
        gen_relevancy = sum(r.generation_metrics.answer_relevancy for r in valid_results) / len(valid_results)
        gen_completeness = sum(r.generation_metrics.completeness for r in valid_results) / len(valid_results)
        gen_hallucination = sum(r.generation_metrics.hallucination_score for r in valid_results) / len(valid_results)

        # 通过率：忠实度 > 0.7 且相关性 > 0.7
        pass_count = sum(
            1 for r in valid_results
            if r.generation_metrics.faithfulness >= 0.7
            and r.generation_metrics.answer_relevancy >= 0.7
        )
        pass_rate = pass_count / len(valid_results) if valid_results else 0.0

        # 平均延迟
        avg_latency = sum(r.latency_ms for r in valid_results) / len(valid_results)

        return EvalSummary(
            avg_recall_at_k=avg_retrieval.recall_at_k,
            avg_mrr=avg_retrieval.mrr,
            avg_ndcg_at_k=avg_retrieval.ndcg_at_k,
            avg_precision_at_k=avg_retrieval.precision_at_k,
            avg_hit_rate=avg_retrieval.hit_rate,
            avg_faithfulness=round(gen_faithfulness, 4),
            avg_answer_relevancy=round(gen_relevancy, 4),
            avg_completeness=round(gen_completeness, 4),
            avg_hallucination=round(gen_hallucination, 4),
            avg_latency_ms=round(avg_latency, 2),
            error_count=error_count,
            pass_rate=round(pass_rate, 4),
        )
