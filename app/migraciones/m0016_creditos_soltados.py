"""Movimientos: el pago que soltó sus créditos al anularse ya no se restaura (PE-31).

- movimientos.creditos_soltados: al anular un pago de créditos (services/movimientos.anular) sus créditos vuelven a
  quedar pendientes y aquí queda la lista de sus números (JSON, por ejemplo «[12, 15]»). Con ella el pago no se
  restaura: restaurarlo lo dejaría como pago de crédito con sus créditos pendientes, Cartera pediría otra vez lo ya
  pagado y el dinero entraría dos veces. Se registra de nuevo desde Cartera.
Solo agrega una columna vacía: no cambia nada de lo que ya existe (los pagos anulados antes de este cambio no dicen
qué créditos soltaron; los de Cartera, origen «cobro», ya no se restauraban).
"""
from __future__ import annotations

from . import agregar_columna

NOMBRE = "m0016_creditos_soltados"


def columna_nueva(conn) -> None:
    agregar_columna(conn, "movimientos", "creditos_soltados",
                    "TEXT CHECK (creditos_soltados IS NULL OR (json_valid(creditos_soltados) "
                    "AND substr(creditos_soltados, 1, 1) = '['))")


PASOS = [columna_nueva]
