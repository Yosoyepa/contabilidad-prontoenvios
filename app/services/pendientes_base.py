"""Revisiones base de Pendientes (F03). El registro y el formato de cada linea estan en services/pendientes.py.

Operacion diaria (miran desde ctx.desde_uso: la historia importada no llena la lista):
    caja_sin_cerrar     alta   admin y cajero   dias con movimientos registrados en el programa (no importados) y sin
                                                cierre, antes de hoy; no los de meses cerrados (no se pueden cerrar)
    guias_repetidas     media  admin            guias con mas de una venta vigente, alguna en los ultimos 7 dias
    diferencias_caja    media  admin            cuadres con sobrante o faltante desde aviso_diferencia_caja (0 = toda
                                                diferencia), ultimos 60 dias. Si la base del dia cambio despues del
                                                cierre (caja.bases_tras_cierre), la diferencia de ahora (QA1-cifras-02)
    gastos_sin_soporte  media  admin y cajero   gastos desde aviso_soporte_desde (0 = no avisar) sin soporte, de este mes
                                                y del anterior; el cajero, solo los que el registro. Las entregas a la
                                                propietaria no son gastos.
Cartera y saldos (miran todo):
    cartera_vencida     media  admin            creditos con cliente de mas de cartera_plazo_dias sin cobrar
    cuentas_sin_saldo   baja   admin            cuentas activas sin saldo inicial (fecha_saldo_inicial vacia); el enlace
                                                abre el cuadro de los saldos iniciales (/cuentas?saldos=partida)

Las fechas de las frases van con palabras (texto_dia: «del martes 17 de febrero», con el año si no es el de hoy; «de
hoy»): dd/mm/aaaa es solo para las tablas.
"""
from __future__ import annotations

import sqlite3
from urllib.parse import quote, urlencode

from .. import db
from ..util import con_punto, pesos
from . import caja, periodos
from .abonos import SALDO
from .cartera import PENDIENTE
from .pendientes import Contexto, cantidad, enumerar, revision, texto_dia

# Venta = ingreso que no es cobro de cartera (las ventas a credito tambien son venta del dia)
_VENDIDO = "CASE WHEN m.tipo = 'ingreso' AND COALESCE(k.clave, '') <> 'recaudo' THEN m.valor ELSE 0 END"
_NO_ES_GASTO = "(m.origen = 'cierre' OR COALESCE(k.clave, '') = 'propietaria')"


# ---------------------------------------------------------------------------------------------------------------------
# Caja sin cerrar
# ---------------------------------------------------------------------------------------------------------------------
def dias_sin_cerrar(conn: sqlite3.Connection, ctx: Contexto) -> list[dict]:
    """[{fecha, registros, vendido}] del mas antiguo al mas reciente (ver el comentario del modulo)."""
    if not ctx.desde_uso:
        return []
    filas = db.filas(conn, f"""
        SELECT m.fecha, COUNT(*) AS registros, COALESCE(SUM({_VENDIDO}), 0) AS vendido
        FROM movimientos m
        LEFT JOIN categorias k ON k.id = m.categoria_id
        LEFT JOIN cierres c ON c.fecha = m.fecha
        WHERE m.fecha >= ? AND m.fecha < ? AND m.anulado = 0 AND m.importacion_id IS NULL
          AND COALESCE(c.cerrado, 0) = 0
        GROUP BY m.fecha ORDER BY m.fecha""", (ctx.desde_uso, ctx.hoy))
    if not filas:
        return []
    cerrados = periodos.cerrados(conn)
    return [f for f in filas if periodos.anio_mes(f["fecha"]) not in cerrados]


def fechas_sin_cerrar(conn: sqlite3.Connection, usuario: dict | None, hoy: str | None = None,
                      limite: int = 10) -> list[str]:
    """Para /api/tablero (clave dias_sin_cerrar del Inicio anterior): las `limite` mas recientes, de la mas nueva a la
    mas vieja. Es la misma regla de la revision caja_sin_cerrar."""
    filas = dias_sin_cerrar(conn, Contexto(conn, usuario, hoy))
    return [f["fecha"] for f in reversed(filas)][:limite]


def _registros_y_venta(registros: int, vendido: int) -> str:
    texto = cantidad(registros, "registro", "registros")
    return f"{texto} y {pesos(vendido)} vendido" if vendido else f"{texto}, sin ventas"


