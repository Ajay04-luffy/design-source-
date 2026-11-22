"""Model library: resolve a part to a vendor or behavioral SPICE model, and say whether that model is validated.
Vendor files live in DATA_DIR/models/<dir>/ (scripts/fetch-models.sh, then app/sim/translate.py for syntax-only
translations); behavioral ones are generated from cited parameters in model_map.yaml. A model's identity is the
sha256 of the text ngspice reads. When several models match a part, the highest-priority *validated* one decides."""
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
        return {k: v for k, v in yaml.safe_load(f).items() if not k.startswith("_")}  # _keys: shared YAML anchors


def validations(spec):
    return spec.get("validations") or [{"id": "main", **spec["validation"]}]


def behavioral_text(mid, spec):
    p = {k: float(v["value"]) for k, v in spec["params"].items()}  # YAML 1.1 reads "22e-6" (no dot) as a string
    if "gfs" in spec["params"]:  # VDMOS fitted from Vth, gfs and Rds(on) at 10 V
        g, r = spec["params"]["gfs"], spec["params"]["rds10"]
        kp = g["value"] ** 2 / (2 * g["id"])  # saturation: gfs = sqrt(2 Kp Id)
        if spec.get("fit") == "triode":  # Rds(on) met by the triode multiplier instead of a series Rd
            p.update(kp=round(kp, 4), mtriode=f"{1 / (kp * r['value'] * (r['vgs'] - p['vth'])):.6g}",
                     cgs=f"{p['ciss'] - p['crss']:.6g}")
        else:
            p.update(kp=round(kp, 4), rd=f"{r['value'] - 1 / (kp * (r['vgs'] - p['vth'])):.6g}")
            if "ciss" in p:
                p["cgs"] = f"{p['ciss'] - p['crss']:.6g}"
    if spec.get("fit") == "schottky":  # N = 1: V = Vt ln(I / IS) + I RS through two cited points
        import math
        vt = 0.02585
        a1, a2 = spec["params"]["vf1"], spec["params"]["vf2"]
        rs = (a2["value"] - a1["value"] - vt * math.log(a2["i"] / a1["i"])) / (a2["i"] - a1["i"])
        p.update(rs=f"{rs:.6g}", is_=f"{a1['i'] * math.exp(-(a1['value'] - a1['i'] * rs) / vt):.6g}")
    if "av" in p and "gm" in p:  # averaged error amplifier: output resistance from the dc gain
        p["rea"] = f"{p['av'] / p['gm']:.6g}"
    return spec["template"].format(name=f"{mid}_vd", **p)


def model_text(mid):
    """(text, None) or (None, reason) for a model id from model_map.yaml."""
    spec = model_map().get(mid)
    if spec is None:
        return None, f"no model entry {mid!r}"
    if spec["kind"] == "behavioral":
        return behavioral_text(mid, spec), None
    path = os.path.join(DATA_DIR, "models", spec["dir"], spec.get("file", "model.lib"))
    if not os.path.exists(path):
        return None, (f"vendor model {mid} not fetched (run scripts/fetch-models.sh on the host)" if spec.get("file") is None
                      else f"vendor model {mid} not translated yet (scripts/fetch-models.sh runs app/sim/translate.py)")
    with open(path, encoding="latin-1") as f:
        text = f.read()
    if "CDNENCSTART" in text:
        return None, f"vendor model {mid} is PSpice-encrypted: ngspice can't run it"
    return text, None


def sha(text):
    return hashlib.sha256(text.encode("latin-1", "replace")).hexdigest()


def candidates(value):
    """Model ids usable for checks whose `match` occurs in the part value, highest priority first."""
    found = [(mid, spec) for mid, spec in model_map().items()
             if spec.get("match") and spec["match"] in (value or "") and not spec.get("not_for_checks")]
    return [mid for mid, _ in sorted(found, key=lambda kv: -kv[1].get("priority", 0))]


def for_part(value, s=None):
    """The deciding model for a part: the highest-priority validated candidate (with a DB session), else the
    highest-priority candidate (whose results will then say 'model not validated'); None if no model matches."""
    cands = candidates(value)
    if s is not None:
        for mid in cands:
            if validation(s, mid):
                return mid
    return cands[0] if cands else None


def validation(s, mid):
    """[passing ToolRun per figure] if every validation figure's latest run passed on exactly this model text, else None."""
    from app.core.models import ToolRun
    text, _ = model_text(mid)
    if text is None:
        return None
    h, runs = sha(text), []
    rows = s.scalars(select(ToolRun).where(ToolRun.kind == "model_validation", ToolRun.status == "done")
                     .order_by(ToolRun.finished_at.desc())).all()
    for v in validations(model_map()[mid]):
        latest = next((r for r in rows if (r.summary or {}).get("model") == mid and (r.summary or {}).get("figure_id", "main") == v["id"]), None)
        if latest is None or latest.summary.get("sha256") != h or not latest.summary.get("ok"):
            return None
        runs.append(latest)
    return runs


def describe(s, mid):
    """{id, kind, label, sha256, validated, validation_runs} for a result's detail["models"]."""
    spec = model_map()[mid]
    text, why = model_text(mid)
    runs = validation(s, mid) if text else None
    return {"id": mid, "kind": spec["kind"], "label": spec.get("label", spec["kind"]), "sha256": sha(text)[:16] if text else None,
            "validated": bool(runs), "validation_runs": [r.id for r in runs or []], **({"unavailable": why} if why else {})}
