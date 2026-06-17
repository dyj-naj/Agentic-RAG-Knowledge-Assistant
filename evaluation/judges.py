# -*- coding: utf-8 -*-
"""
LLM-as-Judge 评判器
使用 LLM 对 RAG 系统的生成质量进行自动化评分
"""

from core.llm_client import LLMClient
from evaluation.schemas import GenerationMetrics
from utils.logger import logger


class LLMJudge:
    """LLM 评判器，用于自动化评分"""

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client

    async def judge_all(
        self,
        question: str,
        answer: str,
        contexts: list[str],
        ground_truth: str,
    ) -> GenerationMetrics:
        """
        一次性评判所有生成指标（减少 LLM 调用次数）

        Args:
            question: 用户问题
            answer: 系统生成的答案
            contexts: 检索到的文档内容
            ground_truth: 标准答案

        Returns:
            GenerationMetrics 包含所有评分
        """
        context_text = "\n".join(f"[{i+1}] {c[:500]}" for i, c in enumerate(contexts[:5]))

        system_prompt = """你是 RAG 系统质量评估专家。对 AI 生成的答案进行多维度评分。

## 评分维度（每个维度独立打 0.0~1.0 分）

1. **faithfulness（忠实度）**：答案中的事实性陈述是否都有检索文档支撑？
   - 1.0 = 每句话都有文档支撑
   - 0.0 = 大量无支撑的陈述

2. **answer_relevancy（相关性）**：答案是否直接回答了用户的问题？
   - 1.0 = 完美回答了问题
   - 0.0 = 完全答非所问

3. **completeness（完整性）**：对比标准答案，答案是否覆盖了所有关键要点？
   - 1.0 = 覆盖了标准答案的所有要点
   - 0.0 = 完全遗漏关键信息

4. **hallucination_score（幻觉程度）**：答案中无中生有的信息比例
   - 0.0 = 无幻觉
   - 1.0 = 大量幻觉

## 输出格式（严格 JSON，不要输出其他内容）

{
    "faithfulness": 0.0,
    "answer_relevancy": 0.0,
    "completeness": 0.0,
    "hallucination_score": 0.0,
    "reasoning": "简要评分理由（一句话）"
}"""

        prompt = f"""## 用户问题
{question}

## 检索到的参考文档
{context_text if contexts else "无参考文档"}

## 标准答案
{ground_truth}

## AI 生成的答案
{answer}

请对 AI 生成的答案进行多维度评分。"""

        try:
            result = await self.llm.generate_json(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.1,
            )

            return GenerationMetrics(
                faithfulness=_clamp_score(result.get("faithfulness", 0.5)),
                answer_relevancy=_clamp_score(result.get("answer_relevancy", 0.5)),
                completeness=_clamp_score(result.get("completeness", 0.5)),
                hallucination_score=_clamp_score(result.get("hallucination_score", 0.5)),
            )
        except Exception as e:
            logger.error(f"LLM Judge 评分失败: {e}")
            return GenerationMetrics(
                faithfulness=0.5,
                answer_relevancy=0.5,
                completeness=0.5,
                hallucination_score=0.5,
            )

    async def judge_faithfulness(
        self, answer: str, contexts: list[str]
    ) -> float:
        """单独评判忠实度"""
        context_text = "\n".join(f"[{i+1}] {c[:500]}" for i, c in enumerate(contexts[:5]))

        system_prompt = """你是忠实度检测专家。逐句审查答案，判断每句话是否有检索文档支撑。

## 判定标准
- 有支撑：检索文档中有明确对应信息
- 无支撑（幻觉）：检索文档中完全没有提及，或与文档矛盾
- 合理推断：基于文档信息合理推断，非直接陈述但逻辑成立

## 输出格式（严格 JSON）

{
    "faithfulness_score": 0.0-1.0,
    "supported_count": 0,
    "unsupported_count": 0,
    "total_claims": 0
}"""

        prompt = f"""## 检索到的参考文档
{context_text if contexts else "无参考文档"}

## 答案
{answer}

请评估答案的忠实度。"""

        try:
            result = await self.llm.generate_json(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.1,
            )
            return _clamp_score(result.get("faithfulness_score", 0.5))
        except Exception as e:
            logger.error(f"忠实度评判失败: {e}")
            return 0.5

    async def judge_completeness(
        self, question: str, answer: str, ground_truth: str
    ) -> float:
        """单独评判完整性"""
        system_prompt = """你是完整性评估专家。对比标准答案，检查 AI 答案是否覆盖了所有关键要点。

## 评估步骤
1. 从标准答案中提取关键要点（3-7 个）
2. 检查 AI 答案是否覆盖了每个要点
3. 计算覆盖率

## 输出格式（严格 JSON）

{
    "completeness_score": 0.0-1.0,
    "key_points": ["要点1", "要点2"],
    "covered_points": ["已覆盖的要点"],
    "missing_points": ["遗漏的要点"]
}"""

        prompt = f"""## 用户问题
{question}

## 标准答案
{ground_truth}

## AI 生成的答案
{answer}

请评估答案的完整性。"""

        try:
            result = await self.llm.generate_json(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.1,
            )
            return _clamp_score(result.get("completeness_score", 0.5))
        except Exception as e:
            logger.error(f"完整性评判失败: {e}")
            return 0.5


def _clamp_score(score) -> float:
    """将分数限制在 0.0~1.0 范围内"""
    try:
        return max(0.0, min(1.0, float(score)))
    except (TypeError, ValueError):
        return 0.5
