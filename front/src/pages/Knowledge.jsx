import { useState, useEffect, useRef, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { getKnowledgeDocs, uploadKnowledgeDoc, addTextDoc, deleteKnowledgeDoc } from '../api/knowledge'
import { logout } from '../api/auth'
import userAvatar from '../../resource/images/用户默认头像.png'
import logo from '../../resource/images/logo.png'
import './Knowledge.css'

const FILE_TYPE_ICONS = {
  pdf: '📄',
  doc: '📝',
  docx: '📝',
  txt: '📃',
  md: '📑',
  csv: '📊',
  xlsx: '📊',
  xls: '📊',
  default: '📎',
}

function getFileIcon(filename) {
  if (!filename) return FILE_TYPE_ICONS.default
  const ext = filename.split('.').pop().toLowerCase()
  return FILE_TYPE_ICONS[ext] || FILE_TYPE_ICONS.default
}

function formatFileSize(bytes) {
  if (!bytes) return '-'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB'
}

function formatDate(dateStr) {
  if (!dateStr) return '-'
  const d = new Date(dateStr)
  const now = new Date()
  const diff = now - d
  if (diff < 60000) return '刚刚'
  if (diff < 3600000) return Math.floor(diff / 60000) + ' 分钟前'
  if (diff < 86400000) return Math.floor(diff / 3600000) + ' 小时前'
  return d.toLocaleDateString('zh-CN', { month: 'short', day: 'numeric' })
}

export default function Knowledge() {
  const navigate = useNavigate()
  const { user, logoutUser } = useAuth()

  const [docs, setDocs] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [showUploadModal, setShowUploadModal] = useState(false)
  const [showTextModal, setShowTextModal] = useState(false)
  const [dragOver, setDragOver] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  // Text form
  const [textTitle, setTextTitle] = useState('')
  const [textContent, setTextContent] = useState('')

  const fileInputRef = useRef(null)

  const loadDocs = useCallback(async (p = 1) => {
    setLoading(true)
    try {
      const data = await getKnowledgeDocs(p)
      setDocs(data.items || [])
      setTotal(data.total || 0)
      setPage(p)
    } catch {
      // silent
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadDocs()
  }, [loadDocs])

  const showMessage = (setter, msg) => {
    setter(msg)
    setTimeout(() => setter(''), 3000)
  }

  const handleFileUpload = async (files) => {
    if (!files || files.length === 0) return
    setUploading(true)
    setError('')
    try {
      for (const file of files) {
        const formData = new FormData()
        formData.append('file', file)
        await uploadKnowledgeDoc(formData)
      }
      showMessage(setSuccess, `成功上传 ${files.length} 个文件`)
      setShowUploadModal(false)
      loadDocs()
    } catch (err) {
      showMessage(setError, err.message || '上传失败')
    } finally {
      setUploading(false)
    }
  }

  const handleDrop = (e) => {
    e.preventDefault()
    setDragOver(false)
    handleFileUpload(e.dataTransfer.files)
  }

  const handleDragOver = (e) => {
    e.preventDefault()
    setDragOver(true)
  }

  const handleDragLeave = () => setDragOver(false)

  const handleTextSubmit = async () => {
    if (!textTitle.trim() || !textContent.trim()) {
      showMessage(setError, '请填写标题和内容')
      return
    }
    setUploading(true)
    setError('')
    try {
      await addTextDoc({ title: textTitle, content: textContent })
      showMessage(setSuccess, '文档添加成功')
      setShowTextModal(false)
      setTextTitle('')
      setTextContent('')
      loadDocs()
    } catch (err) {
      showMessage(setError, err.message || '添加失败')
    } finally {
      setUploading(false)
    }
  }

  const handleDelete = async (id) => {
    if (!confirm('确定删除该文档吗？删除后不可恢复。')) return
    try {
      await deleteKnowledgeDoc(id)
      showMessage(setSuccess, '删除成功')
      loadDocs(page)
    } catch (err) {
      showMessage(setError, err.message || '删除失败')
    }
  }

  const handleLogout = async () => {
    try { await logout() } catch { /* ignore */ }
    logoutUser()
    navigate('/login')
  }

  return (
    <div className="kb-layout">
      {/* Left Sidebar */}
      <aside className="kb-sidebar">
        <div className="kb-sidebar-header">
          <img src={logo} alt="Logo" className="kb-sidebar-logo" />
          <span className="kb-sidebar-brand">Agentic RAG</span>
        </div>

        <nav className="kb-sidebar-nav">
          <button className="kb-nav-item" onClick={() => navigate('/chat')}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
            </svg>
            对话
          </button>
          <button className="kb-nav-item active">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" /><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
            </svg>
            知识库
          </button>
        </nav>

        <div className="kb-sidebar-footer">
          <div className="kb-user-info">
            <img src={userAvatar} alt="Avatar" className="kb-user-avatar" />
            <span className="kb-user-name">{user?.nickname || user?.username}</span>
          </div>
          <button className="kb-logout-btn" onClick={handleLogout} title="退出登录">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" /><polyline points="16 17 21 12 16 7" /><line x1="21" y1="12" x2="9" y2="12" />
            </svg>
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="kb-main">
        {/* Header */}
        <div className="kb-header">
          <div className="kb-header-left">
            <h1 className="kb-title">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" /><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
              </svg>
              我的知识库
            </h1>
            <span className="kb-count">{total} 个文档</span>
          </div>
          <div className="kb-header-actions">
            <button className="kb-action-btn secondary" onClick={() => setShowTextModal(true)}>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7" /><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z" />
              </svg>
              添加文本
            </button>
            <button className="kb-action-btn primary" onClick={() => setShowUploadModal(true)}>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><polyline points="17 8 12 3 7 8" /><line x1="12" y1="3" x2="12" y2="15" />
              </svg>
              上传文件
            </button>
          </div>
        </div>

        {/* Messages */}
        {error && <div className="kb-toast kb-toast-error">{error}</div>}
        {success && <div className="kb-toast kb-toast-success">{success}</div>}

        {/* Document List */}
        <div className="kb-content">
          {loading && docs.length === 0 ? (
            <div className="kb-loading">
              <div className="kb-loading-spinner" />
              <span>加载中...</span>
            </div>
          ) : docs.length === 0 ? (
            <div className="kb-empty-state">
              <div className="kb-empty-icon">
                <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" /><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
                  <line x1="12" y1="6" x2="12" y2="14" /><line x1="8" y1="10" x2="16" y2="10" />
                </svg>
              </div>
              <h3>还没有知识文档</h3>
              <p>上传文件或添加文本，构建你的专属知识库</p>
              <div className="kb-empty-actions">
                <button className="kb-action-btn primary" onClick={() => setShowUploadModal(true)}>
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><polyline points="17 8 12 3 7 8" /><line x1="12" y1="3" x2="12" y2="15" />
                  </svg>
                  上传文件
                </button>
                <button className="kb-action-btn secondary" onClick={() => setShowTextModal(true)}>
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7" /><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z" />
                  </svg>
                  添加文本
                </button>
              </div>
            </div>
          ) : (
            <div className="kb-doc-grid">
              {docs.map(doc => (
                <div key={doc.id} className="kb-doc-card">
                  <div className="kb-doc-card-header">
                    <span className="kb-doc-icon">{getFileIcon(doc.filename || doc.title)}</span>
                    <button className="kb-doc-delete" onClick={() => handleDelete(doc.id)} title="删除">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                        <polyline points="3 6 5 6 21 6" /><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
                      </svg>
                    </button>
                  </div>
                  <div className="kb-doc-card-body">
                    <h3 className="kb-doc-title">{doc.title || doc.filename || '未命名文档'}</h3>
                    {doc.filename && (
                      <span className="kb-doc-filename">{doc.filename}</span>
                    )}
                    <p className="kb-doc-preview">
                      {doc.content ? doc.content.slice(0, 100) + (doc.content.length > 100 ? '...' : '') : '无预览'}
                    </p>
                  </div>
                  <div className="kb-doc-card-footer">
                    <span className="kb-doc-size">{formatFileSize(doc.file_size)}</span>
                    <span className="kb-doc-date">{formatDate(doc.created_at)}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </main>

      {/* Upload Modal */}
      {showUploadModal && (
        <div className="kb-modal-overlay" onClick={() => !uploading && setShowUploadModal(false)}>
          <div className="kb-modal" onClick={e => e.stopPropagation()}>
            <div className="kb-modal-header">
              <h3>上传文件</h3>
              <button onClick={() => !uploading && setShowUploadModal(false)}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" />
                </svg>
              </button>
            </div>
            <div className="kb-modal-body">
              <div
                className={`kb-dropzone ${dragOver ? 'drag-over' : ''} ${uploading ? 'uploading' : ''}`}
                onDrop={handleDrop}
                onDragOver={handleDragOver}
                onDragLeave={handleDragLeave}
                onClick={() => !uploading && fileInputRef.current?.click()}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  accept=".pdf,.doc,.docx,.txt,.md,.csv,.xlsx,.xls"
                  onChange={e => handleFileUpload(e.target.files)}
                  style={{ display: 'none' }}
                />
                {uploading ? (
                  <>
                    <div className="kb-upload-spinner" />
                    <span>正在上传...</span>
                  </>
                ) : (
                  <>
                    <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
                      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><polyline points="17 8 12 3 7 8" /><line x1="12" y1="3" x2="12" y2="15" />
                    </svg>
                    <span className="kb-dropzone-text">拖拽文件到这里，或点击选择</span>
                    <span className="kb-dropzone-hint">支持 PDF、Word、TXT、Markdown、Excel 格式</span>
                  </>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Text Modal */}
      {showTextModal && (
        <div className="kb-modal-overlay" onClick={() => !uploading && setShowTextModal(false)}>
          <div className="kb-modal kb-modal-lg" onClick={e => e.stopPropagation()}>
            <div className="kb-modal-header">
              <h3>添加文本文档</h3>
              <button onClick={() => !uploading && setShowTextModal(false)}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" />
                </svg>
              </button>
            </div>
            <div className="kb-modal-body">
              <div className="kb-form-field">
                <label>文档标题</label>
                <input
                  type="text"
                  placeholder="给文档起个名字"
                  value={textTitle}
                  onChange={e => setTextTitle(e.target.value)}
                />
              </div>
              <div className="kb-form-field">
                <label>文档内容</label>
                <textarea
                  placeholder="粘贴或输入知识内容..."
                  value={textContent}
                  onChange={e => setTextContent(e.target.value)}
                  rows={10}
                />
              </div>
            </div>
            <div className="kb-modal-footer">
              <button className="kb-action-btn secondary" onClick={() => setShowTextModal(false)}>取消</button>
              <button className="kb-action-btn primary" onClick={handleTextSubmit} disabled={uploading}>
                {uploading ? '添加中...' : '添加文档'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
