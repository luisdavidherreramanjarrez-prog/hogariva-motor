"""temporal: examen del control estricto con videos ya vistos"""
import os,sys,json,time,requests
sys.path[:0]=['.','motor']
import ia; ia._SIN_SALDO.append('x')
from trabajador import video_igual as vi
P=json.load(open('motor/examen.json'))
for n,x in P.items():
    if os.environ["PIDS"]!="todos" and n not in os.environ["PIDS"].split(","): continue
    try:
        if x['v'].isdigit():
            for _ in range(5):
                d=requests.get("https://www.tikwm.com/api/",params={"url":"https://www.tiktok.com/@x/video/"+x['v']},timeout=30).json()
                if d.get("data"): break
                time.sleep(2)
            u=d["data"]["play"]
        else: u="https://panel.hogariva.shop/medios/"+x['v']+"/reel.mp4"
        mp4=requests.get(u,timeout=90).content
        t=time.time(); r=vi.juzgar(mp4,[requests.get(f+"&width=900",timeout=30).content for f in x['f']],x['t'])
        print("EX",n,x['e'],"->",r,round(time.time()-t),"s",flush=True)
    except Exception as e: print("EX",n,"ERR",str(e)[:200],flush=True)
print("EX errores",ia.__dict__.get('ERRORES'),flush=True)
