"""Comparación de la caja de un día con el reporte de Certipostal (F05).

Qué se guarda (tablas de la migración m0002): `conciliaciones`, una fila por día (archivos cargados, guías y valor del
reporte, quién lo cargó, observación y quién la dejó), y `conciliacion_guias`, las guías que traía el reporte de ese
día con su valor. Lo que falta o sobra NO se guarda: `comparar()` lo calcula en vivo contra los movimientos del día,
así que una guía que se agrega o se corrige en la caja cambia la comparación en el acto.

Reglas
- Un segundo reporte del mismo día se SUMA al primero: en los 271 reportes de la oficina hay 101 pares del mismo día
  que se complementan (16 iguales, 8 con guías en común). `reemplazar=True` empieza de nuevo.
- Las guías con «Fecha creación» de otro día no entran en la comparación del día elegido (`separar`); las que no
  traen fecha (reporte corto) se toman como del día. `guardar_otros_dias` las guarda en la comparación de su día.
- Venta del día = ingreso no anulado con guía que no es pago de crédito, a crédito o no (como caja.totales).
- Valor 0 en el reporte = sin valor: no se compara el valor de esa guía.
- Valor: el «Total» del reporte es lo que Certipostal cobra por la guía, no siempre lo que se cobró en la oficina. En
  los reportes reales, 2.083 de 3.182 guías que también estaban en la caja se cobraron POR ENCIMA del reporte
  (3.000 la notificación que la oficina cobra 10.000) y solo 9 por debajo. Por debajo es diferencia («valor_distinto»:
  se cobró menos de lo que dice el reporte); por encima va aparte («por_encima») y no cuenta.
- Diferencias: «faltan» (en el reporte y en ninguna caja), «solo_en_caja» (en la caja y no en el reporte; también la
  segunda vez que se registró la misma guía en el día) y «valor_distinto». Una guía del reporte registrada en la caja
  de otro día, o una de la caja que está en el reporte de otro día, va en «otro_dia» y no cuenta: el dinero está en
  la caja, en otra fecha.
- Posible error de digitación: una guía que falta y una que sobra con el mismo valor y números parecidos (hasta dos
  cambios de cifra) se muestran juntas («parecida») y cuentan como una sola diferencia.

Escritura: todo lo que escribe revisa el mes cerrado (periodos.MesCerrado, 423) y se llama dentro de
db.transaccion(conn). El día cerrado del cajero lo revisa la ruta (deps.verificar_dia_abierto) solo para agregar y
corregir guías: comparar y anotar no cambian la caja.

Bitácora: comparar_reporte, observacion_reporte, quitar_comparacion, agregar_del_reporte (entidad «conciliacion»).
Las correcciones de valor o de número quedan como «editar» del movimiento (services/movimientos.actualizar).
"""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import date
from pathlib import Path

from .. import db
from ..util import (ErrorValidacion, ahora, fecha_corta, formato_pesos, limpiar_texto, normalizar_fecha,
                    normalizar_guia)
from . import movimientos as mv
from . import periodos
from . import terceros as terceros_srv
from .caja import SQL_MOVS
from .categorizar import Categorizador

ESTADOS = ("coincide", "diferencias", "sin_comparar")
LARGO_OBSERVACION = 500
MAX_ARCHIVOS = 8                 # nombres de archivo que se recuerdan por día
MAX_COMPARACIONES = 40000        # pares guía que falta × guía que sobra que se revisan buscando parecidas
_LOTE = 500                      # guías por consulta IN (...)

# Ventas del día en SQL_MOVS (alias m = movimientos, c = categorias)
_VENTA_MOVS = ("m.tipo = 'ingreso' AND m.anulado = 0 AND COALESCE(m.guia, '') <> '' "
               "AND COALESCE(c.clave, '') <> 'recaudo'")
# Lo mismo sin SQL_MOVS (alias m y k)
_VENTA = ("m.tipo = 'ingreso' AND m.anulado = 0 AND COALESCE(m.guia, '') <> '' "
          "AND COALESCE(k.clave, '') <> 'recaudo'")

NO_ES_REPORTE = "Este archivo no parece un reporte de guías de Certipostal (Guía, Destino, Total…)."


