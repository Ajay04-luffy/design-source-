# Proposed data schemas (Phase 0)

These are Pydantic models, mirrored 1:1 by SQLAlchemy tables in Postgres with pgvector. Every row that comes from the design carries `version_id`, so findings can be diffed when the design is ingested again. IDs from the source files are kept as they are: refdes, net names and check IDs such as `CM5-08`.

## Design data

```python
class DesignVersion:  id, created_at, git_hash, label, source_md5: dict[path, md5], ingest_findings: list[Finding.id]
class Sheet:          version_id, number, path, file, title, block_key
class Component:      version_id, ref, value, footprint, sheet, lcsc, mpn, manufacturer, lib_symbol,
                      on_pcb: bool, pcb_pos: (x,y,rot,side) | None, datasheet_id: Document.id | None
class Pin:            version_id, ref, pin, name, type (input|output|bidir|power_in|power_out|passive|oc|nc…), net
class Net:            version_id, name, cls (Default|Analog|Power|HighCurrent), is_rail: bool, pin_count
class Block:          version_id, key, title, generic_type (power|mcu|processor|motor|safety|sensor|comms|connector|misc),
                      refs: list[str], rails: list[str], check_ids: list[str]
class Interface:      version_id, block_a, block_b, nets: list[str], kind (spi|i2c|uart|usb|can|gpio|power|analog)
class Rail:           version_id, net, nominal_v, source_ref, parent_rail, max_current_a, loads: list[ref]
```

The graph is held in networkx as `Component —has→ Pin —on→ Net`, `Component —in→ Block`, `Block —iface→ Block` and `Rail —feeds→ Rail`. It is persisted as node and edge tables (`graph_node(id, kind, key, attrs jsonb)` and `graph_edge(src, dst, kind, attrs)`) for each version.

## Checks, rules and results

```python
class Check:          id ("PWR-01"), chapter, type ("Compare with datasheet"|"Re-calculate"|"Reviewer to decide"|"Measure on prototype"),
                      text, block_key, method: "auto"|"calc"|"datasheet"|"HUMAN-REVIEW", rule_ids: list[str]
class ToolRun:        id (run id), kind (erc|drc|spice|calc|parity|ingest), tool_version, args, inputs_md5,
                      started_at, duration_s, exit_code, raw_output_path (data/runs/<id>/)
class RuleResult:     id, version_id, rule_id, check_id | None, status PASS|FAIL|NEEDS-REVIEW|BLOCKED,
                      subject: {refs, nets}, message, evidence: list[Evidence]
class Evidence:       label TOOL-VERIFIED|DATASHEET-CITED|AI-REASONING,
                      run_id | None, citation: Citation | None, excerpt
class Citation:       document_id, file, page, chunk_id, match ("exact"|"series"), quote
```

**Invariants (checked in code and tested):**
- A result with `status == PASS` must have at least one TOOL-VERIFIED or DATASHEET-CITED piece of evidence.
- AI-REASONING evidence can never produce a PASS.
- A citation with `match == "series"` is always shown as a series-level citation.

### Rule YAML (`rules/*.yaml`)

```yaml
id: SCH-DECOUPLING-001
check_ids: [MCU-02]            # manual checks this rule feeds (may be empty)
description: Every power_in pin has a ≤100 nF cap to GND within the same sheet
applies_to: [mcu, drv, usb]    # block keys or generic types
method: graph                  # graph | erc | drc | calc:<name> | spice:<scenario> | datasheet
params: {max_cap_nf: 100, require_per_pin: true}
pass: "all pins have a cap"
severity: high                 # high | medium | low | info
```

## Documents and RAG

```python
class Document:  id, file, sha256, kind (datasheet|manual|sheets_pdf|reference_json|cm5|cubemx),
                 mpn, refs: list[str], lcsc, index_check ("MATCH exact part number"|"MATCH series: …"|"MISSING"),
                 licensed_private: bool   # cm5-datasheet, STM32 XML: never served raw
class Chunk:     id, document_id, page, text, refs, mpns, check_ids, bm25 tokens, embedding vector(384|1024)
```

Datasheets marked MISSING exist as a Document with no file. Any answer about those parts returns "no datasheet loaded".

## Simulation

```python
class ModelEntry:   mpn, file (data/models/…), kind VENDOR|BEHAVIORAL|IDEAL, licence, source_url, sha256, notes
class ScenarioSpec: id, title, refs: list[str], extracted_netlist, models: dict[ref, ModelEntry.id],
                    analyses: [{type: op|tran|ac|dc_sweep|mc, params}], stimuli, sweeps, mc_runs, measures: [{name, expr, limit}],
                    assumptions: list[str], approved_by_user: bool   # shown/edited before run
class SimResult:    scenario_id, run_id, measures: dict, plots: list[path], warnings (behavioral models used)
```

## Review workflow and reports

```python
class Finding:  id, version_id, source (rule|preloaded|ingest|chat), check_id | None, title, severity,
                status OPEN|ACCEPTED|REJECTED|FIXED|SUPERSEDED, result_id | None,
                affected: {refs, nets}, fingerprint   # for carry-over across versions
class Comment:  finding_id, author, text, created_at
class Report:   id, version_id, kind (verification|simulation|summary), scope, git_hash, run_ids, html_path, pdf_path, created_at
class User:     id, email, role (owner|reviewer), password_hash
```

## `data/stackup.yaml` (supplied by you; until it exists, impedance results are BLOCKED)

```yaml
fab: JLCPCB JLC08161H-xxxx      # name of the fab stackup
thickness_mm: 1.6
layers:                         # top to bottom, must match the 8 copper layers in order
  - {name: F.Cu,  type: copper, oz: 1.0}
  - {name: prepreg, type: dielectric, h_mm: 0.09, er: 4.05, tand: 0.02}
  - {name: In1.Cu, type: copper, oz: 0.5}
  # …
soldermask: {h_mm: 0.015, er: 3.8}
targets: {USB: 90, HDMI: 100, CSI: 100, DSI: 100, CAN: 120}   # ohm differential
```
