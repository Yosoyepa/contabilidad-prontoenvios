"""Caja · mes: la vista Mes de la caja (F07) y la comparación de la caja de un día con el reporte de Certipostal (F05).

Páginas
    GET  /caja/mes/{AAAA-MM}                     la vista Mes (?dia=AAAA-MM-DD elige un día; ?comparar=AAAA-MM-DD abre
                                                 la comparación de ese día). Un mes mal escrito lleva al mes de hoy.
    (GET /caja/mes sin el mes no llega aquí: /caja/{fecha} de app/web/caja.py se registra antes y lo lleva al mes
    de hoy.)

Datos
    GET  /api/calendario?anio=&mes=              services/calendario.mes (sin anio/mes: el mes de hoy)
    GET  /api/calendario/diferencias?desde=&hasta=   services/calendario.diferencias (sin fechas: este mes hasta hoy)
         (no es /api/caja/diferencias porque /api/caja/{fecha} de app/web/caja.py se registra antes y la taparía)
    El cajero sin la casilla «informes» no recibe los totales de gastos, entregas y pagos de crédito del mes ni el
    resumen por cajero; de un día que cambió después del cierre (cambios_tras_cierre) recibe lo que debía haber al
    cerrar y ahora, sin la entrega del cierre.

Comparación con el reporte (services/conciliacion)
    GET  /api/conciliacion/{fecha}               la comparación calculada ahora, con lo que la pantalla necesita
    POST /api/conciliacion/{fecha}/reporte       archivo (.csv o .xlsx): guarda el catálogo de guías (como siempre) y
                                                 las guías del día en la comparación; devuelve la comparación y «carga»
    POST /api/conciliacion/otros-dias            {token, excluir}: las guías de otros días que traía ese archivo, en la
                                                 comparación de su día
    POST /api/conciliacion/{fecha}/observacion   {observaciones}
    POST /api/conciliacion/{fecha}/quitar        borra la comparación del día (para empezar de nuevo)
    POST /api/conciliacion/{fecha}/agregar       {guias: [{guia, valor, cuenta_id, es_credito, cliente}], token_envio}
    POST /api/conciliacion/{fecha}/usar-valor    {movimiento_id}
    POST /api/conciliacion/{fecha}/usar-guia     {movimiento_id, guia}

Quién puede: todo lo que escribe responde 423 en un mes cerrado (también a la administradora). En un día cerrado el
cajero puede cargar el reporte y anotar (no cambia la caja), pero no agregar ni corregir ventas ni quitar la
comparación (423, deps.verificar_dia_abierto).
El cajero sin la casilla «Movimientos de otros días» (F15) ve, como en la caja del día, hoy y los días anteriores que
siguen abiertos: la comparación de un día cerrado o futuro y la tabla de diferencias de cuadre le responden 403. El
calendario sí lo ve (estado y cifras de cada día), con `ve_otros_dias` en falso para que la pantalla no ofrezca abrir
lo que no puede. Por la misma regla, las guías del archivo de un día que no ve no se guardan en su comparación
(`sin_permiso` en `carga.otros_dias`, en `carga.pista` y en la respuesta de otros-dias).
"""
from __future__ import annotations

import re
import sqlite3

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from .. import claves_config, db
from ..config import Settings
from ..services import caja as caja_srv
from ..services import calendario
from ..services import conciliacion
from ..services import periodos
from ..util import ErrorValidacion, hoy_local, normalizar_fecha
from . import comun
from .deps import (Rechazo, fecha_valida, get_conn, mensaje_sin_permiso, settings, tiene_permiso, usuario_actual,
                   valor_razonable, verificar_dia_abierto)
from .subidas import POR_ARCHIVO, descartar, guardar_para_importar, leer_subida, ruta_token, runner

router = APIRouter(dependencies=[Depends(usuario_actual)])

_TOKEN = re.compile(r"[A-Za-z0-9-]{8,64}")
_SOLO_ADMIN_O_INFORMES = ("gastos", "entregas", "pagos_credito")


# ---------------------------------------------------------------------------------------------------------------------
# Página
# ---------------------------------------------------------------------------------------------------------------------
def _fecha_o_nada(valor) -> str | None:
    try:
        return normalizar_fecha(valor) if valor else None
    except ErrorValidacion:
        return None


