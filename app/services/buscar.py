"""Busqueda global (F08) de la barra superior y condicion de texto del filtro de Movimientos (SER-07).

buscar(conn, q, usuario, limite=8) -> {q, movimientos, clientes, guias, dias, ver_todos} (forma en app/web/buscar.py).

Que encuentra un texto (siempre sin tildes, eñes ni mayusculas):
- movimientos: guia exacta (tambien por el codigo de barras del reporte de Certipostal, codigo_impresion) y parecida
  (la que contiene lo escrito, desde 4 caracteres), descripcion, destino y destinatario, cliente (nombre normalizado),
  comprobante, orden y valor exacto («15000», «15.000», «$ 15.000»). Anulados incluidos (marcados). Primero las de guia
  exacta; luego, lo mas reciente.
- clientes: nombre (sin tildes ni titulos), documento o telefono; con lo que deben.
- guias: reporte de Certipostal por guia (exacta y parecida), codigo de barras u orden; `registrada` = hay una venta
  vigente con esa guia.
- dias: una fecha escrita («14/07/2025», «14-07-25», «2025-07-14», «14 jul», «14 de julio de 2025», «hoy», «ayer»,
  «antier») da ese dia (sin año: el ultimo que ya paso) y no se buscan movimientos por texto.
El cajero sin la casilla «movimientos» (F15) solo encuentra movimientos de hoy y los que registro el mismo, y no
recibe `ver_todos` (null): ese enlace lleva a Movimientos, una pantalla que el no puede abrir.

condicion_movimientos(conn, q) es la misma comparacion que usa GET /api/movimientos?q=...: lo que encuentra el
buscador es lo que muestra Movimientos con ese texto.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta
from urllib.parse import quote

from .. import claves_config, db
from ..util import fecha_larga, hoy_local, normalizar_guia, normalizar_nombre, texto_comparable
from .abonos import SALDO
from .cartera import PENDIENTE

LIMITE_MAXIMO = 50
VALOR_MAXIMO = 10 ** 12
LARGO_MAXIMO = 100                       # lo que se busca de mas se corta

_HAY_TEXTO = "(m.descripcion IS NOT NULL OR m.destino IS NOT NULL OR m.destinatario IS NOT NULL)"
# char(31) separa los campos: lo buscado nunca lo trae, asi que no se encuentra «medio en uno y medio en otro»
_TEXTO_MOV = ("sin_tildes(COALESCE(m.descripcion, '') || char(31) || COALESCE(m.destino, '') || char(31) || "
              "COALESCE(m.destinatario, ''))")
_LIKE = "LIKE ? ESCAPE '\\'"
_GUIA = re.compile(r"[0-9A-Z][0-9A-Z\-]{2,59}")
_DINERO = re.compile(r"\$?\s*(\d{1,3}(?:[.,]\d{3})+|\d+)")
_VENTA_VIGENTE = ("m.tipo = 'ingreso' AND m.anulado = 0 AND COALESCE(m.categoria_id, 0) NOT IN "
                  "(SELECT id FROM categorias WHERE clave = 'recaudo')")


def _escapar(texto: str) -> str:
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _contiene(texto: str) -> str:
    return f"%{_escapar(texto)}%"


def guia_escrita(q: str) -> str | None:
    """Lo escrito como numero de guia (mayusculas, sin espacios) si lo parece (letras o cifras, con alguna cifra)."""
    g = normalizar_guia(q)
    if g and _GUIA.fullmatch(g) and any(c.isdigit() for c in g):
        return g
    return None


def valor_escrito(q: str) -> int | None:
    """«15000», «15.000», «$ 15.000» -> 15000; si no es un valor en pesos, None."""
    m = _DINERO.fullmatch((q or "").strip())
    if not m:
        return None
    n = int(re.sub(r"[.,]", "", m.group(1)))
    return n if 0 < n <= VALOR_MAXIMO else None


# ---------------------------------------------------------------------------------------------------------------------
# Fechas escritas
# ---------------------------------------------------------------------------------------------------------------------
_MESES = {"ene": 1, "enero": 1, "feb": 2, "febrero": 2, "mar": 3, "marzo": 3, "abr": 4, "abril": 4, "may": 5,
          "mayo": 5, "jun": 6, "junio": 6, "jul": 7, "julio": 7, "ago": 8, "agosto": 8, "sep": 9, "sept": 9,
          "set": 9, "septiembre": 9, "setiembre": 9, "oct": 10, "octubre": 10, "nov": 11, "noviembre": 11,
          "dic": 12, "diciembre": 12}
_RELATIVOS = {"hoy": 0, "ayer": 1, "antier": 2, "anteayer": 2, "antes de ayer": 2}
_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_NUMERICA = re.compile(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}|\d{2}))?")
_EN_LETRAS = re.compile(r"(\d{1,2}) (?:de )?([a-z]+)\.?(?: (?:de |del )?(\d{4}))?")


def interpretar_fecha(q: str, hoy: date | None = None) -> str | None:
    """'AAAA-MM-DD' si lo escrito es una fecha (ver el comentario del modulo); si no, None."""
    hoy = hoy or date.today()
    t = re.sub(r"\s+", " ", texto_comparable(q or "").strip()).rstrip(".")
    if t in _RELATIVOS:
        return (hoy - timedelta(days=_RELATIVOS[t])).isoformat()
    anio = None
    if m := _ISO.fullmatch(t):
        anio, mes, dia = int(m.group(1)), int(m.group(2)), int(m.group(3))
    elif m := _NUMERICA.fullmatch(t):
        dia, mes = int(m.group(1)), int(m.group(2))
        if m.group(3):
            anio = int(m.group(3)) + (2000 if len(m.group(3)) == 2 else 0)
    elif (m := _EN_LETRAS.fullmatch(t)) and m.group(2) in _MESES:
        dia, mes = int(m.group(1)), _MESES[m.group(2)]
        anio = int(m.group(3)) if m.group(3) else None
    else:
        return None
    try:
        if anio is None:
            d = date(hoy.year, mes, dia)
            if d > hoy:                                   # sin año: el ultimo que ya paso
                d = date(hoy.year - 1, mes, dia)
        else:
            d = date(anio, mes, dia)
    except ValueError:
        return None
    return d.isoformat() if 2000 <= d.year <= 2099 else None


# ---------------------------------------------------------------------------------------------------------------------
# Movimientos
# ---------------------------------------------------------------------------------------------------------------------
def guias_exactas(conn: sqlite3.Connection, q: str) -> list[str]:
    """La guia escrita y, si es el codigo de barras de una guia del reporte, esa guia."""
    g = guia_escrita(q)
    if not g:
        return []
    guias = [g]
    for (otra,) in conn.execute("SELECT guia FROM guias_plataforma WHERE codigo_impresion = ? AND guia <> ?", (g, g)):
        if otra not in guias:
            guias.append(otra)
    return guias


def condicion_movimientos(conn: sqlite3.Connection, q: str | None) -> tuple[str, list] | None:
    """Condicion SQL para movimientos `m` con LEFT JOIN terceros `t` (la de GET /api/movimientos?q= y la del
    buscador) y sus parametros; None si no hay texto."""
    texto = (q or "").strip()[:LARGO_MAXIMO]
    if not texto:
        return None
    patron = _contiene(texto_comparable(texto))
    partes: list[tuple[str, list]] = []
    exactas = guias_exactas(conn, texto)
    if exactas:
        partes.append((f"m.guia IN ({','.join('?' * len(exactas))})", exactas))
    g = guia_escrita(texto)
    if g and len(g) >= 4:
        partes.append((f"m.guia {_LIKE}", [_contiene(g)]))
    partes.append((f"({_HAY_TEXTO} AND {_TEXTO_MOV} {_LIKE})", [patron]))
    nombre = normalizar_nombre(texto)
    if nombre:
        partes.append((f"t.nombre_norm {_LIKE}", [_contiene(nombre)]))
    partes.append((f"m.comprobante {_LIKE}", [patron]))
    partes.append((f"m.orden {_LIKE}", [patron]))
    valor = valor_escrito(texto)
    if valor is not None:
        partes.append(("m.valor = ?", [valor]))
    return "(" + " OR ".join(sql for sql, _ in partes) + ")", [p for _, ps in partes for p in ps]


def etiqueta(m: dict) -> str:
    """Nombre del tipo de movimiento como lo dice la oficina (igual que etiquetaTipo() de app.js)."""
    if m.get("es_credito"):
        return "Crédito pagado" if m.get("cobrado_en") else "Crédito"
    clave = m.get("categoria_clave") or ""
    if m.get("tipo") == "ingreso":
        return "Pago de crédito" if clave == "recaudo" else "Ingreso" if clave == "otros_ingresos" else "Venta"
    if m.get("tipo") == "egreso":
        return "Entrega" if clave == "propietaria" else "Gasto"
    if m.get("tipo") == "transferencia":
        return "Traslado"
    return m.get("tipo") or ""


def restriccion_cajero(conn: sqlite3.Connection, usuario: dict | None,
                       hoy: str | None = None) -> tuple[str, list] | None:
    """F15: sin la casilla «movimientos», el cajero ve solo los movimientos de hoy y los suyos."""
    if not usuario or usuario.get("rol") == "admin":
        return None
    if claves_config.leer_permisos(conn).get("movimientos", True):
        return None
    return "(m.fecha = ? OR m.creado_por = ?)", [hoy or hoy_local(), usuario.get("id")]


def _movimientos(conn, texto, restriccion, limite) -> tuple[list[dict], int]:
    cond = condicion_movimientos(conn, texto)
    if cond is None:
        return [], 0
    where, params = cond
    if restriccion:
        where += " AND " + restriccion[0]
        params = params + restriccion[1]
    exactas = guias_exactas(conn, texto)
    orden = "m.fecha DESC, m.id DESC"
    orden_params: list = []
    if exactas:
        orden = f"(m.guia IN ({','.join('?' * len(exactas))})) DESC, " + orden
        orden_params = exactas
    filas = db.filas(conn, f"""
        SELECT m.id, m.fecha, m.tipo, m.es_credito, m.cobrado_en, m.guia, m.descripcion, m.valor, m.anulado,
               k.clave AS categoria_clave, t.nombre AS cliente, COUNT(*) OVER () AS total
        FROM movimientos m
        LEFT JOIN terceros t ON t.id = m.tercero_id
        LEFT JOIN categorias k ON k.id = m.categoria_id
        WHERE {where}
        ORDER BY {orden} LIMIT ?""", params + orden_params + [limite])
    total = filas[0]["total"] if filas else 0
    salida = [{"id": f["id"], "fecha": f["fecha"], "tipo": f["tipo"], "etiqueta": etiqueta(f), "guia": f["guia"],
               "descripcion": f["descripcion"], "cliente": f["cliente"], "valor": f["valor"],
               "anulado": bool(f["anulado"]),
               "credito_pendiente": bool(f["es_credito"] and not f["cobrado_en"] and not f["anulado"]),
               "url": f"/caja/{f['fecha']}?movimiento={f['id']}"} for f in filas]
    return salida, total


def _clientes(conn, texto, limite) -> list[dict]:
    nombre = normalizar_nombre(texto)
    partes, params = [], []
    if nombre:
        partes.append(f"t.nombre_norm {_LIKE}")
        params.append(_contiene(nombre))
    if len(texto) >= 3:
        partes += [f"t.documento {_LIKE}", f"t.telefono {_LIKE}"]
        params += [_contiene(texto)] * 2
    if not partes:
        return []
    filas = db.filas(conn, f"""
        SELECT t.id, t.nombre, COALESCE(p.valor, 0) AS pendiente, COALESCE(p.n, 0) AS n_pendientes
        FROM terceros t
        LEFT JOIN (SELECT m.tercero_id, SUM({SALDO}) AS valor, COUNT(*) AS n FROM movimientos m
                   WHERE {PENDIENTE} AND m.tercero_id IS NOT NULL GROUP BY m.tercero_id) p ON p.tercero_id = t.id
        WHERE t.tipo = 'cliente' AND ({' OR '.join(partes)})
        ORDER BY (t.nombre_norm = ?) DESC, (t.nombre_norm LIKE ? ESCAPE '\\') DESC, pendiente DESC, t.nombre
        LIMIT ?""", params + [nombre or "", f"{_escapar(nombre or '')}%", limite])
    return [{"id": f["id"], "nombre": f["nombre"], "pendiente": f["pendiente"], "n_pendientes": f["n_pendientes"],
             "url": f"/cartera?cliente={f['id']}"} for f in filas]


def _guias(conn, texto, limite) -> list[dict]:
    g = guia_escrita(texto)
    if not g:
        return []
    partes, params = ["gp.guia = ?", "gp.codigo_impresion = ?", "gp.orden = ?"], [g, g, texto]
    if len(g) >= 4:
        partes.append(f"gp.guia {_LIKE}")
        params.append(_contiene(g))
    filas = db.filas(conn, f"""
        SELECT gp.guia, gp.fecha, gp.destino, gp.destinatario, gp.valor,
               EXISTS (SELECT 1 FROM movimientos m WHERE m.guia = gp.guia AND {_VENTA_VIGENTE}) AS registrada
        FROM guias_plataforma gp
        WHERE {' OR '.join(partes)}
        ORDER BY (gp.guia = ? OR gp.codigo_impresion = ?) DESC, gp.fecha DESC, gp.guia
        LIMIT ?""", params + [g, g, limite])
    return [{"guia": f["guia"], "fecha": f["fecha"], "destino": f["destino"], "destinatario": f["destinatario"],
             "valor": f["valor"], "registrada": bool(f["registrada"]), "url": f"/guias?g={quote(f['guia'])}"}
            for f in filas]


def buscar(conn: sqlite3.Connection, q: str | None, usuario: dict | None, limite: int = 8,
           hoy: date | str | None = None) -> dict:
    texto = (q or "").strip()[:LARGO_MAXIMO]
    salida = {"q": texto, "movimientos": [], "clientes": [], "guias": [], "dias": [], "ver_todos": None}
    if len(texto) < 2:
        return salida
    limite = max(1, min(int(limite), LIMITE_MAXIMO))
    hoy = date.fromisoformat(hoy) if isinstance(hoy, str) else (hoy or date.today())
    restriccion = restriccion_cajero(conn, usuario, hoy.isoformat())

    fecha = interpretar_fecha(texto, hoy)
    if fecha:
        where, params = "m.fecha = ?", [fecha]
        if restriccion:
            where += " AND " + restriccion[0]
            params += restriccion[1]
        total = db.escalar(conn, f"SELECT COUNT(*) FROM movimientos m WHERE {where}", params, 0)
        texto_dia = fecha_larga(fecha)
        salida["dias"] = [{"fecha": fecha, "texto": texto_dia[:1].upper() + texto_dia[1:], "url": f"/caja/{fecha}"}]
        if not restriccion:      # el cajero sin «movimientos» no puede abrir Movimientos: sin enlace (ver arriba)
            salida["ver_todos"] = {"url": f"/movimientos?desde={fecha}&hasta={fecha}&estado=todos", "total": total}
        return salida

    salida["movimientos"], total = _movimientos(conn, texto, restriccion, limite)
    salida["clientes"] = _clientes(conn, texto, limite)
    salida["guias"] = _guias(conn, texto, limite)
    if not restriccion:
        salida["ver_todos"] = {"url": f"/movimientos?q={quote(texto, safe='')}&todas=1&estado=todos", "total": total}
    return salida
