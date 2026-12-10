import axios from 'axios'

export const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

const api = axios.create({ baseURL: API_URL, timeout: 180000 })

export const analyzeCompany = (company, stage) => api.post('/analyze', { company, stage })

export const getDeals = () => api.get('/deals')

export const getDeal = (id) => api.get(`/deals/${id}`)

export const deleteDeal = (id) => api.delete(`/deals/${id}`)

export const compareDeals = (company_a, company_b) => api.post('/compare', { company_a, company_b })

export const getSectors = () => api.get('/sectors')

/**
 * Run an analysis over Server-Sent Events.
 * onStep({agent, seconds, elapsed, sources_found}) fires as each agent finishes.
 * Resolves with the saved deal.
 */
export async function analyzeStream(company, stage, onStep, signal) {
  const res = await fetch(`${API_URL}/analyze/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ company, stage }),
    signal,
  })
  if (!res.ok || !res.body) {
    let detail = `Request failed (${res.status})`
    try {
      const body = await res.json()
      detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch { /* not JSON */ }
    throw new Error(detail)
  }

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let sep
    while ((sep = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, sep)
      buffer = buffer.slice(sep + 2)
      const event = /^event: (.*)$/m.exec(block)?.[1]
      const data = /^data: (.*)$/m.exec(block)?.[1]
      if (!event || data == null) continue
      const payload = JSON.parse(data)
      if (event === 'step') onStep?.(payload)
      else if (event === 'result') return payload
      else if (event === 'error') throw new Error(payload.detail || 'Analysis failed')
    }
  }
  throw new Error('Stream ended before a result arrived')
}
