"""Sourcing round 2: pick a JLCPCB/LCSC part for every unique BOM line from live stock.
usage: source_bom.py <bom-unique.json> <out.json>   (run from hw/tools)"""
import json, re, sys, datetime, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jq import q, price
BOARDS = 5
MPN = {  # (prefix, value) -> search keyword (exact MPN or family)
 "PDS760-13 60V 7A": "PDS760-13", "SS14": "SS14", "SS210 100V 2A": "SS210", "SS36 60V 3A": "SS36", "SMBJ33CA": "SMBJ33CA", "SMCJ33CA": "SMCJ33CA",
 "12V BZT52C12": "BZT52C12", "BAT54S": "BAT54S,215", "NUP2105L": "NUP2105LT1G", "2N7002": "2N7002", "AO3400A": "AO3400A", "MMBTA06": "MMBTA06",
 "FSUSB42MUX": "FSUSB42MUX", "24C32 SOIC-8": "AT24C32", "LM393": "LM393DR", "UCC27524D": "UCC27524DR", "TL431 2.495V": "TL431AIDBZR",
 "74AHCT1G125": "SN74AHCT1G125DBVR", "74LVC1G04": "SN74LVC1G04DBVR", "74LVC1G08": "SN74LVC1G08DBVR", "USBLC6-2SC6": "USBLC6-2SC6", "74LVC32APW": "74LVC32APW",
 "47u 1.5A": "SRN8040TA-470M", "15u 7A": "SRP1038C-150M", "6.8u 10A": "SRP1038C-6R8M", "4.7u 4A": "SRP5030T-4R7M", "600R@100MHz": "BLM18AG601SN1D",
 "24MHz 12pF 3225": "24MHz 3225 12pF", "25MHz 10pF 3225": "25MHz 3225 10pF", "BSC070N10NS5": "BSC070N10NS5",
 "PTC 200mA 16V": "SMD1206P020TF", "PTC 500mA": "SMD1206P050TF", "PTC 1.1A 16V": "SMD1812P110TF", "PTC 1.5A 16V": "SMD1812P150TF", "PTC 100mA 60V": "SMD1812P010TF",
 "PTC 200mA 60V": "SMD1812P020TF", "PTC 750mA 16V": "SMD1812P075TF", "PTC 3A hold 30V": "SMD2920P300TF", "5A fast": "0451005.MRL", "8A fast 2410": "0451008.MRL",
 "15A mini blade": "3568", "5V passive": "passive buzzer 12*9.5",
}
CONN = {"HDMI_A_Amphenol": "10029449-111RLF", "Hirose_FH12-22S": "FH12-22S-0.5SH", "JST_PH_B2B": "B2B-PH-K-S", "JST_SH_SM04B": "SM04B-SRSS-TB", "JST_XH_B2B": "B2B-XH-A",
 "JST_XH_B3B": "B3B-XH-A", "JST_XH_B5B": "B5B-XH-A", "Molex_Micro-Fit_3.0_43045-0412": "43045-0412", "PinHeader_2x04_P2.54mm": "2.54mm 2x4P pin header",
 "PinHeader_2x05_P1.27mm_Vertical_SMD": "1.27mm 2x5P SMD pin header", "PinHeader_2x07_P2.54mm": "2.54mm 2x7P pin header", "MKDS-3-2-5.08": "MKDS 3/ 2-5,08",
 "PT-1,5-2-3.5": "PT 1,5/ 2-3,5-H", "USB_A_Molex_67643": "67643", "USB_C_Receptacle_HRO": "TYPE-C-31-M-12", "microSD_HC_Hirose_DM3AT": "DM3AT-SF-PEJM5",
 "PinHeader_1x02_P2.54mm": "2.54mm 1x2P pin header", "PinHeader_1x03_P2.54mm": "2.54mm 1x3P pin header", "SW_Push_1P1T_XKB_TS-1187A": "TS-1187A-B-A-B"}

OVERRIDE = {"12p": "C38523", "15p": "C1644", "68p": "C62782", "180p": "C107041", "TL431 2.495V": "C23892", "BAT54S": "C47546", "74LVC1G08": "C7666",
 "SEA-12095 5V passive": "C7428406", "100u 63V polymer": "C54321630", "SS36 60V 3A": "C16015", "15A ATO blade + holder": "C207061", "blue": "C2288",
 "5A fast 0451005.MRL": "C48467", "8A fast 0451008.MRL": "C142876", "15u 6.5A FXL1040": "C475916", "6.8u 8.5A FXL1040": "C167231", "4.7u 4.5A FXL0530": "C177246",
 "100n": "C14663", "100n 25V": "C14663", "100n 50V": "C14663"}
OVERRIDE_FP = {"KF128": "C474952", "KF350": "C474892", "AFC07": "C262642"}

def ohm(v):
    m = re.match(r"([\d.]+)(mR|R|k|M)", v); n, u = m.group(1), m.group(2)
    n = n.rstrip("0").rstrip(".") if "." in n else n
    return n + {"mR": "mΩ", "R": "Ω", "k": "kΩ", "M": "MΩ"}[u]
