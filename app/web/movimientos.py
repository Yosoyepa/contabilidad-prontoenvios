"""Movimientos: pantalla, registrar, ver, editar, anular, restaurar, buscar, exportar a Excel, imprimir el listado y
clasificar gastos (F09).

Registrar (API-04, SER-01), dentro de una sola transaccion:
  1. si llega `token_envio` (identificador que la pantalla genera al abrir el formulario) y ya hay un movimiento con
     ese token, se devuelve ese mismo movimiento (un doble clic o un reintento no lo duplica);
  2. dia abierto, con la fecha ya normalizada (API-01): 423 si el mes esta cerrado (para todos, F14) o si es un
     cajero y la caja de ese dia esta cerrada;
  3. guia ya registrada (409, salvo permitir_duplicado), con {guia, fecha, movimiento_id, valor} al lado de la frase;
  4. se guarda. Si la persona eligio una categoria distinta de la que pone el programa, queda «revisada» (F09).

Ver y editar (MV9, SER-13, SER-04):
  GET /api/movimientos/{id} -> el movimiento (SQL_MOVS) con `creado_por_nombre` y `limites` {editable, motivo,
  campos_fijos {campo: razon}, anulable, motivo_anular, restaurable, motivo_restaurar, creditos, pagado_con,
  mes_cerrado}: lo que el servidor rechazaria, con la frase, para que el editor lo muestre antes. Para el cajero, la
  caja cerrada de ese dia tambien.
  PUT: dia de antes y dia nuevo abiertos; guia repetida si la guia cambio (409, como al registrar); el resto lo
  revisa services/movimientos.actualizar, tambien el pago de creditos venga de donde venga (SER-13, PE-30). Anular:
  la entrega del cierre no se anula aparte (se anula sola al reabrir la caja). Restaurar: 409 si la guia se registro
  otra vez mientras estaba anulado ({permitir_duplicado} sigue); el pago que solto sus creditos al anularse no se
  restaura (PE-31).

Buscar, exportar e imprimir (F15, R2-11): el cajero sin la casilla «movimientos» no tiene la pantalla Movimientos (no
esta en su menu y /movimientos lo lleva a /caja?sin-permiso=movimientos: comun.pagina); lo de hoy lo ve en la Caja del
dia. La lista, el Excel y el impreso son ademas la red de seguridad del servidor: a el le dan solo los movimientos de
hoy y los que registro el mismo (la lista lo dice con solo_hoy_y_propios = true; si llega asi con la pantalla abierta,
porque le apagaron la casilla, movimientos.js va a la caja como al recargar); ningun filtro lo esquiva.
  tipo: ingreso (entro dinero: ventas de contado, pagos de credito y otros ingresos) | gasto | entrega (a la
  propietaria, tambien la del cierre de caja) | credito (ventas a credito) | transferencia (traslados) | egreso
  (gastos y entregas: el filtro anterior). Las entregas no son gastos (ui.md G19).
  GET /api/movimientos -> {filas, n, pagina, paginas, por_pagina, totales {n, ingresos, gastos, entregas, egresos,
  creditos, transferencias, anulados}, conteos {todos, ingreso, gasto, entrega, credito, transferencia},
  tercero {id, nombre, tipo} | null, desde, hasta, solo_hoy_y_propios}. Los totales son del filtro completo (todas las
  paginas) y no suman lo anulado; los conteos son por tipo, con los demas filtros puestos. Las filas no traen
  token_envio (PE-40). importacion=<id>: solo lo que trajo ese archivo («Ver movimientos» de Importar, PE-38).
  GET /api/movimientos/exportar (Excel) y GET /imprimir/movimientos (documento F12): exactamente lo filtrado.

Clasificar gastos (F09, solo administracion; services/gastos.py):
  GET  /movimientos/clasificar[?desde&hasta&categoria | ?regla=<id>]   la pantalla
  GET  /api/gastos/grupos?desde&hasta&categoria=sin|todas|<id>         grupos de mayor a menor
  POST /api/gastos/clasificar {ids, categoria_id, tercero_nombre?, tercero_tipo?, recordar?, patron?}
  POST /api/gastos/deshacer {lote}
  GET  /api/reglas/{id}/coincidencias                                   lo que esa palabra clave cambiaria
  POST /api/reglas/{id}/aplicar {ids}                                   «Aplicar también a esos»
"""
from __future__ import annotations

import math
import re
import sqlite3
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel

