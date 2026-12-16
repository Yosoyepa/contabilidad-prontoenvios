"""Bancos y Nequi: pantalla, saldos, extracto por cuenta, saldos iniciales, verificación y administración de cuentas.

El cajero ve los saldos y extractos solo con la casilla «bancos» (F15): sin ella, la pantalla lo lleva a la caja y
estas rutas responden 403. Crear y cambiar cuentas, los saldos iniciales, el ajuste al cuadre y la verificación de
saldos son de la administradora. La Caja toma las cuentas de /api/catalogos, que no se restringe.

Rutas (forma de las respuestas en app/services/cuentas.py):
    GET  /cuentas[?cuenta=<id>&desde&hasta | ?saldos=partida | ?verificar=<id>]     la pantalla
    GET  /api/cuentas/saldos[?fecha]                         lista de saldos (Inicio usa la misma)
    GET  /api/cuentas/{id}/extracto[?desde&hasta]           extracto; solo las últimas filas (REN-02)
    GET  /api/cuentas/{id}/extracto.xlsx[?desde&hasta]      el mismo extracto en Excel, con todas las filas (REN-04)
    GET  /api/cuentas/{id}/movimientos/{mov_id}             un movimiento completo del extracto (para el editor)
    GET  /api/cuentas/saldos-de-partida[?fecha]             propuestas del diálogo «Saldos iniciales» (F06)
    POST /api/cuentas/saldos-iniciales {fecha, saldos: [{cuenta_id, valor}]}
    POST /api/cuentas/{id}/ajustar-al-cuadre {fecha?}       SER-05: 409 {fecha, valor} si hay un cuadre más reciente
    GET  /api/cuentas/{id}/verificaciones                   F11
    POST /api/cuentas/{id}/verificar {fecha, saldo_real, observaciones?, punto_partida?}
    GET  /api/cuentas · POST /api/cuentas · PUT /api/cuentas/{id}   (PUT parcial; 409 {saldo, cuenta_id, nombre,
                                                             requiere: "confirmar_saldo"} al desactivar con saldo)
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel

from .. import db
from ..exporters import excel, excel_cuentas
from ..services import cuentas as cuentas_srv
from ..util import ErrorValidacion
from . import comun
from .deps import Rechazo, fecha_valida, get_conn, movimiento_completo, requiere_admin, requiere_permiso, usuario_actual

router = APIRouter(dependencies=[Depends(usuario_actual)])
CON_PERMISO = [Depends(requiere_permiso("bancos"))]
NO_EXISTE = "La cuenta no existe."


def _no_existe():
    return HTTPException(status_code=404, detail=NO_EXISTE)


def _rango(desde: str | None, hasta: str | None) -> tuple[str | None, str | None]:
    return (fecha_valida(desde, "fecha inicial") if desde else None,
            fecha_valida(hasta, "fecha final") if hasta else None)


@router.get("/cuentas", response_class=HTMLResponse)
def pagina_cuentas(request: Request):
    return comun.pagina(request, "cuentas")


@router.get("/api/cuentas/saldos", dependencies=CON_PERMISO)
def cuentas_saldos(fecha: str | None = None, conn: sqlite3.Connection = Depends(get_conn)):
    return cuentas_srv.saldos(conn, fecha_valida(fecha) if fecha else None)


@router.get("/api/cuentas/saldos-de-partida")
def cuentas_saldos_de_partida(fecha: str | None = None, conn: sqlite3.Connection = Depends(get_conn),
                              usuario: dict = Depends(requiere_admin)):
    return cuentas_srv.propuestas_partida(conn, fecha_valida(fecha, "fecha de los saldos") if fecha else None)


@router.get("/api/cuentas/{cuenta_id}/extracto", dependencies=CON_PERMISO)
def cuentas_extracto(cuenta_id: int, desde: str | None = None, hasta: str | None = None,
                     conn: sqlite3.Connection = Depends(get_conn)):
    e = cuentas_srv.extracto(conn, cuenta_id, *_rango(desde, hasta))
    if e is None:
        raise _no_existe()
    # REN-02: el JSON se arma en este hilo, no en el que atiende a todos
    return comun.json_en_hilo(e)


@router.get("/api/cuentas/{cuenta_id}/extracto.xlsx", dependencies=CON_PERMISO)
def cuentas_extracto_excel(cuenta_id: int, desde: str | None = None, hasta: str | None = None,
                           conn: sqlite3.Connection = Depends(get_conn)):
    e = cuentas_srv.extracto(conn, cuenta_id, *_rango(desde, hasta), limite=0)
    if e is None:
        raise _no_existe()
    contenido = excel_cuentas.extracto(e, comun.leer_negocio(conn)["nombre"])
    return Response(contenido, media_type=excel.MIME,
                    headers={"Content-Disposition": f'attachment; filename="{excel_cuentas.nombre_archivo(e)}"'})


@router.get("/api/cuentas/{cuenta_id}/movimientos/{mov_id}", dependencies=CON_PERMISO)
def cuentas_movimiento(cuenta_id: int, mov_id: int, conn: sqlite3.Connection = Depends(get_conn)):
    """El movimiento completo (como lo necesita el editor de movimiento) si es de esa cuenta."""
    m = movimiento_completo(conn, mov_id)
    if cuenta_id not in (m["cuenta_id"], m["cuenta_destino_id"]):
        raise HTTPException(status_code=404, detail="Ese movimiento no es de esta cuenta.")
    return m


# ---------------------------------------------------------------------------------------------------------------------
# Saldos iniciales (F06), ajuste al cuadre (SER-05) y verificación (F11): solo la administradora
# ---------------------------------------------------------------------------------------------------------------------
class SaldoInicialIn(BaseModel):
    cuenta_id: int
    valor: int | None = None
    saldo_inicial: int | None = None     # el mismo dato con el nombre de la columna (asi lo manda primer_uso.html)


class SaldosInicialesIn(BaseModel):
    fecha: str
    saldos: list[SaldoInicialIn]


@router.post("/api/cuentas/saldos-iniciales")
def guardar_saldos_iniciales(data: SaldosInicialesIn, conn: sqlite3.Connection = Depends(get_conn),
                             usuario: dict = Depends(requiere_admin)):
    """Saldos iniciales de varias cuentas a la vez (primer uso, Bancos y Nequi): todo o nada, con bitacora.
    -> {ok: true, cambiadas: N}. 400 con la frase si la fecha o un valor no sirven (ver cuentas_srv); 423 si la fecha
    es de un mes cerrado."""
    saldos = [(s.cuenta_id, s.valor if s.valor is not None else s.saldo_inicial) for s in data.saldos]
    fecha = fecha_valida(data.fecha, "fecha de los saldos") if str(data.fecha or "").strip() else data.fecha
    with db.transaccion(conn):
        cambiadas = cuentas_srv.fijar_saldos_iniciales(conn, fecha, saldos, usuario["id"])
    return {"ok": True, "cambiadas": cambiadas}


class AjusteIn(BaseModel):
    fecha: str | None = None             # el cuadre que vio la persona; si ya no es el último, 409


@router.post("/api/cuentas/{cuenta_id}/ajustar-al-cuadre")
def ajustar_al_cuadre(cuenta_id: int, data: AjusteIn | None = None, conn: sqlite3.Connection = Depends(get_conn),
                      usuario: dict = Depends(requiere_admin)):
    fecha = fecha_valida(data.fecha, "fecha del cuadre") if data and data.fecha else None
    try:
        with db.transaccion(conn):
            cuenta = cuentas_srv.ajustar_al_cuadre(conn, cuenta_id, fecha, usuario["id"])
    except cuentas_srv.CuadreMasReciente as e:
        raise Rechazo(409, str(e), fecha=e.fecha, valor=e.valor)
    if cuenta is None:
        raise _no_existe()
    return cuenta


@router.get("/api/cuentas/{cuenta_id}/verificaciones")
def cuentas_verificaciones(cuenta_id: int, conn: sqlite3.Connection = Depends(get_conn),
                           usuario: dict = Depends(requiere_admin)):
    r = cuentas_srv.verificaciones(conn, cuenta_id)
    if r is None:
        raise _no_existe()
    return r


class VerificarIn(BaseModel):
    fecha: str | None = None
    saldo_real: int | None = None
    observaciones: str | None = None
    punto_partida: bool = False


@router.post("/api/cuentas/{cuenta_id}/verificar")
def verificar_saldo(cuenta_id: int, data: VerificarIn, conn: sqlite3.Connection = Depends(get_conn),
                    usuario: dict = Depends(requiere_admin)):
    fecha = fecha_valida(data.fecha, "fecha del saldo") if str(data.fecha or "").strip() else None
    with db.transaccion(conn):
        r = cuentas_srv.verificar(conn, cuenta_id, fecha, data.saldo_real, data.observaciones, data.punto_partida,
                                  usuario["id"])
    if r is None:
        raise _no_existe()
    return r


# ---------------------------------------------------------------------------------------------------------------------
# Administración de cuentas (CF3, SER-14)
# ---------------------------------------------------------------------------------------------------------------------
class CuentaIn(BaseModel):
    """Para crear: nombre y tipo. Para cambiar: solo lo que cambia (lo que no llega queda como estaba)."""
    nombre: str | None = None
    tipo: str | None = None
    atajo: str | None = None
    activa: bool | None = None
    orden: int | None = None
    saldo_inicial: int | None = None
    fecha_saldo_inicial: str | None = None
    confirmar_saldo: bool = False        # desactivar aunque tenga saldo (sin esto: 409 con el saldo)


def _datos(data: CuentaIn) -> dict:
    return {k: getattr(data, k) for k in cuentas_srv.CAMPOS_CUENTA if k in data.model_fields_set}


def _guardar(conn: sqlite3.Connection, cuenta_id: int | None, data: CuentaIn, usuario: dict) -> dict:
    try:
        with db.transaccion(conn):
            cuenta = cuentas_srv.guardar_cuenta(conn, cuenta_id, _datos(data), usuario["id"], data.confirmar_saldo)
    except cuentas_srv.SaldoSinConfirmar as e:
        raise Rechazo(409, str(e), saldo=e.saldo, cuenta_id=e.cuenta["id"], nombre=e.cuenta["nombre"],
                      requiere="confirmar_saldo")
    except sqlite3.IntegrityError:
        raise ErrorValidacion("Ya hay una cuenta con ese nombre. Use otro nombre.")
    if cuenta is None:
        raise _no_existe()
    return cuenta


@router.get("/api/cuentas", dependencies=CON_PERMISO)
def listar_cuentas(conn: sqlite3.Connection = Depends(get_conn)):
    return db.filas(conn, "SELECT * FROM cuentas ORDER BY orden, id")


@router.post("/api/cuentas")
def crear_cuenta(data: CuentaIn, conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    return _guardar(conn, None, data, usuario)


@router.put("/api/cuentas/{cuenta_id}")
def editar_cuenta(cuenta_id: int, data: CuentaIn, conn: sqlite3.Connection = Depends(get_conn),
                  usuario: dict = Depends(requiere_admin)):
    return _guardar(conn, cuenta_id, data, usuario)