@revision("caja_sin_cerrar", roles=("admin", "cajero"), orden=10)
def caja_sin_cerrar(conn: sqlite3.Connection, ctx: Contexto) -> list[dict]:
    dias = dias_sin_cerrar(conn, ctx)
    if not dias:
        return []
    primero = dias[0]
    registros = sum(d["registros"] for d in dias)
    vendido = sum(d["vendido"] for d in dias)
    if len(dias) == 1:
        titulo = f"Cerrar la caja del {texto_dia(primero['fecha'], ctx.hoy)}"
        detalle = f"Quedó abierta: {_registros_y_venta(registros, vendido)}."
    else:
        titulo = f"Cerrar la caja de {cantidad(len(dias), 'día', 'días')}"
        detalle = (f"Empiece por el más antiguo, el {texto_dia(primero['fecha'], ctx.hoy)}. Entre todos suman "
                   f"{_registros_y_venta(registros, vendido)}.")
    return [{"nivel": "alta", "titulo": titulo, "detalle": detalle, "cantidad": len(dias), "valor": vendido,
             "enlace": f"/caja/{primero['fecha']}", "texto_enlace": "Cerrar"}]


# ---------------------------------------------------------------------------------------------------------------------
# Guias registradas mas de una vez
# ---------------------------------------------------------------------------------------------------------------------
@revision("guias_repetidas", orden=20)
def guias_repetidas(conn: sqlite3.Connection, ctx: Contexto) -> list[dict]:
    if not ctx.desde_uso:
        return []
    desde = max(ctx.dias_antes(6), ctx.desde_uso)             # 7 dias contando hoy
    # misma regla del 409 al registrar (web/movimientos.guia_ya_registrada): ventas vigentes, no cobros de cartera
    filas = db.filas(conn, """
        SELECT m.guia, COUNT(*) AS veces, SUM(m.valor) AS valor, MAX(m.fecha) AS ultima,
               GROUP_CONCAT(m.fecha, '|') AS fechas
        FROM movimientos m LEFT JOIN categorias k ON k.id = m.categoria_id
        WHERE m.guia IN (SELECT r.guia FROM movimientos r
                         WHERE r.fecha BETWEEN ? AND ? AND r.guia IS NOT NULL AND r.guia <> ''
                           AND r.tipo = 'ingreso' AND r.anulado = 0)
          AND m.tipo = 'ingreso' AND m.anulado = 0 AND COALESCE(k.clave, '') <> 'recaudo'
        GROUP BY m.guia HAVING COUNT(*) > 1
        ORDER BY ultima DESC, m.guia""", (desde, ctx.hoy))
    if not filas:
        return []
    if len(filas) == 1:
        g = filas[0]
        # los dias con palabras (PE-22): «del lunes 16 de marzo y de hoy»; un dia con varias ventas se dice una vez
        dias = sorted({f[:10] for f in g["fechas"].split("|")})
        cuando = ["de hoy" if f == ctx.hoy else f"del {texto_dia(f, ctx.hoy)}" for f in dias]
        return [{"titulo": f"Revisar la guía {g['guia']}: está registrada {g['veces']} veces",
                 "detalle": f"Ventas {enumerar(cuando, maximo=4)} por {pesos(g['valor'])} en total.",
                 "cantidad": 1, "enlace": f"/movimientos?q={quote(g['guia'])}&todas=1", "texto_enlace": "Ver"}]
    return [{"titulo": f"Revisar {cantidad(len(filas), 'guía', 'guías')} registradas más de una vez",
             "detalle": f"En los últimos 7 días: {enumerar([g['guia'] for g in filas])}.",
             "cantidad": len(filas), "enlace": f"/movimientos?q={quote(filas[0]['guia'])}&todas=1",
             "texto_enlace": "Ver la primera"}]


# ---------------------------------------------------------------------------------------------------------------------
# Cuadres con diferencia
# ---------------------------------------------------------------------------------------------------------------------
def bases_tras_cierre(conn: sqlite3.Connection, ctx: Contexto, desde: str) -> dict[str, dict]:
    """caja.bases_tras_cierre(desde, hoy), una sola vez por lista de Pendientes: la leen diferencias_caja y
    caja_cambio_tras_cierre (pendientes_caja.py) con el mismo rango."""
    memo = ctx.__dict__.setdefault("_bases_tras_cierre", {}) if hasattr(ctx, "__dict__") else {}
    if desde not in memo:
        memo[desde] = caja.bases_tras_cierre(conn, desde, ctx.hoy)
    return memo[desde]