@router.get("/caja/mes/{mes}", response_class=HTMLResponse)
def pagina_mes(mes: str, request: Request, dia: str | None = None, comparar: str | None = None):
    try:
        anio, m = calendario.leer_mes(mes)
    except ErrorValidacion:          # un mes mal escrito no llega a la plantilla
        return RedirectResponse(f"/caja/mes/{hoy_local()[:7]}", status_code=303)
    clave = calendario.clave(anio, m)
    dia, comparar = _fecha_o_nada(dia), _fecha_o_nada(comparar)
    return comun.pagina(request, "caja", plantilla="caja_mes.html", mes_inicial=clave,
                        mes_nombre=periodos.nombre_mes(anio, m),
                        dia_inicial=dia if dia and dia[:7] == clave else None,
                        comparar_inicial=comparar if comparar and comparar[:7] == clave else None)


# ---------------------------------------------------------------------------------------------------------------------
# Calendario y diferencias de cuadre
# ---------------------------------------------------------------------------------------------------------------------
@router.get("/api/calendario")
def api_calendario(anio: int | None = None, mes: int | None = None, conn: sqlite3.Connection = Depends(get_conn),
                   usuario: dict = Depends(usuario_actual)):
    hoy = hoy_local()
    if anio is None and mes is None:
        anio, mes = int(hoy[:4]), int(hoy[5:7])
    elif anio is None or mes is None:
        raise ErrorValidacion("Indique el año y el mes.")
    r = calendario.mes(conn, anio, mes, hoy)
    r["ve_informes"] = tiene_permiso(conn, usuario, "informes")
    r["ve_otros_dias"] = tiene_permiso(conn, usuario, "movimientos")
    r["aviso_diferencia"] = claves_config.leer_entero(conn, "aviso_diferencia_caja")
    if not r["ve_informes"]:            # ni el total del mes ni el de cada día (la celda lo decía en su título)
        for fila in (r["totales"], *r["dias"]):
            for campo in _SOLO_ADMIN_O_INFORMES:
                fila[campo] = None
        for d in r["dias"]:             # ni la entrega del cierre de un día que cambió después del cierre
            if d["cambios_tras_cierre"]:
                d["cambios_tras_cierre"] = {**d["cambios_tras_cierre"], "entrega_al_cerrar": None,
                                            "entrega_ahora": None}
    return comun.json_en_hilo(r)


def _sin_permiso_de_otros_dias() -> Rechazo:
    return Rechazo(403, mensaje_sin_permiso("movimientos"), permiso="movimientos")


def _ve_dia(conn: sqlite3.Connection, usuario: dict, fecha: str) -> bool:
    """F15, la misma regla que puede_ver_dia de app/web/caja.py: sin «Movimientos de otros días» el cajero ve hoy
    (aunque ya se haya cerrado) y los días anteriores que sigan abiertos en un mes abierto."""
    if usuario.get("rol") == "admin" or tiene_permiso(conn, usuario, "movimientos"):
        return True
    hoy = hoy_local()
    if fecha == hoy:
        return True
    return not (fecha > hoy or caja_srv.dia_cerrado(conn, fecha) or periodos.mes_cerrado(conn, fecha) is not None)


def _puede_ver_dia(conn: sqlite3.Connection, usuario: dict, fecha: str) -> None:
    if not _ve_dia(conn, usuario, fecha):
        raise _sin_permiso_de_otros_dias()


@router.get("/api/calendario/diferencias")
def api_diferencias(desde: str | None = None, hasta: str | None = None, conn: sqlite3.Connection = Depends(get_conn),
                    usuario: dict = Depends(usuario_actual)):
    if not tiene_permiso(conn, usuario, "movimientos"):
        raise _sin_permiso_de_otros_dias()
    hoy = hoy_local()
    r = calendario.diferencias(conn, desde or f"{hoy[:7]}-01", hasta or hoy)
    r["ve_informes"] = tiene_permiso(conn, usuario, "informes")
    if not r["ve_informes"]:
        r["por_cajero"] = []
    return r


# ---------------------------------------------------------------------------------------------------------------------
# Comparación con el reporte de Certipostal
# ---------------------------------------------------------------------------------------------------------------------
def _comparacion(conn: sqlite3.Connection, fecha: str, usuario: dict) -> dict:
    """La comparación y lo que la pantalla necesita para saber qué se puede hacer."""
    r = conciliacion.comparar(conn, fecha)
    mes_cerrado = periodos.estado(conn, fecha)
    cerrado = caja_srv.dia_cerrado(conn, fecha)
    es_admin = usuario.get("rol") == "admin"
    r.update({
        "dia_cerrado": cerrado,
        "estado_caja": calendario.estado_de_dia(conn, fecha),     # 'cerrada' | 'abierta' | 'importada' | None
        "mes_cerrado": mes_cerrado,
        "puede_cargar": mes_cerrado is None,
        "puede_corregir": mes_cerrado is None and (es_admin or not cerrado),
        "cuentas": db.filas(conn, "SELECT id, nombre, clave, tipo FROM cuentas WHERE activa = 1 ORDER BY orden, id"),
    })
    return r


