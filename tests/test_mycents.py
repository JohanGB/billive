"""Exportación a MyCents: suma igual al gasto real, sin duplicar y con referencias estables."""
import csv
from decimal import Decimal

import pytest

from factura_viva import mycents
from factura_viva.pipeline import procesar
from factura_viva.sinteticos import proyecto_demo


@pytest.fixture
def demo(tmp_path):
    pytest.importorskip("reportlab")
    raiz = proyecto_demo(tmp_path)
    return raiz, procesar(raiz, pedir_clave=lambda n: "demo1234", decir=lambda s: None)


def test_la_suma_es_el_gasto_real_del_resumen(demo):
    raiz, res = demo
    with open(raiz / "data" / "procesado" / "mycents.csv", newline="", encoding="utf-8-sig") as f:
        filas = list(csv.DictReader(f))
    assert list(filas[0]) == mycents.COLUMNAS
    assert sum(Decimal(r["total"]) for r in filas) == Decimal(res.resumen["extractos"]["gasto_real"])
    assert all(Decimal(r["total"]) > 0 and r["fecha"] and r["lugar"] for r in filas)


def test_el_movimiento_con_factura_toma_su_emisor_y_categoria(demo):
    _, res = demo
    filas = mycents.filas(res)
    con_factura = [r for r in filas if "factura" in r["nota"]]
    emisores = {f.emisor_nombre for f in res.facturas}
    assert len(con_factura) == 2 and all(r["lugar"] in emisores and r["categoria"] for r in con_factura)
    assert all(r["categoria"] == "" for r in filas if r not in con_factura)       # no se adivina


def test_la_factura_sin_pago_no_se_exporta(demo):
    _, res = demo
    sin_pago = [f.numero for f, c in zip(res.facturas, res.cruces) if c.estado == "sin_movimiento"]
    assert sin_pago and not any(n in r["nota"] for r in mycents.filas(res) for n in sin_pago)


def test_referencias_unicas_y_estables(demo):
    _, res = demo
    antes = mycents.filas(res)
    x = next(x for x in res.extractos if x.valido)
    x.archivo = "extractos/otro_nombre.pdf"                    # el archivo no cambia la identidad
    assert mycents.filas(res) == antes
    gasto = next(m for m in x.extracto.movimientos if m.valor < 0)
    x.extracto.movimientos.append(type(gasto)(**vars(gasto)))  # compra idéntica: otro gasto
    refs = [r["referencia"] for r in mycents.filas(res)]
    assert len(refs) == len(antes) + 1 == len(set(refs))


def test_duplicados_y_traslados_propios_no_salen(demo):
    _, res = demo
    n = len(mycents.filas(res))
    m = next(m for x in res.extractos if x.valido for m in x.extracto.movimientos if m.valor < 0)
    for clase in ("interno", "duplicado", "pago_tarjeta_propia"):
        m.clase = clase
        assert len(mycents.filas(res)) == n - 1
