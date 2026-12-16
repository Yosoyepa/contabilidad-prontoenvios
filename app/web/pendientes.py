"""Pendientes (F03): la lista de lo que falta y su conteo para el menu.

GET /api/pendientes         {total, items: [{clave, nivel, titulo, detalle, cantidad, valor, enlace, texto_enlace}]}
GET /api/pendientes/conteo  {total} (lo pide el menu en cada pagina: es barato)

Cada persona ve lo suyo (el cajero: la caja sin cerrar y sus gastos sin soporte). Las revisiones y como agrega una
un area estan en services/pendientes.py.
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from ..services import pendientes
from .deps import get_conn, usuario_actual

router = APIRouter(dependencies=[Depends(usuario_actual)])


@router.get("/api/pendientes")
def ver_pendientes(conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    return pendientes.calcular(conn, usuario)


@router.get("/api/pendientes/conteo")
def conteo_pendientes(conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    return pendientes.conteo(conn, usuario)
