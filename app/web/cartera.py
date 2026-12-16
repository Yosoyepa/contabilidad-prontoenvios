"""Cartera y clientes: pantallas, créditos pendientes, cobro, recibo, estado de cuenta, recordatorio, depurar la cartera
importada (F01) y clientes (terceros).

Cobrar (API-04): el día abierto y que los créditos sigan pendientes se revisan dentro de la misma transacción en que se
registra el pago (dos cobros a la vez no cobran dos veces el mismo crédito). Con `token_envio` (SER-01) el reintento del
mismo envío devuelve el pago ya registrado.

Lo que ve el cajero (F15): sin la casilla «cartera», /api/cartera (la lista completa) responde 403 y /api/terceros y
/api/clientes no traen saldos; lo que debe un cliente (/api/cartera/cliente/{id}, su estado de cuenta, su recordatorio)
y cobrar sí se pueden. Depurar la cartera, dar por pagados, unificar, borrar clientes y ver los parecidos: solo
administración.

PÁGINAS
    GET  /cartera[?cliente=<id>|0&vencidos=1&guia=<n>]  Cartera (0 = créditos sin cliente; guia: la deja marcada)
    GET  /cartera/depurar                              Depurar la cartera importada (administración)
    GET  /clientes[?id=<id>]                            Clientes
    GET  /imprimir/estado-cuenta/{id}?desde&hasta&pagos=1
    GET  /imprimir/recibo/{movimiento_id}               recibo de un pago de créditos (media carta)
API (ver cada ruta)
"""
from __future__ import annotations

import json
import re
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel

from .. import db
from ..exporters import excel, excel_cartera
from ..services import abonos
from ..services import caja as caja_srv
from ..services import cartera as cartera_srv
from ..services import periodos
from ..services import terceros as terceros_srv
from ..util import ErrorValidacion, fecha_corta, fecha_larga, normalizar_nombre
from . import comun
from .deps import (fecha_valida, get_conn, mensaje_dia_cerrado, movimiento_completo, requiere_admin, requiere_permiso,
                   tiene_permiso, usuario_actual, verificar_dia_abierto)

router = APIRouter(dependencies=[Depends(usuario_actual)])

_TOKEN = re.compile(r"[0-9A-Za-z_.:\-]{8,100}")
TITULO_DEPURAR = "Depurar la cartera importada"


def _cuentas_activas(conn: sqlite3.Connection) -> list[dict]:
    return db.filas(conn, "SELECT id, nombre, clave, tipo FROM cuentas WHERE activa = 1 ORDER BY orden, id")


def _tercero(conn: sqlite3.Connection, tercero_id: int) -> dict:
    t = db.fila(conn, "SELECT * FROM terceros WHERE id = ?", (tercero_id,))
    if not t:
        raise HTTPException(status_code=404, detail="El cliente no existe.")
    return t


def _es_admin(usuario: dict | None) -> bool:
    return bool(usuario and usuario.get("rol") == "admin")


def _volver(request: Request, defecto: str) -> str | None:
    """«Volver» del documento: si llegó ?volver= (verDocumento lo pone con la pantalla de donde salió), _documento.html
    usa ese (y lo revisa); si no, la cartera del cliente."""
    return None if request.query_params.get("volver") else defecto


# ---------------------------------------------------------------- páginas
@router.get("/cartera", response_class=HTMLResponse)
def pagina_cartera(request: Request, conn: sqlite3.Connection = Depends(get_conn)):
    from ..claves_config import leer_entero

    return comun.pagina(request, "cartera", cuentas=_cuentas_activas(conn),
                        plazo=leer_entero(conn, "cartera_plazo_dias"))


@router.get("/cartera/depurar", response_class=HTMLResponse)
def pagina_depurar(request: Request):
    if not _es_admin(getattr(request.state, "usuario", None)):
        return RedirectResponse("/cartera", status_code=303)
    return comun.render(request, "cartera_depurar.html", "cartera", TITULO_DEPURAR)


@router.get("/clientes", response_class=HTMLResponse)
def pagina_clientes(request: Request):
    return comun.pagina(request, "clientes")


