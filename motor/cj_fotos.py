import sys, os
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor"), str(R / "contenido")]
import static_ffmpeg; static_ffmpeg.add_paths()
import requests, tiktok, tempfile, subprocess
def ex(*a): print("EX", *a, flush=True)
for u in ["@minhantran095/video/7666073781936377102", "@safii.store1/video/7678329183067507975", "@alexhomeliving88/video/7683840184009411853", "@kusinafinds2026/video/7711239624307346740", "@liuniuniu8/video/7718047158401781005"]:
    try:
        mp4 = tiktok.bajar_mp4("https://www.tiktok.com/" + u)
        with tempfile.TemporaryDirectory() as d:
            open(d + "/v.mp4", "wb").write(mp4)
            subprocess.run(["ffmpeg", "-v", "quiet", "-y", "-i", d + "/v.mp4", "-ac", "1", "-ar", "16000", d + "/a.mp3"])
            r = requests.post("https://api.groq.com/openai/v1/audio/transcriptions", headers={"Authorization": "Bearer " + os.environ["GROQ_KEY"]}, files={"file": open(d + "/a.mp3", "rb")}, data={"model": "whisper-large-v3", "response_format": "verbose_json"}, timeout=120).json()
        ex(u, r.get("language"), r.get("duration"), repr(r.get("text"))[:350], [(round(s.get("no_speech_prob", 0), 2), round(s.get("avg_logprob", 0), 2), round(s.get("compression_ratio", 0), 1)) for s in r.get("segments") or []][:8], str(r.get("error"))[:200])
    except Exception as e: ex(u, type(e).__name__, str(e)[:200])
