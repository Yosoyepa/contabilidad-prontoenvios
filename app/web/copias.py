"""Copias de seguridad (F02; API-10, API-11, CF9). Solo la administradora.

Rutas
- GET  /api/copias                          estado completo para Configuración > Copias de seguridad (respaldo.estado)
                                            + desde_este_computador
- POST /api/copias                          «Copiar ahora»: copia local y, si hay carpeta, la segunda copia en segundo
                                            plano. Bitácora copia_manual. {nombre, estado}
- POST /api/copias/externa                  vuelve a intentar la segunda copia con la copia más reciente. {estado}
- PUT  /api/copias/carpeta-externa {ruta}   elige la carpeta de la segunda copia (la prueba escribiendo un archivo);
                                            bitácora carpeta_copias; empieza la primera segunda copia. {estado}
- DELETE /api/copias/carpeta-externa        deja de guardar la segunda copia. {estado}
- GET  /api/copias/paquete                  «Descargar todo»: ZIP con los datos y los soportes (se borra al enviarlo).
                                            Bitácora descargar_paquete
- GET  /api/copias/{nombre}/descargar       una copia. Bitácora descargar_copia
- GET  /api/copias/{nombre}/resumen         revisa la copia y la compara con hoy: {copia, comparacion}
- POST /api/copias/{nombre}/recuperar {clave}
                                            recupera esa copia (con la contraseña de quien la recupera).
                                            {seguridad, soportes, sesion, deshacer}
- POST /api/copias/desde-archivo/resumen {ruta}        lo mismo para un .db o .zip elegido con elegirArchivo
- POST /api/copias/desde-archivo/recuperar {ruta, clave}  (solo desde este computador)
- POST /api/copias/deshacer {nombre}        vuelve a como estaba antes de la última recuperación (sin contraseña, la
                                            misma persona, durante respaldo.MINUTOS_PARA_DESHACER minutos)
Contraseña equivocada: 400 «La contraseña no es correcta.», bitácora clave_equivocada y el freno de los ingresos
(429 tras varios intentos); sin contraseña, 400 «Escriba su contraseña para confirmar.» (no cuenta como intento). Lo
que falle al recuperar después de la contraseña (la copia no sirve, otra recuperación en curso, el archivo ya no está,
no se pudo guardar lo de hoy) responde 409: la pantalla solo pone junto a la contraseña los 400 y 429. Después de
recuperar, las sesiones abiertas se anulan; quien recuperó sigue adentro si su usuario está en la copia
(sesion: true); si no, debe volver a entrar (sesion: false). Desde un archivo no se acepta la base que el programa
está usando (contabilidad.db de la carpeta de datos).
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from .. import db
from ..config import Settings
from ..services import auth, respaldo
from ..util import ErrorValidacion
from .deps import (Rechazo, desde_este_computador, get_conn, requiere_admin, settings, solo_este_computador,
                   usuario_actual)

router = APIRouter(dependencies=[Depends(usuario_actual)])

NO_ENCONTRADA = "No se encontró esa copia de seguridad. Actualice la página."


def _estado(request: Request, s: Settings, conn: sqlite3.Connection, usuario: dict) -> dict:
    e = respaldo.estado(s, conn, usuario)
    e["desde_este_computador"] = desde_este_computador(request)
    return e


def _ruta(s: Settings, nombre: str) -> Path:
    ruta = respaldo.ruta_de_copia(s, nombre)
    if ruta is None:
        raise HTTPException(status_code=404, detail=NO_ENCONTRADA)
    return ruta


def _borrar_archivo(ruta: Path) -> None:
    try:
        ruta.unlink(missing_ok=True)
    except OSError:
        pass


def _revisar_clave(request: Request, conn: sqlite3.Connection, usuario: dict, clave: str) -> None:
    """La contraseña de quien recupera. Con el mismo freno de los ingresos (429 tras varios intentos)."""
    from .sesion import mensaje_espera

    freno = request.app.state.freno
    llave, equipo = (usuario.get("usuario") or "").lower(), request.client.host if request.client else "desconocido"
    espera = freno.espera(llave, equipo)
    if espera:
        r = Rechazo(429, mensaje_espera(espera), espera=espera)
        r.headers = {"Retry-After": str(espera)}
        raise r
    if not clave:          # sin contraseña no es un intento fallido: ni freno ni bitácora (revisión RCO-04)
        raise ErrorValidacion("Escriba su contraseña para confirmar.")
    guardada = db.escalar(conn, "SELECT clave_hash FROM usuarios WHERE id = ?", (usuario["id"],))
    if not auth.verificar_clave(clave, guardada or ""):
        freno.fallo(llave, equipo)
        with db.transaccion(conn):
            db.bitacora(conn, usuario["id"], "clave_equivocada", "copia", None, "al recuperar una copia de seguridad")
        raise ErrorValidacion("La contraseña no es correcta.")
    freno.exito(llave, equipo)


def _despues(request: Request, s: Settings, usuario: dict, resultado: dict) -> dict:
    """Respuesta de una recuperación: sigue la sesión de quien recuperó si su usuario está en la copia."""
    marca = resultado["marcas"].get(usuario["id"])
    sigue = False
    if marca:
        conn = db.conectar(s.db_path)
        try:
            sigue = bool(db.escalar(conn, "SELECT 1 FROM usuarios WHERE id = ? AND usuario = ? AND activo = 1",
                                    (usuario["id"], usuario["usuario"])))
        finally:
            conn.close()
    if sigue:
        request.session["t"] = marca
    else:
        request.session.clear()
    copia = resultado["copia"]
    return {"ok": True, "seguridad": resultado["seguridad"], "soportes": resultado["soportes"], "sesion": sigue,
            "copia": {k: copia.get(k) for k in ("nombre", "movimientos", "hasta", "fecha_copia", "cuando")},
            "deshacer": respaldo.para_deshacer(s, usuario) if sigue else None}


# ---------------------------------------------------------------- estado y copias
@router.get("/api/copias")
def estado_copias(request: Request, s: Settings = Depends(settings), conn: sqlite3.Connection = Depends(get_conn),
                  usuario: dict = Depends(requiere_admin)):
    return _estado(request, s, conn, usuario)


@router.post("/api/copias")
def copiar_ahora(request: Request, s: Settings = Depends(settings), conn: sqlite3.Connection = Depends(get_conn),
                 usuario: dict = Depends(requiere_admin)):
    p = respaldo.crear(s, "manual")
    with db.transaccion(conn):
        db.bitacora(conn, usuario["id"], "copia_manual", "copia", None, p.name)
    return {"nombre": p.name, "estado": _estado(request, s, conn, usuario)}


@router.post("/api/copias/externa")
def segunda_copia_ahora(request: Request, s: Settings = Depends(settings), conn: sqlite3.Connection = Depends(get_conn),
                        usuario: dict = Depends(requiere_admin)):
    if not respaldo.carpeta_externa(conn):
        raise ErrorValidacion("Primero elija dónde guardar la segunda copia.")
    if respaldo.mas_reciente(s) is None:
        respaldo.crear(s, "manual")
    else:
        respaldo.iniciar_segunda_copia(s)
    return {"estado": _estado(request, s, conn, usuario)}


class CarpetaIn(BaseModel):
    ruta: str = ""


@router.put("/api/copias/carpeta-externa")
def elegir_carpeta_externa(data: CarpetaIn, request: Request, s: Settings = Depends(settings),
                           conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    respaldo.guardar_carpeta_externa(s, conn, data.ruta, usuario["id"])
    if respaldo.mas_reciente(s) is None:
        respaldo.crear(s, "manual")
    else:
        respaldo.iniciar_segunda_copia(s)
    return {"estado": _estado(request, s, conn, usuario)}


@router.delete("/api/copias/carpeta-externa")
def quitar_carpeta_externa(request: Request, s: Settings = Depends(settings),
                           conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    respaldo.quitar_carpeta_externa(conn, usuario["id"])
    return {"estado": _estado(request, s, conn, usuario)}


# ---------------------------------------------------------------- descargas
def _enviar_paquete(s: Settings, conn: sqlite3.Connection, usuario: dict) -> FileResponse:
    p = respaldo.paquete_completo(s)
    with db.transaccion(conn):
        db.bitacora(conn, usuario["id"], "descargar_paquete", "copia", None, None)
    nombre = f"contabilidad-completa-{datetime.now():%Y-%m-%d-%H%M}.zip"
    # el ZIP es solo para descargar: se borra al terminar de enviarlo
    return FileResponse(p, filename=nombre, media_type="application/zip", background=BackgroundTask(_borrar_archivo, p))


@router.get("/api/copias/paquete")
def descargar_todo(s: Settings = Depends(settings), conn: sqlite3.Connection = Depends(get_conn),
                   usuario: dict = Depends(requiere_admin)):
    return _enviar_paquete(s, conn, usuario)


@router.get("/api/copias/{nombre}/descargar")
def descargar_copia(nombre: str, s: Settings = Depends(settings), conn: sqlite3.Connection = Depends(get_conn),
                    usuario: dict = Depends(requiere_admin)):
    ruta = _ruta(s, nombre)
    with db.transaccion(conn):
        db.bitacora(conn, usuario["id"], "descargar_copia", "copia", None, ruta.name)
    return FileResponse(ruta, filename=ruta.name, media_type="application/octet-stream")


# ---------------------------------------------------------------- revisar y recuperar
class ClaveIn(BaseModel):
    clave: str = ""


class ArchivoIn(BaseModel):
    ruta: str = ""
    clave: str = ""


class DeshacerIn(BaseModel):
    nombre: str = ""


def ruta_de_archivo(texto: str) -> Path:
    texto = (texto or "").strip().strip('"').strip()
    if not texto or len(texto) > 600:
        raise ErrorValidacion("Elija el archivo de la copia.")
    ruta = Path(texto)
    if not ruta.is_absolute():
        raise ErrorValidacion("Elija el archivo de la copia con «Recuperar desde un archivo».")
    if ruta.suffix.lower() not in (".db", ".zip"):
        raise ErrorValidacion("Elija un archivo .db (una copia de seguridad) o el .zip de «Descargar todo».")
    if not ruta.is_file():
        raise ErrorValidacion("No se encuentra ese archivo. Si está en una memoria, revise que siga conectada.")
    return ruta


def _archivo_de_copia(s: Settings, texto: str) -> Path:
    """ruta_de_archivo y, además, que no sea la base que el programa está usando."""
    ruta = ruta_de_archivo(texto)
    try:
        viva = ruta.resolve() == s.db_path.resolve()
    except OSError:
        viva = False
    if viva:
        raise ErrorValidacion("Ese archivo es el de los datos que el programa está usando ahora, no una copia. Elija "
                              "una copia de seguridad (un archivo «contabilidad_….db») o el .zip de «Descargar todo».")
    return ruta


def _recuperar(request: Request, s: Settings, usuario: dict, ruta: Path, como: str) -> dict:
    """Recupera (la contraseña ya se revisó). Lo que falle aquí responde 409, no 400: la pantalla muestra el 400 debajo
    de la contraseña y la borra, como si la contraseña fuera el problema (revisión RCO-05)."""
    try:
        resultado = respaldo.recuperar(s, ruta, usuario=usuario, como=como)
    except respaldo.ErrorCopia as e:
        raise Rechazo(409, str(e)) from e
    return _despues(request, s, usuario, resultado)


def _resumen(s: Settings, ruta: Path) -> dict:
    info = respaldo.revisar(s, ruta)
    return {"copia": {k: v for k, v in info.items() if k not in ("huella",)},
            "comparacion": respaldo.comparar(s, info)}


# Las de un archivo van antes que /api/copias/{nombre}/... (si no, «desde-archivo» se tomaría como nombre)
@router.post("/api/copias/desde-archivo/resumen", dependencies=[Depends(solo_este_computador)])
def resumen_archivo(data: ArchivoIn, s: Settings = Depends(settings), usuario: dict = Depends(requiere_admin)):
    return _resumen(s, _archivo_de_copia(s, data.ruta))


@router.post("/api/copias/desde-archivo/recuperar", dependencies=[Depends(solo_este_computador)])
def recuperar_archivo(data: ArchivoIn, request: Request, s: Settings = Depends(settings),
                      conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    try:
        ruta = _archivo_de_copia(s, data.ruta)       # p. ej. la memoria se desconectó después de revisar la copia
    except ErrorValidacion as e:
        raise Rechazo(409, str(e)) from e
    _revisar_clave(request, conn, usuario, data.clave)
    return _recuperar(request, s, usuario, ruta, "archivo")


@router.get("/api/copias/{nombre}/resumen")
def resumen_copia(nombre: str, s: Settings = Depends(settings), usuario: dict = Depends(requiere_admin)):
    return _resumen(s, _ruta(s, nombre))


@router.post("/api/copias/{nombre}/recuperar")
def recuperar_copia(nombre: str, data: ClaveIn, request: Request, s: Settings = Depends(settings),
                    conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    ruta = _ruta(s, nombre)
    _revisar_clave(request, conn, usuario, data.clave)
    return _recuperar(request, s, usuario, ruta, "copia")


@router.post("/api/copias/deshacer")
def deshacer_recuperacion(data: DeshacerIn, request: Request, s: Settings = Depends(settings),
                          usuario: dict = Depends(requiere_admin)):
    return _despues(request, s, usuario, respaldo.deshacer(s, data.nombre, usuario))
