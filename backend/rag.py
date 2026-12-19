"""PDF retrieval using sentence-aware chunks and scored Chroma results."""

import math
import os
import re

_collection = None  # created on first use; loading the embedding model is slow


def get_collection():
    global _collection
    if _collection is None:
        import chromadb
        from chromadb.utils import embedding_functions

        client = chromadb.PersistentClient(
            path=os.getenv("CHROMA_DIR", "data/chroma")
        )
        model_name = os.getenv("RAG_EMBEDDING_MODEL", "all-MiniLM-L6-v2")
        embedder = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=model_name
        )
        collection = client.get_or_create_collection(
            "documents",
            embedding_function=embedder,
            metadata={
                "hnsw:space": "cosine",
                "embedding_model": model_name
            }
        )
        stored_model = (getattr(collection, "metadata", None) or {}).get(
            "embedding_model"
        )
        if stored_model and stored_model != model_name:
            raise ValueError(
                "The configured embedding model differs from the indexed model; re-index documents before changing it."
            )
        if not stored_model and model_name != "all-MiniLM-L6-v2":
            raise ValueError(
                "This existing index uses the default embedding model; re-index documents before changing it."
            )
        _collection = collection
    return _collection


def _positive_int(value, name):
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        raise ValueError("{} must be a positive integer.".format(name))
    if parsed <= 0:
        raise ValueError("{} must be a positive integer.".format(name))
    return parsed


def _chunk_settings(size=None, overlap=None):
    if size is None:
        size = _positive_int(os.getenv("RAG_CHUNK_SIZE", "800"), "RAG_CHUNK_SIZE")
    else:
        size = _positive_int(size, "size")
    if overlap is None:
        overlap = int(os.getenv("RAG_CHUNK_OVERLAP", "100"))
    if isinstance(overlap, bool) or not isinstance(overlap, int):
        raise ValueError("overlap must be a non-negative integer.")
    if overlap < 0 or overlap >= size:
        raise ValueError("overlap must be non-negative and smaller than size.")
    return size, overlap


def _split_long_sentence(sentence, size):
    """Split an overlong sentence at word boundaries where possible."""
    words = sentence.split()
    parts = []
    current = ""
    for word in words:
        if len(word) > size:
            if current:
                parts.append(current)
                current = ""
            parts.extend(word[i:i + size] for i in range(0, len(word), size))
            continue
        candidate = "{}{}{}".format(current, " " if current else "", word)
        if len(candidate) > size:
            parts.append(current)
            current = word
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


def _overlap_tail(text, overlap):
    if overlap <= 0 or len(text) <= overlap:
        return text if overlap > 0 else ""
    tail = text[-overlap:]
    if " " in tail:
        tail = tail.split(" ", 1)[1]
    else:
        return ""
    return tail.strip()


def chunk_text(text, size=None, overlap=None):
    """Split text at sentence boundaries, with bounded word-level fallback."""
    size, overlap = _chunk_settings(size, overlap)
    normalized = " ".join((text or "").split())
    if not normalized:
        return []

    sentences = [
        sentence.strip()
        for sentence in re.split(r"(?<=[.!?])\s+", normalized)
        if sentence.strip()
    ]
    segments = []
    for sentence in sentences:
        if len(sentence) <= size:
            segments.append(sentence)
        else:
            segments.extend(_split_long_sentence(sentence, size))

    chunks = []
    current = ""
    for segment in segments:
        candidate = "{}{}{}".format(current, " " if current else "", segment)
        if len(candidate) <= size:
            current = candidate
            continue

        if current:
            chunks.append(current)
            tail = _overlap_tail(current, overlap)
            current = "{}{}{}".format(tail, " " if tail else "", segment)
            if len(current) > size:
                current = segment
        else:
            current = segment

    if current:
        chunks.append(current)
    return chunks


def ingest_pdf(path, filename):
    """Index a PDF and remove stale chunks only after replacement chunks are ready."""
    from pypdf import PdfReader

    ids, docs, metas = [], [], []
    for page_no, page in enumerate(PdfReader(path).pages, start=1):
        for chunk_no, chunk in enumerate(chunk_text(page.extract_text() or "")):
            ids.append("{}-p{}-c{}".format(filename, page_no, chunk_no))
            docs.append(chunk)
            metas.append({
                "source": filename,
                "page": page_no,
                "chunk_index": chunk_no
            })

    if not ids:
        return 0

    collection = get_collection()
    previous = collection.get(
        where={"source": filename},
        include=["metadatas"]
    )
    old_ids = set(previous.get("ids", []))
    collection.upsert(ids=ids, documents=docs, metadatas=metas)
    stale_ids = sorted(old_ids - set(ids))
    if stale_ids:
        collection.delete(ids=stale_ids)
    return len(ids)


def _minimum_relevance():
    try:
        threshold = float(os.getenv("RAG_MIN_RELEVANCE", "0.30"))
    except ValueError:
        raise ValueError("RAG_MIN_RELEVANCE must be between 0 and 1.")
    if not 0 <= threshold <= 1:
        raise ValueError("RAG_MIN_RELEVANCE must be between 0 and 1.")
    return threshold


def _relevance(distance, metric):
    distance = max(0.0, float(distance))
    if metric == "cosine":
        return max(0.0, min(1.0, 1.0 - distance / 2.0))
    # Chroma's default L2 distances are squared Euclidean distances.
    return 1.0 / (1.0 + math.sqrt(distance))


def search(query, k=4):
    """Return relevant chunks with source metadata and normalized relevance."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Search query must be a non-empty string.")
    if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
        raise ValueError("k must be a positive integer.")

    collection = get_collection()
    count = collection.count()
    if count == 0:
        return []

    result = collection.query(
        query_texts=[query],
        n_results=min(k, count)
    )
    ids = (result.get("ids") or [[]])[0]
    documents = (result.get("documents") or [[]])[0]
    metadatas = (result.get("metadatas") or [[]])[0]
    distances = (result.get("distances") or [[]])[0]
    metric = (getattr(collection, "metadata", None) or {}).get("hnsw:space", "l2")
    threshold = _minimum_relevance()

    chunks = []
    for index, chunk_id in enumerate(ids):
        metadata = metadatas[index] or {}
        distance = distances[index] if index < len(distances) else 0.0
        relevance = _relevance(distance, metric)
        if relevance < threshold:
            continue
        chunks.append({
            "id": chunk_id,
            "text": documents[index],
            "source": metadata.get("source", "unknown"),
            "page": metadata.get("page"),
            "relevance": round(relevance, 4)
        })
    return chunks


def search_source(filename):
    """Return indexed chunks for a document, ordered by page and chunk index."""
    collection = get_collection()
    result = collection.get(
        where={"source": filename},
        include=["documents", "metadatas"]
    )

    chunks = []
    for index, text in enumerate(result.get("documents", [])):
        metadata = result["metadatas"][index]
        chunks.append({
            "id": result["ids"][index],
            "text": text,
            "source": metadata.get("source", filename),
            "page": metadata.get("page"),
            "chunk_index": metadata.get("chunk_index", 0)
        })

    return sorted(
        chunks,
        key=lambda chunk: (chunk["page"] or 0, chunk["chunk_index"])
    )
