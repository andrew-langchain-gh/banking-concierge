"""Vector-store retrieval over the synthetic banking knowledge base."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from langchain_core.documents import Document
from langchain_core.vectorstores import InMemoryVectorStore
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

KB_DIR = Path(__file__).parent / "kb"

# Cosine-similarity floor below which a chunk is filler rather than an answer,
# and the ceiling on chunks merged across a multi-query call so a four-topic
# request cannot cost much more than twice a single-topic one.
SCORE_THRESHOLD = 0.3
MAX_MERGED_CHUNKS = 8


def _make_embeddings() -> OpenAIEmbeddings:
    """Create an OpenAIEmbeddings instance."""
    base_url = os.getenv("BASE_URL")
    return OpenAIEmbeddings(
        model="text-embedding-3-small",
        base_url=base_url,
        api_key=os.environ["LANGSMITH_API_KEY"],
    )


def _load_kb_documents() -> list[Document]:
    docs: list[Document] = []
    for md_path in sorted(KB_DIR.glob("*.md")):
        text = md_path.read_text(encoding="utf-8")
        docs.append(
            Document(
                page_content=text,
                metadata={"source": md_path.name, "topic": md_path.stem},
            )
        )
    return docs


@lru_cache(maxsize=1)
def get_vector_store() -> InMemoryVectorStore:
    docs = _load_kb_documents()
    splitter = RecursiveCharacterTextSplitter(chunk_size=600, chunk_overlap=80)
    chunks = splitter.split_documents(docs)
    embeddings = _make_embeddings()
    return InMemoryVectorStore.from_documents(chunks, embeddings)


def retrieve(
    queries: list[str] | str,
    k: int = 4,
    score_threshold: float = SCORE_THRESHOLD,
    max_chunks: int = MAX_MERGED_CHUNKS,
) -> list[Document]:
    """Retrieve chunks for one or more queries, relevance-filtered and deduplicated."""
    if isinstance(queries, str):
        queries = [queries]
    store = get_vector_store()
    scored: list[tuple[float, Document]] = []
    for query in queries:
        for chunk, score in store.similarity_search_with_score(query, k=k):
            if score >= score_threshold:
                scored.append((score, chunk))
    scored.sort(key=lambda pair: pair[0], reverse=True)

    merged: list[Document] = []
    seen: set[tuple[str, str]] = set()
    for _, chunk in scored:
        key = (chunk.metadata.get("source", ""), chunk.page_content)
        if key in seen:
            continue
        seen.add(key)
        merged.append(chunk)
        if len(merged) >= max_chunks:
            break
    return merged
