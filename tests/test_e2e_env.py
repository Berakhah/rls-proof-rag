import os

import pytest

from app import e2e


def test_e2e_drops_llm_base_url(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://x")
    monkeypatch.setenv("RAG_EMBEDDER", "hash") 
    with pytest.raises(SystemExit):
        e2e.main()
    assert "LLM_BASE_URL" not in os.environ
