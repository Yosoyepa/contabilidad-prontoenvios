"""Ordenar los gastos (F09): grupos para clasificar en lote, deshacer el ultimo lote, reglas que se reaplican y los
gastos sin clasificar que cuenta Pendientes.

Que gasto se puede clasificar aqui: egreso vigente que no es la entrega del cierre de caja ni el pago de creditos
(origen «cierre» o «cobro»), de un mes abierto (F14). La clasificacion cambia solo la categoria y, si se pide, a quien
se le pago («Pagado a»): nunca el valor, la fecha ni la cuenta.

Sin clasificar: sin categoria, o en una de las categorias comodin («Otros gastos», «Pagos a personal») sin que una
persona la haya elegido (movimientos.categoria_revisada = 0) ni una regla que no sea la palabra suelta «pago»
(«quincena de Ana» va a «Pagos a personal» por una regla con criterio y cuenta como clasificado).

Grupo: gastos con la misma descripcion sin numeros ni signos («Pago a Jose 15/03» y «pago a josé» son
«pago a jose»); los que no tienen descripcion van juntos en «Sin descripción».

Bitacora (codigos nuevos; el detalle es JSON):
  clasificar              entidad «gastos», sin id: {categoria_id, categoria, tercero_id, tercero, regla_id,
                          regla_creada, n, total, antes: [[movimiento_id, categoria_id, tercero_id, revisada], ...]}
  reaplicar_regla         entidad «regla», id de la regla: {categoria_id, categoria, patron, n, total, antes: [...]}
  deshacer_clasificacion  entidad «gastos», id = el de la fila del lote deshecho: {restaurados, omitidos,
                          regla_borrada}
  crear (entidad regla)   lo deja categorizar.crear_regla: «patron → categoria»
El id de la fila de la bitacora de un lote es el `lote` que devuelve clasificar() y que recibe deshacer().
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter

from .. import db
from ..util import ErrorValidacion, ahora, limpiar_texto, normalizar_fecha, texto_busqueda
from . import categorizar, periodos
from . import terceros as terceros_srv

CATEGORIAS_COMODIN = ("otros_gastos", "personal")
TIPOS_PAGADO_A = ("proveedor", "empleado", "otro")
MAX_IDS = 5000
SIN_DESCRIPCION = "Sin descripción"
# Lo que escribe la importacion cuando el Excel no trae detalle («Comprobante 101», importers caja_diaria y mensual): no
# es una descripcion. Una regla «comprobante» mandaria a esa categoria todos los gastos importados sin detalle, asi que
# esos grupos no ofrecen «Recordar» (patron vacio).
CLAVES_SIN_DESCRIPCION = frozenset({"comprobante"})
_CAMBIARON = ("Algunos de estos gastos cambiaron mientras tanto (se anularon o se editaron). Actualice la lista e "
              "intente de nuevo.")

_CLASIFICABLE = ("m.tipo = 'egreso' AND m.anulado = 0 AND m.es_credito = 0 "
                 "AND COALESCE(m.origen, '') NOT IN ('cierre', 'cobro')")
_SQL_FILAS = """
SELECT m.id, m.fecha, m.valor, m.descripcion, m.orden, m.comprobante, m.categoria_id,
       m.categoria_revisada AS revisada, m.tercero_id, k.clave AS categoria_clave, k.nombre AS categoria,
       t.nombre AS tercero, cu.nombre AS cuenta
