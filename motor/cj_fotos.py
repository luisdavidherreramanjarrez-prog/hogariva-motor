import os,sys,json
sys.path[:0]=['.','motor']
import radar,requests
tok=radar.cj_token()
c=radar.cj_get(tok,"/product/getCategory").get("data") or []
for a in c:
    if any(k in a.get("categoryFirstName","") for k in("Home","Pet")):
        for b in a.get("categoryFirstList") or []:
            print("EX CAT",a["categoryFirstName"],"|",b.get("categorySecondName"),"|",[(x.get("categoryName"),x.get("categoryId")) for x in b.get("categorySecondList") or []],flush=True)
for par in ({"countryCode":"US","keyWord":"storage organizer","orderBy":1,"sort":"desc"},{"countryCode":"US","keyWord":"storage organizer","orderBy":1,"sort":"desc","verifiedWarehouse":1},{"countryCode":"US","keyWord":"kitchen","orderBy":0}):
    r=radar.cj_get(tok,"/product/listV2",page=1,size=20,**par); d=r.get("data") or {}
    print("EX LIST",par,r.get("message"),{k:v for k,v in d.items() if k!="content"},flush=True)
    ps=[p for x in d.get("content") or [] for p in x.get("productList") or []]
    for p in ps[:12]: print("EX  p",p.get("listedNum"),p.get("sellPrice"),p.get("nameEn","")[:60],p.get("warehouseInventoryNum"),flush=True)
    if ps: print("EX RAW",json.dumps(ps[0])[:900],flush=True)
r=requests.post("https://www.tikwm.com/api/feed/search",data={"keywords":"storage ottoman bench","count":20,"region":"US"},timeout=30); print("EX TIK",r.status_code,r.text[:300],flush=True)
