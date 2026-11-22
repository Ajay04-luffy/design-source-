"""Scenario spec: what to simulate, how, and what passes. The user's Claude writes it from plain English; the app never
interprets free text. A spec is shown, then confirmed (UI button, or the MCP call passing the hash it showed), then run.
Any edit makes it a new draft."""
import hashlib
import json
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Probe(BaseModel):
    """A waveform: the voltage of a net, the current delivered by a net's binding source, or an expression of those
    written with net names, e.g. "(v(VIN_S) - v(+24V)) * i(VIN_P)" (FET power)."""
    v: str | None = None
    i: str | None = None
    expr: str | None = None
    name: str | None = None

    @model_validator(mode="after")
    def one(self):
        if sum(bool(x) for x in (self.v, self.i, self.expr)) != 1:
            raise ValueError("a probe is exactly one of v (net voltage), i (current of the net's binding source) or expr")
        if self.expr and not self.name:
            raise ValueError("an expr probe needs a name")
        return self

    def label(self):
        return f"v({self.v})" if self.v else f"i({self.i})" if self.i else self.name


class Measurement(BaseModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    fn: Literal["final", "average", "maximum", "minimum", "crossing", "rise_time", "settling", "corner", "phase_margin",
                "integral", "duration_above"]
    probe: Probe
    args: dict = Field(default_factory=dict)  # e.g. {"t0": 1e-3, "t1": 2e-3}, {"level": 3.0}, {"low": 0, "high": 12}


class Source(BaseModel):
    """Where a limit comes from. Only a datasheet cite can make a PASS on its own; a design target needs the
    reviewer's approval (targets.yaml); an uncited limit is always NEEDS-REVIEW."""
    kind: Literal["cite", "target", "uncited"]
    cite: dict | None = None      # {file, page, match, excerpt}
    target: str | None = None     # id in app/rules/data/targets.yaml
    why: str | None = None        # for uncited: what is missing

    @model_validator(mode="after")
    def complete(self):
        if self.kind == "cite" and not (self.cite and self.cite.get("file") and self.cite.get("excerpt")):
            raise ValueError("a cited limit needs cite.file and cite.excerpt")
        if self.kind == "target" and not self.target:
            raise ValueError("a target limit needs the target id")
        return self


class Criterion(BaseModel):
    measurement: str
    min: float | None = None
    max: float | None = None
    source: Source

    @model_validator(mode="after")
    def bounded(self):
        if self.min is None and self.max is None:
            raise ValueError(f"criterion on {self.measurement}: give min, max or both")
        return self


class Variation(BaseModel):
    """Sweep a binding over values, and/or Monte Carlo over passive tolerances (seeded, reproducible)."""
    sweep_net: str | None = None
    sweep_values: list[str] = Field(default_factory=list)   # binding strings, e.g. ["V 18.7", "V 24", "V 30.2"]
    monte_carlo: int = Field(default=0, ge=0, le=200)
    seed: int = 1


class Scenario(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    refs: list[str] = Field(default_factory=list)          # parts to extract from the design...
    template: str | None = None                             # ...or a named bench (app/sim/benches/*.yaml)
    bindings: dict[str, str] = Field(default_factory=dict)  # boundary net -> "V 24" | "R 6" | "I 2" | "C 10u" | "open"
    analysis: str = Field(pattern=r"^(op|tran|ac|dc)\b")    # ngspice analysis line, e.g. "tran 1u 2m"
    probes: list[Probe] = Field(default_factory=list, max_length=8)
    measurements: list[Measurement] = Field(default_factory=list)
    criteria: list[Criterion] = Field(default_factory=list)
    variation: Variation = Field(default_factory=Variation)
    check_ids: list[str] = Field(default_factory=list)
    models: dict[str, str] = Field(default_factory=dict)    # ref -> model id, to force one (cross-checks); else the deciding model
    notes: str | None = None

    @model_validator(mode="after")
    def coherent(self):
        if not (self.refs or self.template):
            raise ValueError("give refs (parts from the design) or a bench template")
        names = {m.name for m in self.measurements}
        unknown = [c.measurement for c in self.criteria if c.measurement not in names]
        if unknown:
            raise ValueError(f"criteria name unknown measurements: {unknown}")
        return self

    def digest(self):
        """Hash of the spec as run: what the user was shown is exactly what runs."""
        return hashlib.sha256(json.dumps(self.model_dump(), sort_keys=True).encode()).hexdigest()[:16]