from .. import db
from ..exporters import excel
from ..services import buscar, gastos
from ..services import movimientos as mv
from ..services import terceros as terceros_srv
from ..services.buscar import VALOR_MAXIMO
from ..services.caja import SQL_MOVS, dia_cerrado
from ..services.categorizar import Categorizador
from ..services.pendientes import texto_dia
from ..util import (MESES, ErrorValidacion, fecha_corta, fecha_larga, hoy_local, limpiar_texto, normalizar_guia,
                    pesos)
from . import comun
from .deps import (Rechazo, fecha_valida, get_conn, mensaje_dia_cerrado, mensaje_sin_permiso, movimiento_completo,
                   requiere_admin, tiene_permiso, usuario_actual, valor_razonable, verificar_dia_abierto,
                   verificar_dia_guardado)

router = APIRouter(dependencies=[Depends(usuario_actual)])

ORIGENES_PERMITIDOS = ("manual", "escaner", "reporte")
_TOKEN = re.compile(r"[0-9A-Za-z_.:\-]{8,100}")
TIPOS_FILTRO = ("ingreso", "gasto", "entrega", "credito", "transferencia", "egreso")
ORDENES = {"reciente": "m.fecha DESC, m.id DESC", "antiguo": "m.fecha, m.id",
           "mayor": "m.valor DESC, m.fecha DESC, m.id DESC", "menor": "m.valor, m.fecha DESC, m.id DESC"}
MAX_IMPRESION = 5000


# ---------------------------------------------------------------- pantallas
def _catalogos(conn: sqlite3.Connection) -> dict:
    """Cuentas y categorias para los filtros, tambien las desactivadas (lo viejo se sigue buscando)."""
    return {
        "cuentas": db.filas(conn, "SELECT id, nombre, tipo, clave, activa FROM cuentas ORDER BY activa DESC, orden, id"),
        "categorias": db.filas(conn, """SELECT id, nombre, tipo, clave, activa FROM categorias
                                        ORDER BY tipo DESC, activa DESC, nombre"""),
    }


@router.get("/movimientos", response_class=HTMLResponse)
def pagina_movimientos(request: Request, conn: sqlite3.Connection = Depends(get_conn)):
    return comun.pagina(request, "movimientos", **_catalogos(conn))


@router.get("/movimientos/clasificar", response_class=HTMLResponse)
def pagina_clasificar(request: Request, conn: sqlite3.Connection = Depends(get_conn)):
    usuario = getattr(request.state, "usuario", None)
    if not usuario or usuario.get("rol") != "admin":
        return RedirectResponse(comun.DESTINO_SIN_PERMISO, status_code=303)
    categorias = db.filas(conn, """SELECT id, nombre, clave FROM categorias WHERE tipo = 'egreso' AND activa = 1
                                   ORDER BY nombre""")
    return comun.render(request, "clasificar.html", "movimientos", "Clasificar gastos", categorias=categorias,
                        comodines=list(gastos.CATEGORIAS_COMODIN))


# ---------------------------------------------------------------- registrar
class MovimientoIn(BaseModel):
    fecha: str
    tipo: str
    valor: int
    cuenta_id: int | None = None
    cuenta_destino_id: int | None = None
    categoria_id: int | None = None
    es_credito: bool = False
    guia: str | None = None
    orden: str | None = None
    comprobante: str | None = None
    tercero_id: int | None = None
    tercero_nombre: str | None = None
    # Tipo con que se crea el tercero de tercero_nombre si no existe (cliente, proveedor, empleado, otro). Sin el:
    # cliente en una venta y proveedor en un gasto (F09: a quien se le paga no es un cliente).
    tercero_tipo: str | None = None
    destino: str | None = None
    destinatario: str | None = None
    descripcion: str | None = None
    origen: str = "manual"
    permitir_duplicado: bool = False
    token_envio: str | None = None


def _categoria_automatica(conn: sqlite3.Connection, data: MovimientoIn) -> int | None:
    texto = " ".join(filter(None, [data.descripcion, data.orden]))
    defecto = "envios" if data.tipo == "ingreso" else None
    return Categorizador(conn).categoria_para(texto, data.tipo, defecto)


def _preparar(conn: sqlite3.Connection, data: MovimientoIn, fecha: str) -> dict:
    campos = data.model_dump(exclude={"tercero_nombre", "tercero_tipo", "origen", "permitir_duplicado",
                                      "token_envio"})
    campos["fecha"] = fecha
    if data.valor <= 0:
        raise ErrorValidacion("Escriba un valor mayor que cero.")
    valor_razonable(data.valor)
    if not campos.get("tercero_id") and limpiar_texto(data.tercero_nombre):
        tipo = data.tercero_tipo or terceros_srv.tipo_para_movimiento(data.tipo)
        campos["tercero_id"] = terceros_srv.obtener_o_crear(conn, data.tercero_nombre, tipo=tipo)
    if data.es_credito and not campos.get("tercero_id"):
        raise ErrorValidacion("Para una venta a crédito escriba el nombre del cliente.")
    if data.tipo != "transferencia" and not campos.get("categoria_id"):
        campos["categoria_id"] = _categoria_automatica(conn, data)
    return campos


