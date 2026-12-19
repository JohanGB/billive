"""Fase 2: lector de PDF de la DIAN, corpus, cascada reglas + modelo y costos bancarios."""
import datetime as dt
from decimal import Decimal as D
from pathlib import Path

import pytest
import yaml

from factura_viva import categorias, costos_bancarios
from factura_viva.aprendizaje import corpus, entrenar, modelo
from factura_viva.facturas import pdf_dian

RAIZ = Path(__file__).resolve().parents[1]


def _yaml(nombre):
    return yaml.safe_load((RAIZ / "config" / nombre).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- PDF de la DIAN

def _texto(total="119.000,00", neto="119.000,00"):
    return "\n".join([
        "FACTURA ELECTRÓNICA DE VENTA", "ab" * 48, "Número de Factura: FE-1 Forma de pago: Contado",
        "Fecha de Emisión: 09/01/2026 Medio de Pago: Efectivo", "Razón Social: TIENDA SAS",
        "Nit del Emisor: 900000001 País: Colombia", "Total Bruto Factura Total Bruto Factura 100.000,00",
        "Total impuesto (=) Total impuesto (=) 19.000,00", f"Total neto factura (=) Total neto factura (=) {neto}",
        "Descuento Global (-) 0,00 Descuento Global (-) 0,00", f"Total factura (=) $ $ Total factura (=) COP $ $ {total}"])


FILA = ["1", "94", "JABON LIQ\nUIDO", "94", "2,00", "$ 50.000,00", "$ 0,00", "$ 0,00", "$ 19.000,00", "19.00", "", "",
        "$100.00\n0,00"]


def test_pdf_dian_lee_y_cuadra():
    f = pdf_dian.interpretar(_texto(), [[["Nro."] + [""] * 12, FILA]])
    assert (f.fecha, f.emisor_nit, f.total) == (dt.date(2026, 1, 9), "900000001", D("119000.00"))
    assert f.lineas[0].descripcion == "JABON LIQUIDO" and f.lineas[0].valor == D("100000.00")
    assert f.cuadra


def test_pdf_dian_detecta_linea_faltante():
    assert pdf_dian.interpretar(_texto(), []).chequeos()["P1"] is False


@pytest.mark.parametrize("neto,total,ok", [
    ("8.840,00", "8.800,00", True),      # redondeo de caja a $50
    ("8.840,00", "8.790,00", False),     # no es múltiplo de $50
    ("8.900,00", "8.800,00", False),     # diferencia demasiado grande
])
def test_pdf_dian_redondeo_de_caja(neto, total, ok):
    assert pdf_dian.interpretar(_texto(total, neto), [[FILA]]).chequeos()["P3"] is ok


def test_pdf_dian_rechaza_acuse():
    with pytest.raises(pdf_dian.NoEsFactura):
        pdf_dian.interpretar("Acuse de recibo de la Factura Electrónica de Venta", [])


# ---------------------------------------------------------------- corpus

def test_normalizar_une_cobros_repetidos():
    assert corpus.normalizar("Tarifa de servicio del 2026-01-14") == corpus.normalizar("Tarifa de servicio del 2026-03-07")
    assert corpus.normalizar("Asesoría contable mayo") == corpus.normalizar("Asesoria contable JUNIO")


def test_prefijo_puc_mas_largo_gana():
    mapa = {"5195": "general", "519525": None, "51952501": "especial"}
    assert corpus.categoria_puc("51952501", mapa) == "especial"
    assert corpus.categoria_puc("51952502", mapa) is None
    assert corpus.categoria_puc("51959501", mapa) == "general"


def test_cuentas_mixtas_no_ensenan():
    mapa = _yaml("puc_categorias.yaml")["cuentas"]
    assert corpus.categoria_puc("51952501", mapa) is None
    assert corpus.categoria_puc("51953501", mapa) == "Vehículo y combustible"


def test_carpetas_excluidas_no_se_abren(tmp_path):
    for carpeta in ("privada", "empresa", "empresa/medica"):
        (tmp_path / carpeta).mkdir(parents=True, exist_ok=True)
        (tmp_path / carpeta / "a.pdf").write_bytes(b"x")
    halladas = corpus.archivos(tmp_path, ["privada", "medica"], ".pdf")
    assert [p.relative_to(tmp_path).as_posix() for p in halladas] == ["empresa/a.pdf"]


def test_no_se_usa_el_nombre_de_personas_naturales():
    assert modelo.entrada("Almuerzo", "PEREZ ANA", "1020304050") == ("almuerzo", "")
    assert modelo.entrada("Almuerzo", "TIENDA SAS", "900000001")[1] == "tienda sas"


def test_distintos_no_infla_repeticiones():
    e = [corpus.Ejemplo(f"Gasolina {n} GL", "900000001", "EDS", "V", dt.date(2025, n, 1), "x", "contador")
         for n in range(1, 6)]
    assert corpus.distintos(e) == [e[0]]


# ---------------------------------------------------------------- cascada y compuerta

REGLAS = categorias.cargar_reglas({"categorias": [
    {"id": "i", "nombre": "Intereses", "reglas": [{"descripcion": "mora"}]},
    {"id": "m", "nombre": "Mercado", "reglas": [{"emisor_nombre": "d1"}]}]})


@pytest.mark.parametrize("orden,desc,esperada", [
    ("reglas_primero", "DETERGENTE", "Mercado"), ("emisor_al_final", "DETERGENTE", "Aseo"),
    ("emisor_al_final", "Interés por mora", "Intereses")])
def test_orden_de_la_cascada(orden, desc, esperada):
    assert categorias.decidir(REGLAS, lambda *_: ("Aseo", 0.9), desc, "D1 SAS", "1", "", orden)[0] == esperada


def test_modelo_callado_deja_decidir_a_las_reglas():
    for orden in categorias.ORDENES:
        assert categorias.decidir(REGLAS, lambda *_: None, "ARROZ", "D1 SAS", "1", "", orden) == \
            categorias.clasificar(REGLAS, "ARROZ", "D1 SAS", "1", "")


def test_umbral_respeta_la_precision():
    reales, pred = ["a"] * 4, [("a", .9), ("a", .8), ("b", .5), ("b", .4)]
    u = entrenar.umbral_para(reales, pred, 0.95)
    assert 0.5 < u <= 0.8


def test_modelo_alterado_no_se_carga(tmp_path):
    pytest.importorskip("sklearn")
    import sklearn
    m = modelo.Categorizador(None, 0.5, "x")
    modelo.guardar(m, tmp_path, {"sklearn": sklearn.__version__})
    assert modelo.cargar(tmp_path)[0] == m and "solo sugiere" in modelo.cargar(tmp_path)[1]
    with open(tmp_path / "categorizador.joblib", "ab") as f:
        f.write(b"0")
    assert modelo.cargar(tmp_path)[0] is None
    assert modelo.cargar(tmp_path / "vacio")[0] is None


# ---------------------------------------------------------------- costos bancarios

RUBROS = costos_bancarios.cargar_rubros(_yaml("costos_bancarios.yaml"))


@pytest.mark.parametrize("texto,ident", [
    ("CARGO POR IMPUESTO 4X1.000", "gmf"), ("IMPTO GOBIERNO 4X1000", "gmf"), ("Impuesto del 4x1000", "gmf"),
    ("IVA COMISION ADMON NET CASH", "iva"), ("COMIS CONSIGNACION CB", "comision"),
    ("CUOTA MANEJO TRJ DEB 1 26", "cuota_manejo"), ("Cobro por cuota de manejo", "cuota_manejo"),
    ("RETEFTE", "retencion"), ("CORRECCION IMPTO DECRETO", "gmf"), ("PAGO A PROVE TIENDA", None), ("ABONO INTERESES AHORROS", None)])
def test_rubro_bancario(texto, ident):
    r = costos_bancarios.rubro(RUBROS, texto)
    assert (r.ident if r else None) == ident


def test_reverso_resta():
    filas = costos_bancarios.resumir(RUBROS, [("c", "2026-02", "IVA CUOTA PLAN", D(-14820)),
                                              ("c", "2026-02", "REV IVA CUOTA PLAN", D(1976))])
    assert filas[0]["costo"] == D(12844) and filas[0]["movimientos"] == 2


def test_reproduce_los_totales_del_excel_de_bancos():
    """Aceptación con el libro real: el texto de cada renglón da los totales que se digitaron a mano."""
    if not (RAIZ / "config" / "entrenamiento.yaml").exists():
        pytest.skip("sin config/entrenamiento.yaml (privado)")
    cfg = _yaml("entrenamiento.yaml")
    ruta = Path(cfg["fuente"]) / cfg.get("prueba_bancos", "")
    if not ruta.is_file():
        pytest.skip("sin el libro de bancos")
    import openpyxl
    libro = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    mes = banco = None
    movs = []
    for f in libro["Extractos Ene-Marz"].iter_rows(max_col=8, values_only=True):
        if f[0] in ("Enero", "Febrero", "Marzo"):
            mes = f[0]
        elif isinstance(f[0], str) and f[0].startswith(("BBVA", "Bancolombia")):
            banco = f[0]
        texto, valor = (f[3], -f[5] if isinstance(f[5], (int, float)) else f[6]) if banco == "BBVA" else (f[1], f[2])
        if isinstance(texto, str) and isinstance(valor, (int, float)):
            movs.append((banco, mes, texto, D(str(valor))))
    obtenido = {(r["cuenta"], r["mes"], r["rubro"]): r["costo"] for r in costos_bancarios.resumir(RUBROS, movs)}
    hojas = {("BBVA", "Enero"): "BBVA ENERO (2026)", ("BBVA", "Febrero"): "BBVA FEBRERO (2026)",
             ("BBVA", "Marzo"): "BBVA MARZO (2026)", ("Bancolombia 2748", "Enero"): "BCOLOMBIA Enero 2748 (2026)",
             ("Bancolombia 2748", "Febrero"): "BCOLOMBIA Febrero 2748 (2026)"}
    distintos = {}
    for (b, m), hoja in hojas.items():
        total = next(f for f in libro[hoja].iter_rows(min_row=35, min_col=2, max_col=7, values_only=True)
                     if sum(isinstance(x, (int, float)) for x in f) == 6)
        for nombre, v in (("IVA de servicios bancarios", total[0]), ("Comisiones", total[1]), ("4x1000", total[4])):
            dif = obtenido.get((b, m, nombre), D(0)) - D(str(v))
            if abs(dif) > 1:
                distintos[(b, m, nombre)] = dif
    assert distintos == {}
