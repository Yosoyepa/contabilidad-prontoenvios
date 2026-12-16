"""Calendario de la caja (F07): el mes día por día y las diferencias de cuadre de un rango.

FUNCIONES
    leer_mes('AAAA-MM') -> (anio, mes)          o ErrorValidacion con la frase para la persona
    mes(conn, anio, mes, hoy=None) -> dict      el mes para la vista Mes (GET /api/calendario)
    diferencias(conn, desde, hasta) -> dict     cuadres con diferencia, acumulado y por cajero
                                                (GET /api/calendario/diferencias)
    cambios_tras_cierre(conn, desde, hasta)     {fecha: cambios} de los días cerrados que cambiaron después del cierre
                                                (SER-04; lo usan mes() y el pendiente de pendientes_caja.py)
    frase_cambio(cambios) -> str                «al cerrar debía haber $ 54.000; con los cambios, $ 74.000»
    frase_base(base) -> str                     «la base se cerró con $ 50.000 y ahora es $ 70.000; con ella, cuadra»
                                                (base_tras_cierre, QA1-cifras-02)

ESTADO DE CADA DÍA (la pantalla lo dice en palabras: «Cerrada», «Abierta», «Importada»; sin movimientos, nada)
    'cerrada'    la caja se cerró en el programa; o el cuadre vino del Excel y después se registró algo en el programa
    'importada'  todo vino de una importación (movimientos y, si lo hay, el cuadre) y nadie la cerró en el programa
    'abierta'    hay movimientos registrados en el programa sin cierre, o la caja se reabrió
    None         sin movimientos (los anulados no cuentan) y sin cuadre

    cerrado      True si la caja del día está cerrada (también un cuadre importado): con 'importada' puede ser
                 cualquiera de los dos

CIFRAS DE CADA DÍA (las mismas de la caja del día, services/caja.totales)
    vendido        ventas del día, también las de crédito; no los pagos de crédito
    n_guias        ventas con guía · creditos · pagos_credito · gastos (sin entregas) · entregas
    diferencia     del cuadre cerrado (contado − esperado): negativa faltó, positiva sobró; None sin cuadre. Es la del
                   cierre: si después cambió el día, lo dice cambios_tras_cierre. Si lo que cambió es la base
                   (base_tras_cierre), es la de ahora, con la base de ahora (diferencia_ahora), como en la caja del día
    cambios_tras_cierre  la caja se cerró en el programa y después cambió lo que debe haber en ella o la entrega del
                   cierre (QA1-cajero-04): {esperado_al_cerrar, esperado_ahora, contado, diferencia_ahora,
                   entrega_al_cerrar, entrega_ahora}, las MISMAS cifras de la caja del día (services/caja.resumen_dia,
                   que hace la cuenta con las mismas funciones); None si no cambió, si no está cerrada o si el cuadre
                   vino del Excel. En los totales, `cambiadas` cuenta esos días y los de base_tras_cierre
    base_tras_cierre  QA1-cifras-02: se cerró con la base que proponía el programa y hoy la propuesta es otra (el día
                   anterior recibió o pagó efectivo después de su cierre, o se cerró de nuevo): {base_al_cerrar,
                   base_ahora, diferencia_al_cerrar, diferencia_ahora} de services/caja.bases_tras_cierre (la misma
                   cuenta de resumen_dia); None si no. La pantalla lo dice «Cambió», como cambios_tras_cierre
    n_soportes     soportes del día (los de cada movimiento no cuentan aquí)
    comparacion    con el reporte de Certipostal: 'coincide' | 'diferencias' | 'sin_comparar' (tiene guías y no se ha
                   comparado) | None (sin guías ni comparación)
"""
from __future__ import annotations

import calendar
import re
import sqlite3
from datetime import date

from .. import db
from ..util import ANIO_MAXIMO, ANIO_MINIMO, ErrorValidacion, hoy_local, normalizar_fecha, pesos
from . import caja, conciliacion, periodos

ESTADOS = ("cerrada", "abierta", "importada")
IMPORTADO = "Importado de Excel"          # quién cerró un cuadre que vino del Excel
SIN_NOMBRE = "Sin nombre"

_MES = re.compile(r"\s*(\d{4})-(\d{2})\s*")
_RECAUDO = "COALESCE(k.clave, '') = 'recaudo'"
_ENTREGA = "(COALESCE(k.clave, '') = 'propietaria' OR COALESCE(m.origen, '') = 'cierre')"

