"""Cuentas por cobrar: créditos pendientes por cliente, antigüedad, cobro, recibo, estado de cuenta, recordatorio y la
depuración de la cartera importada (F01, F04).

CONSULTAR
    PENDIENTE                                   condición SQL (alias m) de un crédito vigente sin cobrar
    resumen(conn, hoy=None, plazo=None)         lista por cliente con tramos de antigüedad (F04) y los créditos sin
                                                cliente aparte (REN-06): clientes, sin_cliente, n_clientes (solo
                                                clientes de verdad), total, n_creditos, tramos, vencido, plazo, hoy
    detalle(conn, tercero_id, ...)              créditos pendientes (con días), cobrados, pagos y dados por pagados
                                                (pagos y cobrados, los más recientes; n_pagos y n_cobrados, todos)
    buscar_guia(conn, codigo)                   créditos pendientes de una guía (la pistola), con su cliente
    estado_cuenta(conn, tercero_id, ...)        relación de guías pendientes por mes y, si se pide, los pagos
    recibo(conn, movimiento_id)                 datos del recibo de un pago de créditos (None si no lo es)
    recordatorio(conn, tercero_id, negocio)     texto para copiar (marcas con str.replace, nunca format)

COBRAR
    cobrar(conn, credito_ids, fecha, cuenta_id, usuario_id, descripcion, token_envio=None, valor=None) -> id del pago
    Sin `valor`, paga el saldo de las guías elegidas; con un valor menor, es un ABONO (abonos.repartir, la más antigua
    primero, y abonos.aplicar); nunca más que el saldo. anular_pago lo deshace (abonos.quitar_pago). `descripcion` es la nota opcional:
    va detrás de «Pago de N créditos: guías …». La fecha, desde la del crédito más reciente que paga.

DEPURAR LA CARTERA IMPORTADA (F01, solo administración; todo se puede deshacer)
    pagos_probables(conn)                       créditos con un ingreso posterior de la misma guía (marcados: mismo
                                                valor y otro día; revisar: mismo día o valor distinto). Ni un pago de
                                                Cartera (completo o abono) ni una guía con abonos: unir no es un abono
    enlazar_pagos(conn, pares, usuario_id)      el crédito queda cobrado en la fecha del pago y el pago pasa a
                                                «Recaudo de cartera» (deja de contarse como venta)
    deshacer_enlace(conn, credito_id, ...)      un crédito vuelve a quedar pendiente y el pago recupera su categoría
    vista_previa_saldar / dar_por_pagados       «Dar por pagados los antiguos» con alcance explícito: todos, con
                                                cliente, sin cliente o un cliente; queda un lote (saldado_lote)
    saldar_historico(conn, hasta, tercero_id)   lo de antes (devuelve la cantidad); usa dar_por_pagados
    sin_cliente(conn) / asignar_cliente(...)    créditos sin cliente por mes, con el remitente del reporte propuesto
    deshacer_lote(conn, lote, usuario_id)       deshace un lote (unir pagos, dar por pagados o asignar cliente)
    lotes(conn) / resumen_depuracion(conn)      lo hecho, para «Deshacer», y las cifras del asistente (los cambios
                                                más recientes; n_lotes y lotes_vigentes, todos)
    terminar_depuracion(conn, usuario_id)       guarda cartera_depurada = hoy (Inicio y Pendientes la leen)

Meses cerrados (F14): cobrar revisa la fecha del pago; dar por pagados, la fecha límite (que queda como fecha de
cobro); unir un pago, el mes del pago (cambia su categoría y la fecha de cobro del crédito); asignar cliente, el mes de
cada crédito. Lo de un mes cerrado no se toca: se omite y se dice por qué, o MesCerrado (423).
Además, lo que da una guía por pagada en una fecha (cobrar, dar por pagados, unir un pago) o la devuelve a pendiente
(deshacer, soltar un pago) cambia la cartera al cierre de todo mes cerrado desde esa fecha en adelante: la guía estaba
sin pagar (o ya pagada) al último día de esos meses. Por eso también revisa los meses cerrados DESPUÉS de la fecha
(CierrePosterior, una MesCerrado: 423 con el primero de esos meses y una frase que dice qué hacer). Un mes cerrado
antes de la fecha no cambia: ahí la guía sigue como estaba.
"""
from __future__ import annotations

import json
import secrets
import sqlite3
from datetime import date, timedelta

from .. import claves_config
from ..db import bitacora, escalar, fila, filas, set_config
from ..util import (MESES, ErrorValidacion, ahora, fecha_corta, formato_pesos, hoy_local, limpiar_texto,
                    normalizar_fecha, normalizar_nombre)
from . import abonos
from . import movimientos as mv
from . import periodos
from .caja import SQL_MOVS
from .categorizar import Categorizador

PENDIENTE = "m.es_credito = 1 AND m.anulado = 0 AND m.cobrado_en IS NULL"
TRAMOS = ("0 a 30", "31 a 60", "61 a 90", "Más de 90")
ALCANCES = ("todos", "con_cliente", "sin_cliente", "cliente")
MAX_PARES = 5000
MAX_CREDITOS = 20_000

# Días desde la venta (la fecha puede traer hora detrás)
_DIAS = "CAST(julianday(:hoy) - julianday(substr(m.fecha, 1, 10)) AS INTEGER)"
_TRAMOS_SQL = """
       SUM(CASE WHEN x.dias <= 30 THEN x.valor ELSE 0 END) AS t1,
       SUM(CASE WHEN x.dias BETWEEN 31 AND 60 THEN x.valor ELSE 0 END) AS t2,
       SUM(CASE WHEN x.dias BETWEEN 61 AND 90 THEN x.valor ELSE 0 END) AS t3,
       SUM(CASE WHEN x.dias > 90 THEN x.valor ELSE 0 END) AS t4"""


# ---------------------------------------------------------------------------------------------------------------------
# Ayudas
# ---------------------------------------------------------------------------------------------------------------------
def _hoy(hoy) -> str:
    return normalizar_fecha(hoy, "fecha de corte") if hoy else hoy_local()


def _plazo(conn: sqlite3.Connection, plazo) -> int:
    return int(plazo) if plazo else claves_config.leer_entero(conn, "cartera_plazo_dias")


def _dias(fecha: str | None, hoy: str) -> int:
    try:
        return max(0, (date.fromisoformat(hoy) - date.fromisoformat(str(fecha)[:10])).days)
    except (TypeError, ValueError):
        return 0


def _creditos_texto(n: int) -> str:
    return f"{n:,}".replace(",", ".") + (" crédito" if n == 1 else " créditos")


def _segun(n: int, uno: str, varios: str) -> str:
    """Concordancia de la bitácora: «1 crédito volvió», «2 créditos volvieron»."""
    return uno if n == 1 else varios


def nombre_mes(mes: str) -> str:
    """'2025-07' -> «Julio de 2025»."""
    try:
        anio, m = int(mes[:4]), int(mes[5:7])
        return f"{MESES[m - 1].capitalize()} de {anio}"
    except (TypeError, ValueError, IndexError):
        return str(mes or "")


def fecha_texto(fecha: str | None, hoy: str | None = None) -> str:
    """«3 de octubre» (con « de 2025» si no es del año de hoy). Vacío si no hay fecha."""
    try:
        d = date.fromisoformat(str(fecha)[:10])
    except (TypeError, ValueError):
        return ""
    texto = f"{d.day} de {MESES[d.month - 1]}"
    if str(d.year) != str(hoy or hoy_local())[:4]:
        texto += f" de {d.year}"
    return texto


def _nuevo_lote(letra: str) -> str:
    return f"{letra}{date.today().strftime('%Y%m%d')}-{secrets.token_hex(4)}"


def _guardar_lote(conn: sqlite3.Connection, lote: str, tipo: str, resumen: dict, usuario_id: int | None) -> None:
    conn.execute("INSERT INTO cartera_lotes(lote, tipo, resumen, creado_por) VALUES (?, ?, ?, ?)",
                 (lote, tipo, json.dumps(resumen, ensure_ascii=False), usuario_id))


def _tramos(f: dict) -> list[int]:
    return [int(f.pop(k) or 0) for k in ("t1", "t2", "t3", "t4")]


def _ids(valores, que: str = "crédito") -> list[int]:
    try:
        ids = sorted({int(v) for v in valores or []})
    except (TypeError, ValueError):
        raise ErrorValidacion(f"Algún {que} no es válido. Actualice la página.")
    return ids


# ---------------------------------------------------------------------------------------------------------------------
# Meses cerrados después de la fecha (F14): la cartera al cierre de esos meses cuenta las guías como estaban
# ---------------------------------------------------------------------------------------------------------------------
# Un mes cerrado después de la fecha de la operación: su cartera al cierre cambiaría. Para la capa web es una
# MesCerrado más (423 con el primero de esos meses); `meses` trae todos, en orden, y la frase dice qué hacer. Vive en
# periodos (PC-1 de la ronda 1) porque Movimientos aplica la misma regla.
CierrePosterior = periodos.CierrePosterior


def _dia_texto(fecha) -> str:
    """«30 de abril de 2025» (siempre con el año: son fechas de meses pasados)."""
    d = date.fromisoformat(str(fecha)[:10])
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def _cierres_desde(cerrados: dict, fecha) -> list[dict]:
    """Los meses cerrados (de periodos.cerrados) desde el mes de `fecha` en adelante, en orden."""
    return periodos.cerrados_desde(None, fecha, todos=cerrados)


