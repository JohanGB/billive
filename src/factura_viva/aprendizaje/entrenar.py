"""Entrena y evalúa el categorizador: ``python -m factura_viva.aprendizaje.entrenar``.

Reglas de la evaluación:
- la prueba son las facturas desde ``prueba_desde`` y se mira una sola vez;
- modelo, orden de la cascada y umbral se eligen con validación cruzada dentro del
  entrenamiento, agrupada por texto (el mismo producto nunca está a ambos lados);
- se compara contra las reglas v0.2 congeladas y contra "lo que siempre vende ese emisor";
- solo se aprueba si supera a la mejor línea base y el intervalo de la diferencia no toca 0.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import yaml

from .. import __version__, categorias
from ..facturas.lector import sha256_archivo
from . import corpus, modelo
from .corpus import Ejemplo, normalizar


def emisor_mayoritario(entreno: list[Ejemplo], prueba: list[Ejemplo]) -> list[str]:
    """Línea base: la categoría más frecuente del emisor; si es nuevo, la más frecuente en general."""
    por_nit: dict[str, Counter] = defaultdict(Counter)
    for e in entreno:
        por_nit[e.emisor_nit][e.categoria] += 1
    general = Counter(e.categoria for e in entreno).most_common(1)[0][0]
    return [por_nit[e.emisor_nit].most_common(1)[0][0] if e.emisor_nit in por_nit else general for e in prueba]


def con_reglas(reglas, ejemplos: list[Ejemplo]) -> list[str]:
    return [categorias.clasificar(reglas, e.descripcion, e.emisor_nombre, e.emisor_nit, "")[0] for e in ejemplos]


def cascada(reglas, ejemplos: list[Ejemplo], prediccion: list[tuple[str, float]], umbral: float, orden: str) -> list[str]:
    salida = []
    for e, (cat, p) in zip(ejemplos, prediccion):
        resp = (cat, p) if p >= umbral else None
        salida.append(categorias.decidir(reglas, lambda *_: resp, e.descripcion, e.emisor_nombre,
                                         e.emisor_nit, "", orden)[0])
    return salida


def nota(reales: list[str], predichas: list[str]) -> dict:
    """Exactitud y F1 macro sobre las categorías que existen en ``reales``."""
    f1 = categorias.evaluar(reales, predichas)
    return {"n": len(reales), "exactitud": sum(a == b for a, b in zip(reales, predichas)) / len(reales),
            "f1_macro": sum(f1[c]["f1"] for c in set(reales)) / len(set(reales)),
            "cobertura": sum(p != categorias.SIN_CATEGORIA for p in predichas) / len(predichas)}


def umbral_para(reales, pred, objetivo: float) -> float:
    """El umbral más bajo desde el cual la precisión de lo respondido cumple el objetivo."""
    elegido = 0.95
    for u in [x / 100 for x in range(95, 24, -5)]:
        resp = [(r, c) for r, (c, p) in zip(reales, pred) if p >= u]
        if not resp:
            continue
        if sum(r == c for r, c in resp) / len(resp) < objetivo:
            break
        elegido = u
    return elegido


def intervalo_diferencia(reales, a, b, semilla: int, n: int = 4000) -> tuple[float, float]:
    """Bootstrap pareado (95 %) de exactitud(a) − exactitud(b)."""
    import numpy as np

    d = np.array([(x == r) - (y == r) for r, x, y in zip(reales, a, b)], dtype=float)
    m = np.random.default_rng(semilla).choice(d, size=(n, len(d))).mean(axis=1)
    return float(np.quantile(m, 0.025)), float(np.quantile(m, 0.975))


def _probar(tuberia, xs) -> list[tuple[str, float]]:
    p = tuberia.predict_proba(xs)
    return [(str(tuberia.classes_[f.argmax()]), float(f.max())) for f in p]


def preparar(raiz: Path, cfg: dict, decir=print) -> tuple[list[Ejemplo], dict]:
    fuente = Path(cfg["fuente"])
    if not fuente.exists():
        raise FileNotFoundError(f"no existe la carpeta de entrenamiento {fuente}")
    mapa = yaml.safe_load((raiz / "config" / "puc_categorias.yaml").read_text(encoding="utf-8"))["cuentas"]
    ejemplos, usados = [], []
    for libro in cfg["libros"]:
        ruta = fuente / libro["archivo"]
        nuevos = corpus.leer_libro(ruta, libro["empresa"], mapa)
        usados.append({"archivo": libro["archivo"], "sha256": sha256_archivo(ruta), "ejemplos": len(nuevos)})
        ejemplos += nuevos
        decir(f"  {libro['empresa']}: {len(nuevos)} renglones de gasto con categoría")
    facturas, cuenta = corpus.leer_pdfs(corpus.archivos(fuente, cfg["excluir"], ".pdf"),
                                        raiz / "data" / "entrenamiento" / "pdf_leidos.json")
    ruta_et = raiz / cfg["etiquetas"]
    de_pdf, sin_et = corpus.ejemplos_pdf(facturas, corpus.leer_etiquetas(ruta_et))
    usados.append({"archivo": cfg["etiquetas"], "sha256": sha256_archivo(ruta_et), "ejemplos": len(de_pdf)})
    decir(f"  PDF: {dict(cuenta)}; {len(de_pdf)} líneas etiquetadas, {sin_et} sin etiqueta")
    return ejemplos + de_pdf, {"archivos": usados, "pdf": dict(cuenta), "lineas_sin_etiqueta": sin_et}


def entrenar(raiz: Path, decir=print) -> dict:
    import numpy as np
    import sklearn
    from sklearn.base import clone
    from sklearn.model_selection import StratifiedGroupKFold

    cfg = yaml.safe_load((raiz / "config" / "entrenamiento.yaml").read_text(encoding="utf-8"))
    reglas = categorias.cargar_reglas(yaml.safe_load(
        (raiz / "models" / "categorias_v0.2_linea_base.yaml").read_text(encoding="utf-8")))
    semilla, corte = cfg["semilla"], cfg["prueba_desde"]

    decir("1/4 Datos")
    todos, procedencia = preparar(raiz, cfg, decir)
    entreno = corpus.distintos([e for e in todos if e.fecha < corte])
    prueba = corpus.distintos([e for e in todos if e.fecha >= corte and e.origen == "factura_pdf"])
    conteo = Counter(e.categoria for e in entreno)
    raras = sorted(c for c, n in conteo.items() if n < cfg["minimo_por_categoria"])
    entreno = [e for e in entreno if e.categoria not in raras]
    decir(f"  {len(entreno)} textos distintos para entrenar, {len(prueba)} para probar; fuera por escasas: {raras}")

    decir("2/4 Validación cruzada")
    xs, ys = modelo.entradas(entreno), [e.categoria for e in entreno]
    grupos = [normalizar(e.descripcion) for e in entreno]
    partes = list(StratifiedGroupKFold(cfg["pliegues"], shuffle=True, random_state=semilla).split(xs, ys, grupos))
    cv: dict = {"reglas_v0.2": nota(ys, con_reglas(reglas, entreno))}
    base = [""] * len(ys)
    for tr, va in partes:
        for i, p in zip(va, emisor_mayoritario([entreno[i] for i in tr], [entreno[i] for i in va])):
            base[i] = p
    cv["emisor_mayoritario"] = nota(ys, base)
    fuera: dict[str, list] = {}
    for nombre, tub in modelo.candidatos(semilla).items():
        t0 = time.perf_counter()
        pred: list = [None] * len(ys)
        for tr, va in partes:
            m = clone(tub).fit([xs[i] for i in tr], [ys[i] for i in tr])
            for i, p in zip(va, _probar(m, [xs[i] for i in va])):
                pred[i] = p
        fuera[nombre] = pred
        cv[nombre] = nota(ys, [c for c, _ in pred]) | {"segundos": round(time.perf_counter() - t0, 1)}
    for k, v in cv.items():
        decir(f"  {k:20s} exactitud {v['exactitud']:.3f}  F1 macro {v['f1_macro']:.3f}")
    elegido = max(fuera, key=lambda k: cv[k]["f1_macro"])
    umbral = umbral_para(ys, fuera[elegido], cfg["precision_objetivo"])
    ordenes = {o: nota(ys, cascada(reglas, entreno, fuera[elegido], umbral, o)) for o in categorias.ORDENES}
    orden = max(ordenes, key=lambda o: ordenes[o]["f1_macro"])
    cv |= {f"cascada:{o}": n for o, n in ordenes.items()}
    decir(f"  elegido: {elegido}, umbral {umbral}, cascada '{orden}'")

    decir("3/4 Prueba (una sola vez)")
    tub = clone(modelo.candidatos(semilla)[elegido]).fit(xs, ys)
    reales, pred = [e.categoria for e in prueba], _probar(tub, modelo.entradas(prueba))
    respuestas = {
        "reglas_v0.2": con_reglas(reglas, prueba),
        "emisor_mayoritario": emisor_mayoritario(entreno, prueba),
        "modelo_solo": [c for c, _ in pred],
        "cascada": cascada(reglas, prueba, pred, umbral, orden),
    }
    vistos = {(e.emisor_nit, normalizar(e.descripcion)) for e in entreno}
    nits = {e.emisor_nit for e in entreno}
    cortes = {"todo": list(range(len(prueba))),
              "texto_nuevo": [i for i, e in enumerate(prueba) if (e.emisor_nit, normalizar(e.descripcion)) not in vistos],
              "emisor_nuevo": [i for i, e in enumerate(prueba) if e.emisor_nit not in nits]}
    resultados = {c: {k: nota([reales[i] for i in idx], [r[i] for i in idx]) for k, r in respuestas.items()}
                  for c, idx in cortes.items() if idx}
    for c, r in resultados.items():
        for k, v in r.items():
            decir(f"  {c:13s} {k:20s} n={v['n']:3d}  exactitud {v['exactitud']:.3f}  F1 macro {v['f1_macro']:.3f}  "
                  f"cobertura {v['cobertura']:.2f}")
    mejor = max(("reglas_v0.2", "emisor_mayoritario"), key=lambda k: resultados["todo"][k]["exactitud"])
    ic = intervalo_diferencia(reales, respuestas["cascada"], respuestas[mejor], semilla)
    aprobado = (ic[0] > 0 and resultados["todo"]["cascada"]["f1_macro"] > resultados["todo"][mejor]["f1_macro"])
    respondidas = [(r, c) for r, (c, p) in zip(reales, pred) if p >= umbral]
    precision = sum(r == c for r, c in respondidas) / len(respondidas) if respondidas else 0.0
    decir(f"  cascada − {mejor}: IC 95 % [{ic[0]:+.3f}, {ic[1]:+.3f}]; precisión del modelo cuando responde "
          f"{precision:.3f} ({len(respondidas)} de {len(reales)}) -> {'APROBADO' if aprobado else 'NO aprobado'}")

    decir("4/4 Modelo final (reentrenado con todo)")
    final = corpus.distintos(todos)
    n_final = Counter(e.categoria for e in final)
    final = [e for e in final if n_final[e.categoria] >= cfg["minimo_por_categoria"]]
    tub = clone(modelo.candidatos(semilla)[elegido]).fit(modelo.entradas(final), [e.categoria for e in final])
    ficha = {
        "version": f"{__version__}-{dt.date.today():%Y%m%d}", "aprobado": aprobado, "modelo": elegido,
        "umbral": umbral, "orden": orden, "sklearn": sklearn.__version__, "semilla": semilla,
        "prueba_desde": str(corte), "ejemplos_entreno": len(entreno), "ejemplos_prueba": len(prueba),
        "ejemplos_final": len(final), "categorias": dict(Counter(e.categoria for e in final).most_common()),
        "categorias_escasas": raras, "etiquetas": dict(Counter(e.etiqueta for e in final)),
        "validacion_cruzada": cv, "prueba": resultados, "precision_respondidas": precision,
        "respondidas": len(respondidas), "diferencia_ic95": ic, "linea_base": mejor,
        "f1_por_categoria": categorias.evaluar(reales, respuestas["cascada"]), "procedencia": procedencia,
    }
    modelo.guardar(modelo.Categorizador(tub, umbral, ficha["version"], orden, aprobado), raiz / "models" / "entrenados", ficha)

    ruta = raiz / "data" / "entrenamiento" / "errores_prueba.csv"
    with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["descripcion", "emisor", "etiqueta", "cascada", "modelo", "confianza"])
        for e, c, (m, p) in zip(prueba, respuestas["cascada"], pred):
            if c != e.categoria:
                w.writerow([e.descripcion, e.emisor_nombre, e.categoria, c, m, f"{p:.2f}"])
    return ficha


def main(argv: list[str] | None = None) -> int:
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--raiz", default=".", help="carpeta del proyecto")
    ficha = entrenar(Path(ap.parse_args(argv).raiz).resolve())
    return 0 if ficha["aprobado"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
