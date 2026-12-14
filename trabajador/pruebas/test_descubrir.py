from trabajador import descubrir

AHORA = 1_800_000_000


def v(i, vistas, comp, dias, titulo="mira esto para la cocina de la casa", autor="a"):
    return {"video_id": str(i), "play_count": vistas, "share_count": comp, "create_time": AHORA - dias * 86400,
            "title": titulo, "author": {"unique_id": autor}}


def test_prefiere_lo_que_crece_rapido_sobre_lo_grande_y_viejo():
    nuevo = v(1, 80_000, 400, 3)            # 80 mil en 3 días, lo comparten
    viejo = v(2, 2_000_000, 8_000, 29)      # 2 millones en 29 días
    elegidos = descubrir.elegir([viejo, nuevo], set(), ahora=AHORA)
    assert [x[1]["video_id"] for x in elegidos] == ["1", "2"]


def test_filtra_viejos_ingles_repetidos_y_sin_compartidos():
    vs = [v(1, 90_000, 500, 40), v(2, 90_000, 500, 5, titulo="must have kitchen gadget for your home"),
          v(3, 90_000, 500, 5), v(4, 90_000, 10, 5), v(5, 5_000, 50, 2)]
    elegidos = descubrir.elegir(vs, {"3"}, ahora=AHORA)
    assert elegidos == []


def test_url():
    assert descubrir.url_de(v(9, 1, 1, 1, autor="hogar.tips")) == "https://www.tiktok.com/@hogar.tips/video/9"


def test_si_tikwm_esta_bloqueado_usa_google(monkeypatch):
    import sys
    import types
    monkeypatch.setenv("SERPER_KEY", "k")

    class R:
        def __init__(self, j): self._j = j
        def json(self): return self._j

    def post(url, **kw):
        if "tikwm" in url:
            raise ValueError("Just a moment...")
        if url.endswith("/videos"):
            return R({"videos": [{"link": "https://www.tiktok.com/@ana/video/111"}, {"link": "https://youtube.com/x"}]})
        return R({"organic": [{"link": "https://www.tiktok.com/@ana/video/111"}, {"link": "https://www.tiktok.com/@bea/video/222?x=1"}]})

    monkeypatch.setattr(descubrir.requests, "post", post)
    monkeypatch.setattr(descubrir.requests, "get", lambda *a, **k: (_ for _ in ()).throw(ValueError("bloqueado")))
    falso = types.SimpleNamespace(tikwm_video=lambda u: {"id": u.rsplit("/", 1)[-1], "play_count": 1000,
                                                         "author": {"unique_id": u.split("@")[1].split("/")[0]}})
    monkeypatch.setitem(sys.modules, "tiktok", falso)
    monkeypatch.setattr(descubrir, "links_ddg", lambda q: [])  # en el servidor hay internet: la prueba no sale a buscar
    monkeypatch.setattr(descubrir, "buscar_apify", lambda q: [])
    monkeypatch.setattr(descubrir, "buscar_scrapecreators", lambda q: [])
    monkeypatch.setattr(descubrir, "links_searchapi", lambda q: [])
    vs = descubrir.buscar("organizador cocina")
    assert [v["video_id"] for v in vs] == ["111", "222"]
    assert descubrir.url_de(vs[1]) == "https://www.tiktok.com/@bea/video/222"


def test_hashtags_traen_volumen(monkeypatch):
    class R:
        def __init__(self, j): self._j = j
        def json(self): return self._j

    paginas = {0: {"videos": [{"video_id": str(i)} for i in range(30)], "hasMore": True, "cursor": 30},
               30: {"videos": [{"video_id": str(i)} for i in range(30, 45)], "hasMore": False}}

    def get(url, params=None, **kw):
        if url.endswith("challenge/search"):
            return R({"data": {"challenge_list": [{"id": "1", "user_count": 500}, {"id": "2", "user_count": 90000},
                                                  {"id": "3", "user_count": 40000}, {"id": "4", "user_count": 9000}]}})
        return R({"data": paginas[params["cursor"]]})

    monkeypatch.setattr(descubrir.requests, "get", get)
    monkeypatch.setattr(descubrir.time, "sleep", lambda s: None)
    assert [h["id"] for h in descubrir.hashtags("organizador")] == ["2", "3"]
    assert len(descubrir.videos_hashtag("2")) == 45


def test_duckduckgo_completa_cuando_google_no_trae(monkeypatch):
    import sys
    import types
    monkeypatch.delenv("SERPER_KEY", raising=False)
    monkeypatch.setattr(descubrir, "hashtags", lambda q: [])
    monkeypatch.setattr(descubrir, "buscar_tikwm", lambda q, c: [])
    monkeypatch.setattr(descubrir, "links_ddg", lambda q: ["https://www.tiktok.com/@ana/video/333"])
    monkeypatch.setattr(descubrir, "buscar_apify", lambda q: [])
    monkeypatch.setattr(descubrir, "buscar_scrapecreators", lambda q: [])
    monkeypatch.setattr(descubrir, "links_searchapi", lambda q: [])
    monkeypatch.setitem(sys.modules, "tiktok", types.SimpleNamespace(
        tikwm_video=lambda u: {"id": u.rsplit("/", 1)[-1], "play_count": 5000, "author": {"unique_id": "ana"}}))
    descubrir.FUENTES.clear()
    vs = descubrir.buscar("organizador cocina")
    assert [v["video_id"] for v in vs] == ["333"] and descubrir.FUENTES["DuckDuckGo"] == 1


def test_apify_trae_videos_con_sus_numeros(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "t")

    class R:
        status_code = 201

        def json(self):
            return [{"id": "555", "title": "organizador de nevera para la casa", "uploadedAt": 1800000000, "views": 90000,
                     "shares": 300, "likes": 5000, "comments": 120, "channel": {"username": "ana", "name": "Ana"},
                     "video": {"cover": "https://c"}},
                    {"id": "", "channel": {}}]
    monkeypatch.setattr(descubrir.requests, "post", lambda *a, **k: R())
    vs = descubrir.buscar_apify("organizador de nevera")
    assert len(vs) == 1 and vs[0]["video_id"] == "555" and vs[0]["play_count"] == 90000
    assert descubrir.url_de(vs[0]) == "https://www.tiktok.com/@ana/video/555"
    monkeypatch.delenv("APIFY_TOKEN")
    assert descubrir.buscar_apify("x") == []


def test_scrapecreators_formato_tiktok(monkeypatch):
    monkeypatch.setenv("SCRAPECREATORS_KEY", "k")

    class R:
        status_code = 200

        def json(self):
            return {"search_item_list": [{"aweme_info": {"aweme_id": "777", "desc": "organizador de nevera #tiktokshop",
                                                           "create_time": 1800000000, "statistics": {"play_count": 45000},
                                                           "author": {"unique_id": "bea"}}}]}
    monkeypatch.setattr(descubrir.requests, "get", lambda *a, **k: R())
    vs = descubrir.buscar_scrapecreators("organizador de nevera")
    assert vs[0]["video_id"] == "777" and vs[0]["play_count"] == 45000
    assert descubrir.url_de(vs[0]) == "https://www.tiktok.com/@bea/video/777"
