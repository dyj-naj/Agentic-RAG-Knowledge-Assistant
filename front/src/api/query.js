import request from './request'

export const query = (data) => request.post('/query', data)

export function createStreamConnection(queryText, sessionId) {
  const token = localStorage.getItem('token')
  const params = new URLSearchParams({ query: queryText })
  if (sessionId) params.append('session_id', sessionId)
  const url = `/api/query/stream?${params.toString()}`

  const eventSource = new EventSource(url)

  // EventSource doesn't support custom headers, so we pass token via query param
  // The backend SSE endpoint reads from query params or we use a workaround
  // Actually, let's use fetch with ReadableStream instead for proper auth
  eventSource.close()
  return createFetchStream(queryText, sessionId)
}

function createFetchStream(queryText, sessionId, conversationId) {
  const token = localStorage.getItem('token')
  const params = new URLSearchParams({ query: queryText })
  if (sessionId) params.append('session_id', sessionId)
  if (conversationId) params.append('conversation_id', conversationId)

  const controller = new AbortController()

  const promise = fetch(`/api/query/stream?${params.toString()}`, {
    headers: {
      Authorization: `Bearer ${token}`,
    },
    signal: controller.signal,
  }).then(async (response) => {
    if (!response.ok) {
      const err = await response.json().catch(() => ({}))
      throw new Error(err.detail || err.message || '请求失败')
    }
    return response.body
  })

  return { promise, abort: () => controller.abort() }
}

export async function* streamQuery(queryText, sessionId, conversationId) {
  const { promise, abort } = createFetchStream(queryText, sessionId, conversationId)

  try {
    const body = await promise
    const reader = body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''

      for (const line of lines) {
        if (line.startsWith('data: ')) {
          const data = line.slice(6).trim()
          if (data) {
            try {
              yield JSON.parse(data)
            } catch {
              // skip malformed JSON
            }
          }
        }
      }
    }

    if (buffer.startsWith('data: ')) {
      const data = buffer.slice(6).trim()
      if (data) {
        try {
          yield JSON.parse(data)
        } catch {
          // skip
        }
      }
    }
  } finally {
    abort()
  }
}
