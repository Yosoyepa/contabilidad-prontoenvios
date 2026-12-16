"""Inicio: la pagina principal con su tablero y la puesta en marcha (F06).

    GET /                                    la pagina, con los datos del tablero ya puestos (<script
                                             type="application/json" id="datos-inicio">; null si el calculo fallo: la
                                             pantalla los pide de nuevo y ofrece «Reintentar»). Solo trae las secciones
                                             que la persona puede ver (F15).
    GET /api/tablero                         app/services/tablero.py: mismas claves para todos (ver su comentario)
    GET /api/puesta-en-marcha                los siete pasos (solo la administradora)
    PUT /api/puesta-en-marcha/pasos/{clave}  {"hecho": bool}: marca a mano un paso; 404 si el paso no existe
    PUT /api/puesta-en-marcha/oculta         {"oculta": bool}: oculta o vuelve a mostrar el bloque en Inicio

Ayuda vuelve a abrir la puesta en marcha con el enlace /?puesta-en-marcha=1 (la pagina la muestra y la deja visible).
Los enlaces de los pasos son los del contrato (/configuracion/negocio, /cartera/depurar...; puesta_en_marcha.py).
"""
from __future__ import annotations

import logging
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, StrictBool

from ..services import puesta_en_marcha, tablero as tablero_srv
from . import comun
from .deps import get_conn, permisos_de, requiere_admin, usuario_actual

log = logging.getLogger("contabilidad.inicio")

router = APIRouter(dependencies=[Depends(usuario_actual)])


def _tablero(conn: sqlite3.Connection, usuario: dict) -> dict:
    return tablero_srv.calcular(conn, usuario, permisos=permisos_de(conn, usuario))


@router.get("/", response_class=HTMLResponse)
def pagina_inicio(request: Request, conn: sqlite3.Connection = Depends(get_conn),
                  usuario: dict = Depends(usuario_actual)):
    try:
        datos = _tablero(conn, usuario)
    except Exception:           # la pagina sale igual: la pantalla pide los datos y, si fallan, ofrece Reintentar
        log.exception("Inicio: no se pudo armar el tablero para la página")
        datos = None
    return comun.pagina(request, "inicio", datos=datos)


@router.get("/api/tablero")
def tablero(conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    return comun.json_en_hilo(_tablero(conn, usuario))


# ---------------------------------------------------------------------------------------------------------------------
# Puesta en marcha (F06)
# ---------------------------------------------------------------------------------------------------------------------
class MarcaIn(BaseModel):
    hecho: StrictBool


class OcultaIn(BaseModel):
    oculta: StrictBool


@router.get("/api/puesta-en-marcha")
def ver_puesta_en_marcha(conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    return puesta_en_marcha.calcular(conn)


@router.put("/api/puesta-en-marcha/pasos/{clave}")
def marcar_paso(clave: str, data: MarcaIn, conn: sqlite3.Connection = Depends(get_conn),
                usuario: dict = Depends(requiere_admin)):
    if clave not in puesta_en_marcha.CLAVES:
        raise HTTPException(status_code=404, detail="Ese paso de la puesta en marcha no existe.")
    return puesta_en_marcha.marcar(conn, clave, data.hecho, usuario["id"])


@router.put("/api/puesta-en-marcha/oculta")
def ocultar_puesta_en_marcha(data: OcultaIn, conn: sqlite3.Connection = Depends(get_conn),
                             usuario: dict = Depends(requiere_admin)):
    return puesta_en_marcha.ocultar(conn, data.oculta, usuario["id"])
