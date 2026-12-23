"""temporal: examen, elegir la variante mirando el video"""
import static_ffmpeg; static_ffmpeg.add_paths()
import os,sys,json,time,requests
sys.path[:0]=['.','motor']
import ia,ojos,radar; ia._SIN_SALDO.append('x'); ia.AGUANTE[0]=70
from trabajador import busqueda_exacta as be, video_igual as vi
D=json.load(open('motor/ex8.json'))
def baj(v):
    if v.isdigit():
        for _ in range(5):
            d=requests.get("https://www.tikwm.com/api/",params={"url":"https://www.tiktok.com/@x/video/"+v},timeout=30).json()
            if d.get("data"): break
            time.sleep(2)
        u=d["data"]["play"]
    else: u="https://panel.hogariva.shop/medios/"+v+"/reel.mp4"
    return requests.get(u,timeout=90).content
G={}
def mp4(n):
    if n not in G: G[n]=baj(D["L"][n])
    return G[n]
def cuadro(n,i): fs=ojos.frames(mp4(n)); return fs[min(i,len(fs)-1)]
t={k:requests.get(u+"&width=700",timeout=30).content for k,u in D["T"].items()}
C=[("08 ottoman cafe",'08',[("Gray fabric",t["ottoman_gris"]),("Brown leather",cuadro('p4',18)),("Drawer unit",t["mueble_gris"])],1),
   ("08 sin la cafe",'08',[("Gray fabric",t["ottoman_gris"]),("Drawer unit",t["mueble_gris"])],None),
   ("07 mueble blanco",'07',[("Gray wood top",t["mueble_gris"]),("White",cuadro('p5',4))],1),
   ("07 sin el blanco",'07',[("Gray wood top",t["mueble_gris"]),("Gray wood top 2",t["mueble_gris"])],None),
   ("p8 estante 5",'p8',[("8 cube",t["estante_8"]),("5 shelf",cuadro('04',0))],1),
   ("p8 solo el de 8",'p8',[("8 cube",t["estante_8"])],None),
   ("12 bolsa amarilla",'12',[("Gray",t["bolsa_gris"]),("Yellow",cuadro('01',2))],1),
   ("12 sin la amarilla",'12',[("Gray",t["bolsa_gris"])],None),
   ("06 caja plastica",'06',[("200 gal metal",t["caja_metal"]),("Plastic 30 gal",cuadro('p6',9))],1),
   ("p2 carrito 5 liso",'p2',[("4 tier flowers",t["carrito_4"])],None)]
ok=0
for nom,n,vs,esp in C:
    a=time.time()
    try: r=be.variante_del_video(mp4(n),[{"variantKey":k} for k,_ in vs],[b for _,b in vs])
    except Exception as e: r=(None,'ERR '+str(e)[:80])
    ok+=r[0]==esp; print("EX",nom,"espero",esp,"->",r,"BIEN" if r[0]==esp else "MAL",round(time.time()-a),"s",flush=True)
print("EX TOTAL",ok,"de",len(C),ia.REGISTRO.get("ver"),"agotados",ia._agotados,flush=True)
for m in ("gemini-flash-latest","gemini-3.1-flash-lite","gemma-4-31b-it","gemini-flash-lite-latest","gemma-4-26b-a4b-it","gemini-2.5-flash-lite"):
    b=0;tt=time.time();det=[]
    for nom,n,vs,esp in C:
        r=be.variante_del_video(mp4(n),[{"variantKey":k} for k,_ in vs],[x for _,x in vs],lambda p,bl:ia.ver_json(p,bl,gemini=[m]))
        b+=r[0]==esp; det.append('.' if r[0]==esp else 'x' if r[0] is not None else '-')
    print("EX MODELO",m,b,"de",len(C),''.join(det),round(time.time()-tt),"s",flush=True)
