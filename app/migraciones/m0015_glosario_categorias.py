"""Nombres de fabrica de dos categorias del sistema con las palabras del glosario (decisiones 6 y 7, PE-54).

- "recaudo": «Recaudo de cartera (pago de créditos)» pasa a «Pagos de créditos».
- "propietaria": «Retiros y envíos a la propietaria» pasa a «Entregas a la propietaria».

Las claves no cambian (el programa busca estas categorias por su clave) ni las palabras de sus reglas (clasifican
descripciones del banco). seed.py trae los nombres nuevos para las bases nuevas; esta migracion los pone en las bases
que ya existen, con el mismo cuidado que categorias_de_fabrica en m0002_base_v2.py:
- el nombre cambia solo si la categoria conserva el de fabrica anterior (no se pisa un nombre que eligio la persona);
- y solo si ninguna otra categoria del mismo tipo se llama ya asi (UNIQUE(nombre, tipo) en la tabla categorias).
"""
from __future__ import annotations

import sqlite3

NOMBRE = "m0015_glosario_categorias"

# clave, tipo, nombre de fabrica anterior, nombre nuevo
NOMBRES = (
    ("recaudo", "ingreso", "Recaudo de cartera (pago de créditos)", "Pagos de créditos"),
    ("propietaria", "egreso", "Retiros y envíos a la propietaria", "Entregas a la propietaria"),
)


def nombres_del_glosario(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT COUNT(*) FROM categorias").fetchone()[0] == 0:
        return      # base nueva: seed.sembrar() crea las categorias de fabrica despues de las migraciones
    for clave, tipo, anterior, nuevo in NOMBRES:
        ocupado = conn.execute("SELECT 1 FROM categorias WHERE nombre = ? AND tipo = ? AND clave IS NOT ?",
                               (nuevo, tipo, clave)).fetchone()
        if ocupado:
            continue
        conn.execute("UPDATE categorias SET nombre = ? WHERE clave = ? AND tipo = ? AND nombre = ?",
                     (nuevo, clave, tipo, anterior))


PASOS = [nombres_del_glosario]