# ---------------------------------------------------------------------------------------------------------------------
# Leer el archivo
# ---------------------------------------------------------------------------------------------------------------------
def leer_archivo(ruta: Path | str):
    """El reporte ya analizado (LibroImport: .guias con guia, fecha, valor, destino… y .advertencias). CSV o Excel."""
    import xml.etree.ElementTree as ET
    import zipfile

    from ..importers import plataforma
    from ..importers.common import LibroXlsx

    p = Path(ruta)
    ext = p.suffix.lower()
    if ext == ".csv":
        return plataforma.parsear_csv(p)
    if ext in (".xlsx", ".xlsm"):
        try:
            with LibroXlsx(p) as libro:
                if not plataforma.es_libro_reporte(libro):
                    raise ErrorValidacion(NO_ES_REPORTE)
                return plataforma.parsear_libro(libro)
        except (zipfile.BadZipFile, ET.ParseError, KeyError, IndexError, OSError) as e:
            raise ErrorValidacion("El libro de Excel está dañado o no se pudo leer. Descargue el reporte otra vez.") from e
    raise ErrorValidacion("El reporte debe ser el archivo .csv que descarga de Certipostal o su copia en Excel (.xlsx).")


def separar(guias: list[dict], fecha: str) -> tuple[list[dict], dict[str, list[dict]], int]:
    """(guías del día, {otra fecha: guías}, cuántas no traían fecha). Las que no traen fecha se toman como del día."""
    del_dia: list[dict] = []
    otros: dict[str, list[dict]] = {}
    sin_fecha = 0
    for g in guias:
        f = g.get("fecha")
        if not f:
            sin_fecha += 1
            del_dia.append(g)
        elif f == fecha:
            del_dia.append(g)
        else:
            otros.setdefault(f, []).append(g)
    return del_dia, dict(sorted(otros.items())), sin_fecha


# ---------------------------------------------------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------------------------------------------------
def distancia(a: str, b: str, tope: int = 2) -> int:
    """Cambios de un carácter (cambiar, agregar o quitar) para pasar de `a` a `b`; tope + 1 si son más de `tope`.
    Dos cifras al revés cuentan 2."""
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if abs(la - lb) > tope:
        return tope + 1
    previa = list(range(lb + 1))
    for i in range(1, la + 1):
        actual = [i] + [0] * lb
        for j in range(1, lb + 1):
            actual[j] = min(previa[j] + 1, actual[j - 1] + 1, previa[j - 1] + (a[i - 1] != b[j - 1]))
        if min(actual) > tope:
            return tope + 1
        previa = actual
    return min(previa[lb], tope + 1)


def _partes(lista: list, n: int = _LOTE):
    for i in range(0, len(lista), n):
        yield lista[i:i + n]


def _archivos(texto: str | None) -> list[str]:
    return [a for a in (texto or "").split("\n") if a.strip()]


def _limpiar(guias: list[dict]) -> dict[str, int]:
    """{guía normalizada: valor} (valor None o negativo = 0; si la guía se repite, gana el valor que no es 0)."""
    salida: dict[str, int] = {}
    for g in guias:
        guia = normalizar_guia(g.get("guia"))
        if not guia:
            continue
        try:
            valor = max(int(g.get("valor") or 0), 0)
        except (TypeError, ValueError):
            valor = 0
        if valor or guia not in salida:
            salida[guia] = valor
    return salida


def _venta_registrada(conn: sqlite3.Connection, guia: str) -> dict | None:
    """Venta vigente con esa guía en cualquier día (la regla del 409 al registrar): {id, fecha, valor}."""
    return db.fila(conn, f"""SELECT m.id, m.fecha, m.valor FROM movimientos m
                             LEFT JOIN categorias k ON k.id = m.categoria_id
                             WHERE m.guia = ? AND {_VENTA} ORDER BY m.fecha, m.id LIMIT 1""", (guia,))


def _dia(fecha: str) -> int:
    return date.fromisoformat(fecha).toordinal()


def _mas_cercana(fechas, fecha: str) -> str:
    """De varias fechas, la más cercana a `fecha` (si empatan, la primera)."""
    dia = _dia(fecha)
    return min(fechas, key=lambda f: (abs(_dia(f) - dia), f))


