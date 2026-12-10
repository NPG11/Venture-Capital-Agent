"""Vector memory of past deals (ChromaDB), used to pull comparables into new analyses."""

import os

CHROMA_PATH = os.environ.get("CHROMA_PATH", "./chroma_db")
COLLECTION = "past_deals"


def _collection():
    import chromadb

    return chromadb.PersistentClient(path=CHROMA_PATH).get_or_create_collection(COLLECTION)


def deal_document(state: dict) -> str:
    sd = state.get("structured_data") or {}
    scores = {k: v for k, v in (state.get("scores") or {}).items() if k != "rationale"}
    memo = (state.get("memo") or "")[:600]
    return (
        f"{state.get('company')} | stage {state.get('stage')} | sector {sd.get('sector') or 'unknown'} | "
        f"verdict {state.get('verdict')} | score {state.get('final_score')} | scores {scores}\n{memo}"
    )


def remember_deal(deal_id: int, state: dict) -> None:
    _collection().upsert(
        ids=[str(deal_id)],
        documents=[deal_document(state)],
        metadatas=[{"company": state.get("company") or "", "verdict": state.get("verdict") or ""}],
    )


def similar_deals(company: str, query: str, k: int = 3) -> list[str]:
    col = _collection()
    count = col.count()
    if count == 0:
        return []
    res = col.query(query_texts=[f"{company} {query[:300]}"], n_results=min(k + 1, count))
    docs, metas = res["documents"][0], res["metadatas"][0]
    # Skip earlier analyses of the same company: they are not comparables.
    return [d for d, m in zip(docs, metas) if (m or {}).get("company", "").lower() != company.lower()][:k]
