"""Caja del día: movimientos y totales del día, base, cuadre, cierre y reapertura.

FUNCIONES (otras áreas usan varias por su nombre: se conservan nombres, argumentos y claves de siempre)
    SQL_MOVS                        movimientos con nombres de categoría, cliente y cuentas, y cuántos soportes tienen
    cuenta_caja(conn)               la cuenta de efectivo que se cuadra
    denominaciones(conn)            billetes y monedas del conteo
    ultimo_cierre(conn, fecha, caja=None)  {fecha, queda, cambio}: el último cierre anterior con lo que quedó en la
                                    caja y el efectivo que entró o salió ese día después de contarla (QA1-cifras-02), o
                                    None
    sugerir_base(conn, fecha)       REN-01: lo que quedó en ese cierre + su cambio + lo que entró y salió de la caja en
                                    los días posteriores que no se cerraron (o se reabrieron)
    dias_en_base(conn, fecha)       esos días, para avisarlo: [{fecha, efecto, reabierta}]
    bases_tras_cierre(conn, desde, hasta)  {fecha: base_tras_cierre} de los días cerrados del rango cuya base cambió
                                    después del cierre (la cuenta de resumen_dia; para el Mes y Pendientes)
    movimientos_dia(conn, fecha)
    totales(movs, cuentas)          del día y por cuenta (abajo)
    resumen_dia(conn, fecha)        todo lo del día (abajo)
    dia_cerrado(conn, fecha)
    guardar_base(conn, fecha, base, usuario_id, nota=None)
    total_conteo(conteo)
    cerrar(conn, fecha, conteo, entrega=0, cuenta_entrega_id=None, observaciones=None, usuario_id=None)
    reabrir(conn, fecha, usuario_id, motivo=None)
    dias_sin_cerrar(conn, antes_de, limite=10)
    largos_guia(conn)               F16: largos de guía que tienen 2 % o más de las últimas 500 guías
    _cuadre(movs, caja_id, base) y _cambios_tras_cierre(cierre, cuadre)  las usa también services/calendario.py
                                    (cambios_tras_cierre: la vista Mes y el pendiente «Revisar la caja del …»), para
                                    que digan lo mismo que la caja del día: no cambiarles nombre ni argumentos (PS-3)

Meses cerrados (F14): guardar_base, cerrar y reabrir lanzan periodos.MesCerrado (423) antes de escribir nada.
Nadie cierra un día que todavía no llega ni le guarda la base (SER-16).

TOTALES (totales()[...]; los nombres de antes se conservan)
    ventas      ventas de contado (sin los pagos de crédito)    creditos    ventas a crédito
    recaudos    pagos de créditos                               vendido     ventas + creditos: lo vendido (CJ7)
    recibido    ventas + recaudos: lo que entró en dinero        ingresos    = recibido (nombre anterior; total_dia igual)
    gastos      egresos sin las entregas a la propietaria        entregas    entregas a la propietaria (y las del cierre)
    traslados   transferencias entre cuentas                     neto        ingresos − gastos (nombre anterior)
    n_ventas (contado + crédito), n_contado, n_creditos, n_recaudos, n_gastos, n_entregas, n_traslados, n_anulados,
    n_guias (ventas con guía), creditos_sin_pagar y n_creditos_sin_pagar (REN-07: de las ventas a crédito del día, lo
    que sigue sin cobrar)
    por_cuenta  [{cuenta_id, cuenta, clave, tipo, atajo, activa, ingresos, egresos, retiros, entradas, salidas, neto,
                 ventas, n_ventas, recaudos, n_recaudos}]: las cuentas activas siempre; las inactivas solo si tienen
                 movimiento, con su nombre real (REN-05). En el orden de las cuentas.

RESUMEN DEL DÍA (resumen_dia)
    fecha, cuenta_caja, movimientos, totales, adjuntos_dia, mes_cerrado (periodos.estado o None)
    cierre        la fila de cierres o None, con el conteo leído, cerrado_por_nombre e importado. Existe también con la
                  caja abierta (base guardada, caja reabierta): el cuadre guardado solo vale si `cerrado` (SER-04)
    cerrado       bool
    base_inicial  la base del día: la guardada o, si no hay, la sugerida
    base_guardada (None si no se ha guardado), base_sugerida, ultimo_cierre, dias_en_base. Con la caja abierta, una base
                  que nadie escribió (la que el cierre tomó de la propuesta, en un día reabierto) no cuenta como
                  guardada: vuelve a ser la propuesta de ahora (QA1-cifras-02). Escrita es la de POST /base (queda en
                  la bitácora) y la que vino del Excel
    base_distinta SER-05: la caja está abierta, hubo un cierre antes y la base guardada no es la propuesta
    base_tras_cierre  QA1-cifras-02: el día se cerró con la base que proponía el programa y hoy la propuesta es otra
                  (el día anterior cambió o se cerró de nuevo): {base_al_cerrar, base_ahora, diferencia_al_cerrar,
                  diferencia_ahora (la del cierre con la base de ahora)}; si no, None. Una base escrita no se compara
    cuadre        {base, recibido, n_recibido, gastos, n_gastos, entregas, n_entregas, entradas, salidas, debe_haber,
                  entrega_cierre}: debe_haber es lo que debe haber en la caja ANTES de la entrega del cierre
    efectivo_esperado  lo que hay en la caja según lo registrado, ya hecha la entrega del cierre vigente
    cambios_tras_cierre  SER-04: el día cerrado cambió después del cierre {esperado_al_cerrar, esperado_ahora,
                  contado, diferencia_ahora, entrega_al_cerrar, entrega_ahora}; si no, None
    reapertura    el día se cerró y se reabrió: {en, por, motivo}; si no, None
"""
from __future__ import annotations

