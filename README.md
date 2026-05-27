# Agentic-RAG 知识问答系统

基于 Agent 的 RAG (Retrieval-Augmented Generation) 知识问答系统，支持多源检索、Self-RAG 闭环纠错、多用户知识库管理和流式对话。

## 系统架构

```
┌─────────────────────────────────────────────────────────────┐
│                     用户提问                                  │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│                  【阶段1】查询优化                             │
│  • 提问重写    • 语义扩展    • 补充上下文    • 生成检索Query   │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│                  【阶段2】意图识别                             │
│         判断是否需要外部知识（直接回答 vs 检索）                │
└──────────────┬──────────────────────────────┬───────────────┘
               │                              │
        需要检索│                      无需检索│
               ▼                              ▼
┌──────────────────────────┐    ┌─────────────────────────────┐
│    【阶段3】任务拆解       │    │     直接生成答案              │
│  复杂问题 → 多个子任务     │    │    （常识/简单推理）          │
└───────────┬──────────────┘    └─────────────────────────────┘
            │
            ▼
┌─────────────────────────────────────────────────────────────┐
│                  【阶段4】知识检索                             │
│  ┌─────────┐  ┌─────────┐  ┌─────────┐  ┌─────────┐        │
│  │ Qdrant  │  │  BM25   │  │  MySQL  │  │ Search  │        │
│  │ 向量库  │  │ 关键词  │  │ 结构化  │  │ 外部搜索│        │
│  └─────────┘  └─────────┘  └─────────┘  └─────────┘        │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│                  【阶段5】相关性检查                           │
│            检索结果与问题的相关性二次判断                        │
│                     ┌────┴────┐                              │
│                 相关│         │不相关                         │
│                     ▼         ▼                              │
│               继续流程    回到查询优化（重试）                   │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│                  【阶段6】答案生成                             │
│            检索内容 + 上下文 → RAG 生成答案                    │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│                  【阶段7】质量检测（Self-RAG）                  │
│  ┌─────────────────────────────────────────────────────┐    │
│  │  • 幻觉检测    • 完整性    • 一致性                    │    │
│  │  • 信息缺失    • 逻辑错误                             │    │
│  └─────────────────────────────────────────────────────┘    │
│                     ┌────┴────┐                              │
│                 合格│         │不合格                         │
│                     ▼         ▼                              │
│               返回答案    回到查询优化（闭环纠错）               │
└─────────────────────────────────────────────────────────────┘
```

## 核心特性

### Agentic RAG 流水线
- **查询优化**：提问重写、语义扩展、补充上下文，生成更适合检索的查询
- **意图识别**：判断问题是否需要外部知识，简单问题直接回答
- **任务拆解**：将复杂问题拆解为多个子任务并行检索
- **ReAct 检索代理**：迭代式推理 + 行动，自主选择最优检索策略
- **Self-RAG 闭环纠错**：幻觉检测、完整性、一致性、逻辑错误检测，不合格自动重试

### 四大知识源
- **Qdrant 向量库**：语义相似度检索
- **BM25 关键词检索**：基于 jieba 分词的精确匹配
- **MySQL 结构化数据**：业务数据查询，支持 ReAct 代理执行原始 SQL
- **Serper 外部搜索**：实时互联网信息补充

### 多用户系统
- 用户注册 / 登录 / 会话令牌认证（24 小时过期）
- SHA-256 + 盐值密码哈希
- 基于角色的访问控制（admin / user）

### 个人知识库
- 每个用户拥有独立的 Qdrant 向量集合
- 支持上传文件：PDF、DOCX、DOC、TXT、MD、CSV、XLSX、PPTX、JSON
- 支持直接输入文本创建知识文档
- 递归文本分块策略，自动向量化存储

### 对话记忆系统
- **L2 层**：最近 3 轮完整对话
- **L1 层**：第 4-10 轮压缩至约 15%
- **L0 层**：第 11 轮以上压缩至约 5%
- 后台线程自动晋升记忆层级

### 其他特性
- **SSE 流式响应**：实时流式输出答案，前端展示处理阶段
- **文档重排序**：支持独立重排序模型（如 qwen3-rerank）精排检索结果
- **上下文压缩**：对话上下文超阈值时自动 LLM 压缩
- **用户画像提取**：后台自动从对话中提取用户偏好、职业等信息
- **会话标题生成**：首条消息发送后自动生成会话标题

## 技术栈

| 层级 | 技术 |
|------|------|
| 前端 | React 18 + Vite 5 + React Router v6 + Axios + react-markdown |
| 后端 | FastAPI + Uvicorn |
| 向量数据库 | Qdrant |
| 关系数据库 | MySQL 8 |
| LLM 接口 | OpenAI 兼容 API（支持 DeepSeek / 通义千问等） |
| Embedding | OpenAI 兼容 API（text-embedding-v3 等） |
| 重排序 | Dashscope qwen3-rerank / OpenAI 兼容 API |
| 外部搜索 | Serper API |

