import request from './request'

export const getConversations = (page = 1, pageSize = 20) =>
  request.get('/conversations', { params: { page, page_size: pageSize } })

export const createConversation = (title) =>
  request.post('/conversations', { title })

export const getConversationDetail = (id) =>
  request.get(`/conversations/${id}`)

export const updateConversation = (id, title) =>
  request.put(`/conversations/${id}`, { title })

export const deleteConversation = (id) =>
  request.delete(`/conversations/${id}`)