def _meses_juntos(cierres: list[dict]) -> str:
    """«Mayo y junio de 2025», «Diciembre de 2025 y enero de 2026», «Mayo, junio y julio de 2025»."""
    pares = [(int(f["anio"]), int(f["mes"])) for f in cierres]
    if len({a for a, _ in pares}) == 1:
        partes, cola = [MESES[m - 1] for _, m in pares], f" de {pares[0][0]}"
    else:
        partes, cola = [f"{MESES[m - 1]} de {a}" for a, m in pares], ""
    texto = (", ".join(partes[:-1]) + " y " + partes[-1] if len(partes) > 1 else partes[0]) + cola
    return texto[:1].upper() + texto[1:]


def _frase_cierres(cierres: list[dict], guias: int, pagadas: bool, para: str, despues: str = "") -> str:
    """La frase del rechazo. `pagadas`: en esos meses las guías ya estaban pagadas (deshacer, soltar un pago); si no,
    estaban pendientes. `para`: «Para darlas por pagadas hasta el …» (sigue «, la administradora debe reabrir …»).
    `despues`: lo que se puede hacer sin reabrir (va al final)."""
    n = len(cierres)
    if n == 1:
        f = cierres[0]
        cerrado = str(f.get("cerrado_en") or "")[:10]
        desde = ""
        if cerrado:
            c = date.fromisoformat(cerrado)
            desde = f" desde el {c.day} de {MESES[c.month - 1]}" + (f" de {c.year}" if c.year != int(f["anio"]) else "")
        sujeto, reabrir = f"{periodos.nombre_mes(f['anio'], f['mes'])} está cerrado{desde}", "reabrir el mes"
    elif n <= 3:
        sujeto, reabrir = f"{_meses_juntos(cierres)} están cerrados", "reabrir esos meses"
    else:
        extremos = _meses_juntos([cierres[0], cierres[-1]]).lower()
        sujeto, reabrir = f"Hay {n} meses cerrados entre {extremos}", "reabrir esos meses"
    una = guias == 1
    cartera_al_cierre = "su cartera al cierre" if n == 1 else "la cartera al cierre de esos meses"
    if pagadas:
        estado = f"en {cartera_al_cierre} {'esta guía ya estaba pagada' if una else 'estas guías ya estaban pagadas'}"
    else:
        estado = f"{cartera_al_cierre} cuenta {'esta guía como pendiente' if una else 'estas guías como pendientes'}"
    frase = f"{sujeto} y {estado}. {para}, la administradora debe {reabrir} en Informes"
    return frase + (f"; {despues}." if despues else ".")


def _verificar_cierres_despues(conn: sqlite3.Connection, fecha, guias: int, pagadas: bool, para: str,
                               despues: str = "") -> None:
    """CierrePosterior si hay meses cerrados desde el mes de `fecha` en adelante (llámela después de
    periodos.verificar_mes_abierto(fecha), que da la frase de siempre si el cerrado es el mes de la fecha)."""
    cierres = _cierres_desde(periodos.cerrados(conn), fecha)
    if cierres and guias:
        raise CierrePosterior(cierres, _frase_cierres(cierres, guias, pagadas, para, despues))


def _motivo_cierre(cerrados: dict, fecha, guias: int, pagadas: bool, para: str) -> str | None:
    """Lo mismo, como texto (para omitir con su motivo): la frase de siempre si el mes de la fecha está cerrado; la de
    CierrePosterior si hay uno cerrado después; None si no hay ninguno."""
    cierres = _cierres_desde(cerrados, fecha)
    if not cierres:
        return None
    if (int(cierres[0]["anio"]), int(cierres[0]["mes"])) == periodos.anio_mes(fecha):
        return periodos.mensaje(cierres[0])
    return _frase_cierres(cierres, guias, pagadas, para)


def _para_dar_por_pagadas(n: int, hasta: str) -> str:
    return f"Para {'darla por pagada' if n == 1 else 'darlas por pagadas'} hasta el {_dia_texto(hasta)}"


def _para_unir(n: int) -> str:
    return "Para unirla con su pago" if n == 1 else "Para unirlas con su pago"


_PARA_UNIR = _para_unir(1)
_PARA_DESHACER = "Para deshacerlo"


# ---------------------------------------------------------------------------------------------------------------------
# Consultar
# ---------------------------------------------------------------------------------------------------------------------
def resumen(conn: sqlite3.Connection, hoy: str | None = None, plazo: int | None = None) -> dict:
    """Cartera por cliente (ver el comentario del módulo). `tramos` = valor por antigüedad [0 a 30, 31 a 60, 61 a 90,
    más de 90 días]; `vencido` = valor de los créditos con más de `plazo` días (cartera_plazo_dias)."""
    hoy, plazo = _hoy(hoy), _plazo(conn, plazo)
    grupos = filas(conn, f"""
        SELECT x.tercero_id, t.nombre, t.telefono, t.documento,
               COUNT(*) AS pendientes, SUM(x.valor) AS valor, MIN(x.fecha) AS desde, MAX(x.fecha) AS hasta,
               MAX(MAX(x.dias), 0) AS dias_mas_antiguo, {_TRAMOS_SQL},
               SUM(CASE WHEN x.dias > :plazo THEN x.valor ELSE 0 END) AS vencido,
               SUM(CASE WHEN x.dias > :plazo THEN 1 ELSE 0 END) AS n_vencidos
        FROM (SELECT m.tercero_id, {abonos.SALDO} AS valor, substr(m.fecha, 1, 10) AS fecha, {_DIAS} AS dias
              FROM movimientos m WHERE {PENDIENTE}) x
        LEFT JOIN terceros t ON t.id = x.tercero_id
        GROUP BY x.tercero_id
        ORDER BY valor DESC, t.nombre""", {"hoy": hoy, "plazo": plazo})
    clientes, sin = [], None
    for g in grupos:
        g["tramos"] = _tramos(g)
        if g["tercero_id"] is None:
            g["nombre"] = None
            sin = g
        else:
            clientes.append(g)
    todos = clientes + ([sin] if sin else [])
    con = {"valor": sum(c["valor"] for c in clientes), "creditos": sum(c["pendientes"] for c in clientes),
           "tramos": [sum(c["tramos"][i] for c in clientes) for i in range(4)],
           "vencido": sum(c["vencido"] for c in clientes)}
    return {
        "hoy": hoy, "plazo": plazo,
        "clientes": clientes, "sin_cliente": sin, "n_clientes": len(clientes),
        "total": sum(c["valor"] for c in todos), "n_creditos": sum(c["pendientes"] for c in todos),
        "con_cliente": con,
        "tramos": [sum(c["tramos"][i] for c in todos) for i in range(4)],
        "vencido": {"valor": sum(c["vencido"] for c in todos), "creditos": sum(c["n_vencidos"] for c in todos),
                    "clientes": sum(1 for c in clientes if c["vencido"])},
        "depurada": claves_config.leer(conn, "cartera_depurada"),
    }


def _cond_tercero(tercero_id: int | None) -> tuple[str, tuple]:
    return ("m.tercero_id = ?", (tercero_id,)) if tercero_id else ("m.tercero_id IS NULL", ())


# Un crédito tal como lo muestra Cartera: lo justo para marcarlo y reconocerlo (con 748 créditos sin cliente, la
# respuesta no debe cargar el movimiento entero). Destino y destinatario, del reporte de Certipostal si faltan.
_SQL_CREDITO = f"""
    SELECT m.id, substr(m.fecha, 1, 10) AS fecha, m.guia, m.valor, m.descripcion, m.origen, m.tercero_id,
           {abonos.ABONADO} AS abonado, {abonos.SALDO} AS saldo,
           substr(m.cobrado_en, 1, 10) AS cobrado_en, m.pagado_con_id, m.saldado_lote,
           COALESCE(NULLIF(m.destino, ''), g.destino) AS destino,
           COALESCE(NULLIF(m.destinatario, ''), g.destinatario) AS destinatario
    FROM movimientos m LEFT JOIN guias_plataforma g ON g.guia = m.guia"""


# Listas que se traen por partes, las más recientes primero; cada una va con su total aparte (n_pagos, n_cobrados,
# n_lotes) para que la pantalla diga cuántas hay y pida las que falten (QA1-cifras-04: «Pagos recibidos 100» con 144).
# Cada pago con las guías que tocó: por sus partes (abonos) o, lo de antes, porque la guía apunta a él
_ENLACES = """(SELECT pc.pago_id, pc.credito_id FROM pagos_creditos pc
               UNION SELECT x.pagado_con_id, x.id FROM movimientos x WHERE x.pagado_con_id IS NOT NULL)"""

PAGOS_DE_UNA_VEZ = 100
COBRADOS_DE_UNA_VEZ = 200
LOTES_DE_UNA_VEZ = 30


def _limite(valor, defecto: int) -> int:
    """Cuántos traer: al menos 1 y a lo sumo un millón (un número absurdo no llega a la consulta)."""
    try:
        return max(1, min(int(valor), 1_000_000))
    except (TypeError, ValueError, OverflowError):
        return defecto


