"""Relevance filtering and cross-query deduplication in search_banking_docs."""

from __future__ import annotations

import pytest
from langchain_core.documents import Document

from concierge import retrieval
from concierge.tools import search_banking_docs

LIMITS = Document(
    page_content="ATM cash withdrawal limit is $300 per day by default.",
    metadata={"source": "debit_cards.md"},
)
REPLACEMENT = Document(
    page_content="Standard debit card replacement is free; expedited delivery is $15.",
    metadata={"source": "debit_cards.md"},
)
OFF_TOPIC = Document(
    page_content="Branch lobby hours are 9:00 AM to 5:00 PM on weekdays.",
    metadata={"source": "branches_atms.md"},
)


class _FakeStore:
    def __init__(self, hits: dict[str, list[tuple[Document, float]]]) -> None:
        self._hits = hits

    def similarity_search_with_score(
        self, query: str, k: int = 4
    ) -> list[tuple[Document, float]]:
        return self._hits.get(query, [])[:k]


@pytest.fixture
def fake_store(monkeypatch):
    def _install(hits):
        store = _FakeStore(hits)
        monkeypatch.setattr(retrieval, "get_vector_store", lambda: store)
        return store

    return _install


def _blocks(result: str) -> list[str]:
    return result.split("\n\n---\n\n")


def test_near_synonymous_queries_return_no_duplicate_chunks(fake_store):
    overlapping = [(LIMITS, 0.62), (REPLACEMENT, 0.48)]
    fake_store(
        {
            "debit card daily limits": overlapping,
            "debit card withdrawal cap": overlapping,
            "how much can I take out with my debit card": overlapping,
        }
    )

    result = search_banking_docs.invoke(
        {
            "queries": [
                "debit card daily limits",
                "debit card withdrawal cap",
                "how much can I take out with my debit card",
            ]
        }
    )

    blocks = _blocks(result)
    assert len(blocks) == len(set(blocks)) == 2


def test_query_without_relevant_documents_returns_fewer_than_k(fake_store):
    fake_store({"sailboat insurance": [(OFF_TOPIC, 0.11), (LIMITS, 0.08)]})

    result = search_banking_docs.invoke({"query": "sailboat insurance", "k": 4})

    assert result == "No relevant documentation found."


def test_merged_results_are_capped(fake_store):
    hits = {}
    for i in range(4):
        query = f"topic {i}"
        hits[query] = [
            (
                Document(
                    page_content=f"chunk {i}-{j}",
                    metadata={"source": f"doc_{i}.md"},
                ),
                0.5,
            )
            for j in range(4)
        ]
    fake_store(hits)

    chunks = retrieval.retrieve(list(hits))

    assert len(chunks) == retrieval.MAX_MERGED_CHUNKS
