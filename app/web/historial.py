"""Historial de cambios (F13, CF8): la bitácora contada en frases (services/historial.py).

- GET /api/historial?desde&hasta&usuario_id&tema&delicados&pagina  (solo la administradora)
      {items: [{id, fecha_hora, fecha, hora, cuando, usuario, accion, tema, tema_texto, delicado, frase,
                enlace: {url, texto} | null}], pagina, hay_mas, por_pagina, personas, temas}
      usuario_id=0: lo que hizo el programa solo o alguien sin entrar (intentos de entrar, copias automáticas).
- GET /api/historial/excel?(los mismos filtros)  libro de Excel con todo lo filtrado
- GET /api/movimientos/{id}/historia  {items: [{fecha_hora, cuando, usuario, frase, delicado}]}, del más viejo al más
      nuevo. Lo usa el editor de un movimiento. La administradora siempre; el cajero, si puede ver ese movimiento
      (casilla «movimientos», o es de hoy, o lo registró él, o tiene guía).
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from .. import db
from ..services import historial
from ..util import ErrorValidacion, hoy_local, normalizar_fecha
from .comun import json_en_hilo
from .deps import Rechazo, get_conn, mensaje_sin_permiso, requiere_admin, tiene_permiso, usuario_actual

router = APIRouter(dependencies=[Depends(usuario_actual)])


def _filtros(desde: str | None, hasta: str | None, usuario_id: int | None, tema: str | None,
             delicados: bool) -> dict:
    desde = normalizar_fecha(desde, "fecha «desde»") if desde else None
    hasta = normalizar_fecha(hasta, "fecha «hasta»") if hasta else None
    if desde and hasta and desde > hasta:
        raise ErrorValidacion("La fecha «desde» es posterior a la fecha «hasta».")
    tema = (tema or "").strip() or None
    if tema and tema not in historial.TEMAS:
        raise ErrorValidacion("Ese tema no existe en el historial.")
    return {"desde": desde, "hasta": hasta, "usuario_id": usuario_id, "tema": tema, "delicados": bool(delicados)}


@router.get("/api/historial")
def ver_historial(desde: str | None = None, hasta: str | None = None,
                  usuario_id: int | None = Query(None, ge=0), tema: str | None = None, delicados: bool = False,
                  pagina: int = Query(1, ge=1, le=100000), conn: sqlite3.Connection = Depends(get_conn),
                  usuario: dict = Depends(requiere_admin)):
    filtros = _filtros(desde, hasta, usuario_id, tema, delicados)
    return json_en_hilo(historial.consultar(conn, pagina=pagina, **filtros))


@router.get("/api/historial/excel")
def excel_historial(desde: str | None = None, hasta: str | None = None,
                    usuario_id: int | None = Query(None, ge=0), tema: str | None = None, delicados: bool = False,
                    conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    filtros = _filtros(desde, hasta, usuario_id, tema, delicados)
    contenido = historial.excel(conn, **filtros)
    nombre = f"historial-de-cambios-{hoy_local()}.xlsx"
    return Response(contenido, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@router.get("/api/movimientos/{movimiento_id}/historia")
def historia_de_movimiento(movimiento_id: int, conn: sqlite3.Connection = Depends(get_conn),
                           usuario: dict = Depends(usuario_actual)):
    m = db.fila(conn, "SELECT id, fecha, creado_por, guia FROM movimientos WHERE id = ?", (movimiento_id,))
    if not m:
        raise HTTPException(status_code=404, detail="Ese movimiento no existe. Actualice la página.")
    # El cajero sin la casilla «movimientos» ve la historia de lo mismo que puede abrir (GET /api/movimientos/{id}):
    # los de hoy, los suyos y los que tienen guía
    if usuario.get("rol") != "admin" and not tiene_permiso(conn, usuario, "movimientos"):
        if m["fecha"] != hoy_local() and m["creado_por"] != usuario["id"] and not m["guia"]:
            raise Rechazo(403, mensaje_sin_permiso("movimientos"), permiso="movimientos")
    return {"items": historial.historia_de_movimiento(conn, movimiento_id)}

