import pytest


@pytest.fixture(autouse=True)
def _encendida(monkeypatch):
    monkeypatch.setenv("HOGARIVA_ACTIVA", "1")   # las pruebas de siempre miden el sistema encendido; la de la parada lo apaga ella misma