import json
import re
import sqlite3

from ..db import bitacora, escalar, fila, filas, get_config
from ..util import ahora, formato_pesos, hoy_local, limpiar_texto
from . import abonos
from . import movimientos as mv
from . import periodos
from .categorizar import Categorizador

SQL_MOVS = """
SELECT m.*, c.nombre AS categoria, c.clave AS categoria_clave, t.nombre AS tercero,
       cu.nombre AS cuenta, cd.nombre AS cuenta_destino,
       (SELECT COUNT(*) FROM adjuntos a WHERE a.movimiento_id = m.id AND a.borrado_en IS NULL) AS n_adjuntos
FROM movimientos m
LEFT JOIN categorias c ON c.id = m.categoria_id
LEFT JOIN terceros t ON t.id = m.tercero_id
LEFT JOIN cuentas cu ON cu.id = m.cuenta_id
LEFT JOIN cuentas cd ON cd.id = m.cuenta_destino_id
"""

YA_CERRADO = "El día ya está cerrado."
DIA_FUTURO = "No se puede cerrar la caja de un día que todavía no llega. Revise la fecha."
BASE_FUTURA = "No se puede guardar la base de un día que todavía no llega. Revise la fecha."
MOTIVO_REABRIR = "Caja reabierta: se anula la entrega del cierre anterior"
LARGO_NOTA = 300
MUESTRA_GUIAS = 500          # F16: últimas guías con que se calculan los largos de esta oficina
MINIMO_GUIAS = 20            # con menos guías no se avisa nada
PARTE_MINIMA = 0.02          # un largo con menos del 2 % de las guías es raro

# Efecto de un movimiento en la cuenta :c (como _EFECTO de cuentas.py, escrito aquí para no importarlo en círculo)
_EFECTO = """COALESCE(SUM(CASE WHEN m.tipo = 'ingreso' AND m.cuenta_id = :c THEN m.valor
                              WHEN m.tipo = 'egreso' AND m.cuenta_id = :c THEN -m.valor
                              WHEN m.tipo = 'transferencia' AND m.cuenta_destino_id = :c THEN m.valor
                              WHEN m.tipo = 'transferencia' AND m.cuenta_id = :c THEN -m.valor ELSE 0 END), 0)"""
_ENTRE_CIERRE_Y_HOY = """m.fecha > :desde AND m.fecha < :hasta AND m.anulado = 0 AND m.es_credito = 0
                         AND (m.cuenta_id = :c OR m.cuenta_destino_id = :c)"""
# Lo que lee el cuadre (_cuadre y es_entrega) de los movimientos de un día, sin lo demás de SQL_MOVS
_MOVS_CUADRE = """SELECT m.tipo, m.valor, m.cuenta_id, m.cuenta_destino_id, m.anulado, m.es_credito, m.origen,
                         c.clave AS categoria_clave
                  FROM movimientos m LEFT JOIN categorias c ON c.id = m.categoria_id WHERE m.fecha = ?"""
# Lo que se guardó al cerrar y hace falta para comparar con lo de ahora
_CIERRE_GUARDADO = """SELECT fecha, queda_en_caja, base_inicial, efectivo_contado, efectivo_esperado, diferencia,
                             entrega_cierre, importacion_id, cerrado, cerrado_en FROM cierres"""


def cuenta_caja(conn: sqlite3.Connection) -> dict | None:
    """La cuenta de efectivo principal (la caja que se cuadra)."""
    return (fila(conn, "SELECT * FROM cuentas WHERE clave = 'efectivo' AND activa = 1")
            or fila(conn, "SELECT * FROM cuentas WHERE tipo = 'efectivo' AND activa = 1 ORDER BY orden, id LIMIT 1"))


def denominaciones(conn: sqlite3.Connection) -> list[int]:
    try:
        return [int(x) for x in json.loads(get_config(conn, "denominaciones", "[]") or "[]")]
    except (ValueError, TypeError):
        return [100000, 50000, 20000, 10000, 5000, 2000, 1000, 500, 200, 100, 50]


