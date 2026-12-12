"""Si Instagram pide código mientras el sistema trabaja solo, no se queda esperando: avisa y sigue (12-dic)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ig_busqueda  # noqa: E402


def test_pide_codigo_no_espera(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIOS_DIR", str(tmp_path))
    enviados = []
    import trabajador.avisar as av
    monkeypatch.setattr(av, "enviar", lambda m: enviados.append(m) or True)
    with pytest.raises(ig_busqueda.PideCodigo):
        ig_busqueda._pide_codigo("lucianobenedetti2000", "EMAIL")
    with pytest.raises(ig_busqueda.PideCodigo):
        ig_busqueda._pide_codigo("lucianobenedetti2000", "EMAIL")
    assert len(enviados) == 1 and "ig_probar.sh" in enviados[0]  # un solo aviso por día
