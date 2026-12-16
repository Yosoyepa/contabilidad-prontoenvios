"""Buscar guia: pantalla, consulta de una guia (reporte de la plataforma, registros de la caja y soportes) y busqueda
de guias parecidas por numero o por texto (GU3, GU4).

GET /api/guias/{codigo} -> {guia, plataforma | null, movimientos[] (con abonado y, si está anulado, motivo_restaurar:
por qué no se restaura o null), adjuntos[] (con url y es_imagen), estado {clave,
texto, clase, fecha, cliente_id, cliente}}. `estado.clave`: registrada | credito_pendiente | credito_pagado | anulada | solo_reporte |
no_existe. Sin permiso especial: el cajero atiende los reclamos del mostrador.

GET /api/guias?q= -> hasta 30 {guia, fecha, destino, remitente, destinatario, valor, registrada, en_reporte,
cliente}: con un numero, las guias que lo contienen (reporte y caja); con texto, las del reporte por remitente o
destinatario y las de la caja por cliente, destinatario o descripcion (sin tildes ni mayusculas).
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse

from .. import db
from ..services import abonos, buscar
from ..services import movimientos as mv
from ..services.caja import SQL_MOVS
from ..util import fecha_corta, normalizar_guia, normalizar_nombre, texto_comparable
from . import comun
from .adjuntos import adjunto_json
from .deps import get_conn, usuario_actual

router = APIRouter(dependencies=[Depends(usuario_actual)])

LIMITE = 30
ULTIMAS = 8
_VENTA_VIGENTE = ("m.tipo = 'ingreso' AND m.anulado = 0 AND COALESCE(m.categoria_id, 0) NOT IN "
                  "(SELECT id FROM categorias WHERE clave = 'recaudo')")
# Cada registro con `abonado` (lo abonado a un crédito, como la lista del día de la caja): la caja y Buscar guía dicen
# lo que debe un crédito con abonos, que es lo que se registra al cobrarlo
_SQL_MOVS_GUIA = SQL_MOVS.replace("\nFROM movimientos m\n", f",\n       {abonos.ABONADO} AS abonado\nFROM movimientos m\n", 1)


def ultimas_registradas(conn: sqlite3.Connection, usuario: dict | None) -> list[dict]:
    """Las ultimas guias registradas en la caja (pantalla vacia de Buscar guia, GU6). El cajero sin la casilla
    «movimientos» ve solo las de hoy y las suyas (F15)."""
    where, params = f"m.guia IS NOT NULL AND {_VENTA_VIGENTE}", []
    restriccion = buscar.restriccion_cajero(conn, usuario)
    if restriccion:
        where += " AND " + restriccion[0]
        params += restriccion[1]
    return db.filas(conn, f"""SELECT m.guia, m.fecha, m.valor, m.destino, m.es_credito, m.cobrado_en,
                                     t.nombre AS cliente
                              FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id
                              WHERE {where} ORDER BY m.id DESC LIMIT ?""", params + [ULTIMAS])


@router.get("/guias", response_class=HTMLResponse)
def pagina_guias(request: Request, conn: sqlite3.Connection = Depends(get_conn)):
    return comun.pagina(request, "guias", ultimas=ultimas_registradas(conn, getattr(request.state, "usuario", None)))


def _buscar_plataforma(conn: sqlite3.Connection, codigo: str) -> dict | None:
    return db.fila(conn, "SELECT * FROM guias_plataforma WHERE guia = ? OR codigo_impresion = ? LIMIT 1",
                   (codigo, codigo))


def credito_de(movimientos: list[dict]) -> dict | None:
    """La venta a crédito vigente de la guía (None si no hay)."""
    return next((m for m in movimientos if not m["anulado"] and m["tipo"] == "ingreso" and m["es_credito"]
                 and m.get("categoria_clave") != "recaudo"), None)


def estado_de(plataforma: dict | None, movimientos: list[dict], resumen: dict | None = None) -> dict:
    """Estado de la guia en una frase para el mostrador. `resumen`: abonos.resumen_credito del crédito; con abonos
    el estado trae además abonado, saldo y n_pagos (3.3)."""
    vigentes = [m for m in movimientos if not m["anulado"]]
    ventas = [m for m in vigentes if m["tipo"] == "ingreso" and m.get("categoria_clave") != "recaudo"]
    credito = next((m for m in ventas if m["es_credito"]), None)
    salida = {"clave": "no_existe", "texto": "No se encontró", "clase": "estado estado-error", "fecha": None,
              "cliente_id": None, "cliente": None}
    if credito:
        salida.update(cliente_id=credito["tercero_id"] or 0, cliente=credito["tercero"], fecha=credito["fecha"])
        if credito["cobrado_en"]:
            salida.update(clave="credito_pagado", texto=f"A crédito, pagada el {fecha_corta(credito['cobrado_en'])}",
                          clase="estado estado-bien")
        elif resumen and resumen.get("abonado"):
            salida.update(clave="credito_pendiente", texto="A crédito, con abonos", clase="estado estado-alerta",
                          abonado=resumen["abonado"], saldo=resumen["saldo"], n_pagos=resumen.get("n_pagos") or 0)
        else:
            salida.update(clave="credito_pendiente", texto="A crédito, sin pagar", clase="estado estado-alerta")
    elif ventas:
        salida.update(clave="registrada", texto="Registrada en la caja", clase="estado estado-bien",
                      fecha=ventas[0]["fecha"])
    elif vigentes:
        salida.update(clave="registrada", texto="Registrada", clase="estado estado-bien", fecha=vigentes[0]["fecha"])
    elif movimientos:
        salida.update(clave="anulada", texto="Anulada", clase="estado estado-error", fecha=movimientos[-1]["fecha"])
    elif plataforma:
        salida.update(clave="solo_reporte", texto="Solo en el reporte: sin registrar en la caja",
                      clase="estado estado-alerta", fecha=plataforma.get("fecha"))
    return salida


@router.get("/api/guias/{codigo}")
def consultar_guia(codigo: str, conn: sqlite3.Connection = Depends(get_conn)):
    codigo_n = normalizar_guia(codigo)
    if not codigo_n:
        raise HTTPException(status_code=400, detail="Escriba un número de guía.")
    plataforma = _buscar_plataforma(conn, codigo_n)
    guias = {codigo_n}
    if plataforma:
        guias.add(plataforma["guia"])
    marcas = ",".join("?" * len(guias))
    movs = db.filas(conn, _SQL_MOVS_GUIA + f" WHERE m.guia IN ({marcas}) ORDER BY m.fecha, m.id", list(guias))
    for m in movs:
        # «Ver» en vez de «Ver o restaurar» en lo anulado que no se restaura (un pago de créditos, la entrega del cierre)
        m["motivo_restaurar"] = mv.razon_no_restaurable(m) if m["anulado"] else None
    ids = [m["id"] for m in movs]
    adjuntos = []
    if ids:
        # Con url y es_imagen (adjunto_json): la pantalla muestra las miniaturas y abre el visor sin armar rutas
        adjuntos = [adjunto_json(a) for a in db.filas(
            conn, f"""SELECT * FROM adjuntos WHERE movimiento_id IN ({','.join('?' * len(ids))})
                      AND borrado_en IS NULL ORDER BY id""", ids)]
    credito = credito_de(movs)
    resumen = abonos.resumen_credito(conn, credito["id"]) if credito else None
    return {"guia": plataforma["guia"] if plataforma else codigo_n, "plataforma": plataforma,
            "movimientos": movs, "adjuntos": adjuntos, "estado": estado_de(plataforma, movs, resumen)}


def _like(texto: str) -> str:
    return "%" + texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@router.get("/api/guias")
def buscar_guias(q: str = "", conn: sqlite3.Connection = Depends(get_conn)):
    texto = (q or "").strip()[:100]
    if len(texto) < 3:
        return []
    numero = buscar.guia_escrita(texto)
    if numero:
        reporte = db.filas(conn, f"""
            SELECT gp.guia, gp.fecha, gp.destino, gp.remitente, gp.destinatario, gp.valor,
                   EXISTS (SELECT 1 FROM movimientos m WHERE m.guia = gp.guia AND {_VENTA_VIGENTE}) AS registrada
            FROM guias_plataforma gp
            WHERE gp.guia LIKE ? ESCAPE '\\' OR gp.codigo_impresion LIKE ? ESCAPE '\\'
            ORDER BY gp.fecha DESC, gp.guia LIMIT ?""", (_like(numero), _like(numero), LIMITE))
        caja = db.filas(conn, f"""
            SELECT m.guia, m.fecha, m.destino, m.destinatario, m.valor, t.nombre AS cliente
            FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id
            WHERE m.guia LIKE ? ESCAPE '\\' AND {_VENTA_VIGENTE}
            ORDER BY m.fecha DESC, m.id DESC LIMIT ?""", (_like(numero), LIMITE))
    else:
        comparable = _like(texto_comparable(texto))
        reporte = db.filas(conn, f"""
            SELECT gp.guia, gp.fecha, gp.destino, gp.remitente, gp.destinatario, gp.valor,
                   EXISTS (SELECT 1 FROM movimientos m WHERE m.guia = gp.guia AND {_VENTA_VIGENTE}) AS registrada
            FROM guias_plataforma gp
            WHERE sin_tildes(COALESCE(gp.remitente, '')) LIKE ? ESCAPE '\\'
               OR sin_tildes(COALESCE(gp.destinatario, '')) LIKE ? ESCAPE '\\'
            ORDER BY gp.fecha DESC, gp.guia LIMIT ?""", (comparable, comparable, LIMITE))
        nombre = normalizar_nombre(texto)
        caja = db.filas(conn, f"""
            SELECT m.guia, m.fecha, m.destino, m.destinatario, m.valor, t.nombre AS cliente
            FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id
            WHERE m.guia IS NOT NULL AND {_VENTA_VIGENTE}
              AND ((? <> '' AND t.nombre_norm LIKE ? ESCAPE '\\')
                   OR sin_tildes(COALESCE(m.destinatario, '')) LIKE ? ESCAPE '\\'
                   OR sin_tildes(COALESCE(m.descripcion, '')) LIKE ? ESCAPE '\\')
            ORDER BY m.fecha DESC, m.id DESC LIMIT ?""",
                        (nombre or "", _like(nombre or ""), comparable, comparable, LIMITE))
    salida: dict[str, dict] = {}
    for r in reporte:
        salida[r["guia"]] = {**r, "registrada": bool(r["registrada"]), "en_reporte": True, "cliente": None}
    for m in caja:
        if m["guia"] in salida:
            salida[m["guia"]]["registrada"] = True
            salida[m["guia"]]["cliente"] = salida[m["guia"]]["cliente"] or m["cliente"]
        else:
            salida[m["guia"]] = {"guia": m["guia"], "fecha": m["fecha"], "destino": m["destino"], "remitente": None,
                                 "destinatario": m["destinatario"], "valor": m["valor"], "registrada": True,
                                 "en_reporte": False, "cliente": m["cliente"]}
    return sorted(salida.values(), key=lambda g: (g["fecha"] or "", g["guia"]), reverse=True)[:LIMITE]
