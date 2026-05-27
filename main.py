# -*- coding: utf-8 -*-
"""
Agentic-RAG 知识问答系统 - 主入口文件
支持两种运行模式：
1. 命令行交互模式（带多轮对话记忆）
2. Web API 服务模式
"""

import asyncio
import sys
import os
import uuid

# 添加项目根目录到 Python 路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config.settings import settings
from utils.logger import logger


def _create_session(agent, session_id: str = None):
    """创建或加载对话记忆会话"""
    from memory.conversation_memory import ConversationMemory

    if session_id is None:
        session_id = uuid.uuid4().hex[:12]
    session = ConversationMemory(
        session_id=session_id,
        llm_client=agent.llm_client,
    )
    return session


async def run_cli():
    """
    运行命令行交互模式
    """
    from core.agent import AgenticRAGAgent

    print("\n" + "=" * 60)
    print("  Agentic-RAG 知识问答系统")
    print("=" * 60)
    print("输入问题进行查询，输入 'quit' 或 'exit' 退出")
    print("输入 'status' 查看系统状态")
    print("输入 'add' 添加文档到知识库")
    print("输入 'new' 开始新会话")
    print("输入 'history' 查看当前对话历史")
    print("=" * 60 + "\n")

    try:
        # 初始化 Agent
        agent = AgenticRAGAgent()
        logger.info("系统初始化完成")

        # 创建初始会话
        session = _create_session(agent)
        print(f"会话已创建: {session.session_id}")

        while True:
            try:
                # 获取用户输入
                user_input = input("\n请输入您的问题: ").strip()

                # 检查退出命令
                if user_input.lower() in ["quit", "exit", "q"]:
                    print("\n感谢使用，再见！")
                    break

                # 检查空输入
                if not user_input:
                    continue

                # 查看系统状态
                if user_input.lower() == "status":
                    status = await agent.get_system_status()
                    print("\n系统状态:")
                    print(f"  Qdrant 集合: {status['qdrant']}")
                    print(f"  搜索功能: {'启用' if status['search_enabled'] else '禁用'}")
                    print(f"  配置: {status['settings']}")
                    # 显示会话信息
                    summary = session.get_session_summary()
                    print(f"\n当前会话:")
                    print(f"  会话 ID: {summary['session_id']}")
                    print(f"  总轮次: {summary['total_turns']}")
                    print(f"  L2(完整): {summary['l2_count']} 条")
                    print(f"  L1(压缩): {summary['l1_count']} 条")
                    print(f"  L0(摘要): {summary['l0_count']} 条")
                    continue

                # 添加文档
                if user_input.lower() == "add":
                    print("\n请输入文档内容（输入空行结束）:")
                    content_lines = []
                    while True:
                        line = input()
                        if not line:
                            break
                        content_lines.append(line)

                    if content_lines:
                        content = "\n".join(content_lines)
                        doc_ids = await agent.add_documents(
                            [{"content": content, "source": "cli_input"}]
                        )
                        print(f"\n成功添加文档，ID: {doc_ids}")
                    continue

                # 新建会话
                if user_input.lower() == "new":
                    session = _create_session(agent)
                    print(f"\n新会话已创建: {session.session_id}")
                    continue

                # 查看对话历史
                if user_input.lower() == "history":
                    all_turns = session.get_all_turns_flat()
                    if not all_turns:
                        print("\n暂无对话历史")
                    else:
                        print(f"\n{'='*50}")
                        print(f"  对话历史 (共 {len(all_turns)} 条)")
                        print(f"{'='*50}")
                        for turn in all_turns:
                            if turn.role == "user":
                                print(f"\n  [用户] {turn.content}")
                            elif turn.role == "assistant":
                                preview = turn.content[:100]
                                if len(turn.content) > 100:
                                    preview += "..."
                                print(f"  [助手] {preview}")
                            elif turn.role == "system":
                                preview = turn.content[:80]
                                if len(turn.content) > 80:
                                    preview += "..."
                                print(f"  [摘要] {preview}")
                        print(f"\n{'='*50}")
                    continue

                # 处理查询
                print("\n正在处理您的问题...\n")
                result = await agent.process_query(
                    user_input, user_id=1, conversation_memory=session
                )

                # 输出结果
                print("-" * 60)
                print("【回答】")
                print(result.answer)
                print("-" * 60)

                if result.sources:
                    print("\n【参考来源】")
                    for i, source in enumerate(result.sources[:5], 1):
                        print(f"  [{i}] {source}")

                print(f"\n【处理信息】")
                print(f"  置信度: {result.confidence:.2%}")
                print(f"  重试次数: {result.retry_count}")
                print(f"  子问题数: {result.sub_queries_count}")
                print(f"  处理耗时: {result.processing_time:.2f}秒")
                print(f"  会话轮次: {session.meta.turn_count}")
                print("-" * 60)

            except KeyboardInterrupt:
                print("\n\n操作已取消，输入 'quit' 退出程序")
            except Exception as e:
                logger.error(f"处理查询时出错: {e}")
                print(f"\n处理出错: {e}")

    except Exception as e:
        logger.error(f"系统初始化失败: {e}")
        print(f"\n系统初始化失败: {e}")
        print("请检查 .env 配置文件和依赖服务是否正常")


def run_api():
    """
    运行 Web API 服务模式
    """
    import uvicorn

    print("\n" + "=" * 60)
    print("  Agentic-RAG 知识问答系统 - API 服务")
    print("=" * 60)
    print(f"  API 文档: http://localhost:8000/docs")
    print(f"  健康检查: http://localhost:8000/health")
    print("=" * 60 + "\n")

    uvicorn.run(
        "api.app:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level=settings.log_level.lower(),
    )


def main():
    """
    主函数
    根据命令行参数选择运行模式
    """
    if len(sys.argv) > 1:
        mode = sys.argv[1].lower()
    else:
        mode = "cli"

    if mode == "api":
        run_api()
    elif mode == "cli":
        asyncio.run(run_cli())
    else:
        print(f"未知模式: {mode}")
        print("用法: python main.py [cli|api]")
        sys.exit(1)


if __name__ == "__main__":
    main()