# ---------------------------------------------------------------------------------------------------------------------
# Guardar el reporte de un día
# ---------------------------------------------------------------------------------------------------------------------
def guardar_reporte(conn: sqlite3.Connection, fecha, guias: list[dict], *, archivo: str | None = None,
                    importacion_id: int | None = None, usuario_id: int | None = None,
                    reemplazar: bool = False) -> dict:
    """Guarda las guías del reporte de ese día (se suman a las que ya había, salvo reemplazar=True).

    Devuelve {fecha, guias, valor, nuevas, ya_estaban, archivos}. ErrorValidacion si no trae ninguna guía.
    Llámela dentro de db.transaccion(conn)."""
    fecha = normalizar_fecha(fecha)
    periodos.verificar_mes_abierto(conn, fecha)
    limpias = _limpiar(guias)
    if not limpias:
        raise ErrorValidacion("El reporte no trae guías de este día.")
    previa = db.fila(conn, "SELECT archivo FROM conciliaciones WHERE fecha = ?", (fecha,))
    if reemplazar and previa:
        conn.execute("DELETE FROM conciliacion_guias WHERE fecha = ?", (fecha,))
    archivos = [] if (reemplazar or not previa) else _archivos(previa["archivo"])
    nombre = limpiar_texto(Path(str(archivo or "")).name) if archivo else None
    if nombre:
        if nombre in archivos:
            archivos.remove(nombre)
        archivos.append(nombre)
    archivos = archivos[-MAX_ARCHIVOS:]
    existentes = {r[0] for r in conn.execute("SELECT guia FROM conciliacion_guias WHERE fecha = ?", (fecha,))}
    conn.execute(
        """INSERT INTO conciliaciones(fecha, archivo, importacion_id, cargada_por, cargada_en) VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(fecha) DO UPDATE SET archivo = excluded.archivo,
               importacion_id = COALESCE(excluded.importacion_id, conciliaciones.importacion_id),
               cargada_por = excluded.cargada_por, cargada_en = excluded.cargada_en""",
        (fecha, "\n".join(archivos) or None, importacion_id, usuario_id, ahora()))
    conn.executemany(
        """INSERT INTO conciliacion_guias(fecha, guia, valor) VALUES (?, ?, ?)
           ON CONFLICT(fecha, guia) DO UPDATE SET
               valor = CASE WHEN excluded.valor > 0 THEN excluded.valor ELSE conciliacion_guias.valor END""",
        [(fecha, g, v) for g, v in limpias.items()])
    n, total = conn.execute("SELECT COUNT(*), COALESCE(SUM(valor), 0) FROM conciliacion_guias WHERE fecha = ?",
                            (fecha,)).fetchone()
    conn.execute("UPDATE conciliaciones SET guias_reporte = ?, valor_reporte = ? WHERE fecha = ?", (n, total, fecha))
    nuevas = len(set(limpias) - existentes)
    db.bitacora(conn, usuario_id, "comparar_reporte", "conciliacion", None,
                f"{fecha} {nombre or 'reporte'}: {len(limpias)} guías del día ({nuevas} nuevas); "
                f"el día queda con {n} guías por {formato_pesos(total)}")
    return {"fecha": fecha, "guias": n, "valor": total, "nuevas": nuevas, "ya_estaban": len(limpias) - nuevas,
            "archivos": archivos}


def guardar_otros_dias(conn: sqlite3.Connection, otros: dict[str, list[dict]], *, archivo: str | None = None,
                       importacion_id: int | None = None, usuario_id: int | None = None,
                       excluir: str | None = None) -> dict:
    """Guarda las guías de cada otra fecha en la comparación de su día (se suman). Los días de un mes cerrado se
    omiten. {guardados: [{fecha, guias, nuevas}], mes_cerrado: [fechas]}. Llámela dentro de db.transaccion."""
    guardados, cerrados = [], []
    meses = periodos.cerrados(conn)
    for fecha, guias in sorted(otros.items()):
        try:
            fecha = normalizar_fecha(fecha)
        except ErrorValidacion:
            continue
        if fecha == excluir:
            continue
        if periodos.anio_mes(fecha) in meses:
            cerrados.append(fecha)
            continue
        try:
            r = guardar_reporte(conn, fecha, guias, archivo=archivo, importacion_id=importacion_id,
                                usuario_id=usuario_id)
        except ErrorValidacion:
            continue
        guardados.append({"fecha": fecha, "guias": r["guias"], "nuevas": r["nuevas"]})
    return {"guardados": guardados, "mes_cerrado": cerrados}


def guardar_observacion(conn: sqlite3.Connection, fecha, texto: str | None, usuario_id: int | None) -> dict:
    """Observación de la comparación (por qué hay una diferencia). Vacía la borra. Llámela dentro de db.transaccion."""
    fecha = normalizar_fecha(fecha)
    periodos.verificar_mes_abierto(conn, fecha)
    texto = limpiar_texto(texto)
    if texto and len(texto) > LARGO_OBSERVACION:
        raise ErrorValidacion(f"La observación es muy larga (máximo {LARGO_OBSERVACION} caracteres).")
    if not db.escalar(conn, "SELECT 1 FROM conciliaciones WHERE fecha = ?", (fecha,)):
        raise ErrorValidacion("Primero cargue el reporte de Certipostal de este día.")
    conn.execute("""UPDATE conciliaciones SET observaciones = ?, revisada_por = ?, revisada_en = ? WHERE fecha = ?""",
                 (texto, usuario_id if texto else None, ahora() if texto else None, fecha))
    db.bitacora(conn, usuario_id, "observacion_reporte", "conciliacion", None, f"{fecha}: {texto or '(sin observación)'}")
    return comparar(conn, fecha)


