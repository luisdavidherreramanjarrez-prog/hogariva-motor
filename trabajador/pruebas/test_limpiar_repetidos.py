from trabajador import limpiar_repetidos as lr

V = "https://www.tiktok.com/@x/video/"
AE = "https://es.aliexpress.com/item/"


def test_lo_rechazado_no_vuelve_por_video_o_proveedor():
    fs = [{"id": 90, "estado": "RECHAZADO", "video": V + "111", "proveedor_link": AE + "555.html", "motivo_rechazo": "ya está en Instagram"},
          {"id": 132, "estado": "PENDIENTE", "video": V + "111", "proveedor_link": ""},            # mismo video
          {"id": 133, "estado": "PENDIENTE", "video": V + "999", "proveedor_link": AE + "555.html"},  # mismo proveedor
          {"id": 134, "estado": "PENDIENTE", "video": V + "222", "proveedor_link": AE + "777.html"}]  # otro producto
    r = dict(lr.decidir(fs))
    assert set(r) == {132, 133} and "Nº 90" in r[132] and "Instagram" in r[132]


def test_dos_tarjetas_del_mismo_producto_queda_la_nueva():
    fs = [{"id": 105, "estado": "PENDIENTE", "video": V + "5", "proveedor_link": AE + "1.html"},
          {"id": 140, "estado": "PENDIENTE", "video": V + "5", "proveedor_link": AE + "1.html"},
          {"id": 141, "estado": "PENDIENTE", "video": V + "6", "proveedor_link": ""}]
    assert lr.decidir(fs) == [(105, "Tarjeta vieja: la reemplaza la Nº 140")]


def test_aprobados_y_publicados_no_se_tocan():
    fs = [{"id": 1, "estado": "RECHAZADO", "video": V + "5"}, {"id": 2, "estado": "APROBADO", "video": V + "5"}]
    assert lr.decidir(fs) == []
