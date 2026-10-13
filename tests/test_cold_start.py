import importlib
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from concierge import retrieval

graph_module = importlib.import_module("concierge.graph")


@pytest.fixture
def fresh_store():
    """Reset the shared vector store so each test starts cold."""
    original = retrieval._vector_store
    retrieval._vector_store = None
    yield
    retrieval._vector_store = original


def test_agent_node_reuses_bound_model():
    response = AIMessage(
        content="",
        tool_calls=[{"name": "search_banking_docs", "args": {"query": "fees"}, "id": "1"}],
    )
    fake_model = mock.Mock()
    fake_model.invoke.return_value = response

    with (
        mock.patch.object(graph_module, "_MODEL", fake_model),
        mock.patch.object(graph_module, "_make_model") as make_model,
    ):
        first = graph_module.agent_node({"messages": [HumanMessage("hi")]})
        second = graph_module.agent_node(
            {"messages": [HumanMessage("again")], "retrieval_calls": 2}
        )

    make_model.assert_not_called()
    assert fake_model.invoke.call_count == 2
    sent = fake_model.invoke.call_args_list[0].args[0]
    assert isinstance(sent[0], SystemMessage)
    assert sent[0].content == graph_module.SYSTEM_PROMPT
    assert sent[1].content == "hi"
    assert first == {"messages": [response], "retrieval_calls": 1}
    assert second == {"messages": [response], "retrieval_calls": 3}


def test_concurrent_first_calls_build_once(fresh_store):
    builds = []
    barrier = threading.Barrier(8)

    def slow_build():
        builds.append(1)
        time.sleep(0.1)
        return object()

    def call():
        barrier.wait()
        return retrieval.get_vector_store()

    with (
        mock.patch.object(retrieval, "_build_vector_store", side_effect=slow_build),
        ThreadPoolExecutor(max_workers=8) as pool,
    ):
        stores = list(pool.map(lambda _: call(), range(8)))

    assert len(builds) == 1
    assert all(store is stores[0] for store in stores)


def test_warm_initializes_store_before_retrieval(fresh_store):
    store = object()
    with mock.patch.object(retrieval, "_build_vector_store", return_value=store) as build:
        retrieval.warm_vector_store()
        assert retrieval._vector_store is store
        assert retrieval.get_vector_store() is store
    build.assert_called_once()


def test_warm_failure_is_logged_and_lazy_build_retries(fresh_store, caplog):
    store = object()
    with mock.patch.object(
        retrieval,
        "_build_vector_store",
        side_effect=[RuntimeError("embeddings down"), RuntimeError("still down"), store],
    ):
        with caplog.at_level(logging.ERROR, logger=retrieval.__name__):
            retrieval.warm_vector_store()
            importlib.reload(graph_module)
        assert retrieval._vector_store is None
        assert "warm-up failed" in caplog.text
        assert retrieval.get_vector_store() is store


def test_initialized_store_is_not_rebuilt(fresh_store):
    store = object()
    with mock.patch.object(retrieval, "_build_vector_store", return_value=store) as build:
        retrieval.warm_vector_store()
        retrieval.warm_vector_store()
        retrieval.get_vector_store()
        retrieval.get_vector_store()
    build.assert_called_once()