def quitar(conn: sqlite3.Connection, fecha, usuario_id: int | None) -> bool:
    """Borra la comparación del día (las guías del reporte que se guardaron con él). False si no había."""
    fecha = normalizar_fecha(fecha)
    periodos.verificar_mes_abierto(conn, fecha)
    fila = db.fila(conn, "SELECT guias_reporte, archivo FROM conciliaciones WHERE fecha = ?", (fecha,))
    if not fila:
        return False
    conn.execute("DELETE FROM conciliaciones WHERE fecha = ?", (fecha,))
    db.bitacora(conn, usuario_id, "quitar_comparacion", "conciliacion", None,
                f"{fecha}: se quitó el reporte ({fila['guias_reporte']} guías; "
                f"{', '.join(_archivos(fila['archivo'])) or 'sin nombre'})")
    return True


# ---------------------------------------------------------------------------------------------------------------------
# Comparar
# ---------------------------------------------------------------------------------------------------------------------
def _clasificar(reporte: dict[str, int], caja: dict[str, list[dict]], registradas: dict[str, dict],
                en_otro_reporte: dict[str, str]) -> dict:
    """Las listas de la comparación. `caja`: {guía: [movimientos del día]} (cada uno con id, fecha y valor al menos);
    `registradas`: {guía del reporte que no está en el día: venta de otro día}; `en_otro_reporte`: {guía de la caja
    que no está en el reporte: fecha del otro reporte}."""
    faltan, solo, distinto, encima, otro_dia = [], [], [], [], []
    for guia, valor in reporte.items():
        movs = caja.get(guia)
        if movs:
            m = movs[0]
            if valor and m["valor"] != valor:
                (distinto if m["valor"] < valor else encima).append(
                    {"guia": guia, "valor_caja": m["valor"], "valor_reporte": valor, "movimiento": m})
            for extra in movs[1:]:
                solo.append({"guia": guia, "valor": extra["valor"], "movimiento": extra, "repetida": True,
                             "parecida": None})
        elif guia in registradas:
            m = registradas[guia]
            otro_dia.append({"guia": guia, "lado": "reporte", "fecha": m["fecha"], "valor": valor,
                             "valor_caja": m["valor"], "movimiento": m})
        else:
            faltan.append({"guia": guia, "valor": valor, "parecida": None})
    for guia, movs in caja.items():
        if guia in reporte:
            continue
        for m in movs:
            if guia in en_otro_reporte:
                otro_dia.append({"guia": guia, "lado": "caja", "fecha": en_otro_reporte[guia], "valor": m["valor"],
                                 "valor_caja": m["valor"], "movimiento": m})
            else:
                solo.append({"guia": guia, "valor": m["valor"], "movimiento": m, "repetida": False, "parecida": None})
    # Posibles errores de digitación: mismo valor y números parecidos; cada guía, con su par más cercano
    parecidas = []
    sueltas = [s for s in solo if not s["repetida"] and s["valor"]]
    por_valor: dict[int, list[dict]] = {}
    for f in faltan:
        if f["valor"]:
            por_valor.setdefault(f["valor"], []).append(f)
    revisiones = sum(len(por_valor.get(s["valor"], [])) for s in sueltas)
    if revisiones <= MAX_COMPARACIONES:
        candidatos = []
        for s in sueltas:
            for f in por_valor.get(s["valor"], []):
                d = distancia(s["guia"], f["guia"])
                if d <= 2:
                    candidatos.append((d, f["guia"], s["guia"], f, s))
        for _, _, _, f, s in sorted(candidatos, key=lambda x: x[:3]):
            if f["parecida"] is None and s["parecida"] is None:
                f["parecida"], s["parecida"] = s["guia"], f["guia"]
                parecidas.append({"reporte": f["guia"], "caja": s["guia"], "valor": f["valor"],
                                  "movimiento": s["movimiento"]})
    n = len(faltan) + len(solo) - len(parecidas) + len(distinto)
    encima.sort(key=lambda v: (v["valor_reporte"] - v["valor_caja"], v["guia"]))     # primero la que más se aleja
    return {"faltan": faltan, "solo_en_caja": solo, "valor_distinto": distinto, "por_encima": encima,
            "otro_dia": otro_dia, "parecidas": parecidas, "n_diferencias": n}


def _ventas_de_otro_dia(conn: sqlite3.Connection, guias: list[str], fecha: str) -> dict[str, dict]:
    """{guía: venta vigente de otro día (fila completa de SQL_MOVS)}; si hay varias, la más cercana a `fecha`."""
    salida: dict[str, dict] = {}
    dia = _dia(fecha)
    for parte in _partes(guias):
        marcas = ",".join("?" * len(parte))
        for m in db.filas(conn, f"{SQL_MOVS} WHERE m.guia IN ({marcas}) AND m.fecha <> ? AND {_VENTA_MOVS} "
                                "ORDER BY m.fecha, m.id", [*parte, fecha]):
            previa = salida.get(m["guia"])
            if previa is None or abs(_dia(m["fecha"]) - dia) < abs(_dia(previa["fecha"]) - dia):
                salida[m["guia"]] = m
    return salida


