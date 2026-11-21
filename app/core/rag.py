"""Hybrid retrieval: BM25 + embeddings (pgvector), reciprocal-rank fusion, refdes/MPN boost."""
import functools
import os
import re

from rank_bm25 import BM25Okapi
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import array

from app.core.models import Chunk, Document

TOKEN = re.compile(r"[a-z0-9]+(?:[.\-+][a-z0-9]+)*")
REFDES = re.compile(r"\b([A-Z]{1,3}\d{1,3})\b")
RRF_K, POOL, BOOST = 60, 60, 0.05


def tokens(text):
    return TOKEN.findall(text.lower())


@functools.lru_cache(maxsize=1)
def embedder():
    from fastembed import TextEmbedding
    return TextEmbedding(os.environ.get("EMBED_MODEL", "BAAI/bge-small-en-v1.5"))


class _Bm25:
    key, ids, bm25 = None, [], None


_bm = _Bm25()


def _bm25(s):
    key = s.scalar(select(func.count(Chunk.id))), s.scalar(select(func.max(Chunk.id)))
    if key != _bm.key:  # rebuilt when the chunk table changes (re-ingest)
        rows = s.execute(select(Chunk.id, Chunk.text)).all()
        _bm.ids = [r[0] for r in rows]
        _bm.bm25 = BM25Okapi([tokens(r[1]) for r in rows]) if rows else None
        _bm.key = key
    return _bm


def search(s, query, refdes=None, k=8, known_refs=frozenset()):
    """Returns [(chunk, document, score)], best first. known_refs: refdes present in the design (for query parsing)."""
    want_refs = {r for r in REFDES.findall(query) if r in known_refs} | ({refdes} if refdes else set())
    qtok = tokens(query)
    bm = _bm25(s)
    if bm.bm25 is None:
        return []
    scores = bm.bm25.get_scores(qtok)
    bm_rank = [bm.ids[i] for i in sorted(range(len(scores)), key=lambda i: -scores[i])[:POOL] if scores[i] > 0]
    qv = next(iter(embedder().query_embed([query]))).tolist()
    vec_rank = list(s.scalars(select(Chunk.id).order_by(Chunk.embedding.cosine_distance(qv)).limit(POOL)))
    if want_refs:  # make sure the named parts' own documents are in the pool
        vec_rank += list(s.scalars(select(Chunk.id).where(Chunk.refs.has_any(array(sorted(want_refs))))
                                   .order_by(Chunk.embedding.cosine_distance(qv)).limit(POOL)))
    fused = {}
    for rank_list in (bm_rank, vec_rank):
        for r, cid in enumerate(dict.fromkeys(rank_list)):
            fused[cid] = fused.get(cid, 0) + 1 / (RRF_K + r + 1)
    rows = {c.id: (c, d) for c, d in s.execute(select(Chunk, Document).join(Document).where(Chunk.id.in_(list(fused))))}
    for cid, (c, d) in rows.items():
        if want_refs & set(c.refs):
            fused[cid] += BOOST
        if any(m and m.lower() in qtok for m in c.mpns):
            fused[cid] += BOOST / 2
    best = sorted(rows, key=lambda cid: -fused[cid])[:k]
    return [(rows[cid][0], rows[cid][1], round(fused[cid], 4)) for cid in best]
