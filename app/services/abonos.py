"""Abonos en Cartera: lo que cada pago le dio a cada guía a crédito (tabla pagos_creditos, migración m0018_abonos).

MODELO
- Una «parte» es lo que un pago le dio a una guía: (pago_id, credito_id, valor mayor que 0, fecha = la del pago). Un
  pago completo de una guía es una parte por su saldo; un abono, una parte menor que el saldo.
- Saldo de una guía = su valor menos la suma de sus partes («abonado»). Está pendiente mientras no tenga cobrado_en
  (PENDIENTE, la misma condición de cartera.PENDIENTE); «con abonos» si está pendiente y tiene partes (CON_ABONOS).
- cobrado_en, pagado_con_id y saldado_lote siguen en movimientos y siguen diciendo si una guía está pagada; las partes
  dicen cuánto se abonó. Para las guías pagadas con pagos solo recalcular() escribe esas columnas:
      guía pendiente (saldo > 0)         cobrado_en NULL                  pagado_con_id NULL
      pagada con pagos (partes = valor)  fecha de la última parte         pago de la última parte, por (fecha, pago_id)
      dada por pagada (saldado_lote)     la fecha del lote                NULL         (recalcular no la toca)
- Invariantes (revisar_invariantes, para las pruebas): I1 las partes de una guía no pasan de su valor; I2 una guía no
  anulada ni dada por pagada tiene cobrado_en si y solo si sus partes suman su valor; I3 pagado_con_id es el pago de
  la última parte de una guía pagada y NULL en las demás; I4 cada parte tiene la fecha de su pago, que es un ingreso
  vigente que no es crédito; I5 una guía anulada no tiene partes; I6 una guía dada por pagada no tiene partes con
  fecha posterior a esa. Valen para lo que el programa escribe desde la migración: lo que ella dejó como estaba (un
  crédito que apunta a un pago sin tener partes) se lee como hoy (pagado completo por ese pago, si tiene cobrado_en),
  recalcular no lo toca, y quitar_pago y mover_fecha lo tratan como hoy.
- Una guía de $ 0 no recibe partes (una parte es mayor que 0): aplicar la deja pagada con el pago, sin parte.

USO
- Las expresiones SQL usan el alias `m` para el crédito (ABONADO, SALDO, CON_ABONOS, abonado_al, saldo_al); ES_ABONO,
  `c` para el crédito y `pc` para la parte. abonado_al y saldo_al reciben el parámetro con nombre de la fecha de corte.
- Las funciones reciben la conexión y no confirman nada: las llaman los servicios dentro de su transacción
  (db.transaccion), que revisan antes lo suyo (mes cerrado, fechas, lo que la pantalla mostró) y escriben la bitácora.
- Solo importa de app/db.py y app/util.py: lo usan movimientos.py (que cartera.py importa) y los demás servicios.
"""
from __future__ import annotations

import json
import sqlite3
from typing import Iterable

from ..db import escalar, fila, filas
from ..util import ErrorValidacion, fecha_corta, formato_pesos, normalizar_fecha

# La condición de cartera.PENDIENTE, escrita aquí y no importada (cartera.py importa movimientos.py, que usa este
# módulo). test_abonos_modelo.py revisa que sea la misma.
PENDIENTE = "m.es_credito = 1 AND m.anulado = 0 AND m.cobrado_en IS NULL"

# Expresiones SQL (alias m = el crédito)
ABONADO = "COALESCE((SELECT SUM(pc.valor) FROM pagos_creditos pc WHERE pc.credito_id = m.id), 0)"
SALDO = f"(m.valor - {ABONADO})"

# «Crédito con abonos» (R1): pendiente y con alguna parte
CON_ABONOS = f"({PENDIENTE} AND EXISTS (SELECT 1 FROM pagos_creditos pc WHERE pc.credito_id = m.id))"


def abonado_al(marca: str = ":corte") -> str:
    """Lo abonado con pagos de esa fecha o antes. `marca` es el parámetro con nombre de la consulta."""
    return ("COALESCE((SELECT SUM(pc.valor) FROM pagos_creditos pc "
            f"WHERE pc.credito_id = m.id AND pc.fecha <= {marca}), 0)")


