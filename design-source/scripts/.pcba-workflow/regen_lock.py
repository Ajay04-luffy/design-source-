"""Regenerate sourcing-lock.csv reference/quantity columns from the current part list (python3 -I .pcba-workflow/regen_lock.py).
Rows are matched by LCSC number. Stock, price and approval columns are kept as checked on their date; part types with no
row get a BLOCKED row that says they were never checked. Test points (no LCSC number) are not assembled and stay out."""
import csv, json, os, re, shutil, collections
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
LOCKF = f"{HERE}/sourcing-lock.csv"
parts = json.load(open(f"{ROOT}/hw/mainboard/partlist.json"))
pj = {v["code"]: v for v in json.load(open(f"{ROOT}/hw/gen/parts.json")).values() if v.get("code")}
with open(LOCKF, encoding="utf-8") as f: rd = csv.DictReader(f); FIELDS = rd.fieldnames; old = list(rd)
code = lambda r: r["supplier_part_number"].replace("LCSC", "").strip()
byc = {code(r): r for r in old}
assert len(byc) == len(old), "duplicate LCSC numbers in the old lock"
nat = lambda ref: (re.match(r"[A-Z]+", ref).group(), int(re.sub(r"\D", "", ref) or 0))
groups = collections.defaultdict(list)
for p in parts:
    if p["lcsc"]: groups[p["lcsc"]].append(p)
out = []
for c, ps in sorted(groups.items(), key=lambda kv: nat(min((p["ref"] for p in kv[1]), key=nat))):
    refs = sorted((p["ref"] for p in ps), key=nat); fp = ps[0]["fp"].split(":")[-1]
    r = dict(byc[c]) if c in byc else {k: "" for k in FIELDS}
    if c not in byc:
        d = pj.get(c, {}); mpn = ps[0]["mpn"] or d.get("mpn", "") or ps[0]["value"]
        r.update({"function": ps[0]["value"], "manufacturer": d.get("mfr", ""), "requested_mpn": mpn, "mpn": mpn, "supplier_part_number": f"LCSC {c}",
                  "package": fp, "package_verified": "no", "pinout_verified": "no", "cad_status": "unverified", "model_3d_status": "unverified",
                  "lifecycle": "unknown", "stock_quantity": "0", "moq": "1", "unit_price": "0", "currency": "USD", "assembly_class": "unknown",
                  "setup_fee": "0", "extended_fee": "0", "substitution_approved": "no", "design_critical": "yes", "approval_required": "yes", "status": "BLOCKED",
                  "evidence_url": f"https://www.lcsc.com/product-detail/{c}.html | added 2026-11-21 by lock regeneration: part type in the schematic but never sourcing-checked (stock, price, lifecycle, package, pinout all open)"})
    asm = int(r.get("assembly_quantity") or 5); q = len(refs)
    r.update({"reference": ",".join(refs), "quantity_per_board": str(q), "assembly_quantity": str(asm), "required_quantity": str(q * asm), "footprint": fp})
    r["order_quantity"] = str(max(q * asm, int(r["moq"] or 1)))
    lp = round(int(r["order_quantity"]) * float(r["unit_price"] or 0), 4)
    r["line_parts_cost"] = str(lp); r["line_total_cost"] = str(round(lp + float(r["setup_fee"] or 0) + float(r["extended_fee"] or 0), 4))
    out.append(r)
# self-check: every assembled part is in exactly one row, and every row's LCSC number is its parts' number
refs = [x for r in out for x in r["reference"].split(",")]
assert sorted(refs) == sorted(p["ref"] for p in parts if p["lcsc"]) and len(refs) == len(set(refs))
P = {p["ref"]: p for p in parts}
assert all(P[x]["lcsc"] == code(r) for r in out for x in r["reference"].split(","))
bak = f"{HERE}/sourcing-lock.2026-11-11.csv"
if not os.path.exists(bak): shutil.copy(LOCKF, bak)
with open(LOCKF, "w", newline="", encoding="utf-8") as f: w = csv.DictWriter(f, FIELDS); w.writeheader(); w.writerows(out)
print(f"rows {len(out)} (old {len(old)}), parts {len(refs)}, new BLOCKED rows {sum(1 for r in out if code(r) not in byc)}, backup {os.path.basename(bak)}")
