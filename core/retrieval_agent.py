# -*- coding: utf-8 -*-
"""
智能检索 Agent (ReAct 模式)
流程：
  1. 直接进入 ReAct 循环
  2. 每步选择一种检索方式：vector / hybrid / mysql / web / tool
  3. 执行检索，vector+hybrid 结果精排
  4. 评估：信息是否充足？
  5. 不足 → 继续循环
  6. 返回最终结果
"""

from typing import Optional
from dataclasses import dataclass, field
from datetime import datetime

from core.llm_client import LLMClient
from core.retriever import Retriever
from core.reranker import Reranker
from knowledge.user_knowledge_store import UserKnowledgeStore
from models.schemas import QueryState, RetrievedDocument
from config.settings import settings
from utils.logger import logger


# ==================== MySQL 表结构 ====================

MYSQL_SCHEMA = """## 可用数据库表

### user_profiles（用户画像表）
| 列名 | 类型 | 说明 |
|------|------|------|
| id | BIGINT | 主键 |
| user_id | BIGINT | 用户ID（关联 users.id） |
| category | VARCHAR(50) | 分类: like/dislike/job/hobby/current_project/goal/other |
| content | VARCHAR(500) | 具体内容 |
| created_at | DATETIME | 创建时间 |
| updated_at | DATETIME | 更新时间 |

### users（用户表）
| 列名 | 类型 | 说明 |
|------|------|------|
| id | BIGINT | 主键 |
| username | VARCHAR(50) | 用户名 |
| nickname | VARCHAR(50) | 昵称 |
| role | VARCHAR(20) | 角色: admin/user |
| status | TINYINT | 状态: 0=禁用, 1=正常 |

### conversations（对话表）
| 列名 | 类型 | 说明 |
|------|------|------|
| id | BIGINT | 主键 |
| user_id | BIGINT | 用户ID |
| title | VARCHAR(200) | 对话标题 |
| message_count | INT | 消息数量 |

### messages（消息表）
| 列名 | 类型 | 说明 |
|------|------|------|
| id | BIGINT | 主键 |
| conversation_id | BIGINT | 对话ID |
| role | VARCHAR(20) | user/assistant |
| content | TEXT | 消息内容 |
| confidence | DECIMAL(3,2) | 置信度 |"""


@dataclass
class ReActStep:
    """单步 ReAct 记录"""
    thought: str
    action: str
    action_input: str
    observation: str


@dataclass
class RetrievalState:
    """检索过程状态"""
    query: str
    user_id: Optional[int] = None
    conversation_context: Optional[str] = None
    raw_documents: list[RetrievedDocument] = field(default_factory=list)
    reranked_documents: list[RetrievedDocument] = field(default_factory=list)
    supplement_documents: list[RetrievedDocument] = field(default_factory=list)
    queried_sources: list[str] = field(default_factory=list)
    react_history: list[ReActStep] = field(default_factory=list)
    iteration: int = 0
    max_iterations: int = 5
    web_usage: int = 0
    tool_usage: int = 0


