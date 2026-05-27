# -*- coding: utf-8 -*-
"""
评估模块
负责 Self-RAG 的答案质量检测
"""

from typing import Optional
from core.llm_client import LLMClient
from models.schemas import (
    QueryState,
    QualityCheckResult,
    QualityIssue,
)
from config.settings import settings
from utils.logger import logger


class Evaluator:
    """答案质量评估器"""

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client
        logger.info("质量评估器初始化完成")

    async def evaluate(
        self,
        query_state: QueryState,
        conversation_context: Optional[str] = None,
    ) -> QualityCheckResult:
        """
        评估答案质量

        Args:
            query_state: 查询状态对象
            conversation_context: 对话历史上下文

        Returns:
            质量检查结果
        """
        query = query_state.original_query
        answer = query_state.final_answer
        documents = query_state.retrieved_documents

        logger.info("开始答案质量评估")

        try:
            context = self._build_context_for_evaluation(documents)
            result = await self._evaluate_with_llm(
                query, answer, context, conversation_context
            )

            logger.info(
                f"质量评估完成，得分: {result.quality_score}, "
                f"是否可接受: {result.is_acceptable}"
            )
            return result

        except Exception as e:
            logger.error(f"质量评估失败: {e}")
            return QualityCheckResult(
                is_acceptable=True,
                quality_score=0.5,
                feedback="质量评估失败，默认通过",
            )

    async def _evaluate_with_llm(
        self,
        query: str,
        answer: str,
        context: str,
        conversation_context: Optional[str] = None,
    ) -> QualityCheckResult:
        """使用 LLM 进行质量评估"""
        system_prompt = """你是答案质量评估专家。对 AI 生成的答案进行严格质量检测。

## 评估维度（逐项打分）

1. **相关性（最重要）**：答案是否直接回答了用户的问题？答非所问直接判不合格
2. **幻觉**：答案中的事实性陈述是否有参考资料支撑？无支撑即为幻觉
3. **完整性**：是否回答了问题的所有方面？遗漏关键信息扣分
4. **信息缺失**：是否缺少关键数据、时间、条件等限定信息
5. **逻辑性**：答案内部是否存在矛盾或推理错误

## 关键判定规则

- 如果参考资料与用户问题主题完全无关，即使答案写得好，也必须判定为不合格（is_acceptable=false）
- 如果答案承认"无法回答"或"资料中没有"，但参考资料确实无关，quality_score 应低于 0.5
- 答非所问是严重问题，直接 is_acceptable=false

## 评分标准

- 0.9-1.0：优秀，答案直接、准确、完整地回答了问题
- 0.7-0.9：合格，答案基本回答了问题，有小瑕疵
- 0.5-0.7：一般，答案部分相关但不够准确或完整
- 0.0-0.5：不合格，答案与问题无关或存在严重问题

## 输出格式（严格 JSON）

{
    "is_acceptable": true/false,
    "quality_score": 0.0-1.0,
    "issues": ["hallucination", "incomplete", "inconsistent", "missing_info", "logic_error"],
    "feedback": "总体评价（一句话）",
    "suggestions": ["具体改进建议1", "具体改进建议2"]
}"""

        prompt_parts = []
        if conversation_context:
            prompt_parts.append(f"## 对话历史\n{conversation_context}")
        prompt_parts.append(f"## 用户问题\n{query}")
        prompt_parts.append(f"## 参考资料\n{context}")
        prompt_parts.append(f"## AI 生成的答案\n{answer}")
        prompt_parts.append("请对上述答案进行质量评估。")

        prompt = "\n\n".join(prompt_parts)

        result = await self.llm.generate_json(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=0.1,
        )

        issues = []
        for issue_str in result.get("issues", []):
            try:
                issue = QualityIssue(issue_str)
                issues.append(issue)
            except ValueError:
                pass

        return QualityCheckResult(
            is_acceptable=result.get("is_acceptable", True),
            quality_score=result.get("quality_score", 0.5),
            issues=issues,
            feedback=result.get("feedback", ""),
            suggestions=result.get("suggestions", []),
        )

    def _build_context_for_evaluation(
        self,
        documents: list,
        max_length: int = 3000,
    ) -> str:
        """构建用于评估的参考资料摘要"""
        if not documents:
            return "暂无参考资料。"

        context_parts = []
        current_length = 0

        for i, doc in enumerate(documents[:5]):
            doc_text = f"[{i+1}] {doc.content[:500]}\n"
            if current_length + len(doc_text) > max_length:
                break
            context_parts.append(doc_text)
            current_length += len(doc_text)

        return "\n".join(context_parts)

    async def check_hallucination(
        self,
        answer: str,
        context: str,
    ) -> dict:
        """专项幻觉检测"""
        system_prompt = """你是幻觉检测专家。逐句检查答案，判断每句话是否有参考资料支撑。

## 判定标准

- 有支撑：参考资料中有明确对应信息
- 无支撑（幻觉）：参考资料中完全没有提及，或与参考资料矛盾
- 推断：基于参考资料合理推断，但非直接陈述

## 输出格式（严格 JSON）

{
    "has_hallucination": true/false,
    "hallucination_score": 0.0-1.0,
    "hallucinated_claims": [{"claim": "幻觉陈述", "reason": "依据"}],
    "supported_claims": [{"claim": "有支撑陈述", "source": "参考资料编号"}]
}"""

        prompt = f"""## 参考资料
{context}

## 答案
{answer}

请逐句检查答案中是否存在幻觉。"""

        result = await self.llm.generate_json(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=0.1,
        )

        return result

    async def check_completeness(
        self,
        query: str,
        answer: str,
    ) -> dict:
        """检查答案完整性"""
        system_prompt = """检查答案是否完整回答了用户问题。

## 评估标准

1. 问题的所有方面是否都已回答
2. 是否提供了足够的细节和数据
3. 是否有遗漏的重要信息

## 输出格式（严格 JSON）

{
    "is_complete": true/false,
    "completeness_score": 0.0-1.0,
    "missing_aspects": ["遗漏方面1", "遗漏方面2"],
    "suggestions": ["建议补充内容"]
}"""

        prompt = f"""## 用户问题
{query}

## 答案
{answer}

请检查答案的完整性。"""

        result = await self.llm.generate_json(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=0.1,
        )

        return result
