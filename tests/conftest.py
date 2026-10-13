"""Keep `concierge` imports offline: no Context Hub pull, no embedding calls."""

import os
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

os.environ.setdefault("LANGSMITH_API_KEY", "test-key")
os.environ.setdefault("OPENAI_API_KEY", "test-key")
os.environ["LANGSMITH_TRACING"] = "false"

mock.patch(
    "langsmith.Client.pull_agent", side_effect=RuntimeError("offline")
).start()
mock.patch(
    "langchain_openai.OpenAIEmbeddings.embed_documents",
    lambda self, texts: [[float(len(text)), 1.0] for text in texts],
).start()
