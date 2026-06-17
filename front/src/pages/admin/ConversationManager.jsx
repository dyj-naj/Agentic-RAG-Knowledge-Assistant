import { useState, useEffect, useCallback } from 'react'
import { getConversations, getConversationDetail, deleteConversation } from '../../api/admin'
import './ConversationManager.css'

function formatDateTime(dateStr) {
  if (!dateStr) return '-'
  const d = new Date(dateStr)
  return d.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export default function ConversationManager() {
  const [convs, setConvs] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [userIdFilter, setUserIdFilter] = useState('')
  const [loading, setLoading] = useState(false)
  const [toast, setToast] = useState({ type: '', msg: '' })
  const [detailModal, setDetailModal] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [confirmModal, setConfirmModal] = useState(null)
  const pageSize = 20

  const showMsg = (type, msg) => {
    setToast({ type, msg })
    setTimeout(() => setToast({ type: '', msg: '' }), 3000)
  }

  const loadConvs = useCallback(async (p = 1, uid = '') => {
    setLoading(true)
    try {
      const params = { page: p, page_size: pageSize }
      if (uid) params.user_id = uid
      const data = await getConversations(params)
      setConvs(data.items || [])
      setTotal(data.total || 0)
      setPage(p)
    } catch { /* ignore */ } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadConvs() }, [loadConvs])

  const handleFilter = () => {
    loadConvs(1, userIdFilter)
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter') handleFilter()
  }

  const handleViewDetail = async (convId) => {
    setDetailLoading(true)
    try {
      const data = await getConversationDetail(convId)
      setDetailModal(data)
    } catch (err) {
      showMsg('error', err.message || '加载详情失败')
    } finally {
      setDetailLoading(false)
    }
  }

  const handleDelete = async () => {
    if (!confirmModal) return
    try {
      await deleteConversation(confirmModal.id)
      showMsg('success', '删除成功')
      setConfirmModal(null)
      loadConvs(page, userIdFilter)
    } catch (err) {
      showMsg('error', err.message || '删除失败')
    }
  }

  const totalPages = Math.ceil(total / pageSize)

  return (
    <>
      <div className="admin-page-header">
        <h1 className="admin-page-title">对话管理</h1>
        <p className="admin-page-subtitle">查看和管理所有用户的对话记录</p>
      </div>
      <div className="admin-page-content">
        {toast.msg && <div className={`kb-toast kb-toast-${toast.type}`}>{toast.msg}</div>}

        <div className="admin-table-wrapper">
          <div className="admin-table-toolbar">
            <div className="admin-table-toolbar-left">
              <input
                className="admin-search-input"
                placeholder="按用户 ID 筛选..."
                value={userIdFilter}
                onChange={e => setUserIdFilter(e.target.value)}
                onKeyDown={handleKeyDown}
                style={{ width: 180 }}
              />
              <button className="admin-action-btn primary" onClick={handleFilter}>筛选</button>
              {userIdFilter && (
                <button className="admin-action-btn ghost" onClick={() => { setUserIdFilter(''); loadConvs(1, '') }}>清除</button>
              )}
            </div>
            <span className="admin-pagination-info">共 {total} 条对话</span>
          </div>

          {loading && convs.length === 0 ? (
            <div className="admin-loading"><div className="admin-loading-spinner" /><span>加载中...</span></div>
          ) : (
            <table className="admin-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>标题</th>
                  <th>用户</th>
                  <th>消息数</th>
                  <th>创建时间</th>
                  <th>更新时间</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {convs.map(c => (
                  <tr key={c.id}>
                    <td>{c.id}</td>
                    <td style={{ maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.title}</td>
                    <td>{c.nickname || c.username || `用户#${c.user_id}`}</td>
                    <td>{c.message_count}</td>
                    <td>{formatDateTime(c.created_at)}</td>
                    <td>{formatDateTime(c.updated_at)}</td>
                    <td>
                      <div style={{ display: 'flex', gap: 4 }}>
                        <button className="admin-action-btn ghost" onClick={() => handleViewDetail(c.id)}>查看</button>
                        <button className="admin-action-btn danger" onClick={() => setConfirmModal(c)}>删除</button>
                      </div>
                    </td>
                  </tr>
                ))}
                {convs.length === 0 && (
                  <tr><td colSpan={7} className="admin-table-empty">暂无对话数据</td></tr>
                )}
              </tbody>
            </table>
          )}

          {totalPages > 1 && (
            <div className="admin-pagination">
              <span className="admin-pagination-info">第 {page}/{totalPages} 页</span>
              <div className="admin-pagination-btns">
                <button className="admin-page-btn" disabled={page <= 1} onClick={() => loadConvs(page - 1, userIdFilter)}>&lt;</button>
                {Array.from({ length: Math.min(totalPages, 5) }, (_, i) => {
                  const p = i + 1
                  return (
                    <button key={p} className={`admin-page-btn ${page === p ? 'active' : ''}`} onClick={() => loadConvs(p, userIdFilter)}>{p}</button>
                  )
                })}
                <button className="admin-page-btn" disabled={page >= totalPages} onClick={() => loadConvs(page + 1, userIdFilter)}>&gt;</button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* 对话详情弹窗 */}
      {detailModal && (
        <div className="admin-modal-overlay" onClick={() => setDetailModal(null)}>
          <div className="admin-modal admin-modal-lg" style={{ width: 700 }} onClick={e => e.stopPropagation()}>
            <div className="admin-modal-header">
              <h3>{detailModal.title}（{detailModal.messages?.length || 0} 条消息）</h3>
              <button onClick={() => setDetailModal(null)}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" />
                </svg>
              </button>
            </div>
            <div className="admin-modal-body">
              {detailLoading ? (
                <div className="admin-loading"><div className="admin-loading-spinner" /><span>加载中...</span></div>
              ) : (
                <div className="admin-msg-list">
                  {(detailModal.messages || []).map(msg => (
                    <div key={msg.id} className={`admin-msg-item ${msg.role}`}>
                      <div className="admin-msg-header">
                        <span className={`admin-msg-role ${msg.role}`}>
                          {msg.role === 'user' ? '用户' : '助手'}
                        </span>
                        <span className="admin-msg-time">{formatDateTime(msg.created_at)}</span>
                        {msg.confidence != null && (
                          <span className="admin-msg-meta">置信度: {Number(msg.confidence).toFixed(2)}</span>
                        )}
                        {msg.processing_time != null && (
                          <span className="admin-msg-meta">耗时: {Number(msg.processing_time).toFixed(1)}s</span>
                        )}
                      </div>
                      <div className="admin-msg-content">{msg.content}</div>
                    </div>
                  ))}
                  {(!detailModal.messages || detailModal.messages.length === 0) && (
                    <div className="admin-table-empty">暂无消息</div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* 删除确认弹窗 */}
      {confirmModal && (
        <div className="admin-modal-overlay" onClick={() => setConfirmModal(null)}>
          <div className="admin-modal" style={{ width: 420 }} onClick={e => e.stopPropagation()}>
            <div className="admin-modal-header">
              <h3>确认删除</h3>
              <button onClick={() => setConfirmModal(null)}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" />
                </svg>
              </button>
            </div>
            <div className="admin-modal-body">
              <p className="admin-confirm-text">
                确定要删除对话 <span className="admin-confirm-highlight">"{confirmModal.title}"</span> 吗？
                <br />该对话下的所有消息将一并删除，此操作不可撤销。
              </p>
            </div>
            <div className="admin-modal-footer">
              <button className="admin-action-btn ghost" onClick={() => setConfirmModal(null)}>取消</button>
              <button className="admin-action-btn primary" style={{ background: 'var(--error)' }} onClick={handleDelete}>确认删除</button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
