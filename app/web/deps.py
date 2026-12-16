"""Dependencias comunes de FastAPI: conexion a la base, usuario de la sesion, permisos (rol y lo que ve el cajero),
dia y mes abiertos, y Rechazo (respuestas con datos para la pantalla).

Sesion (cookie firmada "contabilidad_sesion"): {"uid": id, "t": inicio 'AAAA-MM-DD HH:MM:SS', "visto": segundos}.
- Dura 14 horas desde la ultima actividad: cada peticion con mas de un minuto desde la anterior vuelve a firmar la
  cookie (SessionMiddleware cuenta las 14 h desde la ultima firma) y "visto" lo comprueba tambien aqui.
- usuarios.sesiones_desde (API-08): una sesion iniciada antes de esa fecha y hora ya no vale (salir, cambio de
  contrasena, usuario desactivado). Ver services/auth.anular_sesiones.
"""
from __future__ import annotations

import ipaddress
import sqlite3
import time
from pathlib import PureWindowsPath
from typing import Iterator

from fastapi import Depends, HTTPException, Request

from .. import claves_config, db
from ..config import Settings
from ..services import caja as caja_srv
from ..services import periodos
from ..services.caja import SQL_MOVS
from ..services.pendientes import texto_dia
from ..util import ErrorValidacion, ahora, fecha_corta, hoy_local, normalizar_fecha

SESION_SEGUNDOS = 14 * 3600
REFRESCO_SEGUNDOS = 60


class NoAutenticado(Exception):
    """El usuario debe iniciar sesion."""


class Rechazo(HTTPException):
    """HTTPException con datos para la pantalla. La respuesta es {"detail": frase, "mensaje": frase, **datos}: `detail`
    sigue siendo la frase lista para mostrar y los datos van aparte (409 guia repetida, 423 dia cerrado...)."""

    def __init__(self, status_code: int, mensaje: str, **datos):
        super().__init__(status_code=status_code, detail=mensaje)
        self.datos = datos


def settings(request: Request) -> Settings:
    return request.app.state.settings


def get_conn(request: Request) -> Iterator[sqlite3.Connection]:
    conn = db.conectar(request.app.state.settings.db_path)
    request.state.conn = conn          # render() la usa para leer el nombre del negocio
    try:
        yield conn
    finally:
        request.state.conn = None
        conn.close()


# ---------------------------------------------------------------------------------------------------------------------
# Sesion
# ---------------------------------------------------------------------------------------------------------------------
def usuario_de(conn: sqlite3.Connection, sesion: dict) -> dict | None:
    """Usuario {id, usuario, nombre, rol} si la sesion es valida; si no, None."""
    uid = sesion.get("uid")
    if not isinstance(uid, int) or isinstance(uid, bool):
        return None
    u = db.fila(conn, "SELECT id, usuario, nombre, rol, sesiones_desde FROM usuarios WHERE id = ? AND activo = 1",
                (uid,))
    if not u:
        return None
    desde = u.pop("sesiones_desde")
    inicio = sesion.get("t")
    if desde and (not isinstance(inicio, str) or inicio < desde):
        return None
    visto = sesion.get("visto")
    if isinstance(visto, (int, float)) and time.time() - visto > SESION_SEGUNDOS:
        return None
    return u


def iniciar_sesion(request: Request, usuario: dict) -> None:
    """Sesion nueva para `usuario` (fila de usuarios con sesiones_desde). Borra lo que hubiera en la sesion."""
    inicio = max(ahora(), usuario.get("sesiones_desde") or "")
    request.session.clear()
    request.session.update({"uid": usuario["id"], "t": inicio, "visto": int(time.time())})


