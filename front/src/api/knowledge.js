import request from './request'

// 获取用户知识库文档列表
export const getKnowledgeDocs = (page = 1, pageSize = 20) =>
  request.get('/knowledge', { params: { page, page_size: pageSize } })

// 上传文档到知识库（支持文件和文本）
export const uploadKnowledgeDoc = (formData) =>
  request.post('/knowledge/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120000,
  })

// 添加文本文档
export const addTextDoc = (data) =>
  request.post('/knowledge/text', data)

// 删除知识库文档
export const deleteKnowledgeDoc = (id) =>
  request.delete(`/knowledge/${id}`)

// 获取文档详情
export const getKnowledgeDocDetail = (id) =>
  request.get(`/knowledge/${id}`)
