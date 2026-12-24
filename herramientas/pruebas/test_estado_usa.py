from herramientas import estado_usa as eu


class DB:
    def execute(self, q, a=()):
        self.r = ([("x20261224102500b",)] if "GROUP BY" in q else [("__productos__", [1, 2, 3]), ("a", {"valido": True, "titulo": "Brush", "sirven": 4, "proveedor": {"venta": 35.4, "ganancia": 20}}),
                  ("b", {"paso": "videos", "titulo": "Rack"}), ("c", {"paso": "final", "titulo": "Glove", "sirven": 1, "motivo": "uno"})]) if "ensayo_shop" in q else [(7,)]
        return self

    def fetchall(self):
        return self.r

    def fetchone(self):
        return self.r[0]


def test_busqueda_para_telegram():
    x = eu.busqueda(DB())[0]
    assert (x["en_lista"], x["revisados"], x["terminada"]) == (3, 3, False)
    assert x["validados"][0]["producto"] == "Brush" and x["estuvieron_cerca"][0]["producto"] == "Glove"
    assert x["descartados"]["sin 2 videos ganadores en TikTok"] == 1
    assert eu.videos(DB())["en_cola"] == 7


def test_lo_de_colombia_esta_cerrado():
    from herramientas import servidor as s
    assert "CERRADO" in s.candidatos_pendientes()["nota"] and "error" in s.decidir_producto(149, "aprobar")
