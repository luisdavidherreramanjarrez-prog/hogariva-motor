"""18-dic: ensayo Estados Unidos. Simulados: ScrapeCreators, Whisper, la IA y CJ."""
import os
import sys
from pathlib import Path

os.environ.setdefault("HG_CLAVE", "x")
RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ)); sys.path.insert(0, str(RAIZ / "motor"))

from trabajador import ensayo_usa as eu  # noqa: E402


def test_pide_en_ingles():
    t = ["Where can I get this??", "link please", "need this in my life", "added to cart", "so cute", "lol",
         "how much is it", "What's it called?", "my dog would hate this", "nice"]
    c = eu.intencion(t)
    assert c["leidos"] == 10 and c["pide"] == 60


def test_descripcion_no_inglesa():
    assert eu.descripcion_no_inglesa("Mira este cepillo que me cambió la vida para la casa")
    assert not eu.descripcion_no_inglesa("This saves my back and arms #cleaning")
    assert not eu.descripcion_no_inglesa("#cleaning #homefinds ✨")


def test_shop_videos_pide_los_videos_de_afiliadas(monkeypatch):
    from trabajador import video_del_producto as vdp
    pedidos = []
    monkeypatch.setattr(vdp, "_pedir", lambda ruta, **k: pedidos.append(k) or {"related_videos": [
        {"item_id": "9", "url": "https://www.tiktok.com/@ana/video/9", "play_count": "120000"}]})
    vs = vdp.shop_videos("u", "US")
    assert pedidos[0]["get_related_videos"] == "true" and vs[0]["play_count"] == 120000


def test_precio_de_tiktok_shop():
    from trabajador import video_del_producto as vdp
    assert vdp._precio({"product_price_info": {"sale_price_decimal": "24.99"}}) == 24.99
    assert vdp._precio({"price": "$12"}) == 12.0
    assert vdp._precio({}) == 0.0


def _vid(i, vistas, titulo="this changed my kitchen"):
    return {"video_id": str(i), "url": f"https://t/@a{i}/video/{i}", "play_count": vistas, "create_time": 1_790_000_000,
            "title": titulo, "cover": f"c{i}", "author": {"unique_id": f"a{i}"}}


