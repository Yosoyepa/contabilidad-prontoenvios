"""Lo que comparten todas las pantallas: catalogos (cuentas, categorias, denominaciones...), categoria sugerida
para un texto y busqueda rapida de clientes.

/api/terceros/buscar?q=&tipo= (cualquier sesion; F15 no lo restringe: la caja lo usa al fiar) -> lista de
{id, nombre, tipo, documento, telefono, pendiente, n_pendientes, dias_mas_antiguo} (ver services/terceros.buscar).
`tipo` opcional: cliente, proveedor, empleado u otro; otro valor, 400.
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from .. import db
from ..services import caja as caja_srv
from ..services import terceros as terceros_srv
from ..services.categorizar import Categorizador
from ..util import hoy_local
from .deps import carpeta_para, get_conn, usuario_actual

router = APIRouter(dependencies=[Depends(usuario_actual)])


@router.get("/api/catalogos")
def catalogos(conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    return {
        "usuario": usuario,
        "hoy": hoy_local(),
        "cuentas": db.filas(conn, "SELECT * FROM cuentas WHERE activa = 1 ORDER BY orden, id"),
        "categorias": db.filas(conn, "SELECT * FROM categorias WHERE activa = 1 ORDER BY tipo, nombre"),
        "denominaciones": caja_srv.denominaciones(conn),
        "negocio": db.get_config(conn, "nombre_negocio", "Prontoenvíos"),
        "carpeta_escaneos": carpeta_para(usuario, db.get_config(conn, "carpeta_escaneos", "")),
    }


@router.get("/api/categorizar")
def categorizar(texto: str = "", tipo: str = "egreso", guia: str = "", conn: sqlite3.Connection = Depends(get_conn)):
    defecto = "envios" if tipo == "ingreso" and guia else None
    return {"categoria_id": Categorizador(conn).categoria_para(texto, tipo, defecto)}


@router.get("/api/terceros/buscar")
def buscar_terceros(q: str = "", tipo: str | None = None, conn: sqlite3.Connection = Depends(get_conn)):
    return terceros_srv.buscar(conn, q, tipo=tipo or None)
