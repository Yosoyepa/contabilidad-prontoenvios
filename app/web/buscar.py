"""Buscador de la barra superior (F08): GET /api/buscar?q=&limite=8.

Respuesta (todas las claves siempre; listas vacias si no hay nada):
  {q, movimientos: [{id, fecha, tipo, etiqueta, guia, descripcion, cliente, valor, anulado, credito_pendiente, url}],
      clientes: [{id, nombre, pendiente, n_pendientes, url}],
      guias: [{guia, fecha, destino, destinatario, valor, registrada, url}],
      dias: [{fecha, texto, url}],
      ver_todos: {url, total} | null}
Menos de 2 letras: no busca (todo vacio y ver_todos null). ver_todos tambien es null para el cajero sin «Movimientos
de otros dias» (F15): el enlace lleva a Movimientos, que el no puede abrir. Que encuentra y en que orden:
services/buscar.py.
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Query

from ..services import buscar as buscador
from .deps import get_conn, usuario_actual

router = APIRouter(dependencies=[Depends(usuario_actual)])


@router.get("/api/buscar")
def buscar(q: str = "", limite: int = Query(8, ge=1, le=buscador.LIMITE_MAXIMO),
           conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    return buscador.buscar(conn, q, usuario, limite)