def test_probar_ingles_o_sin_voz_y_proveedor(monkeypatch):
    import ia
    import ojos
    from trabajador import semana
    from trabajador import video_del_producto as vdp
    vids = [_vid(0, 900_000), _vid(1, 600_000), _vid(2, 500_000, "mira que bueno para la casa de mi mamá"),
            _vid(3, 400_000), _vid(4, 10_000)]
    monkeypatch.setattr(vdp, "shop_videos", lambda url, region: [dict(v) for v in vids])
    monkeypatch.setattr(ia, "bajar_imagen", lambda u: (u or "x").encode())
    monkeypatch.setattr(ojos, "ver", lambda p, b, **k: {"videos": [
        {"n": j, "mismo": True, "texto": "en", "negocio": False} for j in range(1, (len(b) - 2) // 2 + 1)]})
    monkeypatch.setattr(eu, "idioma_audio", lambda v: "otro" if v["video_id"] == "1" else ("sin_voz" if v["video_id"] == "3" else "ingles"))
    monkeypatch.setattr(semana, "comentarios", lambda v: (["where can i buy this"] * 4 + ["cute"] * 16) if v["video_id"] == "0" else ["lol"] * 20)
    monkeypatch.setattr(eu, "proveedor_cj", lambda p, tok=None: {"ok": True, "costo": 5, "envio": 4, "venta": 39.99, "ganancia": 27.79})
    r = eu.probar({"nombre": "Cepillo", "titulo": "Brush", "vendidos": 5000, "url": "u", "img": "ref", "precio": 39.99})
    m = {v["url"].rsplit("/", 1)[1]: v["motivo"] for v in r["videos"]}
    assert m["1"] == "habla en otro idioma" and m["2"] == "descripción en otro idioma" and "menos de" in m["4"]
    assert r["sirven"] == 2 and r["venden"] == 1 and r["proveedor"]["ok"]


def test_calendario_8_al_dia_en_2_cuentas_sin_repetir_producto():
    rs = []
    for k in range(4):
        rs.append({"producto": f"P{k}", "sirven": 20, "venden": k, "proveedor": {"ok": True},
                   "videos": [{"url": f"https://t/{k}/{i}", "vistas": 1000 * i, "vende": i % 2 == 0} for i in range(20)]})
    rs.append({"producto": "SinProveedor", "sirven": 50, "venden": 50, "proveedor": {"ok": False},
               "videos": [{"url": "x", "vistas": 1}] * 50})
    cal = eu.calendario(rs)
    assert len(cal) == 56
    assert all(c["producto"] != "SinProveedor" for c in cal)
    llenos = [c for c in cal if c["producto"]]
    assert len(llenos) == 56  # 4 productos × 20 videos alcanzan para 56
    for d in eu.DIAS:
        for cu in eu.CUENTAS:
            ps = [c["producto"] for c in cal if c["dia"] == d and c["cuenta"] == cu]
            assert len(ps) == 4 and len(set(ps)) == 4  # cada cuenta: 4 al día, sin repetir producto
    h = eu.pagina({"__calendario__": cal, **{x["producto"]: x for x in rs}})
    assert "56 de 56" in h
    assert "Calendario de la semana (8 al día en 2 cuentas): 56 de 56" in eu.resumen(rs, cal)


def test_calendario_corto_deja_vacios():
    rs = [{"producto": "P", "sirven": 3, "venden": 1, "proveedor": {"ok": True},
           "videos": [{"url": f"u{i}", "vistas": 1} for i in range(3)]}]
    cal = eu.calendario(rs)
    assert sum(1 for c in cal if c["producto"]) == 3


def test_stock_eeuu_lee_el_inventario_por_bodega():
    r = {"data": [{"countryCode": "CN", "totalInventoryNum": 5000}, {"countryCode": "US", "totalInventoryNum": 120},
                  {"areaEn": "US Warehouse", "storageNum": "30"}]}
    assert eu.stock_eeuu(r) == 150
    assert eu.stock_eeuu({"data": {"inventories": [{"countryCode": "CN", "storageNum": 9}]}}) == 0
    assert eu.stock_eeuu({}) == 0


def test_proveedor_sigue_buscando_si_el_primero_no_tiene_bodega(monkeypatch):
    import gestor
    import ia
    import radar
    monkeypatch.setattr(ia, "bajar_imagen", lambda u: b"x")
    monkeypatch.setattr(ia, "comparar_fotos", lambda a, b: {"mismo": "igual"})
    monkeypatch.setattr(gestor, "cj_por_imagen", lambda tok, u: [{"pid": "A", "img": "a", "precio": 5}, {"pid": "B", "img": "b", "precio": 6}])
    monkeypatch.setattr(gestor, "cj_por_nombre", lambda tok, en: [])
    def get(tok, ruta, **k):
        if ruta == "/product/query":
            return {"data": {"variants": [{"vid": k["pid"] + "1", "variantSellPrice": 6}]}}
        return {"data": [{"countryCode": "US", "storageNum": 50 if k["pid"] == "B" else 0}]}
    monkeypatch.setattr(radar, "cj_get", get)
    monkeypatch.setattr(radar, "cj_post", lambda tok, ruta, body: {"data": [{"logisticPrice": 4, "logisticAging": "2-5"}]})
    r = eu.proveedor_cj({"img": "ref", "titulo": "t", "precio": 39.99}, tok="t")
    assert r["ok"] and r["pid"] == "B" and r["ganancia"] == round(39.99 * 0.92 - 6 - 4, 2)


def test_orden_eeuu_luego_aliexpress_eeuu_luego_china_mas_rapido(monkeypatch):
    cn_cj = {"fuente": "CJ", "origen": "CN", "dias_max": 12, "ganancia": 18}
    monkeypatch.setattr(eu, "_cj", lambda p, tok, cn: cn.append(cn_cj) or {"ok": False, "motivo": "sin bodega"})
    # AliExpress: nada en EE. UU., pero una opción desde China más rápida
    monkeypatch.setattr(eu, "_aliexpress", lambda p, cn: cn.append({"fuente": "AliExpress", "origen": "CN", "dias_max": 9, "ganancia": 15}) or None)
    r = eu.proveedor_cj({"img": "x", "titulo": "t"})
    assert r["ok"] and r["fuente"] == "AliExpress" and r["dias_max"] == 9
    # si AliExpress envía desde EE. UU., gana a China
    monkeypatch.setattr(eu, "_aliexpress", lambda p, cn: {"fuente": "AliExpress", "origen": "US", "ok": True})
    assert eu.proveedor_cj({"img": "x", "titulo": "t"})["origen"] == "US"
    # China más lento que 15 días: no sirve
    monkeypatch.setattr(eu, "_cj", lambda p, tok, cn: cn.append({"origen": "CN", "dias_max": 25, "ganancia": 30}) or {"ok": False, "motivo": "sin bodega"})
    monkeypatch.setattr(eu, "_aliexpress", lambda p, cn: None)
    assert not eu.proveedor_cj({"img": "x", "titulo": "t"})["ok"]


def test_ganancia_desde_china_suma_arancel():
    r = eu._ganancia({}, 39.99, 5.0, 6.0, True)
    assert r["arancel"] == 4.0 and r["ganancia"] == round(39.99 * 0.92 - 5 - 6 - 4, 2)
    r = eu._ganancia({}, 39.99, 8.0, 5.0, False)
    assert r["arancel"] == 0 and r["ganancia"] == round(39.99 * 0.92 - 13, 2)


def test_calendario_prefiere_bodega_eeuu():
    rs = [{"producto": "China", "sirven": 9, "venden": 9, "proveedor": {"ok": True, "origen": "CN"},
           "videos": [{"url": f"c{i}", "vistas": 1} for i in range(9)]},
          {"producto": "USA", "sirven": 1, "venden": 0, "proveedor": {"ok": True, "origen": "US"},
           "videos": [{"url": "u0", "vistas": 1}]}]
    cal = eu.calendario(rs)
    assert cal[0]["producto"] == "USA"
