"""JLCPCB parts search helper: q(keyword, n) -> list of dict records (live stock/price)."""
import json, subprocess
URL = "https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList"
def q(kw, n=25, **extra):
    raw = subprocess.run(["curl", "-s", "-m", "40", "-A", "Mozilla/5.0", "-H", "Content-Type: application/json", "-X", "POST", URL,
                          "-d", json.dumps({"keyword": kw, "currentPage": 1, "pageSize": n, **extra})], capture_output=True, text=True).stdout
    try: return (json.loads(raw).get("data") or {}).get("componentPageInfo", {}).get("list") or []
    except Exception: return []
def price(r, qty):
    for b in r.get("componentPrices") or []:
        if b["startNumber"] <= qty and (b["endNumber"] == -1 or qty <= b["endNumber"]): return b["productPrice"]
    p = r.get("componentPrices") or []
    return p[-1]["productPrice"] if p else None