# ---------------------------------------------------------------------------------------------------------------------
# La base (REN-01, SER-05)
# ---------------------------------------------------------------------------------------------------------------------
def _efecto_tras_cierre(ci: dict, cuadre: dict) -> int:
    """QA1-cifras-02: el efectivo que entró o salió del día cerrado `ci` después de contarlo (un pago registrado tarde,
    un gasto agregado, una venta anulada, la entrega del cierre anulada aparte). `cuadre` es el de ese día ahora, con
    la base con que se cerró. Lo que explica la diferencia del cierre no cuenta: si faltaron 15.000 y después se
    registra el domicilio de 15.000 que se pagó con la caja, ese dinero ya no estaba al contar (igual con lo que
    sobró y un pago que llegó antes de contar). 0 en los cuadres importados o sin conteo."""
    if (ci.get("importacion_id") is not None or ci.get("efectivo_contado") is None
            or ci.get("efectivo_esperado") is None):
        return 0
    al_cerrar = int(ci["efectivo_esperado"])
    cambio = cuadre["debe_haber"] - al_cerrar
    dif = int(ci["diferencia"]) if ci.get("diferencia") is not None else int(ci["efectivo_contado"]) - al_cerrar
    explicado = 0
    if cambio and dif and (cambio > 0) == (dif > 0):
        explicado = min(abs(cambio), abs(dif)) * (1 if cambio > 0 else -1)
    return cambio - explicado - (cuadre["entrega_cierre"] - int(ci.get("entrega_cierre") or 0))


def _algo_despues_del_cierre(conn: sqlite3.Connection, fecha: str, cerrado_en: str) -> bool:
    """Algo del día se registró, se cambió, se anuló o se pasó a otro día después del cierre (o en el mismo segundo).
    Si no, un cuadre de ahora distinto del guardado no es dinero que entró o salió después de contar."""
    return bool(escalar(conn, """SELECT EXISTS (SELECT 1 FROM movimientos WHERE fecha = :f
                                                  AND (creado_en >= :c OR modificado_en >= :c))
                                     OR EXISTS (SELECT 1 FROM bitacora WHERE accion = 'editar' AND fecha_hora >= :c
                                                  AND detalle LIKE :d)""",
                        {"f": fecha, "c": cerrado_en, "d": f'%"fecha": ["{fecha}"%'}, 0))


def ultimo_cierre(conn: sqlite3.Connection, fecha: str, caja: dict | None = None) -> dict | None:
    """{fecha, queda, cambio} del último cierre anterior a `fecha` que dejó dicho lo que quedó en la caja. `cambio`:
    lo que entró o salió de la caja ese día después de contarla (_efecto_tras_cierre); 0 si nada del día se tocó
    después del cierre. `caja`: la cuenta de efectivo, si ya se tiene."""
    ci = fila(conn, _CIERRE_GUARDADO + """ WHERE fecha < ? AND cerrado = 1 AND queda_en_caja IS NOT NULL
                                           ORDER BY fecha DESC LIMIT 1""", (fecha,))
    if not ci:
        return None
    caja = caja or cuenta_caja(conn)
    cambio = 0
    if (caja and ci["importacion_id"] is None and ci["efectivo_contado"] is not None
            and ci["base_inicial"] is not None and ci["cerrado_en"]
            and _algo_despues_del_cierre(conn, ci["fecha"], ci["cerrado_en"])):
        movs = filas(conn, _MOVS_CUADRE, (ci["fecha"],))
        cambio = _efecto_tras_cierre(ci, _cuadre(movs, caja["id"], int(ci["base_inicial"])))
    return {"fecha": ci["fecha"], "queda": int(ci["queda_en_caja"]), "cambio": cambio}


def _base(conn: sqlite3.Connection, fecha: str, ult: dict | None, caja: dict | None) -> int:
    if not ult:
        return 0
    efecto = 0
    if caja:
        efecto = escalar(conn, f"SELECT {_EFECTO} FROM movimientos m WHERE {_ENTRE_CIERRE_Y_HOY}",
                         {"c": caja["id"], "desde": ult["fecha"], "hasta": fecha}, 0)
    return int(ult["queda"] or 0) + int(ult.get("cambio") or 0) + int(efecto or 0)


def sugerir_base(conn: sqlite3.Connection, fecha: str) -> int:
    """Lo que quedó en el último cierre + lo que entró o salió ese día después de contar + lo que entró y salió de la
    caja en los días posteriores sin cerrar o reabiertos (las entregas anuladas al reabrir y los créditos no cuentan,
    como en el resto de la caja)."""
    caja = cuenta_caja(conn)
    return _base(conn, fecha, ultimo_cierre(conn, fecha, caja), caja)


# Lo que deja la bitácora de una base que no es la propuesta (guardar_base): esa base se escribió a propósito
_BASE_ESCRITA = ("; propuesta ", "; sin cierre anterior")


def _base_a_mano(conn: sqlite3.Connection, fecha: str, cierre: dict) -> bool:
    """La base del día la escribió alguien: distinta de la propuesta o sin un cierre anterior que proponer nada (la
    bitácora lo dice), o vino del Excel. Confirmar la propuesta con Enter no la vuelve escrita: si la propuesta cambia
    después (QA1-cifras-02), la base la sigue."""
    if cierre.get("importacion_id") is not None:
        return True
    detalle = escalar(conn, """SELECT detalle FROM bitacora WHERE accion = 'base_caja' AND detalle LIKE ?
                               ORDER BY id DESC LIMIT 1""", (fecha + " base %",))
    if detalle is not None:
        return any(marca in detalle for marca in _BASE_ESCRITA)
    return bool(escalar(conn, "SELECT 1 FROM movimientos WHERE fecha = ? AND importacion_id IS NOT NULL LIMIT 1",
                        (fecha,)))