FROM movimientos m
LEFT JOIN categorias k ON k.id = m.categoria_id
LEFT JOIN terceros t ON t.id = m.tercero_id
LEFT JOIN cuentas cu ON cu.id = m.cuenta_id
WHERE """ + _CLASIFICABLE


def clave_grupo(texto: str | None) -> str:
    """Descripcion sin numeros, signos, tildes ni mayusculas: «Pago a José 15/03» -> «pago a jose»."""
    palabras = re.findall(r"[a-z0-9]+", texto_busqueda(texto))
    return " ".join(p for p in palabras if not any(c.isdigit() for c in p))


def nombre_grupo(textos: Counter) -> str | None:
    """Como se llama un grupo en la pantalla. Si todos dicen lo mismo, eso; si alguno no trae numeros, el mas comun
    de esos («pago a jose»); si no, el mas comun con los numeros cambiados por «…» («Comprobante 101», «… 102» ->
    «Comprobante …»): con el numero de uno solo, el grupo parecia un unico gasto."""
    if not textos:
        return None
    if len(textos) == 1:
        return next(iter(textos))
    sin_numeros = Counter({t: n for t, n in textos.items() if not re.search(r"\d", t)})
    if sin_numeros:
        return sin_numeros.most_common(1)[0][0]
    texto = re.sub(r"\d[\d.,/:-]*", "…", textos.most_common(1)[0][0])
    texto = re.sub(r"…(\s*…)+", "…", texto)
    return re.sub(r"\s{2,}", " ", texto).strip()


def _ids(ids) -> list[int]:
    try:
        lista = sorted({int(i) for i in (ids or [])})
    except (TypeError, ValueError):
        raise ErrorValidacion("La lista de movimientos no es válida.")
    if not lista:
        raise ErrorValidacion("Marque al menos un movimiento.")
    if len(lista) > MAX_IDS:
        raise ErrorValidacion(f"Son demasiados a la vez: máximo {MAX_IDS}.")
    return lista


def _marcas(n: int) -> str:
    return ",".join("?" * n)


def _lote(conn: sqlite3.Connection, usuario_id: int | None, accion: str, entidad: str, entidad_id: int | None,
          detalle: dict) -> int:
    """Fila de bitacora del lote (como db.bitacora, pero devuelve su id: es el numero del lote)."""
    return conn.execute("INSERT INTO bitacora(usuario_id, accion, entidad, entidad_id, detalle) VALUES (?, ?, ?, ?, ?)",
                        (usuario_id, accion, entidad, entidad_id, json.dumps(detalle, ensure_ascii=False))).lastrowid


def _comodines(cat: categorizar.Categorizador) -> set[int]:
    return {cat.por_clave[c] for c in CATEGORIAS_COMODIN if c in cat.por_clave}


def es_sin_clasificar(f: dict, cat: categorizar.Categorizador, comodines: set[int]) -> bool:
    if f.get("revisada"):
        return False
    if f.get("categoria_id") is None:
        return True
    if f["categoria_id"] not in comodines:
        return False
    regla = cat.buscar_regla(categorizar.texto_de(f), "egreso", sin_comodin=True)
    return not (regla and regla["categoria_id"] == f["categoria_id"])


def _separar_cerrados(conn: sqlite3.Connection, filas: list[dict]) -> tuple[list[dict], dict]:
    cerrados = periodos.cerrados(conn)
    if not cerrados:
        return filas, {"n": 0, "total": 0, "meses": []}
    abiertas, fuera, meses = [], [], set()
    for f in filas:
        am = periodos.anio_mes(f["fecha"])
        if am in cerrados:
            fuera.append(f)
            meses.add(am)
        else:
            abiertas.append(f)
    return abiertas, {"n": len(fuera), "total": sum(f["valor"] for f in fuera),
                      "meses": [periodos.nombre_mes(a, m) for a, m in sorted(meses)]}


def sin_clasificar(conn: sqlite3.Connection, desde: str, hasta: str) -> tuple[int, int]:
    """(cantidad, total) de los gastos sin clasificar entre esas fechas, de meses abiertos (para Pendientes)."""
    filas = db.filas(conn, _SQL_FILAS + """ AND m.fecha BETWEEN ? AND ? AND m.categoria_revisada = 0
        AND (m.categoria_id IS NULL OR k.clave IN ('otros_gastos', 'personal'))""", (desde, hasta))
    if not filas:
        return 0, 0
    filas, _ = _separar_cerrados(conn, filas)
    cat = categorizar.Categorizador(conn)
    comodines = _comodines(cat)
    elegidas = [f for f in filas if es_sin_clasificar(f, cat, comodines)]
    return len(elegidas), sum(f["valor"] for f in elegidas)


# ---------------------------------------------------------------------------------------------------------------------
# Grupos
# ---------------------------------------------------------------------------------------------------------------------
def _fila_publica(f: dict) -> dict:
    return {"id": f["id"], "fecha": f["fecha"], "valor": f["valor"], "descripcion": f["descripcion"],
            "comprobante": f["comprobante"], "categoria_id": f["categoria_id"], "categoria": f["categoria"],
            "tercero": f["tercero"], "cuenta": f["cuenta"], "revisada": bool(f["revisada"])}


def grupos(conn: sqlite3.Connection, desde: str | None = None, hasta: str | None = None,
           categoria: str | int | None = "sin") -> dict:
    """Gastos agrupados por descripcion, de mayor a menor total, con el porcentaje acumulado.

    categoria: "sin" (los sin clasificar, por defecto), "todas" o el id de una categoria de gastos."""
    sql, params = _SQL_FILAS, []
    if desde:
        desde = normalizar_fecha(desde, "fecha inicial")
        sql += " AND m.fecha >= ?"
        params.append(desde)
    if hasta:
        hasta = normalizar_fecha(hasta, "fecha final")
        sql += " AND m.fecha <= ?"
        params.append(hasta)
    filtro = str(categoria or "sin").strip()
    if filtro not in ("sin", "todas"):
        try:
            cat_id = int(filtro)
        except ValueError:
            raise ErrorValidacion("Elija «Sin clasificar», «Todos los gastos» o una categoría.")
        sql += " AND m.categoria_id = ?"
        params.append(cat_id)
    filas, cerrados = _separar_cerrados(conn, db.filas(conn, sql + " ORDER BY m.fecha DESC, m.id DESC", params))
    cat = categorizar.Categorizador(conn)
    if filtro == "sin":
        comodines = _comodines(cat)
        filas = [f for f in filas if es_sin_clasificar(f, cat, comodines)]

    por_clave: dict[str, list[dict]] = {}
    for f in filas:
        por_clave.setdefault(clave_grupo(f["descripcion"]), []).append(f)
    total_general = sum(f["valor"] for f in filas)
    salida = []
    for clave, lista in por_clave.items():
        textos = Counter(limpiar_texto(f["descripcion"]) for f in lista if limpiar_texto(f["descripcion"]))
        texto = nombre_grupo(textos) if clave else None
        categorias = Counter((f["categoria_id"], f["categoria"] or "Sin categoría") for f in lista)
        terceros = Counter(f["tercero"] for f in lista if f["tercero"])
        sugerida = cat.buscar_regla(texto, "egreso", sin_comodin=True) if texto else None
        fechas = [f["fecha"] for f in lista]
        salida.append({
            "clave": clave, "texto": texto or SIN_DESCRIPCION, "sin_descripcion": not clave,
            "n": len(lista), "total": sum(f["valor"] for f in lista),
            "desde": min(fechas), "hasta": max(fechas),
            "categorias": [{"id": k[0], "nombre": k[1], "n": n} for k, n in categorias.most_common()],
            "terceros": [{"nombre": t, "n": n} for t, n in terceros.most_common(3)],
            "sugerida": sugerida["categoria_id"] if sugerida else None,
            "patron": clave[:categorizar.LARGO_PATRON[1]].strip()
            if len(clave) >= categorizar.LARGO_PATRON[0] and clave not in CLAVES_SIN_DESCRIPCION else "",
            "filas": [_fila_publica(f) for f in lista],
        })
    salida.sort(key=lambda g: (-g["total"], -g["n"], g["clave"]))
    acumulado = 0
    for g in salida:
        acumulado += g["total"]
        g["porcentaje"] = round(g["total"] * 100 / total_general, 1) if total_general else 0
        g["acumulado"] = round(acumulado * 100 / total_general, 1) if total_general else 0
    return {"grupos": salida, "n": len(filas), "total": total_general, "n_grupos": len(salida),
            "cerrados": cerrados, "categoria": filtro, "desde": desde, "hasta": hasta}


# ---------------------------------------------------------------------------------------------------------------------
# Clasificar y deshacer
# ---------------------------------------------------------------------------------------------------------------------
def _categoria_de_gasto(conn: sqlite3.Connection, categoria_id) -> dict:
    try:
        cid = int(categoria_id)
    except (TypeError, ValueError):
        raise ErrorValidacion("Elija la categoría.")
    cat = db.fila(conn, "SELECT id, nombre, tipo, clave, activa FROM categorias WHERE id = ?", (cid,))
    if not cat:
        raise ErrorValidacion("La categoría elegida no existe. Actualice la página.")
    if cat["tipo"] != "egreso":
        raise ErrorValidacion("Elija una categoría de gastos.")
    if not cat["activa"]:
        raise ErrorValidacion("La categoría elegida está desactivada.")
    return cat


def clasificar(conn: sqlite3.Connection, ids, categoria_id, *, tercero_nombre: str | None = None,
               tercero_tipo: str | None = None, crear_regla: bool = False, patron: str | None = None,
               usuario_id: int | None = None) -> dict:
    """Pone la categoria (y «Pagado a», si se escribe) a esos gastos de una vez. Llamela en db.transaccion."""
    ids = _ids(ids)
    cat = _categoria_de_gasto(conn, categoria_id)
    filas = db.filas(conn, f"""SELECT m.id, m.fecha, m.valor, m.categoria_id, m.tercero_id,
                                      m.categoria_revisada AS revisada
                               FROM movimientos m WHERE m.id IN ({_marcas(len(ids))}) AND {_CLASIFICABLE}""", ids)
    if len(filas) != len(ids):
        raise ErrorValidacion(_CAMBIARON)
    periodos.verificar_meses_abiertos(conn, [f["fecha"] for f in filas])
    tercero_id = tercero = None
    nombre = limpiar_texto(tercero_nombre)
    if nombre:
        tipo = tercero_tipo or "proveedor"
        if tipo not in TIPOS_PAGADO_A:
            raise ErrorValidacion("«Pagado a» se guarda como proveedor, empleado u otro (nunca como cliente).")
        tercero_id = terceros_srv.obtener_o_crear(conn, nombre, tipo=tipo)
        tercero = db.escalar(conn, "SELECT nombre FROM terceros WHERE id = ?", (tercero_id,))
    regla_id, regla_creada = None, False
    if crear_regla:
        patron = categorizar.normalizar_patron(patron)
        otra = db.fila(conn, """SELECT r.patron, k.nombre FROM reglas r JOIN categorias k ON k.id = r.categoria_id
                                WHERE k.tipo = 'egreso' AND r.categoria_id <> ? AND r.patron = ?""",
                       (cat["id"], patron))
        if otra:      # lo mismo que dice Configuracion -> Categorias
            raise ErrorValidacion(f"La palabra «{otra['patron']}» ya lleva a «{otra['nombre']}». Escriba otra "
                                  "palabra o quítela de allá en Configuración, Categorías.")
        regla_id, regla_creada = categorizar.crear_regla(conn, patron, cat["id"], usuario_id)
    conn.execute(f"""UPDATE movimientos SET categoria_id = ?, categoria_revisada = 1,
                            tercero_id = COALESCE(?, tercero_id), modificado_en = ?
                     WHERE id IN ({_marcas(len(ids))})""", [cat["id"], tercero_id, ahora(), *ids])
    total = sum(f["valor"] for f in filas)
    lote = _lote(conn, usuario_id, "clasificar", "gastos", None, {
        "categoria_id": cat["id"], "categoria": cat["nombre"], "tercero_id": tercero_id, "tercero": tercero,
        "regla_id": regla_id, "regla_creada": regla_creada, "n": len(filas), "total": total,
        "antes": [[f["id"], f["categoria_id"], f["tercero_id"], f["revisada"]] for f in filas]})
    return {"lote": lote, "n": len(filas), "total": total, "categoria": cat["nombre"], "tercero": tercero,
            "regla_id": regla_id, "regla_creada": regla_creada}


def deshacer(conn: sqlite3.Connection, lote: int, usuario_id: int | None = None) -> dict:
    """Devuelve a su categoria anterior lo que cambio un lote (clasificar o aplicar una regla). Lo que alguien volvio
    a cambiar despues se deja como esta. Si el lote creo una regla, la borra. Llamela en db.transaccion."""
    b = db.fila(conn, "SELECT id, accion, detalle FROM bitacora WHERE id = ? AND accion IN ('clasificar', "
                      "'reaplicar_regla')", (lote,))
    if not b:
        raise ErrorValidacion("Ese cambio ya no se puede deshacer.")
    if db.escalar(conn, "SELECT 1 FROM bitacora WHERE accion = 'deshacer_clasificacion' AND entidad = 'gastos' "
                        "AND entidad_id = ?", (lote,)):
        raise ErrorValidacion("Ese cambio ya se deshizo.")
    try:
        d = json.loads(b["detalle"] or "{}")
        antes = {int(x[0]): x for x in d.get("antes") or []}
    except (ValueError, TypeError, IndexError):
        raise ErrorValidacion("Ese cambio ya no se puede deshacer.")
    puesta, tercero_puesto = d.get("categoria_id"), d.get("tercero_id")
    actuales = db.filas(conn, f"SELECT id, fecha, categoria_id, tercero_id, anulado FROM movimientos "
                              f"WHERE id IN ({_marcas(len(antes))})", list(antes)) if antes else []
    restaurables = [f for f in actuales if f["categoria_id"] == puesta and not f["anulado"]
                    and (tercero_puesto is None or f["tercero_id"] == tercero_puesto)]
    periodos.verificar_meses_abiertos(conn, [f["fecha"] for f in restaurables])
    momento = ahora()
    for f in restaurables:
        _, cat_antes, tercero_antes, revisada_antes = antes[f["id"]]
        conn.execute("UPDATE movimientos SET categoria_id = ?, tercero_id = ?, categoria_revisada = ?, "
                     "modificado_en = ? WHERE id = ?",
                     (cat_antes, tercero_antes if tercero_puesto is not None else f["tercero_id"],
                      1 if revisada_antes else 0, momento, f["id"]))
    regla_borrada = False
    if d.get("regla_creada") and d.get("regla_id"):
        regla_borrada = conn.execute("DELETE FROM reglas WHERE id = ? AND categoria_id = ?",
                                     (d["regla_id"], puesta)).rowcount > 0
    omitidos = len(antes) - len(restaurables)
    _lote(conn, usuario_id, "deshacer_clasificacion", "gastos", lote,
          {"restaurados": len(restaurables), "omitidos": omitidos, "regla_borrada": regla_borrada})
    return {"restaurados": len(restaurables), "omitidos": omitidos, "regla_borrada": regla_borrada}


# ---------------------------------------------------------------------------------------------------------------------
# Reglas que se reaplican (Configuracion -> Categorias: «Aplicar también a esos»)
# ---------------------------------------------------------------------------------------------------------------------
def _regla(conn: sqlite3.Connection, regla_id: int) -> dict:
    r = db.fila(conn, """SELECT r.id, r.patron, r.prioridad, r.categoria_id, k.nombre AS categoria, k.tipo, k.clave
                         FROM reglas r JOIN categorias k ON k.id = r.categoria_id WHERE r.id = ?""", (regla_id,))
    if not r:
        raise LookupError("La palabra clave ya no existe. Actualice la página.")
    return r


_SQL_CANDIDATOS = """
SELECT m.id, m.fecha, m.valor, m.descripcion, m.orden, m.categoria_id, m.tercero_id,
       m.categoria_revisada AS revisada, k.nombre AS categoria, t.nombre AS tercero