def detalle(conn: sqlite3.Connection, tercero_id: int | None, incluir_cobrados: bool = True,
            hoy: str | None = None, limite_pagos: int = PAGOS_DE_UNA_VEZ) -> dict:
    """Créditos pendientes de un cliente (0/None = sin cliente), del más antiguo al más reciente, con `dias`; los
    cobrados (los 200 más recientes; `n_cobrados`, todos), los pagos (los `limite_pagos` más recientes, cada uno con sus
    créditos, para el recibo; `n_pagos`, todos) y los dados por pagados."""
    hoy = _hoy(hoy)
    cond, params = _cond_tercero(tercero_id)
    pendientes = filas(conn, _SQL_CREDITO + f" WHERE {cond} AND {PENDIENTE} ORDER BY m.fecha, m.id", params)
    for p in pendientes:
        p["dias"] = _dias(p["fecha"], hoy)
    cobrados, pagos, saldados, n_cobrados, n_pagos = [], [], {"creditos": 0, "valor": 0}, 0, 0
    if incluir_cobrados:
        de_pago = f"""FROM {_ENLACES} l JOIN movimientos m ON m.id = l.credito_id JOIN movimientos p ON p.id = l.pago_id
                      LEFT JOIN cuentas cu ON cu.id = p.cuenta_id
                      WHERE {cond} AND m.es_credito = 1 AND m.anulado = 0 AND p.anulado = 0"""
        cobrados = filas(conn, _SQL_CREDITO + f""" WHERE {cond} AND m.es_credito = 1 AND m.anulado = 0
                                                   AND m.cobrado_en IS NOT NULL ORDER BY m.cobrado_en DESC, m.id DESC
                                                   LIMIT {COBRADOS_DE_UNA_VEZ}""", params)
        n_cobrados = escalar(conn, f"""SELECT COUNT(*) FROM movimientos m WHERE {cond} AND m.es_credito = 1
                                       AND m.anulado = 0 AND m.cobrado_en IS NOT NULL""", params)
        pagos = filas(conn, f"""
            SELECT p.id, substr(p.fecha, 1, 10) AS fecha, p.valor, p.origen, cu.nombre AS cuenta, cu.tipo AS cuenta_tipo,
                   p.descripcion,
                   COUNT(m.id) AS creditos, SUM(m.valor) AS valor_creditos, MIN(m.guia) AS guia,
                   EXISTS (SELECT 1 FROM pagos_creditos x JOIN movimientos c ON c.id = x.credito_id
                           WHERE x.pago_id = p.id AND c.pagado_con_id IS NOT p.id) AS abono
            {de_pago}
            GROUP BY p.id ORDER BY p.fecha DESC, p.id DESC LIMIT ?""",
                      (*params, _limite(limite_pagos, PAGOS_DE_UNA_VEZ)))
        n_pagos = escalar(conn, f"SELECT COUNT(DISTINCT p.id) {de_pago}", params)
        saldados = fila(conn, f"""SELECT COUNT(*) AS creditos, COALESCE(SUM(m.valor), 0) AS valor FROM movimientos m
                                  WHERE {cond} AND m.es_credito = 1 AND m.anulado = 0 AND m.cobrado_en IS NOT NULL
                                    AND m.pagado_con_id IS NULL""", params)
    return {"pendientes": pendientes, "cobrados": cobrados, "n_cobrados": n_cobrados, "pagos": pagos,
            "n_pagos": n_pagos, "saldados": saldados,
            "total_pendiente": sum(p["saldo"] for p in pendientes),
            "total_valor": sum(p["valor"] for p in pendientes), "total_abonado": sum(p["abonado"] for p in pendientes),
            "hoy": hoy, "plazo": _plazo(conn, None)}


def guias_pendientes(conn: sqlite3.Connection, hoy: str | None = None) -> list[dict]:
    """Todos los créditos pendientes con su cliente (None = sin cliente), del más antiguo al más reciente, con días,
    destino y destinatario (el Excel de la cartera)."""
    hoy = _hoy(hoy)
    guias = filas(conn, f"""
        SELECT m.id, m.tercero_id, t.nombre, substr(m.fecha, 1, 10) AS fecha, m.guia, m.valor,
               {abonos.ABONADO} AS abonado, {abonos.SALDO} AS saldo,
               COALESCE(NULLIF(m.destino, ''), g.destino) AS destino,
               COALESCE(NULLIF(m.destinatario, ''), g.destinatario) AS destinatario
        FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id LEFT JOIN guias_plataforma g ON g.guia = m.guia
        WHERE {PENDIENTE} ORDER BY t.nombre IS NULL, t.nombre_norm, m.fecha, m.id""")
    for g in guias:
        g["dias"] = _dias(g["fecha"], hoy)
    return guias


def buscar_guia(conn: sqlite3.Connection, codigo: str | None) -> list[dict]:
    """Créditos pendientes de esa guía (la pistola en Cartera): por el número de guía o por el código de impresión del
    reporte de Certipostal. [{id, tercero_id, nombre, fecha, guia, valor}], el más antiguo primero."""
    texto = limpiar_texto(codigo)
    if not texto:
        return []
    texto = texto[:60]
    return filas(conn, f"""
        SELECT m.id, m.tercero_id, t.nombre, substr(m.fecha, 1, 10) AS fecha, m.guia, m.valor
        FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id
        WHERE {PENDIENTE} AND (m.guia = :g OR m.guia IN (SELECT guia FROM guias_plataforma WHERE codigo_impresion = :g))
        ORDER BY m.fecha, m.id LIMIT 20""", {"g": texto})


def _guias_de(conn: sqlite3.Connection, cond: str, params: dict, orden: str = "m.fecha, m.id") -> list[dict]:
    return filas(conn, f"""
        SELECT m.id, substr(m.fecha, 1, 10) AS fecha, m.guia, m.valor, m.descripcion,
               {abonos.ABONADO} AS abonado, {abonos.SALDO} AS saldo,
               COALESCE(NULLIF(m.destino, ''), g.destino) AS destino,
               COALESCE(NULLIF(m.destinatario, ''), g.destinatario) AS destinatario
        FROM movimientos m LEFT JOIN guias_plataforma g ON g.guia = m.guia
        WHERE {cond} ORDER BY {orden}""", params)


def estado_cuenta(conn: sqlite3.Connection, tercero_id: int, desde: str | None = None, hasta: str | None = None,
                  incluir_pagos: bool = False, hoy: str | None = None) -> dict | None:
    """Relación de guías pendientes de un cliente a hoy (con `desde`/`hasta`, solo las vendidas en ese rango),
    agrupadas por mes con su subtotal, y si se pide los pagos recibidos en el período (sin `desde`, los últimos tres
    meses). None si el cliente no existe."""
    hoy, plazo = _hoy(hoy), _plazo(conn, None)
    t = fila(conn, "SELECT * FROM terceros WHERE id = ?", (tercero_id,))
    if not t:
        return None
    d0 = normalizar_fecha(desde, "fecha inicial") if desde else None
    d1 = normalizar_fecha(hasta, "fecha final") if hasta else None
    if d0 and d1 and d0 > d1:
        raise ErrorValidacion(f"La fecha inicial ({fecha_corta(d0)}) es posterior a la final ({fecha_corta(d1)}). "
                              "Revise el período.")
    cond = [f"m.tercero_id = :t AND {PENDIENTE}"]
    params = {"t": tercero_id}
    if d0:
        cond.append("substr(m.fecha, 1, 10) >= :d0")
        params["d0"] = d0
    if d1:
        cond.append("substr(m.fecha, 1, 10) <= :d1")
        params["d1"] = d1
    guias = _guias_de(conn, " AND ".join(cond), params)
    meses: list[dict] = []
    for g in guias:
        g["dias"] = _dias(g["fecha"], hoy)
        if not meses or meses[-1]["mes"] != g["fecha"][:7]:
            meses.append({"mes": g["fecha"][:7], "nombre": nombre_mes(g["fecha"][:7]), "guias": [], "n": 0, "valor": 0})
        meses[-1]["guias"].append(g)
        meses[-1]["n"] += 1
        meses[-1]["valor"] += g["saldo"]
    pagos, p0, p1 = [], None, None
    if incluir_pagos:
        p1 = d1 or hoy
        p0 = d0 or (date.fromisoformat(p1) - timedelta(days=90)).isoformat()
        # Cada pago con las guías que tocó, como en detalle(): las que terminó de pagar y las que abonó (sus partes)
        pagos = filas(conn, f"""
            SELECT p.id, substr(p.fecha, 1, 10) AS fecha, p.valor, cu.nombre AS cuenta, COUNT(m.id) AS creditos,
                   GROUP_CONCAT(m.guia, ', ') AS guias
            FROM {_ENLACES} l JOIN movimientos p ON p.id = l.pago_id JOIN movimientos m ON m.id = l.credito_id
            LEFT JOIN cuentas cu ON cu.id = p.cuenta_id
            WHERE m.tercero_id = ? AND m.es_credito = 1 AND p.anulado = 0
              AND substr(p.fecha, 1, 10) BETWEEN ? AND ?
            GROUP BY p.id ORDER BY p.fecha, p.id""", (tercero_id, p0, p1))
    total = sum(g["saldo"] for g in guias)
    return {"tercero": t, "hoy": hoy, "corte": hoy, "desde": d0, "hasta": d1, "plazo": plazo,
            "guias": guias, "meses": meses, "n": len(guias), "total": total,
            "abonado": sum(g["abonado"] for g in guias),
            "vencido": sum(g["saldo"] for g in guias if g["dias"] > plazo),
            "mas_antigua": guias[0]["fecha"] if guias else None,
            "incluir_pagos": bool(incluir_pagos), "pagos": pagos, "pagos_desde": p0, "pagos_hasta": p1,
            "total_pagos": sum(p["valor"] for p in pagos)}