def _base_tras_cierre(conn: sqlite3.Connection, fecha: str, cierre: dict, ult: dict | None,
                      sugerida: int) -> dict | None:
    """QA1-cifras-02: el día cerrado `fecha` se cerró con la base que proponía el programa y hoy la propuesta es otra
    (el día anterior cambió después de su cierre, o se cerró de nuevo). La diferencia con la base de ahora es la del
    cierre menos lo que subió la base."""
    if (not ult or cierre.get("base_inicial") is None or cierre.get("efectivo_contado") is None
            or cierre.get("efectivo_esperado") is None):
        return None
    al_cerrar = int(cierre["base_inicial"])
    if al_cerrar == sugerida or _base_a_mano(conn, fecha, cierre):
        return None
    dif = (int(cierre["diferencia"]) if cierre.get("diferencia") is not None
           else int(cierre["efectivo_contado"]) - int(cierre["efectivo_esperado"]))
    return {"base_al_cerrar": al_cerrar, "base_ahora": sugerida, "diferencia_al_cerrar": dif,
            "diferencia_ahora": dif - (sugerida - al_cerrar)}


def bases_tras_cierre(conn: sqlite3.Connection, desde: str, hasta: str) -> dict[str, dict]:
    """{fecha: base_tras_cierre} de los días cerrados en el programa entre desde y hasta (ISO, inclusive) cuya base
    cambió después del cierre: la misma cuenta de resumen_dia, para que el Mes y Pendientes digan lo mismo que la caja
    del día."""
    caja = cuenta_caja(conn)
    salida = {}
    for ci in filas(conn, _CIERRE_GUARDADO + """ WHERE fecha BETWEEN ? AND ? AND cerrado = 1
                                                 AND importacion_id IS NULL AND efectivo_contado IS NOT NULL
                                                 ORDER BY fecha""", (desde, hasta)):
        ult = ultimo_cierre(conn, ci["fecha"], caja)
        cambio = _base_tras_cierre(conn, ci["fecha"], ci, ult, _base(conn, ci["fecha"], ult, caja))
        if cambio:
            salida[ci["fecha"]] = cambio
    return salida


def _dias_en_base(conn: sqlite3.Connection, fecha: str, ult: dict | None, caja: dict | None) -> list[dict]:
    if not ult or not caja:
        return []
    return [{"fecha": r["fecha"], "efecto": int(r["efecto"] or 0), "reabierta": bool(r["reabierta"])}
            for r in filas(conn, f"""
                SELECT m.fecha, {_EFECTO} AS efecto,
                       MAX(CASE WHEN ci.cerrado_en IS NOT NULL THEN 1 ELSE 0 END) AS reabierta
                FROM movimientos m LEFT JOIN cierres ci ON ci.fecha = m.fecha
                WHERE {_ENTRE_CIERRE_Y_HOY} AND COALESCE(ci.cerrado, 0) = 0
                GROUP BY m.fecha ORDER BY m.fecha LIMIT 60""",
                           {"c": caja["id"], "desde": ult["fecha"], "hasta": fecha})]


def dias_en_base(conn: sqlite3.Connection, fecha: str) -> list[dict]:
    """Días sin cerrar (o reabiertos) cuyo efectivo entró en la base de `fecha`: [{fecha, efecto, reabierta}]."""
    caja = cuenta_caja(conn)
    return _dias_en_base(conn, fecha, ultimo_cierre(conn, fecha, caja), caja)


# ---------------------------------------------------------------------------------------------------------------------
# Totales y cuadre
# ---------------------------------------------------------------------------------------------------------------------
# Los del día con `abonado` (lo ya abonado a cada crédito): totales() suma el SALDO de los créditos sin pagar; y con
# `paga_creditos` (1 si el ingreso pagó o abonó guías): al anularlo, la caja dice que esas guías vuelven a deber y que
# no se restaura
_PAGA_CREDITOS = ("(EXISTS (SELECT 1 FROM pagos_creditos pp WHERE pp.pago_id = m.id) "
                  "OR EXISTS (SELECT 1 FROM movimientos mp WHERE mp.pagado_con_id = m.id))")
_SQL_MOVS_DIA = SQL_MOVS.replace("\nFROM movimientos m\n", f",\n       {abonos.ABONADO} AS abonado,\n"
                                 f"       {_PAGA_CREDITOS} AS paga_creditos\nFROM movimientos m\n", 1)


def movimientos_dia(conn: sqlite3.Connection, fecha: str) -> list[dict]:
    return filas(conn, _SQL_MOVS_DIA + " WHERE m.fecha = ? ORDER BY m.id", (fecha,))


def es_entrega(m: dict) -> bool:
    """Un egreso que es entrega a la propietaria (por su categoría o porque se registró al cerrar la caja)."""
    return m.get("categoria_clave") == "propietaria" or m.get("origen") == "cierre"


