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
# positivos: la "tienda" es un cuadro de OTRO video del mismo producto
for n,(de,i,t) in {"12":("01",0,"Shoe washing bag"),"p4":("08",9,"Storage ottoman bench"),"p8":("04",0,"5-Shelf bookcase"),"07":("p5",5,"5-Drawer white dresser"),"06":("p6",9,"Outdoor storage box"),"p3":("09",8,"Faux olive tree in white pot")}.items():
    try:
        fs=ojos.frames(baj(P[de]['v'])); fs=[fs[min(i,len(fs)-1)],fs[len(fs)//2],fs[-1]]
        print("EX pos",n,"contra",de,vi.juzgar(baj(P[n]['v']),fs,t),flush=True)
    except Exception as e: print("EX pos",n,"ERR",str(e)[:150],flush=True)
tok=radar.cj_token()
for h,x in json.load(open('motor/prods.json')).items():
    try:
        u=vi.foto_del_proveedor(x['mf'],radar.cj_get,tok)
        print("EX prov",h[:30],vi.juzgar_proveedor(b(u),[b(f) for f in x['f']],x['t']),u,flush=True)
    except Exception as e: print("EX prov",h[:30],"ERR",str(e)[:150],flush=True)
