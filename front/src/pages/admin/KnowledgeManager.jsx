import { useState, useEffect, useCallback } from 'react'
import { getKnowledgeDocs, deleteKnowledgeDoc } from '../../api/admin'
import './KnowledgeManager.css'

function formatFileSize(bytes) {
  if (!bytes) return '-'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB'
}

function formatDateTime(dateStr) {
  if (!dateStr) return '-'
  const d = new Date(dateStr)
  return d.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

const FILE_ICONS = {
  pdf: '📄', doc: '📝', docx: '📝', txt: '📃', md: '📑',
  csv: '📊', xlsx: '📊', xls: '📊', pptx: '📊', json: '📋',
}

function getFileIcon(filename) {
  if (!filename) return '📎'
  const ext = filename.split('.').pop().toLowerCase()
  return FILE_ICONS[ext] || '📎'
}

export default function KnowledgeManager() {
  const [docs, setDocs] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [userIdFilter, setUserIdFilter] = useState('')
  const [loading, setLoading] = useState(false)
  const [toast, setToast] = useState({ type: '', msg: '' })
  const [confirmModal, setConfirmModal] = useState(null)
  const pageSize = 20

  const showMsg = (type, msg) => {
    setToast({ type, msg })
    setTimeout(() => setToast({ type: '', msg: '' }), 3000)
  }

  const loadDocs = useCallback(async (p = 1, uid = '') => {
    setLoading(true)
    try {
      const params = { page: p, page_size: pageSize }
      if (uid) params.user_id = uid
      const data = await getKnowledgeDocs(params)
      setDocs(data.items || [])
      setTotal(data.total || 0)
      setPage(p)
    } catch { /* ignore */ } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadDocs() }, [loadDocs])

  const handleFilter = () => {
    loadDocs(1, userIdFilter)
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter') handleFilter()
  }

  const handleDelete = async () => {
    if (!confirmModal) return
    try {
      await deleteKnowledgeDoc(confirmModal.id)
      showMsg('success', '删除成功')
      setConfirmModal(null)
      loadDocs(page, userIdFilter)
    } catch (err) {
      showMsg('error', err.message || '删除失败')
    }
  }

  const totalPages = Math.ceil(total / pageSize)

  return (
    <>
      <div className="admin-page-header">
        <h1 className="admin-page-title">知识库管理</h1>
        <p className="admin-page-subtitle">管理所有用户的知识文档</p>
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
                <button className="admin-action-btn ghost" onClick={() => { setUserIdFilter(''); loadDocs(1, '') }}>清除</button>
              )}
            </div>
            <span className="admin-pagination-info">共 {total} 个文档</span>
          </div>

          {loading && docs.length === 0 ? (
            <div className="admin-loading"><div className="admin-loading-spinner" /><span>加载中...</span></div>
          ) : (
            <table className="admin-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>文档</th>
                  <th>所属用户</th>
                  <th>文件大小</th>
                  <th>创建时间</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {docs.map(d => (
                  <tr key={d.id}>
                    <td>{d.id}</td>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <span style={{ fontSize: 18 }}>{getFileIcon(d.filename || d.title)}</span>
                        <div style={{ minWidth: 0 }}>
                          <div style={{ fontWeight: 500, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 220 }}>
                            {d.title || d.filename || '未命名'}
                          </div>
                          {d.filename && (
                            <div style={{ fontSize: 11, color: 'var(--gray-400)' }}>{d.filename}</div>
                          )}
                        </div>
                      </div>
                    </td>
                    <td>{d.nickname || d.username || `用户#${d.user_id}`}</td>
                    <td>{formatFileSize(d.file_size)}</td>
                    <td>{formatDateTime(d.created_at)}</td>
                    <td>
                      <button className="admin-action-btn danger" onClick={() => setConfirmModal(d)}>删除</button>
                    </td>
                  </tr>
                ))}
                {docs.length === 0 && (
                  <tr><td colSpan={6} className="admin-table-empty">暂无知识文档</td></tr>
                )}
              </tbody>
            </table>
          )}

          {totalPages > 1 && (
            <div className="admin-pagination">
              <span className="admin-pagination-info">第 {page}/{totalPages} 页</span>
              <div className="admin-pagination-btns">
                <button className="admin-page-btn" disabled={page <= 1} onClick={() => loadDocs(page - 1, userIdFilter)}>&lt;</button>
                {Array.from({ length: Math.min(totalPages, 5) }, (_, i) => {
                  const p = i + 1
                  return (
                    <button key={p} className={`admin-page-btn ${page === p ? 'active' : ''}`} onClick={() => loadDocs(p, userIdFilter)}>{p}</button>
                  )
                })}
                <button className="admin-page-btn" disabled={page >= totalPages} onClick={() => loadDocs(page + 1, userIdFilter)}>&gt;</button>
              </div>
            </div>
          )}
        </div>
      </div>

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
                确定要删除文档 <span className="admin-confirm-highlight">"{confirmModal.title || confirmModal.filename}"</span> 吗？
                <br />删除后将同时清除向量数据库中的关联数据，此操作不可撤销。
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
