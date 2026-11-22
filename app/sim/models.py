"""Model library: resolve a part to a vendor or behavioral SPICE model, and say whether that model is validated.
Vendor files live in DATA_DIR/models/<dir>/model.lib (scripts/fetch-models.sh); behavioral ones are generated from
cited parameters in model_map.yaml. A model's identity is the sha256 of the text ngspice reads."""
import functools
import hashlib
import os

import yaml
from sqlalchemy import select

from app.core.db import DATA_DIR

HERE = os.path.dirname(__file__)


@functools.lru_cache(maxsize=1)
def model_map():
    with open(os.path.join(HERE, "model_map.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def behavioral_text(mid, spec):
    p = {k: v["value"] for k, v in spec["params"].items()}
    if mid == "BSC070N10NS5" or spec["template"].count("VDMOS"):
        g = spec["params"]["gfs"]
        kp = g["value"] ** 2 / (2 * g["id"])  # saturation: gfs = sqrt(2 Kp Id)
        rd = spec["params"]["rds10"]["value"] - 1 / (kp * (spec["params"]["rds10"]["vgs"] - p["vth"]))
        p.update(kp=round(kp, 4), rd=f"{rd:.6g}")
    return spec["template"].format(name=f"{mid}_vd", **p)


def model_text(mid):
    """(text, None) or (None, reason) for a model id from model_map.yaml."""
    spec = model_map().get(mid)
    if spec is None:
        return None, f"no model entry {mid!r}"
    if spec["kind"] == "behavioral":
        return behavioral_text(mid, spec), None
    path = os.path.join(DATA_DIR, "models", spec["dir"], "model.lib")
    if not os.path.exists(path):
        return None, f"vendor model {mid} not fetched (run scripts/fetch-models.sh on the host)"
    with open(path, encoding="latin-1") as f:
        text = f.read()
    if "CDNENCSTART" in text:
        return None, f"vendor model {mid} is PSpice-encrypted: ngspice can't run it"
    return text, None


def sha(text):
    return hashlib.sha256(text.encode("latin-1", "replace")).hexdigest()


def for_part(value):
    """Model id whose `match` occurs in the part value, or None."""
    return next((mid for mid, spec in model_map().items() if spec["match"] in (value or "")), None)


def validation(s, mid):
    """The latest passing validation run of exactly this model text, or None (unvalidated / changed since)."""
    from app.core.models import ToolRun
    text, _ = model_text(mid)
    if text is None:
        return None
    h = sha(text)
    for r in s.scalars(select(ToolRun).where(ToolRun.kind == "model_validation", ToolRun.status == "done")
                       .order_by(ToolRun.finished_at.desc())):
        sm = r.summary or {}
        if sm.get("model") == mid:
            return r if sm.get("sha256") == h and sm.get("ok") else None
    return None


def describe(s, mid):
    """{id, kind, sha256, validated, validation_run} for a result's detail["models"]."""
    spec = model_map()[mid]
    text, why = model_text(mid)
    run = validation(s, mid) if text else None
    return {"id": mid, "kind": spec["kind"], "sha256": sha(text)[:16] if text else None,
            "validated": bool(run), "validation_run": run.id if run else None, **({"unavailable": why} if why else {})}
