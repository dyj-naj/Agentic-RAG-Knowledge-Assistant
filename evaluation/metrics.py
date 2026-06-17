# -*- coding: utf-8 -*-
"""
评测指标计算
实现检索质量指标和文本相似度匹配
"""

import math
from difflib import SequenceMatcher
from evaluation.schemas import RetrievalMetrics


def _text_similarity(text_a: str, text_b: str) -> float:
    """
    计算两段文本的相似度（基于 SequenceMatcher）
    用于判断检索结果是否命中标准文档

    Returns:
        0.0 ~ 1.0 的相似度分数
    """
    if not text_a or not text_b:
        return 0.0

    # 先检查子串包含关系（短文本被长文本包含也算命中）
    a_clean = text_a.strip()
    b_clean = text_b.strip()
    if a_clean in b_clean or b_clean in a_clean:
        return 1.0

    # 基于 SequenceMatcher 的相似度
    return SequenceMatcher(None, a_clean, b_clean).ratio()


def _is_relevant(retrieved_doc: str, ground_truth_context: str, threshold: float = 0.3) -> bool:
    """判断检索文档是否命中标准文档"""
    return _text_similarity(retrieved_doc, ground_truth_context) >= threshold


def calculate_retrieval_metrics(
    retrieved_docs: list[str],
    ground_truth_contexts: list[str],
    k: int = 5,
    similarity_threshold: float = 0.3,
) -> RetrievalMetrics:
    """
    计算检索质量指标

    Args:
        retrieved_docs: 检索返回的文档内容列表（已按相关性排序）
        ground_truth_contexts: 标准参考文档列表
        k: 用于 @k 指标的截断值
        similarity_threshold: 文本匹配的相似度阈值

    Returns:
        RetrievalMetrics 指标结果
    """
    if not ground_truth_contexts:
        return RetrievalMetrics(
            recall_at_k=1.0, mrr=1.0, ndcg_at_k=1.0,
            precision_at_k=1.0, hit_rate=1.0,
        )

    if not retrieved_docs:
        return RetrievalMetrics()

    top_k_docs = retrieved_docs[:k]

    # 计算每个标准文档的最佳匹配排名
    relevance_scores = []  # (rank, score) for each ground_truth context
    for gt_ctx in ground_truth_contexts:
        best_rank = 0  # 0 表示未命中
        best_score = 0.0
        for rank, doc in enumerate(top_k_docs, 1):
            sim = _text_similarity(doc, gt_ctx)
            if sim >= similarity_threshold and sim > best_score:
                best_rank = rank
                best_score = sim
        relevance_scores.append((best_rank, best_score))

    # Recall@K: 命中的标准文档数 / 总标准文档数
    hits = sum(1 for rank, _ in relevance_scores if rank > 0)
    recall_at_k = hits / len(ground_truth_contexts)

    # MRR: 第一个命中的倒数排名
    mrr_values = []
    for rank, _ in relevance_scores:
        if rank > 0:
            mrr_values.append(1.0 / rank)
    mrr = sum(mrr_values) / len(ground_truth_contexts) if mrr_values else 0.0

    # Precision@K: 命中数 / k
    precision_at_k = hits / k if k > 0 else 0.0

    # Hit Rate: 是否至少命中一个
    hit_rate = 1.0 if hits > 0 else 0.0

    # NDCG@K
    ndcg_at_k = _calculate_ndcg(relevance_scores, k)

    return RetrievalMetrics(
        recall_at_k=round(recall_at_k, 4),
        mrr=round(mrr, 4),
        ndcg_at_k=round(ndcg_at_k, 4),
        precision_at_k=round(precision_at_k, 4),
        hit_rate=round(hit_rate, 4),
    )


def _calculate_ndcg(relevance_scores: list[tuple[int, float]], k: int) -> float:
    """
    计算 NDCG@K

    relevance_scores: [(rank, similarity_score), ...] 对每个标准文档
        rank > 0 表示命中，rank=0 表示未命中
    """
    # DCG: 用命中的相似度作为相关性分数
    dcg = 0.0
    for rank, sim_score in relevance_scores:
        if rank > 0:
            # relevance = sim_score (0~1), position = rank
            dcg += sim_score / math.log2(rank + 1)

    # IDCG: 理想情况（所有标准文档都在第1位命中）
    ideal_scores = sorted([s for _, s in relevance_scores], reverse=True)
    idcg = 0.0
    for i, score in enumerate(ideal_scores):
        idcg += score / math.log2(i + 2)  # i+2 因为 log2(1) = 0

    if idcg == 0:
        return 0.0

    return dcg / idcg


def calculate_batch_retrieval_metrics(
    all_metrics: list[RetrievalMetrics],
) -> RetrievalMetrics:
    """批量计算检索指标的平均值"""
    if not all_metrics:
        return RetrievalMetrics()

    n = len(all_metrics)
    return RetrievalMetrics(
        recall_at_k=round(sum(m.recall_at_k for m in all_metrics) / n, 4),
        mrr=round(sum(m.mrr for m in all_metrics) / n, 4),
        ndcg_at_k=round(sum(m.ndcg_at_k for m in all_metrics) / n, 4),
        precision_at_k=round(sum(m.precision_at_k for m in all_metrics) / n, 4),
        hit_rate=round(sum(m.hit_rate for m in all_metrics) / n, 4),
    )