def totales(movs: list[dict], cuentas: list[dict]) -> dict:
    """Totales del día. Las entregas de dinero a la propietaria no son gastos del negocio: van aparte, como en la
    fila ENTREGAS del Excel de caja. `cuentas`: todas (activas e inactivas), en su orden."""
    info = {c["id"]: c for c in cuentas}
    orden = {c["id"]: i for i, c in enumerate(cuentas)}
    por_cuenta: dict = {}

    def cta(cid, nombre: str | None = None) -> dict:
        if cid not in por_cuenta:
            c = info.get(cid) or {}
            por_cuenta[cid] = {
                "cuenta_id": cid, "cuenta": c.get("nombre") or nombre or "Cuenta sin nombre", "clave": c.get("clave"),
                "tipo": c.get("tipo") or "", "atajo": c.get("atajo"), "activa": bool(c.get("activa", 1)),
                "ingresos": 0, "egresos": 0, "retiros": 0, "entradas": 0, "salidas": 0,
                "ventas": 0, "n_ventas": 0, "recaudos": 0, "n_recaudos": 0}
        return por_cuenta[cid]

    for c in cuentas:
        if c.get("activa", 1):
            cta(c["id"])
    t = {k: 0 for k in ("ventas", "recaudos", "creditos", "gastos", "entregas", "traslados", "n_guias", "n_contado",
                        "n_creditos", "n_recaudos", "n_gastos", "n_entregas", "n_traslados", "n_anulados",
                        "creditos_sin_pagar", "n_creditos_sin_pagar")}
    for m in movs:
        if m["anulado"]:
            t["n_anulados"] += 1
            continue
        v = m["valor"] or 0
        if m["tipo"] == "ingreso":
            recaudo = m.get("categoria_clave") == "recaudo"
            if m["guia"] and not recaudo:
                t["n_guias"] += 1
            if m["es_credito"]:
                t["creditos"] += v
                t["n_creditos"] += 1
                if not m.get("pagado_con_id") and not m.get("cobrado_en"):
                    t["creditos_sin_pagar"] += v - (m.get("abonado") or 0)
                    t["n_creditos_sin_pagar"] += 1
                continue
            c = cta(m["cuenta_id"], m.get("cuenta"))
            c["ingresos"] += v
            if recaudo:
                t["recaudos"] += v
                t["n_recaudos"] += 1
                c["recaudos"] += v
                c["n_recaudos"] += 1
            else:
                t["ventas"] += v
                t["n_contado"] += 1
                c["ventas"] += v
                c["n_ventas"] += 1
        elif m["tipo"] == "egreso":
            c = cta(m["cuenta_id"], m.get("cuenta"))
            if es_entrega(m):
                c["retiros"] += v
                t["entregas"] += v
                t["n_entregas"] += 1
            else:
                c["egresos"] += v
                t["gastos"] += v
                t["n_gastos"] += 1
        else:
            cta(m["cuenta_id"], m.get("cuenta"))["salidas"] += v
            cta(m["cuenta_destino_id"], m.get("cuenta_destino"))["entradas"] += v
            t["traslados"] += v
            t["n_traslados"] += 1
    lista = sorted(por_cuenta.values(), key=lambda c: (orden.get(c["cuenta_id"], len(orden)), c["cuenta_id"] or 0))
    for c in lista:
        c["neto"] = c["ingresos"] - c["egresos"] - c["retiros"] + c["entradas"] - c["salidas"]
    t["vendido"] = t["ventas"] + t["creditos"]
    t["recibido"] = t["ventas"] + t["recaudos"]
    t["n_ventas"] = t["n_contado"] + t["n_creditos"]
    t["ingresos"] = t["recibido"]
    t["total_dia"] = t["ingresos"]
    t["neto"] = t["ingresos"] - t["gastos"]
    return {"por_cuenta": lista, **t}


def _cuadre(movs: list[dict], caja_id: int | None, base: int) -> dict:
    """Lo que debe haber en la caja: base + recibido en efectivo − gastos − entregas ± traslados. La entrega que se
    registra al cerrar (origen «cierre») va aparte: es lo que sale de lo contado."""
    c = {"base": base, "recibido": 0, "n_recibido": 0, "gastos": 0, "n_gastos": 0, "entregas": 0, "n_entregas": 0,
         "entradas": 0, "salidas": 0, "entrega_cierre": 0}
    for m in movs:
        if caja_id is None or m["anulado"] or m["es_credito"]:
            continue
        v = m["valor"] or 0
        del_cierre = m.get("origen") == "cierre"
        if m["tipo"] == "ingreso" and m["cuenta_id"] == caja_id:
            c["recibido"] += v
            c["n_recibido"] += 1
        elif m["tipo"] == "egreso" and m["cuenta_id"] == caja_id:
            if del_cierre:
                c["entrega_cierre"] += v
            elif es_entrega(m):
                c["entregas"] += v
                c["n_entregas"] += 1
            else:
                c["gastos"] += v
                c["n_gastos"] += 1
        elif m["tipo"] == "transferencia":
            if m["cuenta_id"] == caja_id:
                if del_cierre:
                    c["entrega_cierre"] += v
                else:
                    c["salidas"] += v
            if m["cuenta_destino_id"] == caja_id:
                c["entradas"] += v
    c["debe_haber"] = base + c["recibido"] - c["gastos"] - c["entregas"] + c["entradas"] - c["salidas"]
    return c