def _tercero_de(conn: sqlite3.Connection, pago: dict, guias: list[dict]) -> tuple[dict | None, bool]:
    """(cliente del pago, si sus guías son de varios clientes): el del pago o, si no tiene, el de sus guías."""
    terceros = {g for g in (escalar(conn, "SELECT tercero_id FROM movimientos WHERE id = ?", (x["id"],))
                            for x in guias) if g}
    tercero_id = pago["tercero_id"] or (next(iter(terceros)) if len(terceros) == 1 else None)
    tercero = fila(conn, "SELECT * FROM terceros WHERE id = ?", (tercero_id,)) if tercero_id else None
    return tercero, len(terceros) > 1


def _recibo_anulado(conn: sqlite3.Connection, pago: dict) -> dict | None:
    """El recibo de un pago de créditos anulado, marcado como anulado y con la fecha en que se anuló. Sus guías son las
    que tocaba (creditos_soltados): ya volvieron a deber lo que les dio y lo de cada una se borró con sus partes
    (abonos.quitar_pago), así que el recibo las nombra sin cifra. None si no era un pago de créditos (una venta
    anulada)."""
    try:
        ids = [int(i) for i in json.loads(pago.get("creditos_soltados") or "[]")]
    except (TypeError, ValueError):
        ids = []
    guias = _guias_de(conn, "m.es_credito = 1 AND (m.pagado_con_id = :p OR m.id IN (SELECT value FROM json_each(:ids)))",
                      {"p": pago["id"], "ids": json.dumps(ids)})
    if not guias and pago["origen"] != "cobro":
        return None
    anulado_en = escalar(conn, """SELECT fecha_hora FROM bitacora WHERE accion = 'anular' AND entidad = 'movimiento'
                                  AND entidad_id = ? ORDER BY id DESC LIMIT 1""", (pago["id"],)) or pago["modificado_en"]
    tercero, varios = _tercero_de(conn, pago, guias)
    registro = escalar(conn, "SELECT nombre FROM usuarios WHERE id = ?", (pago["creado_por"],)) if pago["creado_por"] else None
    # «Abono a …» en el concepto si lo era: cobrar() escribe «Abono …» en la descripción de un abono
    return {"pago": pago, "guias": guias, "n": len(guias), "valor": pago["valor"], "abono": False,
            "fue_abono": str(pago["descripcion"] or "").startswith("Abono"), "saldo_anterior": 0, "queda": 0,
            "tercero": tercero, "varios_clientes": varios, "saldo": None, "registro": registro,
            "fecha": str(pago["fecha"])[:10], "anulado": True,
            "anulado_el": str(anulado_en)[:10] if anulado_en else None}


def recibo(conn: sqlite3.Connection, movimiento_id: int) -> dict | None:
    """Datos del recibo de un pago de créditos: el pago, las guías que paga, quién pagó, la forma de pago, lo que el
    cliente sigue debiendo hoy y quién lo registró. Un pago anulado da su recibo marcado como anulado
    (_recibo_anulado). None si el movimiento no existe o no paga ningún crédito."""
    pago = fila(conn, SQL_MOVS + " WHERE m.id = ?", (movimiento_id,))
    if not pago or pago["tipo"] != "ingreso" or pago["es_credito"]:
        return None
    if pago["anulado"]:
        return _recibo_anulado(conn, pago)
    # Las guías que paga o abona
    guias = _guias_de(conn, "m.es_credito = 1 AND (m.pagado_con_id = :p OR m.id IN "
                            "(SELECT credito_id FROM pagos_creditos WHERE pago_id = :p))", {"p": movimiento_id})
    if not guias:
        return None
    # Lo que este pago le dio a cada guía, lo que debía antes y lo que queda (las mismas cifras cada vez)
    partes = {p["credito_id"]: p for p in abonos.partes_de_pago(conn, movimiento_id)}
    for g in guias:
        p = partes.get(g["id"])
        g["parte"] = p["parte"] if p else g["valor"]
        g["debia"] = p["debia"] if p else g["valor"]
        g["queda"] = p["queda"] if p else 0
    saldo_anterior = sum(g["debia"] for g in guias)
    queda = sum(g["queda"] for g in guias)
    tercero, varios = _tercero_de(conn, pago, guias)
    saldo = None
    if tercero:
        saldo = fila(conn, f"""SELECT COUNT(*) AS creditos, COALESCE(SUM({abonos.SALDO}), 0) AS valor
                               FROM movimientos m WHERE m.tercero_id = ? AND {PENDIENTE}""", (tercero["id"],))
    registro = escalar(conn, "SELECT nombre FROM usuarios WHERE id = ?", (pago["creado_por"],)) if pago["creado_por"] else None
    return {"pago": pago, "guias": guias, "n": len(guias), "valor": pago["valor"],
            "abono": queda > 0, "fue_abono": queda > 0, "saldo_anterior": saldo_anterior, "queda": queda,
            "tercero": tercero, "varios_clientes": varios, "saldo": saldo,
            "registro": registro, "fecha": str(pago["fecha"])[:10], "anulado": False, "anulado_el": None}


def recordatorio(conn: sqlite3.Connection, tercero_id: int, negocio: str, hoy: str | None = None) -> dict | None:
    """Texto del recordatorio de pago (clave texto_recordatorio) con las cifras del cliente. Las marcas {negocio},
    {cliente}, {n_guias}, {valor} y {fecha_mas_antigua} se cambian con str.replace (un texto con llaves sueltas no
    falla). None si el cliente no existe; texto None si no debe nada. El programa no envía nada."""
    hoy = _hoy(hoy)
    t = fila(conn, "SELECT id, nombre, telefono FROM terceros WHERE id = ?", (tercero_id,))
    if not t:
        return None
    d = fila(conn, f"""SELECT COUNT(*) AS n, COALESCE(SUM({abonos.SALDO}), 0) AS valor, MIN(substr(m.fecha, 1, 10)) AS desde
                       FROM movimientos m WHERE m.tercero_id = ? AND {PENDIENTE}""", (tercero_id,))
    salida = {"cliente": t["nombre"], "telefono": t["telefono"], "n_guias": d["n"], "valor": d["valor"],
              "fecha_mas_antigua": d["desde"], "texto": None}
    if not d["n"]:
        return salida
    texto = claves_config.leer(conn, "texto_recordatorio") or claves_config.TEXTO_RECORDATORIO
    if d["n"] == 1:   # el texto de fábrica dice «{n_guias} guías pendientes»: con una sola, en singular
        texto = texto.replace("{n_guias} guías pendientes", "{n_guias} guía pendiente").replace(
            "{n_guias} guías", "{n_guias} guía")
    marcas = {"{negocio}": str(negocio or ""), "{cliente}": t["nombre"], "{n_guias}": f"{d['n']:,}".replace(",", "."),
              "{valor}": formato_pesos(d["valor"]), "{fecha_mas_antigua}": fecha_texto(d["desde"], hoy)}
    for marca, valor in marcas.items():
        texto = texto.replace(marca, valor)
    salida["texto"] = texto
    return salida


# ---------------------------------------------------------------------------------------------------------------------
# Cobrar
# ---------------------------------------------------------------------------------------------------------------------
def cobrar(conn: sqlite3.Connection, credito_ids: list[int], fecha: str, cuenta_id: int,
           usuario_id: int | None = None, descripcion: str | None = None, token_envio: str | None = None,
           valor: int | None = None) -> int:
    """Registra el pago de uno o varios créditos: un ingreso en la cuenta elegida, categoría «Recaudo», que dice las
    guías que paga y, detrás, la nota de quien cobra (`descripcion`). La fecha no puede ser anterior a ninguno de los
    créditos. Con `token_envio`, un reintento del mismo envío devuelve el pago ya registrado (no cobra dos veces)."""
    if token_envio:
        previo = escalar(conn, "SELECT id FROM movimientos WHERE token_envio = ?", (token_envio,))
        if previo:
            return previo
    ids = _ids(credito_ids)
    if not ids:
        raise mv.ErrorValidacion("Seleccione al menos un crédito.")
    fecha = normalizar_fecha(fecha, "fecha de pago")    # la misma que se revisa y se guarda en el pago y en los creditos
    periodos.verificar_mes_abierto(conn, fecha)
    marcas = ",".join("?" * len(ids))
    creditos = filas(conn, f"SELECT * FROM movimientos m WHERE m.id IN ({marcas}) AND {PENDIENTE}", ids)
    if len(creditos) != len(ids):
        raise mv.ErrorValidacion("Algún crédito ya no está pendiente. Actualice la página.")
    # Ningún crédito puede quedar cobrado antes de venderse: se compara con el más reciente (lo mismo que exige el
    # editor del pago, movimientos.actualizar)
    ultimo = max(str(c["fecha"])[:10] for c in creditos)
    if fecha < ultimo:
        raise mv.ErrorValidacion(f"La fecha de pago no puede ser anterior al crédito más reciente que paga "
                                 f"({fecha_corta(ultimo)}).")
    # Pagadas en esa fecha, dejarían de contar en la cartera al cierre de un mes cerrado posterior
    cierres = _cierres_desde(periodos.cerrados(conn), fecha)
    if cierres:
        f = cierres[-1]
        siguiente = date(int(f["anio"]) + (int(f["mes"]) == 12), int(f["mes"]) % 12 + 1, 1)
        _verificar_cierres_despues(conn, fecha, len(creditos), False, "Para registrar el pago con esa fecha",
                                   f"si no, use una fecha desde el {_dia_texto(siguiente)}")
    terceros = {c["tercero_id"] for c in creditos}
    tercero_id = terceros.pop() if len(terceros) == 1 else None
    guias = [c["guia"] for c in creditos if c["guia"]]
    # Lo que se recibe: sin valor, todo lo que deben las guías elegidas (su saldo); con un valor menor, un ABONO que
    # se reparte de la guía más antigua a la más reciente. Nunca más que el saldo (repartir lo dice).
    saldos = abonos.saldos(conn, ids)
    debe = sum(s["saldo"] for s in saldos.values())
    if valor is None or valor == "" or int(valor) == debe:
        recibido, partes = debe, [(i, s["saldo"]) for i, s in saldos.items()]
    else:
        recibido = int(valor)
        partes = abonos.repartir(saldos, recibido)
    nota = limpiar_texto(descripcion)
    # «Pago de crédito» es el nombre de la oficina (glosario); con las guías que paga, para reconocerlo en la caja. La
    # nota de quien cobra («pagó por Nequi») va detrás; el total cabe en la descripción del editor (300)
    if len(creditos) == 1:
        descripcion = "Pago de crédito" + (f": guía {guias[0]}" if guias else "")
    else:
        descripcion = f"Pago de {len(creditos)} créditos" + (f": guías {', '.join(guias[:6])}" if guias else "")
        if len(guias) > 6:
            descripcion += f" y {len(guias) - 6} más"
    if recibido < debe:
        descripcion = "Abono" + descripcion[4:] if descripcion.startswith("Pago") else descripcion
    if nota:
        descripcion = f"{descripcion} · {nota}"[:300]
    recaudo_id = mv.crear(
        conn, fecha=fecha, tipo="ingreso", valor=recibido, cuenta_id=cuenta_id,
        categoria_id=Categorizador(conn).id_por_clave("recaudo"), tercero_id=tercero_id,
        guia=guias[0] if len(guias) == 1 else None, descripcion=descripcion, creado_por=usuario_id, origen="cobro",
    )
    if token_envio:
        conn.execute("UPDATE movimientos SET token_envio = ? WHERE id = ?", (token_envio, recaudo_id))
    # Cada guía recibe su parte; la que llega a saldo 0 queda pagada con este pago (abonos.aplicar / recalcular)
    abonos.aplicar(conn, recaudo_id, partes, usuario_id)
    return recaudo_id


