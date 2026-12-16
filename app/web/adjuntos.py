"""Soportes (fotos y PDF de movimientos, dias y clientes): listar, subir, ver y borrar.

- Ver (API-02): el tipo sale de la extension (tabla fija de services/adjuntos.py), con nosniff; nunca se entrega
  como pagina.
- Borrar (API-03): un cajero no borra soportes de un dia cerrado (423); el borrado es logico y el archivo pasa a
  <datos>/papelera; la bitacora guarda nombre, movimiento, dia y huella.
- Subir (API-17): maximo de archivos por envio y de tamano por archivo (subidas.py).
- Reintentos (IS-4): `token_envio` en el formulario; el mismo envio repetido devuelve los soportes que ya guardo.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .. import db
from ..config import Settings
from ..services import adjuntos as adj_srv
from ..util import ErrorValidacion
from .deps import fecha_valida, get_conn, settings, usuario_actual, verificar_dia_guardado
from .subidas import MAX_SOPORTES_POR_ENVIO, POR_ARCHIVO, leer_subida

router = APIRouter(dependencies=[Depends(usuario_actual)])

# Un soporte abierto en su propia pestana: no puede ejecutar nada (imagenes) y solo se puede mostrar dentro del
# programa. A los PDF no se les pone mas: el visor de PDF del navegador dejaria de funcionar.
_CSP_IMAGEN = "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; frame-ancestors 'self'"
_CSP_OTRO = "frame-ancestors 'self'"


def adjunto_json(a: dict) -> dict:
    a["url"] = f"/adjuntos/{a['id']}/{quote(a['nombre'] or 'soporte')}"
    a["es_imagen"] = adj_srv.es_imagen(a.get("ruta") or a.get("nombre"))
    return a


def respuesta_archivo(ruta: Path, nombre: str, tipo: str) -> FileResponse:
    """Archivo para ver en el navegador, con su tipo de la tabla fija y sin que el navegador lo adivine. No queda
    guardado en la cache del navegador (equipos compartidos)."""
    csp = _CSP_IMAGEN if tipo.startswith("image/") else _CSP_OTRO
    return FileResponse(ruta, media_type=tipo, filename=nombre, content_disposition_type="inline",
                        headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": csp,
                                 "X-Frame-Options": "SAMEORIGIN", "Cache-Control": "private, no-store"})


def guardar_soportes(conn: sqlite3.Connection, s: Settings, archivos: list[tuple[str, bytes]], *,
                     movimiento_id: int | None, fecha: str | None, tercero_id: int | None,
                     descripcion: str | None, usuario_id: int, token_envio: str | None = None) -> list[dict]:
    """Guarda varios soportes en una sola transaccion: o quedan todos o ninguno (sin archivos sueltos). Con
    `token_envio`, un reintento del mismo envio devuelve los que ya se guardaron (services/adjuntos.guardar_lote)."""
    fecha = fecha_valida(fecha) if fecha else None
    ids, _ = adj_srv.guardar_lote(conn, s.adjuntos_dir, archivos, movimiento_id=movimiento_id, fecha=fecha,
                                  tercero_id=tercero_id, descripcion=descripcion, usuario_id=usuario_id,
                                  token_envio=token_envio)
    return [adjunto_json(db.fila(conn, "SELECT * FROM adjuntos WHERE id = ?", (i,))) for i in ids]


@router.get("/api/adjuntos")
def listar_adjuntos(movimiento_id: int | None = None, fecha: str | None = None, tercero_id: int | None = None,
                    conn: sqlite3.Connection = Depends(get_conn)):
    if movimiento_id:
        filas = db.filas(conn, "SELECT * FROM adjuntos WHERE movimiento_id = ? AND borrado_en IS NULL ORDER BY id",
                         (movimiento_id,))
    elif fecha:
        filas = db.filas(conn, """SELECT * FROM adjuntos WHERE fecha = ? AND movimiento_id IS NULL
                                  AND borrado_en IS NULL ORDER BY id""", (fecha_valida(fecha),))
    elif tercero_id:
        filas = db.filas(conn, "SELECT * FROM adjuntos WHERE tercero_id = ? AND borrado_en IS NULL ORDER BY id",
                         (tercero_id,))
    else:
        filas = db.filas(conn, "SELECT * FROM adjuntos WHERE borrado_en IS NULL ORDER BY id DESC LIMIT 100")
    return [adjunto_json(a) for a in filas]


@router.post("/api/adjuntos")
def subir_adjuntos(archivos: list[UploadFile] = File(...), movimiento_id: int | None = Form(None),
                   fecha: str | None = Form(None), tercero_id: int | None = Form(None),
                   descripcion: str | None = Form(None), token_envio: str | None = Form(None),
                   conn: sqlite3.Connection = Depends(get_conn),
                   s: Settings = Depends(settings), usuario: dict = Depends(usuario_actual)):
    if len(archivos) > MAX_SOPORTES_POR_ENVIO:
        raise ErrorValidacion(f"Puede subir hasta {MAX_SOPORTES_POR_ENVIO} archivos a la vez.")
    leidos = [leer_subida(a, POR_ARCHIVO["soportes"], "foto.jpg") for a in archivos]
    return guardar_soportes(conn, s, leidos, movimiento_id=movimiento_id, fecha=fecha, tercero_id=tercero_id,
                            descripcion=descripcion, usuario_id=usuario["id"], token_envio=token_envio)


@router.get("/adjuntos/{adjunto_id}/{nombre}")
def ver_adjunto(adjunto_id: int, nombre: str, conn: sqlite3.Connection = Depends(get_conn),
                s: Settings = Depends(settings)):
    a = db.fila(conn, "SELECT * FROM adjuntos WHERE id = ? AND borrado_en IS NULL", (adjunto_id,))
    if not a:
        raise HTTPException(status_code=404, detail="Soporte no encontrado.")
    tipo = adj_srv.tipo_de(a["ruta"])
    if tipo is None:     # un archivo que no es foto ni PDF no se entrega
        raise HTTPException(status_code=404, detail="Soporte no encontrado.")
    try:
        p = adj_srv.ruta(s.adjuntos_dir, a)
    except ErrorValidacion:
        raise HTTPException(status_code=404, detail="Soporte no encontrado.")
    if not p.is_file():
        raise HTTPException(status_code=404, detail="El archivo del soporte no está en el disco.")
    return respuesta_archivo(p, a["nombre"], tipo)


@router.delete("/api/adjuntos/{adjunto_id}")
def borrar_adjunto(adjunto_id: int, conn: sqlite3.Connection = Depends(get_conn), s: Settings = Depends(settings),
                   usuario: dict = Depends(usuario_actual)):
    with db.transaccion(conn):
        a = db.fila(conn, """SELECT a.*, m.fecha AS fecha_movimiento FROM adjuntos a
                             LEFT JOIN movimientos m ON m.id = a.movimiento_id
                             WHERE a.id = ? AND a.borrado_en IS NULL""", (adjunto_id,))
        if not a:
            raise HTTPException(status_code=404, detail="El soporte no existe o ya fue borrado.")
        dia = a.pop("fecha_movimiento") or a.get("fecha")
        if dia:
            verificar_dia_guardado(conn, dia, usuario)
        adj_srv.marcar_borrado(conn, a, usuario["id"], dia)
    adj_srv.mover_a_papelera(s.adjuntos_dir, s.papelera_dir, a)
    return {"ok": True}
