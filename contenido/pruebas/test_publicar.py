"""Pruebas del publicador con una Meta simulada (no llama a internet)."""
import json

from contenido import publicar as PUB


class Resp:
    def __init__(self, d, code=200):
        self._d, self.status_code, self.content = d, code, b"x"

    def json(self):
        return self._d


class MetaFalsa:
    def __init__(self, fallar_ig_veces=0, fb_error=False):
        self.llamadas, self.fallar_ig, self.fb_error = [], fallar_ig_veces, fb_error

    def request(self, metodo, url, **kw):
        self.llamadas.append((metodo, url, kw.get("data") or kw.get("params") or kw.get("headers")))
        if url.endswith("/media") and metodo == "POST":
            if self.fallar_ig:
                self.fallar_ig -= 1
                return Resp({"error": {"code": 2, "message": "Service temporarily unavailable"}}, 500)
            return Resp({"id": "C1"})
        if url.endswith("/C1"):
            return Resp({"status_code": "FINISHED"})
        if url.endswith("/media_publish"):
            return Resp({"id": "M1"})
        if url.endswith("/M1"):
            return Resp({"permalink": "https://www.instagram.com/reel/abc/"})
        if url.endswith("/video_reels"):
            if self.fb_error:
                return Resp({"error": {"code": 200, "message": "Permissions error"}}, 400)
            fase = kw["data"]["upload_phase"]
            return Resp({"video_id": "V1"} if fase == "start" else {"success": True})
        if "rupload" in url:
            return Resp({"success": True})
        if url.endswith("/V1"):
            return Resp({"status": {"video_status": "ready"}})
        return Resp({"error": {"message": "ruta desconocida " + url}}, 404)


def _carpeta(tmp_path, ia=False):
    c = tmp_path / "reel-001"
    c.mkdir()
    (c / "manifiesto.json").write_text(json.dumps({"estado": "listo", "tiene_ia": ia}))
    (c / "textos.json").write_text(json.dumps({"descripcion": "Ordena tu baño.", "cta": "Comenta PRECIO y te mando el link 👇",
                                                "hashtags": ["#hogar", "#orden"]}))
    return c


def _env(monkeypatch, completo=True):
    for k, v in {"META_TOKEN": "t", "IG_USER_ID": "IG1", "FB_PAGE_ID": "PG1",
                 "MEDIOS_URL": "https://servidor.hogariva.shop/medios"}.items():
        if completo or k == "MEDIOS_URL":
            monkeypatch.setenv(k, v)
        else:
            monkeypatch.delenv(k, raising=False)


def test_publica_en_las_dos_y_no_repite(tmp_path, monkeypatch):
    _env(monkeypatch)
    c, meta = _carpeta(tmp_path), MetaFalsa()
    r = PUB.publicar(c, sesion=meta, espera=0, cada=0)
    assert r["instagram"]["estado"] == "publicado" and r["instagram"]["enlace"].startswith("https://www.instagram.com/")
    assert r["facebook"]["estado"] == "publicado"
    datos_ig = next(d for m, u, d in meta.llamadas if u.endswith("/media"))
    assert datos_ig["media_type"] == "REELS" and datos_ig["video_url"].endswith("/reel-001/reel.mp4")
    assert "Comenta PRECIO" in datos_ig["caption"] and "is_ai_generated" not in datos_ig
    n = len(meta.llamadas)
    PUB.publicar(c, sesion=meta, espera=0, cada=0)
    assert len(meta.llamadas) == n  # segunda vez: no vuelve a publicar


def test_etiqueta_ia_solo_cuando_corresponde(tmp_path, monkeypatch):
    _env(monkeypatch)
    meta = MetaFalsa()
    PUB.publicar(_carpeta(tmp_path, ia=True), solo="instagram", sesion=meta, espera=0, cada=0)
    datos_ig = next(d for m, u, d in meta.llamadas if u.endswith("/media"))
    assert datos_ig["is_ai_generated"] == "true"


def test_reintenta_error_pasajero_y_sigue_si_una_falla(tmp_path, monkeypatch):
    _env(monkeypatch)
    meta = MetaFalsa(fallar_ig_veces=2, fb_error=True)
    r = PUB.publicar(_carpeta(tmp_path), sesion=meta, espera=0, cada=0)
    assert r["instagram"]["estado"] == "publicado"  # se recuperó tras 2 caídas
    assert r["facebook"]["estado"] == "error" and r["facebook"]["reintentar"] is False


def test_sin_credenciales_no_llama_a_nadie(tmp_path, monkeypatch):
    _env(monkeypatch, completo=False)
    meta = MetaFalsa()
    r = PUB.publicar(_carpeta(tmp_path), sesion=meta, espera=0, cada=0)
    assert r["instagram"]["estado"] == "no configurada" and "IG_TOKEN" in r["instagram"]["falta"]
    assert meta.llamadas == []


