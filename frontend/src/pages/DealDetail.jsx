import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { deleteDeal, getDeal } from '../api/client'
import DealReport from '../components/DealReport'
import { formatDate } from '../utils'

export default function DealDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [deal, setDeal] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    setDeal(null)
    getDeal(id)
      .then((r) => setDeal(r.data))
      .catch((e) => setError(e.response?.status === 404 ? 'Deal not found.' : 'Failed to load deal.'))
  }, [id])

  const handleDelete = async () => {
    if (!window.confirm(`Delete the ${deal.company} analysis? This cannot be undone.`)) return
    await deleteDeal(deal.id)
    navigate('/deals')
  }

  return (
    <div className="max-w-6xl mx-auto px-6 py-10">
      <Link to="/deals" className="text-xs text-gray-400 hover:text-gray-700">← All deals</Link>
      {error && <div className="mt-4 bg-red-50 border border-red-200 text-red-700 rounded-lg px-4 py-3 text-sm">{error}</div>}
      {!deal && !error && <p className="mt-8 text-sm text-gray-400">Loading...</p>}
      {deal && (
        <>
          <div className="flex items-end justify-between gap-4 mt-2 mb-6 flex-wrap">
            <div>
              <h1 className="text-2xl font-bold text-gray-900">{deal.company}</h1>
              <p className="text-sm text-gray-500 capitalize">
                {deal.stage?.replace('_', ' ')} · analyzed {formatDate(deal.analyzed_at)}
              </p>
            </div>
            <div className="flex gap-2">
              <button
                onClick={() => navigate('/', { state: { prefill: deal.company } })}
                className="px-3 py-1.5 rounded-lg text-xs font-medium border border-gray-200 bg-white hover:border-gray-400"
              >
                Re-run
              </button>
              <button
                onClick={handleDelete}
                className="px-3 py-1.5 rounded-lg text-xs font-medium border border-red-200 text-red-600 bg-white hover:bg-red-50"
              >
                Delete
              </button>
            </div>
          </div>
          <DealReport deal={deal} />
        </>
      )}
    </div>
  )
}
