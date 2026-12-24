# Supuestos y pendientes (al día en v0.3)

| # | Supuesto | Por qué | Cómo se verifica |
|---|---|---|---|
| S1 | Quien aparece como adquiriente es quien podría usar la deducción | Art. 336-5 ET exige que la factura identifique al comprador | Cuatro de las 47 facturas están a nombre de otra persona del hogar: se reportan por persona |
| S2 | ❌ **Era falso; corregido (22-dic-2026).** Se suponía que la deducción del 1 % se calcula antes de impuestos. La DIAN dice que incluye el IVA, salvo que ya se haya usado en otro beneficio | La norma dice "valor de las adquisiciones" sin distinguir | Leído: [Concepto DIAN 003313 de 2024](https://normograma.dian.gov.co/dian/compilacion/docs/oficio_dian_3313_2024.htm). El concepto no menciona el impuesto al consumo: aquí va dentro del total |
| S3 | ✅ **Confirmado (22-dic-2026).** Un pago visible en un extracto prueba el pago electrónico aunque la factura diga efectivo | Libertad probatoria | Leído: [Concepto DIAN 006258 (int. 738) de 2024](https://normograma.dian.gov.co/dian/compilacion/docs/oficio_dian_6258_2024.htm) |
| S4 | ✅ **Confirmado (22-dic-2026).** UVT 2025 = $49.799 | Resolución DIAN 000193 de 2024, art. 1 | Leído en el [normograma de la DIAN](https://normograma.dian.gov.co/dian/compilacion/docs/resolucion_dian_0193_2024.htm) |
| S5 | Tabla de medios de pago del XML (10 efectivo, 48 tarjeta crédito, 49 débito…) | Anexo técnico de factura electrónica, citado de memoria | Anexo técnico vigente en dian.gov.co |
| S6 | Los intereses facturados (mora, corrientes) son "Intereses y cargos financieros", no educación | La línea describe mejor el gasto que el emisor | Criterio del autor |
| S7 | Una salida que entra a otro producto propio por el mismo valor (±1 día) es plata propia, no gasto. Las demás transferencias sí cuentan como gasto | El autor confirmó que todas las cuentas cargadas son suyas; si el destino no tiene extracto cargado no se puede saber | `transferencias_propias.csv`; lista `cuentas_propias` en `config/conciliacion.yaml` para destinos sin extracto |
| S8 | En la tarjeta Nu, la deuda del corte anterior es la diferencia entre pagos y abonos impresos | Nu no la imprime | Extracto del mes anterior |
| S9 | Ventana del cruce de pagos: 3 días antes, 10 después de la fecha o del vencimiento | Pagos de servicios y compras que se registran con desfase | Ajustar con más datos |

## Pendientes

1. Verificar S5 (tabla de medios de pago) contra el anexo técnico 1.9. S2, S3 y S4 ya se leyeron en la DIAN.
   La UVT de 2027 se agrega cuando salga la resolución definitiva (al 22-dic-2026 solo hay proyecto).
2. Extractos que faltan (ver `avisos.csv`): Caja Social de octubre de 2026, Nequi de septiembre de 2026,
   Nu de junio a septiembre de 2026. Con los cargados cruza 1 de 7 pagos.
3. Extracto de AV Villas con movimientos para completar su plantilla.
4. Etiquetas del autor en `data/etiquetas/etiquetas.csv` (columnas `cufe,linea,categoria`;
   la plantilla es `data/procesado/por_etiquetar.csv`) para medir F1 por categoría.
5. Fase 2: LightGBM sobre TF-IDF contra la línea base de reglas, normalización de productos
   y pronóstico de gasto, cuando haya 20–50 facturas.

## Añadidos en v0.3

| # | Supuesto | Por qué | Cómo se verifica |
|---|---|---|---|
| S10 | La cuenta PUC de un contador equivale a una categoría de gasto | Es la única etiqueta humana disponible | Revisar `config/puc_categorias.yaml`; las cuentas mixtas están excluidas |
| S11 | Las categorías propuestas por Claude para las facturas de entrenamiento son correctas | Sin ellas no se puede medir | El autor las confirmó por grupos, sin cambios (19-dic-2026) |
| S12 | Una diferencia de menos de $50 con total múltiplo de $50 es redondeo de caja | Aparece en 13 facturas de un mismo supermercado | Comparar con un tiquete |