def saldo_al(marca: str = ":corte") -> str:
    """Lo que la guía debía al final de esa fecha: su valor menos lo abonado hasta ese día (R13)."""
    return f"(m.valor - {abonado_al(marca)})"


# Una parte (alias pc) es abono si no fue la que terminó de pagar la guía (alias c)
ES_ABONO = "(c.pagado_con_id IS NOT pc.pago_id)"

# Lo que la guía de la parte `pc` recibió antes de ella, por (fecha, pago_id): las mismas cifras cada vez (R17)
_ANTES_DE_LA_PARTE = """COALESCE((SELECT SUM(o.valor) FROM pagos_creditos o WHERE o.credito_id = pc.credito_id
                          AND (o.fecha < pc.fecha OR (o.fecha = pc.fecha AND o.pago_id < pc.pago_id))), 0)"""

# Crédito pagado que apunta a su pago sin tener partes (lo que la migración dejó como estaba, una guía de $ 0): se lee
# como pagado completo por ese pago
_PAGADO_SIN_PARTES = ("m.es_credito = 1 AND m.anulado = 0 AND m.cobrado_en IS NOT NULL "
                      "AND NOT EXISTS (SELECT 1 FROM pagos_creditos x WHERE x.credito_id = m.id)")

_SOLTAR = ("UPDATE movimientos SET pagado_con_id = NULL, "
           "cobrado_en = CASE WHEN saldado_lote IS NULL THEN NULL ELSE cobrado_en END")


def _ids(ids: Iterable[int] | None) -> list[int]:
    """Números sin repetir, en el orden en que llegan."""
    return list(dict.fromkeys(int(i) for i in (ids or []) if i is not None))


def _nombre(guia, credito_id) -> str:
    return str(guia or credito_id)


# ---------------------------------------------------------------------------------------------------------------------
# Escribir
# ---------------------------------------------------------------------------------------------------------------------
def recalcular(conn: sqlite3.Connection, credito_ids: Iterable[int]) -> list[int]:
    """Deja cobrado_en y pagado_con_id de esas guías como dicen sus partes (la tabla del comentario del módulo). No toca
    las anuladas, las dadas por pagadas, las de $ 0 ni las que apuntan a un pago sin tener partes (lo que la migración
    dejó como estaba: se lee como hoy). Devuelve las que cambiaron. ErrorValidacion si las partes de una guía pasaran de
    su valor (no debe ocurrir: aplicar lo revisa, R2)."""
    ids = _ids(credito_ids)
    if not ids:
        return []
    guias = filas(conn, """
        SELECT m.id, m.guia, m.valor, m.cobrado_en, m.pagado_con_id,
               COALESCE((SELECT SUM(pc.valor) FROM pagos_creditos pc WHERE pc.credito_id = m.id), 0) AS abonado,
               (SELECT pc.pago_id FROM pagos_creditos pc WHERE pc.credito_id = m.id
                ORDER BY pc.fecha DESC, pc.pago_id DESC LIMIT 1) AS ultimo_pago,
               (SELECT pc.fecha FROM pagos_creditos pc WHERE pc.credito_id = m.id
                ORDER BY pc.fecha DESC, pc.pago_id DESC LIMIT 1) AS ultima_fecha
        FROM movimientos m
        WHERE m.id IN (SELECT value FROM json_each(?)) AND m.es_credito = 1 AND m.anulado = 0
          AND m.saldado_lote IS NULL AND m.valor > 0
        ORDER BY m.id""", (json.dumps(ids),))
    cambiadas = []
    for g in guias:
        if g["ultimo_pago"] is None and g["pagado_con_id"] is not None:
            continue                    # sin partes y apuntando a un pago: lo que la migración dejó como estaba
        if g["abonado"] > g["valor"]:
            raise ErrorValidacion(f"Los pagos de la guía {_nombre(g['guia'], g['id'])} sumarían "
                                  f"{formato_pesos(g['abonado'])}, más de lo que vale ({formato_pesos(g['valor'])}).")
        nuevo = (g["ultima_fecha"], g["ultimo_pago"]) if g["abonado"] == g["valor"] else (None, None)
        if (g["cobrado_en"], g["pagado_con_id"]) != nuevo:
            conn.execute("UPDATE movimientos SET cobrado_en = ?, pagado_con_id = ? WHERE id = ?", (*nuevo, g["id"]))
            cambiadas.append(g["id"])
    return cambiadas


