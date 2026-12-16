"""Movimientos y gastos: soportes sin duplicar al reintentar (IS-4), categoría revisada (F09) y reglas (SER-06).

- adjuntos.token_envio: identificador del envío que crea el soporte (la pantalla lo genera al elegir los archivos).
  Un reintento del mismo envío (doble clic, red que se corta) devuelve lo que ya se guardó en vez de duplicarlo.
  Cuando un envío trae varios archivos, el primero guarda el token y los demás «token#2», «token#3»...
- movimientos.categoria_revisada: 1 cuando una persona eligió la categoría (al clasificar, al editar o al aplicar
  una regla a gastos anteriores). Los gastos de «Otros gastos» o «Pagos a personal» que nadie revisó son los que
  Pendientes y «Clasificar gastos» muestran como «sin clasificar».
- Reglas (SER-06), solo en bases que ya tienen reglas (en una base nueva la semilla corre después):
  * la palabra suelta «pago» de «Pagos a personal» queda como última opción (prioridad 900), si sigue como la dejó
    la fábrica (prioridad 60);
  * las reglas que creó la persona en Configuración (prioridad 50: ninguna regla de fábrica usa 50) pasan a
    prioridad 1, para que le ganen a las de fábrica (5 a 60).
"""
from __future__ import annotations

from . import agregar_columna

NOMBRE = "m0013_movimientos"


def columnas_nuevas(conn) -> None:
    agregar_columna(conn, "adjuntos", "token_envio",
                    "TEXT CHECK (token_envio IS NULL OR length(token_envio) BETWEEN 8 AND 110)")
    agregar_columna(conn, "movimientos", "categoria_revisada",
                    "INTEGER NOT NULL DEFAULT 0 CHECK (categoria_revisada IN (0, 1))")


INDICES = """
CREATE UNIQUE INDEX IF NOT EXISTS ux_adj_token_envio ON adjuntos(token_envio) WHERE token_envio IS NOT NULL;
"""

PRIORIDAD_ULTIMA = 900          # la palabra «pago» sola
PRIORIDAD_DE_FABRICA_PAGO = 60
PRIORIDAD_DE_CONFIGURACION = 50  # la que ponía Configuración a toda regla nueva
PRIORIDAD_DE_LA_PERSONA = 1


def reglas(conn) -> None:
    if not conn.execute("SELECT 1 FROM reglas LIMIT 1").fetchone():
        return
    conn.execute(
        """UPDATE reglas SET prioridad = ?
           WHERE patron = 'pago' AND prioridad = ?
             AND categoria_id IN (SELECT id FROM categorias WHERE clave = 'personal')""",
        (PRIORIDAD_ULTIMA, PRIORIDAD_DE_FABRICA_PAGO))
    conn.execute("UPDATE reglas SET prioridad = ? WHERE prioridad = ?",
                 (PRIORIDAD_DE_LA_PERSONA, PRIORIDAD_DE_CONFIGURACION))


PASOS = [columnas_nuevas, INDICES, reglas]
