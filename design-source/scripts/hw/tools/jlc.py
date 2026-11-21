# Query JLCPCB parts search for each keyword; print best matches with stock/price/class.
import json, sys, urllib.request, datetime
URL="https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList"
def q(kw, n=4):
    import subprocess  # curl: python.org build lacks CA certs
    raw=subprocess.run(["curl","-s","-m","30","-A","Mozilla/5.0","-H","Content-Type: application/json","-X","POST",URL,
        "-d",json.dumps({"keyword":kw,"currentPage":1,"pageSize":n})],capture_output=True,text=True).stdout
    d=json.loads(raw)
    return (d.get("data") or {}).get("componentPageInfo",{}).get("list") or []
def price_at(p, qty):
    for b in p:
        if b["startNumber"]<=qty and (b["endNumber"]==-1 or qty<=b["endNumber"]): return b["productPrice"]
    return p[-1]["productPrice"] if p else None
out=[]
ts=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
for kw in sys.argv[1:]:
    try: rows=q(kw)
    except Exception as e: print(kw,"ERR",e); continue
    for r in rows:
        rec=dict(kw=kw, code=r.get("componentCode"), mpn=r.get("componentModelEn"), mfr=r.get("componentBrandEn"),
          pkg=r.get("componentSpecificationEn"), stock=r.get("stockCount"), cls=r.get("componentLibraryType"),
          p10=price_at(r.get("componentPrices") or [],10), p500=price_at(r.get("componentPrices") or [],500),
          ds=r.get("dataManualUrl") or r.get("dataManualOfficialLink"), url=r.get("lcscGoodsUrl"), ts=ts)
        out.append(rec)
        print(f'{kw:28} {rec["code"]:>9} {str(rec["mpn"])[:26]:26} {str(rec["mfr"])[:14]:14} {str(rec["pkg"])[:18]:18} stk={rec["stock"]:>7} {rec["cls"]:7} $10={rec["p10"]} $500={rec["p500"]}')
import os
if os.environ.get("OUT"): json.dump(out, open(os.environ["OUT"],"w"), indent=1)