def _token(data: MovimientoIn) -> str | None:
    token = (data.token_envio or "").strip()
    if not token:
        return None
    if not _TOKEN.fullmatch(token):
        raise ErrorValidacion("El identificador del envío no es válido. Recargue la página e intente de nuevo.")
    return token


def guia_ya_registrada(conn: sqlite3.Connection, guia: str, excluir_id: int | None = None) -> dict | None:
    """Venta (no pago de creditos) vigente con esa guia: {id, fecha, valor}. `excluir_id`: el movimiento que se esta
    editando o restaurando."""
    return db.fila(conn, """SELECT id, fecha, valor FROM movimientos WHERE guia = ? AND tipo = 'ingreso'
                            AND anulado = 0 AND id <> ? AND COALESCE(categoria_id, 0) NOT IN
                            (SELECT id FROM categorias WHERE clave = 'recaudo') ORDER BY fecha, id LIMIT 1""",
                   (guia, excluir_id or 0))


def _rechazar_guia_repetida(conn: sqlite3.Connection, guia: str | None, excluir_id: int | None = None) -> None:
    if not guia:
        return
    previo = guia_ya_registrada(conn, guia, excluir_id)
    if previo:
        # El dia como se dice en la oficina (PE-36): «hoy» o «el viernes 5 de diciembre» (el año, si no es el de hoy)
        hoy = hoy_local()
        cuando = "hoy" if previo["fecha"] == hoy else "el " + texto_dia(previo["fecha"], hoy)
        raise Rechazo(409, f"La guía {guia} ya se registró {cuando} por {pesos(previo['valor'])}.",
                      guia=guia, fecha=previo["fecha"], movimiento_id=previo["id"], valor=previo["valor"])


def _es_pago_de_credito(conn: sqlite3.Connection, categoria_id: int | None) -> bool:
    return bool(categoria_id) and db.escalar(conn, "SELECT clave FROM categorias WHERE id = ?",
                                             (categoria_id,)) == "recaudo"


@router.post("/api/movimientos")
def crear_movimiento(data: MovimientoIn, conn: sqlite3.Connection = Depends(get_conn),
                     usuario: dict = Depends(usuario_actual)):
    token = _token(data)
    origen = data.origen if data.origen in ORIGENES_PERMITIDOS else "manual"
    with db.transaccion(conn):
        mid = db.escalar(conn, "SELECT id FROM movimientos WHERE token_envio = ?", (token,)) if token else None
        if mid is None:
            fecha = verificar_dia_abierto(conn, data.fecha, usuario)
            guia = normalizar_guia(data.guia)
            if data.tipo == "ingreso" and not data.permitir_duplicado and not _es_pago_de_credito(conn, data.categoria_id):
                _rechazar_guia_repetida(conn, guia)
            # F09: la categoria la eligio la persona si llego una distinta de la que pondria el programa
            revisada = bool(data.categoria_id and data.tipo != "transferencia"
                            and data.categoria_id != _categoria_automatica(conn, data))
            mid = mv.crear(conn, creado_por=usuario["id"], origen=origen, **_preparar(conn, data, fecha))
            if token or revisada:
                conn.execute("UPDATE movimientos SET token_envio = COALESCE(?, token_envio), categoria_revisada = ? "
                             "WHERE id = ?", (token, 1 if revisada else 0, mid))
    return movimiento_completo(conn, mid)


# ---------------------------------------------------------------- ver, editar, anular, restaurar
def _solo_hoy_y_propios(conn: sqlite3.Connection, usuario: dict) -> bool:
    """F15: sin la casilla «movimientos», al cajero se le dan solo los de hoy y los que registro el mismo (la red de
    seguridad del servidor: la pantalla Movimientos no es para el, R2-11)."""
    return not tiene_permiso(conn, usuario, "movimientos")


def _actual(conn: sqlite3.Connection, mov_id: int, usuario: dict) -> dict:
    actual = mv.obtener(conn, mov_id)
    if not actual:
        raise HTTPException(status_code=404, detail="El movimiento no existe.")
    verificar_dia_guardado(conn, actual["fecha"], usuario)
    return actual


def _caja_cerrada_para(conn: sqlite3.Connection, m: dict, usuario: dict) -> str | None:
    """Frase si es un cajero y la caja de ese dia esta cerrada (lo mismo que responderia el servidor con 423)."""
    if usuario.get("rol") == "admin":
        return None
    try:
        fecha = fecha_valida(m["fecha"])
    except ErrorValidacion:
        return None
    return mensaje_dia_cerrado(fecha) if dia_cerrado(conn, fecha) else None