def _cambios_tras_cierre(cierre: dict, cuadre: dict) -> dict | None:
    """SER-04: el día cerrado cambió después del cierre (un gasto agregado por la administradora, la entrega del
    cierre anulada aparte...). Los cuadres importados del Excel no se comparan: allí la base no existía."""
    if (cierre.get("importacion_id") is not None or cierre.get("efectivo_contado") is None
            or cierre.get("efectivo_esperado") is None):
        return None
    al_cerrar, ahora_ = int(cierre["efectivo_esperado"]), cuadre["debe_haber"]
    entrega_al_cerrar, entrega_ahora = int(cierre.get("entrega_cierre") or 0), cuadre["entrega_cierre"]
    if al_cerrar == ahora_ and entrega_al_cerrar == entrega_ahora:
        return None
    contado = int(cierre["efectivo_contado"])
    return {"esperado_al_cerrar": al_cerrar, "esperado_ahora": ahora_, "contado": contado,
            "diferencia_ahora": contado - ahora_, "entrega_al_cerrar": entrega_al_cerrar,
            "entrega_ahora": entrega_ahora}


_MOTIVO = re.compile(r"\. Motivo: (.*?)(?:\. Cuadre anterior: |$)", re.S)


def _reapertura(conn: sqlite3.Connection, fecha: str) -> dict:
    b = fila(conn, """SELECT b.fecha_hora, b.detalle, u.nombre FROM bitacora b
                      LEFT JOIN usuarios u ON u.id = b.usuario_id
                      WHERE b.accion = 'reabrir_caja' AND (b.detalle = ? OR b.detalle LIKE ?)
                      ORDER BY b.id DESC LIMIT 1""", (fecha, fecha + ".%"))
    if not b:
        return {"en": None, "por": None, "motivo": None}
    m = _MOTIVO.search(b["detalle"] or "")
    return {"en": b["fecha_hora"], "por": b["nombre"], "motivo": m.group(1).strip() if m else None}


def resumen_dia(conn: sqlite3.Connection, fecha: str) -> dict:
    cuentas = filas(conn, "SELECT * FROM cuentas ORDER BY orden, id")
    movs = movimientos_dia(conn, fecha)
    tot = totales(movs, cuentas)
    cierre = fila(conn, """SELECT ci.*, u.nombre AS cerrado_por_nombre FROM cierres ci
                           LEFT JOIN usuarios u ON u.id = ci.cerrado_por WHERE ci.fecha = ?""", (fecha,))
    caja = cuenta_caja(conn)
    cerrado = bool(cierre and cierre["cerrado"])
    ult = ultimo_cierre(conn, fecha, caja)
    sugerida = _base(conn, fecha, ult, caja)
    base_guardada = int(cierre["base_inicial"]) if cierre and cierre["base_inicial"] is not None else None
    # QA1-cifras-02: con la caja abierta, la base que nadie escribió (la que tomó el cierre en un día reabierto, o la
    # propuesta confirmada con Enter) sigue a la propuesta de ahora
    if base_guardada is not None and not cerrado and ult and not _base_a_mano(conn, fecha, cierre):
        base_guardada = None
    base = base_guardada if base_guardada is not None else sugerida
    cuadre = _cuadre(movs, caja["id"] if caja else None, base)
    if cierre:
        try:
            cierre["conteo"] = json.loads(cierre["conteo"]) if cierre.get("conteo") else {}
        except ValueError:
            cierre["conteo"] = {}
        cierre["importado"] = cierre.get("importacion_id") is not None
    return {
        "fecha": fecha,
        "cuenta_caja": caja,
        "cierre": cierre,
        "cerrado": cerrado,
        "base_inicial": base,
        "base_guardada": base_guardada,
        "base_sugerida": sugerida,
        "base_distinta": bool(not cerrado and ult and base_guardada is not None and base_guardada != sugerida),
        "ultimo_cierre": ult,
        "dias_en_base": [] if cerrado else _dias_en_base(conn, fecha, ult, caja),
        "cuadre": cuadre,
        "efectivo_esperado": cuadre["debe_haber"] - cuadre["entrega_cierre"],
        "cambios_tras_cierre": _cambios_tras_cierre(cierre, cuadre) if cerrado else None,
        "base_tras_cierre": _base_tras_cierre(conn, fecha, cierre, ult, sugerida) if cerrado else None,
        "reapertura": _reapertura(conn, fecha) if cierre and not cerrado and cierre.get("cerrado_en") else None,
        "movimientos": movs,
        "totales": tot,
        "adjuntos_dia": filas(conn, "SELECT * FROM adjuntos WHERE fecha = ? AND movimiento_id IS NULL "
                                    "AND borrado_en IS NULL ORDER BY id", (fecha,)),
        # F14: si el día es de un mes cerrado, {anio, mes, nombre, cerrado_en, mensaje...} (la pantalla lo dice)
        "mes_cerrado": periodos.estado(conn, fecha),
    }


