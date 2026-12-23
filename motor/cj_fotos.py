import os,sys,json
sys.path[:0]=['.','motor']
import radar
tok=radar.cj_token()
for h,x in json.load(open('motor/prods.json')).items():
    d=radar.cj_get(tok,"/product/query",pid=x['mf']['cj_pid']).get("data") or {}
    print("EX P",h[:30],d.get("productNameEn","")[:90],flush=True)
    for v in d.get("variants") or []: print("EX V",h[:12],v.get("vid"),v.get("variantSku"),"|",v.get("variantKey"),"|",v.get("variantSellPrice"),"|",v.get("variantLength"),v.get("variantWidth"),v.get("variantHeight"),v.get("variantWeight"),"|",v.get("variantImage"),flush=True)
