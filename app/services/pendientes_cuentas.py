"""Pendientes de Bancos y Nequi (F11): verificar el saldo de Nequi o del banco.

    cuentas_sin_verificar   baja   admin   una línea por cuenta: Nequi o banco activa, con saldo inicial y en uso
                                           (con movimientos desde la partida), que no se verifica hace más de
                                           aviso_verificacion_dias (15 por defecto; 0 = no avisar). Sin verificaciones
                                           cuenta desde la fecha de partida.

Cada línea lleva a /cuentas?verificar=<id>, que abre el diálogo «Verificar saldo» de esa cuenta.
"""
from __future__ import annotations

import sqlite3
from datetime import date

from . import pendientes
from .pendientes import Contexto, texto_dia

_CUENTAS = """
SELECT c.id, c.nombre, c.fecha_saldo_inicial AS partida,
       (SELECT MAX(v.fecha) FROM verificaciones_saldo v WHERE v.cuenta_id = c.id) AS verificada
FROM cuentas c
WHERE c.activa = 1 AND c.tipo IN ('digital', 'banco') AND COALESCE(TRIM(c.fecha_saldo_inicial), '') <> ''
  AND EXISTS (SELECT 1 FROM movimientos m
              WHERE (m.cuenta_id = c.id OR m.cuenta_destino_id = c.id) AND m.anulado = 0 AND m.es_credito = 0
                AND m.fecha >= c.fecha_saldo_inicial)
ORDER BY c.orden, c.id
"""


def _dias(desde: str, hoy: str) -> int | None:
    try:
        return (date.fromisoformat(hoy) - date.fromisoformat(str(desde)[:10])).days
    except ValueError:
        return None


@pendientes.revision("cuentas_sin_verificar", roles=("admin",), orden=95)
def cuentas_sin_verificar(conn: sqlite3.Connection, ctx: Contexto) -> list[dict]:
    plazo = ctx.config.entero("aviso_verificacion_dias")
    if plazo <= 0:
        return []
    lineas = []
    for c in conn.execute(_CUENTAS).fetchall():
        referencia = c["verificada"] or c["partida"]
        dias = _dias(referencia, ctx.hoy)
        if dias is None or dias <= plazo:
            continue
        if c["verificada"]:
            texto = f"{c['nombre']} no se verifica hace {dias} días."
        else:
            texto = (f"{c['nombre']} no se ha verificado desde el saldo inicial del "
                     f"{texto_dia(c['partida'], ctx.hoy)}, hace {dias} días.")
        lineas.append({"clave": f"cuentas_sin_verificar:{c['id']}", "nivel": "baja",
                       "titulo": f"Verificar el saldo de {c['nombre']}", "detalle": texto, "cantidad": dias,
                       "enlace": f"/cuentas?verificar={c['id']}", "texto_enlace": "Verificar"})
    return lineas