## 快速开始

### 1. 环境准备

```bash
# 克隆项目
git clone https://github.com/your-username/Agentic-RAG-Knowledge-Assistant.git
cd Agentic-RAG-Knowledge-Assistant

# 创建虚拟环境（推荐）
python -m venv venv
# Windows
venv\Scripts\activate
# Linux/Mac
source venv/bin/activate

# 安装后端依赖
pip install -r requirements.txt

# 安装前端依赖
cd front
npm install
cd ..
```

### 2. 配置环境变量

```bash
# 复制配置文件模板
cp .env.example .env

# 编辑 .env 文件，填入你的配置
```

需要配置的主要项：

| 配置项 | 说明 | 必填 |
|--------|------|------|
| `OPENAI_API_KEY` | LLM API Key（支持 OpenAI / DeepSeek / 通义千问等兼容 API） | ✅ |
| `OPENAI_BASE_URL` | API Base URL | ✅ |
| `OPENAI_MODEL` | 模型名称 | ✅ |
| `EMBEDDING_API_KEY` | Embedding API Key | ✅ |
| `EMBEDDING_BASE_URL` | Embedding API Base URL | ✅ |
| `EMBEDDING_MODEL` | Embedding 模型名称 | ✅ |
| `QDRANT_HOST` | Qdrant 服务地址 | ✅ |
| `QDRANT_PORT` | Qdrant 服务端口 | ✅ |
| `MYSQL_*` | MySQL 连接信息 | 可选 |
| `RERANKER_*` | 重排序模型配置 | 可选 |
| `SERPER_API_KEY` | Serper 搜索 API Key | 可选 |

### 3. 启动依赖服务

#### Qdrant 向量数据库（必选）

```bash
docker run -d --name qdrant -p 6333:6333 -p 6334:6334 qdrant/qdrant
```

#### MySQL（可选，不配置也可运行）

```bash
docker run -d --name mysql -e MYSQL_ROOT_PASSWORD=your-password -p 3306:3306 mysql:8
```

启动后执行 `database/schema.sql` 初始化数据库表结构：

```bash
mysql -u root -p < database/schema.sql
```

### 4. 启动后端服务

```bash
# Web API 模式（推荐，支持前端访问）
python main.py api
```

后端启动在 http://localhost:8000，API 文档访问 http://localhost:8000/docs

也可使用命令行交互模式：

```bash
python main.py cli
```

### 5. 启动前端

```bash
cd front
npm run dev
```

前端启动在 http://localhost:3000，自动代理 `/api` 请求到后端。

## 项目结构