@revision("diferencias_caja", orden=30)
def diferencias_caja(conn: sqlite3.Connection, ctx: Contexto) -> list[dict]:
    if not ctx.desde_uso:
        return []
    umbral = max(ctx.config.entero("aviso_diferencia_caja"), 1)      # 0 = cualquier diferencia
    desde = max(ctx.dias_antes(60), ctx.desde_uso)
    if desde > ctx.hoy:
        return []
    filas = db.filas(conn, """SELECT fecha, COALESCE(diferencia, 0) AS diferencia FROM cierres
                              WHERE cerrado = 1 AND fecha BETWEEN ? AND ? ORDER BY fecha DESC""", (desde, ctx.hoy))
    # QA1-cifras-02: el día cuya base cambió después del cierre va con la diferencia de ahora, la que dice su caja (si
    # con la base de ahora cuadra, no hay nada que revisar aquí; «Revisar la caja del …» avisa que cambió)
    bases = bases_tras_cierre(conn, ctx, desde) if filas else {}
    for f in filas:
        if f["fecha"] in bases:
            f["diferencia"] = bases[f["fecha"]]["diferencia_ahora"]
    filas = [f for f in filas if abs(f["diferencia"]) >= umbral]
    if not filas:
        return []
    reciente = filas[0]
    faltante = sum(-f["diferencia"] for f in filas if f["diferencia"] < 0)
    sobrante = sum(f["diferencia"] for f in filas if f["diferencia"] > 0)
    if len(filas) == 1:
        d = reciente["diferencia"]
        titulo = f"Revisar el cuadre del {texto_dia(reciente['fecha'], ctx.hoy)}"
        detalle = f"Faltaron {pesos(-d)} en la caja." if d < 0 else f"Sobraron {pesos(d)} en la caja."
    else:
        partes = ([f"faltaron {pesos(faltante)}"] if faltante else []) + ([f"sobraron {pesos(sobrante)}"]
                                                                          if sobrante else [])
        titulo = f"Revisar {len(filas)} cuadres de caja con diferencia"
        detalle = (f"En los últimos 60 días {' y '.join(partes)}. El más reciente es del "
                   f"{texto_dia(reciente['fecha'], ctx.hoy)}.")
    return [{"titulo": titulo, "detalle": detalle, "cantidad": len(filas), "valor": faltante + sobrante,
             "enlace": f"/caja/{reciente['fecha']}", "texto_enlace": "Ver cuadre"}]


# ---------------------------------------------------------------------------------------------------------------------
# Cartera vencida
# ---------------------------------------------------------------------------------------------------------------------
@revision("cartera_vencida", orden=40)
def cartera_vencida(conn: sqlite3.Connection, ctx: Contexto) -> list[dict]:
    plazo = ctx.config.entero("cartera_plazo_dias")
    filas = db.filas(conn, f"""
        SELECT m.tercero_id, t.nombre, COUNT(*) AS creditos, SUM({SALDO}) AS valor, MIN(m.fecha) AS desde
        FROM movimientos m JOIN terceros t ON t.id = m.tercero_id
        WHERE {PENDIENTE} AND m.fecha < ?
        GROUP BY m.tercero_id ORDER BY valor DESC, t.nombre""", (ctx.dias_antes(plazo),))
    if not filas:
        return []
    total = sum(f["valor"] for f in filas)
    creditos = sum(f["creditos"] for f in filas)
    antiguo = texto_dia(min(f["desde"] for f in filas), ctx.hoy)      # «martes 17 de febrero» (PE-22)
    if len(filas) == 1:
        c = filas[0]
        return [{"titulo": f"Cobrar los créditos vencidos de {c['nombre']}",
                 "detalle": (f"Debe {pesos(total)} en {cantidad(creditos, 'crédito', 'créditos')} con más de "
                             f"{plazo} días; el más antiguo es del {antiguo}."),
                 "cantidad": 1, "valor": total, "enlace": f"/cartera?cliente={c['tercero_id']}",
                 "texto_enlace": "Cobrar"}]
    return [{"titulo": f"Cobrar a {len(filas)} clientes con créditos de más de {plazo} días",
             "detalle": (f"Deben {pesos(total)} en {cantidad(creditos, 'crédito', 'créditos')}; el más antiguo es "
                         f"del {antiguo}."),
             "cantidad": len(filas), "valor": total, "enlace": "/cartera", "texto_enlace": "Ver cartera"}]