def _en_reportes_de_otro_dia(conn: sqlite3.Connection, guias: list[str], fecha: str) -> dict[str, str]:
    """{guía: fecha del reporte de otro día que la trae} (el más cercano)."""
    fechas: dict[str, list[str]] = {}
    for parte in _partes(guias):
        marcas = ",".join("?" * len(parte))
        for guia, f in conn.execute(f"SELECT guia, fecha FROM conciliacion_guias WHERE guia IN ({marcas}) "
                                    "AND fecha <> ?", [*parte, fecha]):
            fechas.setdefault(guia, []).append(f)
    return {g: _mas_cercana(fs, fecha) for g, fs in fechas.items()}


def _catalogo(conn: sqlite3.Connection, guias: list[str]) -> dict[str, dict]:
    salida: dict[str, dict] = {}
    for parte in _partes(guias):
        marcas = ",".join("?" * len(parte))
        for r in db.filas(conn, f"""SELECT guia, fecha, destino, destinatario, remitente, orden FROM guias_plataforma
                                    WHERE guia IN ({marcas})""", parte):
            salida[r["guia"]] = r
    return salida


def _conciliacion(conn: sqlite3.Connection, fecha: str) -> dict | None:
    c = db.fila(conn, """SELECT c.fecha, c.archivo, c.importacion_id, c.guias_reporte, c.valor_reporte, c.cargada_en,
                                c.revisada_en, c.observaciones, u.nombre AS cargada_por_nombre,
                                r.nombre AS revisada_por_nombre
                         FROM conciliaciones c LEFT JOIN usuarios u ON u.id = c.cargada_por
                         LEFT JOIN usuarios r ON r.id = c.revisada_por WHERE c.fecha = ?""", (fecha,))
    if c:
        c["archivos"] = _archivos(c.pop("archivo"))
    return c


def comparar(conn: sqlite3.Connection, fecha) -> dict:
    """La comparación del día, calculada ahora:

    {fecha, estado ('coincide' | 'diferencias' | 'sin_comparar'), n_diferencias,
     conciliacion: {archivos, guias_reporte, valor_reporte, cargada_por_nombre, cargada_en, observaciones,
                    revisada_por_nombre, revisada_en} | None,
     totales: {reporte: {guias, valor}, caja: {guias, valor}, encima: {guias, valor},
               diferencia: {guias, valor}},   (diferencia: la de las listas, faltan + valor_distinto − solo_en_caja;
                                               sin lo cobrado por encima ni las guías de otro día)
     faltan: [{guia, valor, parecida, destino, destinatario, remitente, orden}],
     solo_en_caja: [{guia, valor, movimiento, repetida, parecida, fecha_catalogo}],
     valor_distinto: [{guia, valor_caja, valor_reporte, movimiento}],          (la caja por debajo del reporte)
     por_encima: [{guia, valor_caja, valor_reporte, movimiento}],              (por encima; no cuentan)
     otro_dia: [{guia, lado: 'reporte' | 'caja', fecha, valor, valor_caja, movimiento}],
     parecidas: [{reporte, caja, valor, movimiento}]}
    `movimiento` es la fila completa (SQL_MOVS) para abrirla en el editor."""
    fecha = normalizar_fecha(fecha)
    c = _conciliacion(conn, fecha)
    reporte = {r[0]: r[1] for r in conn.execute("SELECT guia, valor FROM conciliacion_guias WHERE fecha = ? "
                                                "ORDER BY guia", (fecha,))}
    movs = db.filas(conn, SQL_MOVS + f" WHERE m.fecha = ? AND {_VENTA_MOVS} ORDER BY m.id", (fecha,))
    caja: dict[str, list[dict]] = {}
    for m in movs:
        caja.setdefault(m["guia"], []).append(m)
    if c:
        registradas = _ventas_de_otro_dia(conn, [g for g in reporte if g not in caja], fecha)
        en_otro = _en_reportes_de_otro_dia(conn, [g for g in caja if g not in reporte], fecha)
        r = _clasificar(reporte, caja, registradas, en_otro)
    else:
        r = {"faltan": [], "solo_en_caja": [], "valor_distinto": [], "por_encima": [], "otro_dia": [],
             "parecidas": [], "n_diferencias": 0}
    info = _catalogo(conn, [f["guia"] for f in r["faltan"]] + [s["guia"] for s in r["solo_en_caja"]])
    for f in r["faltan"]:
        datos = info.get(f["guia"]) or {}
        f.update({k: datos.get(k) for k in ("destino", "destinatario", "remitente", "orden")})
    for s in r["solo_en_caja"]:
        fc = (info.get(s["guia"]) or {}).get("fecha")
        s["fecha_catalogo"] = fc if fc and fc != fecha else None
    valor_encima = sum(v["valor_caja"] - v["valor_reporte"] for v in r["por_encima"])
    # La diferencia es la de las listas: lo que falta en la caja, lo cobrado por debajo y lo que sobra. No cuentan lo
    # cobrado por encima, las guías de la caja de otro día ni el valor de una guía que el reporte trae sin valor
    # (antes era reporte − caja + encima: con «Coincide» podía decir «El reporte trae 1 guía más»).
    dif_valor = (sum(f["valor"] or 0 for f in r["faltan"]) - sum(s["valor"] for s in r["solo_en_caja"])
                 + sum(v["valor_reporte"] - v["valor_caja"] for v in r["valor_distinto"]))
    estado = "sin_comparar" if not c else ("coincide" if r["n_diferencias"] == 0 else "diferencias")
    return {"fecha": fecha, "estado": estado, "conciliacion": c,
            "totales": {"reporte": {"guias": len(reporte), "valor": sum(reporte.values())},
                        "caja": {"guias": len(movs), "valor": sum(m["valor"] for m in movs)},
                        "encima": {"guias": len(r["por_encima"]), "valor": valor_encima},
                        "diferencia": {"guias": len(r["faltan"]) - len(r["solo_en_caja"]), "valor": dif_valor}},
            **r}


