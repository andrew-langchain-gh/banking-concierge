"""Vector-store retrieval over the synthetic banking knowledge base."""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from langchain_core.documents import Document
from langchain_core.vectorstores import InMemoryVectorStore
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

KB_DIR = Path(__file__).parent / "kb"

logger = logging.getLogger(__name__)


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


def _build_vector_store() -> InMemoryVectorStore:
    docs = _load_kb_documents()
    splitter = RecursiveCharacterTextSplitter(chunk_size=600, chunk_overlap=80)
    chunks = splitter.split_documents(docs)
    embeddings = _make_embeddings()
    return InMemoryVectorStore.from_documents(chunks, embeddings)


# Embedding the KB takes seconds, so concurrent first callers must share one
# build instead of each paying for (and racing) their own.
_vector_store: InMemoryVectorStore | None = None
_vector_store_lock = threading.Lock()


def get_vector_store() -> InMemoryVectorStore:
    global _vector_store
    if _vector_store is None:
        with _vector_store_lock:
            if _vector_store is None:
                _vector_store = _build_vector_store()
    return _vector_store


def warm_vector_store() -> None:
    """Build the vector store ahead of the first request, deferring to lazy build on failure."""
    try:
        get_vector_store()
    except Exception:
        logger.exception("Vector store warm-up failed; will build on first retrieval")


def retrieve(query: str, k: int = 4) -> list[Document]:
    return get_vector_store().similarity_search(query, k=k)
