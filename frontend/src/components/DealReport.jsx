import ClaimCheck from './ClaimCheck'
import CitedMarkdown, { CitationChip, CitedText } from './CitedMarkdown'
import RiskFlag from './RiskFlag'
import ScoreBar from './ScoreBar'
import SecFinancials from './SecFinancials'
import SourceList from './SourceList'
import VerdictBadge from './VerdictBadge'
import { formatHeadcount, formatMoney, formatScore, scoreColor } from '../utils'

const DIMENSIONS = ['team', 'market', 'traction', 'moat', 'financial']
const CITATION = /\[((?:[WDF]\d+)(?:\s*,\s*[WDF]\d+)*)\]/g

function countCitations(memo) {
  const counts = {}
  for (const m of (memo || '').matchAll(CITATION)) {
    for (const id of m[1].split(/\s*,\s*/)) counts[id] = (counts[id] || 0) + 1
  }
  return counts
}

const pctColor = (p) => (p == null ? 'text-gray-400' : p >= 80 ? 'text-green-600' : p >= 60 ? 'text-amber-600' : 'text-red-600')

export default function DealReport({ deal }) {
  const scores = deal.scores || {}
  const rationale = scores.rationale || {}
  const scoreSources = scores.sources || {}
  const sources = deal.sources || []
  const byId = Object.fromEntries(sources.map((s) => [s.id, s]))
  const sd = deal.structured_data || {}
  const verification = deal.verification || {}
  const timings = deal.timings || {}
  const chips = (ids = []) => ids.map((id) => <CitationChip key={id} id={id} source={byId[id]} />)
  // Only add chips the text doesn't already cite inline.
  const withChips = (text, ids = []) => {
    const inline = new Set([...(text || '').matchAll(CITATION)].flatMap((m) => m[1].split(/\s*,\s*/)))
    return <><CitedText text={text} sources={sources} />{chips(ids.filter((id) => !inline.has(id)))}</>
  }

  return (
    <div className="space-y-6">
      {deal.errors?.length > 0 && (
        <details className="bg-amber-50 border border-amber-200 rounded-lg px-4 py-3 text-sm text-amber-700">
          <summary className="cursor-pointer font-medium">{deal.errors.length} warning(s) during analysis</summary>
          <ul className="mt-2 list-disc pl-5 space-y-0.5 text-xs">{deal.errors.map((e, i) => <li key={i}>{e}</li>)}</ul>
        </details>
      )}

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <MetricCard label="Overall Score">
          <span className={`text-3xl font-bold ${scoreColor(deal.final_score)}`}>{formatScore(deal.final_score)}</span>
          <span className="text-gray-400 text-sm"> / 10</span>
        </MetricCard>
        <MetricCard label="Verdict"><VerdictBadge verdict={deal.verdict} /></MetricCard>
        <MetricCard label="Claims Source-Checked">
          <span className={`text-3xl font-bold ${pctColor(verification.supported_pct)}`}>
            {verification.supported_pct != null ? `${Math.round(verification.supported_pct)}%` : 'N/A'}
          </span>
          <span className="text-gray-400 text-sm"> of {verification.total_claims ?? 0}</span>
        </MetricCard>
        <MetricCard label="Sources · Time">
          <span className="text-xl font-semibold text-gray-800">{sources.length}</span>
          <span className="text-gray-400 text-sm"> sources · {timings.total != null ? `${Math.round(timings.total)}s` : 'N/A'}</span>
        </MetricCard>
      </div>

      <div className="grid md:grid-cols-5 gap-6">
        <div className="md:col-span-2 space-y-6">
          <Card title="Dimension Scores">
            {DIMENSIONS.map((dim) => (
              <ScoreBar
                key={dim}
                label={dim.charAt(0).toUpperCase() + dim.slice(1)}
                score={scores[dim]}
                rationale={rationale[dim] ? withChips(rationale[dim], scoreSources[dim]) : null}
              />
            ))}
          </Card>

          <Card title="Risk Flags">
            {(deal.risk_flags || []).length === 0 ? (
              <p className="text-sm text-gray-400">No significant risk flags identified.</p>
            ) : (
              deal.risk_flags.map((f, i) => (
                <RiskFlag key={i} severity={f.severity} label={f.label} detail={withChips(f.detail, f.sources)} />
              ))
            )}
          </Card>

          {deal.sec_financials?.metrics && Object.keys(deal.sec_financials.metrics).length > 0 && (
            <Card title="Reported Financials (SEC)">
              <SecFinancials data={deal.sec_financials} sources={sources} />
            </Card>
          )}

          <Card title="Key Facts">
            <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
              <Fact label="Total funding" value={formatMoney(sd.total_funding_usd)} ids={sd.field_sources?.total_funding_usd} chips={chips} />
              <Fact label="Last valuation" value={formatMoney(sd.last_valuation_usd)} ids={sd.field_sources?.last_valuation_usd} chips={chips} />
              <Fact label="Headcount" value={formatHeadcount(sd.employee_count)} ids={sd.field_sources?.employee_count} chips={chips} />
              <Fact label="Founded" value={sd.founded_year || 'N/A'} ids={sd.field_sources?.founded_year} chips={chips} />
              <Fact label="HQ" value={sd.headquarters || 'N/A'} ids={sd.field_sources?.headquarters} chips={chips} />
              <Fact label="Sector" value={sd.sector || deal.sector || 'N/A'} ids={sd.field_sources?.sector} chips={chips} />
            </dl>
            {sd.key_investors?.length > 0 && (
              <p className="text-xs text-gray-500 mt-3">
                <span className="font-medium text-gray-700">Investors:</span> {sd.key_investors.join(', ')}
                {chips(sd.field_sources?.key_investors)}
              </p>
            )}
          </Card>
        </div>

        <div className="md:col-span-3">
          <Card title="Investment Memo">
            <div className={`rounded-lg p-3 mb-4 text-sm font-medium ${
              deal.verdict === 'Invest' ? 'bg-green-50 text-green-700'
                : deal.verdict === 'Watch' ? 'bg-amber-50 text-amber-700' : 'bg-red-50 text-red-700'}`}>
              Verdict: <strong>{deal.verdict}</strong> · Score {formatScore(deal.final_score)} / 10
            </div>
            <CitedMarkdown sources={sources}>{deal.memo || 'No memo generated.'}</CitedMarkdown>
          </Card>
        </div>
      </div>

      <Card title="Source Check">
        <ClaimCheck claims={deal.claims} verification={verification} sources={sources} />
      </Card>

      <Card title={`Sources (${sources.length})`}>
        <SourceList sources={sources} citedCounts={countCitations(deal.memo)} />
      </Card>

      {deal.similar_deals?.length > 0 && (
        <Card title={`Comparable Past Deals (${deal.similar_deals.length})`}>
          <div className="grid md:grid-cols-3 gap-3">
            {deal.similar_deals.map((d, i) => (
              <div key={i} className="bg-gray-50 border border-gray-200 rounded-lg px-4 py-3 text-xs text-gray-600 line-clamp-6">{d}</div>
            ))}
          </div>
        </Card>
      )}

      {timings.total != null && (
        <p className="text-xs text-gray-400 text-center">
          Pipeline {timings.total}s · research {timings.research}s · data {timings.data}s · filings {timings.filing}s
          {' '}(in parallel) → analysis {timings.analysis}s → source check {timings.verify}s
        </p>
      )}
    </div>
  )
}

function Fact({ label, value, ids, chips }) {
  return (
    <div>
      <dt className="text-xs text-gray-400">{label}</dt>
      <dd className="font-medium text-gray-800">{value}{value !== 'N/A' && chips(ids)}</dd>
    </div>
  )
}

function MetricCard({ label, children }) {
  return (
    <div className="bg-white border border-gray-200 rounded-xl p-5">
      <p className="text-xs text-gray-400 font-medium uppercase tracking-wide mb-2">{label}</p>
      <div className="flex items-baseline gap-1 flex-wrap">{children}</div>
    </div>
  )
}

export function Card({ title, children }) {
  return (
    <div className="bg-white border border-gray-200 rounded-xl p-5">
      <h3 className="text-sm font-semibold text-gray-900 mb-4">{title}</h3>
      {children}
    </div>
  )
}