```
Agentic-RAG-Knowledge-Assistant/
├── .env.example                  # 环境变量配置示例
├── requirements.txt              # Python 依赖
├── main.py                       # 主入口（CLI / API 两种模式）
├── README.md
│
├── config/                       # 配置模块
│   └── settings.py               # Pydantic 配置管理
│
├── core/                         # 核心业务逻辑
│   ├── agent.py                  # AgenticRAGAgent 主控（编排 7 阶段流水线）
│   ├── llm_client.py             # 统一 LLM 客户端（OpenAI 兼容）
│   ├── query_optimizer.py        # 查询优化器（重写、扩展、上下文补充）
│   ├── task_planner.py           # 意图识别 + 任务拆解
│   ├── retriever.py              # 多源检索器（向量 / BM25 / MySQL / Web）
│   ├── retrieval_agent.py        # ReAct 检索代理
│   ├── reranker.py               # 文档重排序
│   ├── generator.py              # 答案生成（RAG / 直接回答）
│   ├── evaluator.py              # Self-RAG 质量评估
│   ├── context_compressor.py     # 对话上下文压缩
│   ├── data_organizer.py         # 检索结果按来源整理
│   ├── profile_extractor.py      # 用户画像自动提取
│   └── profile_task.py           # 后台任务（画像提取 + 标题生成）
│
├── knowledge/                    # 知识存储层
│   ├── qdrant_store.py           # 全局 Qdrant 向量存储
│   ├── user_knowledge_store.py   # 用户级 Qdrant 集合
│   ├── mysql_store.py            # MySQL 异步/同步操作
│   ├── search_tool.py            # Serper API 网络搜索
│   └── file_parser.py            # 多格式文件解析 + 递归文本分块
│
├── models/                       # 数据模型
│   ├── schemas.py                # Pydantic 模型（QueryState, RetrievedDocument 等）
│   └── memory.py                 # 记忆模型（MemoryTurn, SessionMeta 等）
│
├── memory/                       # 对话记忆系统
│   ├── base_memory.py            # JSONL 文件 I/O 基类
│   └── conversation_memory.py    # L2/L1/L0 三级压缩记忆
│
├── api/                          # FastAPI Web 应用
│   ├── app.py                    # FastAPI 应用配置、中间件、数据库初始化
│   ├── routes.py                 # 认证、会话、查询、画像、文档 API
│   ├── knowledge_routes.py       # 知识库 CRUD API
│   ├── auth.py                   # 密码哈希、会话令牌
│   └── deps.py                   # 依赖注入（认证、MySQL）
│
├── database/                     # 数据库脚本
│   ├── schema.sql                # 建表语句（7 张表）
│   └── mock.sql                  # 测试数据
│
├── utils/                        # 工具模块
│   ├── logger.py                 # Loguru 日志（控制台 + 文件轮转）
│   └── helpers.py                # 重试装饰器、文本截断、Token 估算
│
├── front/                        # React 前端
│   ├── package.json
│   ├── vite.config.js            # Vite 配置（端口 3000，API 代理）
│   ├── index.html
│   └── src/
│       ├── main.jsx              # React 入口
│       ├── App.jsx               # 路由定义（/login, /register, /chat, /knowledge）
│       ├── api/                  # API 请求模块
│       │   ├── request.js        # Axios 实例 + 认证拦截器
│       │   ├── auth.js           # 认证相关 API
│       │   ├── conversation.js   # 会话 CRUD API
│       │   ├── query.js          # 查询 API + SSE 流式请求
│       │   └── knowledge.js      # 知识库 API
│       ├── context/
│       │   └── AuthContext.jsx   # 认证状态 Context
│       ├── components/
│       │   └── ProtectedRoute.jsx # 路由守卫
│       └── pages/
│           ├── Login.jsx         # 登录页
│           ├── Register.jsx      # 注册页
│           ├── Conversation.jsx  # 主聊天界面（侧边栏 + 流式消息 + 阶段指示器）
│           └── Knowledge.jsx     # 知识库管理（文件上传 / 文本创建 / 文档列表）
│
└── test/                         # 测试
    └── test_embed_file.py        # CLI 文件向量化工具
```

## 使用示例

### 命令行模式

```
请输入您的问题: 什么是机器学习？

正在处理您的问题...

------------------------------------------------------------
【回答】
机器学习是人工智能的一个分支，它使计算机系统能够通过经验自动改进...

【参考来源】
  [1] 搜索结果
  [2] 知识库文档

【处理信息】
  置信度: 85.00%
  重试次数: 0
  子问题数: 1
  处理耗时: 3.45秒
------------------------------------------------------------
```

### API 调用

```python
import httpx

# 流式查询（SSE）
with httpx.stream("GET", "http://localhost:8000/api/query/stream",
                   params={"query": "什么是机器学习？"},
                   headers={"Authorization": "Bearer your-token"}) as r:
    for line in r.iter_lines():
        print(line)

# 添加知识文档
response = httpx.post(
    "http://localhost:8000/api/knowledge/text",
    json={"title": "机器学习简介", "content": "机器学习是人工智能的一个分支..."},
    headers={"Authorization": "Bearer your-token"}
)
print(response.json())
```

## 扩展指南

### 添加新的知识源

1. 在 `knowledge/` 目录下创建新的存储类
2. 实现 `search` 方法返回 `RetrievedDocument` 列表
3. 在 `core/retriever.py` 中集成新的知识源

### 更换 LLM 模型

修改 `.env` 文件中的配置即可：

```env
# OpenAI
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o

# DeepSeek
OPENAI_BASE_URL=https://api.deepseek.com/v1
OPENAI_MODEL=deepseek-chat

# 通义千问
OPENAI_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
OPENAI_MODEL=qwen-plus
```

## 常见问题

### Q: Qdrant 连接失败？
A: 确保 Qdrant 服务已启动，检查 `QDRANT_HOST` 和 `QDRANT_PORT` 配置。

### Q: MySQL 连接失败？
A: 检查 MySQL 服务状态和连接配置。MySQL 是可选的，不配置也可以使用。

### Q: 搜索功能不可用？
A: 需要配置 `SERPER_API_KEY`，可以在 https://serper.dev 获取。

### Q: 前端无法连接后端？
A: 确保后端已启动在 8000 端口。开发模式下 Vite 会自动将 `/api` 请求代理到 `http://127.0.0.1:8000`。

### Q: 如何提高回答质量？
A: 1) 确保知识库中有足够的高质量文档
   2) 调整 `.env` 中的 `RELEVANCE_THRESHOLD` 和 `QUALITY_THRESHOLD`
   3) 使用更强的 LLM 模型
   4) 配置重排序模型提升检索精度

## License

MIT License
