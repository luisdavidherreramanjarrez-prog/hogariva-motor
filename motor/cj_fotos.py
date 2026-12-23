"""temporal: examen 2 (los que SI son el mismo + proveedor contra tienda)"""
import os,sys,json,time,requests
sys.path[:0]=['.','motor']
import ia,radar,ojos; ia._SIN_SALDO.append('x')
from trabajador import video_igual as vi
P=json.load(open('motor/examen.json'))
def baj(v):
    if v.isdigit():
        for _ in range(5):
            d=requests.get("https://www.tikwm.com/api/",params={"url":"https://www.tiktok.com/@x/video/"+v},timeout=30).json()
            if d.get("data"): break
            time.sleep(2)
        u=d["data"]["play"]
    else: u="https://panel.hogariva.shop/medios/"+v+"/reel.mp4"
    return requests.get(u,timeout=90).content
b=lambda u:requests.get(u,timeout=30,headers={"User-Agent":"Mozilla/5.0"}).content
tok=radar.cj_token()
c={}
def bf(u):
    if u not in c: c[u]=b(u)
    return c[u]
from trabajador import usa
for h,x in json.load(open('motor/prods.json')).items():
    d=radar.cj_get(tok,"/product/query",pid=x['mf']['cj_pid']).get("data") or {}
    v=next((v for v in d.get("variants") or [] if str(v.get("vid"))==x['vid']),None)
    print("EX foto",h[:30],vi.es_la_misma_foto({'fotos':x['f']},d,v),len(d.get("productImageSet") or []),type(d.get("productImageSet")).__name__,flush=True)