def aplicar(conn: sqlite3.Connection, pago_id: int, partes: Iterable, usuario_id: int | None = None) -> list[int]:
    """Le da a cada guía su parte del pago y recalcula esas guías (R2).

    `partes`: [(credito_id, valor)] o [{"credito_id", "valor"}]; las de una misma guía se suman. Cada guía debe estar
    pendiente («Algún crédito ya no está pendiente. Actualice la página.», el texto de hoy) y ninguna parte pasa de lo
    que la guía debe en ese momento. Una parte de $ 0 no se guarda: la guía que debe no entra en el pago y una guía de
    $ 0 queda pagada con él. La fecha de las partes es la del pago. Lo que la pantalla mostró (R19) lo revisa quien
    llama, antes. Devuelve las guías que entraron en el pago, en el orden en que llegaron."""
    pago = fila(conn, "SELECT id, fecha, tipo, es_credito, anulado FROM movimientos WHERE id = ?", (pago_id,))
    if not pago or pago["anulado"] or pago["tipo"] != "ingreso" or pago["es_credito"]:
        raise ErrorValidacion("El pago ya no existe o fue anulado.")
    fecha = normalizar_fecha(str(pago["fecha"])[:10], "fecha del pago")
    por_guia: dict[int, int] = {}
    for parte in partes or []:
        credito, valor = (parte.get("credito_id"), parte.get("valor")) if isinstance(parte, dict) else parte
        try:
            credito, valor = int(credito), int(valor)
        except (TypeError, ValueError):
            raise ErrorValidacion("Lo que recibe cada guía debe ser un número entero de pesos.") from None
        if valor < 0:
            raise ErrorValidacion("Lo que recibe cada guía debe ser un número entero de pesos, desde $ 0.")
        por_guia[credito] = por_guia.get(credito, 0) + valor
    if not por_guia:
        return []
    guias = saldos(conn, list(por_guia))
    if len(guias) < len(por_guia):
        raise ErrorValidacion("Algún crédito ya no está pendiente. Actualice la página.")
    for credito, valor in por_guia.items():
        g = guias[credito]
        if valor > g["saldo"]:
            raise ErrorValidacion(f"A la guía {_nombre(g['guia'], credito)} le tocan {formato_pesos(valor)} y debe "
                                  f"{formato_pesos(g['saldo'])}: no puede recibir más de lo que debe.")
    entraron, con_parte = [], []
    for credito, valor in por_guia.items():
        if valor > 0:
            conn.execute("""INSERT INTO pagos_creditos (pago_id, credito_id, valor, fecha, creado_por)
                            VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT (pago_id, credito_id) DO UPDATE SET valor = valor + excluded.valor""",
                         (pago["id"], credito, valor, fecha, usuario_id))
            con_parte.append(credito)
            entraron.append(credito)
        elif guias[credito]["valor"] == 0:
            conn.execute("UPDATE movimientos SET cobrado_en = ?, pagado_con_id = ? WHERE id = ?",
                         (fecha, pago["id"], credito))
            entraron.append(credito)
    recalcular(conn, con_parte)
    return entraron


def quitar_pago(conn: sqlite3.Connection, pago_id: int) -> list[int]:
    """Borra las partes del pago y recalcula sus guías: cada una vuelve a deber lo que ese pago le dio y conserva sus
    otros abonos (R6). Suelta también, como hoy, los créditos que apuntan al pago sin tener parte (lo que la migración
    dejó como estaba, una guía de $ 0). Una guía dada por pagada sigue dada por pagada. Devuelve, por número, todas
    las guías que tocaba (para creditos_soltados)."""
    con_parte = [r[0] for r in conn.execute("SELECT credito_id FROM pagos_creditos WHERE pago_id = ?", (pago_id,))]
    apuntan = [r[0] for r in conn.execute("SELECT id FROM movimientos WHERE pagado_con_id = ?", (pago_id,))]
    conn.execute("DELETE FROM pagos_creditos WHERE pago_id = ?", (pago_id,))
    conn.execute(f"{_SOLTAR} WHERE pagado_con_id = ?", (pago_id,))
    recalcular(conn, con_parte)
    return sorted(set(con_parte) | set(apuntan))