def resumen(conn: sqlite3.Connection, desde: str, hasta: str) -> dict[str, dict]:
    """{fecha: {estado, diferencias, guias_reporte, observacion}} de los días comparados entre desde y hasta (pocas
    consultas para todo el rango: la usan el calendario y los pendientes). Los días sin comparar no aparecen."""
    concs = db.filas(conn, "SELECT fecha, guias_reporte, observaciones FROM conciliaciones "
                           "WHERE fecha BETWEEN ? AND ? ORDER BY fecha", (desde, hasta))
    if not concs:
        return {}
    reportes: dict[str, dict[str, int]] = {c["fecha"]: {} for c in concs}
    for f, guia, valor in conn.execute("SELECT fecha, guia, valor FROM conciliacion_guias WHERE fecha BETWEEN ? AND ?",
                                       (desde, hasta)):
        reportes.setdefault(f, {})[guia] = valor
    cajas: dict[str, dict[str, list[dict]]] = {f: {} for f in reportes}
    for m in db.filas(conn, f"""SELECT m.id, m.fecha, m.valor, m.guia FROM movimientos m
                                LEFT JOIN categorias k ON k.id = m.categoria_id
                                WHERE m.fecha BETWEEN ? AND ? AND {_VENTA} ORDER BY m.id""", (desde, hasta)):
        if m["fecha"] in cajas:
            cajas[m["fecha"]].setdefault(m["guia"], []).append(m)
    # ¿dónde más están las guías que no cuadran en su día? (una consulta para todo el rango)
    sueltas_rep = sorted({g for f, rep in reportes.items() for g in rep if g not in cajas[f]})
    sueltas_caja = sorted({g for f, caja in cajas.items() for g in caja if g not in reportes[f]})
    ventas: dict[str, list[dict]] = {}
    for parte in _partes(sueltas_rep):
        marcas = ",".join("?" * len(parte))
        for m in db.filas(conn, f"""SELECT m.id, m.fecha, m.valor, m.guia FROM movimientos m
                                    LEFT JOIN categorias k ON k.id = m.categoria_id
                                    WHERE m.guia IN ({marcas}) AND {_VENTA}""", parte):
            ventas.setdefault(m["guia"], []).append(m)
    en_reportes: dict[str, set[str]] = {}
    for parte in _partes(sueltas_caja):
        marcas = ",".join("?" * len(parte))
        for guia, f in conn.execute(f"SELECT guia, fecha FROM conciliacion_guias WHERE guia IN ({marcas})", parte):
            en_reportes.setdefault(guia, set()).add(f)
    salida = {}
    for c in concs:
        f = c["fecha"]
        rep, caja = reportes[f], cajas[f]
        registradas = {g: next(m for m in ventas[g] if m["fecha"] != f) for g in rep
                       if g not in caja and any(m["fecha"] != f for m in ventas.get(g, []))}
        en_otro = {g: _mas_cercana(sorted(en_reportes[g] - {f}), f) for g in caja
                   if g not in rep and en_reportes.get(g, set()) - {f}}
        r = _clasificar(rep, caja, registradas, en_otro)
        salida[f] = {"estado": "coincide" if r["n_diferencias"] == 0 else "diferencias",
                     "diferencias": r["n_diferencias"], "guias_reporte": c["guias_reporte"],
                     "observacion": bool(c["observaciones"])}
    return salida


