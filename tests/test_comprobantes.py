"""Comprobantes de pago fuera de los extractos (D26, datos sintéticos)."""
import pytest

from factura_viva import pagos, renta, revision
from test_analisis import CFG_RENTA, D, fac, mov

CFG = pagos.ConfigPagos()


def aplicar(f, movimientos=(), **campos):
    r = {"cufe": f.cufe, "tipo": "electronico", "fecha": "2026-10-05", "valor": "20000", "referencia": "PSE CUS 1"} | campos
    movimientos = list(movimientos)
    cruces = pagos.cruzar([f], movimientos)
    avisos = revision.aplicar_comprobantes([f], cruces, movimientos, [r], CFG)
    return cruces[0], avisos


def test_comprobante_electronico_prueba_el_pago_y_la_deduccion():
    f = fac(medio="10")
    c, avisos = aplicar(f)
    assert c.estado == "con_comprobante" and "PSE CUS 1" in c.motivo and not avisos
    assert revision.diagnosticar_pagos([f], [c], [], [], CFG, lambda _: False) == []
    e = renta.evaluar(f, CFG_RENTA, True, "hay comprobante del pago electrónico")
    assert e.estado == "cumple" and "comprobante" in e.motivo and "extracto" not in e.motivo


@pytest.mark.parametrize("campos", [
    {"valor": "15000"}, {"valor": "x"}, {"fecha": "2026-09-01"}, {"fecha": "ayer"},
    {"referencia": ""}, {"tipo": "otro"}, {"tipo": "pagada_emisor", "valor": "15000"},
    {"tipo": "incluida", "valor": "90000"}, {"tipo": "incluida", "valor": "10000"}])
def test_comprobante_que_no_prueba_nada_se_rechaza_con_alerta(campos):
    c, avisos = aplicar(fac(), **campos)
    assert c.estado == "sin_movimiento" and [a.nivel for a in avisos] == ["alerta"]


def test_factura_incluida_en_un_pago_mayor_exige_el_movimiento():
    pago = mov(D(2026, 10, 5), "PAGO TIQUETE", "-120000")
    c, avisos = aplicar(fac(), [pago], tipo="incluida", valor="120000")
    assert (c.estado, c.indice_movimiento, avisos) == ("conciliada", 0, [])
    c, avisos = aplicar(fac(), [pago, pago], tipo="incluida", valor="120000")   # dos iguales: no se elige
    assert c.estado == "sin_movimiento" and avisos[0].nivel == "alerta"


def test_un_pago_mayor_no_cubre_dos_facturas():
    fs, ms = [fac("A1"), fac("A2")], [mov(D(2026, 10, 5), "PAGO TIQUETE", "-120000")]
    cs = pagos.cruzar(fs, ms)
    filas = [{"cufe": f.cufe, "tipo": "incluida", "fecha": "2026-10-05", "valor": "120000", "referencia": "tiquete"} for f in fs]
    avisos = revision.aplicar_comprobantes(fs, cs, ms, filas, CFG)
    assert [c.estado for c in cs] == ["conciliada", "sin_movimiento"] and len(avisos) == 1


def test_pagada_segun_el_emisor_no_afirma_el_medio():
    c, avisos = aplicar(fac(), tipo="pagada_emisor")
    assert c.estado == "pagada_emisor" and avisos[0].nivel == "info" and "1 %" in avisos[0].que_hacer


def test_no_cambia_un_cruce_hecho_y_avisa_si_la_factura_no_existe():
    f = fac()
    c, avisos = aplicar(f, [mov(D(2026, 10, 3), "COMPRA SUPERMERCADO LA CANASTA", "-20000")])
    assert c.estado == "conciliada" and "monto igual" in c.motivo and not avisos
    c, avisos = aplicar(f, cufe="noexiste")
    assert c.estado == "sin_movimiento" and avisos[0].nivel == "alerta"


def test_factura_en_cero_no_busca_pago():
    f = fac(lineas=[("Servicio sin costo", "1", "0", "0")])
    cs = pagos.cruzar([f], [])
    assert revision.diagnosticar_pagos([f], cs, [], [], CFG, lambda _: None) == [] and cs[0].estado == "sin_cobro"


def test_archivos_privados_de_comprobantes_y_cuentas(tmp_path):
    from factura_viva.pipeline import _comprobantes, _cuentas_propias
    assert _comprobantes(tmp_path) == [] and _cuentas_propias(tmp_path) == []
    d = tmp_path / "data" / "etiquetas"
    d.mkdir(parents=True)
    (d / "comprobantes_pago.csv").write_text("cufe,tipo,fecha,valor,referencia\nabc,electronico,2026-10-05,1,x\n,,,,\n", encoding="utf-8")
    (d / "cuentas_propias.txt").write_text("# comentario\n\n^Mi cuenta$\n", encoding="utf-8")
    assert [r["cufe"] for r in _comprobantes(tmp_path)] == ["abc"] and _cuentas_propias(tmp_path) == ["^Mi cuenta$"]
