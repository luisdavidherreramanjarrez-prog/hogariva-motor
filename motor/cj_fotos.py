"""temporal: costos y envio de hoy"""
import os,sys,re
sys.path.insert(0,'motor')
import radar
tok=radar.cj_token()
for x in os.environ["PIDS"].split(","):
    pid,vid,o,var=x.split(":")
    d=(radar.cj_get(tok,"/product/query",pid=pid).get("data") or {})
    vs=d.get("variants") or []
    k=lambda s:re.sub(r"[^a-z0-9]","",str(s or "").lower())
    v=next((v for v in vs if vid and str(v.get("vid"))==vid),None) or next((v for v in vs if var and k(var) and (k(var)==k(v.get("variantKey")) or k(var) in k(v.get("variantNameEn")))),None)
    how="ok" if v else "max"
    v=v or max(vs,key=lambda z:float(z.get("variantSellPrice") or 0))
    print("VAR",pid,o,how,var,"|",v.get("variantKey"),v.get("variantSellPrice"),"n",len(vs),sorted({z.get("variantSellPrice") for z in vs})[:8],flush=True)
    for q in (1,2):
        r=radar.cj_post(tok,"/logistic/freightCalculate",{"startCountryCode":o,"endCountryCode":"US","products":[{"quantity":q,"vid":v["vid"]}]})
        for m in sorted((r.get("data") or []),key=lambda m:float(m.get("totalPostageFee") or m.get("logisticPrice") or 9e9))[:7]:
            print("FL",q,m.get("logisticName"),m.get("logisticAging"),"envio",m.get("logisticPrice"),"imp",m.get("taxesFee"),"adu",m.get("clearanceOperationFee"),"tot",m.get("totalPostageFee"),flush=True)
        if not r.get("data"): print("FL",q,"nada",r.get("message"),flush=True)