class RetrievalAgent:
    """
    ReAct 检索 Agent
    直接进入 ReAct 循环，每步选择一种检索方式
    """

    def __init__(self, llm_client: LLMClient, retriever: Retriever, reranker: Reranker):
        self.llm = llm_client
        self.retriever = retriever
        self.reranker = reranker
        logger.info("ReAct 检索 Agent 初始化完成")

    async def retrieve(
        self,
        query_state: QueryState,
        conversation_context: Optional[str] = None,
    ) -> QueryState:
        """执行检索流程"""
        query = query_state.optimized_query or query_state.original_query
        logger.info(f"ReAct Agent 开始: {query}")

        state = RetrievalState(
            query=query,
            user_id=query_state.user_id,
            conversation_context=conversation_context,
        )

        # ===== ReAct 循环 =====
        logger.info("进入 ReAct 检索循环")

        while state.iteration < state.max_iterations:
            state.iteration += 1
            logger.info(f"--- ReAct 第 {state.iteration} 步 ---")

            # 决策
            decision = await self._think_and_decide(state)
            thought = decision.get("thought", "")
            action = decision.get("action", "stop")
            action_query = decision.get("query", "")

            logger.info(f"Thought: {thought}")
            logger.info(f"Action: {action} | Query: {action_query[:80]}...")

            if action == "stop":
                logger.info("Agent 决定停止检索")
                break

            # 检查使用次数限制
            if action == "web" and state.web_usage >= settings.web_max_usage:
                logger.warning(f"web 搜索已达上限 ({settings.web_max_usage})，跳过")
                continue
            if action == "tool" and state.tool_usage >= settings.tool_max_usage:
                logger.warning(f"tool 调用已达上限 ({settings.tool_max_usage})，跳过")
                continue

            # 执行
            new_docs = await self._execute_action(state, action, action_query)
            logger.info(f"Observation: 获取 {len(new_docs)} 条文档")

            state.react_history.append(ReActStep(
                thought=thought, action=action,
                action_input=action_query,
                observation=f"获取到 {len(new_docs)} 条文档",
            ))

            # 处理结果
            if new_docs:
                if action in ("vector", "hybrid"):
                    state.raw_documents.extend(new_docs)
                    state.raw_documents = self._deduplicate_documents(state.raw_documents)
                    state.reranked_documents = await self.reranker.rerank(
                        state.query, state.raw_documents
                    )
                    logger.info(f"  精排后: {len(state.reranked_documents)} 条")
                else:
                    state.supplement_documents.extend(new_docs)
                    state.supplement_documents = self._deduplicate_documents(state.supplement_documents)
                    logger.info(f"  补充文档: {len(state.supplement_documents)} 条")

            # 记录已使用的检索方式
            state.queried_sources.append(action)
            if action == "web":
                state.web_usage += 1
            elif action == "tool":
                state.tool_usage += 1

            # 评估
            eval_result = await self._evaluate(state)
            if eval_result.get("sufficient", False):
                logger.info("信息充足，停止检索")
                break

            # 记录信息缺口
            gaps = eval_result.get("gaps", [])
            if gaps:
                logger.info(f"信息缺口: {gaps}")

        # 合并最终结果
        all_docs = state.reranked_documents + state.supplement_documents
        query_state.retrieved_documents = self._deduplicate_documents(all_docs)

        logger.info(
            f"ReAct 完成 | 步骤: {state.iteration} | "
            f"已查: {state.queried_sources} | "
            f"精排: {len(state.reranked_documents)} | "
            f"补充: {len(state.supplement_documents)} | "
            f"最终: {len(query_state.retrieved_documents)}"
        )
        return query_state

    # ==================== ReAct 核心 ====================

    async def _think_and_decide(self, state: RetrievalState) -> dict:
        """Thought + Action: 决定下一步检索策略"""
        history_text = self._format_history(state)
        all_docs = state.reranked_documents + state.supplement_documents
        gathered_summary = self._summarize(all_docs)

        # 计算剩余使用次数
        web_remaining = settings.web_max_usage - state.web_usage
        tool_remaining = settings.tool_max_usage - state.tool_usage

        system_prompt = f"""你是智能检索 Agent。你的任务是根据用户查询，逐步检索信息直到能完整回答问题。

## 工作模式

你采用 ReAct（Reasoning + Acting）模式：
1. **思考**：分析当前已有什么信息，还缺什么信息
2. **行动**：选择一种检索方式获取缺失信息
3. **观察**：查看检索结果，判断是否足够
4. **循环**：如果信息不足，继续下一轮

## 可用检索方式（每步只能选一个）

1. **vector** — 纯向量语义检索
   - 适用：语义理解、模糊查询、概念性问题
   - query: 一句简洁的语义查询（10-30字）

2. **hybrid** — 向量+BM25 混合检索
   - 适用：一般知识问答，兼顾语义和关键词
   - query: 检索查询词（10-30字）

3. **mysql** — MySQL 结构化查询
   - 适用：用户画像、结构化数据
   - query: 完整 SQL 语句

4. **graph** — Neo4j 知识图谱检索
   - 适用：实体关系查询、多跳推理、"谁和谁的关系"、"X 涉及哪些方面"
   - query: 要查找的实体名称（简洁）
   - 注意：需要图谱中已有数据才能返回结果

5. **web** — 网络实时搜索（剩余 {web_remaining} 次）
   - 适用：最新信息、实时数据、时事新闻
   - query: 搜索引擎查询词（10-20字）

6. **tool** — 工具调用（剩余 {tool_remaining} 次）
   - 适用：需要调用外部工具获取信息
   - query: 工具名称
   - 可用工具:
     - get_current_time: 获取当前日期和时间（年月日、星期、时分秒）

7. **stop** — 停止检索，信息已足够

## 任务分解原则

对于复杂查询，将其分解为多个子任务逐步执行：
- 先检索核心信息，再补充细节
- 如果一个检索方式没找到，换另一种方式尝试
- 不要重复已经做过的检索（查看已执行步骤）

## MySQL 表结构

{MYSQL_SCHEMA}

## 输出格式（严格 JSON）

{{
    "thought": "分析当前状态：已有什么信息，还缺什么，为什么选择这个 Action",
    "action": "vector|hybrid|mysql|web|tool|stop",
    "query": "针对所选 action 的精确查询词/SQL"
}}"""

        prompt_parts = []
        if state.user_id is not None:
            prompt_parts.append(f"## 当前用户\nuser_id = {state.user_id}")
        if state.conversation_context:
            prompt_parts.append(f"## 对话历史\n{state.conversation_context}")
        prompt_parts.append(f"## 用户查询\n{state.query}")
        prompt_parts.append(f"## 当前已收集的信息\n{gathered_summary}")
        if history_text:
            prompt_parts.append(f"## 已执行步骤（不要重复）\n{history_text}")
        prompt_parts.append(f"## 检索方式使用统计\nvector/hybrid: 无限次 | web: {state.web_usage}/{settings.web_max_usage} | tool: {state.tool_usage}/{settings.tool_max_usage}")

        result = await self.llm.generate_json(
            prompt="\n\n".join(prompt_parts),
            system_prompt=system_prompt,
            temperature=0.1,
        )

        return result

    async def _evaluate(self, state: RetrievalState) -> dict:
        """评估当前信息是否充足"""
        all_docs = state.reranked_documents + state.supplement_documents
        summary = self._summarize(all_docs)

        system_prompt = """你是信息完整性评估专家。判断当前收集的信息是否足以回答用户查询。

## 判断标准

**充足**：
- 信息覆盖查询的核心方面
- 能给出有价值的回答
- 关键数据和事实已具备

**不足**：
- 缺少关键信息
- 信息过于片面
- 需要更多细节或数据支撑

## 输出格式（严格 JSON）
{"sufficient": true/false, "coverage_score": 0.0-1.0, "gaps": ["缺口1", "缺口2"]}"""

        prompt_parts = []
        if state.conversation_context:
            prompt_parts.append(f"## 对话历史\n{state.conversation_context}")
        prompt_parts.append(f"## 用户查询\n{state.query}")
        prompt_parts.append(f"## 当前收集的信息（共 {len(all_docs)} 条）\n{summary}")

        result = await self.llm.generate_json(
            prompt="\n\n".join(prompt_parts),
            system_prompt=system_prompt,
            temperature=0.1,
        )

        return result

    # ==================== Action 执行 ====================

    async def _execute_action(
        self, state: RetrievalState, action: str, action_query: str
    ) -> list[RetrievedDocument]:
        """执行单个检索动作"""
        try:
            if action == "vector":
                return await self._do_vector_search(state, action_query)
            elif action == "hybrid":
                return await self._do_hybrid_search(state, action_query)
            elif action == "mysql":
                return await self.retriever.mysql_raw_query(action_query)
            elif action == "graph":
                return await self.retriever.graph_search(action_query, user_id=state.user_id)
            elif action == "web":
                return await self.retriever.web_search(action_query)
            elif action == "tool":
                return await self._do_tool_call(state, action_query)
            else:
                logger.warning(f"未知 Action: {action}")
                return []
        except Exception as e:
            logger.error(f"执行 {action} 失败: {e}")
            return []

    async def _do_vector_search(
        self, state: RetrievalState, query: str
    ) -> list[RetrievedDocument]:
        """纯向量检索"""
        query_state = QueryState(
            original_query=query,
            optimized_query=query,
            user_id=state.user_id,
        )
        user_kb = UserKnowledgeStore(state.user_id) if state.user_id else None
        docs = await self.retriever.vector_search(query_state, user_knowledge_store=user_kb)
        logger.info(f"  vector [{query}]: {len(docs)} 条")
        return docs

    async def _do_hybrid_search(
        self, state: RetrievalState, query: str
    ) -> list[RetrievedDocument]:
        """混合检索：向量 + BM25，按权重融合"""
        query_state = QueryState(
            original_query=query,
            optimized_query=query,
            user_id=state.user_id,
        )

        user_kb = UserKnowledgeStore(state.user_id) if state.user_id else None

        # 并行执行向量和 BM25 检索
        vector_docs = await self.retriever.vector_search(query_state, user_knowledge_store=user_kb)
        bm25_docs = await self.retriever.bm25_search(query, user_knowledge_store=user_kb)

        logger.info(f"  hybrid vector: {len(vector_docs)} 条 | bm25: {len(bm25_docs)} 条")

        # 融合分数
        vector_weight = settings.hybrid_vector_weight
        bm25_weight = 1.0 - vector_weight

        # 建立文档索引
        doc_map = {}
        for doc in vector_docs:
            key = doc.content[:100]
            doc_map[key] = doc
            doc.score = doc.score * vector_weight

        for doc in bm25_docs:
            key = doc.content[:100]
            if key in doc_map:
                # 同一文档，合并分数
                doc_map[key].score += doc.score * bm25_weight
            else:
                doc.score = doc.score * bm25_weight
                doc_map[key] = doc

        # 按融合分数排序
        merged = sorted(doc_map.values(), key=lambda x: x.score, reverse=True)
        logger.info(f"  hybrid 融合后: {len(merged)} 条")
        return merged

    async def _do_tool_call(
        self, state: RetrievalState, action_query: str
    ) -> list[RetrievedDocument]:
        """工具调用"""
        tool_name = action_query.strip().lower()
        logger.info(f"工具调用: {tool_name}")

        if tool_name == "get_current_time":
            return self._tool_get_current_time()
        else:
            logger.warning(f"未知工具: {tool_name}")
            return []

    @staticmethod
    def _tool_get_current_time() -> list[RetrievedDocument]:
        """获取当前时间"""
        now = datetime.now()
        weekdays = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
        time_str = (
            f"当前时间：{now.strftime('%Y年%m月%d日')} "
            f"{weekdays[now.weekday()]} "
            f"{now.strftime('%H:%M:%S')}"
        )
        return [RetrievedDocument(
            content=time_str,
            source="tool",
            score=1.0,
            metadata={"tool": "get_current_time"},
        )]

    # ==================== 工具方法 ====================

    def _deduplicate_documents(self, docs: list[RetrievedDocument]) -> list[RetrievedDocument]:
        """文档去重，基于内容前100字符"""
        seen = set()
        unique = []
        for doc in docs:
            key = doc.content[:100]
            if key not in seen:
                seen.add(key)
                unique.append(doc)
        return unique

    def _format_history(self, state: RetrievalState) -> str:
        if not state.react_history:
            return ""
        lines = []
        for i, step in enumerate(state.react_history, 1):
            lines.append(f"Step {i}: Action={step.action} | Query={step.action_input[:50]} | Result={step.observation}")
        return "\n".join(lines)

    def _summarize(self, docs: list[RetrievedDocument]) -> str:
        if not docs:
            return "暂无。"
        lines = []
        for i, doc in enumerate(docs[:10]):
            preview = doc.content[:200]
            if len(doc.content) > 200:
                preview += "..."
            lines.append(f"[{i+1}] ({doc.source}) score={doc.score:.3f} | {preview}")
        return "\n".join(lines)