@router.get("/imprimir/estado-cuenta/{tercero_id}", response_class=HTMLResponse)
def imprimir_estado_cuenta(request: Request, tercero_id: int, desde: str | None = None, hasta: str | None = None,
                           pagos: int = 0, conn: sqlite3.Connection = Depends(get_conn)):
    try:
        e = cartera_srv.estado_cuenta(conn, tercero_id, desde or None, hasta or None, bool(pagos))
    except ErrorValidacion as err:
        return comun.render(request, "error.html", "error", "No se pudo armar el estado de cuenta", status_code=400,
                            codigo=400, mensaje=str(err))
    if e is None:
        raise HTTPException(status_code=404, detail="El cliente no existe.")
    periodo = ""
    if e["desde"] or e["hasta"]:
        periodo = (f"Guías del {fecha_corta(e['desde'])} al {fecha_corta(e['hasta'] or e['hoy'])}" if e["desde"]
                   else f"Guías hasta el {fecha_corta(e['hasta'])}")
    return comun.render(request, "imprimir_estado_cuenta.html", "imprimir_estado_cuenta", "Estado de cuenta", e=e,
                        periodo=periodo, corte_largo=fecha_larga(e["corte"]),
                        volver=_volver(request, f"/cartera?cliente={tercero_id}"))


@router.get("/imprimir/recibo/{movimiento_id}", response_class=HTMLResponse)
def imprimir_recibo(request: Request, movimiento_id: int, conn: sqlite3.Connection = Depends(get_conn)):
    r = cartera_srv.recibo(conn, movimiento_id)
    if r is None:
        raise HTTPException(status_code=404, detail="Ese movimiento no es el pago de un crédito.")
    volver = f"/cartera?cliente={r['tercero']['id']}" if r["tercero"] else "/cartera"
    return comun.render(request, "imprimir_recibo.html", "imprimir_recibo", "Recibo de pago", r=r,
                        fecha_pago=fecha_larga(r["fecha"]), volver=_volver(request, volver))


# ---------------------------------------------------------------- cartera
@router.get("/api/cartera", dependencies=[Depends(requiere_permiso("cartera"))])
def cartera(conn: sqlite3.Connection = Depends(get_conn)):
    """resumen(): {clientes [{tercero_id, nombre, telefono, documento, pendientes, valor, desde, hasta,
    dias_mas_antiguo, tramos [0-30, 31-60, 61-90, más de 90], vencido, n_vencidos}], sin_cliente (igual, o null),
    n_clientes, total, n_creditos, con_cliente, tramos, vencido {valor, creditos, clientes}, plazo, hoy, depurada}."""
    return comun.json_en_hilo(cartera_srv.resumen(conn))


@router.get("/api/cartera/exportar.xlsx", dependencies=[Depends(requiere_permiso("cartera"))])
def cartera_excel(conn: sqlite3.Connection = Depends(get_conn)):
    """La cartera completa en Excel: por cliente con su antigüedad y cada guía pendiente."""
    r = cartera_srv.resumen(conn)
    contenido = excel_cartera.cartera(r, cartera_srv.guias_pendientes(conn, r["hoy"]), comun.leer_negocio(conn)["nombre"])
    return Response(contenido, media_type=excel.MIME,
                    headers={"Content-Disposition": f'attachment; filename="{excel_cartera.nombre_archivo_cartera(r)}"'})


@router.get("/api/cartera/guia/{codigo}")
def cartera_guia(codigo: str, conn: sqlite3.Connection = Depends(get_conn)):
    """La pistola en Cartera: los créditos pendientes de esa guía con su cliente [{id, tercero_id, nombre, fecha, guia,
    valor}] (vacío si no está pendiente). Como cobrar: no necesita la casilla «cartera»."""
    return cartera_srv.buscar_guia(conn, codigo)