def usuario_actual(request: Request, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    u = usuario_de(conn, request.session)
    if u is None:
        # BS-4: si la peticion traia una sesion que ya no vale (vencio o se anulo), el ingreso lo dice
        request.state.sesion_vencida = bool(request.session.get("uid"))
        request.session.clear()
        raise NoAutenticado()
    momento = int(time.time())
    visto = request.session.get("visto")
    if not isinstance(visto, (int, float)) or momento - visto >= REFRESCO_SEGUNDOS:
        request.session["visto"] = momento   # se vuelve a firmar la cookie: las 14 h cuentan desde ahora
    request.state.usuario = u
    return u


def usuario_de_sesion(request: Request) -> dict | None:
    """Usuario de la sesion sin exigirla ni renovarla (paginas de error). None si no hay o si la base falla."""
    u = getattr(request.state, "usuario", None)
    if u is not None or "session" not in request.scope:
        return u
    try:
        conn = db.conectar(request.app.state.settings.db_path)
        try:
            return usuario_de(conn, request.session)
        finally:
            conn.close()
    except Exception:
        return None


_NO_VOLVER = ("/login", "/salir", "/primer-uso")


def destino_seguro(valor) -> str | None:
    """Ruta de este programa a la que se puede volver despues de ingresar, o None (nunca otro sitio)."""
    if not isinstance(valor, str) or not valor.startswith("/") or valor.startswith("//") or len(valor) > 500:
        return None
    if "\\" in valor or any(ord(c) < 32 or ord(c) == 127 for c in valor):
        return None
    if valor.split("?", 1)[0].rstrip("/") in _NO_VOLVER or valor.startswith(("/api/", "/static/")):
        return None
    return valor


def requiere_admin(usuario: dict = Depends(usuario_actual)) -> dict:
    if usuario["rol"] != "admin":
        raise HTTPException(status_code=403, detail="Esta acción solo la puede hacer un administrador.")
    return usuario


# En una caja el programa también está instalado (como caja): la frase dice a qué computador ir
MENSAJE_SOLO_ESTE_COMPUTADOR = ("Esta opción solo se puede usar en el computador principal, porque abre una ventana de "
                                "Windows en esa pantalla.")


def desde_este_computador(request: Request) -> bool:
    """True si la peticion viene de este mismo computador (127.0.0.1 o ::1), no de otro equipo de la red."""
    host = request.client.host if request.client else ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def solo_este_computador(request: Request) -> None:
    """Dependencia: 403 con una frase clara si la peticion viene de otro equipo (cuadros de Windows, Explorador,
    restablecer la contrasena)."""
    if not desde_este_computador(request):
        raise Rechazo(403, MENSAJE_SOLO_ESTE_COMPUTADOR, motivo="otro_equipo")


# ---------------------------------------------------------------------------------------------------------------------
# Lo que puede ver el cajero (F15): casillas de claves_config.PERMISOS_CAJERO; la administradora siempre puede
# ---------------------------------------------------------------------------------------------------------------------
_QUE_PERMITE = {"informes": "los informes ni la utilidad", "bancos": "los saldos de bancos y Nequi",
                "movimientos": "los movimientos de otros días", "cartera": "la cartera completa"}


def mensaje_sin_permiso(nombre: str) -> str:
    if nombre == "cartera":
        return "No tiene permiso para ver la cartera completa. Para cobrar, busque al cliente: verá lo que debe."
    return (f"No tiene permiso para ver {_QUE_PERMITE[nombre]}. Si lo necesita, pídale a la administradora que se lo "
            "habilite en Configuración.")


def _revisar_nombre(nombre: str) -> None:
    if nombre not in claves_config.PERMISOS_CAJERO:
        raise ValueError(f"Permiso desconocido: {nombre!r}. Use uno de: {', '.join(claves_config.PERMISOS_CAJERO)}.")


def permisos_de(conn: sqlite3.Connection, usuario: dict | None) -> dict[str, bool]:
    """{"informes", "bancos", "movimientos", "cartera"} -> bool para esa persona (el mismo `permisos` del contrato)."""
    from . import comun     # comun no importa deps; se importa aqui para no cargar las plantillas al importar deps

    return comun.permisos_para(conn, usuario)


def tiene_permiso(conn: sqlite3.Connection, usuario: dict | None, nombre: str) -> bool:
    _revisar_nombre(nombre)
    return bool(permisos_de(conn, usuario).get(nombre, False))


def requiere_permiso(nombre: str):
    """Dependencia de FastAPI: 403 con una frase clara si el cajero no tiene esa casilla. Uso:
        @router.get("/api/informes/anual", dependencies=[Depends(requiere_permiso("informes"))])
    o como parametro (`usuario: dict = Depends(requiere_permiso("bancos"))`), que devuelve el usuario."""
    _revisar_nombre(nombre)

    def dependencia(usuario: dict = Depends(usuario_actual), conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        if not tiene_permiso(conn, usuario, nombre):
            raise Rechazo(403, mensaje_sin_permiso(nombre), permiso=nombre)
        return usuario

    dependencia.__name__ = f"requiere_permiso_{nombre}"
    return dependencia


# ---------------------------------------------------------------------------------------------------------------------
# Fechas y dia cerrado
# ---------------------------------------------------------------------------------------------------------------------
def fecha_valida(valor, campo: str = "fecha") -> str:
    """'AAAA-MM-DD' o ErrorValidacion (400) con un mensaje para la persona."""
    return normalizar_fecha(valor, campo)


VALOR_MAXIMO = 10 ** 12   # un billon de pesos: mas que eso es un error de digitacion (y la base no lo guarda)


def valor_razonable(valor: int | None, que: str = "El valor") -> int | None:
    """ErrorValidacion si el numero es absurdo (evita ademas el error de la base con enteros enormes)."""
    if valor is not None and abs(valor) > VALOR_MAXIMO:
        raise ErrorValidacion(f"{que} es demasiado grande. Revise que esté bien escrito.")
    return valor


def mensaje_dia_cerrado(fecha: str) -> str:
    """Frase del 423 de la caja cerrada, con el dia como se dice en la oficina (PE-23): «La caja de hoy ya está
    cerrada…», «La caja del domingo 6 de diciembre ya está cerrada…» (con el año si no es el de hoy)."""
    hoy = hoy_local()
    cuando = "de hoy" if fecha == hoy else f"del {texto_dia(fecha, hoy) or fecha_corta(fecha)}"
    return f"La caja {cuando} ya está cerrada. Pida a la administradora que la reabra."


def _rechazar_si_cerrado(conn: sqlite3.Connection, fecha: str, usuario: dict) -> None:
    # F14: un mes cerrado no se cambia, ni siquiera la administradora (periodos.MesCerrado -> 423 con su frase)
    periodos.verificar_mes_abierto(conn, fecha)
    if usuario["rol"] != "admin" and caja_srv.dia_cerrado(conn, fecha):
        raise Rechazo(423, mensaje_dia_cerrado(fecha), cerrado="dia", fecha=fecha)


def verificar_dia_abierto(conn: sqlite3.Connection, fecha, usuario: dict, campo: str = "fecha") -> str:
    """Normaliza la fecha y responde 423 si es de un mes cerrado (para todos) o si es un cajero y la caja de ese dia
    esta cerrada (el 409 es para guias repetidas). Devuelve la fecha normalizada: guarde ESA (lo que se revisa debe
    ser lo mismo que se guarda, API-01). Llamela dentro de db.transaccion(conn), junto con la escritura."""
    fecha = normalizar_fecha(fecha, campo)
    _rechazar_si_cerrado(conn, fecha, usuario)
    return fecha


def verificar_dia_guardado(conn: sqlite3.Connection, fecha, usuario: dict) -> None:
    """Como verificar_dia_abierto, para una fecha que ya esta guardada: un dato viejo mal escrito no impide corregirlo."""
    try:
        fecha = normalizar_fecha(fecha)
    except ErrorValidacion:
        fecha = str(fecha or "").strip()
    if fecha:
        _rechazar_si_cerrado(conn, fecha, usuario)


# ---------------------------------------------------------------------------------------------------------------------
# Consultas que comparten varias areas
# ---------------------------------------------------------------------------------------------------------------------
def carpeta_para(usuario: dict, ruta: str | None) -> str:
    """Ruta de una carpeta de este PC tal como la puede ver el usuario: completa para el administrador; para el cajero,
    solo el nombre de la ultima carpeta (API-19: no ve rutas del perfil de Windows). Vacio si no hay carpeta."""
    ruta = (ruta or "").strip()
    if not ruta or usuario.get("rol") == "admin":
        return ruta
    return PureWindowsPath(ruta).name or "Carpeta de escaneos"


def movimiento_completo(conn: sqlite3.Connection, mov_id: int) -> dict:
    """Movimiento con nombres de cuenta, categoria y cliente (SQL_MOVS); 404 si no existe."""
    m = db.fila(conn, SQL_MOVS + " WHERE m.id = ?", (mov_id,))
    if not m:
        raise HTTPException(status_code=404, detail="El movimiento no existe.")
    return m