FROM movimientos m
LEFT JOIN categorias k ON k.id = m.categoria_id
LEFT JOIN terceros t ON t.id = m.tercero_id
WHERE m.tipo = ? AND m.anulado = 0 AND COALESCE(m.origen, '') NOT IN ('cierre', 'cobro')
  AND COALESCE(m.categoria_id, 0) <> ? AND COALESCE(k.clave, '') <> 'recaudo'"""


def _candidatos(conn: sqlite3.Connection, regla: dict, ids: list[int] | None = None) -> list[dict]:
    if regla["clave"] == "recaudo" or regla["tipo"] not in ("ingreso", "egreso"):
        return []
    rx = categorizar.compilar_patron(regla["patron"])
    if rx is None:
        return []
    sql, params = _SQL_CANDIDATOS, [regla["tipo"], regla["categoria_id"]]
    if ids is not None:
        sql += f" AND m.id IN ({_marcas(len(ids))})"
        params += ids
    filas = db.filas(conn, sql + " ORDER BY m.fecha DESC, m.id DESC", params)
    return [f for f in filas if rx.search(texto_busqueda(categorizar.texto_de(f)))]


def coincidencias_de_regla(conn: sqlite3.Connection, regla_id: int, limite: int = 2000) -> dict:
    regla = _regla(conn, regla_id)
    filas, cerrados = _separar_cerrados(conn, _candidatos(conn, regla))
    nota = None
    if regla["clave"] == "recaudo":
        nota = "Los pagos de créditos no se cambian desde aquí: se registran en Cartera."
    return {"regla": {k: regla[k] for k in ("id", "patron", "categoria_id", "categoria", "tipo")},
            "filas": [{"id": f["id"], "fecha": f["fecha"], "valor": f["valor"], "descripcion": f["descripcion"],
                       "categoria": f["categoria"] or "Sin categoría", "tercero": f["tercero"],
                       "revisada": bool(f["revisada"])} for f in filas[:limite]],
            "n": len(filas), "total": sum(f["valor"] for f in filas), "limitado": len(filas) > limite,
            "cerrados": cerrados, "nota": nota}


def reaplicar_regla(conn: sqlite3.Connection, regla_id: int, ids, usuario_id: int | None = None) -> dict:
    regla = _regla(conn, regla_id)
    ids = _ids(ids)
    filas = _candidatos(conn, regla, ids)
    if len(filas) != len(ids):
        raise ErrorValidacion("Algunos movimientos ya no coinciden con la palabra clave o cambiaron. Actualice la "
                              "lista e intente de nuevo.")
    periodos.verificar_meses_abiertos(conn, [f["fecha"] for f in filas])
    conn.execute(f"UPDATE movimientos SET categoria_id = ?, categoria_revisada = 1, modificado_en = ? "
                 f"WHERE id IN ({_marcas(len(ids))})", [regla["categoria_id"], ahora(), *ids])
    total = sum(f["valor"] for f in filas)
    lote = _lote(conn, usuario_id, "reaplicar_regla", "regla", regla["id"], {
        "categoria_id": regla["categoria_id"], "categoria": regla["categoria"], "patron": regla["patron"],
        "n": len(filas), "total": total,
        "antes": [[f["id"], f["categoria_id"], f["tercero_id"], f["revisada"]] for f in filas]})
    return {"lote": lote, "n": len(filas), "total": total, "categoria": regla["categoria"]}
