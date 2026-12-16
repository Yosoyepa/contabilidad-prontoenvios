"""Inicio: el tablero (GET /api/tablero y los datos con que llega la pagina).

Copia ampliada del calculo que vivia en app/web/inicio.py (el de informes.py queda como estaba). Consume por su nombre
caja.resumen_dia(conn, fecha) y cuentas.saldos(conn), siempre con .get() y valores por defecto: si esas areas agregan
claves, aqui se usan; si faltan, se calculan igual que ellas.

calcular(conn, usuario, hoy=None, permisos=None, momento=None) -> dict con SIEMPRE las mismas claves, vea o no la
persona cada parte (F15; la pantalla no se rompe):

    hoy, ahora          'AAAA-MM-DD' y 'AAAA-MM-DD HH:MM:SS' de este computador
    dia                 siempre. El dia de hoy y su caja:
        estado          'sin_abrir' (sin base ni registros) | 'abierta' | 'cerrada'
        cerrado, totales, efectivo_esperado, n_movimientos     (las de siempre; totales = caja.totales)
        base, base_guardada, base_sugerida_de {fecha, valor, queda, dias_sin_cerrar} o None: la base que propone la
                        caja (valor = caja base_sugerida: lo que quedo el dia `fecha` + los dias sin cerrar que siguieron)
        vendido = contado + credito; pagos_creditos, gastos, entregas (las entregas no son gastos)
        n_ventas, n_creditos, n_pagos, n_gastos, n_entregas, n_guias, n_sin_guia, cuentas_contado [nombres]
        ultimo_registro 'AAAA-MM-DD HH:MM:SS' del ultimo registro de hoy o None
        cierre          con la caja cerrada: {contado, esperado, diferencia, entrega, queda_en_caja, cerrado_por
                        (nombre), cerrado_en}; si no, None
        mes_cerrado     el de caja.resumen_dia (None si el mes esta abierto)
        hora_cierre_habitual 'HH:MM' (mediana de los ultimos 20 cierres hechos en el programa) o None
        sugerir_cierre  True si la caja esta abierta y ya es casi la hora habitual de cerrar (media hora antes)
    pendientes          {total, items} igual que GET /api/pendientes; si falla, {total: 0, items: [], error: True}
    mes, serie          solo con «informes» (si no: None y []). mes = el mes hasta hoy frente a los mismos dias del
                        mes anterior: anio, mes, nombre_mes, nombre_mes_anterior, desde, hasta, anterior_desde,
                        anterior_hasta, totales, mes_anterior, comparativo [{clave, operador, concepto, actual,
                        anterior, variacion, tipo}], credito_sin_pagar, categorias_egreso [{categoria_id, categoria,
                        valor, n}] (las 6 primeras), categorias_resto {n, valor}.
                        serie = 30 dias hasta hoy: {fecha, ventas, recaudos, creditos, gastos, retiros, ingresos,
                        neto, flujo, vendido, n}
    cartera             con «informes» y «cartera» (si no: None): {total, n_creditos, n_clientes, clientes (los 5
                        que mas deben, SIN el grupo sin cliente), sin_cliente {n_creditos, valor, desde} o None}
    saldos              con «informes» y «bancos» (si no: []): cuentas.saldos() con sin_partida, es_caja, inactiva,
                        segun_ultimo_cuadre {fecha, valor, saldo_programa, diferencia, coincide} (la caja) y
                        ultima_verificacion
    dias_sin_cerrar     los 10 mas recientes, regla de Pendientes (se conserva para quien la use)
    ultimo_movimiento   fecha del movimiento mas reciente (sin anulados); total_movimientos (sin anulados)
    permisos, reducido  lo que ve la persona; reducido = le falta alguna de informes, cartera o bancos
    puesta_en_marcha    solo la administradora (puesta_en_marcha.calcular); None para el cajero o si falla
    errores             las partes que fallaron, en este orden: pendientes, dias_sin_cerrar, puesta_en_marcha, mes,
                        serie, cartera, saldos (quedan en el registro; la parte va con su valor vacio y la pantalla
                        dice que no se pudo calcular). [] si todo salio bien. El dia no va protegido.
"""
from __future__ import annotations

