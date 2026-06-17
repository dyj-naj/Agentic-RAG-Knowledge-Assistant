# -*- coding: utf-8 -*-
"""
Neo4j 图数据库存储模块
负责知识图谱的存储、查询和管理
图结构：
  (:Document {doc_id, content, source, file_name, chunk_index, user_id})
  (:Entity {name, type, user_id})
  (:Document)-[:MENTIONS]->(:Entity)
  (:Entity)-[:RELATED_TO {relation}]->(:Entity)
"""

from typing import Optional
from neo4j import AsyncGraphDatabase, AsyncDriver

from config.settings import settings
from models.schemas import RetrievedDocument
from utils.logger import logger


class Neo4jStore:
    """
    Neo4j 图数据库管理类
    提供图谱存储、实体检索、邻居遍历等操作
    """

    def __init__(self):
        """初始化 Neo4j 异步驱动连接"""
        self.driver: AsyncDriver = AsyncGraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password),
            database=settings.neo4j_database,
        )
        self.database = settings.neo4j_database
        logger.info(f"Neo4j 连接初始化: {settings.neo4j_uri}")

    async def verify_connectivity(self):
        """验证连接是否可用"""
        try:
            await self.driver.verify_connectivity()
            logger.info("Neo4j 连接验证成功")
            return True
        except Exception as e:
            logger.error(f"Neo4j 连接验证失败: {e}")
            return False

    async def ensure_constraints(self):
        """创建唯一性约束和索引（幂等操作）"""
        constraints = [
            (
                "CREATE CONSTRAINT doc_id_unique IF NOT EXISTS "
                "FOR (d:Document) REQUIRE d.doc_id IS UNIQUE"
            ),
            (
                "CREATE CONSTRAINT entity_unique IF NOT EXISTS "
                "FOR (e:Entity) REQUIRE (e.name, e.user_id) IS UNIQUE"
            ),
            "CREATE INDEX doc_user_idx IF NOT EXISTS FOR (d:Document) ON (d.user_id)",
            "CREATE INDEX entity_user_idx IF NOT EXISTS FOR (e:Entity) ON (e.user_id)",
            "CREATE INDEX entity_name_idx IF NOT EXISTS FOR (e:Entity) ON (e.name)",
        ]
        async with self.driver.session(database=self.database) as session:
            for cypher in constraints:
                try:
                    await session.run(cypher)
                except Exception as e:
                    logger.warning(f"约束创建跳过（可能已存在）: {e}")
        logger.info("Neo4j 约束和索引初始化完成")

    async def add_document_entities(
        self,
        doc_id: str,
        content: str,
        entities: list[dict],
        relations: list[dict],
        user_id: Optional[int] = None,
        source: str = "unknown",
        file_name: str = "",
        chunk_index: int = 0,
    ):
        """
        写入文档节点及其关联的实体和关系

        Args:
            doc_id: 文档唯一标识（与 Qdrant 中的 doc_id 对应）
            content: 文档文本内容
            entities: 实体列表 [{"name": "xxx", "type": "concept"}, ...]
            relations: 关系列表 [{"source": "xxx", "target": "yyy", "relation": "包含"}, ...]
            user_id: 用户 ID（用于多租户隔离）
            source: 文档来源
            file_name: 文件名
            chunk_index: 块索引
        """
        if not entities:
            return

        # None 转为 0，表示全局/共享数据（Neo4j 唯一约束不允许 null）
        uid = user_id if user_id is not None else 0

        async with self.driver.session(database=self.database) as session:
            # 1. 创建 Document 节点
            await session.run(
                """
                MERGE (d:Document {doc_id: $doc_id})
                SET d.content    = $content,
                    d.source     = $source,
                    d.file_name  = $file_name,
                    d.chunk_index = $chunk_index,
                    d.user_id    = $user_id,
                    d.created_at = datetime()
                """,
                doc_id=doc_id,
                content=content,
                source=source,
                file_name=file_name,
                chunk_index=chunk_index,
                user_id=uid,
            )

            # 2. 创建 Entity 节点 + MENTIONS 关系
            for ent in entities:
                await session.run(
                    """
                    MERGE (e:Entity {name: $name, user_id: $user_id})
                    SET e.type = $type
                    WITH e
                    MATCH (d:Document {doc_id: $doc_id})
                    MERGE (d)-[:MENTIONS]->(e)
                    """,
                    name=ent["name"],
                    type=ent.get("type", "concept"),
                    user_id=uid,
                    doc_id=doc_id,
                )

            # 3. 创建 Entity 之间的 RELATED_TO 关系
            for rel in relations:
                await session.run(
                    """
                    MATCH (a:Entity {name: $src, user_id: $user_id})
                    MATCH (b:Entity {name: $tgt, user_id: $user_id})
                    MERGE (a)-[r:RELATED_TO]->(b)
                    SET r.relation = $relation
                    """,
                    src=rel["source"],
                    tgt=rel["target"],
                    relation=rel.get("relation", "related"),
                    user_id=uid,
                )

        logger.debug(
            f"图谱写入完成: doc_id={doc_id}, "
            f"entities={len(entities)}, relations={len(relations)}"
        )

    async def search_by_entities(
        self,
        entity_names: list[str],
        user_id: Optional[int] = None,
        max_hops: int = 2,
        limit: int = 10,
    ) -> list[RetrievedDocument]:
        """
        根据实体名称在图谱中搜索关联文档

        先找直接 MENTIONS 的文档，再按 max_hops 做多跳扩展。

        Args:
            entity_names: 实体名称列表
            user_id: 用户 ID
            max_hops: 最大跳数（1=直接关联，2=两跳邻居）
            limit: 返回文档数上限

        Returns:
            检索到的文档列表
        """
        if not entity_names:
            return []

        # None 转为 0，与写入时保持一致
        uid = user_id if user_id is not None else 0

        documents = []
        seen_ids = set()

        async with self.driver.session(database=self.database) as session:
            # 第 1 步：直接 MENTIONS 关联的文档（1 跳）
            result = await session.run(
                """
                MATCH (e:Entity)<-[:MENTIONS]-(d:Document)
                WHERE e.name IN $names AND e.user_id = $user_id
                RETURN DISTINCT d.doc_id AS doc_id,
                                d.content AS content,
                                d.source AS source,
                                d.file_name AS file_name
                LIMIT $limit
                """,
                names=entity_names,
                user_id=uid,
                limit=limit,
            )
            records = await result.data()
            for rec in records:
                if rec["doc_id"] not in seen_ids:
                    seen_ids.add(rec["doc_id"])
                    documents.append(RetrievedDocument(
                        content=rec["content"],
                        source="graph",
                        score=1.0,
                        metadata={"file_name": rec.get("file_name", ""), "hops": 1},
                        doc_id=rec["doc_id"],
                    ))

            # 第 2 步：多跳扩展（RELATED_TO -> MENTIONS）
            if max_hops >= 2 and len(documents) < limit:
                hops = max_hops - 1
                result = await session.run(
                    f"""
                    MATCH (e:Entity)-[:RELATED_TO*1..{hops}]-(e2:Entity)<-[:MENTIONS]-(d:Document)
                    WHERE e.name IN $names AND e.user_id = $user_id
                    AND NOT d.doc_id IN $seen_ids
                    RETURN DISTINCT d.doc_id AS doc_id,
                                    d.content AS content,
                                    d.source AS source,
                                    d.file_name AS file_name
                    LIMIT $limit
                    """,
                    names=entity_names,
                    user_id=uid,
                    seen_ids=list(seen_ids),
                    limit=limit - len(documents),
                )
                records = await result.data()
                for rec in records:
                    if rec["doc_id"] not in seen_ids:
                        seen_ids.add(rec["doc_id"])
                        documents.append(RetrievedDocument(
                            content=rec["content"],
                            source="graph",
                            score=0.8,
                            metadata={"file_name": rec.get("file_name", ""), "hops": 2},
                            doc_id=rec["doc_id"],
                        ))

        logger.info(f"图检索到 {len(documents)} 个文档 (实体: {entity_names[:5]})")
        return documents

    async def delete_by_doc_id(self, doc_id: str):
        """删除文档节点及其孤立的实体节点"""
        async with self.driver.session(database=self.database) as session:
            # 删除文档节点（MENTIONS 关系自动删除）
            await session.run(
                "MATCH (d:Document {doc_id: $doc_id}) DETACH DELETE d",
                doc_id=doc_id,
            )
            # 清理没有 MENTIONS 关系的孤立实体
            await session.run(
                """
                MATCH (e:Entity)
                WHERE NOT ()-[:MENTIONS]->(e)
                DETACH DELETE e
                """,
            )

    async def delete_by_user(self, user_id: int):
        """删除用户的所有图谱数据"""
        async with self.driver.session(database=self.database) as session:
            await session.run(
                """
                MATCH (d:Document {user_id: $user_id})
                DETACH DELETE d
                """,
                user_id=user_id,
            )
            await session.run(
                """
                MATCH (e:Entity {user_id: $user_id})
                DETACH DELETE e
                """,
                user_id=user_id,
            )
        logger.info(f"已删除用户 {user_id} 的图谱数据")

    async def get_stats(self, user_id: Optional[int] = None) -> dict:
        """获取图谱统计信息"""
        async with self.driver.session(database=self.database) as session:
            if user_id is not None:
                doc_result = await session.run(
                    "MATCH (d:Document {user_id: $u}) RETURN count(d) AS cnt",
                    u=user_id,
                )
                ent_result = await session.run(
                    "MATCH (e:Entity {user_id: $u}) RETURN count(e) AS cnt",
                    u=user_id,
                )
                rel_result = await session.run(
                    "MATCH (e:Entity {user_id: $u})-[r:RELATED_TO]->() RETURN count(r) AS cnt",
                    u=user_id,
                )
            else:
                doc_result = await session.run(
                    "MATCH (d:Document) RETURN count(d) AS cnt"
                )
                ent_result = await session.run(
                    "MATCH (e:Entity) RETURN count(e) AS cnt"
                )
                rel_result = await session.run(
                    "MATCH ()-[r:RELATED_TO]->() RETURN count(r) AS cnt"
                )

            doc_count = (await doc_result.single())["cnt"]
            ent_count = (await ent_result.single())["cnt"]
            rel_count = (await rel_result.single())["cnt"]

        return {
            "documents": doc_count,
            "entities": ent_count,
            "relations": rel_count,
        }

    async def close(self):
        """关闭 Neo4j 连接"""
        await self.driver.close()
        logger.info("Neo4j 连接已关闭")
