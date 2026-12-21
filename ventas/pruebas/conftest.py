import pytest


@pytest.fixture(autouse=True)
def _mercado_colombia(monkeypatch, request):
    """Las pruebas viejas son del asistente en español (Colombia); las de Estados Unidos ponen MERCADO=US."""
    if "usa" not in request.node.name:
        monkeypatch.setenv("MERCADO", "CO")