@router.get("/api/movimientos/exportar")
def exportar_movimientos(desde: str | None = None, hasta: str | None = None, tipo: str | None = None,
                         cuenta_id: int | None = None, categoria_id: int | None = None,
                         tercero_id: int | None = None, q: str | None = None, estado: str | None = None,
                         soporte: str | None = None, valor_min: int | None = Query(None, ge=0, le=VALOR_MAXIMO),
                         orden: str | None = None, importacion: int | None = None,
                         conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    where, params = _filtro_movimientos(conn, desde, hasta, tipo, cuenta_id, categoria_id, tercero_id, q, estado,
                                        usuario["id"] if _solo_hoy_y_propios(conn, usuario) else None, soporte,
                                        valor_min, importacion)
    filas = db.filas(conn, SQL_MOVS + f" WHERE {where} ORDER BY m.fecha, m.id LIMIT 200000", params)
    inicio = fecha_valida(desde) if desde else "inicio"
    fin = fecha_valida(hasta) if hasta else "hoy"
    return Response(excel.movimientos(filas), media_type=excel.MIME,
                    headers={"Content-Disposition": f'attachment; filename="movimientos_{inicio}_{fin}.xlsx"'})


@router.get("/api/movimientos/{mov_id}")
def ver_movimiento(mov_id: int, conn: sqlite3.Connection = Depends(get_conn),
                   usuario: dict = Depends(usuario_actual)):
    m = movimiento_completo(conn, mov_id)
    # El cajero sin la casilla «movimientos»: los de hoy, los suyos y los que tienen guia (Buscar guia los muestra)
    if (_solo_hoy_y_propios(conn, usuario) and m["fecha"] != hoy_local() and m["creado_por"] != usuario["id"]
            and not m["guia"]):
        raise Rechazo(403, mensaje_sin_permiso("movimientos"), permiso="movimientos")
    limites = mv.limites(conn, m)
    frase = _caja_cerrada_para(conn, m, usuario)
    if frase and not limites["mes_cerrado"]:
        limites.update(editable=False, motivo=frase, anulable=False, motivo_anular=frase if not m["anulado"] else None,
                       restaurable=False, motivo_restaurar=frase if m["anulado"] else None)
    m["limites"] = limites
    m["creado_por_nombre"] = db.escalar(conn, "SELECT nombre FROM usuarios WHERE id = ?", (m["creado_por"],)) \
        if m.get("creado_por") else None
    return m


@router.put("/api/movimientos/{mov_id}")
def editar_movimiento(mov_id: int, data: MovimientoIn, conn: sqlite3.Connection = Depends(get_conn),
                      usuario: dict = Depends(usuario_actual)):
    with db.transaccion(conn):
        actual = _actual(conn, mov_id, usuario)
        fecha = verificar_dia_abierto(conn, data.fecha, usuario)
        campos = _preparar(conn, data, fecha)
        # SER-13 (PE-30): lo que no cambia en un pago de creditos lo revisa services/movimientos.actualizar
        pago = actual["origen"] == "cobro" or mv.tiene_creditos(conn, mov_id)
        guia = normalizar_guia(data.guia)
        # SER-13: una guia que cambia a otra ya registrada se confirma como al registrar (no en el pago de creditos)
        if (data.tipo == "ingreso" and guia and guia != normalizar_guia(actual["guia"]) and not data.permitir_duplicado
                and not pago and not _es_pago_de_credito(conn, campos.get("categoria_id"))):
            _rechazar_guia_repetida(conn, guia, mov_id)
        mv.actualizar(conn, mov_id, campos, usuario["id"])
        if data.tipo != "transferencia" and not pago:
            if data.categoria_id and data.categoria_id != actual["categoria_id"]:
                conn.execute("UPDATE movimientos SET categoria_revisada = 1 WHERE id = ?", (mov_id,))
            elif not data.categoria_id:      # «La pone el programa»
                conn.execute("UPDATE movimientos SET categoria_revisada = 0 WHERE id = ?", (mov_id,))
    return movimiento_completo(conn, mov_id)


class AnularIn(BaseModel):
    motivo: str | None = None


@router.post("/api/movimientos/{mov_id}/anular")
def anular_movimiento(mov_id: int, data: AnularIn, conn: sqlite3.Connection = Depends(get_conn),
                      usuario: dict = Depends(usuario_actual)):
    with db.transaccion(conn):
        actual = _actual(conn, mov_id, usuario)
        razon = mv.razon_no_anulable(actual) if not actual["anulado"] else None
        if razon:      # SER-04: la entrega del cierre se anula al reabrir la caja (caja.reabrir llama a mv.anular)
            raise ErrorValidacion(razon)
        mv.anular(conn, mov_id, data.motivo, usuario["id"])
    return movimiento_completo(conn, mov_id)


class RestaurarIn(BaseModel):
    permitir_duplicado: bool = False


@router.post("/api/movimientos/{mov_id}/restaurar")
def restaurar_movimiento(mov_id: int, data: RestaurarIn | None = None, conn: sqlite3.Connection = Depends(get_conn),
                         usuario: dict = Depends(usuario_actual)):
    permitir = bool(data and data.permitir_duplicado)
    with db.transaccion(conn):
        actual = _actual(conn, mov_id, usuario)
        # la guia repetida solo se pregunta si se puede restaurar (el pago de creditos no: PE-31)
        if (actual["anulado"] and actual["tipo"] == "ingreso" and actual["guia"] and not permitir
                and not mv.razon_no_restaurable(actual) and not _es_pago_de_credito(conn, actual["categoria_id"])):
            _rechazar_guia_repetida(conn, actual["guia"], mov_id)
        mv.restaurar(conn, mov_id, usuario["id"])
    return movimiento_completo(conn, mov_id)


# ---------------------------------------------------------------- busqueda
# Entrega = egreso a la propietaria o la entrega del cierre de caja; gasto = el resto de los egresos (la regla de los
# informes y de /api/pendientes: las entregas no son gastos).
_PROPIETARIA = "(SELECT id FROM categorias WHERE clave = 'propietaria')"
_ENTREGA = (f"(m.tipo = 'egreso' AND (COALESCE(m.origen, '') = 'cierre' OR COALESCE(m.categoria_id, 0) IN "
            f"{_PROPIETARIA}))")
_GASTO = f"(m.tipo = 'egreso' AND m.es_credito = 0 AND NOT {_ENTREGA})"
_INGRESO = "(m.tipo = 'ingreso' AND m.es_credito = 0)"
_CREDITO = "(m.es_credito = 1)"
_TRASLADO = "(m.tipo = 'transferencia')"
_CONDICION_TIPO = {"ingreso": _INGRESO, "gasto": _GASTO, "entrega": _ENTREGA, "credito": _CREDITO,
                   "transferencia": _TRASLADO, "egreso": "(m.tipo = 'egreso')"}
_CON_SOPORTE = "EXISTS (SELECT 1 FROM adjuntos a WHERE a.movimiento_id = m.id AND a.borrado_en IS NULL)"


def _filtro_movimientos(conn: sqlite3.Connection, desde: str | None, hasta: str | None, tipo: str | None,
                        cuenta_id: int | None, categoria_id: int | None, tercero_id: int | None, q: str | None,
                        estado: str | None, propios_de: int | None = None, soporte: str | None = None,
                        valor_min: int | None = None, importacion: int | None = None) -> tuple[str, list]:
    """WHERE de la busqueda (movimientos `m` con LEFT JOIN terceros `t`). tipo: ver TIPOS_FILTRO (otro valor: todos).
    soporte: sin | con. q: la misma comparacion del buscador de arriba (services/buscar.condicion_movimientos: sin
    tildes ni mayusculas, guia, codigo de barras, valor escrito). estado: vigentes (por defecto) | anulados | todos.
    importacion: solo lo que trajo ese archivo (PE-38; «Ver movimientos» de Importar)."""
    cond, params = ["1 = 1"], []
    if importacion:
        cond.append("m.importacion_id = ?"); params.append(importacion)
    if propios_de is not None:
        cond.append("(m.fecha = ? OR m.creado_por = ?)"); params += [hoy_local(), propios_de]
    if desde:
        cond.append("m.fecha >= ?"); params.append(fecha_valida(desde, "fecha inicial"))
    if hasta:
        cond.append("m.fecha <= ?"); params.append(fecha_valida(hasta, "fecha final"))
    if tipo in _CONDICION_TIPO:
        cond.append(_CONDICION_TIPO[tipo])
    if cuenta_id:
        cond.append("(m.cuenta_id = ? OR m.cuenta_destino_id = ?)"); params += [cuenta_id, cuenta_id]
    if categoria_id:
        cond.append("m.categoria_id = ?"); params.append(categoria_id)
    if tercero_id:
        cond.append("m.tercero_id = ?"); params.append(tercero_id)
    if soporte == "sin":
        cond.append("NOT " + _CON_SOPORTE)
    elif soporte == "con":
        cond.append(_CON_SOPORTE)
    if valor_min:
        cond.append("m.valor >= ?"); params.append(valor_min)
    busqueda = buscar.condicion_movimientos(conn, q)
    if busqueda:
        cond.append(busqueda[0]); params += busqueda[1]
    if estado == "anulados":
        cond.append("m.anulado = 1")
    elif estado != "todos":
        cond.append("m.anulado = 0")
    return " AND ".join(cond), params


_SQL_RESUMEN = f"""
SELECT COUNT(*) AS todos,
       COALESCE(SUM(CASE WHEN {_INGRESO} THEN 1 END), 0) AS n_ingreso,
       COALESCE(SUM(CASE WHEN {_GASTO} THEN 1 END), 0) AS n_gasto,
       COALESCE(SUM(CASE WHEN {_ENTREGA} THEN 1 END), 0) AS n_entrega,
       COALESCE(SUM(CASE WHEN {_CREDITO} THEN 1 END), 0) AS n_credito,
       COALESCE(SUM(CASE WHEN {_TRASLADO} THEN 1 END), 0) AS n_transferencia,
       COALESCE(SUM(CASE WHEN m.anulado = 1 THEN 1 END), 0) AS n_anulados,
       COALESCE(SUM(CASE WHEN m.anulado = 0 AND {_INGRESO} THEN m.valor END), 0) AS ingresos,
       COALESCE(SUM(CASE WHEN m.anulado = 0 AND {_GASTO} THEN m.valor END), 0) AS gastos,
       COALESCE(SUM(CASE WHEN m.anulado = 0 AND {_ENTREGA} THEN m.valor END), 0) AS entregas,
       COALESCE(SUM(CASE WHEN m.anulado = 0 AND {_CREDITO} THEN m.valor END), 0) AS creditos,
       COALESCE(SUM(CASE WHEN m.anulado = 0 AND {_TRASLADO} THEN m.valor END), 0) AS transferencias
FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id WHERE """

# Que sumas cuentan para cada tipo de la lista (los tipos no se cruzan: cada movimiento es de uno solo)
_SUMAS_DEL_TIPO = {None: ("ingresos", "gastos", "entregas", "creditos", "transferencias"),
                   "ingreso": ("ingresos",), "gasto": ("gastos",), "entrega": ("entregas",),
                   "egreso": ("gastos", "entregas"), "credito": ("creditos",), "transferencia": ("transferencias",)}
_CONTEOS_DEL_TIPO = {"ingreso": ("n_ingreso",), "gasto": ("n_gasto",), "entrega": ("n_entrega",),
                     "egreso": ("n_gasto", "n_entrega"), "credito": ("n_credito",),
                     "transferencia": ("n_transferencia",)}


def resumen_movimientos(conn: sqlite3.Connection, where_sin_tipo: str, params: list, tipo: str | None) -> dict:
    """Conteos por tipo (con los demas filtros) y totales del tipo elegido. Un solo recorrido de la tabla."""
    r = db.fila(conn, _SQL_RESUMEN + where_sin_tipo, params)
    tipo = tipo if tipo in _CONTEOS_DEL_TIPO else None
    sumas = _SUMAS_DEL_TIPO[tipo]
    totales = {k: (r[k] if k in sumas else 0) for k in _SUMAS_DEL_TIPO[None]}
    totales["egresos"] = totales["gastos"] + totales["entregas"]
    n = sum(r[k] for k in _CONTEOS_DEL_TIPO[tipo]) if tipo else r["todos"]
    if tipo:
        # anulados del tipo elegido: una consulta chica solo si hay anulados en el filtro
        anulados = db.escalar(conn, f"SELECT COUNT(*) FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id "
                                    f"WHERE {where_sin_tipo} AND m.anulado = 1 AND {_CONDICION_TIPO[tipo]}",
                              params) if r["n_anulados"] else 0
    else:
        anulados = r["n_anulados"]
    totales.update(n=n, anulados=anulados)
    conteos = {"todos": r["todos"], "ingreso": r["n_ingreso"], "gasto": r["n_gasto"], "entrega": r["n_entrega"],
               "credito": r["n_credito"], "transferencia": r["n_transferencia"]}
    return {"totales": totales, "conteos": conteos}


def _tercero(conn: sqlite3.Connection, tercero_id: int | None) -> dict | None:
    if not tercero_id:
        return None
    return db.fila(conn, "SELECT id, nombre, tipo FROM terceros WHERE id = ?", (tercero_id,))


@router.get("/api/movimientos")
def listar_movimientos(desde: str | None = None, hasta: str | None = None, tipo: str | None = None,
                       cuenta_id: int | None = None, categoria_id: int | None = None,
                       tercero_id: int | None = None, q: str | None = None, estado: str | None = None,
                       soporte: str | None = None, valor_min: int | None = Query(None, ge=0, le=VALOR_MAXIMO),
                       orden: str | None = None, pagina: int = 1, por_pagina: int = Query(100, ge=1, le=500),
                       importacion: int | None = None,
                       conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    restringido = _solo_hoy_y_propios(conn, usuario)
    propios = usuario["id"] if restringido else None
    where_sin_tipo, params_sin_tipo = _filtro_movimientos(conn, desde, hasta, None, cuenta_id, categoria_id,
                                                          tercero_id, q, estado, propios, soporte, valor_min,
                                                          importacion)
    tipo = tipo if tipo in TIPOS_FILTRO else None
    where, params = where_sin_tipo, list(params_sin_tipo)
    if tipo:
        where += " AND " + _CONDICION_TIPO[tipo]
    resumen = resumen_movimientos(conn, where_sin_tipo, params_sin_tipo, tipo)
    n = resumen["totales"]["n"]
    paginas = max(1, math.ceil(n / por_pagina))
    pagina = max(1, min(pagina, paginas))
    filas = db.filas(conn, SQL_MOVS + f" WHERE {where} ORDER BY {ORDENES.get(orden or '', ORDENES['reciente'])} "
                                      f"LIMIT ? OFFSET ?", params + [por_pagina, (pagina - 1) * por_pagina])
    for f in filas:
        f.pop("token_envio", None)          # PE-40: es del servidor (no duplicar un envío); ninguna pantalla lo usa
    return comun.json_en_hilo({                                                          # REN-02
        "filas": filas, "n": n, "pagina": pagina, "paginas": paginas, "por_pagina": por_pagina,
        **resumen, "tercero": _tercero(conn, tercero_id),
        "desde": fecha_valida(desde) if desde else None, "hasta": fecha_valida(hasta) if hasta else None,
        "solo_hoy_y_propios": restringido})


# ---------------------------------------------------------------- documento impreso (F12)
def _entero(valor) -> int | None:
    try:
        n = int(str(valor).strip())
    except (TypeError, ValueError):
        return None
    return n if 0 < n <= VALOR_MAXIMO else None


def periodo_texto(desde: str | None, hasta: str | None) -> str:
    """«Mayo de 2025», «Del 3 al 17 de mayo de 2025», «Del 28 de abril al 3 de mayo de 2025», «Desde el 03/05/2025»,
    «Todas las fechas». Fechas ya normalizadas (AAAA-MM-DD)."""
    if not desde and not hasta:
        return "Todas las fechas"
    if desde and hasta:
        d, h = date.fromisoformat(desde), date.fromisoformat(hasta)
        if d == h:
            return fecha_larga(desde).capitalize()
        fin_de_mes = (h.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        if d.day == 1 and (d.year, d.month) == (h.year, h.month) and h == fin_de_mes:
            return f"{MESES[d.month - 1].capitalize()} de {d.year}"
        if (d.year, d.month) == (h.year, h.month):
            return f"Del {d.day} al {h.day} de {MESES[d.month - 1]} de {d.year}"
        if d.year == h.year:
            return f"Del {d.day} de {MESES[d.month - 1]} al {h.day} de {MESES[h.month - 1]} de {h.year}"
        return f"Del {fecha_corta(desde)} al {fecha_corta(hasta)}"
    if desde:
        return f"Desde el {fecha_corta(desde)}"
    return f"Hasta el {fecha_corta(hasta)}"


_NOMBRE_TIPO_FILTRO = {"ingreso": "Ingresos", "gasto": "Gastos", "entrega": "Entregas", "credito": "Créditos",
                       "transferencia": "Traslados", "egreso": "Gastos y entregas"}


@router.get("/imprimir/movimientos", response_class=HTMLResponse)
def imprimir_movimientos(request: Request, desde: str | None = None, hasta: str | None = None,
                         tipo: str | None = None, cuenta_id: str | None = None, categoria_id: str | None = None,
                         tercero_id: str | None = None, q: str | None = None, estado: str | None = None,
                         soporte: str | None = None, valor_min: str | None = None, importacion: str | None = None,
                         conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    try:
        desde = fecha_valida(desde, "fecha inicial") if desde else None
        hasta = fecha_valida(hasta, "fecha final") if hasta else None
    except ErrorValidacion:
        return RedirectResponse("/movimientos", status_code=303)
    restringido = _solo_hoy_y_propios(conn, usuario)
    cuenta, categoria, tercero = _entero(cuenta_id), _entero(categoria_id), _entero(tercero_id)
    lote = _entero(importacion)
    tipo = tipo if tipo in TIPOS_FILTRO else None
    where_sin_tipo, params = _filtro_movimientos(conn, desde, hasta, None, cuenta, categoria, tercero, q, estado,
                                                 usuario["id"] if restringido else None,
                                                 soporte if soporte in ("sin", "con") else None, _entero(valor_min),
                                                 lote)
    where = where_sin_tipo + (" AND " + _CONDICION_TIPO[tipo] if tipo else "")
    resumen = resumen_movimientos(conn, where_sin_tipo, params, tipo)
    filas = db.filas(conn, SQL_MOVS + f" WHERE {where} ORDER BY m.fecha, m.id LIMIT ?", params + [MAX_IMPRESION + 1])
    recortado = len(filas) > MAX_IMPRESION
    alcance = [_NOMBRE_TIPO_FILTRO[tipo]] if tipo else []
    if cuenta:
        alcance.append(db.escalar(conn, "SELECT nombre FROM cuentas WHERE id = ?", (cuenta,)) or "")
    if categoria:
        alcance.append(db.escalar(conn, "SELECT nombre FROM categorias WHERE id = ?", (categoria,)) or "")
    t = _tercero(conn, tercero)
    if t:
        alcance.append(("Cliente " if t["tipo"] == "cliente" else "Pagado a ") + t["nombre"])
    if limpiar_texto(q):
        alcance.append(f"«{limpiar_texto(q)}»")
    if estado == "anulados":
        alcance.append("solo anulados")
    elif estado == "todos":
        alcance.append("también los anulados")
    if soporte == "sin":
        alcance.append("sin soporte")
    if _entero(valor_min):
        alcance.append(f"desde {pesos(_entero(valor_min))}")
    if lote:
        archivo = db.escalar(conn, "SELECT archivo FROM importaciones WHERE id = ?", (lote,))
        alcance.append(f"importados de «{archivo}»" if archivo else "importados de un archivo")
    if restringido:
        alcance.append("los de hoy y los que usted registró")
    periodo = periodo_texto(desde, hasta)
    subtitulo = " · ".join([periodo] + [a for a in alcance if a])
    return comun.render(request, "imprimir_movimientos.html", "imprimir_movimientos", "Listado de movimientos",
                        subtitulo=subtitulo, periodo=periodo, filas=filas[:MAX_IMPRESION], recortado=recortado,
                        maximo=MAX_IMPRESION, tipo=tipo, **resumen)


# ---------------------------------------------------------------- clasificar gastos (F09)
@router.get("/api/gastos/grupos", dependencies=[Depends(requiere_admin)])
def grupos_de_gastos(desde: str | None = None, hasta: str | None = None, categoria: str | None = "sin",
                     conn: sqlite3.Connection = Depends(get_conn)):
    return comun.json_en_hilo(gastos.grupos(conn, desde, hasta, categoria))


class ClasificarIn(BaseModel):
    ids: list[int]
    categoria_id: int
    tercero_nombre: str | None = None
    tercero_tipo: str | None = None
    recordar: bool = False
    patron: str | None = None


@router.post("/api/gastos/clasificar")
def clasificar_gastos(data: ClasificarIn, conn: sqlite3.Connection = Depends(get_conn),
                      usuario: dict = Depends(requiere_admin)):
    with db.transaccion(conn):
        return gastos.clasificar(conn, data.ids, data.categoria_id, tercero_nombre=data.tercero_nombre,
                                 tercero_tipo=data.tercero_tipo, crear_regla=data.recordar, patron=data.patron,
                                 usuario_id=usuario["id"])


class DeshacerIn(BaseModel):
    lote: int


@router.post("/api/gastos/deshacer")
def deshacer_clasificacion(data: DeshacerIn, conn: sqlite3.Connection = Depends(get_conn),
                           usuario: dict = Depends(requiere_admin)):
    with db.transaccion(conn):
        return gastos.deshacer(conn, data.lote, usuario["id"])


@router.get("/api/reglas/{regla_id}/coincidencias", dependencies=[Depends(requiere_admin)])
def coincidencias_de_regla(regla_id: int, conn: sqlite3.Connection = Depends(get_conn)):
    try:
        return comun.json_en_hilo(gastos.coincidencias_de_regla(conn, regla_id))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))


class AplicarReglaIn(BaseModel):
    ids: list[int]


@router.post("/api/reglas/{regla_id}/aplicar")
def aplicar_regla(regla_id: int, data: AplicarReglaIn, conn: sqlite3.Connection = Depends(get_conn),
                  usuario: dict = Depends(requiere_admin)):
    try:
        with db.transaccion(conn):
            return gastos.reaplicar_regla(conn, regla_id, data.ids, usuario["id"])
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
