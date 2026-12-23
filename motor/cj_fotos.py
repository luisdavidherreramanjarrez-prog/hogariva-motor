"""temporal: cuadros de los videos de la fila"""
import os,subprocess,requests,time,base64,json
for x in os.environ["PIDS"].split(","):
    n,k=x.split(":",1)
    try:
        if k.isdigit():
            for _ in range(4):
                d=requests.get("https://www.tikwm.com/api/",params={"url":"https://www.tiktok.com/@x/video/"+k},timeout=30).json()
                if d.get("data"): break
                time.sleep(2)
            u=d["data"].get("play"); t=d["data"].get("title","")[:150]
        else: u="https://panel.hogariva.shop/medios/"+k+"/reel.mp4"; t=k
        open("v.mp4","wb").write(requests.get(u,timeout=90).content)
        dur=float(subprocess.run("ffprobe -v error -show_entries format=duration -of csv=p=0 v.mp4",shell=True,capture_output=True,text=True).stdout or 10)
        subprocess.run(f"ffmpeg -v error -y -i v.mp4 -vf \"fps=8/{dur},scale=150:267:force_original_aspect_ratio=decrease,pad=150:267,tile=8x1\" -frames:v 1 -q:v 6 s.jpg",shell=True)
        print("META",n,round(dur),t.replace("\n"," "),flush=True)
        print("IMG",n,base64.b64encode(open("s.jpg","rb").read()).decode(),flush=True)
    except Exception as e: print("META",n,"ERR",str(e)[:100],flush=True)
    time.sleep(1.2)
