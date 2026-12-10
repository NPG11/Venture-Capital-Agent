import { CitationChip } from './CitedMarkdown'
import { formatMoney } from '../utils'

const ROWS = [
  ['revenue', 'Revenue'],
  ['gross_profit', 'Gross profit'],
  ['operating_income', 'Operating income'],
  ['net_income', 'Net income'],
  ['operating_cash_flow', 'Operating cash flow'],
  ['rd_expense', 'R&D expense'],
  ['cash', 'Cash & equivalents'],
]

const signedMoney = (v) => (v == null ? 'N/A' : v < 0 ? `-${formatMoney(-v)}` : formatMoney(v))

export default function SecFinancials({ data, sources = [] }) {
  if (!data?.metrics || !Object.keys(data.metrics).length) return null
  const f1 = sources.find((s) => s.id === 'F1')
  const m = data.metrics
  const d = data.derived || {}
  const fy = m.revenue?.fiscal_year

  return (
    <div>
      <p className="text-xs text-gray-400 mb-3">
        {data.company?.name} · CIK {data.company?.cik} · straight from SEC XBRL data, no model in the loop
        <CitationChip id="F1" source={f1} />
      </p>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-xs text-gray-400 border-b border-gray-100">
            <th className="text-left font-medium py-1.5">Metric</th>
            <th className="text-right font-medium py-1.5">{fy ? `FY${fy}` : 'Latest'}</th>
            <th className="text-right font-medium py-1.5">YoY</th>
          </tr>
        </thead>
        <tbody>
          {ROWS.filter(([k]) => m[k]).map(([k, label]) => (
            <tr key={k} className="border-b border-gray-50">
              <td className="py-1.5 text-gray-600">{label}</td>
              <td className="py-1.5 text-right font-medium text-gray-900 tabular-nums">{signedMoney(m[k].value)}</td>
              <td className={`py-1.5 text-right tabular-nums ${
                m[k].yoy_growth_pct == null ? 'text-gray-300' : m[k].yoy_growth_pct >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                {m[k].yoy_growth_pct == null ? '—' : `${m[k].yoy_growth_pct > 0 ? '+' : ''}${m[k].yoy_growth_pct}%`}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="flex gap-4 flex-wrap mt-3 text-xs text-gray-500">
        {d.gross_margin_pct != null && <span>Gross margin <b className="text-gray-800">{d.gross_margin_pct}%</b></span>}
        {d.operating_margin_pct != null && <span>Operating margin <b className="text-gray-800">{d.operating_margin_pct}%</b></span>}
        {d.monthly_burn_usd != null && <span>Burn <b className="text-gray-800">{formatMoney(d.monthly_burn_usd)}/mo</b></span>}
        {d.runway_months != null && <span>Runway <b className="text-gray-800">{d.runway_months} mo</b></span>}
      </div>
    </div>
  )
}