def dia_cerrado(conn: sqlite3.Connection, fecha: str) -> bool:
    return bool(escalar(conn, "SELECT cerrado FROM cierres WHERE fecha = ?", (fecha,), 0))


# ---------------------------------------------------------------------------------------------------------------------
# Base, cierre y reapertura
# ---------------------------------------------------------------------------------------------------------------------
def _nota(texto) -> str | None:
    texto = limpiar_texto(texto)
    return texto[:LARGO_NOTA].rstrip(" .") if texto else None


def guardar_base(conn: sqlite3.Connection, fecha: str, base: int, usuario_id: int | None,
                 nota: str | None = None) -> None:
    """Guarda la base del día. Si no es la que se propone (lo que quedó en el último cierre más los días sin cerrar),
    se acepta igual y la bitácora deja las dos cifras y la nota (SER-05). Así queda escrita: no cambia si la propuesta
    cambia después; la que es igual a la propuesta, sí (_base_a_mano, QA1-cifras-02)."""
    if base < 0:
        raise mv.ErrorValidacion("La base no puede ser negativa.")
    periodos.verificar_mes_abierto(conn, fecha)
    if fecha > hoy_local():
        raise mv.ErrorValidacion(BASE_FUTURA)
    if dia_cerrado(conn, fecha):
        raise mv.ErrorValidacion(YA_CERRADO)
    caja = cuenta_caja(conn)
    ult = ultimo_cierre(conn, fecha, caja)
    sugerida = _base(conn, fecha, ult, caja)
    conn.execute(
        """INSERT INTO cierres(fecha, base_inicial) VALUES (?, ?)
           ON CONFLICT(fecha) DO UPDATE SET base_inicial = excluded.base_inicial""",
        (fecha, int(base)),
    )
    detalle = f"{fecha} base {int(base)}"
    if not ult:
        detalle += "; sin cierre anterior"
    elif int(base) != sugerida:
        detalle += f"; propuesta {sugerida}"
    nota = _nota(nota)
    if nota:
        detalle += f"; nota: {nota}"
    bitacora(conn, usuario_id, "base_caja", "cierre", None, detalle)


def total_conteo(conteo: dict) -> int:
    total = 0
    for den, cant in (conteo or {}).items():
        try:
            cantidad = int(cant or 0)
        except (TypeError, ValueError):
            raise mv.ErrorValidacion("Las cantidades del conteo deben ser números.")
        if cantidad < 0:
            raise mv.ErrorValidacion("Las cantidades del conteo no pueden ser negativas.")
        if den == "otros":
            total += cantidad
        else:
            total += int(den) * cantidad
    return total


def cerrar(conn: sqlite3.Connection, fecha: str, conteo: dict, entrega: int = 0,
           cuenta_entrega_id: int | None = None, observaciones: str | None = None,
           usuario_id: int | None = None) -> dict:
    """Cuadre de caja: compara el efectivo contado con lo que debe haber y registra la entrega."""
    periodos.verificar_mes_abierto(conn, fecha)
    if fecha > hoy_local():
        raise mv.ErrorValidacion(DIA_FUTURO)
    if dia_cerrado(conn, fecha):
        raise mv.ErrorValidacion(YA_CERRADO)
    entrega = int(entrega or 0)
    if entrega < 0:
        raise mv.ErrorValidacion("La entrega no puede ser negativa.")
    res = resumen_dia(conn, fecha)
    contado = total_conteo(conteo)
    if entrega > contado:
        raise mv.ErrorValidacion("La entrega no puede ser mayor que el efectivo contado.")
    esperado = res["cuadre"]["debe_haber"]
    caja = res["cuenta_caja"]
    if entrega > 0:
        if not caja:
            raise mv.ErrorValidacion("No hay una cuenta de efectivo configurada.")
        if cuenta_entrega_id:
            mv.crear(conn, fecha=fecha, tipo="transferencia", valor=entrega, cuenta_id=caja["id"],
                     cuenta_destino_id=cuenta_entrega_id, descripcion="Consignación / entrega al cierre de caja",
                     creado_por=usuario_id, origen="cierre")
        else:
            cat = Categorizador(conn).id_por_clave("propietaria")
            mv.crear(conn, fecha=fecha, tipo="egreso", valor=entrega, cuenta_id=caja["id"], categoria_id=cat,
                     descripcion="Entrega de efectivo al cierre de caja", creado_por=usuario_id, origen="cierre")
    obs = limpiar_texto(observaciones)
    # Un día importado que se reabrió y se vuelve a cerrar aquí queda como cierre del programa (IM-P5): sin el
    # importacion_id (ya no es «importado», el cuadre se compara con lo que cambie después y en las diferencias de
    # cuadre va con quien lo cerró) y con la base con que se cuadró. Importar lo sigue reconociendo como trabajo de la
    # persona en los días de esa importación (importers/runner.py, _cierres_rehechos).
    conn.execute(
        """INSERT INTO cierres(fecha, base_inicial, conteo, efectivo_contado, efectivo_esperado, diferencia,
                               entrega_cierre, queda_en_caja, observaciones, cerrado, cerrado_por, cerrado_en)
           VALUES (:fecha, :base, :conteo, :contado, :esperado, :dif, :entrega, :queda, :obs, 1, :uid, :ahora)
           ON CONFLICT(fecha) DO UPDATE SET base_inicial = excluded.base_inicial, conteo = excluded.conteo,
               efectivo_contado = excluded.efectivo_contado, efectivo_esperado = excluded.efectivo_esperado,
               diferencia = excluded.diferencia, entrega_cierre = excluded.entrega_cierre,
               queda_en_caja = excluded.queda_en_caja, observaciones = excluded.observaciones, cerrado = 1,
               cerrado_por = excluded.cerrado_por, cerrado_en = excluded.cerrado_en, importacion_id = NULL""",
        {"fecha": fecha, "base": res["base_inicial"], "conteo": json.dumps(conteo or {}), "contado": contado,
         "esperado": esperado, "dif": contado - esperado, "entrega": entrega, "queda": contado - entrega,
         "obs": obs[:2000] if obs else None, "uid": usuario_id, "ahora": ahora()},
    )
    # El formato lo lee la bitácora en palabras (services/historial.py): no cambiarlo
    bitacora(conn, usuario_id, "cerrar_caja", "cierre", None,
             f"{fecha} contado {contado} esperado {esperado} diferencia {contado - esperado}")
    return resumen_dia(conn, fecha)