_SQL_CIFRAS = f"""
SELECT m.fecha,
       COUNT(*) AS n_movimientos,
       SUM(CASE WHEN m.importacion_id IS NULL THEN 1 ELSE 0 END) AS n_registrados,
       SUM(CASE WHEN m.tipo = 'ingreso' AND NOT {_RECAUDO} THEN m.valor ELSE 0 END) AS vendido,
       SUM(CASE WHEN m.tipo = 'ingreso' AND NOT {_RECAUDO} AND COALESCE(m.guia, '') <> '' THEN 1 ELSE 0 END) AS n_guias,
       SUM(CASE WHEN m.tipo = 'ingreso' AND m.es_credito = 1 AND NOT {_RECAUDO} THEN m.valor ELSE 0 END) AS creditos,
       SUM(CASE WHEN m.tipo = 'ingreso' AND {_RECAUDO} THEN m.valor ELSE 0 END) AS pagos_credito,
       SUM(CASE WHEN m.tipo = 'egreso' AND NOT {_ENTREGA} THEN m.valor ELSE 0 END) AS gastos,
       SUM(CASE WHEN m.tipo = 'egreso' AND {_ENTREGA} THEN m.valor ELSE 0 END) AS entregas
FROM movimientos m LEFT JOIN categorias k ON k.id = m.categoria_id
WHERE m.fecha BETWEEN ? AND ? AND m.anulado = 0
GROUP BY m.fecha"""

_SQL_CIERRES = """
SELECT ci.fecha, ci.cerrado, ci.cerrado_en, ci.importacion_id, ci.observaciones,
       ci.efectivo_esperado AS esperado, ci.efectivo_contado AS contado,
       CASE WHEN ci.efectivo_contado IS NULL THEN NULL
            ELSE COALESCE(ci.diferencia, ci.efectivo_contado - COALESCE(ci.efectivo_esperado, 0)) END AS diferencia,
       ci.cerrado_por, u.nombre AS cerrado_por_nombre
FROM cierres ci LEFT JOIN usuarios u ON u.id = ci.cerrado_por
WHERE ci.fecha BETWEEN ? AND ?"""

_SQL_SOPORTES = """
SELECT fecha, COUNT(*) FROM adjuntos
WHERE fecha BETWEEN ? AND ? AND movimiento_id IS NULL AND tercero_id IS NULL AND borrado_en IS NULL
GROUP BY fecha"""

# Cambios después del cierre (SER-04): lo que se guardó al cerrar en el programa y los movimientos que tocan el
# efectivo, con los campos que lee el cuadre de la caja del día (services/caja._cuadre y es_entrega)
_SQL_CIERRES_CUADRE = """
SELECT fecha, base_inicial, efectivo_esperado, efectivo_contado, entrega_cierre, importacion_id
FROM cierres
WHERE cerrado = 1 AND fecha BETWEEN ? AND ? AND importacion_id IS NULL
  AND efectivo_contado IS NOT NULL AND efectivo_esperado IS NOT NULL
ORDER BY fecha"""

_SQL_MOVS_CUADRE = """
SELECT m.fecha, m.tipo, m.valor, m.cuenta_id, m.cuenta_destino_id, m.anulado, m.es_credito, m.origen,
       k.clave AS categoria_clave
FROM movimientos m LEFT JOIN categorias k ON k.id = m.categoria_id
WHERE m.fecha BETWEEN ? AND ? AND m.anulado = 0 AND m.es_credito = 0"""


# ---------------------------------------------------------------------------------------------------------------------
# El mes
# ---------------------------------------------------------------------------------------------------------------------
def _validar(anio: int, mes: int) -> None:
    if not (ANIO_MINIMO <= anio <= ANIO_MAXIMO and 1 <= mes <= 12):
        raise ErrorValidacion(f"Ese mes no es válido: escríbalo como AAAA-MM, de {ANIO_MINIMO} a {ANIO_MAXIMO}.")


def leer_mes(texto) -> tuple[int, int]:
    """'2026-03' -> (2026, 3)."""
    m = _MES.fullmatch(str(texto or ""))
    if not m:
        raise ErrorValidacion("Escriba el mes como AAAA-MM, por ejemplo 2026-03.")
    anio, mes_ = int(m[1]), int(m[2])
    _validar(anio, mes_)
    return anio, mes_


def clave(anio: int, mes_: int) -> str:
    return f"{anio:04d}-{mes_:02d}"


def _vecino(anio: int, mes_: int, paso: int) -> str | None:
    total = anio * 12 + (mes_ - 1) + paso
    a, m = divmod(total, 12)
    return clave(a, m + 1) if ANIO_MINIMO <= a <= ANIO_MAXIMO else None


