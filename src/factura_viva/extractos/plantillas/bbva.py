"""BBVA Colombia — extracto de cuenta de ahorros.

Formato validado con cuatro extractos reales de diciembre de 2025 a marzo de 2026:
``101 02-01-2026 02-01-2026 CARGO POR IMPUESTO 4X1.000 10.00 9,990.00`` (número, fecha de
operación, fecha valor, descripción, valor, saldo). El valor no trae signo: se deduce del saldo. El
resumen imprime cantidad y total de IVA, 4 por mil, abonos, cargos, intereses y retenciones.
"""
from __future__ import annotations

import datetime as dt
import re

from ..base import Extracto, ExtractoIlegible, Movimiento, Pagina
from ..util import enmascarar, monto, plano, texto

N = r"-?[\d,]+\.\d{2}"
D = r"(\d{2})-(\d{2})-(\d{4})"
RE_PERIODO = re.compile(rf"DESDE: {D} HASTA: {D}")
RE_MOV = re.compile(rf"^(?:\d+ )?{D} {D} (.+?) ({N}) ({N})$")
RUBROS = {"iva": r"- IVA", "gmf": r"- 4 POR MIL", "abono": r"\+ ABONOS", "cargo": r"^- CARGOS",
          "interes": r"\+ INTERESES RECIBIDOS", "retencion": r"- RETENCIONES"}


def _fecha(d: str, m: str, a: str) -> dt.date:
    return dt.date(int(a), int(m), int(d))


def _tipo_y_clase(descripcion: str, entra: bool) -> tuple[str, str]:
    d = plano(descripcion)
    if "impto decreto" in d:                 # devolución del 4x1000: el banco la resta de ese rubro
        return "gmf", "impuesto"
    if entra:
        return ("interes", "rendimiento") if "abono por intereses" in d else ("abono", "ingreso")
    if "impuesto 4x1.000" in d:
        return "gmf", "impuesto"
    if d.startswith("iva "):
        return "iva", "otro"
    if d.startswith("rete"):
        return "retencion", "impuesto"
    if "cuota de manejo" in d:
        return "cargo", "cuota_manejo"
    for clave, clase in (("compra", "compra"), ("retiro", "retiro"), ("pago", "transferencia")):
        if d.startswith(clave):
            return "cargo", clase
    return "cargo", "otro"


class LectorBBVA:
    nombre = "bbva"
    banco = "BBVA"
    producto = "cuenta"

    def reconoce(self, paginas: list[Pagina]) -> bool:
        t = plano(texto(paginas))
        return "saldo cierre mes anterior" in t and "4 por mil" in t

    def interpretar(self, paginas: list[Pagina]) -> Extracto:
        todo = texto(paginas)
        m = RE_PERIODO.search(todo)
        ini = re.search(rf"SALDO CIERRE MES ANTERIOR ({N})", todo)
        fin = re.search(rf"SALDO FINAL ({N})", todo)
        if not (m and ini and fin):
            raise ExtractoIlegible("BBVA: no se encontró el periodo o los saldos")
        resumen, cantidades = {}, {}
        for rubro, patron in RUBROS.items():
            r = re.search(rf"{patron} (?:(\d+) )?({N})", todo, re.M)
            if not r:
                raise ExtractoIlegible(f"BBVA: no se encontró el total de '{rubro}'")
            resumen[f"total_{rubro}"] = monto(r[2])
            cantidades[rubro] = int(r[1] or 0)
        movimientos: list[Movimiento] = []
        previo = monto(ini[1])
        for pag in paginas:
            for n, linea in enumerate(pag.lineas, start=1):
                mm = RE_MOV.match(linea.strip())
                if not mm:
                    continue
                saldo = monto(mm[9])
                valor = saldo - previo
                if abs(valor) != monto(mm[8]):
                    raise ExtractoIlegible(f"BBVA: el renglón {n} de la página {pag.numero} no cuadra con su saldo")
                tipo, clase = _tipo_y_clase(mm[7], valor > 0)
                movimientos.append(Movimiento(
                    fecha=_fecha(*mm.group(4, 5, 6)), descripcion=mm[7], valor=valor, saldo=saldo, tipo=tipo, clase=clase,
                    pagina=pag.numero, renglon=n, texto_original=linea.strip()))
                previo = saldo
        gmf = resumen.pop("total_gmf")           # neto de correcciones: se compara con signo
        resumen["deducido_gmf"] = gmf
        cuenta = re.search(r"N[ÚU]MERO DE CUENTA: (\S+)", todo)
        propios = [(f"Cantidad impresa de '{r}' = movimientos leídos", monto(str(c)),
                    monto(str(sum(x.tipo == r for x in movimientos)))) for r, c in cantidades.items() if c]
        propios.append(("Total impreso de '4 por mil' = cargos menos correcciones", gmf,
                        -sum((x.valor for x in movimientos if x.tipo == "gmf"), monto("0.00"))))
        return Extracto(
            banco=self.banco, producto=self.producto, lector=self.nombre,
            periodo_desde=_fecha(*m.group(1, 2, 3)), periodo_hasta=_fecha(*m.group(4, 5, 6)),
            saldo_inicial=monto(ini[1]), saldo_final=monto(fin[1]), movimientos=movimientos,
            numero_enmascarado=enmascarar(cuenta[1] if cuenta else ""), resumen=resumen, chequeos_propios=propios,
            notas=["signo de cada movimiento deducido del saldo impreso en el renglón"])


LECTOR = LectorBBVA()