def mover_fecha(conn: sqlite3.Connection, pago_id: int, fecha) -> list[int]:
    """Pone la fecha nueva del pago en sus partes y recalcula sus guías: la que termina de pagarse puede cambiar (R8).
    A los créditos que apuntan al pago sin tener parte les cambia cobrado_en, como hoy. Una guía dada por pagada no
    puede quedar con un abono posterior a esa fecha (I6). Las demás revisiones (la guía más reciente, los meses
    cerrados) y la fecha del movimiento son de quien cambia el pago. Devuelve las guías que tocaba."""
    fecha = normalizar_fecha(fecha, "fecha del pago")
    dada = fila(conn, """SELECT m.id, m.guia, substr(m.cobrado_en, 1, 10) AS cobrado_en
                         FROM pagos_creditos pc JOIN movimientos m ON m.id = pc.credito_id
                         WHERE pc.pago_id = ? AND m.saldado_lote IS NOT NULL AND substr(m.cobrado_en, 1, 10) < ?
                         ORDER BY m.cobrado_en, m.id LIMIT 1""", (pago_id, fecha))
    if dada:
        raise ErrorValidacion(f"La guía {_nombre(dada['guia'], dada['id'])} se dio por pagada el "
                              f"{fecha_corta(dada['cobrado_en'])}: este pago no puede quedar con una fecha posterior.")
    con_parte = [r[0] for r in conn.execute("SELECT credito_id FROM pagos_creditos WHERE pago_id = ?", (pago_id,))]
    conn.execute("UPDATE pagos_creditos SET fecha = ? WHERE pago_id = ? AND fecha IS NOT ?", (fecha, pago_id, fecha))
    sin_parte = [r[0] for r in conn.execute(
        f"SELECT m.id FROM movimientos m WHERE m.pagado_con_id = ? AND m.saldado_lote IS NULL AND {_PAGADO_SIN_PARTES}",
        (pago_id,))]
    for credito in sin_parte:
        conn.execute("UPDATE movimientos SET cobrado_en = ? WHERE id = ? AND cobrado_en IS NOT ?", (fecha, credito, fecha))
    recalcular(conn, con_parte)
    return sorted(set(con_parte) | set(sin_parte))


# ---------------------------------------------------------------------------------------------------------------------
# Leer
# ---------------------------------------------------------------------------------------------------------------------
def saldos(conn: sqlite3.Connection, credito_ids: Iterable[int]) -> dict[int, dict]:
    """Lo que debe ahora cada guía pendiente de esas: {id: {id, valor, abonado, saldo, fecha, guia, tercero_id}}, de la
    más antigua a la más reciente (fecha, id). Las que no están pendientes no vienen."""
    ids = _ids(credito_ids)
    if not ids:
        return {}
    guias = filas(conn, f"""
        SELECT m.id, m.valor, {ABONADO} AS abonado, substr(m.fecha, 1, 10) AS fecha, m.guia, m.tercero_id
        FROM movimientos m WHERE m.id IN (SELECT value FROM json_each(?)) AND {PENDIENTE}
        ORDER BY substr(m.fecha, 1, 10), m.id""", (json.dumps(ids),))
    return {g["id"]: {"id": g["id"], "valor": g["valor"], "abonado": g["abonado"], "saldo": g["valor"] - g["abonado"],
                      "fecha": g["fecha"], "guia": g["guia"], "tercero_id": g["tercero_id"]} for g in guias}


def repartir(guias, valor) -> list[tuple[int, int]]:
    """Reparte `valor` entre las guías de la más antigua a la más reciente, por (fecha, id): cada una recibe hasta su
    saldo y las que quedarían en 0 no entran (R3). `guias`: lo que devuelve saldos() o una lista de dicts con id (o
    credito_id), fecha y saldo. ErrorValidacion si el valor es menor que 1 o pasa de lo que deben (R4)."""
    lista = list(guias.values()) if isinstance(guias, dict) else list(guias or [])
    orden = sorted(({"id": int(g["id"] if "id" in g else g["credito_id"]), "fecha": str(g.get("fecha") or "")[:10],
                     "saldo": max(0, int(g.get("saldo") or 0))} for g in lista), key=lambda g: (g["fecha"], g["id"]))
    try:
        valor = int(valor)
    except (TypeError, ValueError):
        raise ErrorValidacion("Escriba un valor mayor que cero.") from None
    if valor < 1:
        raise ErrorValidacion("Escriba un valor mayor que cero.")
    total = sum(g["saldo"] for g in orden)
    if valor > total:
        raise ErrorValidacion(f"El valor es mayor que lo que deben las guías marcadas ({formato_pesos(total)}). "
                              f"Devuelva el cambio y registre {formato_pesos(total)}.")
    partes, queda = [], valor
    for g in orden:
        parte = min(g["saldo"], queda)
        if parte > 0:
            partes.append((g["id"], parte))
            queda -= parte
    return partes