def anular_pago(conn: sqlite3.Connection, pago_id: int, usuario_id: int | None = None) -> list[int]:
    """Anula un pago de créditos desde Cartera: las guías vuelven a deber lo que ese pago les dio (abonos.quitar_pago)
    y el pago queda anulado. Devuelve las guías que tocaba."""
    pago = fila(conn, "SELECT id, tipo, es_credito, anulado FROM movimientos WHERE id = ?", (pago_id,))
    if not pago or pago["anulado"] or pago["tipo"] != "ingreso" or pago["es_credito"]:
        raise mv.ErrorValidacion("El pago ya no existe o ya fue anulado. Actualice la página.")
    # mv.anular ya le devuelve a cada guía lo que este pago le dio (abonos.quitar_pago) y anota las que tocaba en
    # creditos_soltados: otra llamada a quitar_pago ya no encontraría nada
    mv.anular(conn, pago_id, "Anulado desde Cartera", usuario_id)
    soltados = escalar(conn, "SELECT creditos_soltados FROM movimientos WHERE id = ?", (pago_id,))
    return [int(i) for i in json.loads(soltados or "[]")]


# ---------------------------------------------------------------------------------------------------------------------
# Depurar: pagos que ya aparecen
# ---------------------------------------------------------------------------------------------------------------------
# Unir deja la guía pagada del todo con la venta (Depurar no une como abono). Por eso no son candidatos un pago de
# créditos de Cartera (ya repartió su valor entre sus guías: tiene partes, sea un pago completo o un abono) ni una guía
# con abonos (no debe su valor completo). enlazar_pagos los rechaza con estas frases aunque se pidan a mano.
_SQL_PARES = f"""
    SELECT m.id AS credito_id, substr(m.fecha, 1, 10) AS credito_fecha, m.guia, m.valor AS credito_valor,
           m.tercero_id, t.nombre AS cliente,
           p.id AS pago_id, substr(p.fecha, 1, 10) AS pago_fecha, p.valor AS pago_valor, cu.nombre AS cuenta,
           k.nombre AS categoria, k.clave AS categoria_clave, p.origen AS pago_origen,
           CAST(julianday(substr(p.fecha, 1, 10)) - julianday(substr(m.fecha, 1, 10)) AS INTEGER) AS dias
    FROM movimientos m
    JOIN movimientos p ON p.guia = m.guia AND p.id <> m.id AND p.tipo = 'ingreso' AND p.es_credito = 0
         AND p.anulado = 0 AND substr(p.fecha, 1, 10) >= substr(m.fecha, 1, 10)
         AND NOT EXISTS (SELECT 1 FROM movimientos x WHERE x.pagado_con_id = p.id)
         AND NOT EXISTS (SELECT 1 FROM pagos_creditos x WHERE x.pago_id = p.id)
    LEFT JOIN terceros t ON t.id = m.tercero_id
    LEFT JOIN cuentas cu ON cu.id = p.cuenta_id
    LEFT JOIN categorias k ON k.id = p.categoria_id
    WHERE {PENDIENTE} AND m.guia IS NOT NULL AND m.guia <> ''
      AND NOT EXISTS (SELECT 1 FROM pagos_creditos x WHERE x.credito_id = m.id)
    ORDER BY m.fecha, m.id, (p.valor = m.valor) DESC, (substr(p.fecha, 1, 10) > substr(m.fecha, 1, 10)) DESC,
             p.fecha, p.id"""
_PAGO_DE_CARTERA = "Ese pago ya se registró en Cartera como pago de créditos."


def _guia_con_abonos(abonado: int) -> str:
    return f"Esta guía tiene abonos por {formato_pesos(abonado)}: lo que falta se registra en Cartera."


def _elegir_pares(conn: sqlite3.Connection) -> list[dict]:
    """Un pago por crédito y un crédito por pago: el primer pago posterior con el mismo valor (si no hay, el primero)."""
    elegidos, usados = {}, set()
    for par in filas(conn, _SQL_PARES):
        if par["credito_id"] in elegidos or par["pago_id"] in usados:
            continue
        elegidos[par["credito_id"]] = par
        usados.add(par["pago_id"])
    return list(elegidos.values())


def contar_pagos_probables(conn: sqlite3.Connection) -> int:
    """Cuántos créditos tienen un pago probable seguro (mismo valor, otro día): lo que dice Pendientes."""
    return sum(1 for p in _elegir_pares(conn) if p["pago_valor"] == p["credito_valor"] and p["dias"] >= 1)


def pagos_probables(conn: sqlite3.Connection) -> dict:
    """Créditos pendientes sin abonos con un ingreso posterior de la misma guía que no paga ni abona a ningún crédito
    (un pago de Cartera no es una venta: _SQL_PARES). marcados: mismo valor y otro día (vienen marcados); revisar: el
    mismo día o con valor distinto (sin marcar)."""
    cerrados = periodos.cerrados(conn)
    marcados, revisar = [], []
    for par in _elegir_pares(conn):
        # el mes del pago (su categoría cambia) o uno cerrado después (su cartera al cierre cuenta la guía pendiente)
        par["mes_cerrado"] = _motivo_cierre(cerrados, par["pago_fecha"], 1, False, _PARA_UNIR)
        if par["pago_valor"] != par["credito_valor"]:
            par["motivo"] = "Valor distinto"
            revisar.append(par)
        elif par["dias"] < 1:
            par["motivo"] = "El mismo día"
            revisar.append(par)
        else:
            par["motivo"] = None
            marcados.append(par)
    # Los que un mes cerrado no deja unir, en una frase para la pantalla (desde el pago más antiguo de ellos: sus meses
    # cerrados incluyen los de todos)
    bloqueados = [p for p in marcados + revisar if p["mes_cerrado"]]
    cerrados_resumen = None
    if bloqueados:
        k = len(bloqueados)
        cierres = _cierres_desde(cerrados, min(p["pago_fecha"] for p in bloqueados))
        cerrados_resumen = {"n": k, "mensaje": _frase_cierres(cierres, k, False, _para_unir(k))}
    return {"marcados": marcados, "revisar": revisar, "n": len(marcados),
            "valor": sum(p["credito_valor"] for p in marcados), "n_revisar": len(revisar),
            "valor_revisar": sum(p["credito_valor"] for p in revisar), "cerrados": cerrados_resumen}


