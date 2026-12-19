"""Cuánto cuesta tener la cuenta: 4x1000, comisiones, su IVA, cuota de manejo y retenciones.

Reproduce el trabajo de las hojas mensuales de bancos (una columna por rubro y un
consolidado), pero a partir del texto de cada renglón del extracto. Los rubros y sus
patrones están en ``config/costos_bancarios.yaml``.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable

from .extractos.util import plano


@dataclass(frozen=True)
class Rubro:
    ident: str
    nombre: str
    patron: re.Pattern


def cargar_rubros(cfg: dict) -> list[Rubro]:
    return [Rubro(r["id"], r["nombre"], re.compile(r["patron"])) for r in cfg.get("rubros", [])]


def rubro(rubros: list[Rubro], descripcion: str) -> Rubro | None:
    t = plano(descripcion)
    return next((r for r in rubros if r.patron.search(t)), None)


def resumir(rubros: list[Rubro], movimientos: Iterable[tuple[str, str, str, Decimal]]) -> list[dict]:
    """Suma por cuenta, mes y rubro. Entra (cuenta, mes, descripción, valor con signo)."""
    suma: dict[tuple[str, str, str], list] = defaultdict(lambda: [0, Decimal(0)])
    for cuenta, mes, descripcion, valor in movimientos:
        r = rubro(rubros, descripcion)
        if r is None:
            continue
        celda = suma[(cuenta, mes, r.nombre)]
        celda[0] += 1
        celda[1] -= valor            # sale plata = costo positivo; un reverso resta
    return [{"cuenta": c, "mes": m, "rubro": n, "movimientos": k, "costo": v}
            for (c, m, n), (k, v) in sorted(suma.items())]