def partes_de_pago(conn: sqlite3.Connection, pago_id: int) -> list[dict]:
    """Lo que el pago le dio a cada guía, de la guía más antigua a la más reciente: credito_id, guia, fecha y valor de
    la guía, tercero_id, parte, debia (antes de este pago, contando las partes anteriores por (fecha, pago_id)), queda
    y termino (si la terminó de pagar). Las mismas cifras cada vez que se imprime (R17)."""
    guias = filas(conn, f"""
        SELECT m.id AS credito_id, m.guia, substr(m.fecha, 1, 10) AS fecha, m.valor, m.tercero_id, pc.valor AS parte,
               m.valor - {_ANTES_DE_LA_PARTE} AS debia
        FROM pagos_creditos pc JOIN movimientos m ON m.id = pc.credito_id
        WHERE pc.pago_id = :pago
        UNION ALL
        SELECT m.id, m.guia, substr(m.fecha, 1, 10), m.valor, m.tercero_id, m.valor, m.valor
        FROM movimientos m WHERE m.pagado_con_id = :pago AND {_PAGADO_SIN_PARTES}
        ORDER BY fecha, credito_id""", {"pago": pago_id})
    for g in guias:
        g["queda"] = g["debia"] - g["parte"]
        g["termino"] = g["queda"] <= 0
    return guias


def partes_de_credito(conn: sqlite3.Connection, credito_id: int) -> list[dict]:
    """Los pagos de una guía, por (fecha, pago_id): pago_id, fecha, parte, cuenta, cuenta_id, origen, debia, queda y
    termino (si la terminó de pagar)."""
    pagos = filas(conn, f"""
        SELECT pc.pago_id AS pago_id, pc.fecha AS fecha, pc.valor AS parte, cu.nombre AS cuenta, p.cuenta_id, p.origen,
               m.valor - {_ANTES_DE_LA_PARTE} AS debia
        FROM pagos_creditos pc JOIN movimientos m ON m.id = pc.credito_id
             JOIN movimientos p ON p.id = pc.pago_id LEFT JOIN cuentas cu ON cu.id = p.cuenta_id
        WHERE pc.credito_id = :credito
        UNION ALL
        SELECT p.id, substr(m.cobrado_en, 1, 10), m.valor, cu.nombre, p.cuenta_id, p.origen, m.valor
        FROM movimientos m JOIN movimientos p ON p.id = m.pagado_con_id LEFT JOIN cuentas cu ON cu.id = p.cuenta_id
        WHERE m.id = :credito AND {_PAGADO_SIN_PARTES}
        ORDER BY fecha, pago_id""", {"credito": credito_id})
    for p in pagos:
        p["queda"] = p["debia"] - p["parte"]
        p["termino"] = p["queda"] <= 0
    return pagos


def resumen_credito(conn: sqlite3.Connection, credito_id: int) -> dict | None:
    """{valor, abonado, saldo, n_pagos, primer_pago, ultimo_pago, pendiente} de una guía (None si no es un crédito).
    saldo es 0 si no está pendiente (pagada, dada por pagada o anulada)."""
    c = fila(conn, "SELECT valor, es_credito, anulado, cobrado_en FROM movimientos WHERE id = ?", (credito_id,))
    if not c or not c["es_credito"]:
        return None
    pagos = partes_de_credito(conn, credito_id)
    abonado = sum(p["parte"] for p in pagos)
    pendiente = not c["anulado"] and c["cobrado_en"] is None
    return {"valor": c["valor"], "abonado": abonado, "saldo": c["valor"] - abonado if pendiente else 0,
            "n_pagos": len(pagos), "primer_pago": pagos[0]["fecha"] if pagos else None,
            "ultimo_pago": pagos[-1]["fecha"] if pagos else None, "pendiente": pendiente}


