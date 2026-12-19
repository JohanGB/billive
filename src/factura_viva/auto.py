"""Pone todo al día sin preguntar nada: ``python -m factura_viva.auto``.

Lo ejecuta el Programador de tareas de Windows. Cada paso corre solo si cambió lo que lee:
1. tablas y tablero, si hay facturas, extractos, etiquetas o reglas nuevas;
2. extractos con clave de la carpeta de entrenamiento, si hay alguno sin abrir;
3. reentrenamiento, si el autor ya revisó todas las etiquetas y algo cambió desde la última vez.
El registro queda en ``data/entrenamiento/automatico.log``.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import datetime as dt
import hashlib
import json
import os
import sys
import traceback
from pathlib import Path
from typing import Callable

import yaml

from . import __version__, cli


def huella(raiz: Path, *rutas: str) -> str:
    """Cambia si se agrega, quita o modifica algún archivo (nombre, tamaño y fecha)."""
    h = hashlib.sha256(__version__.encode())
    for nombre in rutas:
        base = raiz / nombre
        for p in sorted([base] if base.is_file() else base.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                e = p.stat()
                h.update(f"{p.relative_to(raiz)}|{e.st_size}|{e.st_mtime_ns}".encode())
    return h.hexdigest()


def huella_extras(raiz: Path) -> str | None:
    """Los PDF de la carpeta de entrenamiento (sin abrir las carpetas excluidas), las plantillas y las claves disponibles."""
    from . import claves
    from .aprendizaje.corpus import archivos
    if not (raiz / "config" / "entrenamiento.yaml").exists():
        return None
    cfg = yaml.safe_load((raiz / "config" / "entrenamiento.yaml").read_text(encoding="utf-8"))
    pdf = [f"{p}|{p.stat().st_size}" for p in archivos(Path(cfg["fuente"]), cfg["excluir"], ".pdf")]
    r = claves.ruta()
    return hashlib.sha256("\n".join([huella(raiz, "src/factura_viva/extractos", "config"), str(r.stat().st_mtime_ns) if r.exists() else "", *pdf]).encode()).hexdigest()


def etiquetas_revisadas(raiz: Path) -> bool:
    if not (raiz / "config" / "entrenamiento.yaml").exists():
        return False
    cfg = yaml.safe_load((raiz / "config" / "entrenamiento.yaml").read_text(encoding="utf-8"))
    ruta = raiz / cfg["etiquetas"]
    if not ruta.exists():
        return False
    with open(ruta, newline="", encoding="utf-8-sig") as f:
        return all(r["origen"] == "autor" for r in csv.DictReader(f))


def _tablas(raiz: Path) -> bool:
    return cli.main(["--raiz", str(raiz), "--sin-preguntas"]) in (0, 3)     # 3 = hay pendientes, pero terminó


def _extractos(raiz: Path) -> bool:
    from .aprendizaje import abrir_extractos
    abrir_extractos.automatico(raiz)
    return True


def _entrenar(raiz: Path) -> bool:
    from .aprendizaje.entrenar import entrenar
    entrenar(raiz)
    return True


def ejecutar(raiz: Path, pasos: dict[str, tuple[Callable[[Path], bool], Callable[[], str | None]]] | None = None) -> int:
    """Corre cada paso cuya huella cambió. Un paso que falla no detiene los demás y se reintenta la próxima vez."""
    pasos = pasos or {
        "extras": (_extractos, lambda: huella_extras(raiz)),
        "entrenar": (_entrenar, lambda: huella(raiz, "data/etiquetas/etiquetas_extras.csv", "config/entrenamiento.yaml",
                                               "config/puc_categorias.yaml") if etiquetas_revisadas(raiz) else None),
        "tablas": (_tablas, lambda: huella(raiz, "data/raw", "data/etiquetas", "config", "models/entrenados",
                                           "src/factura_viva")),
    }
    ruta = raiz / "data" / "entrenamiento" / "auto_estado.json"
    estado = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}
    fallas = 0
    for nombre, (hacer, medir) in pasos.items():
        marca = medir()
        if marca is None or estado.get(nombre) == marca:
            print(f"[{nombre}] {'en espera (falta configurar el entrenamiento o revisar etiquetas)' if marca is None else 'sin cambios'}")
            continue
        print(f"[{nombre}] hay cambios: ejecutando")
        try:
            bien = hacer(raiz)
        except Exception:  # noqa: BLE001 - queda en el registro y se sigue con el resto
            traceback.print_exc(file=sys.stdout)
            bien = False
        if bien:
            estado[nombre] = medir()
            ruta.parent.mkdir(parents=True, exist_ok=True)
            ruta.write_text(json.dumps(estado, indent=2), encoding="utf-8")
        else:
            fallas += 1
            print(f"[{nombre}] FALLÓ: se intentará de nuevo la próxima vez")
    return 1 if fallas else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--raiz", default=".")
    raiz = Path(ap.parse_args(argv).raiz).resolve()
    if not (raiz / "config" / "conciliacion.yaml").exists():
        return 2
    os.chdir(raiz)
    registro = raiz / "data" / "entrenamiento" / "automatico.log"
    registro.parent.mkdir(parents=True, exist_ok=True)
    modo = "w" if registro.exists() and registro.stat().st_size > 1_000_000 else "a"
    with open(registro, modo, encoding="utf-8", buffering=1) as f, contextlib.redirect_stdout(f), contextlib.redirect_stderr(f):
        print(f"\n=== {dt.datetime.now():%Y-%m-%d %H:%M} ===")
        codigo = ejecutar(raiz)
        print(f"fin, código {codigo}")
    return codigo


if __name__ == "__main__":
    raise SystemExit(main())
