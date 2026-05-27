import { useState, useEffect, useRef, useCallback } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { useAuth } from '../context/AuthContext'
import {
  getConversations,
  createConversation,
  getConversationDetail,
  updateConversation,
  deleteConversation,
} from '../api/conversation'
import { streamQuery } from '../api/query'
import { logout } from '../api/auth'
import userAvatar from '../../resource/images/用户默认头像.png'
import logo from '../../resource/images/logo.png'
import './Conversation.css'

const STAGE_LABELS = {
  intent: '意图识别',
  optimizing: '查询优化',
  retrieval: '知识检索',
  organizing: '整理资料',
  generating: '答案生成',
  evaluating: '质量评估',
}

const SOURCE_TYPE_LABELS = {
  vector: { label: '知识库', icon: '📚' },
  mysql: { label: '数据库', icon: '🗄️' },
  web: { label: '网络搜索', icon: '🌐' },
}

export default function Conversation() {
  const { conversationId } = useParams()
  const navigate = useNavigate()
  const { user, logoutUser } = useAuth()

  // Sidebar state
  const [conversations, setConversations] = useState([])
  const [convPage, setConvPage] = useState(1)
  const [convTotal, setConvTotal] = useState(0)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [editingId, setEditingId] = useState(null)
  const [editTitle, setEditTitle] = useState('')

  // Chat state
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState(false)
  const [hintLoading, setHintLoading] = useState(false)
  const [currentStage, setCurrentStage] = useState(null)
  const [stageMessage, setStageMessage] = useState('')
  const [sourceModalMsg, setSourceModalMsg] = useState(null) // message whose sources are shown in modal

  const messagesEndRef = useRef(null)
  const textareaRef = useRef(null)
  const hintSendingRef = useRef(false)

  // Whether we're in a conversation
  const inChat = !!conversationId

  // Load conversation list
  const loadConversations = useCallback(async (page = 1) => {
    try {
      const data = await getConversations(page)
      setConversations(data.items || [])
      setConvTotal(data.total || 0)
      setConvPage(page)
    } catch {
      // silent
    }
  }, [])

  useEffect(() => {
    loadConversations()
  }, [loadConversations])

  // Load conversation detail
  useEffect(() => {
    if (!conversationId) {
      setMessages([])
      setSourceModalMsg(null)
      return
    }
    const load = async () => {
      try {
        const data = await getConversationDetail(conversationId)
        const msgs = (data.messages || []).map(m => ({
          ...m,
          organized_sources: m.organized_sources
            ? (typeof m.organized_sources === 'string' ? JSON.parse(m.organized_sources) : m.organized_sources)
            : null,
        }))
        setMessages(msgs)
      } catch {
        navigate('/chat')
      }
    }
    load()
  }, [conversationId, navigate])

  // Auto scroll
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, currentStage])

  // Auto resize textarea
  useEffect(() => {
    const el = textareaRef.current
    if (el) {
      el.style.height = 'auto'
      el.style.height = Math.min(el.scrollHeight, 160) + 'px'
    }
  }, [input])

  // Focus input when entering a conversation
  useEffect(() => {
    if (inChat && textareaRef.current) {
      textareaRef.current.focus()
    }
  }, [inChat])

  const handleNewChat = async () => {
    try {
      const data = await createConversation()
      loadConversations()
      navigate(`/chat/${data.id}`)
    } catch {
      // silent
    }
  }

  const handleStartFromHint = async (hintText) => {
    if (hintSendingRef.current || streaming) return
    hintSendingRef.current = true
    setHintLoading(true)
    try {
      const data = await createConversation(hintText.slice(0, 50))
      navigate(`/chat/${data.id}`)
      // Wait for navigation to settle, then send
      await new Promise(resolve => setTimeout(resolve, 50))
      await doSend(hintText, data.id)
    } catch {
      // silent
    } finally {
      hintSendingRef.current = false
      setHintLoading(false)
    }
  }

  const handleDeleteConv = async (id) => {
    try {
      await deleteConversation(id)
      if (String(id) === String(conversationId)) {
        navigate('/chat')
      }
      loadConversations()
    } catch {
      // silent
    }
  }

  const handleStartEdit = (conv) => {
    setEditingId(conv.id)
    setEditTitle(conv.title || '')
  }

  const handleSaveEdit = async (id) => {
    try {
      await updateConversation(id, editTitle)
      setEditingId(null)
      loadConversations()
    } catch {
      // silent
    }
  }

  const doSend = async (text, convId) => {
    if (!text || !convId) return

    // Add user message
    const userMsg = { id: Date.now(), role: 'user', content: text, created_at: new Date().toISOString() }
    setMessages(prev => [...prev, userMsg])
    setInput('')
    setStreaming(true)
    setCurrentStage(null)
    setStageMessage('')

    // Add placeholder assistant message
    const assistantId = Date.now() + 1
    setMessages(prev => [...prev, { id: assistantId, role: 'assistant', content: '', sources: null, organized_sources: null, confidence: null, processing_time: null }])

    try {
      let answerContent = ''

      for await (const event of streamQuery(text, convId, convId)) {
        if (event.stage) {
          setCurrentStage(event.stage)
          setStageMessage(event.message || '')
        }
        if (event.content) {
          answerContent += event.content
          setMessages(prev => prev.map(m =>
            m.id === assistantId ? { ...m, content: answerContent } : m
          ))
        }
        if (event.sources) {
          setMessages(prev => prev.map(m =>
            m.id === assistantId ? { ...m, sources: event.sources } : m
          ))
        }
        if (event.organized_sources) {
          setMessages(prev => prev.map(m =>
            m.id === assistantId ? { ...m, organized_sources: event.organized_sources } : m
          ))
        }
        if (event.confidence != null) {
          setMessages(prev => prev.map(m =>
            m.id === assistantId ? { ...m, confidence: event.confidence } : m
          ))
        }
        if (event.processing_time != null) {
          setMessages(prev => prev.map(m =>
            m.id === assistantId ? { ...m, processing_time: event.processing_time } : m
          ))
        }
      }
    } catch (err) {
      setMessages(prev => prev.map(m =>
        m.id === assistantId ? { ...m, content: `抱歉，发生错误: ${err.message}` } : m
      ))
    } finally {
      setStreaming(false)
      setCurrentStage(null)
      setStageMessage('')
      loadConversations()
      // 后台标题生成可能需要几秒，延迟刷新一次
      setTimeout(() => loadConversations(), 3000)
    }
  }

  const handleSend = () => {
    const text = input.trim()
    if (!text || streaming || !conversationId) return
    doSend(text, conversationId)
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  const handleLogout = async () => {
    try {
      await logout()
    } catch {
      // ignore
    }
    logoutUser()
    navigate('/login')
  }

  return (
    <div className="conv-layout">
      {/* Left Sidebar */}
      <aside className={`conv-sidebar ${sidebarCollapsed ? 'collapsed' : ''}`}>
        <div className="conv-sidebar-header">
          {!sidebarCollapsed && (
            <button className="conv-new-btn" onClick={handleNewChat}>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <line x1="12" y1="5" x2="12" y2="19" /><line x1="5" y1="12" x2="19" y2="12" />
              </svg>
              新建对话
            </button>
          )}
          <button className="conv-toggle-btn" onClick={() => setSidebarCollapsed(!sidebarCollapsed)}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <line x1="3" y1="12" x2="21" y2="12" /><line x1="3" y1="6" x2="21" y2="6" /><line x1="3" y1="18" x2="21" y2="18" />
            </svg>
          </button>
        </div>

        {!sidebarCollapsed && (
          <div className="conv-list">
            {conversations.map(conv => (
              <div
                key={conv.id}
                className={`conv-item ${conv.id === conversationId ? 'active' : ''}`}
                onClick={() => navigate(`/chat/${conv.id}`)}
              >
                {editingId === conv.id ? (
                  <div className="conv-item-edit" onClick={e => e.stopPropagation()}>
                    <input
                      value={editTitle}
                      onChange={e => setEditTitle(e.target.value)}
                      onKeyDown={e => e.key === 'Enter' && handleSaveEdit(conv.id)}
                      autoFocus
                    />
                    <button onClick={() => handleSaveEdit(conv.id)}>✓</button>
                    <button onClick={() => setEditingId(null)}>✕</button>
                  </div>
                ) : (
                  <>
                    <span className="conv-item-title">{conv.title || '新对话'}</span>
                    <div className="conv-item-actions">
                      <button onClick={e => { e.stopPropagation(); handleStartEdit(conv) }} title="重命名">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                          <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7" />
                          <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z" />
                        </svg>
                      </button>
                      <button onClick={e => { e.stopPropagation(); handleDeleteConv(conv.id) }} title="删除">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                          <polyline points="3 6 5 6 21 6" /><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
                        </svg>
                      </button>
                    </div>
                  </>
                )}
              </div>
            ))}
            {conversations.length === 0 && (
              <div className="conv-empty">暂无对话记录</div>
            )}
          </div>
        )}

        {!sidebarCollapsed && (
          <>
            <div className="conv-sidebar-nav">
              <button className="conv-kb-btn" onClick={() => navigate('/knowledge')}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" /><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
                </svg>
                我的知识库
              </button>
            </div>
            <div className="conv-sidebar-footer">
              <div className="conv-user-info">
                <img src={userAvatar} alt="Avatar" className="conv-user-avatar" />
                <span className="conv-user-name">{user?.nickname || user?.username}</span>
              </div>
              <button className="conv-logout-btn" onClick={handleLogout} title="退出登录">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" /><polyline points="16 17 21 12 16 7" /><line x1="21" y1="12" x2="9" y2="12" />
                </svg>
              </button>
            </div>
          </>
        )}
      </aside>

      {/* Center Area */}
      <main className="conv-main">
        {!inChat ? (
          /* Welcome Screen — no input box */
          <div className="conv-welcome-screen">
            <div className="conv-welcome">
              <img src={logo} alt="Logo" className="conv-welcome-logo" />
              <h2>Agentic RAG 智能知识助手</h2>
              <p>基于多源检索和智能 Agent 的知识问答系统</p>
              <button className="conv-welcome-start" onClick={handleNewChat}>
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="12" y1="5" x2="12" y2="19" /><line x1="5" y1="12" x2="19" y2="12" />
                </svg>
                开始新对话
              </button>
              <div className="conv-welcome-hints">
                <button onClick={() => handleStartFromHint('请介绍一下这个系统的核心架构')}>
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <circle cx="12" cy="12" r="10" /><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3" /><line x1="12" y1="17" x2="12.01" y2="17" />
                  </svg>
                  请介绍一下这个系统的核心架构
                </button>
                <button onClick={() => handleStartFromHint('ReAct 框架是如何工作的？')}>
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <circle cx="12" cy="12" r="10" /><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3" /><line x1="12" y1="17" x2="12.01" y2="17" />
                  </svg>
                  ReAct 框架是如何工作的？
                </button>
                <button onClick={() => handleStartFromHint('Self-RAG 和传统 RAG 有什么区别？')}>
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <circle cx="12" cy="12" r="10" /><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3" /><line x1="12" y1="17" x2="12.01" y2="17" />
                  </svg>
                  Self-RAG 和传统 RAG 有什么区别？
                </button>
              </div>
            </div>
          </div>
        ) : (
          /* Chat View — with input box and back button */
          <>
            {/* Chat Header */}
            <div className="conv-chat-header">
              <button className="conv-back-btn" onClick={() => navigate('/chat')} title="返回">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="19" y1="12" x2="5" y2="12" /><polyline points="12 19 5 12 12 5" />
                </svg>
              </button>
              <span className="conv-chat-title">
                {conversations.find(c => String(c.id) === String(conversationId))?.title || '新对话'}
              </span>
              <button className="conv-new-btn-sm" onClick={handleNewChat} title="新建对话">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="12" y1="5" x2="12" y2="19" /><line x1="5" y1="12" x2="19" y2="12" />
                </svg>
              </button>
            </div>

            {/* Messages */}
            <div className="conv-messages">
              {messages.map(msg => (
                <div key={msg.id} className={`conv-msg ${msg.role}`}>
                  <div className="conv-msg-avatar">
                    {msg.role === 'user' ? (
                      <img src={userAvatar} alt="User" />
                    ) : (
                      <div className="conv-ai-avatar">
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                          <path d="M12 2a10 10 0 1 0 10 10H12V2z" /><path d="M21.2 8a10 10 0 0 0-9.2-6v8h9.2z" />
                        </svg>
                      </div>
                    )}
                  </div>
                  <div className="conv-msg-body">
                    <div className="conv-msg-content">
                      {msg.role === 'assistant' ? (
                        <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content || ''}</ReactMarkdown>
                      ) : (
                        <p>{msg.content}</p>
                      )}
                    </div>
                    {msg.role === 'assistant' && msg.confidence != null && (
                      <div className="conv-msg-meta">
                        <span className="conv-confidence">
                          置信度: {(msg.confidence * 100).toFixed(0)}%
                        </span>
                        {msg.processing_time && (
                          <span className="conv-time">耗时: {Number(msg.processing_time).toFixed(1)}s</span>
                        )}
                        {(msg.organized_sources || msg.sources) && (
                          <button className="conv-msg-source-btn" onClick={() => setSourceModalMsg(msg)}>
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                              <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" /><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
                            </svg>
                            知识来源
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              ))}

              {/* Streaming indicator */}
              {streaming && currentStage && (
                <div className="conv-thinking">
                  <div className="conv-thinking-indicator">
                    <div className="conv-thinking-dot" />
                    <div className="conv-thinking-dot" />
                    <div className="conv-thinking-dot" />
                  </div>
                  <span className="conv-thinking-stage">
                    {STAGE_LABELS[currentStage] || currentStage}
                    {stageMessage && ` - ${stageMessage}`}
                  </span>
                </div>
              )}

              <div ref={messagesEndRef} />
            </div>

            {/* Input Area */}
            <div className="conv-input-area">
              <div className="conv-input-wrapper">
                <textarea
                  ref={textareaRef}
                  className="conv-input"
                  placeholder="输入你的问题... (Enter 发送, Shift+Enter 换行)"
                  value={input}
                  onChange={e => setInput(e.target.value)}
                  onKeyDown={handleKeyDown}
                  rows={1}
                  disabled={streaming}
                />
                <button
                  className="conv-send-btn"
                  onClick={handleSend}
                  disabled={!input.trim() || streaming}
                >
                  {streaming ? (
                    <div className="conv-send-spinner" />
                  ) : (
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <line x1="22" y1="2" x2="11" y2="13" /><polygon points="22 2 15 22 11 13 2 9 22 2" />
                    </svg>
                  )}
                </button>
              </div>
            </div>
          </>
        )}
      </main>

      {/* Source Modal */}
      {sourceModalMsg && (
        <div className="conv-source-modal-overlay" onClick={() => setSourceModalMsg(null)}>
          <div className="conv-source-modal" onClick={e => e.stopPropagation()}>
            <div className="conv-source-modal-header">
              <h3>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" /><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
                </svg>
                知识来源
              </h3>
              <button onClick={() => setSourceModalMsg(null)}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" />
                </svg>
              </button>
            </div>
            <div className="conv-source-modal-body">
              {sourceModalMsg.organized_sources && Object.keys(sourceModalMsg.organized_sources).length > 0 ? (
                Object.entries(sourceModalMsg.organized_sources).map(([type, content]) => (
                  <div key={type} className="conv-source-group">
                    <div className="conv-source-group-header">
                      <span>{SOURCE_TYPE_LABELS[type]?.icon || '📄'}</span>
                      <span>{SOURCE_TYPE_LABELS[type]?.label || type}</span>
                    </div>
                    <div className="conv-source-group-content">{content}</div>
                  </div>
                ))
              ) : sourceModalMsg.sources ? (
                (Array.isArray(sourceModalMsg.sources) ? sourceModalMsg.sources : []).map((src, i) => (
                  <div key={i} className="conv-source-item">
                    <span className="conv-source-num">{i + 1}</span>
                    <span className="conv-source-text">{typeof src === 'string' ? src : JSON.stringify(src)}</span>
                  </div>
                ))
              ) : (
                <div className="conv-empty">暂无知识来源</div>
              )}
            </div>
            {sourceModalMsg.confidence != null && (
              <div className="conv-source-modal-footer">
                <div className="conv-sources-confidence">
                  <span>置信度</span>
                  <div className="conv-confidence-bar">
                    <div
                      className="conv-confidence-fill"
                      style={{ width: `${sourceModalMsg.confidence * 100}%` }}
                    />
                  </div>
                  <span>{(sourceModalMsg.confidence * 100).toFixed(0)}%</span>
                </div>
                {sourceModalMsg.processing_time && (
                  <div className="conv-sources-stat">
                    <span>处理时间</span>
                    <span>{Number(sourceModalMsg.processing_time).toFixed(1)}s</span>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
