import { useState, useEffect, useCallback } from 'react'
import { getUsers, updateUser, deleteUser } from '../../api/admin'
import './UserManager.css'

function formatDateTime(dateStr) {
  if (!dateStr) return '-'
  const d = new Date(dateStr)
  return d.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export default function UserManager() {
  const [users, setUsers] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [keyword, setKeyword] = useState('')
  const [loading, setLoading] = useState(false)
  const [toast, setToast] = useState({ type: '', msg: '' })
  const [confirmModal, setConfirmModal] = useState(null)
  const pageSize = 20

  const showMsg = (type, msg) => {
    setToast({ type, msg })
    setTimeout(() => setToast({ type: '', msg: '' }), 3000)
  }

  const loadUsers = useCallback(async (p = 1, kw = '') => {
    setLoading(true)
    try {
      const params = { page: p, page_size: pageSize }
      if (kw) params.keyword = kw
      const data = await getUsers(params)
      setUsers(data.items || [])
      setTotal(data.total || 0)
      setPage(p)
    } catch { /* ignore */ } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadUsers() }, [loadUsers])

  const handleSearch = () => {
    loadUsers(1, keyword)
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter') handleSearch()
  }

  const handleRoleChange = async (userId, newRole) => {
    try {
      await updateUser(userId, { role: newRole })
      showMsg('success', '角色修改成功')
      loadUsers(page, keyword)
    } catch (err) {
      showMsg('error', err.message || '修改失败')
    }
  }

  const handleStatusChange = async (userId, newStatus) => {
    try {
      await updateUser(userId, { status: newStatus })
      showMsg('success', newStatus === 1 ? '已启用' : '已禁用')
      loadUsers(page, keyword)
    } catch (err) {
      showMsg('error', err.message || '操作失败')
    }
  }

  const handleDelete = async () => {
    if (!confirmModal) return
    try {
      await deleteUser(confirmModal.id)
      showMsg('success', '删除成功')
      setConfirmModal(null)
      loadUsers(page, keyword)
    } catch (err) {
      showMsg('error', err.message || '删除失败')
    }
  }

  const totalPages = Math.ceil(total / pageSize)

  return (
    <>
      <div className="admin-page-header">
        <h1 className="admin-page-title">用户管理</h1>
        <p className="admin-page-subtitle">管理系统用户账户、角色和状态</p>
      </div>
      <div className="admin-page-content">
        {toast.msg && <div className={`kb-toast kb-toast-${toast.type}`}>{toast.msg}</div>}

        <div className="admin-table-wrapper">
          <div className="admin-table-toolbar">
            <div className="admin-table-toolbar-left">
              <input
                className="admin-search-input"
                placeholder="搜索用户名、邮箱、昵称..."
                value={keyword}
                onChange={e => setKeyword(e.target.value)}
                onKeyDown={handleKeyDown}
              />
              <button className="admin-action-btn primary" onClick={handleSearch}>搜索</button>
            </div>
            <span className="admin-pagination-info">共 {total} 个用户</span>
          </div>

          {loading && users.length === 0 ? (
            <div className="admin-loading"><div className="admin-loading-spinner" /><span>加载中...</span></div>
          ) : (
            <table className="admin-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>用户名</th>
                  <th>昵称</th>
                  <th>邮箱</th>
                  <th>角色</th>
                  <th>状态</th>
                  <th>注册时间</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {users.map(u => (
                  <tr key={u.id}>
                    <td>{u.id}</td>
                    <td style={{ fontWeight: 500 }}>{u.username}</td>
                    <td>{u.nickname || '-'}</td>
                    <td>{u.email}</td>
                    <td>
                      <select
                        className="admin-inline-select"
                        value={u.role}
                        onChange={e => handleRoleChange(u.id, e.target.value)}
                      >
                        <option value="user">用户</option>
                        <option value="admin">管理员</option>
                      </select>
                    </td>
                    <td>
                      <button
                        className={`admin-toggle ${u.status === 1 ? 'on' : 'off'}`}
                        onClick={() => handleStatusChange(u.id, u.status === 1 ? 0 : 1)}
                      >
                        {u.status === 1 ? '正常' : '禁用'}
                      </button>
                    </td>
                    <td>{formatDateTime(u.created_at)}</td>
                    <td>
                      <button
                        className="admin-action-btn danger"
                        onClick={() => setConfirmModal(u)}
                      >
                        删除
                      </button>
                    </td>
                  </tr>
                ))}
                {users.length === 0 && (
                  <tr><td colSpan={8} className="admin-table-empty">暂无用户数据</td></tr>
                )}
              </tbody>
            </table>
          )}

          {totalPages > 1 && (
            <div className="admin-pagination">
              <span className="admin-pagination-info">第 {page}/{totalPages} 页</span>
              <div className="admin-pagination-btns">
                <button className="admin-page-btn" disabled={page <= 1} onClick={() => loadUsers(page - 1, keyword)}>&lt;</button>
                {Array.from({ length: Math.min(totalPages, 5) }, (_, i) => {
                  const p = i + 1
                  return (
                    <button key={p} className={`admin-page-btn ${page === p ? 'active' : ''}`} onClick={() => loadUsers(p, keyword)}>{p}</button>
                  )
                })}
                <button className="admin-page-btn" disabled={page >= totalPages} onClick={() => loadUsers(page + 1, keyword)}>&gt;</button>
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
                确定要删除用户 <span className="admin-confirm-highlight">{confirmModal.username}</span> 吗？
                <br />删除后该用户将无法登录，此操作不可撤销。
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