def reabrir(conn: sqlite3.Connection, fecha: str, usuario_id: int | None, motivo: str | None = None) -> None:
    """Reabre el día. La entrega del cierre se anula para que al volver a cerrar no quede doble. El cuadre anterior
    queda en la bitácora (SER-04): la fila se conserva, pero con la caja abierta nadie lo muestra como vigente."""
    periodos.verificar_mes_abierto(conn, fecha)
    previo = fila(conn, "SELECT * FROM cierres WHERE fecha = ?", (fecha,))
    for (mid,) in conn.execute("SELECT id FROM movimientos WHERE fecha = ? AND origen = 'cierre' AND anulado = 0",
                               (fecha,)).fetchall():
        mv.anular(conn, mid, MOTIVO_REABRIR, usuario_id)
    conn.execute("UPDATE cierres SET cerrado = 0 WHERE fecha = ?", (fecha,))
    detalle = fecha
    motivo = _nota(motivo)
    if motivo:
        detalle += f". Motivo: {motivo}"
    if previo and previo["cerrado"] and previo["efectivo_contado"] is not None:
        cifras = [("contado", previo["efectivo_contado"]), ("esperado", previo["efectivo_esperado"]),
                  ("diferencia", previo["diferencia"]), ("entrega", previo["entrega_cierre"]),
                  ("queda", previo["queda_en_caja"])]
        detalle += ". Cuadre anterior: " + ", ".join(f"{k} {formato_pesos(v)}" for k, v in cifras if v is not None)
    bitacora(conn, usuario_id, "reabrir_caja", "cierre", None, detalle)


def dias_sin_cerrar(conn: sqlite3.Connection, antes_de: str, limite: int = 10) -> list[str]:
    """Días con movimientos que no tienen cierre (para avisar en el tablero)."""
    return [r[0] for r in conn.execute(
        """SELECT DISTINCT m.fecha FROM movimientos m
           LEFT JOIN cierres c ON c.fecha = m.fecha
           WHERE m.fecha < ? AND m.anulado = 0 AND m.importacion_id IS NULL AND COALESCE(c.cerrado, 0) = 0
           ORDER BY m.fecha DESC LIMIT ?""", (antes_de, limite)).fetchall()]


# ---------------------------------------------------------------------------------------------------------------------
# F16: largos de guía de esta oficina
# ---------------------------------------------------------------------------------------------------------------------
def largos_guia(conn: sqlite3.Connection) -> list[int]:
    """Largos que tienen el 2 % o más de las últimas 500 guías vendidas (sin pagos de crédito). Con menos de 20
    guías, ninguno: no hay con qué comparar. La pantalla avisa, sin impedir nada, si una guía escrita a mano tiene
    otro largo."""
    cuentas: dict[int, int] = {}
    total = 0
    for (largo,) in conn.execute(
            """SELECT LENGTH(m.guia) FROM movimientos m LEFT JOIN categorias k ON k.id = m.categoria_id
               WHERE m.tipo = 'ingreso' AND m.anulado = 0 AND m.guia IS NOT NULL AND m.guia <> ''
                 AND COALESCE(k.clave, '') <> 'recaudo'
               ORDER BY m.id DESC LIMIT ?""", (MUESTRA_GUIAS,)):
        cuentas[largo] = cuentas.get(largo, 0) + 1
        total += 1
    if total < MINIMO_GUIAS:
        return []
    return sorted(largo for largo, n in cuentas.items() if n / total >= PARTE_MINIMA)