def test_instagram_con_inicio_de_sesion_de_instagram_y_historia(tmp_path, monkeypatch):
    for k in ("META_TOKEN", "IG_USER_ID", "FB_PAGE_ID"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("IG_TOKEN", "tok")
    monkeypatch.setenv("IG_ID", "IG9")
    monkeypatch.setenv("MEDIOS_URL", "https://servidor.hogariva.shop/medios")
    meta = MetaFalsa()
    r = PUB.publicar(_carpeta(tmp_path), sesion=meta, espera=0, cada=0)
    assert r["instagram"]["estado"] == "publicado" and r["historia"]["estado"] == "publicado"
    assert r["facebook"]["estado"] == "omitida"  # sin página de Facebook no frena nada
    posts = [(u, d) for m, u, d in meta.llamadas if u.endswith("/media")]
    assert all(u.startswith("https://graph.instagram.com/") and "/IG9/" in u for u, _ in posts)
    assert [d["media_type"] for _, d in posts] == ["REELS", "STORIES"]


class ZernioFalso:
    def __init__(self, cuentas=None, fallar_tiktok=False):
        self.llamadas, self.fallar_tiktok = [], fallar_tiktok
        self.cuentas = cuentas if cuentas is not None else [{"id": "IGZ", "platform": "instagram"}, {"id": "TTZ", "platform": "tiktok"}]

    def request(self, metodo, url, **kw):
        self.llamadas.append((metodo, url, kw.get("json"), kw.get("headers")))
        if url.endswith("/accounts"):
            return Resp({"accounts": self.cuentas})
        if url.endswith("/posts"):
            plat = kw["json"]["platforms"][0]["platform"]
            if plat == "tiktok" and self.fallar_tiktok:
                return Resp({"error": "TikTok account not business"}, 400)
            return Resp({"post": {"id": "P" + plat[:2], "status": "published",
                                  "platforms": [{"platform": plat, "platformPostId": "X1", "platformPostUrl": f"https://{plat}.com/p/1"}]}}, 201)
        return Resp({"error": "ruta " + url}, 404)


def test_zernio_publica_reel_historia_y_tiktok_una_sola_vez(tmp_path, monkeypatch):
    _env(monkeypatch)
    monkeypatch.setenv("ZERNIO_KEY", "sk_prueba")
    c = _carpeta(tmp_path, ia=True)
    z = ZernioFalso()
    pubs = PUB.publicar(c, sesion=z)
    assert pubs["instagram"]["estado"] == "publicado" and pubs["instagram"]["via"] == "zernio"
    assert pubs["historia"]["estado"] == "publicado" and pubs["tiktok"]["estado"] == "publicado"
    assert pubs["facebook"]["estado"] == "omitida"
    posts = [x for x in z.llamadas if x[1].endswith("/posts")]
    assert len(posts) == 3 and all(x[3].get("Idempotency-Key") and x[3]["Authorization"] == "Bearer sk_prueba" for x in posts)
    reel = posts[0][2]
    assert reel["mediaItems"][0]["url"].endswith("/reel-001/reel.mp4") and reel["publishNow"] is True
    assert reel["platforms"][0]["platformOptions"]["isAiGenerated"] is True and "PRECIO" in reel["content"]
    assert posts[1][2]["platforms"][0]["platformOptions"]["contentType"] == "story"
    PUB.publicar(c, sesion=z)  # otra vez: no publica nada
    assert len([x for x in z.llamadas if x[1].endswith("/posts")]) == 3


def test_zernio_sin_tiktok_o_con_error_no_frena_instagram(tmp_path, monkeypatch):
    _env(monkeypatch)
    monkeypatch.setenv("ZERNIO_KEY", "sk_prueba")
    pubs = PUB.publicar(_carpeta(tmp_path), sesion=ZernioFalso(fallar_tiktok=True))
    assert pubs["instagram"]["estado"] == "publicado" and pubs["tiktok"]["estado"] == "omitida"
    c2 = tmp_path / "otra"
    c2.mkdir()
    (c2 / "manifiesto.json").write_text(json.dumps({"estado": "listo"}))
    (c2 / "textos.json").write_text(json.dumps({"descripcion": "x", "cta": "y", "hashtags": []}))
    pubs = PUB.publicar(c2, sesion=ZernioFalso(cuentas=[]))
    assert pubs["instagram"]["estado"] == "no configurada" and pubs["tiktok"]["estado"] == "omitida"


def test_detectar_ia_por_flow_tiktok_y_capturas(monkeypatch):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import cadena_video as cv
    import tiktok
    import ia
    assert cv.detectar_ia("https://x/v.mp4", b"", {"flow": "si"})[0] is True
    monkeypatch.setattr(tiktok, "es_video_ia", lambda u: True)
    assert cv.detectar_ia("https://www.tiktok.com/@a/video/1", b"", {})[0] is True
    monkeypatch.setattr(tiktok, "es_video_ia", lambda u: False)
    monkeypatch.setattr(tiktok, "fotogramas", lambda mp4: [b"a"])
    monkeypatch.setattr(ia, "_claude", lambda *a, **k: '{"ia": "duda", "por_que": "no se sabe"}')
    assert cv.detectar_ia("https://www.tiktok.com/@a/video/1", b"x", {})[0] is False  # solo un "sí" claro etiqueta
    monkeypatch.setattr(ia, "_claude", lambda *a, **k: '{"ia": "si", "por_que": "manos deformes"}')
    assert cv.detectar_ia("https://www.tiktok.com/@a/video/1", b"x", {})[0] is True


class ZernioSinInstagram(ZernioFalso):
    """16-dic: Zernio falla en Instagram con un error que no es pasajero."""
    def request(self, metodo, url, **kw):
        if url.endswith("/posts") and kw["json"]["platforms"][0]["platform"] == "instagram":
            self.llamadas.append((metodo, url, kw.get("json"), kw.get("headers")))
            return Resp({"error": "Instagram account disconnected"}, 400)
        return super().request(metodo, url, **kw)


class Ambos:
    def __init__(self, zernio, meta):
        self.z, self.m = zernio, meta

    def request(self, metodo, url, **kw):
        return (self.m if "graph." in url or "rupload" in url else self.z).request(metodo, url, **kw)


def test_si_zernio_falla_instagram_sale_por_la_api_de_meta(tmp_path, monkeypatch):
    _env(monkeypatch)
    monkeypatch.setenv("ZERNIO_KEY", "sk_prueba")
    meta = MetaFalsa()
    pubs = PUB.publicar(_carpeta(tmp_path), sesion=Ambos(ZernioSinInstagram(), meta), espera=0, cada=0)
    assert pubs["instagram"]["estado"] == "publicado" and pubs["instagram"]["via"] == "meta (repuesto de Zernio)"
    assert pubs["tiktok"]["estado"] == "publicado"  # TikTok siguió por Zernio
    assert sum(1 for m, u, d in meta.llamadas if u.endswith("/media_publish")) >= 1


def test_sin_meta_el_ultimo_repuesto_es_upload_post(tmp_path, monkeypatch):
    _env(monkeypatch, completo=False)
    monkeypatch.setenv("ZERNIO_KEY", "sk_prueba")
    monkeypatch.setenv("UPLOADPOST_KEY", "up")
    monkeypatch.setenv("UPLOADPOST_USUARIO", "hogariva")
    enviados = []

    class S:
        def post(self, url, **kw):
            enviados.append((url, kw["data"], kw["headers"]))
            return Resp({"success": True, "results": {"instagram": {"success": True, "url": "https://instagram.com/reel/u"}}})
    monkeypatch.setattr(PUB.requests, "Session", S)
    c = _carpeta(tmp_path)
    pubs = PUB.publicar(c, sesion=ZernioSinInstagram(), espera=0, cada=0)
    assert pubs["instagram"]["estado"] == "publicado" and pubs["instagram"]["via"] == "upload-post (repuesto)"
    url, datos, h = enviados[0]
    assert url.endswith("/api/upload") and datos["platform[]"] == "instagram" and datos["video"].endswith("/reel-001/reel.mp4")
    assert h["Authorization"] == "Apikey up"
    assert (tmp_path / f".uploadpost_{PUB.time.strftime('%Y-%m')}").read_text() == "1"


def test_error_pasajero_de_zernio_espera_un_reintento_antes_del_repuesto():
    assert not PUB.necesita_repuesto({"estado": "error", "reintentar": True, "intentos": 1})
    assert PUB.necesita_repuesto({"estado": "error", "reintentar": True, "intentos": 2})
    assert PUB.necesita_repuesto({"estado": "error", "reintentar": False, "intentos": 1})
    assert not PUB.necesita_repuesto({"estado": "publicado"})


def test_upload_post_respeta_las_10_gratis(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOADPOST_KEY", "up")
    monkeypatch.setenv("UPLOADPOST_USUARIO", "hogariva")
    (tmp_path / f".uploadpost_{PUB.time.strftime('%Y-%m')}").write_text("10")
    r = PUB.publicar_upload_post("https://x/reel.mp4", "hola", tmp_path, sesion=object())
    assert r["estado"] == "error" and "10" in r["mensaje"]


def test_renovar_token_de_instagram(monkeypatch):
    monkeypatch.setenv("IG_TOKEN", "viejo")
    pedidos = []

    class S:
        def get(self, url, params=None, **kw):
            pedidos.append((url, params))
            return Resp({"access_token": "nuevo", "token_type": "bearer", "expires_in": 5184000})
    r = PUB.renovar_token_ig(sesion=S())
    assert "60 días" in r["nota"] and pedidos[0][1] == {"grant_type": "ig_refresh_token", "access_token": "viejo"}

    class Mal:
        def get(self, *a, **k):
            return Resp({"error": {"message": "Session has expired"}}, 400)
    assert "expired" in PUB.renovar_token_ig(sesion=Mal())["error"]