@router.get("/api/cartera/cliente/{tercero_id}")
def cartera_cliente(tercero_id: int, pagos: int = cartera_srv.PAGOS_DE_UNA_VEZ,
                    conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    """Lo que debe un cliente (0 = créditos sin cliente): {tercero, pendientes [+dias], cobrados (los 200 más
    recientes), n_cobrados, pagos (los `pagos` más recientes; 100 si no se pide; cada uno con motivo_anular), n_pagos,
    saldados, total_pendiente, hoy, plazo}. n_pagos y n_cobrados cuentan todos: la pantalla dice cuántos hay y pide los
    que falten."""
    t = _tercero(conn, tercero_id) if tercero_id else None
    detalle = cartera_srv.detalle(conn, tercero_id or None, limite_pagos=pagos)
    _motivos_anular(conn, detalle["pagos"], usuario)
    return comun.json_en_hilo({"tercero": t, **detalle})   # REN-02


def _motivos_anular(conn: sqlite3.Connection, pagos: list[dict], usuario: dict) -> None:
    """Pone en cada pago `motivo_anular`: por qué no se puede anular (None si se puede), antes de intentarlo, como el
    editor de movimientos (mv.limites). Son las reglas de cartera_anular_pago, en su orden y con la frase de su 423: el
    mes del pago cerrado (para todos), la caja de ese día cerrada (para el cajero) y un mes cerrado después de la fecha
    del pago (sus guías vuelven a deber desde esa fecha y la cartera al cierre de ese mes cambiaría)."""
    cerrados = periodos.cerrados(conn)
    cajero = usuario.get("rol") != "admin"
    por_fecha: dict[str, str | None] = {}
    for p in pagos:
        fecha = p["fecha"]
        if fecha not in por_fecha:
            mes = cerrados.get(periodos.anio_mes(fecha))
            despues = periodos.cerrados_desde(None, fecha, todos=cerrados)
            if mes:
                por_fecha[fecha] = periodos.mensaje(mes)
            elif cajero and caja_srv.dia_cerrado(conn, fecha):
                por_fecha[fecha] = mensaje_dia_cerrado(fecha)
            elif despues:
                por_fecha[fecha] = periodos.frase_cartera_al_cierre(despues, "Para anular este pago")
            else:
                por_fecha[fecha] = None
        p["motivo_anular"] = por_fecha[fecha]


@router.get("/api/cartera/cliente/{tercero_id}/estado-cuenta")
def estado_cuenta(tercero_id: int, desde: str | None = None, hasta: str | None = None, incluir_pagos: bool = False,
                  conn: sqlite3.Connection = Depends(get_conn)):
    e = cartera_srv.estado_cuenta(conn, tercero_id, desde or None, hasta or None, incluir_pagos)
    if e is None:
        raise HTTPException(status_code=404, detail="El cliente no existe.")
    return comun.json_en_hilo(e)


@router.get("/api/cartera/cliente/{tercero_id}/estado-cuenta.xlsx")
def estado_cuenta_excel(tercero_id: int, desde: str | None = None, hasta: str | None = None,
                        incluir_pagos: bool = False, conn: sqlite3.Connection = Depends(get_conn)):
    e = cartera_srv.estado_cuenta(conn, tercero_id, desde or None, hasta or None, incluir_pagos)
    if e is None:
        raise HTTPException(status_code=404, detail="El cliente no existe.")
    contenido = excel_cartera.estado_cuenta(e, comun.leer_negocio(conn)["nombre"])
    return Response(contenido, media_type=excel.MIME,
                    headers={"Content-Disposition": f'attachment; filename="{excel_cartera.nombre_archivo(e)}"'})


@router.get("/api/cartera/cliente/{tercero_id}/recordatorio")
def recordatorio(tercero_id: int, conn: sqlite3.Connection = Depends(get_conn)):
    """{texto, cliente, telefono, n_guias, valor, fecha_mas_antigua}; texto null si no debe nada."""
    r = cartera_srv.recordatorio(conn, tercero_id, comun.leer_negocio(conn)["nombre"])
    if r is None:
        raise HTTPException(status_code=404, detail="El cliente no existe.")
    return r


class CobroIn(BaseModel):
    credito_ids: list[int]
    fecha: str
    cuenta_id: int
    descripcion: str | None = None
    token_envio: str | None = None
    valor: int | None = None        # menor que el saldo de lo elegido: abono (None = paga todo lo elegido)


# Muy por encima de lo real (en los datos de prueba el cliente con mas creditos pendientes tiene unos 750) y por debajo
# del limite de SQLite (unos 32.000 valores por consulta): con mas, la consulta fallaba con un error 500.
MAX_CREDITOS_POR_COBRO = 20_000


def _token(valor: str | None) -> str | None:
    token = (valor or "").strip()
    if not token:
        return None
    if not _TOKEN.fullmatch(token):
        raise ErrorValidacion("El identificador del envío no es válido. Recargue la página e intente de nuevo.")
    return token


@router.post("/api/cartera/cobrar")
def cartera_cobrar(data: CobroIn, conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    """Registra el pago de créditos completos. Devuelve el pago (movimiento). Mismo token_envio: el mismo pago."""
    if len(set(data.credito_ids)) > MAX_CREDITOS_POR_COBRO:
        raise ErrorValidacion("Se pueden cobrar hasta 20.000 créditos a la vez. Cóbrelos en partes.")
    token = _token(data.token_envio)
    with db.transaccion(conn):
        previo = db.escalar(conn, "SELECT id FROM movimientos WHERE token_envio = ?", (token,)) if token else None
        if previo:
            rid = previo
        else:
            fecha = verificar_dia_abierto(conn, data.fecha, usuario, "fecha de pago")
            rid = cartera_srv.cobrar(conn, data.credito_ids, fecha, data.cuenta_id, usuario["id"], data.descripcion,
                                     token_envio=token, valor=data.valor)
    return movimiento_completo(conn, rid)


@router.post("/api/cartera/pago/{pago_id}/anular")
def cartera_anular_pago(pago_id: int, conn: sqlite3.Connection = Depends(get_conn),
                        usuario: dict = Depends(usuario_actual)):
    """Anula un pago de créditos (completo o abono): sus guías vuelven a deber lo que ese pago les dio."""
    with db.transaccion(conn):
        fecha = db.escalar(conn, "SELECT substr(fecha, 1, 10) FROM movimientos WHERE id = ?", (pago_id,))
        if fecha:
            verificar_dia_abierto(conn, fecha, usuario, "fecha del pago")
        guias = cartera_srv.anular_pago(conn, pago_id, usuario["id"])
    return {"ok": True, "guias": len(guias)}


class SaldarIn(BaseModel):
    hasta_fecha: str
    tercero_id: int | None = None
    alcance: str | None = None


@router.post("/api/cartera/saldar-historico")
def cartera_saldar(data: SaldarIn, conn: sqlite3.Connection = Depends(get_conn),
                   usuario: dict = Depends(requiere_admin)):
    """«Dar por pagados los antiguos»: alcance todos | con_cliente | sin_cliente | cliente (con tercero_id). Sin
    alcance: el cliente si llega tercero_id; si no, todos. {saldados, valor, lote, hasta, alcance}."""
    hasta = fecha_valida(data.hasta_fecha, "fecha límite")
    with db.transaccion(conn):
        if data.tercero_id:
            _tercero(conn, data.tercero_id)
        r = cartera_srv.dar_por_pagados(conn, hasta, data.alcance, data.tercero_id, usuario["id"])
    return {"saldados": r["n"], "valor": r["valor"], "lote": r["lote"], "hasta": r["hasta"], "alcance": r["alcance"]}


@router.get("/api/cartera/saldar-historico/vista-previa", dependencies=[Depends(requiere_admin)])
def cartera_saldar_vista(hasta: str, alcance: str | None = None, tercero_id: int | None = None,
                         conn: sqlite3.Connection = Depends(get_conn)):
    """Lo que cerraría «Dar por pagados» antes de confirmar: {n, valor, clientes, por_cliente [{tercero_id, nombre, n,
    valor, queda_n, queda_valor, desde}], sin_cliente, queda_n, queda_valor, mes_cerrado}."""
    if tercero_id:
        _tercero(conn, tercero_id)
    return comun.json_en_hilo(cartera_srv.vista_previa_saldar(conn, hasta, alcance, tercero_id))


class LoteIn(BaseModel):
    lote: str


@router.post("/api/cartera/saldar-historico/deshacer")
@router.post("/api/cartera/depurar/deshacer")
def cartera_deshacer(data: LoteIn, conn: sqlite3.Connection = Depends(get_conn),
                     usuario: dict = Depends(requiere_admin)):
    """Deshace un lote de «Depurar la cartera» (dar por pagados, unir pagos o asignar cliente): {tipo, n, valor}."""
    with db.transaccion(conn):
        return cartera_srv.deshacer_lote(conn, data.lote, usuario["id"])


# ---------------------------------------------------------------- depurar la cartera importada (F01)
@router.get("/api/cartera/depurar", dependencies=[Depends(requiere_admin)])
def depurar_resumen(lotes: int = cartera_srv.LOTES_DE_UNA_VEZ, conn: sqlite3.Connection = Depends(get_conn)):
    """Cifras del asistente: {total, n_creditos, n_clientes, sin_cliente, pagos_probables, antiguos, importados,
    tramos, depurada, hoy, lotes (los `lotes` cambios más recientes; 30 si no se pide), n_lotes, lotes_vigentes}."""
    return comun.json_en_hilo(cartera_srv.resumen_depuracion(conn, limite_lotes=lotes))


@router.get("/api/cartera/depurar/pagos-probables", dependencies=[Depends(requiere_admin)])
def depurar_pagos_probables(conn: sqlite3.Connection = Depends(get_conn)):
    """{marcados [par], revisar [par], n, valor, n_revisar, valor_revisar, cerrados {n, mensaje} | null}. par:
    credito_id, credito_fecha, guia, credito_valor, tercero_id, cliente, pago_id, pago_fecha, pago_valor, cuenta,
    categoria, dias, motivo, mes_cerrado (por qué no se puede unir por un mes cerrado: el del pago o uno posterior)."""
    return comun.json_en_hilo(cartera_srv.pagos_probables(conn))


class Par(BaseModel):
    credito_id: int
    pago_id: int


class EnlazarIn(BaseModel):
    pares: list[Par]


@router.post("/api/cartera/depurar/enlazar")
def depurar_enlazar(data: EnlazarIn, conn: sqlite3.Connection = Depends(get_conn),
                    usuario: dict = Depends(requiere_admin)):
    """Une cada crédito con su pago: {lote, unidos, valor, omitidos [{credito_id, pago_id, motivo}]}."""
    with db.transaccion(conn):
        return cartera_srv.enlazar_pagos(conn, [p.model_dump() for p in data.pares], usuario["id"])


@router.post("/api/cartera/desenlazar/{credito_id}")
def depurar_desenlazar(credito_id: int, conn: sqlite3.Connection = Depends(get_conn),
                       usuario: dict = Depends(requiere_admin)):
    with db.transaccion(conn):
        return cartera_srv.deshacer_enlace(conn, credito_id, usuario["id"])


@router.get("/api/cartera/sin-cliente", dependencies=[Depends(requiere_admin)])
def depurar_sin_cliente(conn: sqlite3.Connection = Depends(get_conn)):
    """{meses [{mes, nombre, n, valor, mes_cerrado, guias [{id, fecha, guia, valor, destino, destinatario,
    propuesto {id, nombre} | null}]}], n, valor, propuestos}."""
    return comun.json_en_hilo(cartera_srv.sin_cliente(conn))


class AsignarIn(BaseModel):
    credito_ids: list[int]
    tercero_id: int | None = None
    tercero_nombre: str | None = None


@router.post("/api/cartera/asignar-cliente")
def depurar_asignar(data: AsignarIn, conn: sqlite3.Connection = Depends(get_conn),
                    usuario: dict = Depends(requiere_admin)):
    """{lote, n, valor, tercero {id, nombre}, omitidos [{credito_id, motivo}]}."""
    with db.transaccion(conn):
        return cartera_srv.asignar_cliente(conn, data.credito_ids, data.tercero_id, data.tercero_nombre, usuario["id"])


@router.post("/api/cartera/depurar/terminar")
def depurar_terminar(conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    """Guarda cartera_depurada = hoy: {fecha, total, valor_clientes, n_clientes, sin_cliente, mensaje}."""
    with db.transaccion(conn):
        return cartera_srv.terminar_depuracion(conn, usuario["id"])


# ---------------------------------------------------------------- clientes / terceros
class TerceroIn(BaseModel):
    nombre: str
    tipo: str = "cliente"
    documento: str | None = None
    telefono: str | None = None
    correo: str | None = None
    direccion: str | None = None
    notas: str | None = None


class TerceroCambios(BaseModel):
    nombre: str | None = None
    tipo: str | None = None
    documento: str | None = None
    telefono: str | None = None
    correo: str | None = None
    direccion: str | None = None
    notas: str | None = None


@router.get("/api/clientes")
def listar_clientes(q: str = "", filtro: str = "todos", tipo: str | None = None, orden: str = "nombre",
                    pagina: int = 1, por_pagina: int = terceros_srv.POR_PAGINA,
                    conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    """Lista paginada de Clientes: {filas [{id, nombre, tipo, documento, telefono, correo, direccion, notas,
    movimientos, ultimo, deuda, creditos, debe_desde, documentos}], n, pagina, paginas, por_pagina, conteos {todos,
    deben, sin_telefono}, q, filtro, orden, con_saldos, por_guia [ids de los que tienen la guía buscada]}. Sin la
    casilla «cartera», sin deudas (null)."""
    return comun.json_en_hilo(terceros_srv.listar(
        conn, q, filtro, tipo or None, orden, pagina, por_pagina, tiene_permiso(conn, usuario, "cartera")))


@router.get("/api/terceros")
def listar_terceros(q: str = "", conn: sqlite3.Connection = Depends(get_conn),
                    usuario: dict = Depends(usuario_actual)):
    patron = f"%{normalizar_nombre(q) or ''}%"
    con_saldos = tiene_permiso(conn, usuario, "cartera")   # todos los saldos juntos son la cartera completa
    saldo = (f"""(SELECT COALESCE(SUM({abonos.SALDO}), 0) FROM movimientos m WHERE m.tercero_id = t.id
                   AND m.es_credito = 1 AND m.anulado = 0 AND m.cobrado_en IS NULL)""" if con_saldos else "NULL")
    return db.filas(conn, f"""
        SELECT t.*,
          (SELECT COUNT(*) FROM movimientos m WHERE m.tercero_id = t.id AND m.anulado = 0) AS movimientos,
          {saldo} AS saldo_pendiente,
          (SELECT MAX(m.fecha) FROM movimientos m WHERE m.tercero_id = t.id) AS ultimo
        FROM terceros t WHERE t.nombre_norm LIKE ? OR t.documento LIKE ?
        ORDER BY t.nombre LIMIT 500""", (patron, f"%{q.strip()}%"))


@router.get("/api/terceros/parecidos", dependencies=[Depends(requiere_admin)])
def terceros_parecidos(conn: sqlite3.Connection = Depends(get_conn)):
    """Clientes escritos de varias formas: [{clientes [{id, nombre, tipo, documento, telefono, movimientos, deuda}],
    conservar_id, deuda, movimientos}]."""
    return comun.json_en_hilo(terceros_srv.parecidos(conn))


@router.get("/api/terceros/{tid}/ficha")
def ficha_tercero(tid: int, conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    """{tercero, movimientos, ultimo, deuda {creditos, valor, desde, dias_mas_antiguo}, documentos, ultimos (null sin
    la casilla «movimientos»), del_reporte {telefono, documento} | null, parecidos, borrable}."""
    f = terceros_srv.ficha(conn, tid, con_movimientos=tiene_permiso(conn, usuario, "movimientos"))
    if f is None:
        raise HTTPException(status_code=404, detail="El cliente no existe.")
    return f


def _bitacora_cambios(conn: sqlite3.Connection, usuario: dict, tid: int, antes: dict, despues: dict) -> None:
    cambios = terceros_srv.diferencias(antes, despues)
    if cambios:
        db.bitacora(conn, usuario["id"], "editar", "tercero", tid, json.dumps(cambios, ensure_ascii=False))


@router.post("/api/terceros")
def crear_tercero(data: TerceroIn, conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    v = terceros_srv.limpiar_campos(data.model_dump())
    try:
        with db.transaccion(conn):
            tid = conn.execute("""INSERT INTO terceros(nombre, nombre_norm, tipo, documento, telefono, correo, direccion, notas)
                                  VALUES (:nombre, :nombre_norm, :tipo, :documento, :telefono, :correo, :direccion, :notas)""",
                               v).lastrowid
            db.bitacora(conn, usuario["id"], "crear", "tercero", tid, v["nombre"])
    except sqlite3.IntegrityError:
        raise ErrorValidacion("Ya existe un cliente con ese nombre.")
    return db.fila(conn, "SELECT * FROM terceros WHERE id = ?", (tid,))


@router.put("/api/terceros/{tid}")
def editar_tercero(tid: int, data: TerceroIn, conn: sqlite3.Connection = Depends(get_conn),
                   usuario: dict = Depends(usuario_actual)):
    return _cambiar(conn, tid, data.model_dump(), usuario)


@router.patch("/api/terceros/{tid}")
def cambiar_tercero(tid: int, data: TerceroCambios, conn: sqlite3.Connection = Depends(get_conn),
                    usuario: dict = Depends(usuario_actual)):
    """Cambia solo los campos que llegan (teléfono o documento en el sitio, CL4/F04)."""
    return _cambiar(conn, tid, data.model_dump(exclude_unset=True), usuario)


def _cambiar(conn: sqlite3.Connection, tid: int, cambios: dict, usuario: dict) -> dict:
    try:
        with db.transaccion(conn):
            r = terceros_srv.cambiar(conn, tid, cambios)
            if r is None:
                raise HTTPException(status_code=404, detail="El cliente no existe.")
            _bitacora_cambios(conn, usuario, tid, *r)
    except sqlite3.IntegrityError:
        raise ErrorValidacion("Ya existe otro cliente con ese nombre. Use «Unificar» para juntarlos.")
    return r[1]


@router.delete("/api/terceros/{tid}")
def borrar_tercero(tid: int, conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    """Solo un cliente sin movimientos ni documentos (CL3). {borrado: nombre}."""
    with db.transaccion(conn):
        nombre = terceros_srv.borrar(conn, tid)
        if nombre is None:
            raise HTTPException(status_code=404, detail="El cliente no existe.")
        db.bitacora(conn, usuario["id"], "borrar", "tercero", tid, nombre)
    return {"borrado": nombre}


@router.post("/api/terceros/{tid}/completar-desde-reporte")
def completar_tercero(tid: int, conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    """Teléfono y documento del remitente en los reportes de Certipostal (solo llena lo vacío): {encontrado,
    copiados, distintos, tercero}."""
    with db.transaccion(conn):
        r = terceros_srv.completar_desde_reporte(conn, tid)
        if r is None:
            raise HTTPException(status_code=404, detail="El cliente no existe.")
        if r["copiados"]:
            db.bitacora(conn, usuario["id"], "copiar_del_reporte", "tercero", tid,
                        json.dumps(r["copiados"], ensure_ascii=False))
    return r


class UnificarIn(BaseModel):
    conservar_id: int
    eliminar_ids: list[int]


@router.post("/api/terceros/unificar")
def unificar_terceros(data: UnificarIn, conn: sqlite3.Connection = Depends(get_conn),
                      usuario: dict = Depends(requiere_admin)):
    """{movimientos_actualizados, documentos, eliminados [nombres], copiados {campo: valor}, tercero}. La bitácora
    guarda número y nombre de los que se unieron (borrados, solo así se sabe quiénes eran). Si ninguno existe ya (otra
    pestaña los unificó o se borraron): 409, sin cambiar nada."""
    if not [i for i in data.eliminar_ids if i != data.conservar_id]:
        raise ErrorValidacion("Elija al menos otro nombre para unificar con este.")
    with db.transaccion(conn):
        if not db.escalar(conn, "SELECT id FROM terceros WHERE id = ?", (data.conservar_id,)):
            raise HTTPException(status_code=404, detail="El cliente que se conserva no existe.")
        r = terceros_srv.unificar_detalle(conn, data.conservar_id, data.eliminar_ids)
        if not r["eliminados"]:
            raise HTTPException(status_code=409, detail="Esos nombres ya no existen: se unificaron o se borraron. "
                                                        "Actualice la lista.")
        db.bitacora(conn, usuario["id"], "unificar", "tercero", data.conservar_id,
                    json.dumps(r["eliminados_detalle"], ensure_ascii=False))
    return {"movimientos_actualizados": r["movimientos"], "documentos": r["documentos"],
            "eliminados": r["eliminados"], "copiados": r["copiados"],
            "tercero": db.fila(conn, "SELECT * FROM terceros WHERE id = ?", (data.conservar_id,))}