def _estado(cifras: dict | None, cierre: dict | None) -> str | None:
    n_mov = cifras["n_movimientos"] if cifras else 0
    n_reg = cifras["n_registrados"] if cifras else 0
    if cierre and cierre["cerrado"]:
        if cierre["importacion_id"] is None:
            return "cerrada"
        return "cerrada" if n_reg else "importada"
    if not n_mov:
        return None
    if n_reg or cierre:          # registrado en el programa sin cerrar, o una caja reabierta
        return "abierta"
    return "importada"


def estado_de_dia(conn: sqlite3.Connection, fecha) -> str | None:
    """'cerrada' | 'abierta' | 'importada' | None de un solo día: la palabra que muestra el calendario (la usa la
    comparación con el reporte para decir de qué caja se trata)."""
    fecha = normalizar_fecha(fecha)
    return _estado(db.fila(conn, _SQL_CIFRAS, (fecha, fecha)), db.fila(conn, _SQL_CIERRES, (fecha, fecha)))


def _dia(f: date, hoy: str, cifras: dict | None, cierre: dict | None, n_soportes: int,
         comparado: dict | None, cambios: dict | None = None, base: dict | None = None) -> dict:
    fecha = f.isoformat()
    c = cifras or {}
    estado = _estado(cifras, cierre)
    cerrado = bool(cierre and cierre["cerrado"])
    importado = bool(cerrado and cierre["importacion_id"] is not None)
    base = base if cerrado and not importado else None
    # QA1-cifras-02: si la base cambió después del cierre, la diferencia es la de ahora (la caja del día dice lo mismo)
    diferencia = (base["diferencia_ahora"] if base else cierre["diferencia"]) if cerrado else None
    esperado = cierre["esperado"] if cerrado else None
    if base and esperado is not None:
        esperado += base["base_ahora"] - base["base_al_cerrar"]
    n_guias = int(c.get("n_guias") or 0)
    if comparado:
        comparacion = comparado["estado"]
    else:
        comparacion = "sin_comparar" if n_guias else None
    return {
        "fecha": fecha, "dia": f.day, "dia_semana": f.weekday(),
        "es_hoy": fecha == hoy, "es_futuro": fecha > hoy,
        "estado": estado, "cerrado": cerrado,
        "n_movimientos": int(c.get("n_movimientos") or 0),
        "vendido": int(c.get("vendido") or 0), "n_guias": n_guias,
        "creditos": int(c.get("creditos") or 0), "pagos_credito": int(c.get("pagos_credito") or 0),
        "gastos": int(c.get("gastos") or 0), "entregas": int(c.get("entregas") or 0),
        "diferencia": diferencia,
        "cambios_tras_cierre": cambios if cerrado and not importado else None,
        "base_tras_cierre": base,
        "esperado": esperado,
        "contado": cierre["contado"] if cerrado else None,
        "cerrado_por": None if not cerrado or importado else (cierre["cerrado_por_nombre"] or SIN_NOMBRE),
        "cerrado_en": cierre["cerrado_en"] if cerrado else None,
        "cuadre_importado": importado,
        "observaciones": (cierre["observaciones"] or None) if cerrado else None,
        "n_soportes": int(n_soportes or 0),
        "comparacion": comparacion,
        "diferencias_reporte": comparado["diferencias"] if comparado else None,
        "observacion_reporte": comparado.get("observacion") if comparado else None,
    }


def _totales(dias: list[dict]) -> dict:
    t = {"dias_con_movimiento": 0, "cerradas": 0, "abiertas": 0, "importadas": 0,
         "vendido": 0, "n_guias": 0, "creditos": 0, "pagos_credito": 0, "gastos": 0, "entregas": 0,
         "cuadres": 0, "con_diferencia": 0, "faltantes": 0, "sobrantes": 0, "diferencia_neta": 0, "cambiadas": 0,
         "comparadas": 0, "coinciden": 0, "con_diferencias_reporte": 0, "sin_comparar": 0}
    plural = {"cerrada": "cerradas", "abierta": "abiertas", "importada": "importadas"}
    for d in dias:
        if d["estado"]:
            t["dias_con_movimiento"] += 1
            t[plural[d["estado"]]] += 1
        for campo in ("vendido", "n_guias", "creditos", "pagos_credito", "gastos", "entregas"):
            t[campo] += d[campo]
        dif = d["diferencia"]
        if dif is not None:
            t["cuadres"] += 1
            t["diferencia_neta"] += dif
            if dif:
                t["con_diferencia"] += 1
                t["faltantes" if dif < 0 else "sobrantes"] += abs(dif)
        if d["cambios_tras_cierre"] or d["base_tras_cierre"]:
            t["cambiadas"] += 1
        if d["comparacion"] in ("coincide", "diferencias"):
            t["comparadas"] += 1
            t["coinciden" if d["comparacion"] == "coincide" else "con_diferencias_reporte"] += 1
        elif d["comparacion"] == "sin_comparar":
            t["sin_comparar"] += 1
    return t


