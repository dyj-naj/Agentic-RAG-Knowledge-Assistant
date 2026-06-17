import { useState, useEffect } from 'react'
import { getStats } from '../../api/admin'
import './Dashboard.css'

function formatDateTime(dateStr) {
  if (!dateStr) return '-'
  const d = new Date(dateStr)
  return d.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export default function Dashboard() {
  const [stats, setStats] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    getStats()
      .then(data => setStats(data))
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [])

  if (loading) {
    return (
      <>
        <div className="admin-page-header">
          <h1 className="admin-page-title">仪表盘</h1>
          <p className="admin-page-subtitle">系统概览与统计数据</p>
        </div>
        <div className="admin-page-content">
          <div className="admin-loading"><div className="admin-loading-spinner" /><span>加载中...</span></div>
        </div>
      </>
    )
  }

  return (
    <>
      <div className="admin-page-header">
        <h1 className="admin-page-title">仪表盘</h1>
        <p className="admin-page-subtitle">系统概览与统计数据</p>
      </div>
      <div className="admin-page-content">
        {/* 统计卡片 */}
        <div className="admin-stats-grid">
          <div className="admin-stat-card">
            <div className="admin-stat-icon blue">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" /><circle cx="9" cy="7" r="4" />
              </svg>
            </div>
            <div className="admin-stat-value">{stats?.users ?? 0}</div>
            <div className="admin-stat-label">用户总数</div>
            {stats?.today_users > 0 && <div className="admin-stat-extra">今日新增 +{stats.today_users}</div>}
          </div>
          <div className="admin-stat-card">
            <div className="admin-stat-icon green">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
              </svg>
            </div>
            <div className="admin-stat-value">{stats?.conversations ?? 0}</div>
            <div className="admin-stat-label">对话总数</div>
          </div>
          <div className="admin-stat-card">
            <div className="admin-stat-icon purple">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z" />
              </svg>
            </div>
            <div className="admin-stat-value">{stats?.messages ?? 0}</div>
            <div className="admin-stat-label">消息总数</div>
            {stats?.today_messages > 0 && <div className="admin-stat-extra">今日新增 +{stats.today_messages}</div>}
          </div>
          <div className="admin-stat-card">
            <div className="admin-stat-icon orange">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" /><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
              </svg>
            </div>
            <div className="admin-stat-value">{stats?.documents ?? 0}</div>
            <div className="admin-stat-label">知识文档</div>
          </div>
        </div>

        {/* 最近数据 */}
        <div className="dashboard-grid">
          {/* 最近注册用户 */}
          <div className="admin-table-wrapper">
            <div className="admin-table-toolbar">
              <h3 style={{ fontSize: 15, fontWeight: 600, color: 'var(--gray-800)', margin: 0 }}>最近注册用户</h3>
            </div>
            <table className="admin-table">
              <thead>
                <tr>
                  <th>用户名</th>
                  <th>角色</th>
                  <th>注册时间</th>
                </tr>
              </thead>
              <tbody>
                {(stats?.recent_users || []).map(u => (
                  <tr key={u.id}>
                    <td>
                      <div style={{ display: 'flex', flexDirection: 'column' }}>
                        <span style={{ fontWeight: 500 }}>{u.username}</span>
                        <span style={{ fontSize: 11, color: 'var(--gray-400)' }}>{u.email}</span>
                      </div>
                    </td>
                    <td><span className={`admin-badge ${u.role}`}>{u.role === 'admin' ? '管理员' : '用户'}</span></td>
                    <td>{formatDateTime(u.created_at)}</td>
                  </tr>
                ))}
                {(!stats?.recent_users || stats.recent_users.length === 0) && (
                  <tr><td colSpan={3} className="admin-table-empty">暂无数据</td></tr>
                )}
              </tbody>
            </table>
          </div>

          {/* 最近对话 */}
          <div className="admin-table-wrapper">
            <div className="admin-table-toolbar">
              <h3 style={{ fontSize: 15, fontWeight: 600, color: 'var(--gray-800)', margin: 0 }}>最近对话</h3>
            </div>
            <table className="admin-table">
              <thead>
                <tr>
                  <th>标题</th>
                  <th>用户</th>
                  <th>消息数</th>
                  <th>时间</th>
                </tr>
              </thead>
              <tbody>
                {(stats?.recent_conversations || []).map(c => (
                  <tr key={c.id}>
                    <td style={{ maxWidth: 180, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.title}</td>
                    <td>{c.nickname || c.username}</td>
                    <td>{c.message_count}</td>
                    <td>{formatDateTime(c.created_at)}</td>
                  </tr>
                ))}
                {(!stats?.recent_conversations || stats.recent_conversations.length === 0) && (
                  <tr><td colSpan={4} className="admin-table-empty">暂无数据</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </>
  )
}