class OtrosDiasIn(BaseModel):
    token: str = Field(max_length=300)
    excluir: str = Field(max_length=40)


@router.post("/api/conciliacion/otros-dias")
def api_otros_dias(data: OtrosDiasIn, conn: sqlite3.Connection = Depends(get_conn),
                   s: Settings = Depends(settings), usuario: dict = Depends(usuario_actual)):
    from ..importers.common import sha256_archivo

    excluir = fecha_valida(data.excluir)
    p = ruta_token(s, data.token)
    libro = conciliacion.leer_archivo(p)
    _, otros, _ = conciliacion.separar(libro.guias, excluir)
    # F15: sin «Movimientos de otros días», solo en los días que el cajero puede abrir
    sin_permiso = sorted(f for f in otros if f != excluir and not _ve_dia(conn, usuario, f))
    otros = {f: gs for f, gs in otros.items() if f not in sin_permiso}
    importacion_id = db.escalar(conn, "SELECT id FROM importaciones WHERE sha256 = ? AND plantilla = "
                                      "'reporte_plataforma' AND deshecha = 0 ORDER BY id DESC LIMIT 1",
                                (sha256_archivo(p),))
    with db.transaccion(conn):
        r = conciliacion.guardar_otros_dias(conn, otros, archivo=p.name, importacion_id=importacion_id,
                                            usuario_id=usuario["id"], excluir=excluir)
    return {**r, "sin_permiso": sin_permiso}


def _dia(conn: sqlite3.Connection, fecha: str, usuario: dict) -> str:
    """La fecha normalizada, si la persona puede ver ese día (F15)."""
    fecha = fecha_valida(fecha)
    _puede_ver_dia(conn, usuario, fecha)
    return fecha


@router.get("/api/conciliacion/{fecha}")
def api_comparacion(fecha: str, conn: sqlite3.Connection = Depends(get_conn),
                    usuario: dict = Depends(usuario_actual)):
    return comun.json_en_hilo(_comparacion(conn, _dia(conn, fecha, usuario), usuario))


@router.post("/api/conciliacion/{fecha}/reporte")
def api_cargar_reporte(fecha: str, archivo: UploadFile = File(...), conn: sqlite3.Connection = Depends(get_conn),
                       s: Settings = Depends(settings), usuario: dict = Depends(usuario_actual)):
    fecha = _dia(conn, fecha, usuario)
    if fecha > hoy_local():
        raise ErrorValidacion("Ese día todavía no llega: compare la caja de hoy o de un día anterior.")
    periodos.verificar_mes_abierto(conn, fecha)            # antes de guardar nada
    importador = runner()
    nombre, contenido = leer_subida(archivo, POR_ARCHIVO["reporte"], "reporte.csv")
    token, nuevo = guardar_para_importar(s, contenido, nombre)
    p = ruta_token(s, token)
    try:
        if importador.detectar_plantilla(p) != "reporte_plataforma":
            raise ErrorValidacion(conciliacion.NO_ES_REPORTE)
        libro = conciliacion.leer_archivo(p)
        if not libro.guias:
            raise ErrorValidacion("El reporte no tiene guías.")
    except ErrorValidacion:
        if nuevo:
            descartar(s, token)
        raise
    del_dia, otros, sin_fecha = conciliacion.separar(libro.guias, fecha)
    # El catálogo de guías (la pistola llena destino y valor) se guarda como siempre, con su propia transacción
    resumen = importador.commit(conn, p, {"nombre_archivo": nombre}, usuario["id"])
    cerrados = periodos.cerrados(conn)
    carga = {
        "archivo": nombre, "token": token, "guias_archivo": len(libro.guias), "guias_dia": len(del_dia),
        "nuevas": 0, "ya_estaban": 0, "sin_fecha": sin_fecha,
        "otros_dias": [{"fecha": f, "guias": len(gs), "valor": sum(max(int(g.get("valor") or 0), 0) for g in gs),
                        "comparado": bool(db.escalar(conn, "SELECT 1 FROM conciliaciones WHERE fecha = ?", (f,))),
                        "mes_cerrado": periodos.anio_mes(f) in cerrados,
                        "sin_permiso": not _ve_dia(conn, usuario, f)} for f, gs in otros.items()],
        "advertencias": list(libro.advertencias)[:5],
        "catalogo": {"nuevas": resumen.get("guias_nuevas", 0), "actualizadas": resumen.get("guias_actualizadas", 0)},
        "pista": None,
    }
    if del_dia:
        with db.transaccion(conn):
            g = conciliacion.guardar_reporte(conn, fecha, del_dia, archivo=nombre,
                                             importacion_id=resumen.get("importacion_id"), usuario_id=usuario["id"])
        carga.update(nuevas=g["nuevas"], ya_estaban=g["ya_estaban"])
        if sin_fecha == len(del_dia):
            pista = conciliacion.pista_de_fecha(conn, fecha, del_dia)
            if pista:          # F15: el cajero que no ve ese día no puede pasarle el reporte (403)
                pista["sin_permiso"] = not _ve_dia(conn, usuario, pista["fecha"])
            carga["pista"] = pista
    return comun.json_en_hilo({**_comparacion(conn, fecha, usuario), "carga": carga})


