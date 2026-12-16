"""Escritorio de Windows (punto 6): cuadros para elegir carpeta o archivo y carpetas del programa en el Explorador.

Solo la administradora y solo desde este computador (el cuadro sale en esta pantalla; desde otro equipo, 403 con
motivo "otro_equipo"). Un cuadro a la vez (409 con motivo "cuadro_abierto"). La logica esta en services/escritorio.py.

  POST /api/escritorio/elegir-carpeta {titulo, inicial?}              -> {ruta}   (null si la persona cancela)
  POST /api/escritorio/elegir-archivo {titulo, tipos:[{nombre, patron}], inicial?} -> {ruta}
  POST /api/escritorio/abrir-carpeta  {cual}  (datos | respaldos | externa | escaneos | importaciones) -> {ok, ruta}
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from ..services import escritorio as escritorio_srv
from .deps import Rechazo, get_conn, requiere_admin, solo_este_computador, usuario_actual

router = APIRouter(dependencies=[Depends(usuario_actual)])
SOLO_AQUI = [Depends(requiere_admin), Depends(solo_este_computador)]   # en este orden: primero el rol


class CarpetaIn(BaseModel):
    titulo: str | None = None
    inicial: str | None = None


class TipoIn(BaseModel):
    nombre: str
    patron: str


class ArchivoIn(BaseModel):
    titulo: str | None = None
    tipos: list[TipoIn] = []
    inicial: str | None = None


class AbrirIn(BaseModel):
    cual: str


def _con_cuadro(funcion, *args):
    try:
        return {"ruta": funcion(*args)}
    except escritorio_srv.CuadroOcupado:
        raise Rechazo(409, "Ya hay un cuadro de Windows abierto. Ciérrelo antes de abrir otro.",
                      motivo="cuadro_abierto")


@router.post("/api/escritorio/elegir-carpeta", dependencies=SOLO_AQUI)
def elegir_carpeta(data: CarpetaIn):
    return _con_cuadro(escritorio_srv.elegir_carpeta, data.titulo, data.inicial)


@router.post("/api/escritorio/elegir-archivo", dependencies=SOLO_AQUI)
def elegir_archivo(data: ArchivoIn):
    tipos = escritorio_srv.validar_tipos(data.tipos)        # 400 antes de abrir nada
    return _con_cuadro(escritorio_srv.elegir_archivo, data.titulo, tipos, data.inicial)


@router.post("/api/escritorio/abrir-carpeta", dependencies=SOLO_AQUI)
def abrir_carpeta(data: AbrirIn, request: Request, conn: sqlite3.Connection = Depends(get_conn)):
    ruta = escritorio_srv.carpeta(request.app.state.settings, conn, data.cual)
    escritorio_srv.abrir_carpeta(ruta)
    return {"ok": True, "ruta": str(ruta)}
