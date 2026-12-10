import { useState } from 'react'
import { CitationChip } from './CitedMarkdown'

export const STATUS = {
  supported: { label: 'Supported', dot: 'bg-green-500', text: 'text-green-700', bg: 'bg-green-50' },
  partial: { label: 'Partial', dot: 'bg-amber-400', text: 'text-amber-700', bg: 'bg-amber-50' },
  unsupported: { label: 'Unsupported', dot: 'bg-red-500', text: 'text-red-700', bg: 'bg-red-50' },
  unverified: { label: 'Unverified', dot: 'bg-orange-400', text: 'text-orange-700', bg: 'bg-orange-50' },
  bad_citation: { label: 'Bad citation', dot: 'bg-red-500', text: 'text-red-700', bg: 'bg-red-50' },
  uncited: { label: 'Uncited', dot: 'bg-gray-400', text: 'text-gray-600', bg: 'bg-gray-50' },
}

const ORDER = ['unsupported', 'bad_citation', 'unverified', 'partial', 'uncited', 'supported']

export default function ClaimCheck({ claims = [], verification = {}, sources = [] }) {
  const [filter, setFilter] = useState('problems')
  const byId = Object.fromEntries(sources.map((s) => [s.id, s]))
  const isProblem = (c) => c.status !== 'supported'
  const shown = [...claims]
    .filter((c) => (filter === 'all' ? true : filter === 'problems' ? isProblem(c) : c.status === filter))
    .sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status))

  if (!claims.length) {
    return <p className="text-sm text-gray-400">No claims were extracted from the memo.</p>
  }

  const pct = verification.supported_pct

  return (
    <div>
      <div className="flex items-end justify-between gap-4 mb-4">
        <div>
          <p className="text-3xl font-bold text-gray-900">
            {pct != null ? `${Math.round(pct)}%` : 'N/A'}
            <span className="text-sm font-medium text-gray-400"> of claims supported by their source</span>
          </p>
          <p className="text-xs text-gray-400 mt-1">
            {verification.total_claims} claims checked · {verification.citation_coverage_pct ?? 0}% carry a citation.
            A claim counts as supported only if the checker's quote is found in the cited source.
          </p>
        </div>
      </div>

      <div className="flex gap-1.5 flex-wrap mb-4">
        {[['problems', 'Needs review'], ['all', 'All']].map(([key, label]) => (
          <FilterButton key={key} active={filter === key} onClick={() => setFilter(key)}>{label}</FilterButton>
        ))}
        {ORDER.filter((s) => verification[s]).map((s) => (
          <FilterButton key={s} active={filter === s} onClick={() => setFilter(s)}>
            <span className={`w-1.5 h-1.5 rounded-full ${STATUS[s].dot}`} /> {STATUS[s].label} {verification[s]}
          </FilterButton>
        ))}
      </div>

      {shown.length === 0 ? (
        <p className="text-sm text-gray-400">Nothing here: every claim is supported.</p>
      ) : (
        <ul className="space-y-2">
          {shown.map((c) => {
            const st = STATUS[c.status] || STATUS.uncited
            return (
              <li key={c.id} className="border border-gray-100 rounded-lg p-3">
                <div className="flex items-start gap-2">
                  <span className={`flex-shrink-0 mt-0.5 px-2 py-0.5 rounded-full text-[11px] font-semibold ${st.bg} ${st.text}`}>
                    {st.label}
                  </span>
                  <p className="text-sm text-gray-800 leading-snug">
                    {c.text}
                    {c.cited?.map((id) => <CitationChip key={id} id={id} source={byId[id]} />)}
                  </p>
                </div>
                {(c.evidence || c.note) && (
                  <div className="mt-2 ml-1 pl-3 border-l-2 border-gray-200 text-xs text-gray-500 space-y-1">
                    {c.evidence && <p className="italic">"{c.evidence}" {c.source_id && `(${c.source_id})`}</p>}
                    {c.note && <p>{c.note}</p>}
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

function FilterButton({ active, onClick, children }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border transition-colors ${
        active ? 'bg-gray-900 text-white border-gray-900' : 'bg-white text-gray-600 border-gray-200 hover:border-gray-400'}`}
    >
      {children}
    </button>
  )
}