def mes(conn: sqlite3.Connection, anio: int, mes_: int, hoy: str | None = None) -> dict:
    """El mes día por día con sus totales. Pocas consultas para todo el mes."""
    _validar(anio, mes_)
    hoy = normalizar_fecha(hoy) if hoy else hoy_local()
    n = calendar.monthrange(anio, mes_)[1]
    desde, hasta = f"{clave(anio, mes_)}-01", f"{clave(anio, mes_)}-{n:02d}"
    cifras = {r["fecha"]: r for r in db.filas(conn, _SQL_CIFRAS, (desde, hasta))}
    cierres = {r["fecha"]: r for r in db.filas(conn, _SQL_CIERRES, (desde, hasta))}
    soportes = {f: c for f, c in conn.execute(_SQL_SOPORTES, (desde, hasta))}
    comparados = conciliacion.resumen(conn, desde, hasta)
    cambios = cambios_tras_cierre(conn, desde, hasta)
    bases = caja.bases_tras_cierre(conn, desde, hasta)
    dias = []
    for d in range(1, n + 1):
        f = date(anio, mes_, d)
        k = f.isoformat()
        dias.append(_dia(f, hoy, cifras.get(k), cierres.get(k), soportes.get(k, 0), comparados.get(k),
                         cambios.get(k), bases.get(k)))
    return {
        "anio": anio, "mes": mes_, "clave": clave(anio, mes_), "nombre": periodos.nombre_mes(anio, mes_),
        "desde": desde, "hasta": hasta, "hoy": hoy,
        "es_mes_actual": hoy[:7] == clave(anio, mes_),
        "anterior": _vecino(anio, mes_, -1), "siguiente": _vecino(anio, mes_, 1),
        "con_domingo": any(x["estado"] and x["dia_semana"] == 6 for x in dias),
        "mes_cerrado": periodos.estado_mes(conn, anio, mes_),
        "usa_comparacion": conciliacion.oficina_usa_la_comparacion(conn),
        "dias": dias,
        "totales": _totales(dias),
    }


# ---------------------------------------------------------------------------------------------------------------------
# Cajas que cambiaron después del cierre (SER-04 en la vista Mes, QA1-cajero-04)
# ---------------------------------------------------------------------------------------------------------------------
def cambios_tras_cierre(conn: sqlite3.Connection, desde, hasta) -> dict[str, dict]:
    """{fecha: cambios} de los días cerrados en el programa entre desde y hasta que cambiaron después del cierre:
    {esperado_al_cerrar, esperado_ahora, contado, diferencia_ahora, entrega_al_cerrar, entrega_ahora}.

    Es la cuenta de la caja del día (services/caja.resumen_dia), con sus mismas funciones (_cuadre y
    _cambios_tras_cierre), para que la vista Mes y la caja del día nunca digan cosas distintas del mismo día: la base
    es la que se guardó al cerrar (un cierre viejo sin ella usa la propuesta, como resumen_dia). Los cuadres importados
    del Excel no se comparan. Dos consultas para todo el rango (más una por cada cierre viejo sin base)."""
    desde, hasta = normalizar_fecha(desde, "desde"), normalizar_fecha(hasta, "hasta")
    cierres = db.filas(conn, _SQL_CIERRES_CUADRE, (desde, hasta))
    if not cierres:
        return {}
    cuenta = caja.cuenta_caja(conn)
    caja_id = cuenta["id"] if cuenta else None
    movs: dict[str, list[dict]] = {}
    for m in db.filas(conn, _SQL_MOVS_CUADRE, (cierres[0]["fecha"], cierres[-1]["fecha"])):
        movs.setdefault(m["fecha"], []).append(m)
    salida = {}
    for ci in cierres:
        f = ci["fecha"]
        base = int(ci["base_inicial"]) if ci["base_inicial"] is not None else caja.sugerir_base(conn, f)
        cambios = caja._cambios_tras_cierre(ci, caja._cuadre(movs.get(f, []), caja_id, base))
        if cambios:
            salida[f] = cambios
    return salida