def estado_dia(conn: sqlite3.Connection, fecha) -> str:
    """'coincide' | 'diferencias' | 'sin_comparar' (para el cierre de caja y el calendario)."""
    fecha = normalizar_fecha(fecha)
    r = resumen(conn, fecha, fecha).get(fecha)
    return r["estado"] if r else "sin_comparar"


def oficina_usa_la_comparacion(conn: sqlite3.Connection) -> bool:
    """True si alguna vez se comparó la caja con el reporte (para no pedirlo a quien no lo usa)."""
    return bool(db.escalar(conn, "SELECT 1 FROM conciliaciones LIMIT 1"))


def dias_sin_comparar(conn: sqlite3.Connection, desde: str, hasta: str) -> list[dict]:
    """Días cerrados entre desde y hasta con ventas con guía y sin comparar: [{fecha, guias, vendido}]."""
    return db.filas(conn, f"""
        SELECT m.fecha, COUNT(*) AS guias, SUM(m.valor) AS vendido
        FROM movimientos m LEFT JOIN categorias k ON k.id = m.categoria_id
        JOIN cierres ci ON ci.fecha = m.fecha AND ci.cerrado = 1
        WHERE m.fecha BETWEEN ? AND ? AND {_VENTA}
          AND NOT EXISTS (SELECT 1 FROM conciliaciones x WHERE x.fecha = m.fecha)
        GROUP BY m.fecha ORDER BY m.fecha""", (desde, hasta))


def pista_de_fecha(conn: sqlite3.Connection, fecha, guias: list[dict]) -> dict | None:
    """Para un reporte sin «Fecha creación» cargado en `fecha`: si la mitad o más de sus guías ya están registradas
    en la caja de UN mismo otro día (y en ese día más que en este), {fecha, guias, total}: quizá es el reporte de ese
    día. None si no hay nada que avisar."""
    fecha = normalizar_fecha(fecha)
    lista = sorted(_limpiar(guias))
    if len(lista) < 3:
        return None
    por_dia: dict[str, set[str]] = {}
    for parte in _partes(lista):
        marcas = ",".join("?" * len(parte))
        for f, g in conn.execute(f"""SELECT m.fecha, m.guia FROM movimientos m
                                     LEFT JOIN categorias k ON k.id = m.categoria_id
                                     WHERE m.guia IN ({marcas}) AND {_VENTA}""", parte):
            por_dia.setdefault(f, set()).add(g)
    otras = [(len(gs), f) for f, gs in por_dia.items() if f != fecha]
    if not otras:
        return None
    n, otra = max(otras)
    if n * 2 >= len(lista) and n > len(por_dia.get(fecha, ())):
        return {"fecha": otra, "guias": n, "total": len(lista)}
    return None


# ---------------------------------------------------------------------------------------------------------------------
# Agregar y corregir desde la comparación
# ---------------------------------------------------------------------------------------------------------------------
def _token_de(token: str | None, guia: str) -> str | None:
    if not token:
        return None
    return f"{token}:{hashlib.sha1(guia.encode('utf-8')).hexdigest()[:12]}"


