"""Bancolombia — estado de cuenta (ahorros y corriente) y Fiducuenta.

Formato validado con 12 extractos reales de diciembre de 2025 a febrero de 2026:
- Cuentas: ``13/02 IMPTO GOBIERNO 4X1000 -40.00 12,345.00``; el valor trae su signo, los centavos
  pueden ir sin cero (``.96``) y el resumen imprime saldo anterior, abonos, cargos y saldo actual.
- Fiducuenta: ``20260105 ADICION 100.000,00 2,50 300.000,00``; el rendimiento del mes solo aparece en
  el resumen, así que se agrega como un movimiento del último día.
"""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal

from ..base import Extracto, ExtractoIlegible, Movimiento, Pagina
from ..util import enmascarar, monto, plano, texto

N = r"-?[\d,]*\.\d{2}"                      # 1,234.56  -1,234.56  .96
RE_PERIODO = re.compile(r"DESDE: (\d{4})/(\d\d)/(\d\d) HASTA: (\d{4})/(\d\d)/(\d\d)")
RE_MOV = re.compile(rf"^(\d{{1,2}})/(\d{{1,2}}) (.+?) ({N}) ({N})$")
F = r"-?[\d.]+,\d+"                         # 1.234,56
RE_FIDU = re.compile(rf"^(\d{{4}})(\d\d)(\d\d) (.+?) ({F}) ({F}) ({F})$")


def _americano(t: str) -> Decimal:
    return Decimal(t.replace(",", ""))


def _clase(descripcion: str, entra: bool) -> str:
    d = plano(descripcion)
    if "4x1000" in d:
        return "impuesto"
    if "cuota manejo" in d:
        return "cuota_manejo"
    if entra:
        return "rendimiento" if "intereses" in d else "ingreso"
    for clave, clase in (("retiro", "retiro"), ("compra", "compra"), ("transf", "transferencia"), ("pago", "transferencia")):
        if clave in d:
            return clase
    return "otro"


class LectorBancolombia:
    nombre = "bancolombia"
    banco = "Bancolombia"
    producto = "cuenta"

    def reconoce(self, paginas: list[Pagina]) -> bool:
        t = plano(texto(paginas))
        if "fiducuenta" in t and "extracto mensual" in t:
            return True
        return "bancolombia" in t.replace(" ", "") and "estado de cuenta" in t and "saldo anterior $" in t

    def interpretar(self, paginas: list[Pagina]) -> Extracto:
        todo = texto(paginas)
        return self._fiducuenta(paginas, todo) if "fiducuenta" in plano(todo) else self._cuenta(paginas, todo)

    def _cuenta(self, paginas: list[Pagina], todo: str) -> Extracto:
        m = RE_PERIODO.search(todo)
        if not m:
            raise ExtractoIlegible("Bancolombia: no se encontró el periodo")
        v = [int(x) for x in m.groups()]
        desde, hasta = dt.date(*v[:3]), dt.date(*v[3:])

        def del_resumen(nombre: str) -> Decimal:
            r = re.search(rf"{nombre} \$ ({N})", todo)
            if not r:
                raise ExtractoIlegible(f"Bancolombia: no se encontró '{nombre}'")
            return _americano(r[1])

        movimientos = []
        for pag in paginas:
            for n, linea in enumerate(pag.lineas, start=1):
                mm = RE_MOV.match(linea.strip())
                if not mm:
                    continue
                mes_n, valor = int(mm[2]), _americano(mm[4])
                anio = desde.year if desde.year != hasta.year and mes_n >= desde.month else hasta.year
                movimientos.append(Movimiento(
                    fecha=dt.date(anio, mes_n, int(mm[1])), descripcion=" ".join(mm[3].split()), valor=valor,
                    saldo=_americano(mm[5]), tipo="abono" if valor > 0 else "cargo", clase=_clase(mm[3], valor > 0),
                    pagina=pag.numero, renglon=n, texto_original=linea.strip()))
        numero = re.search(r"N[ÚU]MERO (\S+)", todo)
        return Extracto(
            banco=self.banco, producto=self.producto, lector=self.nombre, periodo_desde=desde, periodo_hasta=hasta,
            saldo_inicial=del_resumen("SALDO ANTERIOR"), saldo_final=del_resumen("SALDO ACTUAL"),
            movimientos=movimientos, numero_enmascarado=enmascarar(numero[1] if numero else ""),
            resumen={"total_abono": del_resumen("TOTAL ABONOS"), "total_cargo": del_resumen("TOTAL CARGOS")})

    def _fiducuenta(self, paginas: list[Pagina], todo: str) -> Extracto:
        m = re.search(r"Desde:\s*(\d{8})\s*Hasta:\s*(\d{8})", todo)
        s = re.search(rf"^({F}) {F} ({F}) ({F})$", todo, re.M)
        r = re.search(rf"^({F}) ({F}) ({F}) {F}$", todo[s.end():], re.M) if s else None
        if not (m and s and r):
            raise ExtractoIlegible("Fiducuenta: no se encontró el periodo o el resumen")
        desde, hasta = (dt.datetime.strptime(x, "%Y%m%d").date() for x in m.groups())
        anterior, adiciones, retiros = (monto(x) for x in s.groups())
        rendimiento, retencion, nuevo = (monto(x) for x in r.groups())
        movimientos = []
        for pag in paginas:
            for n, linea in enumerate(pag.lineas, start=1):
                mm = RE_FIDU.match(linea.strip())
                if not mm:
                    continue
                entra, rete = "adicion" in plano(mm[4]), plano(mm[4]).startswith("rete")
                valor = abs(monto(mm[5])) * (1 if entra else -1)
                movimientos.append(Movimiento(
                    fecha=dt.date(int(mm[1]), int(mm[2]), int(mm[3])), descripcion=mm[4], valor=valor,
                    tipo="adicion" if entra else "retencion" if rete else "retiro",
                    clase="ingreso" if entra else "impuesto" if rete else "retiro",
                    pagina=pag.numero, renglon=n, texto_original=linea.strip()))
        if rendimiento:
            movimientos.append(Movimiento(fecha=hasta, descripcion="Rendimientos netos", valor=rendimiento, tipo="rendimiento",
                                          clase="rendimiento", pagina=1, texto_original="resumen del extracto"))
        cuenta = re.search(r"Cuenta de Inversi[óo]n:\s*(\S+)", todo)
        return Extracto(
            banco=self.banco, producto=self.producto, lector=self.nombre, periodo_desde=desde, periodo_hasta=hasta,
            saldo_inicial=anterior, saldo_final=nuevo, movimientos=movimientos,
            numero_enmascarado=enmascarar(cuenta[1] if cuenta else ""),
            resumen={"total_adicion": adiciones, "total_retiro": abs(retiros), "total_retencion": retencion,
                     "total_rendimiento": abs(rendimiento)},
            notas=["rendimientos tomados del resumen: el banco no los lista como movimientos"])


LECTOR = LectorBancolombia()
