"""Exporta el gasto real de los extractos a un CSV que MyCents sabe importar.

Una fila por movimiento que cuenta como gasto. La suma de la columna ``total`` es, por
construcción, el gasto real del resumen: no se agrega ni se pierde un peso. Si el
movimiento pagó una o varias facturas, el lugar y la categoría salen de ellas; si no,
el lugar es el texto del banco y la categoría queda vacía (no se adivina).

Las facturas sin pago encontrado no se exportan: pueden ser un gasto que ya está en el
extracto con otro valor (una propina, por ejemplo) y se contaría dos veces.

``referencia`` identifica el movimiento sin revelar datos: MyCents la guarda para no
importar dos veces lo mismo. No depende del archivo PDF ni del orden de los extractos.
"""
from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from decimal import Decimal

from . import categorias
from .extractos.base import NO_ES_GASTO
from .extractos.util import enmascarar_texto

COLUMNAS = ["fecha", "lugar", "categoria", "total", "nota", "referencia"]


def filas(res) -> list[dict]:
    """``res`` es el ``Resultado`` de ``pipeline.procesar``."""
    facturas = {f.cufe: f for f in res.facturas}
    pagadas: dict[int, list] = defaultdict(list)
    for c in res.cruces:
        if c.estado == "conciliada" and c.indice_movimiento is not None:
            pagadas[id(res.movimientos_cruce[c.indice_movimiento][1])].append(facturas[c.cufe])
    gasto: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for l in res.lineas:
        gasto[l["cufe"]][l["categoria"]] += l["gasto"]

    salida, vistos = [], Counter()
    for x in res.extractos:
        if not x.valido:
            continue
        e = x.extracto
        cuenta = f"{e.banco} {e.numero_enmascarado}".strip()
        for m in e.movimientos:
            if m.valor >= 0 or m.clase in NO_ES_GASTO:
                continue
            huella = f"{e.banco}|{e.producto}|{e.numero_enmascarado}|{m.fecha.isoformat()}|{m.descripcion}|{m.valor:.2f}"
            vistos[huella] += 1            # dos compras idénticas el mismo día son dos gastos
            suyas = pagadas.get(id(m), [])
            total_cat: dict[str, Decimal] = defaultdict(Decimal)
            for f in suyas:
                for cat, valor in gasto[f.cufe].items():
                    total_cat[cat] += valor
            categoria = max(total_cat, key=lambda k: total_cat[k]) if total_cat else ""
            numeros = ", ".join(f.numero for f in suyas)
            salida.append({
                "fecha": m.fecha.isoformat(),
                "lugar": suyas[0].emisor_nombre if suyas else enmascarar_texto(m.descripcion),
                "categoria": "" if categoria == categorias.SIN_CATEGORIA else categoria,
                "total": f"{-m.valor:.2f}",
                "nota": cuenta + (f" · factura {numeros}" if numeros else ""),
                "referencia": "billive:" + hashlib.sha256(f"{huella}|{vistos[huella]}".encode()).hexdigest()[:20],
            })
    return sorted(salida, key=lambda r: (r["fecha"], r["referencia"]))
