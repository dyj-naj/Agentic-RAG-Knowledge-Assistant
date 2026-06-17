import { useState, useEffect } from 'react'
import { getSettings } from '../../api/admin'
import './SystemSettings.css'

function SettingsCard({ title, items }) {
  return (
    <div className="admin-settings-card">
      <div className="admin-settings-card-header">{title}</div>
      <div className="admin-settings-card-body">
        {items.map((item, i) => (
          <div key={i} className="admin-settings-row">
            <span className="admin-settings-label">{item.label}</span>
            <span className="admin-settings-value">{item.value ?? '-'}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

export default function SystemSettings() {
  const [settings, setSettings] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    getSettings()
      .then(data => setSettings(data))
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [])

  if (loading) {
    return (
      <>
        <div className="admin-page-header">
          <h1 className="admin-page-title">系统配置</h1>
          <p className="admin-page-subtitle">查看当前系统运行配置</p>
        </div>
        <div className="admin-page-content">
          <div className="admin-loading"><div className="admin-loading-spinner" /><span>加载中...</span></div>
        </div>
      </>
    )
  }

  const cards = [
    {
      title: '🤖 LLM 模型配置',
      items: [
        { label: '模型', value: settings?.llm?.model },
        { label: 'API 地址', value: settings?.llm?.base_url },
        { label: 'API Key', value: settings?.llm?.api_key },
      ],
    },
    {
      title: '📐 Embedding 配置',
      items: [
        { label: '模型', value: settings?.embedding?.model },
        { label: '维度', value: settings?.embedding?.dimensions },
        { label: 'API 地址', value: settings?.embedding?.base_url },
        { label: 'API Key', value: settings?.embedding?.api_key },
      ],
    },
    {
      title: '🗄️ Qdrant 向量数据库',
      items: [
        { label: '地址', value: settings?.qdrant?.host },
        { label: '端口', value: settings?.qdrant?.port },
        { label: '集合名', value: settings?.qdrant?.collection },
      ],
    },
    {
      title: '🐬 MySQL 数据库',
      items: [
        { label: '地址', value: settings?.mysql?.host },
        { label: '端口', value: settings?.mysql?.port },
        { label: '数据库', value: settings?.mysql?.database },
      ],
    },
    {
      title: '🔄 Reranker 配置',
      items: [
        { label: '模型', value: settings?.reranker?.model },
        { label: 'Top K', value: settings?.reranker?.top_k },
      ],
    },
    {
      title: '🔍 检索参数',
      items: [
        { label: 'Top K', value: settings?.retrieval?.top_k },
        { label: '向量阈值', value: settings?.retrieval?.vector_threshold },
        { label: 'BM25 阈值', value: settings?.retrieval?.bm25_threshold },
        { label: '混合权重', value: settings?.retrieval?.hybrid_weight },
      ],
    },
    {
      title: '✅ 质量控制',
      items: [
        { label: '启用重试', value: settings?.quality?.enable_retry ? '是' : '否' },
        { label: '最大重试', value: settings?.quality?.max_retries },
        { label: '相关性阈值', value: settings?.quality?.relevance_threshold },
        { label: '质量阈值', value: settings?.quality?.quality_threshold },
      ],
    },
    {
      title: '✂️ 文本分块',
      items: [
        { label: '块大小', value: settings?.chunking?.chunk_size },
        { label: '重叠长度', value: settings?.chunking?.chunk_overlap },
      ],
    },
    {
      title: '🧠 记忆系统',
      items: [
        { label: 'L2 轮数', value: settings?.memory?.l2_turns },
        { label: 'L1 轮数', value: settings?.memory?.l1_turns },
        { label: 'L0 最大条目', value: settings?.memory?.l0_max_entries },
      ],
    },
  ]

  return (
    <>
      <div className="admin-page-header">
        <h1 className="admin-page-title">系统配置</h1>
        <p className="admin-page-subtitle">当前系统运行配置（只读，API Key 已脱敏）</p>
      </div>
      <div className="admin-page-content">
        <div className="admin-settings-grid">
          {cards.map((card, i) => (
            <SettingsCard key={i} title={card.title} items={card.items} />
          ))}
        </div>
      </div>
    </>
  )
}
