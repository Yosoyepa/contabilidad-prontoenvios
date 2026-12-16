"""Informes: pantalla, informe del mes (y su Excel), resumen del año (y su Excel), comparativo (F17), pagos por persona
(F09), consecutivo de comprobantes (F19), revision antes de cerrar el mes (F14) y los documentos para imprimir: el
informe del mes y la relacion de entregas a la propietaria (F12).

El cajero ve los informes solo con la casilla «informes» (F15): sin ella, la pantalla y los documentos lo llevan a la
caja y la API responde 403. Sin «Cartera completa», los informes le muestran solo el total de la cartera (ni la lista
por cliente ni la hoja del Excel). La revision antes de cerrar es de la administradora (como cerrar el mes). Cerrar,
reabrir y la carpeta del mes estan en app/web/meses.py.

    GET /informes?vista=mes|anio|comparar|personas|comprobantes&anio=&mes=     pantalla
    GET /api/informes/mensual?anio=&mes=           mensual() + mes_cerrado {..., banda} o null
    GET /api/informes/mensual.xlsx?anio=&mes=      Excel del mes (excel_informes.informe_mensual)
    GET /api/informes/mensual/revision?anio=&mes=  administradora: lo que conviene revisar antes de cerrar
    GET /api/informes/anual?anio=                  los doce meses; GET /api/informes/anual.xlsx?anio= su Excel
    GET /api/informes/anios                        años con datos (y el actual)
    GET /api/informes/comparativo?anio=&mes=       F17
    GET /api/informes/beneficiarios?anio=[&mes=]   F09 (sin mes: el año)
    GET /api/informes/comprobantes?anio=&mes=      F19
    GET /imprimir/informe/{anio}/{mes}             documento «Ingresos y egresos de {mes} de {año}»
    GET /imprimir/entregas?desde=&hasta=           relacion de entregas a la propietaria (sin fechas: el mes en curso)
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from .. import db
from ..exporters import excel, excel_informes
from ..services import informes as inf_srv
from ..services import periodos
from ..services.caja import SQL_MOVS
from ..util import ANIO_MAXIMO, ANIO_MINIMO, ErrorValidacion, MESES, hoy_local, normalizar_fecha
from . import comun
from .deps import get_conn, requiere_admin, requiere_permiso, tiene_permiso, usuario_actual

router = APIRouter(dependencies=[Depends(usuario_actual)])
CON_PERMISO = [Depends(requiere_permiso("informes"))]
VISTAS = ("mes", "anio", "comparar", "personas", "comprobantes")


@router.get("/informes", response_class=HTMLResponse)
def pagina_informes(request: Request, vista: str = "mes"):
    # La pestaña llega marcada desde el servidor; el año y el mes los lee la pantalla de la misma dirección.
    return comun.pagina(request, "informes", vista=vista if vista in VISTAS else "mes")


def _anio(defecto=...):
    return Query(defecto, ge=ANIO_MINIMO, le=ANIO_MAXIMO)


def _mes():
    return Query(ge=1, le=12)


def _adjunto(nombre: str) -> dict:
    return {"Content-Disposition": f'attachment; filename="{nombre}"'}


def estado_del_mes(conn: sqlite3.Connection, anio: int, mes: int) -> dict | None:
    """El mes cerrado como lo ven las pantallas (periodos.para_pantalla), con las observaciones del cierre (quien llega
    aqui puede ver los informes) y la frase de la banda («Marzo de 2026 está cerrado desde el 3 de abril»)."""
    fila = periodos.mes_cerrado(conn, (anio, mes))
    if fila is None:
        return None
    estado = periodos.para_pantalla(fila, con_totales=True)
    estado.pop("totales", None)
    estado["banda"] = inf_srv.banda_mes_cerrado(estado)
    return estado


def excel_del_mes(conn: sqlite3.Connection, anio: int, mes: int,
                  con_cartera: bool = True) -> tuple[bytes, dict, list[dict], list[dict]]:
    """Excel del mes, y lo que se uso para armarlo: (contenido, informe, movimientos, cartera al cierre). Tambien lo
    usa la carpeta del mes (app/web/meses.py). Sin `con_cartera` (el cajero sin «Cartera completa»), sin la hoja de la
    cartera por credito."""
    inf = inf_srv.mensual(conn, anio, mes)
    movs = db.filas(conn, SQL_MOVS + " WHERE m.fecha BETWEEN ? AND ? ORDER BY m.fecha, m.id",
                    (inf["desde"], inf["hasta"]))
    cartera = inf_srv.cartera_al_lista(conn, inf["cartera_al_cierre"]["fecha"]) if con_cartera else []
    contenido = excel_informes.informe_mensual(inf, str(comun.leer_negocio(conn)), movs,
                                               inf_srv.comparativo(conn, anio, mes), cartera if con_cartera else None)
    return contenido, inf, movs, cartera


# ---------------------------------------------------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------------------------------------------------
@router.get("/api/informes/mensual", dependencies=CON_PERMISO)
def informe_mensual(anio: int = _anio(), mes: int = _mes(), conn: sqlite3.Connection = Depends(get_conn),
                    usuario: dict = Depends(usuario_actual)):
    # mes_cerrado (F14): {anio, mes, nombre, cerrado_en, cerrado_por_nombre, observaciones, banda...} o null
    # cartera: por cliente, los créditos sin pagar al último día del mes (o a hoy, si está en curso)
    # cartera_resumen: la lista corta de la pantalla (primeros clientes, «otros» y lo que no tiene cliente aparte)
    # El cajero sin «Cartera completa» (F15) recibe solo el total (cartera_al_cierre): cartera [] y cartera_resumen null
    inf = inf_srv.mensual(conn, anio, mes)
    con_cartera = tiene_permiso(conn, usuario, "cartera")
    detalle = inf_srv.cartera_al_detalle(conn, inf["cartera_al_cierre"]["fecha"]) if con_cartera else []
    return comun.json_en_hilo({**inf, "mes_cerrado": estado_del_mes(conn, anio, mes), "cartera": detalle,
                               "cartera_resumen": inf_srv.cartera_resumida(detalle) if con_cartera else None})


@router.get("/api/informes/mensual.xlsx", dependencies=CON_PERMISO)
def informe_mensual_xlsx(anio: int = _anio(), mes: int = _mes(), conn: sqlite3.Connection = Depends(get_conn),
                         usuario: dict = Depends(usuario_actual)):
    contenido, *_ = excel_del_mes(conn, anio, mes, con_cartera=tiene_permiso(conn, usuario, "cartera"))
    return Response(contenido, media_type=excel.MIME, headers=_adjunto(f"ingresos_egresos_{MESES[mes - 1]}_{anio}.xlsx"))


@router.get("/api/informes/mensual/revision")
def informe_revision(anio: int = _anio(), mes: int = _mes(), conn: sqlite3.Connection = Depends(get_conn),
                     usuario: dict = Depends(requiere_admin)):
    return comun.json_en_hilo(inf_srv.revision(conn, anio, mes))


@router.get("/api/informes/anual", dependencies=CON_PERMISO)
def informe_anual(anio: int = _anio(), conn: sqlite3.Connection = Depends(get_conn)):
    return comun.json_en_hilo(inf_srv.anual(conn, anio))


@router.get("/api/informes/anual.xlsx", dependencies=CON_PERMISO)
def informe_anual_xlsx(anio: int = _anio(), conn: sqlite3.Connection = Depends(get_conn)):
    contenido = excel_informes.informe_anual(inf_srv.anual(conn, anio), str(comun.leer_negocio(conn)))
    return Response(contenido, media_type=excel.MIME, headers=_adjunto(f"resumen_{anio}.xlsx"))


@router.get("/api/informes/anios", dependencies=CON_PERMISO)
def informe_anios(conn: sqlite3.Connection = Depends(get_conn)):
    anios = inf_srv.anios_con_datos(conn)
    actual = int(hoy_local()[:4])
    if actual not in anios:
        anios.insert(0, actual)
    return anios


@router.get("/api/informes/comparativo", dependencies=CON_PERMISO)
def informe_comparativo(anio: int = _anio(), mes: int = _mes(), conn: sqlite3.Connection = Depends(get_conn)):
    return comun.json_en_hilo(inf_srv.comparativo(conn, anio, mes))


@router.get("/api/informes/beneficiarios", dependencies=CON_PERMISO)
def informe_beneficiarios(anio: int = _anio(), mes: int | None = Query(None, ge=1, le=12),
                          conn: sqlite3.Connection = Depends(get_conn)):
    return comun.json_en_hilo(inf_srv.beneficiarios(conn, anio, mes))


@router.get("/api/informes/comprobantes", dependencies=CON_PERMISO)
def informe_comprobantes(anio: int = _anio(), mes: int = _mes(), conn: sqlite3.Connection = Depends(get_conn)):
    return comun.json_en_hilo(inf_srv.comprobantes(conn, anio, mes))


# ---------------------------------------------------------------------------------------------------------------------
# Documentos para imprimir (F12)
# ---------------------------------------------------------------------------------------------------------------------
def _sin_permiso(conn: sqlite3.Connection, usuario: dict) -> RedirectResponse | None:
    """El cajero sin la casilla «informes» va a la caja con el aviso de por qué, como con la pantalla
    (comun.ir_sin_permiso, QA1-cajero-17)."""
    if tiene_permiso(conn, usuario, "informes"):
        return None
    return comun.ir_sin_permiso("informes")


@router.get("/imprimir/informe/{anio}/{mes}", response_class=HTMLResponse)
def imprimir_informe(request: Request, anio: int = Path(ge=ANIO_MINIMO, le=ANIO_MAXIMO), mes: int = Path(ge=1, le=12),
                     conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    if (fuera := _sin_permiso(conn, usuario)) is not None:
        return fuera
    inf = inf_srv.mensual(conn, anio, mes)
    titulo = f"Ingresos y egresos de {inf['nombre_mes']} de {anio}"
    subtitulo = inf_srv.periodo_texto(inf["desde"], inf["hasta"])
    if inf["cobertura"]["nota"]:
        subtitulo += f" · {inf['cobertura']['nota']}"
    # La cartera, al último día del mes; con el mes en curso, a hoy (services.informes.mensual pone esa fecha). El
    # cajero sin «Cartera completa» (F15) ve solo el total: cartera None
    corte = inf["cartera_al_cierre"]["fecha"]
    con_cartera = tiene_permiso(conn, usuario, "cartera")
    return comun.render(request, "imprimir_informe.html", "imprimir_informe", titulo, inf=inf, subtitulo=subtitulo,
                        mes_cerrado=estado_del_mes(conn, anio, mes),
                        cartera=inf_srv.cartera_al_detalle(conn, corte) if con_cartera else None,
                        dia_cierre=inf_srv.dia_largo(corte),
                        texto_variacion=inf_srv.texto_variacion, porcentaje=inf_srv.texto_porcentaje)


@router.get("/imprimir/entregas", response_class=HTMLResponse)
def imprimir_entregas(request: Request, desde: str | None = None, hasta: str | None = None,
                      conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    if (fuera := _sin_permiso(conn, usuario)) is not None:
        return fuera
    hoy = hoy_local()
    try:
        d0 = normalizar_fecha(desde, "fecha inicial") if desde else hoy[:8] + "01"
        d1 = normalizar_fecha(hasta, "fecha final") if hasta else hoy
        if d0 > d1:
            raise ErrorValidacion(f"La fecha inicial ({inf_srv.dia_largo(d0)}) es posterior a la fecha final "
                                  f"({inf_srv.dia_largo(d1)}). Revise el periodo de la relación.")
    except ErrorValidacion as e:
        return comun.render(request, "error.html", "error", "No se pudo armar la relación", status_code=400,
                            codigo=400, mensaje=str(e))
    datos = inf_srv.entregas(conn, d0, d1)
    return comun.render(request, "imprimir_entregas.html", "imprimir_entregas", "Relación de entregas a la propietaria",
                        e=datos, subtitulo=datos["periodo"])