def frase_cambio(cambios: dict) -> str:
    """Lo que cambió, con las palabras de la banda de la caja del día: «al cerrar debía haber $ 54.000; con los
    cambios, $ 74.000». Si solo cambió la entrega del cierre (se anuló aparte), «la entrega del cierre era de
    $ 4.000; ahora es de $ 0»."""
    if cambios["esperado_al_cerrar"] != cambios["esperado_ahora"]:
        return (f"al cerrar debía haber {pesos(cambios['esperado_al_cerrar'])}; con los cambios, "
                f"{pesos(cambios['esperado_ahora'])}")
    return (f"la entrega del cierre era de {pesos(cambios['entrega_al_cerrar'])}; ahora es de "
            f"{pesos(cambios['entrega_ahora'])}")


def frase_base(base: dict) -> str:
    """QA1-cifras-02, con las palabras de la banda de la caja del día: «la base se cerró con $ 50.000 y ahora es
    $ 70.000; con ella, cuadra» (o «faltan $ X», «sobran $ X»)."""
    dif = base["diferencia_ahora"]
    queda = "cuadra" if not dif else f"{'faltan' if dif < 0 else 'sobran'} {pesos(abs(dif))}"
    return (f"la base se cerró con {pesos(base['base_al_cerrar'])} y ahora es {pesos(base['base_ahora'])}; "
            f"con ella, {queda}")


# ---------------------------------------------------------------------------------------------------------------------
# Diferencias de cuadre
# ---------------------------------------------------------------------------------------------------------------------
def diferencias(conn: sqlite3.Connection, desde, hasta) -> dict:
    """Los cuadres cerrados entre desde y hasta. filas: los que tuvieron diferencia, con el acumulado; por_cajero:
    quién cerró cuántos y cuánto faltó o sobró (los cuadres del Excel van aparte, al final). Un día cuya base cambió
    después del cierre (caja.bases_tras_cierre) va con la diferencia y lo esperado de ahora."""
    desde, hasta = normalizar_fecha(desde, "desde"), normalizar_fecha(hasta, "hasta")
    if desde > hasta:
        raise ErrorValidacion("La fecha inicial es posterior a la final.")
    cuadres = db.filas(conn, _SQL_CIERRES + " AND ci.cerrado = 1 AND ci.efectivo_contado IS NOT NULL ORDER BY ci.fecha",
                       (desde, hasta))
    # QA1-cifras-02: el día cuya base cambió después del cierre va con la diferencia de ahora (la de la caja del día)
    bases = caja.bases_tras_cierre(conn, desde, hasta) if cuadres else {}
    for c in cuadres:
        b = bases.get(c["fecha"])
        if b:
            c["diferencia"] = b["diferencia_ahora"]
            if c["esperado"] is not None:
                c["esperado"] += b["base_ahora"] - b["base_al_cerrar"]
    filas, acumulado = [], 0
    totales = {"cuadres": len(cuadres), "con_diferencia": 0, "faltantes": 0, "sobrantes": 0, "neto": 0}
    personas: dict[tuple, dict] = {}
    for c in cuadres:
        importado = c["importacion_id"] is not None
        nombre = IMPORTADO if importado else (c["cerrado_por_nombre"] or SIN_NOMBRE)
        llave = (importado, None if importado else c["cerrado_por"])
        p = personas.setdefault(llave, {"usuario_id": None if importado else c["cerrado_por"], "nombre": nombre,
                                        "importado": importado, "cuadres": 0, "con_diferencia": 0, "faltantes": 0,
                                        "sobrantes": 0, "neto": 0})
        p["cuadres"] += 1
        dif = int(c["diferencia"] or 0)
        if not dif:
            continue
        acumulado += dif
        lado = "faltantes" if dif < 0 else "sobrantes"
        for t in (totales, p):
            t["con_diferencia"] += 1
            t[lado] += abs(dif)
            t["neto"] += dif
        filas.append({"fecha": c["fecha"], "esperado": c["esperado"], "contado": c["contado"], "diferencia": dif,
                      "acumulado": acumulado, "cerrado_por": None if importado else nombre, "importado": importado,
                      "cerrado_en": c["cerrado_en"], "observaciones": c["observaciones"] or None})
    por_cajero = sorted(personas.values(), key=lambda p: (p["importado"], -p["cuadres"], p["nombre"].casefold()))
    return {"desde": desde, "hasta": hasta, "filas": filas, "totales": totales, "por_cajero": por_cajero}
