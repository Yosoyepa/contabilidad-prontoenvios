"""Pendientes del area Movimientos (F03 + F09): los gastos de este mes que quedaron sin clasificar.

Cuenta los gastos del mes en curso que estan sin categoria o en «Otros gastos» o «Pagos a personal» sin que una
persona ni una regla con criterio los haya clasificado (services/gastos.py). Desde MINIMO gastos, para no llenar la
lista por uno o dos. El enlace abre «Clasificar gastos» con el mes.
"""
from __future__ import annotations

import sqlite3
from urllib.parse import urlencode

from ..util import pesos
from . import gastos
from .pendientes import Contexto, revision

MINIMO = 5


@revision("gastos_sin_clasificar", roles=("admin",), orden=60)
def gastos_sin_clasificar(conn: sqlite3.Connection, ctx: Contexto) -> list[dict]:
    desde = ctx.hoy[:8] + "01"
    n, total = gastos.sin_clasificar(conn, desde, ctx.hoy)
    if n < MINIMO:
        return []
    return [{"titulo": f"Clasificar {n} gastos de este mes",
             "detalle": f"Suman {pesos(total)}. Quedaron sin categoría o en «Otros gastos» o «Pagos a personal».",
             "cantidad": n, "valor": total,
             "enlace": "/movimientos/clasificar?" + urlencode({"desde": desde, "hasta": ctx.hoy}),
             "texto_enlace": "Clasificar", "nivel": "media"}]
