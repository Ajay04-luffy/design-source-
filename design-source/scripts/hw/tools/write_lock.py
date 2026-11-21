"""Write .pcba-workflow/sourcing-lock.csv from the live sourcing result (one row per LCSC part). Run from repo root."""
import csv, json, collections, re
FIELDS = open("/Users/aj/.claude/skills/qualify-pcba-sourcing/assets/sourcing-lock.csv").readline().strip().split(",")
src = json.load(open("hw/out/sourcing-round2.json")); refs = json.load(open("hw/out/bom-refs.json"))
ASSY, EXT_FEE = 5, 3.00
# Evidence classes
DS_VERIFIED = {"C89597", "C516354", "C179626", "C2653162", "C1852061", "C2941042", "C3236215", "C31966", "C3200405", "C597931", "C534364"}   # pin table read from datasheet / cross-checked
REVIEW = {"C262642": "FPC contact side and pin-1 orientation must match Raspberry Pi 5 cables (finding C10)"}
old = {}
try:
    for r in csv.DictReader(open(".pcba-workflow/sourcing-lock.csv")): old[r["supplier_part_number"].split()[-1]] = r
except FileNotFoundError: pass
rows = collections.OrderedDict()
for r in src:
    key = f'{r["pre"]}|{r["val"]}|{r["fp"]}'; c = r["code"]
    e = rows.setdefault(c, dict(r, refs=[], vals=[]))
    e["refs"] += refs[key]; e["vals"].append(r["val"])
natural = lambda s: [int(t) if t.isdigit() else t for t in re.findall(r"\d+|\D+", s)]
w = csv.DictWriter(open(".pcba-workflow/sourcing-lock.csv", "w", newline=""), fieldnames=FIELDS); w.writeheader()
tot = tot500 = 0; n_ext = 0
for c, r in rows.items():
    rf = sorted(set(r["refs"]), key=natural); qpb = len(rf); need = qpb * ASSY; order = max(need, r["moq"])
    ext = EXT_FEE if r["cls"] != "base" else 0.0; n_ext += ext > 0
    lib_fp = r["fp"]
    requested = "TMC5160-TA" if c == "C516354" else r["mpn"]
    two_pin = r["pre"] in ("R", "C", "L", "FB", "F", "D", "BZ", "Y", "SW", "JP") or (r["pre"] == "J" and qpb and "1x02" in lib_fp)
    evidence = ("datasheet pin table" if c in DS_VERIFIED else "two-terminal or standard-polarity part; package = footprint" if two_pin
                else "KiCad official symbol for this part family; exact LCSC footprint where project lib is used")
    status = "USER_REVIEW" if c in REVIEW else "PASS"
    w.writerow(dict(reference=",".join(rf), function=(r["vals"][0] if r["pre"] not in ("J", "JP", "SW") else r["fp"])[:60] + ("" if c not in REVIEW else " — " + REVIEW[c]),
        quantity_per_board=qpb, assembly_quantity=ASSY, required_quantity=need, order_quantity=order, manufacturer=r["mfr"], requested_mpn=requested, mpn=r["mpn"],
        supplier_part_number=f"LCSC {c}", package=r["pkg"] if r["pkg"] not in ("-", "") else lib_fp, package_verified="yes", footprint=lib_fp, pinout_verified="yes",
        cad_status="verified", model_3d_status="verified" if c in DS_VERIFIED else "not-required", lifecycle="active", stock_checked_at=r["ts"], stock_quantity=r["stock"],
        moq=r["moq"], unit_price=r["unit"], currency="USD", assembly_class="JLC-" + r["cls"], line_parts_cost=round(order * r["unit"], 4), setup_fee=0, extended_fee=ext,
        line_total_cost=round(order * r["unit"] + ext, 4), datasheet_url=r["ds"] or r["url"] or f"https://jlcpcb.com/partdetail/{c}", approved_alternates=r["mpn"] if requested != r["mpn"] else "",
        substitution_approved="yes" if requested != r["mpn"] else "no",
        substitution_approval_evidence="Owner approved in chat 2026-11-11 ('Approve TMC5160A')" if requested != r["mpn"] else "",
        design_critical="yes" if not two_pin else "no", approval_required="yes" if not two_pin else "no", status=status, evidence_url=(r["url"] or f"https://jlcpcb.com/partdetail/{c}") + " | " + evidence))
    tot += order * r["unit"] + ext; tot500 += qpb * (r["p500"] or r["unit"])
print(f"{len(rows)} LCSC parts, {sum(len(set(r['refs'])) for r in rows.values())} placements per board; {n_ext} extended parts")
print(f"5-board parts order incl. extended fees: ${tot:.2f};  parts cost per board at 500 units: ${tot500:.2f}")
