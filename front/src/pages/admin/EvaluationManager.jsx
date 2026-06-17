import { useState, useEffect, useCallback } from 'react'
import {
  getEvalDatasets, generateEvalDataset,
  runEvaluation, getEvalReports, getEvalReportDetail,
} from '../../api/admin'
import './EvaluationManager.css'

function formatDateTime(dateStr) {
  if (!dateStr) return '-'
  const d = new Date(dateStr)
  return d.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function formatPercent(val) {
  if (val == null) return '-'
  return (val * 100).toFixed(1) + '%'
}

// ===== Tab: 数据集 =====
function DatasetTab() {
  const [datasets, setDatasets] = useState([])
  const [loading, setLoading] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [showGenModal, setShowGenModal] = useState(false)
  const [toast, setToast] = useState({ type: '', msg: '' })

  // 生成表单
  const [genSize, setGenSize] = useState(10)
  const [genQPerDoc, setGenQPerDoc] = useState(2)
  const [genOutput, setGenOutput] = useState('eval_dataset.yaml')

  const showMsg = (type, msg) => {
    setToast({ type, msg })
    setTimeout(() => setToast({ type: '', msg: '' }), 4000)
  }

  const loadDatasets = useCallback(async () => {
    setLoading(true)
    try {
      const data = await getEvalDatasets()
      setDatasets(data || [])
    } catch { /* ignore */ } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadDatasets() }, [loadDatasets])

  const handleGenerate = async () => {
    setGenerating(true)
    try {
      const result = await generateEvalDataset({
        source: 'qdrant',
        sample_size: genSize,
        num_questions_per_doc: genQPerDoc,
        output_path: genOutput,
      })
      showMsg('success', `${result.message}，共 ${result.question_count} 条问题`)
      setShowGenModal(false)
      loadDatasets()
    } catch (err) {
      showMsg('error', err.message || '生成失败')
    } finally {
      setGenerating(false)
    }
  }

  return (
    <div>
      {toast.msg && <div className={`kb-toast kb-toast-${toast.type}`}>{toast.msg}</div>}

      <div className="eval-toolbar">
        <span className="eval-count">共 {datasets.length} 个数据集</span>
        <button className="admin-action-btn primary" onClick={() => setShowGenModal(true)}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <line x1="12" y1="5" x2="12" y2="19" /><line x1="5" y1="12" x2="19" y2="12" />
          </svg>
          自动生成数据集
        </button>
      </div>

      {loading ? (
        <div className="admin-loading"><div className="admin-loading-spinner" /><span>加载中...</span></div>
      ) : datasets.length === 0 ? (
        <div className="eval-empty">
          <div className="eval-empty-icon">📊</div>
          <h3>暂无评测数据集</h3>
          <p>点击上方按钮，基于知识库文档自动生成评测数据集</p>
        </div>
      ) : (
        <div className="eval-dataset-grid">
          {datasets.map((ds, i) => (
            <div key={i} className="eval-dataset-card">
              <div className="eval-dataset-header">
                <span className="eval-dataset-icon">📋</span>
                <span className="eval-dataset-name">{ds.name}</span>
              </div>
              <div className="eval-dataset-body">
                {ds.description && <p className="eval-dataset-desc">{ds.description}</p>}
                <div className="eval-dataset-meta">
                  <span>{ds.question_count} 条问题</span>
                  <span className="eval-dataset-path" title={ds.filename}>{ds.filename.split('/').pop()}</span>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* 生成数据集弹窗 */}
      {showGenModal && (
        <div className="admin-modal-overlay" onClick={() => !generating && setShowGenModal(false)}>
          <div className="admin-modal" onClick={e => e.stopPropagation()}>
            <div className="admin-modal-header">
              <h3>自动生成评测数据集</h3>
              <button onClick={() => !generating && setShowGenModal(false)}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" />
                </svg>
              </button>
            </div>
            <div className="admin-modal-body">
              <p className="eval-gen-hint">
                从 Qdrant 知识库中随机采样文档，使用 LLM 自动生成问答对作为评测数据集。
              </p>
              <div className="kb-form-field">
                <label>采样文档数</label>
                <input type="number" min={1} max={100} value={genSize} onChange={e => setGenSize(Number(e.target.value))} />
              </div>
              <div className="kb-form-field">
                <label>每篇文档生成问题数</label>
                <input type="number" min={1} max={5} value={genQPerDoc} onChange={e => setGenQPerDoc(Number(e.target.value))} />
              </div>
              <div className="kb-form-field">
                <label>输出文件名</label>
                <input type="text" value={genOutput} onChange={e => setGenOutput(e.target.value)} />
              </div>
            </div>
            <div className="admin-modal-footer">
              <button className="admin-action-btn ghost" onClick={() => setShowGenModal(false)} disabled={generating}>取消</button>
              <button className="admin-action-btn primary" onClick={handleGenerate} disabled={generating}>
                {generating ? '生成中...' : '开始生成'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

// ===== Tab: 运行评测 =====
function RunEvalTab() {
  const [datasets, setDatasets] = useState([])
  const [reports, setReports] = useState([])
  const [loading, setLoading] = useState(false)
  const [running, setRunning] = useState(false)
  const [toast, setToast] = useState({ type: '', msg: '' })

  const [selectedDataset, setSelectedDataset] = useState('')
  const [concurrency, setConcurrency] = useState(3)
  const [retrievalOnly, setRetrievalOnly] = useState(false)

  const [lastResult, setLastResult] = useState(null)

  const showMsg = (type, msg) => {
    setToast({ type, msg })
    setTimeout(() => setToast({ type: '', msg: '' }), 5000)
  }

  const loadData = useCallback(async () => {
    setLoading(true)
    try {
      const [ds, rp] = await Promise.all([getEvalDatasets(), getEvalReports()])
      setDatasets(ds || [])
      setReports(rp || [])
      if (ds && ds.length > 0 && !selectedDataset) {
        setSelectedDataset(ds[0].filename)
      }
    } catch { /* ignore */ } finally {
      setLoading(false)
    }
  }, [selectedDataset])

  useEffect(() => { loadData() }, [loadData])

  const handleRun = async () => {
    if (!selectedDataset) {
      showMsg('error', '请先选择一个数据集')
      return
    }
    setRunning(true)
    setLastResult(null)
    try {
      const result = await runEvaluation({
        dataset_path: selectedDataset,
        concurrency,
        retrieval_only: retrievalOnly,
      })
      setLastResult(result)
      showMsg('success', result.message)
      loadData()
    } catch (err) {
      showMsg('error', err.message || '评测失败')
    } finally {
      setRunning(false)
    }
  }

  return (
    <div>
      {toast.msg && <div className={`kb-toast kb-toast-${toast.type}`}>{toast.msg}</div>}

      {/* 评测配置 */}
      <div className="eval-run-panel">
        <h3 className="eval-run-title">运行评测</h3>
        <div className="eval-run-form">
          <div className="eval-form-row">
            <label>选择数据集</label>
            <select
              className="admin-filter-select"
              value={selectedDataset}
              onChange={e => setSelectedDataset(e.target.value)}
              disabled={datasets.length === 0}
            >
              {datasets.length === 0 && <option>暂无数据集</option>}
              {datasets.map((ds, i) => (
                <option key={i} value={ds.filename}>{ds.name}（{ds.question_count} 条）</option>
              ))}
            </select>
          </div>
          <div className="eval-form-row">
            <label>并发数</label>
            <input
              type="number"
              min={1}
              max={10}
              className="admin-search-input"
              style={{ width: 100 }}
              value={concurrency}
              onChange={e => setConcurrency(Number(e.target.value))}
            />
          </div>
          <div className="eval-form-row">
            <label>
              <input type="checkbox" checked={retrievalOnly} onChange={e => setRetrievalOnly(e.target.checked)} />
              {' '}仅评测检索（跳过生成评判）
            </label>
          </div>
          <button className="admin-action-btn primary" onClick={handleRun} disabled={running || !datasets.length}>
            {running ? '评测运行中...' : '开始评测'}
          </button>
        </div>
        {running && (
          <div className="eval-running-hint">
            <div className="admin-loading-spinner" style={{ width: 20, height: 20 }} />
            <span>评测正在运行，每条问题需要调用 Agent 处理并由 LLM 评分，请耐心等待...</span>
          </div>
        )}
      </div>

      {/* 本次结果 */}
      {lastResult && lastResult.summary && (
        <div className="eval-result-panel">
          <h3 className="eval-run-title">本次评测结果</h3>
          <div className="eval-metrics-grid">
            <div className="eval-metric-card">
              <div className="eval-metric-value">{formatPercent(lastResult.summary.pass_rate)}</div>
              <div className="eval-metric-label">通过率</div>
            </div>
            <div className="eval-metric-card">
              <div className="eval-metric-value">{lastResult.summary.avg_recall_at_k?.toFixed(3)}</div>
              <div className="eval-metric-label">Recall@K</div>
            </div>
            <div className="eval-metric-card">
              <div className="eval-metric-value">{lastResult.summary.avg_faithfulness?.toFixed(3)}</div>
              <div className="eval-metric-label">忠实度</div>
            </div>
            <div className="eval-metric-card">
              <div className="eval-metric-value">{lastResult.summary.avg_answer_relevancy?.toFixed(3)}</div>
              <div className="eval-metric-label">相关性</div>
            </div>
            <div className="eval-metric-card">
              <div className="eval-metric-value">{lastResult.summary.avg_completeness?.toFixed(3)}</div>
              <div className="eval-metric-label">完整性</div>
            </div>
            <div className="eval-metric-card">
              <div className="eval-metric-value">{lastResult.summary.avg_latency_ms?.toFixed(0)}ms</div>
              <div className="eval-metric-label">平均延迟</div>
            </div>
          </div>
          <div className="eval-result-paths">
            <span>📄 JSON: {lastResult.report_json_path}</span>
            <span>📝 Markdown: {lastResult.report_md_path}</span>
          </div>
        </div>
      )}

      {/* 历史报告列表 */}
      <div className="eval-reports-section">
        <h3 className="eval-run-title">历史报告</h3>
        {loading ? (
          <div className="admin-loading"><div className="admin-loading-spinner" /><span>加载中...</span></div>
        ) : reports.length === 0 ? (
          <div className="eval-empty-small">暂无评测报告</div>
        ) : (
          <div className="admin-table-wrapper">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>数据集</th>
                  <th>问题数</th>
                  <th>通过率</th>
                  <th>生成时间</th>
                  <th>文件</th>
                </tr>
              </thead>
              <tbody>
                {reports.map((r, i) => (
                  <tr key={i}>
                    <td style={{ fontWeight: 500 }}>{r.dataset_name}</td>
                    <td>{r.total_questions}</td>
                    <td>
                      <span className={`eval-pass-rate ${r.pass_rate >= 0.7 ? 'good' : r.pass_rate >= 0.5 ? 'mid' : 'low'}`}>
                        {formatPercent(r.pass_rate)}
                      </span>
                    </td>
                    <td>{formatDateTime(r.created_at)}</td>
                    <td><span className="eval-filename">{r.filename}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}

// ===== 主组件 =====
export default function EvaluationManager() {
  const [activeTab, setActiveTab] = useState('run')

  return (
    <>
      <div className="admin-page-header">
        <h1 className="admin-page-title">自动化评测</h1>
        <p className="admin-page-subtitle">生成评测数据集、运行全链路评测、查看评测报告</p>
      </div>
      <div className="admin-page-content">
        <div className="eval-tabs">
          <button
            className={`eval-tab ${activeTab === 'run' ? 'active' : ''}`}
            onClick={() => setActiveTab('run')}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <polygon points="5 3 19 12 5 21 5 3" />
            </svg>
            运行评测
          </button>
          <button
            className={`eval-tab ${activeTab === 'datasets' ? 'active' : ''}`}
            onClick={() => setActiveTab('datasets')}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><polyline points="14 2 14 8 20 8" />
            </svg>
            数据集管理
          </button>
        </div>

        {activeTab === 'run' ? <RunEvalTab /> : <DatasetTab />}
      </div>
    </>
  )
}
