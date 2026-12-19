"""Revisión rápida de etiquetas y apertura de extractos con clave."""
import csv
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from factura_viva.aprendizaje import abrir_extractos, revisar
from factura_viva.extractos.pdf import ClaveIncorrecta


@pytest.fixture
def proyecto(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config/entrenamiento.yaml").write_text("etiquetas: e.csv\n", encoding="utf-8")
    (tmp_path / "config/puc_categorias.yaml").write_text("cuentas: {'51': Viajes, '52': null}\n", encoding="utf-8")
    (tmp_path / "config/categorias.yaml").write_text("categorias: [{nombre: Salud}]\n", encoding="utf-8")
    filas = [("1", f"PRODUCTO {x}", "Mercado", "claude") for x in "ABCDE"] + \
            [("2", "TARIFA 2026-01", "Mercado", "claude"), ("2", "TARIFA 2026-02", "Mercado", "claude")]
    with open(tmp_path / "e.csv", "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows([revisar.CAMPOS, *filas])
    return tmp_path


def test_agrupa_y_une_repetidos(proyecto):
    g = revisar.Etiquetas(proyecto).grupos()
    assert [(x["emisor"], len(x["productos"])) for x in g] == [("1", 5), ("", 1)]
    assert g[1]["productos"][0]["filas"] == [5, 6]


def test_guardar_persiste_y_conserva_la_propuesta(proyecto):
    e = revisar.Etiquetas(proyecto)
    assert e.guardar([{"filas": [0], "categoria": "Salud"}, {"filas": [5, 6], "categoria": ""}]) == 3
    otra = revisar.Etiquetas(proyecto)
    assert [(r["categoria"], r["origen"]) for r in otra.filas][:2] == [("Salud", "autor"), ("Mercado", "claude")]
    assert otra.filas[6]["categoria"] == ""
    assert len(otra.grupos()) == 2 and otra.propuestas[("1", "PRODUCTO A")] == "Mercado"
    with pytest.raises(ValueError):
        otra.guardar([{"filas": [-1], "categoria": "X"}])


def test_servidor_exige_token(proyecto):
    e = revisar.Etiquetas(proyecto)
    s, url = revisar.servidor(e)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        base, token = url.split("/?")
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(base + "/datos")
        assert err.value.code == 403
        cuerpo = json.dumps([{"filas": [1], "categoria": "Viajes"}]).encode()
        assert json.load(urllib.request.urlopen(f"{base}/guardar?{token}", cuerpo)) == {"revisadas": 1}
    finally:
        s.shutdown()
        s.server_close()


def test_una_clave_se_prueba_en_todos():
    claves = {"a": "x", "b": "y", "c": "x"}

    def leer(r, clave):
        if claves[r.name] != clave:
            raise ClaveIncorrecta(r.name)
        return [r.name]
    respuestas = iter(["x", "mala", ""])
    ab = abrir_extractos.abrir([Path(c) for c in claves], lambda _: next(respuestas), leer, lambda _: None)
    assert sorted(p.name for p in ab) == ["a", "c"]


def test_enmascara_numeros_largos():
    assert abrir_extractos.enmascarar("Cuenta 12345678901 valor 1.250.000,00") == "Cuenta ····8901 valor 1.250.000,00"
