# Ficha: categorizador entrenado (v0.3, 19-dic-2026)

**Estado: NO aprobado.** Deja una sugerencia por línea (`sugerencia_modelo`, `confianza_modelo` en
`lineas.csv` y `por_etiquetar.csv`) y no cambia ninguna cifra. Siguen mandando las reglas y las etiquetas del autor.

- **Qué es**: regresión logística sobre TF-IDF de caracteres de la descripción más palabras del nombre
  del emisor (solo si es empresa). 17 categorías. Compitió con LightGBM y ganó en validación cruzada.
- **Datos**: 733 textos distintos. 337 vienen de libros contables (la cuenta la puso un contador;
  `config/puc_categorias.yaml` la traduce) y 396 de facturas PDF de terceros.
- **Etiquetas**: las de los PDF las propuso Claude, casi todas por emisor y con excepciones por producto.
  El autor las confirmó por grupos, sin cambiar ninguna (19-dic-2026), y al reentrenar el resultado fue el mismo.
  Toda la prueba usa esas etiquetas, así que hereda los errores que la revisión no haya visto.
- **Evaluación**: elección del modelo, el umbral (0,65) y la cascada por validación cruzada agrupada por texto,
  con datos hasta abril de 2026; prueba con 85 textos de facturas desde mayo de 2026.

| Método | Exactitud, validación cruzada (672) | Exactitud, prueba (85) | F1 macro, prueba |
|---|---|---|---|
| Reglas v0.2 | 0,251 | 0,129 | 0,119 |
| Categoría habitual del emisor | 0,719 | 0,365 | 0,412 |
| Modelo solo, sin umbral | 0,817 | 0,529 | 0,504 |
| Cascada reglas + modelo (lo que se desplegaría) | 0,626 | 0,388 | 0,369 |

- **Por qué no se aprobó**: la cascada no supera con claridad a "la categoría habitual del emisor"
  (diferencia +0,02; IC 95 % de −0,08 a +0,14) y su F1 es menor. Cuando responde con confianza acierta
  84 % (26 de 31), por debajo del 95 % buscado.
- **Dónde falla**: emisores nuevos (modelo solo: 3 de 29). Muebles y cocina de un almacén nuevo salen como
  papelería; repuestos de moto, igual.
- **Límites**: compras de empresas, no de un hogar; la prueba es pequeña y unos pocos emisores pesan mucho;
  las reglas v0.2 no tienen varias de estas categorías, así que su nota baja no mide su uso personal.
  Servicios públicos, Transporte y Recreación no se aprendieron por falta de ejemplos.
- **La prueba ya se vio**: se ejecutó varias veces sin ajustar el modelo con ella. Para aprobar una versión
  futura hay que usar facturas nuevas y mover `prueba_desde`.
- **Cuándo no usarlo**: para cifras, renta o decisiones sin revisar.
- **Reproducir**: `pip install -e ".[ml]"` y `python -m factura_viva.aprendizaje.entrenar` (código de salida 3 = no aprobado).
