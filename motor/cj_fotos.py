import sys, json
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import static_ffmpeg; static_ffmpeg.add_paths()
import radar, ia, time
from trabajador import videos_cj as vc, video_igual, simulacro
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token()
P = [("2005852431571918849","oil filter pot"),("2031973399577128962","stackable shoe storage box"),("2095868215371591682","quilted sofa cover"),("2058805316010303490","cat scratcher house"),("2058795311789957121","pet feeder and water dispenser"),("2014634705423470594","stainless steel cutting board"),("2081645588297699329","floor scrub brush"),("2081753283258937346","duvet cover set"),("2082120603670532097","duvet cover set"),("2082122387835179010","duvet cover set"),("2082124342781038594","duvet cover set"),("2081756272241602561","duvet cover set"),("2095868596264026114","duvet cover set"),("2082263692248371202","clear table protector")]
si = 0
for pid, en in P:
    vs = [v for v in vc.videos_de(tok, pid) or [] if vc.sirve(v)]
    d = (radar.cj_get(tok, "/product/query", pid=pid) or {}).get("data") or {}
    var = (d.get("variants") or [{}])
    fotos = {}
    vids = [{"url": vc.url_de(pid, str(v.get("videoId"))), "origen": "cj", "play_count": 0, "duracion": float(v["duration"])} for v in vs[:3]]
    ref = ia.bajar_imagen(d.get("bigImage"))
    vc.medir({"nombre": en, "en": en}, vids, ref)
    for v in vids:
        j = ("", "")
        if v["ganador"]:
            for x in var[:3]:
                b = ia.bajar_imagen(x.get("variantImage"))
                j = video_igual.juzgar(simulacro._mp4(v["url"]), [b], en, x.get("variantNameEn") or "") if b else j
                if j[0] == "si": break
        si += j[0] == "si"
        ex(pid, en, v["url"][-20:], round(v["duracion"]), v["idioma"], v["medidas"].get("calidad_visual"), "GANA" if v["ganador"] else v["motivo"], j, (v.get("voz") or "")[:160])
    simulacro.MP4S.clear()
ex("TOTAL videos exactos y buenos", si)
