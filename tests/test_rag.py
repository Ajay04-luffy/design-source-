import pytest
from sqlalchemy import delete

from app.core import rag
from app.core.models import Chunk, Document


@pytest.fixture
def corpus(db):
    db.execute(delete(Chunk))
    db.execute(delete(Document))
    docs = {
        "a.pdf": (["U7"], "TPS54560", "Buck converter input voltage range 4.5 V to 60 V, 5 A output current."),
        "b.pdf": (["U8"], "OTHER", "Buck converter input voltage range 4.5 V to 60 V, 5 A output current."),
        "c.pdf": ([], None, "Crystal load capacitance 12 pF with 4 pF stray."),
    }
    m = rag.embedder()
    for f, (refs, mpn, text) in docs.items():
        d = Document(file=f, kind="datasheet", refs=refs, mpn=mpn, match="exact", text_status="ok")
        db.add(d)
        db.flush()
        db.add(Chunk(document_id=d.id, page=1, text=text, refs=refs, mpns=[mpn] if mpn else [],
                     embedding=next(iter(m.embed([text]))).tolist()))
    db.flush()
    rag._bm.key = None
    yield
    db.rollback()
    rag._bm.key = None


def test_refdes_boost_breaks_tie(corpus, db):
    for ref, want in (("U7", "a.pdf"), ("U8", "b.pdf")):
        res = rag.search(db, f"input voltage range of {ref}", known_refs=frozenset({"U7", "U8"}))
        assert res[0][1].file == want


def test_explicit_refdes_param(corpus, db):
    assert rag.search(db, "input voltage range", refdes="U8")[0][1].file == "b.pdf"


def test_unrelated_query_finds_crystal(corpus, db):
    assert rag.search(db, "crystal load capacitance")[0][1].file == "c.pdf"


def test_tokens_keep_part_numbers():
    assert "tps54560" in rag.tokens("TPS54560 input") and "1.8" in rag.tokens("1.8 V")


def test_glued_text_detection_and_reextraction():
    import os
    from app.core.db import DESIGN_SOURCE
    from app.ingest import docs
    assert docs.glued("Veryhighvoltagesurgecapabilities and modernelectronicswherespaceislimited ok") == 2
    assert docs.glued("Supply voltage for motor and bridge VVS 10 55 V") == 0
    path = os.path.join(DESIGN_SOURCE, "docs/datasheets/F15_SMD1206P020TF_C20984.pdf")
    stats = {}
    pages = docs.pdf_pages(path, stats)
    assert stats.get("reextracted", 0) >= 1                 # pypdf glues this sheet's words; pdftotext fixes them
    assert all(docs.glued(p) < 3 for p in pages)
    assert "where space is limited" in " ".join(" ".join(p.split()) for p in pages)
