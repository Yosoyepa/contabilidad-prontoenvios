"""Clientes, proveedores y empleados (tabla terceros).

    TIPOS                                       cliente, proveedor, empleado, otro (el CHECK de la tabla)
    obtener_o_crear(conn, nombre, tipo='cliente', cache=None) -> id | None
        id del tercero con ese nombre (comparando sin tildes ni titulos); si no existe lo crea con ese tipo. Uno que
        ya existe conserva su tipo. El beneficiario de un gasto se crea como proveedor (F09: nunca como cliente):
        use tipo_para_movimiento(tipo del movimiento).
    buscar(conn, q, hoy=None, tipo=None, limite=15) -> list[dict]
        para elegir a quien se le fia o se le paga (/api/terceros/buscar): {id, nombre, tipo, documento, telefono,
        pendiente, n_pendientes, dias_mas_antiguo}. pendiente y n_pendientes: valor y cantidad de creditos vigentes
        sin cobrar (cartera.PENDIENTE); dias_mas_antiguo: dias desde el mas antiguo de ellos (None si no debe nada).
        F04: la caja lo muestra al fiar.
    listar(conn, q, filtro, tipo, orden, pagina, por_pagina, con_saldos) -> {filas, n, pagina, paginas, conteos...}
        lista de Clientes, paginada (CL1). Sin con_saldos (cajero sin «cartera») no trae deudas ni filtra por ellas.
        q también encuentra al cliente de una guía (por_guia: los que salieron así; la pistola en Clientes).
    ficha(conn, tercero_id, con_movimientos=True) -> dict | None
        datos, deuda, movimientos (cantidad, último y los más recientes), documentos, lo que trae el reporte de
        Certipostal, parecidos y si se puede borrar (CL5).
    cambiar(conn, tercero_id, cambios) -> (antes, despues)       cambia solo los campos que llegan (en el sitio)
    borrar(conn, tercero_id) -> nombre                            solo si no tiene movimientos ni documentos (CL3)
    datos_del_reporte(conn, tercero) / completar_desde_reporte(conn, tercero_id)
        teléfono y documento del remitente en los reportes de Certipostal ya cargados (por las guías del cliente o
        por el nombre); completar solo llena lo que está vacío (F04).
    parecidos(conn) -> grupos de clientes escritos de varias formas (CL2, F01 paso 4)
    unificar(conn, conservar_id, eliminar_ids) -> movimientos que cambiaron de tercero
    unificar_detalle(...) -> {movimientos, documentos, eliminados, eliminados_detalle, copiados}: el que se conserva
        recibe el teléfono, el documento, el correo, la dirección y las notas que le falten; si ya tenía uno
        distinto, el otro queda en sus notas («Otro teléfono: …») (SER-16: nada se pierde), y lo hecho al depurar la
        cartera a nombre de los otros (para poder deshacerlo).
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from datetime import date
from difflib import SequenceMatcher

from ..db import escalar, fila, filas
from ..util import ErrorValidacion, hoy_local, limpiar_texto, normalizar_nombre
from .abonos import SALDO
from .buscar import guias_exactas
from .cartera import PENDIENTE

TIPOS = ("cliente", "proveedor", "empleado", "otro")
LIMITE_BUSQUEDA = 15
LARGO_BUSQUEDA = 100
POR_PAGINA = 50
FILTROS = ("todos", "deben", "sin_telefono")
ORDENES = {
    "nombre": "t.nombre_norm",
    "deuda": "deuda DESC, t.nombre_norm",
    "movimientos": "movimientos DESC, t.nombre_norm",
    "ultimo": "ultimo IS NULL, ultimo DESC, t.nombre_norm",
}
CAMPOS = ("nombre", "tipo", "documento", "telefono", "correo", "direccion", "notas")
LARGOS = {"nombre": 120, "documento": 30, "telefono": 40, "correo": 120, "direccion": 200, "notas": 1000}
COPIABLES = ("documento", "telefono", "correo", "direccion")
_OTRO = {"documento": "Otro documento", "telefono": "Otro teléfono", "correo": "Otro correo", "direccion": "Otra dirección"}
_CORREO = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def validar_tipo(tipo: str | None) -> str:
    if tipo not in TIPOS:
        raise ErrorValidacion("Tipo de persona no válido: use cliente, proveedor, empleado u otro.")
    return tipo


def tipo_para_movimiento(tipo_movimiento: str | None) -> str:
    """Tipo con que se crea el tercero de un movimiento nuevo: el de una venta, cliente; el de un gasto (a quien se le
    pago), proveedor; el de una transferencia, otro."""
    return {"ingreso": "cliente", "egreso": "proveedor"}.get(tipo_movimiento or "", "otro")


def obtener_o_crear(conn: sqlite3.Connection, nombre: str | None, tipo: str = "cliente",
                    cache: dict | None = None) -> int | None:
    """Id del tercero con ese nombre (comparando sin tildes ni titulos); lo crea con `tipo` si no existe. Uno que ya
    existe conserva su tipo. ErrorValidacion si el tipo no es uno de TIPOS."""
    validar_tipo(tipo)
    limpio = limpiar_texto(nombre)
    norm = normalizar_nombre(limpio)
    if not norm:
        return None
    if cache is not None and norm in cache:
        return cache[norm]
    row = conn.execute("SELECT id FROM terceros WHERE nombre_norm = ?", (norm,)).fetchone()
    if row:
        tid = row["id"]
    else:
        tid = conn.execute(
            "INSERT INTO terceros(nombre, nombre_norm, tipo) VALUES (?, ?, ?)",
            (limpio.upper() if limpio.islower() else limpio, norm, tipo),
        ).lastrowid
    if cache is not None:
        cache[norm] = tid
    return tid


def _escapar(texto: str) -> str:
    """Para LIKE ... ESCAPE '\\': lo que la persona escribe nunca hace de comodin."""
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def buscar(conn: sqlite3.Connection, q: str | None, hoy: str | None = None, tipo: str | None = None,
           limite: int = LIMITE_BUSQUEDA) -> list[dict]:
    """Terceros cuyo nombre (sin tildes ni titulos) o documento contienen `q` (2 letras o mas), primero el nombre
    exacto, luego los que empiezan asi y despues por nombre; con lo que deben (ver el comentario del modulo)."""
    texto = (q or "").strip()[:LARGO_BUSQUEDA]
    if tipo:
        validar_tipo(tipo)
    if len(texto) < 2:
        return []
    nombre = normalizar_nombre(texto) or texto.upper()
    cond = "(t.nombre_norm LIKE ? ESCAPE '\\' OR t.documento LIKE ? ESCAPE '\\')"
    params: list = [f"%{_escapar(nombre)}%", f"%{_escapar(texto)}%"]
    if tipo:
        cond += " AND t.tipo = ?"
        params.append(tipo)
    encontrados = filas(conn, f"""
        SELECT t.id, t.nombre, t.tipo, t.documento, t.telefono FROM terceros t WHERE {cond}
        ORDER BY (t.nombre_norm = ?) DESC, (t.nombre_norm LIKE ? ESCAPE '\\') DESC, t.nombre LIMIT ?""",
                        params + [nombre, f"{_escapar(nombre)}%", max(1, min(int(limite), 50))])
    if not encontrados:
        return []
    ids = [t["id"] for t in encontrados]
    deudas = {d["tercero_id"]: d for d in filas(conn, f"""
        SELECT m.tercero_id, SUM({SALDO}) AS valor, COUNT(*) AS n, MIN(m.fecha) AS desde FROM movimientos m
        WHERE m.tercero_id IN ({", ".join("?" * len(ids))}) AND {PENDIENTE} GROUP BY m.tercero_id""", ids)}
    dia = date.fromisoformat(hoy or hoy_local())
    for t in encontrados:
        d = deudas.get(t["id"])
        t["pendiente"] = d["valor"] if d else 0
        t["n_pendientes"] = d["n"] if d else 0
        t["dias_mas_antiguo"] = max(0, (dia - date.fromisoformat(d["desde"][:10])).days) if d else None
    return encontrados


# ---------------------------------------------------------------------------------------------------------------------
# Lista y ficha (Clientes)
# ---------------------------------------------------------------------------------------------------------------------
_SQL_LISTA = f"""
    SELECT t.id, t.nombre, t.tipo, t.documento, t.telefono, t.correo, t.direccion, t.notas, t.creado_en,
           COALESCE(mv.n, 0) AS movimientos, mv.ultimo, COALESCE(d.valor, 0) AS deuda, COALESCE(d.n, 0) AS creditos,
           d.desde AS debe_desde, COALESCE(sp.n, 0) AS documentos
    FROM terceros t
    LEFT JOIN (SELECT tercero_id, COUNT(*) AS n, MAX(substr(fecha, 1, 10)) AS ultimo FROM movimientos
               WHERE anulado = 0 AND tercero_id IS NOT NULL GROUP BY tercero_id) mv ON mv.tercero_id = t.id
    LEFT JOIN (SELECT m.tercero_id, SUM({SALDO}) AS valor, COUNT(*) AS n, MIN(substr(m.fecha, 1, 10)) AS desde
               FROM movimientos m WHERE {PENDIENTE} AND m.tercero_id IS NOT NULL GROUP BY m.tercero_id) d
           ON d.tercero_id = t.id
    LEFT JOIN (SELECT tercero_id, COUNT(*) AS n FROM adjuntos WHERE tercero_id IS NOT NULL AND borrado_en IS NULL
               GROUP BY tercero_id) sp ON sp.tercero_id = t.id"""


def listar(conn: sqlite3.Connection, q: str | None = "", filtro: str = "todos", tipo: str | None = None,
           orden: str = "nombre", pagina: int = 1, por_pagina: int = POR_PAGINA, con_saldos: bool = True) -> dict:
    """Clientes que contienen `q` en el nombre (sin tildes ni títulos), el documento o el teléfono, y los que tienen un
    movimiento con esa guía (escrita o leída con la pistola, también por el código de barras del reporte). filtro:
    todos, deben (solo los que deben) o sin_telefono. Devuelve {filas, n, pagina, paginas, por_pagina, conteos {todos,
    deben, sin_telefono}, q, filtro, orden, por_guia [ids que salieron por la guía]}; cada fila trae también
    `documentos` (soportes guardados, CL5). Sin con_saldos: deuda/creditos en null, sin filtro «deben» ni orden por
    deuda."""
    texto = (q or "").strip()[:LARGO_BUSQUEDA]
    filtro = filtro if filtro in FILTROS else "todos"
    orden = orden if orden in ORDENES else "nombre"
    if not con_saldos:
        filtro = "todos" if filtro == "deben" else filtro
        orden = "nombre" if orden == "deuda" else orden
    if tipo:
        validar_tipo(tipo)
    cond, params, por_guia = ["1 = 1"], {}, []
    if texto:
        guias = guias_exactas(conn, texto)
        if guias:
            por_guia = [r[0] for r in conn.execute(
                f"SELECT DISTINCT tercero_id FROM movimientos WHERE guia IN ({', '.join('?' * len(guias))}) "
                "AND tercero_id IS NOT NULL ORDER BY tercero_id", guias)]
        de_guia = f" OR t.id IN ({', '.join(str(int(i)) for i in por_guia)})" if por_guia else ""
        cond.append("(t.nombre_norm LIKE :q ESCAPE '\\' OR t.documento LIKE :qd ESCAPE '\\' "
                    f"OR t.telefono LIKE :qd ESCAPE '\\'{de_guia})")
        params.update(q=f"%{_escapar(normalizar_nombre(texto) or texto.upper())}%", qd=f"%{_escapar(texto)}%")
    if tipo:
        cond.append("t.tipo = :tipo")
        params["tipo"] = tipo
    donde = " AND ".join(cond)
    conteos = fila(conn, f"""
        SELECT COUNT(*) AS todos, SUM(CASE WHEN x.deuda > 0 THEN 1 ELSE 0 END) AS deben,
               SUM(CASE WHEN COALESCE(TRIM(x.telefono), '') = '' THEN 1 ELSE 0 END) AS sin_telefono
        FROM ({_SQL_LISTA} WHERE {donde}) x""", params)
    conteos = {k: int(conteos[k] or 0) for k in ("todos", "deben", "sin_telefono")}
    if not con_saldos:
        conteos["deben"] = None
    extra = {"todos": "", "deben": " AND COALESCE(d.valor, 0) > 0",
             "sin_telefono": " AND COALESCE(TRIM(t.telefono), '') = ''"}[filtro]
    n = conteos[filtro] if conteos[filtro] is not None else conteos["todos"]
    por_pagina = max(10, min(int(por_pagina or POR_PAGINA), 200))
    paginas = max(1, math.ceil(n / por_pagina))
    pagina = max(1, min(int(pagina or 1), paginas))
    lista = filas(conn, f"{_SQL_LISTA} WHERE {donde}{extra} ORDER BY {ORDENES[orden]} LIMIT :lim OFFSET :off",
                  {**params, "lim": por_pagina, "off": (pagina - 1) * por_pagina})
    if not con_saldos:
        for t in lista:
            t["deuda"] = t["creditos"] = t["debe_desde"] = None
    return {"filas": lista, "n": n, "pagina": pagina, "paginas": paginas, "por_pagina": por_pagina,
            "conteos": conteos, "q": texto, "filtro": filtro, "orden": orden, "con_saldos": con_saldos,
            "por_guia": por_guia}


def ficha(conn: sqlite3.Connection, tercero_id: int, con_movimientos: bool = True, hoy: str | None = None) -> dict | None:
    """Todo lo de un cliente para su panel. `ultimos` (los 8 movimientos más recientes) solo con con_movimientos (el
    cajero sin la casilla «movimientos» no ve movimientos de otros días)."""
    t = fila(conn, "SELECT * FROM terceros WHERE id = ?", (tercero_id,))
    if not t:
        return None
    hoy = hoy or hoy_local()
    mov = fila(conn, """SELECT COUNT(*) AS n, MAX(substr(fecha, 1, 10)) AS ultimo,
                               SUM(CASE WHEN anulado = 1 THEN 1 ELSE 0 END) AS anulados
                        FROM movimientos WHERE tercero_id = ?""", (tercero_id,))
    deuda = fila(conn, f"""SELECT COUNT(*) AS creditos, COALESCE(SUM({SALDO}), 0) AS valor,
                                  MIN(substr(m.fecha, 1, 10)) AS desde
                           FROM movimientos m WHERE m.tercero_id = ? AND {PENDIENTE}""", (tercero_id,))
    deuda["dias_mas_antiguo"] = (max(0, (date.fromisoformat(hoy) - date.fromisoformat(deuda["desde"])).days)
                                 if deuda["desde"] else None)
    documentos = escalar(conn, "SELECT COUNT(*) FROM adjuntos WHERE tercero_id = ? AND borrado_en IS NULL",
                         (tercero_id,), 0)
    todos_los_documentos = escalar(conn, "SELECT COUNT(*) FROM adjuntos WHERE tercero_id = ?", (tercero_id,), 0)
    ultimos = None
    if con_movimientos:
        ultimos = filas(conn, """
            SELECT m.id, substr(m.fecha, 1, 10) AS fecha, m.tipo, m.valor, m.es_credito, m.cobrado_en, m.pagado_con_id,
                   m.guia, m.origen, m.anulado, m.descripcion, c.clave AS categoria_clave, c.nombre AS categoria,
                   cu.nombre AS cuenta
            FROM movimientos m LEFT JOIN categorias c ON c.id = m.categoria_id
            LEFT JOIN cuentas cu ON cu.id = m.cuenta_id
            WHERE m.tercero_id = ? ORDER BY m.fecha DESC, m.id DESC LIMIT 8""", (tercero_id,))
    reporte = datos_del_reporte(conn, t)
    propuesta = {k: v for k, v in reporte.items() if v and v != (t.get(k) or "")}
    grupo = next((g for g in parecidos(conn) if any(x["id"] == tercero_id for x in g["clientes"])), None)
    return {"tercero": t, "movimientos": int(mov["n"] or 0) - int(mov["anulados"] or 0), "ultimo": mov["ultimo"],
            "anulados": int(mov["anulados"] or 0), "soportes_quitados": todos_los_documentos - documentos,
            "deuda": deuda, "documentos": documentos, "ultimos": ultimos,
            "del_reporte": propuesta or None,
            "parecidos": [x for x in grupo["clientes"] if x["id"] != tercero_id] if grupo else [],
            "borrable": not mov["n"] and not todos_los_documentos}


# ---------------------------------------------------------------------------------------------------------------------
# Cambiar, borrar y completar
# ---------------------------------------------------------------------------------------------------------------------
def limpiar_campos(datos: dict, parcial: bool = False) -> dict:
    """Valida los campos que llegan (todos, o solo los presentes si `parcial`). ErrorValidacion con la frase."""
    salida = {}
    for campo in CAMPOS:
        if parcial and campo not in datos:
            continue
        valor = limpiar_texto(datos.get(campo))
        if campo == "nombre":
            if not normalizar_nombre(valor):
                raise ErrorValidacion("Escriba el nombre.")
        elif campo == "tipo":
            valor = validar_tipo(valor or "cliente")
        elif valor and campo == "correo" and not _CORREO.fullmatch(valor):
            raise ErrorValidacion("Escriba un correo válido, por ejemplo nombre@dominio.com.")
        if valor and len(valor) > LARGOS.get(campo, 1000):
            raise ErrorValidacion(f"El texto es muy largo (máximo {LARGOS[campo]} caracteres).")
        salida[campo] = valor
    if "nombre" in salida:
        salida["nombre_norm"] = normalizar_nombre(salida["nombre"])
    return salida


def cambiar(conn: sqlite3.Connection, tercero_id: int, cambios: dict) -> tuple[dict, dict] | None:
    """Cambia los campos que llegan (p. ej. solo el teléfono). (antes, después) o None si no existe. IntegrityError si
    el nombre queda igual al de otro cliente (la ruta lo dice con «Unificar»)."""
    antes = fila(conn, "SELECT * FROM terceros WHERE id = ?", (tercero_id,))
    if not antes:
        return None
    v = limpiar_campos(cambios, parcial=True)
    if v:
        sets = ", ".join(f"{k} = :{k}" for k in v)
        conn.execute(f"UPDATE terceros SET {sets} WHERE id = :id", {**v, "id": tercero_id})
    return antes, fila(conn, "SELECT * FROM terceros WHERE id = ?", (tercero_id,))


def diferencias(antes: dict, despues: dict) -> dict:
    return {k: [antes.get(k), despues.get(k)] for k in CAMPOS if (antes.get(k) or None) != (despues.get(k) or None)}


def borrar(conn: sqlite3.Connection, tercero_id: int) -> str | None:
    """Borra un cliente sin movimientos (ni anulados) y sin documentos guardados. Devuelve su nombre (None si no
    existe); ErrorValidacion si tiene algo."""
    t = fila(conn, "SELECT id, nombre FROM terceros WHERE id = ?", (tercero_id,))
    if not t:
        return None
    n = escalar(conn, "SELECT COUNT(*) FROM movimientos WHERE tercero_id = ?", (tercero_id,), 0)
    if n:
        cuantos = "1 movimiento" if n == 1 else f"{n:,} movimientos".replace(",", ".")
        raise ErrorValidacion(f"{t['nombre']} tiene {cuantos}: no se puede borrar. Si está repetido, use «Unificar».")
    docs = escalar(conn, "SELECT COUNT(*) FROM adjuntos WHERE tercero_id = ?", (tercero_id,), 0)
    if docs:
        vivos = escalar(conn, "SELECT COUNT(*) FROM adjuntos WHERE tercero_id = ? AND borrado_en IS NULL",
                        (tercero_id,), 0)
        if not vivos:      # los quitados siguen en la papelera y apuntan a este cliente
            raise ErrorValidacion(f"{t['nombre']} tiene soportes quitados, que se guardan en la papelera de la carpeta "
                                  "de datos: no se puede borrar.")
        cuantos = "1 soporte guardado" if vivos == 1 else f"{vivos} soportes guardados"
        raise ErrorValidacion(f"{t['nombre']} tiene {cuantos}: no se puede borrar.")
    conn.execute("DELETE FROM terceros WHERE id = ?", (tercero_id,))
    return t["nombre"]


def _texto(v) -> str:
    return (str(v).strip() if v is not None else "")


def _comparable(v: str) -> str:
    """«315 999 8877» y «3159998877», «59.812.345» y «59812345»: el mismo dato escrito de otra forma."""
    return re.sub(r"[\W_]+", "", v).casefold()


def datos_del_reporte(conn: sqlite3.Connection, tercero: dict) -> dict:
    """{telefono, documento} del remitente en los reportes de Certipostal: primero por las guías de este cliente
    (si el remitente se parece a su nombre), luego por el nombre. Lo más reciente gana; vacío si no hay."""
    norm = tercero.get("nombre_norm") or normalizar_nombre(tercero.get("nombre"))
    salida = {"telefono": None, "documento": None}
    if not norm:
        return salida
    candidatos = filas(conn, """
        SELECT g.remitente, g.remitente_tel, g.remitente_doc, COALESCE(g.fecha, g.actualizado_en) AS cuando, 1 AS por_guia
        FROM movimientos m JOIN guias_plataforma g ON g.guia = m.guia
        WHERE m.tercero_id = ? AND (COALESCE(TRIM(g.remitente_tel), '') <> '' OR COALESCE(TRIM(g.remitente_doc), '') <> '')
        UNION ALL
        SELECT g.remitente, g.remitente_tel, g.remitente_doc, COALESCE(g.fecha, g.actualizado_en) AS cuando, 0 AS por_guia
        FROM guias_plataforma g
        WHERE (COALESCE(TRIM(g.remitente_tel), '') <> '' OR COALESCE(TRIM(g.remitente_doc), '') <> '')
          AND g.remitente IS NOT NULL""", (tercero["id"],))
    validos = []
    for c in candidatos:
        rn = normalizar_nombre(c["remitente"])
        if not rn:
            continue
        if rn == norm or (c["por_guia"] and similares(rn, norm)):
            validos.append(c)
    validos.sort(key=lambda c: (_texto(c["cuando"]), c["por_guia"]), reverse=True)
    for c in validos:
        if not salida["telefono"] and _texto(c["remitente_tel"]):
            salida["telefono"] = _texto(c["remitente_tel"])
        if not salida["documento"] and _texto(c["remitente_doc"]):
            salida["documento"] = _texto(c["remitente_doc"])
    return salida


def completar_desde_reporte(conn: sqlite3.Connection, tercero_id: int) -> dict | None:
    """Llena el teléfono y el documento vacíos con lo del reporte de Certipostal. {encontrado, copiados {campo: valor},
    distintos {campo: valor del reporte}, tercero}. None si el cliente no existe."""
    t = fila(conn, "SELECT * FROM terceros WHERE id = ?", (tercero_id,))
    if not t:
        return None
    rep = datos_del_reporte(conn, t)
    copiados = {k: v for k, v in rep.items() if v and not _texto(t.get(k))}
    distintos = {k: v for k, v in rep.items() if v and _texto(t.get(k)) and _texto(t.get(k)) != v}
    if copiados:
        sets = ", ".join(f"{k} = :{k}" for k in copiados)
        conn.execute(f"UPDATE terceros SET {sets} WHERE id = :id", {**copiados, "id": tercero_id})
    return {"encontrado": any(rep.values()), "copiados": copiados, "distintos": distintos,
            "tercero": fila(conn, "SELECT * FROM terceros WHERE id = ?", (tercero_id,))}


# ---------------------------------------------------------------------------------------------------------------------
# Parecidos y unificar
# ---------------------------------------------------------------------------------------------------------------------
def _palabra_igual(a: str, b: str) -> bool:
    if a == b:
        return True
    if len(a) >= 4 and len(b) >= 4 and (a.startswith(b) or b.startswith(a)):
        return True
    return len(a) >= 5 and len(b) >= 5 and SequenceMatcher(None, a, b).ratio() >= 0.8


def similares(x: str, y: str) -> bool:
    """Dos nombres ya normalizados (normalizar_nombre) que parecen el mismo cliente: casi iguales letra por letra
    («TIENDA MUESTRA» y «TIENDAMUESTRA», «FERRETERIA» y «FERETERIA»), o todas las palabras del más corto (dos o más) están en el otro
    («LUIS PEREZ» y «LUIS PEREZ RUIZ M», «ACME SERVE» y «ACME SERVICE MONTANA SAS»)."""
    if not x or not y or x == y:
        return bool(x) and x == y
    if SequenceMatcher(None, x, y).ratio() >= 0.85:
        return True
    a, b = x.split(), y.split()
    if len(a) > len(b):
        a, b = b, a
    return len(a) >= 2 and all(any(_palabra_igual(p, q) for q in b) for p in a)


def parecidos(conn: sqlite3.Connection) -> list[dict]:
    """Grupos de clientes que parecen el mismo escrito de varias formas: [{clientes: [{id, nombre, tipo, documento,
    telefono, movimientos, deuda}] (primero el de más movimientos), conservar_id, deuda, movimientos}], los de más
    deuda primero. Dos con documentos distintos no se juntan."""
    ts = filas(conn, f"""
        SELECT t.id, t.nombre, t.nombre_norm, t.tipo, t.documento, t.telefono,
               (SELECT COUNT(*) FROM movimientos m WHERE m.tercero_id = t.id AND m.anulado = 0) AS movimientos,
               (SELECT COALESCE(SUM({SALDO}), 0) FROM movimientos m WHERE m.tercero_id = t.id AND {PENDIENTE}) AS deuda
        FROM terceros t""")
    por_clave: dict[str, set[int]] = {}
    for i, t in enumerate(ts):
        for palabra in (t["nombre_norm"] or "").split():
            por_clave.setdefault(palabra[:3], set()).add(i)
    padre = list(range(len(ts)))

    def raiz(i: int) -> int:
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    vistos = set()
    for grupo in por_clave.values():
        orden = sorted(grupo)
        for a_i, i in enumerate(orden):
            for j in orden[a_i + 1:]:
                if (i, j) in vistos:
                    continue
                vistos.add((i, j))
                a, b = ts[i], ts[j]
                da, db_ = _texto(a["documento"]), _texto(b["documento"])
                if da and db_ and da != db_:
                    continue
                if similares(a["nombre_norm"], b["nombre_norm"]):
                    padre[raiz(i)] = raiz(j)
    grupos: dict[int, list[dict]] = {}
    for i, t in enumerate(ts):
        grupos.setdefault(raiz(i), []).append(t)
    salida = []
    for miembros in grupos.values():
        if len(miembros) < 2:
            continue
        miembros.sort(key=lambda t: (-t["movimientos"], -t["deuda"], t["nombre_norm"]))
        for m in miembros:
            m.pop("nombre_norm", None)
        salida.append({"clientes": miembros, "conservar_id": miembros[0]["id"],
                       "deuda": sum(m["deuda"] for m in miembros), "movimientos": sum(m["movimientos"] for m in miembros)})
    salida.sort(key=lambda g: (-g["deuda"], -g["movimientos"], g["clientes"][0]["nombre"]))
    return salida


def _pasar_lotes(conn: sqlite3.Connection, de_id: int, a_id: int) -> None:
    """Lo hecho al depurar la cartera (cartera_lotes) a nombre del que se elimina pasa al que se conserva: «Lo hecho»
    lo sigue nombrando y «Deshacer» de una asignación encuentra sus guías, que ya pasaron a ese cliente."""
    if not escalar(conn, "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'cartera_lotes'"):
        return
    for l in filas(conn, "SELECT lote, resumen FROM cartera_lotes WHERE resumen LIKE '%tercero_id%'"):
        try:
            datos = json.loads(l["resumen"] or "{}")
        except ValueError:
            continue
        if isinstance(datos, dict) and datos.get("tercero_id") == de_id:
            datos["tercero_id"] = a_id
            conn.execute("UPDATE cartera_lotes SET resumen = ? WHERE lote = ?",
                         (json.dumps(datos, ensure_ascii=False), l["lote"]))


def unificar_detalle(conn: sqlite3.Connection, conservar_id: int, eliminar_ids: list[int]) -> dict:
    """Une varios terceros en uno (el mismo cliente escrito de varias formas). Al que se conserva se le copian los
    datos que le falten, los distintos quedan en sus notas (SER-16) y pasa a su nombre lo hecho al depurar la
    cartera. {movimientos, documentos,
    eliminados [nombres], eliminados_detalle [{id, nombre}] (para la bitácora), copiados {campo: valor}}."""
    conservar = fila(conn, "SELECT * FROM terceros WHERE id = ?", (conservar_id,))
    salida = {"movimientos": 0, "documentos": 0, "eliminados": [], "eliminados_detalle": [], "copiados": {}}
    if not conservar:
        return salida
    notas = _texto(conservar.get("notas"))
    for tid in dict.fromkeys(int(i) for i in eliminar_ids or []):
        if tid == conservar_id:
            continue
        t = fila(conn, "SELECT * FROM terceros WHERE id = ?", (tid,))
        if not t:
            continue
        extras = []
        for campo in COPIABLES:
            suyo, otro = _texto(conservar.get(campo)), _texto(t.get(campo))
            if not otro:
                continue
            if not suyo:
                conservar[campo] = otro
                salida["copiados"][campo] = otro
            elif _comparable(otro) != _comparable(suyo) and otro not in notas:
                extras.append(f"{_OTRO[campo]}: {otro}")       # dos teléfonos distintos: el otro queda en las notas
        for extra in ([_texto(t.get("notas"))] if _texto(t.get("notas")) else []) + extras:
            if extra not in notas:
                notas = " · ".join(x for x in (notas, extra) if x)[:LARGOS["notas"]]
                salida["copiados"]["notas"] = notas
        salida["movimientos"] += conn.execute("UPDATE movimientos SET tercero_id = ? WHERE tercero_id = ?",
                                              (conservar_id, tid)).rowcount
        salida["documentos"] += conn.execute("UPDATE adjuntos SET tercero_id = ? WHERE tercero_id = ?",
                                             (conservar_id, tid)).rowcount
        _pasar_lotes(conn, tid, conservar_id)
        conn.execute("DELETE FROM terceros WHERE id = ?", (tid,))
        salida["eliminados"].append(t["nombre"])
        salida["eliminados_detalle"].append({"id": tid, "nombre": t["nombre"]})
    if salida["copiados"]:
        conn.execute("""UPDATE terceros SET documento = ?, telefono = ?, correo = ?, direccion = ?, notas = ?
                        WHERE id = ?""", (conservar.get("documento"), conservar.get("telefono"), conservar.get("correo"),
                                          conservar.get("direccion"), notas or None, conservar_id))
    return salida


def unificar(conn: sqlite3.Connection, conservar_id: int, eliminar_ids: list[int]) -> int:
    """Une varios terceros en uno (p. ej. el mismo cliente escrito de varias formas). Devuelve los movimientos que
    cambiaron de tercero. Ver unificar_detalle."""
    return unificar_detalle(conn, conservar_id, eliminar_ids)["movimientos"]
