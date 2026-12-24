# Billive

**Español** · [English](README.en.md) · [Ficha en el portafolio](https://johangb.github.io/proyectos/billive.html)

![pruebas](https://github.com/JohanGB/billive/actions/workflows/pruebas.yml/badge.svg) ![Python](https://img.shields.io/badge/python-3.10%2B-3776AB) ![Licencia](https://img.shields.io/badge/licencia-MIT-green)

[![La historia del proyecto: qué es, cómo funciona y a qué se llegó](docs/historia.png)](https://johangb.github.io/proyectos/billive.html)

Convierte las **facturas electrónicas de la DIAN** que llegan por correo y los **extractos
bancarios** en respuestas concretas: en qué se fue la plata, cuánto salió de verdad de las
cuentas, cuánto se puede deducir en renta por el 1 % de compras con factura electrónica y
qué productos subieron de precio. **Cada cifra se rastrea** hasta el archivo crudo, su
huella SHA-256 y la línea o el renglón del que salió.

> Estado: **v0.3 — fase 1 completa; primer modelo entrenado, aún sin aprobar (solo sugiere)**. Plantillas: AV Villas (tarjeta), Bancolombia, BBVA, Caja Social, Nequi, Nu cuenta y Nu tarjeta. No es asesoría tributaria ni financiera.
> Antes se llamaba Factura Viva; el paquete de Python conserva el nombre `factura_viva`.
> Los datos personales no salen de esta carpeta: `data/raw`, `data/procesado` y el
> manifiesto están fuera de git.

## Qué resuelve hoy

| Pregunta | Cómo se responde | Prueba |
|---|---|---|
| ¿Mis facturas están bien leídas? | ZIP → XML `AttachedDocument` → factura UBL 2.1; sin duplicados por CUFE | 9 chequeos por factura: líneas + impuestos = total, CUFE, validación DIAN |
| ¿Mis extractos están bien leídos? | Una plantilla por banco; lector genérico para bancos nuevos | Saldo inicial + movimientos = saldo final y totales por rubro; si no cuadra, va a revisión |
| ¿En qué se fue la plata? | Categorías por reglas, con la regla que decidió | Tablero con la tabla de origen debajo de cada gráfica |
| ¿Cuánto cuesta tener las cuentas? | 4x1000, comisiones, su IVA, cuota de manejo y retenciones, por cuenta y mes | 15 de 15 totales iguales a los de un libro contable hecho a mano |
| ¿Cuánto salió de verdad? | Salidas de cada extracto sin movimientos entre productos propios | Cada movimiento con página y renglón del PDF |
| ¿Cuánto deduzco en renta? | 1 % de compras con factura electrónica, tope 240 UVT (art. 336-5 ET) | Estado por factura y motivo; reglas en `config/renta.yaml` con fuente y estado |
| ¿Qué subió de precio? | Mismo producto y emisor, precio actual contra la mediana anterior | Necesita dos compras en fechas distintas |

## Ejecutarlo

```bash
pip install -e ".[dev]"      # una sola vez
python -m factura_viva        # lee data/raw, valida y escribe data/procesado/tablero.html
python -m factura_viva --abrir
pytest -q
```

- **Automático**: `python -m factura_viva.auto` solo trabaja si hay archivos nuevos; está pensado para el
  Programador de tareas de Windows. Registro: `data/entrenamiento/automatico.log`.
- Para reentrenar el categorizador: `pip install -e ".[ml]"` y `python -m factura_viva.aprendizaje.entrenar`
  (copie `config/entrenamiento.ejemplo.yaml` como `config/entrenamiento.yaml` y ponga sus rutas). Sin modelo, todo funciona con reglas.
- Revisar las etiquetas propuestas por grupos, en el navegador: `python -m factura_viva.aprendizaje.revisar`.
- Abrir los extractos con clave de la carpeta de entrenamiento: `python -m factura_viva.aprendizaje.abrir_extractos`.
- Ponga los ZIP de Gmail en `data/raw/facturas/` (sin descomprimir) y los PDF en `data/raw/extractos/`.
- Si un PDF tiene clave, el programa usa la guardada con `python -m factura_viva.claves guardar propios`; si no abre, la pide
  por teclado. Se guardan cifradas con la cuenta de Windows, fuera de esta carpeta.
- Sin datos propios: `python ejemplos/demo_sintetico.py` crea un proyecto con datos inventados
  y abre su tablero.

Lo que queda en `data/procesado/`: `tablero.html`, `facturas.csv`, `lineas.csv`,
`movimientos.csv`, `extractos.csv`, `pagos.csv`, `renta_resumen.csv`, `alertas_precio.csv`,
`chequeos_facturas.csv`, `chequeos_extractos.csv`, `cola_revision.csv`, `por_etiquetar.csv`,
`costos_bancarios.csv`,
`avisos.csv` (duplicados, meses faltantes, pagos no encontrados) y `transferencias_propias.csv`
y `resumen.json`.

## Arquitectura

```mermaid
flowchart LR
  Z[data/raw/facturas<br/>ZIP de Gmail] --> L[facturas/lector.py<br/>AttachedDocument → UBL 2.1]
  L --> C[facturas/conciliacion.py<br/>9 chequeos]
  P[data/raw/extractos<br/>PDF con o sin clave] --> K[extractos/catalogo.py]
  K --> T[plantillas/<br/>un archivo por banco]
  K --> G[generico.py<br/>banco sin plantilla]
  T --> V[extractos/validacion.py<br/>saldos y totales]
  G --> V
  V -- no cuadra --> Q[cola_revision.csv]
  C --> X[pagos.py<br/>factura ↔ movimiento]
  V -- cuadra --> X
  C --> CAT[categorias.py<br/>reglas YAML]
  ML[aprendizaje/<br/>modelo entrenado] -. sugiere .-> CAT
  V -- cuadra --> CB[costos_bancarios.py]
  X --> R[renta.py<br/>deducción 1 %]
  C --> A[alertas.py<br/>alzas de precio]
  CAT --> TB[tablero.html]
  R --> TB
  A --> TB
  V --> TB
  M[manifiesto.py<br/>SHA-256 de data/raw] -.-> TB
```

**Agregar un banco** = agregar un archivo en `src/factura_viva/extractos/plantillas/` que
defina `LECTOR` (con `reconoce` e `interpretar`). No se toca nada más: el catálogo lo
descubre solo. Si un PDF de un banco sin plantilla no pasa la validación de saldos con el
lector genérico, aparece en la cola de revisión con el motivo.

**Llevar los gastos a MyCents.** Cada corrida deja `data/procesado/mycents.csv`, que se importa desde el menú de
[MyCents](https://github.com/JohanGB/App_HomeFinance) (*Importar gastos*). Sale una fila por movimiento que cuenta
como gasto y su suma es el gasto real del resumen. Si el movimiento pagó una factura, toma de ella el lugar y la
categoría. Cada fila lleva una referencia, así que importar otra vez no duplica nada.

## Principios

1. **Trazabilidad**: cada fila lleva `fuente_archivo`, `fuente_sha256`, línea o renglón y
   `version_codigo`. `data/manifest.json` guarda la huella de cada archivo crudo.
2. **Crudos inmutables**: si un archivo de `data/raw` cambia de contenido, el proceso se detiene.
3. **Privacidad**: nada sale de la carpeta; los números de producto se guardan solo con sus
   últimos cuatro dígitos; las claves nunca quedan en el proyecto (cifradas en la cuenta de Windows).
4. **Prefiere no afirmar a afirmar mal**: un cruce ambiguo no se asigna; una plantilla que no
   ha visto un caso real lo manda a revisión en vez de adivinar.
5. **Reglas como datos**: tributarias en `config/renta.yaml` (vigencia, fuente, estado),
   categorías en `config/categorias.yaml`, tolerancias en `config/conciliacion.yaml`.

## Estructura

```
config/               reglas y tolerancias (YAML)
data/raw/             facturas y extractos tal como llegan (privado, inmutable)
data/procesado/       tablas y tablero (privado, se regenera)
src/factura_viva/     facturas/ · extractos/ · aprendizaje/ · costos_bancarios · pagos · categorias · renta · alertas · tablero · pipeline · cli
tests/                168 pruebas (163 pasan en la CI, 5 se omiten: usan datos privados o Windows): casos resueltos, propiedades y aceptación con datos reales
ejemplos/             demostración con datos sintéticos
docs/                 decisiones · supuestos · uso de IA
models/model_cards/   fichas de las reglas y del modelo entrenado
```

Documentos: [decisiones](docs/decisiones.md) · [supuestos](docs/supuestos.md) ·
[uso de IA](docs/uso_de_ia.md) · [ficha de reglas](models/model_cards/categorizacion_reglas.md) ·
[ficha del modelo](models/model_cards/categorizacion_entrenada.md)

## Limitaciones

- El modelo entrenado **no superó la línea base** y no decide cifras: en 85 textos de prueba, reglas + modelo acierta
  39 % y "la categoría habitual del emisor", 36 % (IC 95 % de la diferencia: −8 a +14 puntos).
- Las categorías en uso salen de reglas escritas para pocas facturas: con emisores nuevos, más líneas quedan sin categoría.
- Las alertas de precio necesitan dos compras del mismo producto en fechas distintas.
- Los bancos sin plantilla pasan por el lector genérico y, si no se puede probar el cuadre, van a revisión.
- Las claves guardadas y la ejecución automática son para Windows.

## Lo que falta (fase 2 en adelante)

- Sumar facturas propias para una prueba nueva: el primer modelo no superó la línea base, sobre todo con emisores nuevos.
- Normalización de productos, reglas de asociación y pronóstico de gasto mensual: ya hay 47
  facturas de 31 meses, pero 32 son del mismo operador móvil; falta variedad de emisores y productos.
- Plantilla de AV Villas con movimientos (el extracto disponible no tiene ninguno).
