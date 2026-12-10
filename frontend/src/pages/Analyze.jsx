import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { analyzeStream } from '../api/client'
import DealReport from '../components/DealReport'

const STAGES = [
  { value: 'seed', label: 'Seed' },
  { value: 'series_a', label: 'Series A' },
  { value: 'series_b', label: 'Series B' },
]

const AGENTS = [
  { key: 'research', label: 'Web research', detail: 'Tavily search, 5 queries in parallel', parallel: true },
  { key: 'data', label: 'Company data', detail: 'Wikipedia, Yahoo Finance, Clearbit', parallel: true },
  { key: 'filing', label: 'SEC filings', detail: 'EDGAR XBRL financials and recent filings', parallel: true },
  { key: 'analysis', label: 'Scoring and memo', detail: 'Weighted scores, risk flags, cited memo' },
  { key: 'verify', label: 'Source check', detail: 'Every claim checked against its cited source' },
]

export default function Analyze() {
  const location = useLocation()
  const [company, setCompany] = useState(location.state?.prefill || '')
  const [stage, setStage] = useState('series_a')
  const [loading, setLoading] = useState(false)
  const [steps, setSteps] = useState({})
  const [elapsed, setElapsed] = useState(0)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const abortRef = useRef(null)

  useEffect(() => {
    if (!loading) return undefined
    const start = Date.now()
    const t = setInterval(() => setElapsed((Date.now() - start) / 1000), 200)
    return () => clearInterval(t)
  }, [loading])

  useEffect(() => () => abortRef.current?.abort(), [])

  const handleAnalyze = async () => {
    if (!company.trim() || loading) return
    abortRef.current = new AbortController()
    setLoading(true)
    setError(null)
    setResult(null)
    setSteps({})
    setElapsed(0)
    try {
      const deal = await analyzeStream(
        company.trim(),
        stage,
        (step) => setSteps((s) => ({ ...s, [step.agent]: step })),
        abortRef.current.signal,
      )
      setResult(deal)
    } catch (e) {
      if (e.name !== 'AbortError') {
        setError(e.message === 'Failed to fetch'
          ? 'Could not reach the backend. Is it running?'
          : e.message || 'Analysis failed.')
      }
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="max-w-6xl mx-auto px-6 py-10">
      <div className="mb-8">
        <h1 className="text-2xl font-bold text-gray-900 mb-1">Deal Research</h1>
        <p className="text-sm text-gray-500 mb-6">
          SEC filings, market data and web search in, a cited investment memo out. Every claim is checked against its source.
        </p>
        <div className="flex gap-3 flex-wrap">
          <input
            type="text"
            value={company}
            onChange={(e) => setCompany(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleAnalyze()}
            placeholder="Company name or ticker (e.g. Snowflake, Ramp, NVDA)"
            className="flex-1 min-w-64 border border-gray-200 rounded-lg px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-[#6366f1] focus:border-transparent"
          />
          <select
            value={stage}
            onChange={(e) => setStage(e.target.value)}
            className="border border-gray-200 rounded-lg px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-[#6366f1] bg-white"
          >
            {STAGES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
          <button
            onClick={handleAnalyze}
            disabled={loading || !company.trim()}
            className="bg-[#6366f1] hover:bg-[#4f46e5] disabled:opacity-50 disabled:cursor-not-allowed text-white px-6 py-2.5 rounded-lg text-sm font-semibold transition-colors"
          >
            {loading ? 'Analyzing...' : 'Run Analysis'}
          </button>
        </div>
      </div>

      {loading && <Progress steps={steps} elapsed={elapsed} />}

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-700 rounded-lg px-4 py-3 text-sm mb-6">{error}</div>
      )}

      {result && !loading && <DealReport deal={result} />}
    </div>
  )
}

function Progress({ steps, elapsed }) {
  const collectorsDone = ['research', 'data', 'filing'].every((k) => steps[k])
  const isRunning = (a) => !steps[a.key] && (a.parallel || (a.key === 'analysis' ? collectorsDone : steps.analysis))

  return (
    <div className="bg-white border border-gray-200 rounded-xl p-6 max-w-xl">
      <div className="flex justify-between items-baseline mb-4">
        <p className="text-sm font-semibold text-gray-900">Running agents</p>
        <p className="text-sm tabular-nums text-gray-500">{elapsed.toFixed(1)}s</p>
      </div>
      <ul className="space-y-3">
        {AGENTS.map((a) => {
          const done = steps[a.key]
          const running = isRunning(a)
          return (
            <li key={a.key} className="flex items-start gap-3">
              <span className="mt-0.5 w-4 h-4 flex-shrink-0 flex items-center justify-center">
                {done ? (
                  <span className="w-4 h-4 rounded-full bg-green-500 text-white text-[10px] flex items-center justify-center">✓</span>
                ) : running ? (
                  <span className="w-4 h-4 border-2 border-[#6366f1] border-t-transparent rounded-full animate-spin" />
                ) : (
                  <span className="w-3 h-3 rounded-full border-2 border-gray-200" />
                )}
              </span>
              <div className="flex-1">
                <p className={`text-sm font-medium ${done || running ? 'text-gray-900' : 'text-gray-400'}`}>
                  {a.label}
                  {a.parallel && <span className="ml-2 text-[10px] uppercase tracking-wide text-gray-400">parallel</span>}
                </p>
                <p className="text-xs text-gray-400">{a.detail}</p>
              </div>
              {done && (
                <span className="text-xs text-gray-500 tabular-nums">
                  {done.seconds != null ? `${done.seconds}s` : ''}
                  {done.sources_found > 0 && ` · ${done.sources_found} sources`}
                </span>
              )}
            </li>
          )
        })}
      </ul>
    </div>
  )
}