class ObservacionIn(BaseModel):
    observaciones: str | None = Field(default=None, max_length=2000)


@router.post("/api/conciliacion/{fecha}/observacion")
def api_observacion(fecha: str, data: ObservacionIn, conn: sqlite3.Connection = Depends(get_conn),
                    usuario: dict = Depends(usuario_actual)):
    fecha = _dia(conn, fecha, usuario)
    with db.transaccion(conn):
        conciliacion.guardar_observacion(conn, fecha, data.observaciones, usuario["id"])
    return comun.json_en_hilo(_comparacion(conn, fecha, usuario))


@router.post("/api/conciliacion/{fecha}/quitar")
def api_quitar(fecha: str, conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    _dia(conn, fecha, usuario)
    with db.transaccion(conn):
        fecha = verificar_dia_abierto(conn, fecha, usuario)
        conciliacion.quitar(conn, fecha, usuario["id"])
    return comun.json_en_hilo(_comparacion(conn, fecha, usuario))


class GuiaParaAgregar(BaseModel):
    guia: str = Field(max_length=60)
    valor: int
    cuenta_id: int | None = None
    es_credito: bool = False
    cliente: str | None = Field(default=None, max_length=200)


class AgregarIn(BaseModel):
    guias: list[GuiaParaAgregar] = Field(max_length=5000)
    token_envio: str | None = None


def _token(valor: str | None) -> str | None:
    if valor is None or valor == "":
        return None
    if not _TOKEN.fullmatch(valor):
        raise ErrorValidacion("El envío no es válido. Recargue la página e intente de nuevo.")
    return valor


@router.post("/api/conciliacion/{fecha}/agregar")
def api_agregar(fecha: str, data: AgregarIn, conn: sqlite3.Connection = Depends(get_conn),
                usuario: dict = Depends(usuario_actual)):
    _dia(conn, fecha, usuario)
    token = _token(data.token_envio)
    for g in data.guias:
        valor_razonable(g.valor, f"El valor de la guía {g.guia}")
    with db.transaccion(conn):     # día abierto, guías ya registradas y escritura, juntos
        fecha = verificar_dia_abierto(conn, fecha, usuario)
        r = conciliacion.agregar(conn, fecha, [g.model_dump() for g in data.guias], usuario["id"], token)
    return comun.json_en_hilo({**_comparacion(conn, fecha, usuario), "resultado": r})


class UsarValorIn(BaseModel):
    movimiento_id: int


@router.post("/api/conciliacion/{fecha}/usar-valor")
def api_usar_valor(fecha: str, data: UsarValorIn, conn: sqlite3.Connection = Depends(get_conn),
                   usuario: dict = Depends(usuario_actual)):
    _dia(conn, fecha, usuario)
    with db.transaccion(conn):
        fecha = verificar_dia_abierto(conn, fecha, usuario)
        m = conciliacion.usar_valor(conn, fecha, data.movimiento_id, usuario["id"])
    return comun.json_en_hilo({**_comparacion(conn, fecha, usuario), "movimiento": m})


class UsarGuiaIn(BaseModel):
    movimiento_id: int
    guia: str = Field(max_length=60)


@router.post("/api/conciliacion/{fecha}/usar-guia")
def api_usar_guia(fecha: str, data: UsarGuiaIn, conn: sqlite3.Connection = Depends(get_conn),
                  usuario: dict = Depends(usuario_actual)):
    _dia(conn, fecha, usuario)
    with db.transaccion(conn):
        fecha = verificar_dia_abierto(conn, fecha, usuario)
        m = conciliacion.usar_guia(conn, fecha, data.movimiento_id, data.guia, usuario["id"])
    return comun.json_en_hilo({**_comparacion(conn, fecha, usuario), "movimiento": m})
