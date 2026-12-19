import sys
import types

import pytest

import rag


def test_chunk_text_keeps_short_sentences_together():
    assert rag.chunk_text("First sentence. Second sentence.", size=40, overlap=0) == [
        "First sentence. Second sentence."
    ]


def test_chunk_text_splits_long_sentences_at_word_boundaries():
    chunks = rag.chunk_text("one two three four five six seven", size=10, overlap=0)
    assert chunks == ["one two", "three four", "five six", "seven"]
    assert all(len(chunk) <= 10 for chunk in chunks)


def test_chunk_text_uses_environment_configuration(monkeypatch):
    monkeypatch.setenv("RAG_CHUNK_SIZE", "8")
    monkeypatch.setenv("RAG_CHUNK_OVERLAP", "0")
    assert all(len(chunk) <= 8 for chunk in rag.chunk_text("one two three four"))


@pytest.mark.parametrize("size,overlap", [(0, 0), (10, -1), (10, 10)])
def test_chunk_text_rejects_invalid_configuration(size, overlap):
    with pytest.raises(ValueError):
        rag.chunk_text("some text", size=size, overlap=overlap)


class FakeCollection:
    metadata = {"hnsw:space": "cosine"}

    def __init__(self):
        self.rows = {}

    def get(self, where=None, include=None):
        source = where["source"]
        ids = [key for key, row in self.rows.items() if row["metadata"]["source"] == source]
        return {"ids": ids, "metadatas": [self.rows[key]["metadata"] for key in ids]}

    def upsert(self, ids, documents, metadatas):
        for key, document, metadata in zip(ids, documents, metadatas):
            self.rows[key] = {"document": document, "metadata": metadata}

    def delete(self, ids):
        for key in ids:
            self.rows.pop(key, None)

    def count(self):
        return len(self.rows)

    def query(self, query_texts, n_results):
        return {
            "ids": [["good", "weak"][:n_results]],
            "documents": [["relevant passage", "unrelated text"][:n_results]],
            "metadatas": [[
                {"source": "policy.pdf", "page": 1},
                {"source": "other.pdf", "page": 2}
            ][:n_results]],
            "distances": [[0.1, 1.8][:n_results]]
        }


def test_reupload_removes_stale_chunks_after_success(monkeypatch):
    collection = FakeCollection()
    collection.upsert(
        ids=["policy.pdf-p1-c0", "policy.pdf-p1-c1"],
        documents=["old chunk one", "old chunk two"],
        metadatas=[
            {"source": "policy.pdf", "page": 1},
            {"source": "policy.pdf", "page": 1}
        ]
    )
    monkeypatch.setattr(rag, "get_collection", lambda: collection)

    class Page:
        def extract_text(self):
            return "A short replacement sentence."

    class Reader:
        pages = [Page()]

    monkeypatch.setitem(sys.modules, "pypdf", types.SimpleNamespace(PdfReader=lambda path: Reader()))
    assert rag.ingest_pdf("unused.pdf", "policy.pdf") == 1
    assert set(collection.rows) == {"policy.pdf-p1-c0"}
    assert collection.rows["policy.pdf-p1-c0"]["document"] == "A short replacement sentence."


def test_search_filters_low_relevance_chunks(monkeypatch):
    collection = FakeCollection()
    collection.rows["existing"] = {
        "document": "indexed", "metadata": {"source": "policy.pdf", "page": 1}
    }
    monkeypatch.setattr(rag, "get_collection", lambda: collection)
    monkeypatch.setenv("RAG_MIN_RELEVANCE", "0.5")

    results = rag.search("purchase threshold", k=2)
    assert len(results) == 1
    assert results[0]["id"] == "good"
    assert results[0]["relevance"] == 0.95
    assert results[0]["source"] == "policy.pdf"
