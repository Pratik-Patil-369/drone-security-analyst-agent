import type { IndexedFrame, QAResponse, ScenarioAnalysisResult, ScenarioMeta } from './types'

const BASE_URL = (import.meta.env.VITE_API_URL || '').trim().replace(/\/+$/, '')

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {}
  if (init?.body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }
  const res = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers: { ...headers, ...(init?.headers as Record<string, string> | undefined) },
  })
  if (!res.ok) {
    const txt = await res.text()
    throw new Error(`${res.status} ${res.statusText}: ${txt}`)
  }
  return res.json() as Promise<T>
}

export const api = {
  listScenarios: () => fetchJson<ScenarioMeta[]>('/api/scenarios'),
  getScenario: (id: string) => fetchJson<ScenarioAnalysisResult>(`/api/scenarios/${encodeURIComponent(id)}`),
  analyzeScenario: (id: string, threshold: number) =>
    fetchJson<ScenarioAnalysisResult>(
      `/api/scenarios/${encodeURIComponent(id)}/analyze?surprise_threshold=${encodeURIComponent(String(threshold))}`,
      { method: 'POST' },
    ),
  resetScenario: (id: string) =>
    fetchJson<ScenarioAnalysisResult>(`/api/scenarios/${encodeURIComponent(id)}/reset`, { method: 'POST' }),
  injectFrame: (
    id: string,
    payload: {
      description: string
      zone: string
      timestamp: string
      altitude_m: number
      battery_pct: number
      link_quality_pct: number
      speed_mps: number
    },
  ) =>
    fetchJson<ScenarioAnalysisResult>(`/api/scenarios/${encodeURIComponent(id)}/inject`, {
      method: 'POST',
      body: JSON.stringify({ scenario_id: id, ...payload }),
    }),
  searchFrames: (params: Record<string, string>) => {
    const sp = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v) sp.set(k, v)
    })
    return fetchJson<IndexedFrame[]>(`/api/search?${sp.toString()}`)
  },
  askQA: (scenarioId: string, question: string) =>
    fetchJson<QAResponse>('/api/qa', {
      method: 'POST',
      body: JSON.stringify({ scenario_id: scenarioId, question }),
    }),
}
