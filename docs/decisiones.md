# Decisiones de diseño

| # | Decisión | Por qué | Alternativa descartada |
|---|---|---|---|
| D1 | XML con la biblioteca estándar (`xml.etree`) y rechazo de `DOCTYPE`/`ENTITY` | Cero dependencias y sin riesgo de ataques de entidades con archivos que llegan por correo | `lxml`: más rápido, pero una dependencia compilada más en Windows |
| D2 | Los ZIP se leen en memoria; nunca se descomprimen al disco | `data/raw` es inmutable y no se generan copias de datos personales | Descomprimir a una carpeta temporal |
| D3 | Tolerancia de $2 en las sumas de una factura | Los emisores redondean a centavos línea por línea; con las 47 facturas reales la mayor diferencia fue de $1. $2 deja margen sin esconder errores reales | Igualdad exacta: rechazaría facturas válidas (p. ej. Comcel: líneas 37.408,83 vs. encabezado 37.408,84) |
| D4 | El total a pagar **no** resta anticipos (se acepta la variante que sí los resta, anotada) | Así lo traen las facturas reales con `PrepaidPayment` (pago previo igual al total a pagar) | Restar siempre: dejaría esas facturas en $0 |
| D5 | Código de validación DIAN `02` o `002` | Tres emisores reales escriben `002` | Exigir `02` literal: 38 de 47 facturas válidas fallarían |
| D6 | Un lector por banco + lector genérico + validación obligatoria | El formato de cada banco es distinto; la validación de saldos es lo que da confianza, no el lector | Un solo lector "inteligente": imposible de probar |
| D7 | El signo de un movimiento se deduce del saldo impreso cuando existe | El texto del PDF pierde la columna (débito o crédito); el saldo no miente | Adivinar por palabras clave |
| D8 | Extracto de tarjeta Nu: la deuda anterior se **deduce** cuando los pagos superan los abonos impresos exactamente en el valor de uno o varios pagos | Nu no imprime la deuda del corte anterior. Se declara como deducida y se confirma con el extracto anterior | Rechazar todos los extractos de Nu |
| D9 | Plantilla de AV Villas: rechaza extractos con movimientos | Solo hay un extracto real y no tiene movimientos; no hay con qué validar el formato de las filas | Escribir un lector de filas sin haber visto ninguna |
| D10 | "Gasto real" excluye traslados a bolsillos, transferencias a uno mismo y el pago de la tarjeta propia | Contarlos duplicaría el gasto (la compra ya está en la tarjeta) | Sumar todas las salidas |
| D11 | Cruce factura ↔ movimiento: uno a uno, y si hay empate se declara ambiguo | Un cruce equivocado se convertiría en "prueba" de pago para la deducción | Tomar siempre el mejor puntaje |
| D12 | ~~Deducción del 1 % sobre el valor **antes de impuestos**~~ Reemplazada el 22-dic-2026 por D22 | Lectura conservadora mientras la regla siguiera `por_verificar` | Calcular sobre el total pagado |
| D13 | Una línea sin categoría hereda la de la línea de mayor gasto de su factura (`heredada#factura`) | La tarifa de servicio de un tiquete es gasto de viaje | Dejarla en "Sin categoría" |
| D14 | `data/manifest.json` fuera de git | Los nombres de archivo contienen números de cuenta | Publicarlo (lo pide el estándar general del portafolio) |
| D15 | Tablero en un solo HTML sin recursos externos | Se abre sin internet y no envía datos a ningún servidor | Aplicación web con servidor |
| D16 | La clave se puede pasar por teclado o por la variable `FACTURA_VIVA_CLAVE` de la sesión | Permite correr las pruebas de aceptación sin escribir la clave en ningún archivo | Archivo de configuración con claves (prohibido) |
| D17 | En `data/procesado` y en el tablero los documentos de identidad y los números largos de los movimientos se guardan enmascarados (últimos 4 dígitos) | Los bancos suelen usar el documento como clave del PDF; no debe quedar repetido en archivos derivados | Guardar el documento completo para agrupar por persona |

## Revisión cruzada (v0.2, 11-nov-2026)

- **Extractos repetidos.** El mismo archivo dos veces (misma huella SHA-256) o el mismo periodo descargado
  de nuevo se cuenta una sola vez y deja un aviso `info`. Si dos extractos del mismo producto se pisan
  parcialmente, no se descarta ninguno: los movimientos repetidos (misma fecha, valor, saldo y
  descripción) se marcan `duplicado`, no suman, y queda una `alerta`. `data/raw` nunca se toca: el
  archivo repetido sigue ahí y en el manifiesto.
- **Continuidad.** El saldo final de un mes debe ser el inicial del siguiente (`alerta` si no) y los meses
  sin extracto se anuncian (`aviso`): un pago no hallado en un mes sin extracto no es un pago inexistente.
- **Plata propia.** Una salida de un producto propio que entra a otro producto propio por el mismo valor,
  con máximo un día de diferencia, no es gasto. No se emparejan compras, retiros ni plata recibida de
  terceros. Cada pareja queda en `transferencias_propias.csv` con archivo, página y renglón de ambos
  lados. Se apaga o ajusta en `config/conciliacion.yaml`.
- **Pago agrupado.** Varias facturas del mismo emisor y fecha cuyo total coincide con un único movimiento
  se concilian juntas.
- **Pago no encontrado.** No se inventa un cruce. Cada factura sin pago queda con un diagnóstico y un
  nivel: `info` si no se esperaba movimiento (efectivo, factura de otra persona), `aviso` si faltan
  extractos del periodo, `alerta` si hay un movimiento sospechosamente parecido que el autor debe
  confirmar. Todo está en `avisos.csv`, en `pagos.csv` y en el tablero.
