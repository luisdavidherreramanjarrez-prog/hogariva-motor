"""temporal: costos y envio de hoy"""
import json,os,sys
sys.path.insert(0,'motor')
import radar
tok=radar.cj_token()
for x in os.environ["PIDS"].split(","):
    pid,vid,o=x.split(":")
    d=(radar.cj_get(tok,"/product/query",pid=pid).get("data") or {})
    vs=d.get("variants") or []
    v=next((v for v in vs if str(v.get("vid"))==vid),None)
    print("VAR",pid,vid,o,v and {k:v.get(k) for k in ("variantNameEn","variantSellPrice","variantWeight","variantKey")},"n",len(vs),d.get("sellPrice"),flush=True)
    for q in (1,2,3):
        r=radar.cj_post(tok,"/logistic/freightCalculate",{"startCountryCode":o,"endCountryCode":"US","zip":"33101","products":[{"quantity":q,"vid":vid}]})
        ms=sorted((r.get("data") or []),key=lambda m:float(m.get("logisticPrice") or 9e9))[:4]
        print("FL",q,json.dumps(ms)[:1300] if ms else r.get("message"),flush=True)
