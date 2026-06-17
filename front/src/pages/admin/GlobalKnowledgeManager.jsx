import { useState, useEffect, useCallback, useRef } from 'react'
import {
  getGlobalKnowledge, addGlobalKnowledgeText,
  uploadGlobalKnowledgeFile, deleteGlobalKnowledgeDoc,
  updateGlobalKnowledgeDoc,
} from '../../api/admin'
import './GlobalKnowledgeManager.css'

export default function GlobalKnowledgeManager() {
  const [docs, setDocs] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)
  const [toast, setToast] = useState({ type: '', msg: '' })
  const pageSize = 20

  // 弹窗状态
  const [showTextModal, setShowTextModal] = useState(false)
  const [showEditModal, setShowEditModal] = useState(null)
  const [confirmModal, setConfirmModal] = useState(null)
  const [uploading, setUploading] = useState(false)
  const [dragOver, setDragOver] = useState(false)

  // 文本表单
  const [textTitle, setTextTitle] = useState('')
  const [textContent, setTextContent] = useState('')
  const [textSource, setTextSource] = useState('admin')

  // 编辑表单
  const [editContent, setEditContent] = useState('')

  const fileInputRef = useRef(null)

  const showMsg = (type, msg) => {
    setToast({ type, msg })
    setTimeout(() => setToast({ type: '', msg: '' }), 4000)
  }

  const loadDocs = useCallback(async (p = 1) => {
    setLoading(true)
    try {
      const data = await getGlobalKnowledge({ page: p, page_size: pageSize })
      setDocs(data.items || [])
      setTotal(data.total || 0)
      setPage(p)
    } catch { /* ignore */ } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadDocs() }, [loadDocs])

  // 添加文本
  const handleAddText = async () => {
    if (!textTitle.trim() || !textContent.trim()) {
      showMsg('error', '请填写标题和内容')
      return
    }
    setUploading(true)
    try {
      const result = await addGlobalKnowledgeText({
        title: textTitle, content: textContent, source: textSource,
      })
      showMsg('success', result.message)
      setShowTextModal(false)
      setTextTitle('')
      setTextContent('')
      setTextSource('admin')
      loadDocs()
    } catch (err) {
      showMsg('error', err.message || '添加失败')
    } finally {
      setUploading(false)
    }
  }

  // 上传文件
  const handleFileUpload = async (files) => {
    if (!files || files.length === 0) return
    setUploading(true)
    try {
      for (const file of files) {
        const formData = new FormData()
        formData.append('file', file)
        await uploadGlobalKnowledgeFile(formData)
      }
      showMsg('success', `成功上传 ${files.length} 个文件`)
      loadDocs()
    } catch (err) {
      showMsg('error', err.message || '上传失败')
    } finally {
      setUploading(false)
    }
  }

  const handleDrop = (e) => {
    e.preventDefault()
    setDragOver(false)
    handleFileUpload(e.dataTransfer.files)
  }

  // 删除
  const handleDelete = async () => {
    if (!confirmModal) return
    try {
      await deleteGlobalKnowledgeDoc(confirmModal.doc_id)
      showMsg('success', '删除成功')
      setConfirmModal(null)
      loadDocs(page)
    } catch (err) {
      showMsg('error', err.message || '删除失败')
    }
  }

  // 编辑
  const handleOpenEdit = (doc) => {
    setShowEditModal(doc)
    setEditContent(doc.content)
  }

  const handleSaveEdit = async () => {
    if (!editContent.trim()) {
      showMsg('error', '内容不能为空')
      return
    }
    setUploading(true)
    try {
      await updateGlobalKnowledgeDoc(showEditModal.doc_id, { content: editContent })
      showMsg('success', '更新成功')
      setShowEditModal(null)
      loadDocs(page)
    } catch (err) {
      showMsg('error', err.message || '更新失败')
    } finally {
      setUploading(false)
    }
  }

  const totalPages = Math.ceil(total / pageSize)

  return (
    <>
      <div className="admin-page-header">
        <h1 className="admin-page-title">全局知识库</h1>
        <p className="admin-page-subtitle">管理 Agentic-RAG-Knowledge 全局知识库中的文档（{total} 个文档块）</p>
      </div>
      <div className="admin-page-content">
        {toast.msg && <div className={`kb-toast kb-toast-${toast.type}`}>{toast.msg}</div>}

        {/* 操作栏 */}
        <div className="gk-toolbar">
          <div className="gk-toolbar-left">
            <button className="admin-action-btn primary" onClick={() => setShowTextModal(true)}>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7" /><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z" />
              </svg>
              添加文本
            </button>
            <button className="admin-action-btn secondary" onClick={() => fileInputRef.current?.click()}>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><polyline points="17 8 12 3 7 8" /><line x1="12" y1="3" x2="12" y2="15" />
              </svg>
              上传文件
            </button>
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept=".pdf,.doc,.docx,.txt,.md,.csv,.xlsx,.pptx,.json"
              onChange={e => handleFileUpload(e.target.files)}
              style={{ display: 'none' }}
            />
          </div>
          <span className="gk-total">共 {total} 个文档块</span>
        </div>

        {/* 文档列表 */}
        <div className="admin-table-wrapper">
          {loading && docs.length === 0 ? (
            <div className="admin-loading"><div className="admin-loading-spinner" /><span>加载中...</span></div>
          ) : docs.length === 0 ? (
            <div className="gk-empty">
              <div className="gk-empty-icon">📚</div>
              <h3>全局知识库为空</h3>
              <p>添加文本文档或上传文件来构建全局知识库</p>
            </div>
          ) : (
            <table className="admin-table">
              <thead>
                <tr>
                  <th style={{ width: 60 }}>ID</th>
                  <th>内容预览</th>
                  <th style={{ width: 100 }}>来源</th>
                  <th style={{ width: 80 }}>分块</th>
                  <th style={{ width: 140 }}>操作</th>
                </tr>
              </thead>
              <tbody>
                {docs.map((d, i) => {
                  const meta = d.metadata || {}
                  const chunkInfo = meta.total_chunks
                    ? `${(meta.chunk_index ?? 0) + 1}/${meta.total_chunks}`
                    : '-'
                  return (
                    <tr key={d.doc_id}>
                      <td>
                        <span className="gk-doc-id" title={d.doc_id}>
                          {(page - 1) * pageSize + i + 1}
                        </span>
                      </td>
                      <td>
                        <div className="gk-content-cell">
                          {meta.title && <span className="gk-content-title">{meta.title}</span>}
                          <span className="gk-content-preview">
                            {d.content.length > 200 ? d.content.slice(0, 200) + '...' : d.content}
                          </span>
                        </div>
                      </td>
                      <td><span className="admin-badge user">{d.source}</span></td>
                      <td>{chunkInfo}</td>
                      <td>
                        <div style={{ display: 'flex', gap: 4 }}>
                          <button className="admin-action-btn ghost" onClick={() => handleOpenEdit(d)}>编辑</button>
                          <button className="admin-action-btn danger" onClick={() => setConfirmModal(d)}>删除</button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          )}

          {totalPages > 1 && (
            <div className="admin-pagination">
              <span className="admin-pagination-info">第 {page}/{totalPages} 页</span>
              <div className="admin-pagination-btns">
                <button className="admin-page-btn" disabled={page <= 1} onClick={() => loadDocs(page - 1)}>&lt;</button>
                {Array.from({ length: Math.min(totalPages, 7) }, (_, i) => {
                  let p
                  if (totalPages <= 7) {
                    p = i + 1
                  } else if (page <= 4) {
                    p = i + 1
                  } else if (page >= totalPages - 3) {
                    p = totalPages - 6 + i
                  } else {
                    p = page - 3 + i
                  }
                  return (
                    <button key={p} className={`admin-page-btn ${page === p ? 'active' : ''}`} onClick={() => loadDocs(p)}>{p}</button>
                  )
                })}
                <button className="admin-page-btn" disabled={page >= totalPages} onClick={() => loadDocs(page + 1)}>&gt;</button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* 添加文本弹窗 */}
      {showTextModal && (
        <div className="admin-modal-overlay" onClick={() => !uploading && setShowTextModal(false)}>
          <div className="admin-modal admin-modal-lg" onClick={e => e.stopPropagation()}>
            <div className="admin-modal-header">
              <h3>添加文本文档到全局知识库</h3>
              <button onClick={() => !uploading && setShowTextModal(false)}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" />
                </svg>
              </button>
            </div>
            <div className="admin-modal-body">
              <div className="kb-form-field">
                <label>文档标题</label>
                <input type="text" placeholder="给文档起个名字" value={textTitle} onChange={e => setTextTitle(e.target.value)} />
              </div>
              <div className="kb-form-field">
                <label>来源标识</label>
                <input type="text" placeholder="如: admin, FAQ, 公司文档" value={textSource} onChange={e => setTextSource(e.target.value)} />
              </div>
              <div className="kb-form-field">
                <label>文档内容</label>
                <textarea placeholder="粘贴或输入知识内容..." value={textContent} onChange={e => setTextContent(e.target.value)} rows={12} />
              </div>
              <p className="gk-modal-hint">文档会自动分块并生成向量嵌入，存入全局 Qdrant 知识库。</p>
            </div>
            <div className="admin-modal-footer">
              <button className="admin-action-btn ghost" onClick={() => setShowTextModal(false)} disabled={uploading}>取消</button>
              <button className="admin-action-btn primary" onClick={handleAddText} disabled={uploading}>
                {uploading ? '添加中...' : '添加文档'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 编辑弹窗 */}
      {showEditModal && (
        <div className="admin-modal-overlay" onClick={() => !uploading && setShowEditModal(null)}>
          <div className="admin-modal admin-modal-lg" onClick={e => e.stopPropagation()}>
            <div className="admin-modal-header">
              <h3>编辑文档内容</h3>
              <button onClick={() => !uploading && setShowEditModal(null)}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" />
                </svg>
              </button>
            </div>
            <div className="admin-modal-body">
              <div className="kb-form-field">
                <label>文档内容</label>
                <textarea value={editContent} onChange={e => setEditContent(e.target.value)} rows={12} />
              </div>
              <p className="gk-modal-hint">保存后会删除旧的向量并重新生成嵌入。</p>
            </div>
            <div className="admin-modal-footer">
              <button className="admin-action-btn ghost" onClick={() => setShowEditModal(null)} disabled={uploading}>取消</button>
              <button className="admin-action-btn primary" onClick={handleSaveEdit} disabled={uploading}>
                {uploading ? '保存中...' : '保存修改'}
              </button>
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
                确定要删除这个文档块吗？
                <br />
                <span className="gk-delete-preview">{confirmModal.content?.slice(0, 100)}...</span>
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
