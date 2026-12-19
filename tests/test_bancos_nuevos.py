"""BBVA, Bancolombia y Fiducuenta con textos sintéticos; y el genérico no se prueba a sí mismo."""
from decimal import Decimal as D

import pytest

from factura_viva.extractos import catalogo, validacion
from factura_viva.extractos.base import ExtractoIlegible, Pagina

BBVA = """PERÍODO DESDE: 01-01-2026 HASTA: 31-01-2026
SALDO CIERRE MES ANTERIOR 10,000.00 - IVA 1 19.00
+ ABONOS 1 5,000.00 - 4 POR MIL 2 6.00
+ INTERESES RECIBIDOS 1 1.00 - RETENCIONES 0.00
- CARGOS 1 100.00 SALDO FINAL 14,876.00
NÚMERO DE CUENTA: 00112233 NOMBRE DEL CLIENTE: X
1 02-01-2026 02-01-2026 CARGO POR IMPUESTO 4X1.000 10.00 9,990.00
2 02-01-2026 02-01-2026 COMISION POR DOMICILIACION 100.00 9,890.00
3 02-01-2026 02-01-2026 IVA POR COMISION POR DOMICILIACION 19.00 9,871.00
4 03-01-2026 03-01-2026 CORRECCION IMPTO DECRETO 4.00 9,875.00
5 03-01-2026 03-01-2026 DEPOSITO 5,000.00 14,875.00
31-01-2026 31-01-2026 ABONO POR INTERESES DE CUENTA 1.00 14,876.00"""

BANCOLOMBIA = """ESTADO DE CUENTA
DESDE: 2025/12/31 HASTA: 2026/01/31
NÚMERO 12345678901
SALDO ANTERIOR $ 1,000.00 SALDO PROMEDIO $ 1
TOTAL ABONOS $ .96 CUENTAS X COBRAR $ .00
TOTAL CARGOS $ 500.00 RETEFUENTE $ .00
SALDO ACTUAL $ 500.96 RETEFUENTE $ .00
31/12 ABONO INTERESES AHORROS .96 1,000.96
2/01 CUOTA MANEJO TRJ DEB 01 26 -500.00 500.96
www.bancolombia.com"""

FIDU = """FIDUCUENTA FIDUCIARIA BANCOLOMBIA
EXTRACTO MENSUAL
Cuenta de Inversión: 123450640
Desde:20260101 Hasta: 20260131
20260109 RETIRO TRASLA 400,00 1,0220 590,00
20260109 RETEFTE 10,00 0,3125 590,00
SALDO ANTERIOR ADICIONES RETIROS
1.000,00 2,8983 0,00 400,00
REND. NETOS RETENCIÓN NUEVO SALDO
5,00 10,00 595,00 22,0900"""


def leer(t):
    p = [Pagina(1, tuple(t.splitlines()))]
    lector = catalogo.elegir(p)
    e = lector.interpretar(p)
    return lector.nombre, e, validacion.valido(validacion.validar(e))


@pytest.mark.parametrize("t,nombre,n", [(BBVA, "bbva", 6), (BANCOLOMBIA, "bancolombia", 2), (FIDU, "bancolombia", 3)])
def test_cuadra(t, nombre, n):
    lector, e, ok = leer(t)
    assert (lector, len(e.movimientos), ok) == (nombre, n, True)


def test_anio_al_cruzar_diciembre():
    assert [m.fecha.year for m in leer(BANCOLOMBIA)[1].movimientos] == [2025, 2026]


@pytest.mark.parametrize("t,quitar", [(BANCOLOMBIA, "2/01"), (FIDU, "20260109 RETEFTE")])
def test_renglon_perdido_no_pasa(t, quitar):
    assert not leer("\n".join(l for l in t.splitlines() if not l.startswith(quitar)))[2]


def test_bbva_renglon_perdido_se_rechaza():
    with pytest.raises(ExtractoIlegible):
        leer(BBVA.replace("3 02-01-2026", "x"))


def test_generico_no_se_valida_con_saldos_que_dedujo():
    t = "BANCO X\nPeriodo 01/01/2026 al 31/01/2026\n31/01/2026 INTERESES 276.00 1,234,567.89"
    nombre, e, ok = leer(t)
    assert nombre == "generico" and e.saldo_final == D("1234567.89") and not ok
