import request from './request'

// 系统统计
export function getStats() {
  return request.get('/admin/stats')
}

// 用户管理
export function getUsers(params = {}) {
  return request.get('/admin/users', { params })
}

export function updateUser(userId, data) {
  return request.put(`/admin/users/${userId}`, data)
}

export function deleteUser(userId) {
  return request.delete(`/admin/users/${userId}`)
}

// 对话管理
export function getConversations(params = {}) {
  return request.get('/admin/conversations', { params })
}

export function getConversationDetail(conversationId) {
  return request.get(`/admin/conversations/${conversationId}`)
}

export function deleteConversation(conversationId) {
  return request.delete(`/admin/conversations/${conversationId}`)
}

// 知识库管理
export function getKnowledgeDocs(params = {}) {
  return request.get('/admin/knowledge', { params })
}

export function deleteKnowledgeDoc(docId) {
  return request.delete(`/admin/knowledge/${docId}`)
}

// 系统配置
export function getSettings() {
  return request.get('/admin/settings')
}

// 评测管理
export function getEvalDatasets() {
  return request.get('/eval/datasets')
}

export function generateEvalDataset(data) {
  return request.post('/eval/generate-dataset', data, { timeout: 300000 })
}

export function runEvaluation(data) {
  return request.post('/eval/run', data, { timeout: 600000 })
}

export function getEvalReports() {
  return request.get('/eval/reports')
}

export function getEvalReportDetail(filename) {
  return request.get(`/eval/reports/${filename}`)
}

// 全局知识库管理
export function getGlobalKnowledge(params = {}) {
  return request.get('/admin/global-knowledge', { params })
}

export function addGlobalKnowledgeText(data) {
  return request.post('/admin/global-knowledge', data, { timeout: 120000 })
}

export function uploadGlobalKnowledgeFile(formData) {
  return request.post('/admin/global-knowledge/upload', formData, {
    timeout: 120000,
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export function deleteGlobalKnowledgeDoc(docId) {
  return request.delete(`/admin/global-knowledge/${encodeURIComponent(docId)}`)
}

export function updateGlobalKnowledgeDoc(docId, data) {
  return request.put(`/admin/global-knowledge/${encodeURIComponent(docId)}`, data, { timeout: 120000 })
}
