import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { login } from '../api/auth'
import { useAuth } from '../context/AuthContext'
import logo from '../../resource/images/logo.png'
import './Login.css'

export default function Login() {
  const navigate = useNavigate()
  const { loginUser } = useAuth()
  const [form, setForm] = useState({ username: '', password: '' })
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const handleChange = (e) => {
    setForm({ ...form, [e.target.name]: e.target.value })
    setError('')
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!form.username || !form.password) {
      setError('请填写用户名和密码')
      return
    }
    setLoading(true)
    try {
      const data = await login(form)
      loginUser(data.token, data.user)
      navigate('/chat')
    } catch (err) {
      setError(err.message || '登录失败')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-page">
      <div className="login-left">
        <div className="login-brand">
          <img src={logo} alt="Logo" className="login-logo" />
          <h1 className="login-brand-title">Agentic RAG</h1>
          <p className="login-brand-subtitle">智能知识助手</p>
          <div className="login-brand-features">
            <div className="login-feature">
              <div className="login-feature-icon">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <circle cx="12" cy="12" r="10" /><path d="M12 16v-4" /><path d="M12 8h.01" />
                </svg>
              </div>
              <div>
                <h3>多源知识检索</h3>
                <p>向量搜索、关键词匹配、网络检索多通道融合</p>
              </div>
            </div>
            <div className="login-feature">
              <div className="login-feature-icon">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M12 2a10 10 0 1 0 10 10H12V2z" /><path d="M21.2 8a10 10 0 0 0-9.2-6v8h9.2z" />
                </svg>
              </div>
              <div>
                <h3>智能 Agent 协作</h3>
                <p>ReAct 推理框架，自主规划检索策略</p>
              </div>
            </div>
            <div className="login-feature">
              <div className="login-feature-icon">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M9 12l2 2 4-4" /><circle cx="12" cy="12" r="10" />
                </svg>
              </div>
              <div>
                <h3>质量自评估</h3>
                <p>Self-RAG 反思机制，确保回答准确可靠</p>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="login-right">
        <div className="login-card">
          <h2 className="login-card-title">欢迎回来</h2>
          <p className="login-card-desc">登录以继续使用智能知识助手</p>

          <form className="login-form" onSubmit={handleSubmit}>
            {error && <div className="login-error">{error}</div>}

            <div className="login-field">
              <label htmlFor="username">用户名</label>
              <input
                id="username"
                name="username"
                type="text"
                placeholder="请输入用户名"
                value={form.username}
                onChange={handleChange}
                autoComplete="username"
              />
            </div>

            <div className="login-field">
              <label htmlFor="password">密码</label>
              <input
                id="password"
                name="password"
                type="password"
                placeholder="请输入密码"
                value={form.password}
                onChange={handleChange}
                autoComplete="current-password"
              />
            </div>

            <button type="submit" className="login-btn" disabled={loading}>
              {loading ? '登录中...' : '登 录'}
            </button>
          </form>

          <p className="login-register-link">
            还没有账号？<Link to="/register">立即注册</Link>
          </p>
        </div>
      </div>
    </div>
  )
}
