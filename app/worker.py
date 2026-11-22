"""Job worker: Postgres queue (SELECT ... FOR UPDATE SKIP LOCKED), WORKER_CONCURRENCY threads."""
import os
import threading
import time
import traceback

from sqlalchemy import func, select

from app.core.db import init_db, session
from app.core.models import Job


def enqueue_once(s, kind, **payload):
    """Queue a job unless the same kind is already queued or running. Returns the job id, or None."""
    busy = s.scalar(select(func.count()).select_from(Job).where(Job.kind == kind, Job.status.in_(["queued", "running"])))
    if busy:
        return None
    j = Job(kind=kind, payload=payload)
    s.add(j)
    s.flush()
    return j.id


def enqueue(s, kind, **payload):
    """Queue a job unconditionally (simulations: several scenarios may wait at once)."""
    j = Job(kind=kind, payload=payload)
    s.add(j)
    s.flush()
    return j.id


def claim():
    with session() as s:
        j = s.scalar(select(Job).where(Job.status == "queued").order_by(Job.id).with_for_update(skip_locked=True).limit(1))
        if j:
            j.status = "running"
            return j.id, j.kind, dict(j.payload)


def execute(kind, payload):
    if kind in ("erc", "drc"):
        from app import kicad_runs
        rid = kicad_runs.run(kind, user=payload.get("user", "system"))
        if kind == "erc":  # erc_attention reads the latest ERC run; the automatic verify is system work, whoever asked for ERC
            with session() as s:
                enqueue_once(s, "verify", user="system")
        return rid
    if kind == "sim":
        from app.sim.execute import execute as run_sim
        return run_sim(payload["scenario"], user=payload.get("user", "system"))
    if kind == "verify":
        from app import verify
        return verify.run(user=payload.get("user", "system"))
    if kind == "ingest":
        from app.ingest.run import ingest
        ingest(with_docs=payload.get("docs", False))
        with session() as s:
            enqueue_once(s, "erc")
            enqueue_once(s, "drc")
        return
    raise ValueError(f"unknown job kind {kind}")


def finish(job_id, status, error=None):
    with session() as s:
        j = s.get(Job, job_id)
        j.status, j.error = status, error


def loop(stop):
    while not stop.is_set():
        got = claim()
        if not got:
            time.sleep(1)
            continue
        job_id, kind, payload = got
        try:
            execute(kind, payload)
            finish(job_id, "done")
        except Exception:
            finish(job_id, "error", traceback.format_exc()[-4000:])


if __name__ == "__main__":
    init_db()
    stop = threading.Event()
    threads = [threading.Thread(target=loop, args=(stop,), daemon=True)
               for _ in range(int(os.environ.get("WORKER_CONCURRENCY", "2")))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
