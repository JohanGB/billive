"""Abre los extractos con clave de la carpeta de entrenamiento: ``python -m factura_viva.aprendizaje.abrir_extractos``.

Usa la clave guardada de cada carpeta (``claves`` en ``config/entrenamiento.yaml``) y pide por teclado
solo las que falten. Deja el
texto en ``data/entrenamiento/extractos_texto.json`` (fuera de git), con los números de 7 o más
dígitos reducidos a los últimos 4. No modifica los PDF ni toca las cifras del autor.
"""
from __future__ import annotations

import csv
import getpass
import json
import re
import sys
from pathlib import Path
from typing import Callable

import yaml

from .. import claves, costos_bancarios
from ..extractos import catalogo, validacion
from ..extractos.pdf import ClaveIncorrecta, ClaveRequerida, leer_paginas
from ..facturas.lector import sha256_archivo
from .corpus import archivos


def enmascarar(texto: str) -> str:
    return re.sub(r"\d{7,}", lambda m: "····" + m.group()[-4:], texto)


def abrir(rutas: list[Path], pedir: Callable[[str], str | None], leer=leer_paginas, decir=print) -> dict[Path, list]:
    """Pide claves hasta abrir todo o recibir una vacía (omite ese archivo)."""
    abiertos, pendientes = {}, list(rutas)
    while pendientes:
        clave = pedir(pendientes[0].name)
        if not clave:
            pendientes.pop(0)
            continue
        quedan = []
        for r in pendientes:
            try:
                abiertos[r] = leer(r, clave)
            except ClaveIncorrecta:
                quedan.append(r)
        decir(f"  la clave abrió {len(pendientes) - len(quedan)}; faltan {len(quedan)}")
        pendientes = quedan
    return abiertos


def _con_clave(ruta: Path) -> bool:
    try:
        leer_paginas(ruta)
    except ClaveRequerida:
        return True
    except Exception:  # noqa: BLE001 - dañado: no es asunto de claves
        return False
    return False


def _con_clave_en_extras(raiz: Path, cfg: dict) -> list[Path]:
    fuente = Path(cfg["fuente"])
    cache = raiz / "data" / "entrenamiento" / "pdf_leidos.json"
    previo = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    return [r for r in archivos(fuente, cfg["excluir"], ".pdf")
            if (previo[h]["estado"] == "con_clave" if (h := sha256_archivo(r)) in previo else _con_clave(r))]


def _registrar(abiertos: dict[Path, list], fuente: Path, salida: dict) -> list[tuple]:
    """Anota el texto y devuelve los movimientos de los extractos que cuadran, para sus costos bancarios."""
    movimientos = []
    for r, paginas in abiertos.items():
        try:
            e = catalogo.elegir(paginas).interpretar(paginas)
            cuadra = validacion.valido(validacion.validar(e))
            estado = "saldos cuadran" if cuadra else "saldos no cuadran: falta plantilla"
            if cuadra:
                cuenta = f"{r.relative_to(fuente).parts[0]} {e.banco} {e.numero_enmascarado}"
                movimientos += [(cuenta, m.fecha.strftime("%Y-%m"), m.descripcion, m.valor) for m in e.movimientos]
        except Exception as ex:  # noqa: BLE001 - un banco sin plantilla no detiene el resto
            estado = f"falta plantilla ({type(ex).__name__})"
        print(f"  {r.name}: {estado}")
        salida[r.relative_to(fuente).as_posix()] = {"estado": estado,
                                                    "paginas": [[enmascarar(x) for x in p.lineas] for p in paginas]}
    return movimientos


def automatico(raiz: Path, preguntar: bool = False) -> int:
    """Abre lo pendiente con la clave guardada de cada carpeta; si se puede, pregunta por el resto."""
    cfg = yaml.safe_load((raiz / "config" / "entrenamiento.yaml").read_text(encoding="utf-8"))
    fuente = Path(cfg["fuente"])
    destino = raiz / "data" / "entrenamiento" / "extractos_texto.json"
    salida = json.loads(destino.read_text(encoding="utf-8")) if destino.exists() else {}
    rutas = _con_clave_en_extras(raiz, cfg)
    print(f"{len(rutas)} extractos con clave")
    abiertos: dict[Path, list] = {}
    for carpeta, nombre in (cfg.get("claves") or {}).items():
        suyas = [r for r in rutas if r.relative_to(fuente).parts[0] == carpeta]
        clave = claves.obtener(nombre)
        if suyas and clave:                       # una sola clave por carpeta: no se prueban las de otra empresa
            respuestas = iter([clave])
            abiertos |= abrir(suyas, lambda _: next(respuestas, None))
    if preguntar and (faltan := [r for r in rutas if r not in abiertos]):
        print("Escriba una clave; se prueba en todos los que faltan. Enter omite el archivo mostrado.")
        abiertos |= abrir(faltan, lambda n: getpass.getpass(f"  Clave de {n} (no se ve): "))
    if abiertos:
        rubros = costos_bancarios.cargar_rubros(
            yaml.safe_load((raiz / "config" / "costos_bancarios.yaml").read_text(encoding="utf-8")))
        costos = costos_bancarios.resumir(rubros, _registrar(abiertos, fuente, salida))
        with open(destino.with_name("costos_extras.csv"), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, ["cuenta", "mes", "rubro", "movimientos", "costo"])
            w.writeheader()
            w.writerows(costos)
        destino.write_text(json.dumps(salida, ensure_ascii=False), encoding="utf-8")
    print(f"{len(abiertos)} de {len(rutas)} abiertos")
    return len(rutas) - len(abiertos)


def main() -> int:
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    return 1 if automatico(Path.cwd(), preguntar=sys.stdin.isatty()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
