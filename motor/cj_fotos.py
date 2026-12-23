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
for h,x in json.load(open('motor/prods.json')).items():
    try:
        el=[]
        x['mf']['medidas']={'mesh':'','2-lay':'','multi':'About 13 in wide, 10.6 in deep and 39 in tall'}.get(h[:5],'')
        us,m=vi.fotos_del_proveedor({'titulo':x['t'],'fotos':x['f'],'variante':x['mf'].get('variante',''),'mf':x['mf']},(radar.cj_get,tok),bf,None,el.append)
        r=vi.juzgar_proveedor([bf(u) for u in us],[bf(f) for f in x['f']],x['t']) if us else (None,m)
        print("EX prov",h[:30],r,"ELEGIDA",[(v['vid'],v['variantKey'],v['variantSku']) for v in el],flush=True)
    except Exception as e: print("EX prov",h[:30],"ERR",str(e)[:150],flush=True)
