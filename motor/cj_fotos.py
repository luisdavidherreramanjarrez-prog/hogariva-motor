import sys, os
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor"), str(R / "contenido")]
import static_ffmpeg; static_ffmpeg.add_paths()
import requests, tiktok, tempfile, subprocess
from faster_whisper import WhisperModel
W = WhisperModel('small', device='cpu', compute_type='int8')
def ex(*a): print("EX", *a, flush=True)
for u in ["@minhantran095/video/7666073781936377102", "@safii.store1/video/7678329183067507975", "@alexhomeliving88/video/7683840184009411853", "@kusinafinds2026/video/7711239624307346740", "@liuniuniu8/video/7718047158401781005"]:
    try:
        mp4 = tiktok.bajar_mp4("https://www.tiktok.com/" + u)
        with tempfile.TemporaryDirectory() as d:
            open(d + "/v.mp4", "wb").write(mp4)
            subprocess.run(["ffmpeg", "-v", "quiet", "-y", "-i", d + "/v.mp4", "-ac", "1", "-ar", "16000", d + "/a.mp3"])
            seg, info = W.transcribe(d + "/a.mp3")
            seg = list(seg)
        ex(u, info.language, round(info.language_probability, 2), round(info.duration), repr(" ".join(x.text for x in seg))[:320], [(round(x.no_speech_prob, 2), round(x.avg_logprob, 2)) for x in seg][:8])
    except Exception as e: ex(u, type(e).__name__, str(e)[:200])