def enlazar_pagos(conn: sqlite3.Connection, pares: list[dict], usuario_id: int | None = None) -> dict:
    """Une cada crédito con su pago (ver el comentario del módulo). Lo que no se puede unir se omite con su motivo.
    Devuelve {lote, unidos, valor, omitidos: [{credito_id, pago_id, motivo}]}."""
    if len(pares or []) > MAX_PARES:
        raise ErrorValidacion(f"Se pueden unir hasta {MAX_PARES:,} pagos a la vez. Únalos en partes.".replace(",", "."))
    recaudo = Categorizador(conn).id_por_clave("recaudo")
    cerrados = periodos.cerrados(conn)
    lote = _nuevo_lote("E")
    unidos, omitidos, pagos_usados = [], [], set()
    for par in pares or []:
        try:
            cid, pid = int(par["credito_id"]), int(par["pago_id"])
        except (KeyError, TypeError, ValueError):
            raise ErrorValidacion("Algún pago no es válido. Actualice la página.")
        c = fila(conn, f"SELECT m.* FROM movimientos m WHERE m.id = ? AND {PENDIENTE}", (cid,))
        p = fila(conn, "SELECT * FROM movimientos WHERE id = ?", (pid,))
        motivo = None
        if not c:
            motivo = "El crédito ya no está pendiente."
        elif not p or p["anulado"] or p["tipo"] != "ingreso" or p["es_credito"]:
            motivo = "El pago ya no existe o fue anulado."
        elif str(p["fecha"])[:10] < str(c["fecha"])[:10]:
            motivo = "El pago es anterior al crédito."
        elif escalar(conn, "SELECT 1 FROM pagos_creditos WHERE pago_id = ? LIMIT 1", (pid,)):
            motivo = _PAGO_DE_CARTERA                   # ya repartió su valor (pago completo o abono)
        elif pid in pagos_usados or escalar(conn, "SELECT 1 FROM movimientos WHERE pagado_con_id = ? LIMIT 1", (pid,)):
            motivo = "Ese pago ya está unido con otro crédito."
        elif abonado := mv.abonado(conn, cid):
            motivo = _guia_con_abonos(abonado)          # unirla la daría por pagada del todo
        else:
            motivo = _motivo_cierre(cerrados, p["fecha"], 1, False, _PARA_UNIR)
        if motivo:
            omitidos.append({"credito_id": cid, "pago_id": pid, "motivo": motivo})
            continue
        pagos_usados.add(pid)
        conn.execute("""INSERT OR REPLACE INTO cartera_enlaces(credito_id, pago_id, categoria_antes, lote, creado_por)
                        VALUES (?, ?, ?, ?, ?)""", (cid, pid, p["categoria_id"], lote, usuario_id))
        conn.execute("UPDATE movimientos SET categoria_id = ?, modificado_en = ? WHERE id = ?", (recaudo, ahora(), pid))
        conn.execute("UPDATE movimientos SET pagado_con_id = ?, cobrado_en = ? WHERE id = ?",
                     (pid, str(p["fecha"])[:10], cid))
        unidos.append({"credito_id": cid, "pago_id": pid, "valor": c["valor"]})
    valor = sum(u["valor"] for u in unidos)
    if unidos:
        _guardar_lote(conn, lote, "enlazar", {"n": len(unidos), "valor": valor,
                                              "creditos": [u["credito_id"] for u in unidos]}, usuario_id)
        k = len(unidos)
        bitacora(conn, usuario_id, "enlazar_pagos", "cartera", None,
                 f"{_creditos_texto(k)} "
                 + _segun(k, "quedó pagado con la venta que ya tenía registrada",
                          "quedaron pagados con la venta que ya tenían registrada")
                 + f" ({formato_pesos(valor)}); "
                 + _segun(k, "esa venta pasó a ser un pago", "esas ventas pasaron a ser pagos")
                 + f" de crédito. Lote {lote}.")
    return {"lote": lote if unidos else None, "unidos": len(unidos), "valor": valor, "omitidos": omitidos}


def _soltar(conn: sqlite3.Connection, enlace: dict) -> dict | None:
    """Suelta un crédito de su pago (si sigue unido a ese pago). Devuelve el crédito o None si ya no estaba unido."""
    c = mv.obtener(conn, enlace["credito_id"])
    if not c or c["pagado_con_id"] != enlace["pago_id"]:
        conn.execute("DELETE FROM cartera_enlaces WHERE credito_id = ?", (enlace["credito_id"],))
        return None
    p = mv.obtener(conn, enlace["pago_id"])
    if p:
        periodos.verificar_mes_abierto(conn, p["fecha"])
    # vuelve a quedar pendiente desde la fecha en que quedó pagado: cambia la cartera de los meses cerrados después
    _verificar_cierres_despues(conn, c["cobrado_en"] or (p and p["fecha"]), 1, True, _PARA_DESHACER)
    conn.execute("UPDATE movimientos SET pagado_con_id = NULL, cobrado_en = NULL WHERE id = ?", (c["id"],))
    if p and not escalar(conn, "SELECT 1 FROM movimientos WHERE pagado_con_id = ? LIMIT 1", (p["id"],)):
        conn.execute("UPDATE movimientos SET categoria_id = COALESCE(?, categoria_id), modificado_en = ? WHERE id = ?",
                     (enlace["categoria_antes"], ahora(), p["id"]))
    conn.execute("DELETE FROM cartera_enlaces WHERE credito_id = ?", (c["id"],))
    return c


def deshacer_enlace(conn: sqlite3.Connection, credito_id: int, usuario_id: int | None = None) -> dict:
    """El crédito vuelve a quedar pendiente y el pago recupera la categoría que tenía. Solo para lo que se unió en
    «Depurar la cartera» (un pago registrado en Cartera se anula)."""
    enlace = fila(conn, "SELECT * FROM cartera_enlaces WHERE credito_id = ?", (credito_id,))
    if not enlace:
        raise ErrorValidacion("Este crédito no se unió con su pago al depurar la cartera. Si el pago está mal, "
                              "anúlelo desde el movimiento.")
    c = _soltar(conn, enlace)
    if c is None:
        raise ErrorValidacion("Este crédito ya no está unido con ese pago. Actualice la página.")
    bitacora(conn, usuario_id, "deshacer_enlace", "cartera", c["tercero_id"],
             f"El crédito de la guía {c['guia'] or c['id']} ({formato_pesos(c['valor'])}) volvió a quedar pendiente; "
             f"la venta que lo pagaba (N.º {enlace['pago_id']}) volvió a su categoría de antes.")
    return {"credito_id": c["id"], "pago_id": enlace["pago_id"], "valor": c["valor"]}


# ---------------------------------------------------------------------------------------------------------------------
# Depurar: dar por pagados los antiguos
# ---------------------------------------------------------------------------------------------------------------------
def _alcance(alcance: str | None, tercero_id: int | None) -> tuple[str, str, dict]:
    """(alcance, condición SQL, parámetros)."""
    alcance = alcance or ("cliente" if tercero_id else "todos")
    if alcance not in ALCANCES:
        raise ErrorValidacion("Elija a quién se le dan por pagados: todos, los créditos con cliente, los sin cliente "
                              "o un cliente.")
    if alcance == "cliente":
        if not tercero_id:
            raise ErrorValidacion("Elija el cliente.")
        return alcance, "m.tercero_id = :tercero", {"tercero": int(tercero_id)}
    if alcance == "con_cliente":
        return alcance, "m.tercero_id IS NOT NULL", {}
    if alcance == "sin_cliente":
        return alcance, "m.tercero_id IS NULL", {}
    return alcance, "1 = 1", {}


# «Dar por pagados» hasta :hasta cierra las guías vendidas hasta esa fecha, menos las que tienen un abono posterior: si
# no, la guía quedaría pagada antes de ese abono (invariante I6 de abonos.py). Lo que se da por pagado es el saldo
# (lo que faltaba), no el valor de la guía. Lo usan la vista previa y dar_por_pagados.
_SE_DA_POR_PAGADA = ("substr(m.fecha, 1, 10) <= :hasta AND NOT EXISTS (SELECT 1 FROM pagos_creditos pc "
                     "WHERE pc.credito_id = m.id AND pc.fecha > :hasta)")


def vista_previa_saldar(conn: sqlite3.Connection, hasta: str, alcance: str | None = None,
                        tercero_id: int | None = None) -> dict:
    """Lo que cerraría «Dar por pagados» hasta esa fecha, antes de confirmar: cantidad, valor, clientes y por cliente
    lo que se cierra y lo que queda pendiente. `mes_cerrado`: la frase si la fecha es de un mes cerrado o si hay un mes
    cerrado después (su cartera al cierre cuenta esas guías como pendientes): lo mismo que rechazaría dar_por_pagados."""
    hasta = normalizar_fecha(hasta, "fecha límite")
    alcance, cond, params = _alcance(alcance, tercero_id)
    params = {**params, "hasta": hasta}
    por = filas(conn, f"""
        SELECT m.tercero_id, t.nombre,
               SUM(CASE WHEN {_SE_DA_POR_PAGADA} THEN 1 ELSE 0 END) AS n,
               SUM(CASE WHEN {_SE_DA_POR_PAGADA} THEN {abonos.SALDO} ELSE 0 END) AS valor,
               SUM(CASE WHEN {_SE_DA_POR_PAGADA} THEN 0 ELSE 1 END) AS queda_n,
               SUM(CASE WHEN {_SE_DA_POR_PAGADA} THEN 0 ELSE {abonos.SALDO} END) AS queda_valor,
               MIN(substr(m.fecha, 1, 10)) AS desde
        FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id
        WHERE {PENDIENTE} AND {cond}
        GROUP BY m.tercero_id
        HAVING n > 0
        ORDER BY valor DESC, t.nombre""", params)
    n = sum(p["n"] for p in por)
    mes = periodos.mes_cerrado(conn, hasta)
    aviso = periodos.mensaje(mes) if mes else None
    if not aviso and n:
        cierres = _cierres_desde(periodos.cerrados(conn), hasta)
        aviso = _frase_cierres(cierres, n, False, _para_dar_por_pagadas(n, hasta)) if cierres else None
    sin = next((p for p in por if p["tercero_id"] is None), None)
    clientes = [p for p in por if p["tercero_id"] is not None]
    return {"hasta": hasta, "alcance": alcance, "tercero_id": tercero_id,
            "n": n, "valor": sum(p["valor"] for p in por),
            "clientes": len(clientes), "por_cliente": clientes,
            "sin_cliente": {"n": sin["n"], "valor": sin["valor"], "queda_n": sin["queda_n"],
                            "queda_valor": sin["queda_valor"], "desde": sin["desde"]} if sin else None,
            "queda_n": sum(p["queda_n"] for p in por), "queda_valor": sum(p["queda_valor"] for p in por),
            "mes_cerrado": aviso}