# ---------------------------------------------------------------------------------------------------------------------
# Gastos sin soporte
# ---------------------------------------------------------------------------------------------------------------------
@revision("gastos_sin_soporte", roles=("admin", "cajero"), orden=50)
def gastos_sin_soporte(conn: sqlite3.Connection, ctx: Contexto) -> list[dict]:
    umbral = ctx.config.entero("aviso_soporte_desde")
    if umbral <= 0 or not ctx.desde_uso:
        return []
    desde = max(ctx.primer_dia_mes_anterior(), ctx.desde_uso)
    params: list = [umbral, desde, ctx.hoy]
    propios = ""
    if not ctx.es_admin:
        propios = " AND m.creado_por = ?"
        params.append(ctx.usuario_id)
    filas = db.filas(conn, f"""
        SELECT m.id, m.fecha, m.valor, m.descripcion, k.nombre AS categoria
        FROM movimientos m LEFT JOIN categorias k ON k.id = m.categoria_id
        WHERE m.tipo = 'egreso' AND m.anulado = 0 AND m.valor >= ? AND m.fecha BETWEEN ? AND ?
          AND NOT {_NO_ES_GASTO}
          AND NOT EXISTS (SELECT 1 FROM adjuntos a WHERE a.movimiento_id = m.id AND a.borrado_en IS NULL){propios}
        ORDER BY m.fecha, m.id""", params)
    if not filas:
        return []
    total = sum(f["valor"] for f in filas)
    if len(filas) == 1:
        g = filas[0]
        que = g["descripcion"] or g["categoria"] or "Sin descripción"
        return [{"titulo": f"Adjuntar el soporte de un gasto de {pesos(g['valor'])}",
                 "detalle": f"«{que}», del {texto_dia(g['fecha'], ctx.hoy)}.",
                 "cantidad": 1, "valor": total, "enlace": f"/caja/{g['fecha']}", "texto_enlace": "Adjuntar"}]
    if ctx.permisos.get("movimientos", True):
        enlace = "/movimientos?" + urlencode({"tipo": "gasto", "soporte": "sin", "valor_min": umbral,
                                              "desde": desde, "hasta": ctx.hoy})
        texto = "Ver gastos"
    else:                       # sin la casilla «movimientos» la pantalla Movimientos lo llevaria a la caja de hoy
        enlace, texto = f"/caja/{filas[0]['fecha']}", "Adjuntar"
    return [{"titulo": f"Adjuntar el soporte de {len(filas)} gastos",
             "detalle": f"Son gastos de {pesos(umbral)} o más de este mes y del anterior; suman {pesos(total)}.",
             "cantidad": len(filas), "valor": total, "enlace": enlace, "texto_enlace": texto}]


# ---------------------------------------------------------------------------------------------------------------------
# Cuentas sin saldo inicial
# ---------------------------------------------------------------------------------------------------------------------
# Abre de una vez en Bancos y Nequi el cuadro «¿Con cuánto empezó el día cada cuenta?», con lo que propone el programa
# (PE-22; la misma direccion de la puesta en marcha). La revision es solo de la administradora, que es quien lo usa.
ENLACE_SALDOS = "/cuentas?saldos=partida"


@revision("cuentas_sin_saldo", orden=90)
def cuentas_sin_saldo(conn: sqlite3.Connection, ctx: Contexto) -> list[dict]:
    nombres = [r[0] for r in conn.execute(
        """SELECT nombre FROM cuentas WHERE activa = 1 AND COALESCE(TRIM(fecha_saldo_inicial), '') = ''
           ORDER BY orden, id""")]
    if not nombres:
        return []
    if len(nombres) == 1:
        return [{"nivel": "baja", "titulo": f"Poner el saldo inicial de {nombres[0]}",
                 "detalle": "Sin él, el saldo de la cuenta no se puede calcular.", "cantidad": 1,
                 "enlace": ENLACE_SALDOS, "texto_enlace": "Poner saldo"}]
    # Un nombre puede traer su punto («Banco Ejemplo S.A.»): con_punto no lo repite (QA1-administradora-15)
    return [{"nivel": "baja", "titulo": f"Poner el saldo inicial de {len(nombres)} cuentas",
             "detalle": (f"{con_punto(enumerar(nombres, maximo=6))} Sin él, el saldo de cada cuenta no se puede "
                         "calcular."),
             "cantidad": len(nombres), "enlace": ENLACE_SALDOS, "texto_enlace": "Poner saldos"}]