import logging
import sqlite3
from datetime import date, datetime, timedelta

from .. import claves_config, db
from ..util import MESES, normalizar_fecha
from . import abonos
from . import caja as caja_srv
from . import cartera as cartera_srv
from . import cuentas as cuentas_srv
from . import pendientes as pendientes_srv
from . import pendientes_base
from . import puesta_en_marcha

log = logging.getLogger("contabilidad.inicio")

DIAS_SERIE = 30
CLIENTES_TOP = 5
CATEGORIAS_TOP = 6
CIERRES_PARA_LA_HORA = 20
MINUTOS_ANTES_DE_CERRAR = 30


# ---------------------------------------------------------------------------------------------------------------------
# Sumas (las mismas reglas de informes.py: un credito no es ingreso hasta que se paga y una entrega no es gasto)
# ---------------------------------------------------------------------------------------------------------------------
def _vacio() -> dict:
    return {"ventas": 0, "recaudos": 0, "creditos": 0, "gastos": 0, "retiros": 0}


def _acumular(dst: dict, tipo: str, es_credito, clave: str | None, valor: int, del_cierre=False) -> None:
    if tipo == "ingreso":
        if es_credito:
            dst["creditos"] += valor
        elif clave == "recaudo":
            dst["recaudos"] += valor
        else:
            dst["ventas"] += valor
    elif tipo == "egreso":
        # Entrega a la propietaria: por su categoria o porque se registro al cerrar la caja (informes.es_entrega)
        if clave == "propietaria" or del_cierre:
            dst["retiros"] += valor
        else:
            dst["gastos"] += valor


def _cerrar(d: dict) -> dict:
    d["ingresos"] = d["ventas"] + d["recaudos"]
    d["neto"] = d["ingresos"] - d["gastos"]            # utilidad
    d["flujo"] = d["neto"] - d["retiros"]              # lo que queda despues de las entregas
    return d


_SQL_SUMAS = """
    SELECT m.fecha, m.tipo, m.es_credito, c.clave, COALESCE(m.origen, '') = 'cierre' AS del_cierre,
           SUM(m.valor) AS valor, COUNT(*) AS n
    FROM movimientos m LEFT JOIN categorias c ON c.id = m.categoria_id
    WHERE m.anulado = 0 AND m.fecha BETWEEN ? AND ?
    GROUP BY m.fecha, m.tipo, m.es_credito, c.clave, del_cierre"""


def _sumas(conn: sqlite3.Connection, desde: str, hasta: str) -> dict:
    tot = _vacio()
    for r in conn.execute(_SQL_SUMAS, (desde, hasta)):
        _acumular(tot, r["tipo"], r["es_credito"], r["clave"], r["valor"] or 0, r["del_cierre"])
    return _cerrar(tot)


def variacion(actual: int, anterior: int) -> float | None:
    """Variacion en por ciento con un decimal; None si antes fue 0 (no hay con que comparar)."""
    if not anterior:
        return None
    return round((actual - anterior) * 100 / abs(anterior), 1)


# ---------------------------------------------------------------------------------------------------------------------
# El dia
# ---------------------------------------------------------------------------------------------------------------------
def _minutos(hora: str) -> int | None:
    try:
        h, m = int(hora[:2]), int(hora[3:5])
    except (TypeError, ValueError):
        return None
    return h * 60 + m if 0 <= h < 24 and 0 <= m < 60 else None