def dar_por_pagados(conn: sqlite3.Connection, hasta: str, alcance: str | None = None, tercero_id: int | None = None,
                    usuario_id: int | None = None) -> dict:
    """Da por cobrados, sin registrar dinero, los créditos pendientes vendidos hasta esa fecha (inclusive) del alcance
    elegido. Quedan con cobrado_en = la fecha y saldado_lote = el lote (para deshacerlo). {lote, n, valor}."""
    hasta = normalizar_fecha(hasta, "fecha límite")
    periodos.verificar_mes_abierto(conn, hasta)
    alcance, cond, params = _alcance(alcance, tercero_id)
    params = {**params, "hasta": hasta}
    lote = _nuevo_lote("S")
    elegidos = f"SELECT m.id FROM movimientos m WHERE {PENDIENTE} AND {cond} AND {_SE_DA_POR_PAGADA}"
    suma = fila(conn, f"SELECT COUNT(*) AS n, COALESCE(SUM({abonos.SALDO}), 0) AS valor FROM movimientos m "
                      f"WHERE m.id IN ({elegidos})", params)
    # pagadas el `hasta`, dejarían de contar en la cartera al cierre de los meses cerrados después
    _verificar_cierres_despues(conn, hasta, suma["n"], False, _para_dar_por_pagadas(suma["n"], hasta))
    n = conn.execute(f"UPDATE movimientos SET cobrado_en = :hasta, saldado_lote = :lote WHERE id IN ({elegidos})",
                     {**params, "lote": lote}).rowcount
    if n:      # sin créditos no cambia nada: ni lote ni bitácora
        _guardar_lote(conn, lote, "saldar", {"hasta": hasta, "alcance": alcance, "tercero_id": tercero_id, "n": n,
                                             "valor": suma["valor"]}, usuario_id)
        que = {"todos": "con y sin cliente", "con_cliente": "solo con cliente", "sin_cliente": "solo sin cliente",
               "cliente": "de un cliente"}[alcance]
        # «hasta AAAA-MM-DD: N crédito(s)» sin puntos de mil: así lo lee el Historial
        bitacora(conn, usuario_id, "saldar_historico", "cartera", tercero_id if alcance == "cliente" else None,
                 f"hasta {hasta}: {n} {_segun(n, 'crédito', 'créditos')} ({formato_pesos(suma['valor'])}, {que}), "
                 f"sin recibir dinero. Lote {lote}.")
    return {"lote": lote if n else None, "n": n, "valor": suma["valor"], "hasta": hasta, "alcance": alcance}


def saldar_historico(conn: sqlite3.Connection, hasta_fecha: str, tercero_id: int | None = None,
                     usuario_id: int | None = None, alcance: str | None = None) -> int:
    """Da por cobrados (sin registrar dinero) los créditos antiguos, p. ej. los importados de Excel. Sin cliente ni
    alcance: todos, con y sin cliente (lo de antes). Devuelve cuántos."""
    return dar_por_pagados(conn, hasta_fecha, alcance, tercero_id, usuario_id)["n"]


# ---------------------------------------------------------------------------------------------------------------------
# Depurar: créditos sin cliente
# ---------------------------------------------------------------------------------------------------------------------
def sin_cliente(conn: sqlite3.Connection) -> dict:
    """Créditos pendientes sin cliente agrupados por mes, con destino y destinatario; si la guía está en un reporte de
    Certipostal ya cargado, el remitente como cliente propuesto (el que ya existe, o el nombre para crearlo)."""
    guias = filas(conn, f"""
        SELECT m.id, substr(m.fecha, 1, 10) AS fecha, m.guia, m.valor, m.descripcion,
               COALESCE(NULLIF(m.destino, ''), g.destino) AS destino,
               COALESCE(NULLIF(m.destinatario, ''), g.destinatario) AS destinatario, g.remitente
        FROM movimientos m LEFT JOIN guias_plataforma g ON g.guia = m.guia
        WHERE {PENDIENTE} AND m.tercero_id IS NULL ORDER BY m.fecha, m.id""")
    nombres = {t["nombre_norm"]: t for t in filas(conn, "SELECT id, nombre, nombre_norm FROM terceros")}
    cerrados = periodos.cerrados(conn)
    meses: list[dict] = []
    propuestos = 0
    for g in guias:
        g["propuesto"] = None
        norm = normalizar_nombre(g.pop("remitente"))
        if norm:
            t = nombres.get(norm)
            g["propuesto"] = {"id": t["id"], "nombre": t["nombre"]} if t else {"id": None, "nombre": norm.title()}
            propuestos += 1
        mes = g["fecha"][:7]
        if not meses or meses[-1]["mes"] != mes:
            cerrado = cerrados.get(periodos.anio_mes(mes + "-01"))
            meses.append({"mes": mes, "nombre": nombre_mes(mes), "n": 0, "valor": 0, "guias": [],
                          "mes_cerrado": periodos.mensaje(cerrado) if cerrado else None})
        meses[-1]["guias"].append(g)
        meses[-1]["n"] += 1
        meses[-1]["valor"] += g["valor"]
    return {"meses": meses, "n": len(guias), "valor": sum(g["valor"] for g in guias), "propuestos": propuestos}


def asignar_cliente(conn: sqlite3.Connection, credito_ids: list[int], tercero_id: int | None = None,
                    tercero_nombre: str | None = None, usuario_id: int | None = None) -> dict:
    """Pone el cliente a varios créditos pendientes sin cliente (el que existe, o lo crea con ese nombre). Los de un
    mes cerrado o que ya tienen cliente se omiten con su motivo. {lote, n, valor, tercero, omitidos}."""
    from . import terceros as terceros_srv   # aquí: terceros importa PENDIENTE de este módulo

    ids = _ids(credito_ids)
    if not ids:
        raise ErrorValidacion("Marque al menos un crédito.")
    if len(ids) > MAX_CREDITOS:
        raise ErrorValidacion("Se pueden asignar hasta 20.000 créditos a la vez. Hágalo en partes.")
    if tercero_id:
        t = fila(conn, "SELECT id, nombre FROM terceros WHERE id = ?", (int(tercero_id),))
        if not t:
            raise ErrorValidacion("El cliente elegido no existe. Actualice la página.")
    else:
        if not normalizar_nombre(tercero_nombre):
            raise ErrorValidacion("Escriba el nombre del cliente.")
        tid = terceros_srv.obtener_o_crear(conn, tercero_nombre, tipo="cliente")
        t = fila(conn, "SELECT id, nombre FROM terceros WHERE id = ?", (tid,))
    cerrados = periodos.cerrados(conn)
    marcas = ",".join("?" * len(ids))
    creditos = {c["id"]: c for c in filas(conn, f"""SELECT m.id, m.fecha, m.valor, m.tercero_id FROM movimientos m
                                                   WHERE m.id IN ({marcas}) AND {PENDIENTE}""", ids)}
    hechos, omitidos = [], []
    for cid in ids:
        c = creditos.get(cid)
        if not c:
            omitidos.append({"credito_id": cid, "motivo": "Ya no está pendiente."})
        elif c["tercero_id"] is not None:
            omitidos.append({"credito_id": cid, "motivo": "Ya tiene cliente."})
        elif periodos.anio_mes(c["fecha"]) in cerrados:
            omitidos.append({"credito_id": cid, "motivo": periodos.mensaje(cerrados[periodos.anio_mes(c["fecha"])])})
        else:
            hechos.append(c)
    lote = _nuevo_lote("A")
    valor = sum(c["valor"] for c in hechos)
    if hechos:
        marcas_h = ",".join("?" * len(hechos))
        conn.execute(f"UPDATE movimientos SET tercero_id = ?, modificado_en = ? WHERE id IN ({marcas_h})",
                     [t["id"], ahora(), *[c["id"] for c in hechos]])
        _guardar_lote(conn, lote, "asignar", {"tercero_id": t["id"], "n": len(hechos), "valor": valor,
                                              "creditos": [c["id"] for c in hechos]}, usuario_id)
        bitacora(conn, usuario_id, "asignar_cliente", "cartera", t["id"],
                 f"{_creditos_texto(len(hechos))} sin cliente ({formato_pesos(valor)}) "
                 f"{_segun(len(hechos), 'quedó', 'quedaron')} a nombre de {t['nombre']}. Lote {lote}.")
    return {"lote": lote if hechos else None, "n": len(hechos), "valor": valor, "tercero": t, "omitidos": omitidos}


