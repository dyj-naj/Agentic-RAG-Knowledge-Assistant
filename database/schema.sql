-- ============================================================
-- Agentic-RAG 知识问答系统 - 数据库表结构（精简版）
-- 专注于知识库对话核心功能
-- ============================================================

CREATE DATABASE IF NOT EXISTS agentic_rag_knowledge
    DEFAULT CHARACTER SET utf8mb4
    DEFAULT COLLATE utf8mb4_unicode_ci;

USE agentic_rag_knowledge;

-- ============================================================
-- 1. 用户表
-- ============================================================
CREATE TABLE IF NOT EXISTS users (
    id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '用户ID',
    username        VARCHAR(50) NOT NULL UNIQUE COMMENT '用户名',
    email           VARCHAR(100) NOT NULL UNIQUE COMMENT '邮箱',
    password_hash   VARCHAR(255) NOT NULL COMMENT '密码哈希',
    nickname        VARCHAR(50) DEFAULT NULL COMMENT '昵称',
    avatar_url      VARCHAR(500) DEFAULT NULL COMMENT '头像URL',
    role            VARCHAR(20) NOT NULL DEFAULT 'user' COMMENT '角色: admin/user',
    status          TINYINT NOT NULL DEFAULT 1 COMMENT '状态: 0=禁用, 1=正常',
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    deleted_at      DATETIME DEFAULT NULL COMMENT '软删除时间',
    INDEX idx_users_role (role),
    INDEX idx_users_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户表';

-- ============================================================
-- 2. 用户会话表
-- ============================================================
CREATE TABLE IF NOT EXISTS user_sessions (
    id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '会话ID',
    user_id         BIGINT UNSIGNED NOT NULL COMMENT '用户ID',
    token           VARCHAR(128) NOT NULL UNIQUE COMMENT '会话令牌',
    ip_address      VARCHAR(45) DEFAULT NULL COMMENT 'IP地址',
    user_agent      VARCHAR(500) DEFAULT NULL COMMENT 'User-Agent',
    expires_at      DATETIME NOT NULL COMMENT '过期时间',
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    CONSTRAINT fk_sessions_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_sessions_user (user_id),
    INDEX idx_sessions_token (token)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户会话表';

-- ============================================================
-- 3. API 令牌表
-- ============================================================
CREATE TABLE IF NOT EXISTS user_tokens (
    id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '令牌ID',
    user_id         BIGINT UNSIGNED NOT NULL COMMENT '用户ID',
    token           VARCHAR(128) NOT NULL UNIQUE COMMENT '令牌值',
    usage_count     INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '使用次数',
    last_used_at    DATETIME DEFAULT NULL COMMENT '最后使用时间',
    expires_at      DATETIME DEFAULT NULL COMMENT '过期时间',
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    CONSTRAINT fk_tokens_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_tokens_user (user_id),
    INDEX idx_tokens_token (token)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='API令牌表';

-- ============================================================
-- 4. 对话表
-- ============================================================
CREATE TABLE IF NOT EXISTS conversations (
    id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '对话ID',
    user_id         BIGINT UNSIGNED NOT NULL COMMENT '用户ID',
    title           VARCHAR(200) DEFAULT '新对话' COMMENT '对话标题',
    message_count   INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '消息数量',
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    CONSTRAINT fk_conversations_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_conversations_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='对话表';

-- ============================================================
-- 5. 消息表
-- ============================================================
CREATE TABLE IF NOT EXISTS messages (
    id               BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '消息ID',
    conversation_id  BIGINT UNSIGNED NOT NULL COMMENT '对话ID',
    role             VARCHAR(20) NOT NULL COMMENT '角色: user/assistant',
    content          TEXT NOT NULL COMMENT '消息内容',
    sources          JSON DEFAULT NULL COMMENT '参考来源',
    organized_sources JSON DEFAULT NULL COMMENT '整理后的来源',
    confidence       DECIMAL(3,2) DEFAULT NULL COMMENT '置信度',
    processing_time  DECIMAL(10,3) DEFAULT NULL COMMENT '处理耗时(秒)',
    created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    CONSTRAINT fk_messages_conversation FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
    INDEX idx_messages_conversation (conversation_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='消息表';

-- ============================================================
-- 6. 用户画像表
-- 存储用户的个人信息、爱好、职业等，用于个性化问答
-- ============================================================
CREATE TABLE IF NOT EXISTS user_profiles (
    id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT 'ID',
    user_id         BIGINT UNSIGNED NOT NULL COMMENT '用户ID',
    category        VARCHAR(50) NOT NULL COMMENT '分类: like/dislike/job/hobby/current_project/goal/other',
    content         VARCHAR(500) NOT NULL COMMENT '具体内容',
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    CONSTRAINT fk_profiles_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_profiles_user (user_id),
    INDEX idx_profiles_category (category)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户画像表';

-- ============================================================
-- 7. 知识库文档表
-- 存储用户上传的知识库文档元数据
-- ============================================================
CREATE TABLE IF NOT EXISTS knowledge_documents (
    id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '文档ID',
    user_id         BIGINT UNSIGNED NOT NULL COMMENT '用户ID',
    title           VARCHAR(200) NOT NULL COMMENT '文档标题',
    filename        VARCHAR(255) DEFAULT NULL COMMENT '原始文件名',
    content_preview TEXT DEFAULT NULL COMMENT '内容预览(前500字符)',
    file_size       BIGINT UNSIGNED DEFAULT 0 COMMENT '文件大小(字节)',
    qdrant_doc_ids  JSON NOT NULL COMMENT 'Qdrant向量ID列表',
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    INDEX idx_knowledge_user (user_id),
    INDEX idx_knowledge_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='知识库文档表';