def hora_cierre_habitual(conn: sqlite3.Connection, hoy: str) -> str | None:
    """'HH:MM': la mediana de la hora de los ultimos cierres hechos en el programa (no importados). None con menos de
    tres cierres."""
    filas = conn.execute(
        """SELECT substr(cerrado_en, 12, 5) FROM cierres
           WHERE cerrado = 1 AND importacion_id IS NULL AND cerrado_en IS NOT NULL AND fecha < ?
           ORDER BY fecha DESC LIMIT ?""", (hoy, CIERRES_PARA_LA_HORA)).fetchall()
    minutos = sorted(m for m in (_minutos(f[0]) for f in filas) if m is not None)
    if len(minutos) < 3:
        return None
    m = minutos[len(minutos) // 2]
    return f"{m // 60:02d}:{m % 60:02d}"


def _base_sugerida_de(r: dict) -> dict | None:
    """La base que propone la caja (caja.resumen_dia): lo que quedo en el ultimo cierre MAS lo que entro y salio de la
    caja en los dias sin cerrar que siguieron (REN-01). None si no hay un cierre anterior que diga lo que quedo."""
    ult = r.get("ultimo_cierre") or None
    if not ult or not ult.get("fecha"):
        return None
    queda = int(ult.get("queda") or 0)
    return {"fecha": ult["fecha"], "valor": int(r.get("base_sugerida", queda) or 0), "queda": queda,
            "dias_sin_cerrar": len(r.get("dias_en_base") or [])}


def _nombre_usuario(conn: sqlite3.Connection, uid) -> str | None:
    if not uid:
        return None
    return db.escalar(conn, "SELECT nombre FROM usuarios WHERE id = ?", (uid,))


def _dia(conn: sqlite3.Connection, hoy: str, momento: datetime) -> dict:
    r = caja_srv.resumen_dia(conn, hoy) or {}
    tot = r.get("totales") or {}
    movs = [m for m in (r.get("movimientos") or []) if not m.get("anulado")]
    cierre = r.get("cierre") or None
    cerrado = bool(r.get("cerrado"))
    if cerrado:
        estado = "cerrada"
    elif cierre is not None or movs:
        estado = "abierta"
    else:
        estado = "sin_abrir"

    n = {"ventas": 0, "creditos": 0, "pagos": 0, "gastos": 0, "entregas": 0, "sin_guia": 0}
    por_cuenta: dict[str, int] = {}
    for m in movs:
        clave = m.get("categoria_clave")
        if m.get("tipo") == "ingreso":
            if m.get("es_credito"):
                n["creditos"] += 1
            elif clave == "recaudo":
                n["pagos"] += 1
                continue
            else:
                n["ventas"] += 1
                nombre = m.get("cuenta") or "Sin cuenta"
                por_cuenta[nombre] = por_cuenta.get(nombre, 0) + (m.get("valor") or 0)
            if not m.get("guia"):
                n["sin_guia"] += 1
        elif m.get("tipo") == "egreso":
            n["entregas" if caja_srv.es_entrega(m) else "gastos"] += 1
    creados = [str(m.get("creado_en")) for m in movs if m.get("creado_en")]

    contado = tot.get("ventas", 0) or 0
    credito = tot.get("creditos", 0) or 0
    habitual = hora_cierre_habitual(conn, hoy)
    minuto_habitual = _minutos(habitual) if habitual else None
    ahora_min = momento.hour * 60 + momento.minute
    datos_cierre = None
    if cerrado and cierre:
        datos_cierre = {
            "contado": cierre.get("efectivo_contado"),
            "esperado": cierre.get("efectivo_esperado"),
            "diferencia": cierre.get("diferencia") or 0,
            "entrega": cierre.get("entrega_cierre") or 0,
            "queda_en_caja": cierre.get("queda_en_caja"),
            "cerrado_por": _nombre_usuario(conn, cierre.get("cerrado_por")),
            "cerrado_en": cierre.get("cerrado_en"),
        }
    return {
        "fecha": hoy,
        "estado": estado,
        "cerrado": cerrado,
        "totales": tot,
        "efectivo_esperado": r.get("efectivo_esperado", 0) or 0,
        "n_movimientos": len(movs),
        "base": r.get("base_inicial", 0) or 0,
        "base_guardada": cierre is not None,
        "base_sugerida_de": None if cierre is not None else _base_sugerida_de(r),
        "vendido": contado + credito,
        "contado": contado,
        "credito": credito,
        "pagos_creditos": tot.get("recaudos", 0) or 0,
        "gastos": tot.get("gastos", 0) or 0,
        "entregas": tot.get("entregas", 0) or 0,
        "n_ventas": n["ventas"],
        "n_creditos": n["creditos"],
        "n_pagos": n["pagos"],
        "n_gastos": n["gastos"],
        "n_entregas": n["entregas"],
        "n_guias": tot.get("n_guias", 0) or 0,
        "n_sin_guia": n["sin_guia"],
        "cuentas_contado": [k for k, _ in sorted(por_cuenta.items(), key=lambda x: -x[1])],
        "ultimo_registro": max(creados) if creados else None,
        "cierre": datos_cierre,
        "mes_cerrado": r.get("mes_cerrado"),
        "hora_cierre_habitual": habitual,
        "sugerir_cierre": bool(estado == "abierta" and minuto_habitual is not None
                               and ahora_min >= minuto_habitual - MINUTOS_ANTES_DE_CERRAR),
    }


# ---------------------------------------------------------------------------------------------------------------------
# El mes y la serie
# ---------------------------------------------------------------------------------------------------------------------
COMPARATIVO = (
    # clave, operador, concepto, tipo
    ("ventas", "", "Ventas de contado", ""),
    ("recaudos", "+", "Pagos de créditos", ""),
    ("ingresos", "=", "Total recibido", "subtotal"),        # el mismo nombre del informe del mes
    ("gastos", "−", "Gastos del negocio", ""),
    ("neto", "=", "Utilidad", "subtotal"),
    ("retiros", "−", "Entregas a la propietaria", ""),
    ("flujo", "=", "Queda en el negocio", "total"),
    ("creditos", "", "Vendido a crédito", "aparte"),
)


def _mes(conn: sqlite3.Connection, h: date) -> dict:
    desde = h.replace(day=1)
    fin_anterior = desde - timedelta(days=1)
    ant_desde = fin_anterior.replace(day=1)
    ant_hasta = fin_anterior.replace(day=min(h.day, fin_anterior.day))
    actual = _sumas(conn, desde.isoformat(), h.isoformat())
    anterior = _sumas(conn, ant_desde.isoformat(), ant_hasta.isoformat())
    sin_pagar = db.escalar(conn, f"""SELECT COALESCE(SUM({abonos.SALDO}), 0) FROM movimientos m
                                     WHERE {cartera_srv.PENDIENTE} AND m.fecha BETWEEN ? AND ?""",
                           (desde.isoformat(), h.isoformat()), 0)
    comparativo = []
    for clave, operador, concepto, tipo in COMPARATIVO:
        comparativo.append({"clave": clave, "operador": operador, "concepto": concepto, "tipo": tipo,
                            "actual": actual[clave], "anterior": anterior[clave],
                            "variacion": variacion(actual[clave], anterior[clave])})
    categorias = db.filas(conn, """
        SELECT m.categoria_id, COALESCE(c.nombre, 'Sin categoría') AS categoria, SUM(m.valor) AS valor, COUNT(*) AS n
        FROM movimientos m LEFT JOIN categorias c ON c.id = m.categoria_id
        WHERE m.anulado = 0 AND m.tipo = 'egreso' AND COALESCE(c.clave, '') != 'propietaria'
              AND COALESCE(m.origen, '') != 'cierre' AND m.fecha BETWEEN ? AND ?
        GROUP BY m.categoria_id ORDER BY valor DESC, categoria""", (desde.isoformat(), h.isoformat()))
    resto = categorias[CATEGORIAS_TOP:]
    return {
        "anio": h.year, "mes": h.month, "nombre_mes": MESES[h.month - 1],
        "nombre_mes_anterior": MESES[ant_desde.month - 1],
        "desde": desde.isoformat(), "hasta": h.isoformat(),
        "anterior_desde": ant_desde.isoformat(), "anterior_hasta": ant_hasta.isoformat(),
        "totales": actual, "mes_anterior": anterior, "comparativo": comparativo,
        "credito_sin_pagar": sin_pagar,
        "categorias_egreso": categorias[:CATEGORIAS_TOP],
        "categorias_resto": {"n": len(resto), "valor": sum(c["valor"] for c in resto)},
    }


def _serie(conn: sqlite3.Connection, h: date) -> list[dict]:
    desde = h - timedelta(days=DIAS_SERIE - 1)
    dias = {}
    d = desde
    while d <= h:
        dias[d.isoformat()] = {"fecha": d.isoformat(), **_vacio(), "n": 0}
        d += timedelta(days=1)
    for r in conn.execute(_SQL_SUMAS, (desde.isoformat(), h.isoformat())):
        dia = dias.get(r["fecha"])
        if dia is not None:
            _acumular(dia, r["tipo"], r["es_credito"], r["clave"], r["valor"] or 0, r["del_cierre"])
            dia["n"] += r["n"]
    salida = []
    for dia in dias.values():
        _cerrar(dia)
        dia["vendido"] = dia["ventas"] + dia["creditos"]
        salida.append(dia)
    return salida


# ---------------------------------------------------------------------------------------------------------------------
# Cartera y saldos
# ---------------------------------------------------------------------------------------------------------------------
def _cartera(conn: sqlite3.Connection) -> dict:
    grupos = db.filas(conn, f"""
        SELECT m.tercero_id, t.nombre, COUNT(*) AS pendientes, SUM({abonos.SALDO}) AS valor,
               MIN(m.fecha) AS desde, MAX(m.fecha) AS hasta
        FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id
        WHERE {cartera_srv.PENDIENTE}
        GROUP BY m.tercero_id ORDER BY valor DESC, t.nombre""")
    reales = [g for g in grupos if g["tercero_id"] is not None]
    sin = next((g for g in grupos if g["tercero_id"] is None), None)
    return {
        "total": sum(g["valor"] or 0 for g in grupos),
        "n_creditos": sum(g["pendientes"] for g in grupos),
        "n_clientes": len(reales),
        "clientes": reales[:CLIENTES_TOP],
        "sin_cliente": ({"n_creditos": sin["pendientes"], "valor": sin["valor"] or 0, "desde": sin["desde"]}
                        if sin else None),
    }


def _ultimo_cuadre(conn: sqlite3.Connection, cuenta: dict, hoy: str) -> dict | None:
    """SER-05 si cuentas.saldos() aun no lo trae: el ultimo cierre con lo que quedo, frente al saldo del programa al
    terminar ese dia (None si ese dia es anterior al saldo inicial)."""
    f = db.fila(conn, """SELECT fecha, queda_en_caja FROM cierres
                         WHERE cerrado = 1 AND queda_en_caja IS NOT NULL AND fecha <= ?
                         ORDER BY fecha DESC LIMIT 1""", (hoy,))
    if not f:
        return None
    partida = cuenta.get("fecha_saldo_inicial")
    programa = None
    if not partida or f["fecha"] >= partida:
        try:
            programa = cuentas_srv.saldo(conn, cuenta["id"], hasta=f["fecha"])
        except Exception:                          # forma vieja o nueva de la funcion: el dato es de apoyo
            log.exception("Inicio: no se pudo calcular el saldo de la caja al %s", f["fecha"])
    diferencia = None if programa is None else f["queda_en_caja"] - programa
    return {"fecha": f["fecha"], "valor": f["queda_en_caja"], "saldo_programa": programa, "diferencia": diferencia,
            "coincide": None if diferencia is None else diferencia == 0}


def _saldos(conn: sqlite3.Connection, hoy: str) -> list[dict]:
    caja = caja_srv.cuenta_caja(conn)
    caja_id = caja.get("id") if caja else None
    lista = []
    for c in cuentas_srv.saldos(conn) or []:
        c = dict(c)
        c.setdefault("sin_partida", not c.get("fecha_saldo_inicial"))
        c.setdefault("es_caja", caja_id is not None and c.get("id") == caja_id)
        c.setdefault("inactiva", not c.get("activa", 1))
        c.setdefault("ultima_verificacion", None)
        if "segun_ultimo_cuadre" not in c:
            c["segun_ultimo_cuadre"] = _ultimo_cuadre(conn, c, hoy) if c["es_caja"] else None
        lista.append(c)
    return lista


# ---------------------------------------------------------------------------------------------------------------------
# Todo junto
# ---------------------------------------------------------------------------------------------------------------------
def _permisos(conn: sqlite3.Connection, usuario: dict | None, permisos: dict | None) -> dict[str, bool]:
    if permisos is not None:
        return {k: bool(permisos.get(k, False)) for k in claves_config.PERMISOS_CAJERO}
    if usuario and usuario.get("rol") == "admin":
        return {k: True for k in claves_config.PERMISOS_CAJERO}
    if not usuario:
        return {k: False for k in claves_config.PERMISOS_CAJERO}
    return claves_config.leer_permisos(conn)


def _pendientes(conn, usuario, hoy, permisos, errores: list[str]) -> dict:
    try:
        r = pendientes_srv.calcular(conn, usuario, hoy, permisos)
        return {"total": r.get("total", 0), "items": r.get("items", [])}
    except Exception:
        log.exception("Inicio: no se pudieron calcular los pendientes")
        errores.append("pendientes")
        return {"total": 0, "items": [], "error": True}


def _parte(errores: list[str], nombre: str, funcion, *args, defecto=None):
    """Una parte que falla no tumba el tablero: queda en el registro, su nombre en `errores` (la pantalla dice que no
    se pudo calcular en vez de mostrarla vacia) y la pantalla muestra lo demas. El dia no va protegido: sin el no hay
    Inicio que mostrar (la pantalla ofrece «Reintentar»)."""
    try:
        return funcion(*args)
    except Exception:
        log.exception("Inicio: falló la parte «%s» del tablero", nombre)
        errores.append(nombre)
        return defecto


def calcular(conn: sqlite3.Connection, usuario: dict | None, hoy: str | date | None = None,
             permisos: dict | None = None, momento: datetime | None = None) -> dict:
    """Todo lo que muestra Inicio para esa persona (ver el comentario del modulo)."""
    momento = momento or datetime.now()
    hoy_iso = normalizar_fecha(hoy) if hoy else momento.date().isoformat()
    h = date.fromisoformat(hoy_iso)
    perm = _permisos(conn, usuario, permisos)
    es_admin = bool(usuario and usuario.get("rol") == "admin")
    errores: list[str] = []
    salida = {
        "hoy": hoy_iso,
        "ahora": momento.strftime("%Y-%m-%d %H:%M:%S"),
        "dia": _dia(conn, hoy_iso, momento),
        "pendientes": _pendientes(conn, usuario, hoy_iso, None if es_admin else perm, errores),
        "mes": None,
        "serie": [],
        "cartera": None,
        "saldos": [],
        "dias_sin_cerrar": _parte(errores, "dias_sin_cerrar", pendientes_base.fechas_sin_cerrar, conn, usuario,
                                  hoy_iso, defecto=[]),
        "ultimo_movimiento": db.escalar(conn, "SELECT MAX(fecha) FROM movimientos WHERE anulado = 0"),
        "total_movimientos": db.escalar(conn, "SELECT COUNT(*) FROM movimientos WHERE anulado = 0", (), 0),
        "permisos": perm,
        "puesta_en_marcha": (_parte(errores, "puesta_en_marcha", puesta_en_marcha.calcular, conn)
                             if es_admin else None),
    }
    if perm["informes"]:
        salida["mes"] = _parte(errores, "mes", _mes, conn, h)
        salida["serie"] = _parte(errores, "serie", _serie, conn, h, defecto=[])
        if perm["cartera"]:
            salida["cartera"] = _parte(errores, "cartera", _cartera, conn)
        if perm["bancos"]:
            salida["saldos"] = _parte(errores, "saldos", _saldos, conn, hoy_iso, defecto=[])
    salida["reducido"] = not (perm["informes"] and perm["cartera"] and perm["bancos"])
    salida["errores"] = errores
    return salida