# ---------------------------------------------------------------------------------------------------------------------
# Depurar: lotes, deshacer, cifras y terminar
# ---------------------------------------------------------------------------------------------------------------------
def lotes(conn: sqlite3.Connection, limite: int = LOTES_DE_UNA_VEZ) -> list[dict]:
    """Lo hecho al depurar, lo más reciente primero (los `limite` más recientes): {lote, tipo, resumen (dict),
    creado_en, creado_por_nombre, deshecho_en}. Si el resumen trae tercero_id, también el nombre de ese cliente
    (tercero_nombre; None si ya no existe)."""
    salida = filas(conn, """SELECT l.lote, l.tipo, l.resumen, l.creado_en, l.deshecho_en, u.nombre AS creado_por_nombre
                            FROM cartera_lotes l LEFT JOIN usuarios u ON u.id = l.creado_por
                            ORDER BY l.creado_en DESC, l.rowid DESC LIMIT ?""", (_limite(limite, LOTES_DE_UNA_VEZ),))
    for l in salida:
        try:
            l["resumen"] = json.loads(l["resumen"] or "{}")
        except ValueError:
            l["resumen"] = {}
        if not isinstance(l["resumen"], dict):
            l["resumen"] = {}
        l["resumen"].pop("creditos", None)
        if l["resumen"].get("tercero_id"):
            l["resumen"]["tercero_nombre"] = escalar(conn, "SELECT nombre FROM terceros WHERE id = ?",
                                                     (l["resumen"]["tercero_id"],))
    return salida


def deshacer_lote(conn: sqlite3.Connection, lote: str, usuario_id: int | None = None) -> dict:
    """Deshace un lote: los créditos dados por pagados vuelven a quedar pendientes; los unidos con su pago se sueltan
    (y el pago recupera su categoría); los créditos a los que se les asignó cliente vuelven a quedar sin cliente.
    {tipo, n, valor}."""
    l = fila(conn, "SELECT * FROM cartera_lotes WHERE lote = ?", (str(lote or "")[:64],))
    if not l:
        raise ErrorValidacion("No se encontró eso que quiere deshacer. Actualice la página.")
    if l["deshecho_en"]:
        raise ErrorValidacion("Eso ya se deshizo.")
    try:
        datos = json.loads(l["resumen"] or "{}")
    except ValueError:
        datos = {}
    n = valor = 0
    if l["tipo"] == "saldar":
        if datos.get("hasta"):
            periodos.verificar_mes_abierto(conn, datos["hasta"])
        # lo que vuelve a quedar pendiente es el saldo (las guías conservan sus abonos), como lo dijo dar_por_pagados
        suma = fila(conn, f"""SELECT COUNT(*) AS n, COALESCE(SUM({abonos.SALDO}), 0) AS valor, MIN(m.cobrado_en) AS desde
                              FROM movimientos m
                              WHERE m.saldado_lote = ? AND m.es_credito = 1 AND m.pagado_con_id IS NULL""",
                    (l["lote"],))
        # vuelven a quedar pendientes desde el día en que quedaron pagadas (el `hasta` del lote)
        _verificar_cierres_despues(conn, suma["desde"] or datos.get("hasta"), suma["n"], True, _PARA_DESHACER)
        conn.execute("""UPDATE movimientos SET cobrado_en = NULL, saldado_lote = NULL
                        WHERE saldado_lote = ? AND es_credito = 1 AND pagado_con_id IS NULL""", (l["lote"],))
        n, valor = suma["n"], suma["valor"]
        bitacora(conn, usuario_id, "deshacer_pagados", "cartera", datos.get("tercero_id"),
                 f"hasta {datos.get('hasta', '')}: {n} {_segun(n, 'crédito', 'créditos')} ({formato_pesos(valor)}) "
                 f"{_segun(n, 'volvió a quedar pendiente', 'volvieron a quedar pendientes')}. Lote {l['lote']}.")
    elif l["tipo"] == "enlazar":
        enlaces = filas(conn, "SELECT * FROM cartera_enlaces WHERE lote = ? ORDER BY credito_id", (l["lote"],))
        # Antes de soltar nada: el mes de cada pago (la frase de siempre) y los meses cerrados después del primero
        unidos = filas(conn, """SELECT m.cobrado_en, p.fecha FROM cartera_enlaces e
                                JOIN movimientos m ON m.id = e.credito_id AND m.pagado_con_id = e.pago_id
                                JOIN movimientos p ON p.id = e.pago_id WHERE e.lote = ?""", (l["lote"],))
        periodos.verificar_meses_abiertos(conn, [u["fecha"] for u in unidos])
        if unidos:
            _verificar_cierres_despues(conn, min(str(u["cobrado_en"] or u["fecha"])[:10] for u in unidos), len(unidos),
                                       True, _PARA_DESHACER)
        for e in enlaces:
            c = _soltar(conn, e)
            if c:
                n += 1
                valor += c["valor"]
        bitacora(conn, usuario_id, "deshacer_enlace", "cartera", None,
                 f"{_creditos_texto(n)} ({formato_pesos(valor)}) "
                 + _segun(n, "volvió a quedar pendiente y la venta que lo pagaba volvió",
                          "volvieron a quedar pendientes y las ventas que los pagaban volvieron")
                 + f" a su categoría de antes. Lote {l['lote']}.")
    else:
        ids = [int(i) for i in datos.get("creditos", [])]
        tid = datos.get("tercero_id")
        if ids and tid:
            marcas = ",".join("?" * len(ids))
            afectados = filas(conn, f"""SELECT id, fecha, valor FROM movimientos
                                        WHERE id IN ({marcas}) AND tercero_id = ?""", [*ids, tid])
            periodos.verificar_meses_abiertos(conn, [a["fecha"] for a in afectados])
            if afectados:
                conn.execute(f"UPDATE movimientos SET tercero_id = NULL, modificado_en = ? WHERE id IN "
                             f"({','.join('?' * len(afectados))})", [ahora(), *[a["id"] for a in afectados]])
            n, valor = len(afectados), sum(a["valor"] for a in afectados)
        bitacora(conn, usuario_id, "quitar_cliente", "cartera", tid,
                 f"{_creditos_texto(n)} ({formato_pesos(valor)}) {_segun(n, 'volvió', 'volvieron')} a quedar sin "
                 f"cliente. Lote {l['lote']}.")
    conn.execute("UPDATE cartera_lotes SET deshecho_en = ?, deshecho_por = ? WHERE lote = ?",
                 (ahora(), usuario_id, l["lote"]))
    return {"tipo": l["tipo"], "n": n, "valor": valor}


def resumen_depuracion(conn: sqlite3.Connection, limite_lotes: int = LOTES_DE_UNA_VEZ) -> dict:
    """Cifras del asistente: cartera de hoy, pagos que ya aparecen, créditos sin cliente, antigüedad y lo hecho (los
    `limite_lotes` cambios más recientes; n_lotes y lotes_vigentes cuentan todos)."""
    r = resumen(conn)
    probables = pagos_probables(conn)
    hace_un_anio = (date.fromisoformat(r["hoy"]) - timedelta(days=365)).isoformat()
    antiguos = fila(conn, f"""SELECT COUNT(*) AS n, COALESCE(SUM(m.valor), 0) AS valor FROM movimientos m
                              WHERE {PENDIENTE} AND substr(m.fecha, 1, 10) < ?""", (hace_un_anio,))
    importados = fila(conn, f"""SELECT COUNT(*) AS n, COALESCE(SUM(m.valor), 0) AS valor FROM movimientos m
                                WHERE {PENDIENTE} AND m.importacion_id IS NOT NULL""")
    cuenta_lotes = fila(conn, """SELECT COUNT(*) AS n, COALESCE(SUM(deshecho_en IS NULL), 0) AS vigentes
                                 FROM cartera_lotes""")
    return {"total": r["total"], "n_creditos": r["n_creditos"], "n_clientes": r["n_clientes"],
            "sin_cliente": {"n": (r["sin_cliente"] or {}).get("pendientes", 0),
                            "valor": (r["sin_cliente"] or {}).get("valor", 0)},
            "pagos_probables": {"n": probables["n"], "valor": probables["valor"], "n_revisar": probables["n_revisar"]},
            "antiguos": {**antiguos, "antes_de": hace_un_anio}, "importados": importados,
            "tramos": r["tramos"], "depurada": r["depurada"], "hoy": r["hoy"], "lotes": lotes(conn, limite_lotes),
            "n_lotes": cuenta_lotes["n"], "lotes_vigentes": cuenta_lotes["vigentes"]}


def terminar_depuracion(conn: sqlite3.Connection, usuario_id: int | None = None, hoy: str | None = None) -> dict:
    """Guarda cartera_depurada = hoy y devuelve en qué quedó la cartera: «La cartera quedó en $ X de N clientes»."""
    hoy = _hoy(hoy)
    set_config(conn, "cartera_depurada", claves_config.normalizar("cartera_depurada", hoy))
    r = resumen(conn, hoy)
    sin = r["sin_cliente"] or {}
    clientes = "1 cliente" if r["n_clientes"] == 1 else f"{r['n_clientes']:,} clientes".replace(",", ".")
    mensaje = f"La cartera quedó en {formato_pesos(r['con_cliente']['valor'])} de {clientes}."
    if sin.get("pendientes"):
        mensaje += (f" Quedan {formato_pesos(sin['valor'])} en {_creditos_texto(sin['pendientes'])} sin cliente.")
    bitacora(conn, usuario_id, "marcar_cartera_depurada", "cartera", None, mensaje)
    return {"fecha": hoy, "total": r["total"], "valor_clientes": r["con_cliente"]["valor"],
            "n_clientes": r["n_clientes"], "sin_cliente": {"n": sin.get("pendientes", 0), "valor": sin.get("valor", 0)},
            "mensaje": mensaje}