def revisar_invariantes(conn: sqlite3.Connection) -> list[str]:
    """Lo que no cumple las invariantes I1 a I6 (ver el comentario del módulo), una frase por caso. Para las pruebas:
    después de cualquier operación debe dar []. No mira las guías de $ 0 (pagadas sin parte)."""
    problemas = []
    for r in conn.execute("""SELECT m.id, m.valor, SUM(pc.valor) FROM pagos_creditos pc
                             JOIN movimientos m ON m.id = pc.credito_id GROUP BY m.id HAVING SUM(pc.valor) > m.valor"""):
        problemas.append(f"I1: las partes de la guía {r[0]} suman {r[2]} y vale {r[1]}")
    for r in conn.execute("""SELECT pc.id, pc.credito_id FROM pagos_creditos pc JOIN movimientos m ON m.id = pc.credito_id
                             WHERE m.es_credito <> 1"""):
        problemas.append(f"I4: la parte {r[0]} es del movimiento {r[1]}, que no es un crédito")
    for r in conn.execute("""
            SELECT m.id, m.valor, m.cobrado_en, m.pagado_con_id,
                   COALESCE((SELECT SUM(pc.valor) FROM pagos_creditos pc WHERE pc.credito_id = m.id), 0),
                   (SELECT pc.pago_id FROM pagos_creditos pc WHERE pc.credito_id = m.id
                    ORDER BY pc.fecha DESC, pc.pago_id DESC LIMIT 1),
                   (SELECT pc.fecha FROM pagos_creditos pc WHERE pc.credito_id = m.id
                    ORDER BY pc.fecha DESC, pc.pago_id DESC LIMIT 1)
            FROM movimientos m
            WHERE m.es_credito = 1 AND m.anulado = 0 AND m.saldado_lote IS NULL AND m.valor > 0"""):
        credito, valor, cobrado_en, pagado_con, abonado, ultimo_pago, ultima_fecha = tuple(r)
        pagada = abonado == valor
        if (cobrado_en is not None) != pagada:
            problemas.append(f"I2: la guía {credito} tiene cobrado_en {cobrado_en!r} y sus partes suman {abonado} de "
                             f"{valor}")
        if pagado_con != (ultimo_pago if pagada else None):
            problemas.append(f"I3: la guía {credito} apunta al pago {pagado_con} y debería apuntar a "
                             f"{ultimo_pago if pagada else None}")
        if pagada and cobrado_en is not None and cobrado_en != ultima_fecha:
            problemas.append(f"I2: la guía {credito} quedó pagada el {cobrado_en} y su última parte es del "
                             f"{ultima_fecha}")
    for r in conn.execute("""SELECT id FROM movimientos
                             WHERE es_credito = 1 AND saldado_lote IS NOT NULL AND pagado_con_id IS NOT NULL"""):
        problemas.append(f"I3: la guía {r[0]} está dada por pagada y apunta a un pago")
    for r in conn.execute("""SELECT pc.id, pc.fecha, p.fecha FROM pagos_creditos pc JOIN movimientos p ON p.id = pc.pago_id
                             WHERE pc.fecha IS NOT substr(p.fecha, 1, 10) OR p.tipo <> 'ingreso' OR p.es_credito <> 0
                                OR p.anulado <> 0"""):
        problemas.append(f"I4: la parte {r[0]} (del {r[1]}) no tiene la fecha de su pago ({r[2]}) o su pago no es un "
                         "ingreso vigente")
    for r in conn.execute("""SELECT DISTINCT m.id FROM pagos_creditos pc JOIN movimientos m ON m.id = pc.credito_id
                             WHERE m.anulado <> 0"""):
        problemas.append(f"I5: la guía anulada {r[0]} tiene partes")
    for r in conn.execute("""SELECT m.id, m.cobrado_en, MAX(pc.fecha) FROM pagos_creditos pc
                             JOIN movimientos m ON m.id = pc.credito_id WHERE m.saldado_lote IS NOT NULL
                             GROUP BY m.id HAVING MAX(pc.fecha) > substr(m.cobrado_en, 1, 10)"""):
        problemas.append(f"I6: la guía {r[0]} se dio por pagada el {r[1]} y tiene una parte del {r[2]}")
    return problemas
