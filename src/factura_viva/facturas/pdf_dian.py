"""Lector de la *representación gráfica* (PDF) de una factura electrónica de la DIAN.

El XML sigue siendo la fuente preferida (``lector.py``). Este lector existe porque muchas
facturas se descargan del portal de la DIAN solo como PDF. Como un PDF pierde estructura,
cada factura se prueba con sus propios totales impresos:

  P1  suma de líneas = total bruto
  P2  total bruto + total impuestos = total neto
  P3  total neto − descuento global + recargo global = total factura
      (se acepta el redondeo de caja: total en múltiplos de $50, diferencia menor de $50)

Una factura que no pasa los tres chequeos se marca ``cuadra = False`` y quien llama
decide; aquí no se corrige nada.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from ..dinero import a_decimal

RE_CUFE = re.compile(r"\b[0-9a-f]{96}\b")
RE_FECHA = re.compile(r"Fecha de Emisi[oó]n:\s*(\d{2})/(\d{2})/(\d{4})")
TITULOS = ("factura electrónica de venta", "factura electrónica de mandato")
COLUMNAS = 13      # Nro, código, descripción, U/M, cantidad, precio, desc, recargo, IVA, %, INC, %, valor


@dataclass
class LineaPDF:
    numero: str
    codigo: str
    descripcion: str
    cantidad: Decimal
    precio_unitario: Decimal
    valor: Decimal                 # antes de impuestos
    iva: Decimal
    inc: Decimal


@dataclass
class FacturaPDF:
    cufe: str
    numero: str
    fecha: dt.date
    emisor_nit: str
    emisor_nombre: str
    emisor_ciiu: str
    medio_pago: str
    total_bruto: Decimal
    total_impuestos: Decimal
    total_neto: Decimal
    total: Decimal
    descuento_global: Decimal
    recargo_global: Decimal
    lineas: list[LineaPDF] = field(default_factory=list)
    archivo: str = ""

    def chequeos(self, tol: Decimal = Decimal("2.00")) -> dict[str, bool]:
        suma = sum((l.valor for l in self.lineas), Decimal(0))
        dif_total = abs(self.total_neto - self.descuento_global + self.recargo_global - self.total)
        # D1 y otros redondean a $50 lo que se cobra en caja: 8.840 -> 8.800.
        resto = self.total % 50
        redondeo_caja = dif_total < 50 and min(resto, 50 - resto) <= Decimal("0.05")
        return {
            "P1": bool(self.lineas) and abs(suma - self.total_bruto) <= tol,
            "P2": abs(self.total_bruto + self.total_impuestos - self.total_neto) <= tol,
            "P3": dif_total <= tol or redondeo_caja,
        }

    @property
    def cuadra(self) -> bool:
        return all(self.chequeos().values())


class NoEsFactura(ValueError):
    """El PDF no es la representación gráfica de una factura electrónica de venta."""


def unir_renglones(celda: str | None) -> str:
    """Une una celda partida en renglones.

    El PDF corta la descripción por ancho, a veces a mitad de palabra y a veces en un
    espacio (que se pierde). No se puede saber cuál fue: se une sin espacio, que es lo
    correcto en el corte por ancho fijo que usa la DIAN.
    """
    return re.sub(r"\s+", " ", (celda or "").replace("\n", "")).strip()


def _campo(patron: str, texto: str) -> str:
    m = re.search(patron, texto)
    return m[1].strip() if m else ""


def _total(etiqueta: str, texto: str) -> Decimal:
    """Último valor del renglón de ``etiqueta`` (la columna COP va a la derecha)."""
    for linea in texto.splitlines():
        if etiqueta in linea:
            for ficha in reversed(linea.split(etiqueta)[-1].split()):
                v = a_decimal(ficha)
                if v is not None:
                    return v
    return Decimal(0)


def _valor(celda: str | None) -> Decimal:
    return a_decimal(unir_renglones(celda)) or Decimal(0)


def interpretar(texto: str, tablas: list[list[list[str | None]]], archivo: str = "") -> FacturaPDF:
    if not texto.lstrip().lower().startswith(TITULOS):
        raise NoEsFactura("no es una factura electrónica de venta (acuse, nota, documento soporte u otro)")
    cufe, fecha = RE_CUFE.search(texto), RE_FECHA.search(texto)
    if not cufe or not fecha:
        raise NoEsFactura("no se encontró el CUFE o la fecha de emisión")
    f = FacturaPDF(
        cufe=cufe[0], numero=_campo(r"Número de Factura:\s*(\S+)", texto),
        fecha=dt.date(int(fecha[3]), int(fecha[2]), int(fecha[1])),
        emisor_nit=_campo(r"Nit del Emisor:\s*(\d+)", texto),
        emisor_nombre=_campo(r"Razón Social:\s*(.*)", texto),
        emisor_ciiu=_campo(r"Actividad Económica:\s*([\d;]*)", texto),
        medio_pago=_campo(r"Medio de Pago:\s*(.*)", texto),
        total_bruto=_total("Total Bruto Factura", texto),
        total_impuestos=_total("Total impuesto (=)", texto),
        total_neto=_total("Total neto factura (=)", texto),
        total=_total("Total factura (=)", texto),
        descuento_global=_total("Descuento Global (-)", texto),
        recargo_global=_total("Recargo Global (+)", texto), archivo=archivo)
    for tabla in tablas:
        for fila in tabla:
            if len(fila) != COLUMNAS or not re.fullmatch(r"\d+", (fila[0] or "").replace("\n", "").strip()):
                continue
            f.lineas.append(LineaPDF(
                numero=unir_renglones(fila[0]), codigo=unir_renglones(fila[1]),
                descripcion=unir_renglones(fila[2]), cantidad=_valor(fila[4]), precio_unitario=_valor(fila[5]),
                iva=_valor(fila[8]), inc=_valor(fila[10]), valor=_valor(fila[12])))
    return f


def leer_factura_pdf(ruta: Path) -> FacturaPDF:
    import pdfplumber  # importación tardía, como en extractos/pdf.py

    with pdfplumber.open(str(ruta)) as pdf:
        primera = pdf.pages[0].extract_text() or ""
        if not primera.lstrip().lower().startswith(TITULOS):
            raise NoEsFactura("no es una factura electrónica de venta (acuse, nota, documento soporte u otro)")
        texto = "\n".join([primera] + [p.extract_text() or "" for p in pdf.pages[1:]])
        tablas = [t for p in pdf.pages for t in p.extract_tables()]
    return interpretar(texto, tablas, Path(ruta).name)