def agregar(conn: sqlite3.Connection, fecha, guias: list[dict], usuario_id: int | None,
            token: str | None = None) -> dict:
    """Registra en la caja del día guías del reporte que faltan. Cada una: {guia, valor, cuenta_id, es_credito,
    cliente}. Omite las que ya están registradas en cualquier día. Con `token` (el token_envio de la pantalla), un
    reintento del mismo envío no duplica nada. {creados, omitidos, ids, valor}.

    El día abierto del cajero lo revisa la ruta (deps.verificar_dia_abierto); aquí, el mes. Llámela dentro de
    db.transaccion(conn)."""
    fecha = normalizar_fecha(fecha)
    periodos.verificar_mes_abierto(conn, fecha)
    lista = [g for g in guias if normalizar_guia(g.get("guia"))]
    if not lista:
        raise ErrorValidacion("Marque al menos una guía.")
    del_reporte = {r[0] for r in conn.execute("SELECT guia FROM conciliacion_guias WHERE fecha = ?", (fecha,))}
    cat = Categorizador(conn).id_por_clave("envios")
    creados, omitidos, ids, total = 0, [], [], 0
    for g in lista:
        guia = normalizar_guia(g.get("guia"))
        tok = _token_de(token, guia)
        if tok:
            previo = db.fila(conn, "SELECT id, valor FROM movimientos WHERE token_envio = ?", (tok,))
            if previo:                      # el mismo envío otra vez: ya quedó registrada
                creados += 1
                ids.append(previo["id"])
                total += previo["valor"]
                continue
        if guia not in del_reporte:
            raise ErrorValidacion(f"La guía {guia} no está en el reporte de este día.")
        try:
            valor = int(g.get("valor") or 0)
        except (TypeError, ValueError):
            valor = 0
        if valor <= 0:
            raise ErrorValidacion(f"La guía {guia} no tiene valor: escríbalo o quítele la marca.")
        if valor > 10 ** 12:
            raise ErrorValidacion(f"El valor de la guía {guia} es demasiado grande. Revise que esté bien escrito.")
        if _venta_registrada(conn, guia):
            omitidos.append(guia)
            continue
        info = db.fila(conn, "SELECT * FROM guias_plataforma WHERE guia = ?", (guia,)) or {}
        credito = bool(g.get("es_credito"))
        tercero_id = None
        if credito:
            tercero_id = terceros_srv.obtener_o_crear(conn, limpiar_texto(g.get("cliente")) or info.get("remitente"))
            if not tercero_id:
                raise ErrorValidacion(f"La guía {guia} es a crédito: escriba el cliente.")
        elif not g.get("cuenta_id"):
            raise ErrorValidacion(f"Elija la forma de pago de la guía {guia}.")
        mid = mv.crear(conn, fecha=fecha, tipo="ingreso", valor=valor, cuenta_id=None if credito else g["cuenta_id"],
                       es_credito=credito, categoria_id=cat, guia=guia, destino=info.get("destino"),
                       destinatario=info.get("destinatario"), tercero_id=tercero_id, orden=info.get("orden"),
                       origen="reporte", creado_por=usuario_id)
        if tok:
            conn.execute("UPDATE movimientos SET token_envio = ? WHERE id = ?", (tok, mid))
        creados += 1
        ids.append(mid)
        total += valor
    if creados or omitidos:
        db.bitacora(conn, usuario_id, "agregar_del_reporte", "conciliacion", None,
                    f"{fecha}: {creados} guías por {formato_pesos(total)}"
                    + (f"; {len(omitidos)} ya estaban registradas" if omitidos else ""))
    return {"creados": creados, "omitidos": omitidos, "ids": ids, "valor": total}


def _venta_del_dia(conn: sqlite3.Connection, fecha: str, movimiento_id: int) -> dict:
    m = db.fila(conn, f"""SELECT m.* FROM movimientos m LEFT JOIN categorias k ON k.id = m.categoria_id
                          WHERE m.id = ? AND {_VENTA}""", (movimiento_id,))
    if not m or m["fecha"] != fecha:
        raise ErrorValidacion("Esa venta no es de este día o ya no está. Recargue la comparación.")
    return m


def usar_valor(conn: sqlite3.Connection, fecha, movimiento_id: int, usuario_id: int | None) -> dict:
    """Pone en la venta el valor que trae el reporte para su guía. Devuelve el movimiento como quedó."""
    fecha = normalizar_fecha(fecha)
    periodos.verificar_mes_abierto(conn, fecha)
    m = _venta_del_dia(conn, fecha, movimiento_id)
    valor = db.escalar(conn, "SELECT valor FROM conciliacion_guias WHERE fecha = ? AND guia = ?", (fecha, m["guia"]))
    if not valor:
        raise ErrorValidacion(f"La guía {m['guia']} no está en el reporte de este día o el reporte no trae su valor.")
    if m["valor"] == valor:
        return m
    return mv.actualizar(conn, movimiento_id, {"valor": valor}, usuario_id)


def usar_guia(conn: sqlite3.Connection, fecha, movimiento_id: int, guia, usuario_id: int | None) -> dict:
    """Cambia el número de guía de una venta que no está en el reporte por el de una guía del reporte que falta en la
    caja (posible error de digitación). Llena destino, destinatario y orden del catálogo si estaban vacíos."""
    fecha = normalizar_fecha(fecha)
    periodos.verificar_mes_abierto(conn, fecha)
    m = _venta_del_dia(conn, fecha, movimiento_id)
    nueva = normalizar_guia(guia)
    reporte = {r[0] for r in conn.execute("SELECT guia FROM conciliacion_guias WHERE fecha = ?", (fecha,))}
    if not nueva or nueva not in reporte:
        raise ErrorValidacion("Esa guía no está en el reporte de este día.")
    if nueva == m["guia"]:
        return m
    previa = _venta_registrada(conn, nueva)
    if previa:
        raise ErrorValidacion(f"La guía {nueva} ya está registrada el {fecha_corta(previa['fecha'])}. "
                              "Revise esa venta antes de cambiar el número.")
    cambios: dict = {"guia": nueva}
    info = db.fila(conn, "SELECT destino, destinatario, orden FROM guias_plataforma WHERE guia = ?", (nueva,)) or {}
    for campo in ("destino", "destinatario", "orden"):
        if not m.get(campo) and info.get(campo):
            cambios[campo] = info[campo]
    return mv.actualizar(conn, movimiento_id, cambios, usuario_id)
