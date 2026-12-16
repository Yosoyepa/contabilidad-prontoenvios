"""Pendientes de Cartera (F03).

    depurar_cartera   media  admin   mientras la cartera importada no se haya depurado (clave cartera_depurada vacía)
                                     y queden créditos importados sin pagar (lo mismo que mira la puesta en marcha):
                                     «N créditos ya aparecen pagados; M no tienen cliente» -> /cartera/depurar

La cartera vencida ya la revisa pendientes_base (cartera_vencida): aquí no se repite.
"""
from __future__ import annotations

import sqlite3

from .. import db
from . import cartera
from .cartera import PENDIENTE
from .pendientes import Contexto, cantidad, revision


@revision("depurar_cartera", roles=("admin",), orden=38)
def depurar_cartera(conn: sqlite3.Connection, ctx: Contexto) -> list[dict]:
    if (ctx.config.texto("cartera_depurada") or "").strip():
        return []
    if not db.escalar(conn, f"SELECT 1 FROM movimientos m WHERE {PENDIENTE} AND m.importacion_id IS NOT NULL LIMIT 1"):
        return []          # sin cartera importada no hay nada que depurar
    sin = db.escalar(conn, f"SELECT COUNT(*) FROM movimientos m WHERE {PENDIENTE} AND m.tercero_id IS NULL", (), 0)
    pagados = cartera.contar_pagos_probables(conn)
    if not pagados and not sin:
        return []
    partes = []
    if pagados:
        partes.append(cantidad(pagados, "crédito ya aparece pagado", "créditos ya aparecen pagados"))
    if sin:
        partes.append(cantidad(sin, "no tiene cliente", "no tienen cliente") if pagados
                      else cantidad(sin, "crédito no tiene cliente", "créditos no tienen cliente"))
    return [{"titulo": "Depurar la cartera importada", "detalle": "; ".join(partes) + ".",
             "cantidad": pagados + sin, "valor": None, "enlace": "/cartera/depurar", "texto_enlace": "Depurar",
             "nivel": "media"}]