- **Etiquetas del autor.** `data/etiquetas/etiquetas.csv` (columnas `cufe,linea,categoria`) es opcional.
  Si existe, la etiqueta manda sobre la regla en las cifras (`regla_categoria = etiqueta#autor`) y la
  categoría que habría puesto la regla se conserva en `categoria_regla` para medir F1. Las reglas se
  cambian en `config/categorias.yaml` sin tocar código. Mientras no haya etiquetas, todo sigue por reglas.
- **Pagos declarados por el autor.** `data/etiquetas/pagos_declarados.csv` (`cufe,forma_pago,nota`) permite anotar
  lo que los extractos no pueden saber (efectivo, lo pagó otra persona). La factura queda como
  `declarada_por_autor`, con aviso `info` que cita la anotación, y deja de buscarse en los extractos.

## Fase 2 en espera (11-nov-2026)

- **Decisión del autor:** los modelos (normalización de productos, categorización con LightGBM, reglas de
  asociación, alzas anómalas y pronóstico de gasto) se entrenan cuando haya **al menos 30 facturas únicas**.
  Con 7 no hay con qué entrenar ni medir. El umbral está en `config/conciliacion.yaml` (`fase2.facturas_minimas`)
  y cada ejecución informa cuántas faltan. Mientras tanto se usan las reglas (línea base).

## Fase 2, primer entrenamiento (v0.3, 19-dic-2026)

- **El autor pidió entrenar** con documentos contables reales de terceros. Adelanta la categorización; los demás
  modelos siguen esperando 30 facturas propias.
- **Los datos de terceros solo enseñan.** Se leen donde están, no pasan a `data/raw` y no suman en gasto,
  renta ni tablero. El modelo y el corpus quedan fuera de git porque su vocabulario puede tener nombres.
- **El modelo no superó la línea base**, así que solo sugiere. Decide únicamente si la evaluación lo aprueba
  ([ficha](../models/model_cards/categorizacion_entrenada.md)).
- **Reglas v0.2 congeladas** en `models/categorias_v0.2_linea_base.yaml`: ampliar las reglas no mueve la vara.
- **Costos bancarios** (`config/costos_bancarios.yaml`): reproduce las columnas del libro de bancos. No suma
  gasto nuevo: es otra vista de movimientos ya contados.
- **No se implementó** deducir retenciones probando combinaciones ni el emparejamiento forzado de pagos:
  ambos producen respuestas que parecen correctas sin serlo.
- **Claves guardadas y ejecución automática (pedido del autor).** Reemplaza a D16: las claves se guardan cifradas con
  DPAPI en la cuenta de Windows, fuera del proyecto. Cada carpeta usa solo su propia clave. Una tarea
  programada corre cada hora y reentrena únicamente cuando todas las etiquetas están revisadas.
- **Nombre público: Billive.** El paquete de Python conserva el nombre `factura_viva` para no romper comandos ni
  tareas ya instaladas. Las rutas y los nombres de terceros viven en `config/entrenamiento.yaml`, fuera de git.

## Renta verificada y exportación a MyCents (22-dic-2026)

- **D22. La deducción del 1 % se calcula sobre el total pagado, con IVA.** El Concepto DIAN 003313 de 2024 lo dice
  expresamente, salvo que ese IVA se haya usado en otro beneficio; el tablero muestra también esa cifra. **Las
  estimaciones anteriores quedaban por debajo** en las facturas con IVA.
- **Error corregido:** el campo `base` de `config/renta.yaml` no se leía, así que cambiarlo no tenía efecto. Ahora
  manda, y un valor desconocido detiene el proceso.
- **D23. `mycents.csv` sale de los movimientos, no de las facturas.** Su suma es el gasto real del resumen. Las facturas
  sin pago encontrado no se exportan: podrían ser un gasto que ya está en el extracto con otro valor.
- **D24. Los movimientos sin factura salen sin categoría.** Las reglas se escribieron para líneas de factura; aplicarlas
  al texto del banco sería adivinar.

## Más facturas propias (24-dic-2026)

- **De 7 a 47 facturas reales** (jun-2024 a dic-2026, 10 emisores). Las 47 concilian.
- **D25. Descuento de línea que solo se resta en el encabezado.** Seis facturas de dos emisores escriben el valor de la
  línea sin restarle su descuento y lo restan en el total. C4 lo acepta, con una nota, solo si el encabezado resta
  exactamente la suma de los descuentos de las líneas. Aceptar cualquier línea con descuento escondería errores reales.
- **D26. Comprobantes de pago fuera de los extractos.** `data/etiquetas/comprobantes_pago.csv` (privado; columnas
  `cufe,tipo,fecha,valor,referencia`) admite tres pruebas y cada una afirma solo lo que demuestra:
  - `electronico`: un comprobante PSE por el valor de la factura. Queda `con_comprobante` y sirve para la deducción.
  - `incluida`: la factura es parte de un pago mayor (la tarifa de servicio dentro de un tiquete). El pago mayor debe
    aparecer una sola vez, y sin usar, en los extractos. Queda `conciliada`; `referencia` cita el desglose.
  - `pagada_emisor`: el emisor reconoce el pago pero no dice el medio. **No** sirve para la deducción.

  Un comprobante con otro valor, anterior a la factura o sin referencia se rechaza con alerta. Una suma que coincide
  no basta por sí sola: sin el documento que la explica sería un emparejamiento forzado.
- **Facturas por $0:** quedan `sin_cobro`; no hay pago que buscar.
- **Cuentas propias:** los alias personales se leen de `data/etiquetas/cuentas_propias.txt`, fuera de git.
