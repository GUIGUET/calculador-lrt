# Calculador LRT – Instituto de Derecho del Trabajo (C.A.L.M.)

- `calculador-lrt.html`: la página (autocontenida).
- `data/ripte.json`: tabla RIPTE (índice, monto y tasa mensual para la Res. 332). La página la lee al abrirse.
- `scripts/actualizar_ripte.py`: lee la tabla oficial y agrega los meses nuevos. Si algo no cierra, falla sin tocar nada.
- `.github/workflows/actualizar-ripte.yml`: la Action. Corre los lunes y también a mano (pestaña Actions → "Actualizar RIPTE" → Run workflow).

Fuente: https://www.argentina.gob.ar/trabajo/seguridadsocial/ripte
