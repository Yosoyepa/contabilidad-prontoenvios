"""Cuentas: cada cuenta activa guarda la tecla con que se elige en la caja (R2-09).

La caja (static/js/caja.js) y la ayuda (app/web/ayuda.py) le daban sola a la cuenta activa sin tecla la primera libre
(F1, F2, F3, F5..., F4 es Crédito) y Configuración › Cuentas decía «Sin tecla»: así venía Banco Caja Social, que en la
caja tenía F5. Desde este cambio la tecla de una cuenta es la que está guardada; la caja y la ayuda la leen y no
inventan otra. Para que en la caja no cambie nada, aquí se guarda la que la caja les daba a las cuentas activas:
- en el orden de la caja (orden, id), cada una conserva su tecla si es una que la caja acepta (F1 a F9, menos F4) y
  ninguna cuenta anterior la tomó; se escribe en mayúsculas y sin espacios;
- a las que quedan sin tecla se les da la primera libre de F1, F2, F3, F5, F6, F7 y F8 (las que se pueden elegir en
  Configuración; si no queda ninguna, siguen sin tecla).
Las cuentas desactivadas no cambian. Solo cambia la columna cuentas.atajo; en una base nueva no hace nada (la semilla,
app/seed.py, ya trae la tecla de cada cuenta).
"""
from __future__ import annotations

import sqlite3

NOMBRE = "m0017_teclas_de_las_cuentas"

TECLA_CREDITO = "F4"
QUE_ACEPTA_LA_CAJA = ("F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9")
PARA_DAR = ("F1", "F2", "F3", "F5", "F6", "F7", "F8")


def guardar_teclas(conn: sqlite3.Connection) -> None:
    filas = [(f[0], f[1]) for f in conn.execute("SELECT id, atajo FROM cuentas WHERE activa = 1 ORDER BY orden, id")]
    usadas = {TECLA_CREDITO}
    tecla_de: dict[int, str | None] = {}
    for cuenta_id, atajo in filas:
        tecla = str(atajo or "").strip().upper()
        if tecla in QUE_ACEPTA_LA_CAJA and tecla not in usadas:
            usadas.add(tecla)
            tecla_de[cuenta_id] = tecla
        else:
            tecla_de[cuenta_id] = None
    for cuenta_id, _ in filas:
        if tecla_de[cuenta_id] is None:
            libre = next((t for t in PARA_DAR if t not in usadas), None)
            if libre:
                usadas.add(libre)
                tecla_de[cuenta_id] = libre
    for cuenta_id, atajo in filas:
        if tecla_de[cuenta_id] != atajo:
            conn.execute("UPDATE cuentas SET atajo = ? WHERE id = ?", (tecla_de[cuenta_id], cuenta_id))


PASOS = [guardar_teclas]
