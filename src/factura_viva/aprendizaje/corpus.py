"""Arma los ejemplos de entrenamiento desde una carpeta de documentos (solo lectura).

Dos fuentes:

- **Libros auxiliares de Siigo**: cada renglón de gasto trae la cuenta PUC que eligió un
  contador. ``config/puc_categorias.yaml`` la traduce a categoría.
- **Facturas en PDF**: dan el producto exacto; su categoría sale del archivo de etiquetas.

Nada de aquí entra a ``data/raw`` ni a las cifras del autor.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import re
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from ..extractos.util import plano
from ..facturas.lector import sha256_archivo


@dataclass(frozen=True)
class Ejemplo:
    descripcion: str
    emisor_nit: str
    emisor_nombre: str
    categoria: str
    fecha: dt.date
    origen: str          # libro:<empresa> | factura_pdf
    etiqueta: str        # quién puso la categoría: contador | claude_pendiente_revision | autor


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes, sin números ni meses: "Tarifa del 2026-01-14" = "Tarifa del 2026-03-07"."""
    t = re.sub(r"[^a-z]+", " ", plano(texto))
    t = re.sub(r"\b(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)\b",
               " ", t)
    return " ".join(t.split())


def es_empresa(nit: str) -> bool:
    """NIT de persona jurídica (9 dígitos, empieza en 8 o 9). De una persona natural no se usa el nombre."""
    return bool(re.fullmatch(r"[89]\d{8}", nit))


def categoria_puc(codigo: str, mapa: dict[str, str | None]) -> str | None:
    for n in range(len(codigo), 0, -1):
        if codigo[:n] in mapa:
            return mapa[codigo[:n]]
    return None


def archivos(raiz: Path, excluir: list[str], sufijo: str) -> list[Path]:
    salida = []
    for carpeta, subcarpetas, nombres in os.walk(raiz):
        subcarpetas[:] = [s for s in subcarpetas if s not in excluir]   # ni siquiera se listan
        salida += [Path(carpeta) / n for n in nombres if n.lower().endswith(sufijo)]
    return sorted(salida)


def leer_libro(ruta: Path, empresa: str, mapa: dict[str, str | None]) -> list[Ejemplo]:
    """Renglones al débito de cuentas de gasto o costo con categoría conocida."""
    import openpyxl

    hoja = openpyxl.load_workbook(ruta, read_only=True, data_only=True).worksheets[0]
    ejemplos = []
    for fila in hoja.iter_rows(max_col=12, values_only=True):
        if len(fila) < 12:
            continue
        _, fecha, codigo, _, nit, _, tercero, descripcion, _, _, debito, _ = fila
        codigo = str(codigo or "")
        if not re.fullmatch(r"[567]\d{3,9}", codigo) or not isinstance(debito, (int, float)) or debito <= 0:
            continue
        categoria = categoria_puc(codigo, mapa)
        if not categoria or not descripcion:
            continue
        if isinstance(fecha, str):
            fecha = dt.datetime.strptime(fecha.strip(), "%d/%m/%Y")
        ejemplos.append(Ejemplo(str(descripcion), str(nit).split("-")[0], str(tercero or ""), categoria,
                                fecha.date(), f"libro:{empresa}", "contador"))
    return ejemplos


def _leer_pdf(ruta: str) -> dict | None:
    from ..facturas.pdf_dian import NoEsFactura, leer_factura_pdf
    from ..extractos.pdf import _es_error_de_clave

    try:
        f = leer_factura_pdf(Path(ruta))
    except NoEsFactura:
        return {"estado": "no_es_factura"}
    except Exception as e:  # noqa: BLE001 - un PDF con clave o dañado no detiene el resto
        return {"estado": "con_clave" if _es_error_de_clave(e) else "ilegible"}
    return {"estado": "ok" if f.cuadra else "no_cuadra", "cufe": f.cufe, "fecha": f.fecha.isoformat(),
            "nit": f.emisor_nit, "emisor": f.emisor_nombre, "lineas": [l.descripcion for l in f.lineas]}


def leer_pdfs(rutas: list[Path], cache: Path, procesos: int = 3) -> tuple[dict[str, dict], Counter]:
    """Facturas únicas por CUFE que cuadran. Solo vuelve a leer los PDF cuya huella no conoce."""
    previo = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    huellas = {str(r): sha256_archivo(r) for r in rutas}
    nuevas = [r for r, h in huellas.items() if h not in previo]
    if nuevas:
        with ProcessPoolExecutor(procesos) as ex:
            for r, d in zip(nuevas, ex.map(_leer_pdf, nuevas, chunksize=4)):
                previo[huellas[r]] = d
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(previo, ensure_ascii=False), encoding="utf-8")
    unicas, cuenta = {}, Counter()
    for h in huellas.values():
        d = previo[h]
        if d["estado"] == "ok" and d["cufe"] in unicas:
            cuenta["repetida"] += 1
            continue
        cuenta[d["estado"]] += 1
        if d["estado"] == "ok":
            unicas[d["cufe"]] = d
    return unicas, cuenta


def leer_etiquetas(ruta: Path) -> dict[tuple[str, str], tuple[str, str]]:
    with open(ruta, newline="", encoding="utf-8-sig") as f:
        return {(r["emisor_nit"], r["descripcion"]): (r["categoria"].strip(), r["origen"])
                for r in csv.DictReader(f) if r.get("categoria", "").strip()}


def ejemplos_pdf(facturas: dict[str, dict], etiquetas: dict) -> tuple[list[Ejemplo], int]:
    salida, sin_etiqueta = [], 0
    for d in facturas.values():
        for desc in d["lineas"]:
            e = etiquetas.get((d["nit"], desc))
            if e is None:
                sin_etiqueta += 1
                continue
            salida.append(Ejemplo(desc, d["nit"], d["emisor"], e[0], dt.date.fromisoformat(d["fecha"]),
                                  "factura_pdf", e[1]))
    return salida, sin_etiqueta


def distintos(ejemplos: list[Ejemplo]) -> list[Ejemplo]:
    """Un ejemplo por (emisor, descripción normalizada): un cobro mensual repetido no infla la nota.

    Si el mismo texto recibió varias categorías gana la más frecuente.
    """
    grupos: dict[tuple[str, str], list[Ejemplo]] = defaultdict(list)
    for e in ejemplos:
        n = normalizar(e.descripcion)
        if n:
            grupos[(e.emisor_nit, n)].append(e)
    salida = []
    for g in grupos.values():
        ganadora = Counter(e.categoria for e in g).most_common(1)[0][0]
        salida.append(min((e for e in g if e.categoria == ganadora), key=lambda e: e.fecha))
    return salida
