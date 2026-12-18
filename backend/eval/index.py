"""Search indexes over the sample PDFs, one per (embedding model, chunk size, overlap).

They are separate from the app's own index, so results don't depend on what users uploaded,
and chunk-size variants can be compared side by side. Built on first use, then reused.
"""

import logging
import re
from collections.abc import Sequence
from pathlib import Path

from app.config import get_settings
from app.ingest.chunker import chunk_pages, get_tokenizer
from app.ingest.embedder import get_embedder
from app.ingest.indexer import chunk_point_id, upsert_vectors
from app.ingest.parser import parse_pdf
from app.retrieval.bm25 import BM25Index
from app.retrieval.pipeline import SearchSpace
from app.vector_store import get_qdrant
from eval.config import EvalConfig

logger = logging.getLogger(__name__)


def sample_pdfs() -> list[Path]:
    return sorted(get_settings().samples_dir.glob("*.pdf"))


def space_for(config: EvalConfig) -> SearchSpace:
    model = re.sub(r"[^a-z0-9]+", "-", config.embedding_model.lower()).strip("-")
    name = f"eval_{model}_{config.chunk_size}_{config.chunk_overlap}"
    bm25_path = get_settings().storage_dir / "bm25" / f"{name}.pkl"
    return SearchSpace(name, bm25_path, config.embedding_model)


def index_ready(space: SearchSpace) -> bool:
    """The keyword index is written last, so its presence means the build finished."""
    return space.bm25_path.exists() and get_qdrant().collection_exists(space.collection)


def build_index(space: SearchSpace, config: EvalConfig, pdfs: Sequence[Path]) -> None:
    client = get_qdrant()
    space.bm25_path.unlink(missing_ok=True)
    if client.collection_exists(space.collection):
        client.delete_collection(space.collection)
    tokenizer = get_tokenizer(config.embedding_model)
    embedder = get_embedder(config.embedding_model)
    entries: list[tuple[str, str, str]] = []
    for pdf in pdfs:
        pages = parse_pdf(pdf)
        chunks = chunk_pages(pdf.name, pages, tokenizer, config.chunk_size, config.chunk_overlap)
        if not chunks:
            continue
        vectors = embedder.embed_documents([chunk.text for chunk in chunks])
        upsert_vectors(space.collection, chunks, vectors, pdf.name)
        entries += [(chunk_point_id(pdf.name, c.chunk_index), pdf.name, c.text) for c in chunks]
        logger.info("Indexed %s: %d chunks into %s", pdf.name, len(chunks), space.collection)
    BM25Index.build(entries).save(space.bm25_path)


def ensure_index(config: EvalConfig, pdfs: Sequence[Path], rebuild: bool = False) -> SearchSpace:
    space = space_for(config)
    if rebuild or not index_ready(space):
        build_index(space, config, pdfs)
    return space
