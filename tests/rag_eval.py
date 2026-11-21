"""RAG citation eval (retrieval only): python -m tests.rag_eval  (runs against the live database)."""
import os
import sys

import yaml
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.models import Component, DesignVersion
from app.core.rag import search

TOP_K, TARGET = 5, 0.90


def hit(results, accept):
    for c, d, _ in results:
        for a in accept:
            if d.file == a["file"] and ("pages" not in a or c.page in a["pages"]):
                return True
    return False


def main():
    with open(os.path.join(os.path.dirname(__file__), "rag_eval.yaml")) as f:
        items = yaml.safe_load(f)
    s = SessionLocal()
    vid = s.scalar(select(DesignVersion.id).where(DesignVersion.active))
    known = frozenset(s.scalars(select(Component.ref).where(Component.version_id == vid)))
    groups = {"core": [0, 0], "owner": [0, 0]}
    for it in items:
        res = search(s, it["q"], refdes=it.get("refdes"), k=TOP_K, known_refs=known)
        ok = hit(res, it["accept"])
        g = groups["owner" if it.get("owner") else "core"]
        g[0] += ok
        g[1] += 1
        if not ok:
            print(f"MISS {it['q']!r}\n     got: " + "; ".join(f"{d.file} p{c.page}" for c, d, _ in res))
    for name, (h, n) in groups.items():
        if n:
            print(f"{name}: {h}/{n} = {h / n:.0%} top-{TOP_K} citation hit rate")
    h, n = groups["core"]
    return 0 if n and h / n >= TARGET else 1


if __name__ == "__main__":
    sys.exit(main())
