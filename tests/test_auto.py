"""Claves cifradas y ejecución automática."""
import sys

import pytest

from factura_viva import auto, claves, cli


@pytest.fixture
def almacen(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("FACTURA_VIVA_CLAVE", raising=False)
    return tmp_path


@pytest.mark.skipif(sys.platform != "win32", reason="cifrado de Windows")
def test_claves_cifradas(almacen):
    claves.guardar("a", "secreta-123")
    claves.guardar("b", "otra")
    assert claves.obtener("a") == "secreta-123" and claves.obtener("c") is None
    assert b"secreta" not in claves.ruta().read_bytes()
    claves.main(["borrar", "a"])
    assert claves.obtener("a") is None and claves.obtener("b") == "otra"


@pytest.mark.skipif(sys.platform != "win32", reason="cifrado de Windows")
def test_la_clave_guardada_se_ofrece_una_vez_por_archivo(almacen):
    claves.guardar("propios", "k")
    pedir = cli._pedir_clave(sin_preguntas=True)
    assert [pedir("x"), pedir("x"), pedir("y")] == ["k", None, "k"]


def test_almacen_danado_no_detiene(almacen):
    claves.ruta().parent.mkdir()
    claves.ruta().write_bytes(b"basura")
    assert claves.obtener("a") is None


def test_solo_corre_lo_que_cambio(tmp_path):
    (tmp_path / "raw").mkdir()
    corridas = []
    pasos = {"falla": (lambda r: 1 / 0, lambda: "fija"), "espera": (lambda r: corridas.append("no"), lambda: None),
             "t": (lambda r: corridas.append("t") or True, lambda: auto.huella(tmp_path, "raw"))}
    assert auto.ejecutar(tmp_path, pasos) == 1
    auto.ejecutar(tmp_path, pasos)
    assert corridas == ["t"]
    (tmp_path / "raw" / "nuevo.pdf").write_bytes(b"x")
    auto.ejecutar(tmp_path, pasos)
    assert corridas == ["t", "t"]
