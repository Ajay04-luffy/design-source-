from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.db import init_db


@asynccontextmanager
async def lifespan(_app):
    init_db()
    yield


app = FastAPI(title="PCB review", lifespan=lifespan)


@app.get("/health")
@app.get("/api/health")
def health():
    return {"ok": True}