def spec(pre, val, fp):
    """-> (keyword, [regexes that must match describe+model], package regex or None)"""
    pk = re.search(r"_(0603|0805|1206|1210|2512)_", fp)
    if pre == "R":
        tol = "0.1%" if "0.1%" in val else "1%"; o = ohm(val); must = [re.escape(" " + o + " "), re.escape("±" + tol)]
        if "2W" in val: must.append(r"\b2W\b")
        return f"{pk.group(1)} {o} ±{tol}", must, pk.group(1)
    if pre == "C" and pk:
        m = re.match(r"([\d.]+)([pnu])(?: (\d+)V)?", val); n, u, v = m.groups(); cap = f"{n}{u}F"
        capv = float(n) * {"p": 1e-12, "n": 1e-9, "u": 1e-6}[u]
        v = v or ("50" if capv <= 1e-7 else "25" if capv <= 1e-6 else "16")
        diel = "C0G" if u == "p" else "X7R" if (capv <= 4.7e-6 or pk.group(1) in ("1206", "1210")) else "X5R"
        return f"{cap} {v}V {pk.group(1)} {diel}", [r"(^| )" + re.escape(cap) + " ", r"(^| )" + v + "V ", diel if diel != "C0G" else r"C0G|NP0"], pk.group(1)
    if pre == "C":
        m = re.match(r"([\d.]+)u (\d+)V", val); return f"{m.group(1)}uF {m.group(2)}V electrolytic", [re.escape(m.group(1) + "uF"), m.group(2) + "V", "Electrolytic"], None
    if pre == "D" and "LED" in fp:
        col = val.split()[0]; return f"0603 {col} LED", [col.capitalize() + "|" + col, "LED|Light"], "0603"
    if pre in ("J", "JP", "SW"):
        for k, kw in CONN.items():
            if k in fp: return kw, [], None
    if val in MPN: return MPN[val], [], None
    return None, [], None

lines = json.load(open(sys.argv[1])); out = []
ts = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
for pre, val, fp, lcsc, qty in lines:
    need = qty * BOARDS
    if not lcsc:
        lcsc = OVERRIDE.get(val) or ("C12624" if pre == "D" and val.startswith("green") else "") or next((c for k, c in OVERRIDE_FP.items() if k in fp), "")
    kw, must, pk = (lcsc, [], None) if lcsc else spec(pre, val, fp)
    pick = None; cands = []
    if kw:
        for r in q(kw, 30):
            text = " " + (r.get("describe") or "") + " " + (r.get("componentModelEn") or "") + " "
            if lcsc and r["componentCode"] != lcsc: continue
            if pk and pk not in (r.get("componentSpecificationEn") or ""): continue
            if any(not re.search(m, text) for m in must): continue
            if (r.get("stockCount") or 0) < max(need, int(r.get("minPurchaseNum") or 1)): continue
            cands.append(r)
        exact = lambda r: not (r.get("componentModelEn") or "").upper().startswith(kw.upper())
        cands.sort(key=lambda r: (exact(r) if not must else 0, r["componentLibraryType"] != "base", not r.get("preferredComponentFlag"), -(r.get("stockCount") or 0)))
        pick = cands[0] if cands else None
    rec = dict(pre=pre, val=val, fp=fp, qty=qty, need=need, kw=kw, ts=ts, ncand=len(cands))
    if pick:
        o = max(need, int(pick.get("minPurchaseNum") or 1))
        rec.update(code=pick["componentCode"], mpn=pick["componentModelEn"], mfr=pick["componentBrandEn"], pkg=pick["componentSpecificationEn"], stock=pick["stockCount"],
                   cls=pick["componentLibraryType"], moq=int(pick.get("minPurchaseNum") or 1), unit=price(pick, o), p500=price(pick, qty * 500),
                   ds=pick.get("dataManualUrl") or pick["lcscGoodsUrl"], url=pick["lcscGoodsUrl"], desc=(pick.get("describe") or "")[:110])
    out.append(rec)
    print(f'{qty:4} {pre:3} {val[:26]:26} -> ' + (f'{rec["code"]:>10} {rec["cls"][:4]:4} stk={rec["stock"]:>9} ${rec["unit"]:<7} {rec["mpn"][:24]:24} {rec["pkg"][:16]:16} | {rec["desc"][:60]}' if pick else f'NO MATCH (kw="{kw}")'), flush=True)
json.dump(out, open(sys.argv[2], "w"), indent=1, ensure_ascii=False)
json.dump({f'{r["pre"]}|{r["val"]}|{r["fp"]}': {"code": r["code"], "mpn": r["mpn"], "mfr": r["mfr"]} for r in out if "code" in r},
          open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gen", "parts.json"), "w"), indent=0, ensure_ascii=False)
print("unmatched:", sum(1 for r in out if "code" not in r), "of", len(out))
