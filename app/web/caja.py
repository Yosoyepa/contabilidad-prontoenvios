"""Caja del día: pantalla, resumen, base, cierre (cuadre), reapertura, hoja impresa y comprobante de egreso.

RUTAS (inventario en tests/rutas/caja.txt)
    GET  /caja                              la pantalla, hoy
    GET  /caja/{fecha}                      la pantalla en ese día (?movimiento=id resalta uno). /caja/mes lleva al mes
                                            de hoy (la vista Mes es de app/web/calendario.py)
    GET  /imprimir/caja/{fecha}             la hoja del día (carta) sobre _documento.html
    GET  /imprimir/comprobante/{numero}     comprobante de egreso (media carta). ?fecha=AAAA-MM-DD; sin fecha, el día
                                            más reciente en que se usó ese número. Junta los gastos de ese número y día
    GET  /api/caja/diferencias              ?desde=&hasta= la tabla de diferencias de cuadre (F07): la misma respuesta
                                            de /api/calendario/diferencias (área Caja · mes), con su regla de permisos
    GET  /api/caja/{fecha}                  services/caja.resumen_dia y además: denominaciones, avisos {venta_desde,
                                            gasto_desde} (F16), largos_guia (F16), comprobante_automatico (F19) y
                                            certipostal {estado: coincide|diferencias|sin_comparar, diferencias} o None
                                            si el día no tiene guías
    POST /api/caja/{fecha}/base             {base, nota?}  -> el día como GET
    POST /api/caja/{fecha}/cerrar           {conteo, entrega, cuenta_entrega_id, observaciones} -> el día como GET.
                                            Después, en segundo plano, respaldo.copia_tras_cierre (si falla, solo se
                                            anota en el registro: el cierre ya quedó)
    POST /api/caja/{fecha}/reabrir          {motivo?} (solo la administradora) -> el día como GET
    GET  /api/comprobantes/siguiente        {numero, automatico}
    GET  /api/comprobantes/{numero}         ?fecha=: {numero, usos, aviso, mismo_dia}

QUIÉN VE QUÉ DÍA (F15). La administradora y el cajero con «Movimientos de otros días», cualquiera. Sin esa casilla, el
cajero ve hoy y los días anteriores que sigan abiertos (para cerrarlos): con los cerrados y los futuros, la página y
las hojas impresas lo llevan a /caja y la API (el día y su base) responde 403 con la frase de
deps.mensaje_sin_permiso("movimientos").

FECHAS (SER-16). Las imposibles responden 400 (deps.fecha_valida); las de más de un año adelante también (las
páginas llevan a /caja). Nadie cierra un día que todavía no llega ni le guarda la base (services/caja).

Las rutas que revisan y luego escriben lo hacen dentro de db.transaccion (API-04, SER-01): cerrar, reabrir y agregar
guías revisan el día y las guías ya registradas en la misma transacción en que escriben.
"""
from __future__ import annotations

import logging
import re
import sqlite3
from collections import Counter
from datetime import date, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

from .. import claves_config, db
from ..config import Settings
from ..services import caja as caja_srv
from ..services import comprobantes as comprobantes_srv
from ..services import conciliacion
from ..services import periodos, respaldo
from ..util import NBSP, ErrorValidacion, fecha_corta, fecha_larga, hoy_local
from . import comun
from .deps import (Rechazo, fecha_valida, get_conn, mensaje_sin_permiso, requiere_admin, settings, tiene_permiso,
                   usuario_actual, valor_razonable)

log = logging.getLogger("contabilidad.caja")

router = APIRouter(dependencies=[Depends(usuario_actual)])

DIAS_ADELANTE = 366
TITULO_COMPROBANTE = "Comprobante de egreso"
LARGO_NUMERO = 40


# ---------------------------------------------------------------------------------------------------------------------
# Fechas y quién ve qué día
# ---------------------------------------------------------------------------------------------------------------------
def fecha_en_rango(valor) -> str:
    """'AAAA-MM-DD' o ErrorValidacion: la fecha existe y no está a más de un año de hoy (SER-16)."""
    fecha = fecha_valida(valor)
    limite = (date.fromisoformat(hoy_local()) + timedelta(days=DIAS_ADELANTE)).isoformat()
    if fecha > limite:
        raise ErrorValidacion(f"La fecha {fecha_corta(fecha)} está muy adelante: revise el año.")
    return fecha


def puede_ver_dia(conn: sqlite3.Connection, usuario: dict, fecha: str) -> bool:
    """F15: el cajero sin «Movimientos de otros días» ve hoy y los días anteriores que sigan abiertos."""
    if usuario.get("rol") == "admin" or tiene_permiso(conn, usuario, "movimientos"):
        return True
    hoy = hoy_local()
    if fecha == hoy:
        return True
    if fecha > hoy:
        return False
    return not caja_srv.dia_cerrado(conn, fecha) and periodos.mes_cerrado(conn, fecha) is None


def _exigir_dia(conn: sqlite3.Connection, usuario: dict, fecha: str) -> None:
    if not puede_ver_dia(conn, usuario, fecha):
        raise Rechazo(403, mensaje_sin_permiso("movimientos"), permiso="movimientos")


# ---------------------------------------------------------------------------------------------------------------------
# Páginas
# ---------------------------------------------------------------------------------------------------------------------
def _pagina(request: Request, fecha: str | None) -> HTMLResponse:
    return comun.pagina(request, "caja", fecha_inicial=fecha)


@router.get("/caja", response_class=HTMLResponse)
def pagina_caja(request: Request):
    return _pagina(request, None)


@router.get("/caja/{fecha}", response_class=HTMLResponse)
def pagina_caja_fecha(fecha: str, request: Request, conn: sqlite3.Connection = Depends(get_conn),
                      usuario: dict = Depends(usuario_actual)):
    if fecha == "mes":                     # la vista Mes sin el mes: la de este mes
        return RedirectResponse(f"/caja/mes/{hoy_local()[:7]}", status_code=303)
    try:
        fecha = fecha_en_rango(fecha)
    except ErrorValidacion:                # una fecha mal escrita no llega a la plantilla
        return RedirectResponse("/caja", status_code=303)
    if not puede_ver_dia(conn, usuario, fecha):        # a la caja de hoy, con el aviso (PS-1, QA1-cajero-17)
        return comun.ir_sin_permiso("movimientos")
    return _pagina(request, fecha)


# ---------------------------------------------------------------------------------------------------------------------
# Hoja impresa del día
# ---------------------------------------------------------------------------------------------------------------------
def _hora(m: dict) -> str:
    """«5:42 p. m.» de cuando se registró; «—» si vino de una importación (la hora del Excel no existe)."""
    texto = str(m.get("creado_en") or "")
    if m.get("importacion_id") or len(texto) < 16:
        return "—"
    try:
        h, mi = int(texto[11:13]), int(texto[14:16])
    except ValueError:
        return "—"
    return f"{h % 12 or 12}:{mi:02d}{NBSP}{'a' if h < 12 else 'p'}.{NBSP}m."


def _detalle(m: dict) -> str:
    if m.get("es_credito"):
        cliente = m.get("tercero") or "Sin cliente"
        return f"{cliente} · pagado" if (m.get("cobrado_en") or m.get("pagado_con_id")) else cliente
    partes = [p for p in (m.get("destino"), m.get("destinatario")) if p]
    if partes:
        return " · ".join(partes)
    if m.get("descripcion"):
        return m["descripcion"]
    if m.get("categoria_clave") not in (None, "envios"):
        return m.get("categoria") or ""
    return ""


def nombres_cortos(nombres: list[str]) -> dict[str, str]:
    """{nombre: nombre corto} para las columnas angostas de la hoja (el diseño escribe «Efectivo», no «Efectivo (caja)»):
    sin lo que va entre paréntesis al final, salvo que así se confunda con otra cuenta (entonces, completo)."""
    cortos = {n: (re.sub(r"\s*\([^()]*\)\s*$", "", n).strip() or n) for n in nombres}
    usados = Counter(cortos.values())
    return {n: c if c == n or (usados[c] == 1 and c not in cortos) else n for n, c in cortos.items()}


def _pago(m: dict, cortos: dict[str, str]) -> str:
    """La forma de pago en las columnas angostas: «Crédito» (si se pagó, lo dice el detalle) o la cuenta, corta."""
    if m.get("es_credito"):
        return "Crédito"
    nombre = m.get("cuenta") or ""
    return cortos.get(nombre, nombre)


def _anulado(m: dict, cortos: dict[str, str]) -> dict:
    """Un registro anulado del día, como sale en la hoja: tachado, sin número y sin sumar (ui.md §2.3)."""
    if m["tipo"] == "ingreso":
        if m.get("categoria_clave") == "recaudo":
            que = "Pago de crédito" + (f" · {m['tercero']}" if m.get("tercero") else "")
        elif m.get("guia"):
            que = f"Guía {m['guia']}"
        else:
            que = f"Venta del recibo {m['comprobante']}" if m.get("comprobante") else "Venta sin guía"
    elif m["tipo"] == "egreso":
        que = m.get("descripcion") or m.get("categoria") or ("Entrega a la propietaria" if caja_srv.es_entrega(m)
                                                             else "Gasto")
    else:
        que = f"Traslado de {m.get('cuenta') or 'una cuenta'} a {m.get('cuenta_destino') or 'otra cuenta'}"
    return {"hora": _hora(m), "que": que, "pago": _pago(m, cortos) if m["tipo"] != "transferencia" else "",
            "motivo": m.get("motivo_anulacion") or "", "valor": m["valor"]}


def _resumen_por_cuenta(t: dict) -> list[dict]:
    """ui.md §2.3: lo que entró y lo que salió de cada cuenta ese día, solo las que tuvieron movimiento. Entró: ventas,
    pagos de crédito y traslados que llegaron; salió: gastos, entregas y traslados que salieron."""
    lista = [{"cuenta": c["cuenta"], "activa": c["activa"], "entro": c["ingresos"] + c["entradas"],
              "salio": c["egresos"] + c["retiros"] + c["salidas"]} for c in t["por_cuenta"]]
    return [c for c in lista if c["entro"] or c["salio"]]


def hoja_del_dia(r: dict, denominaciones: list[int]) -> dict:
    """Lo que lleva la hoja impresa, ya ordenado: ventas numeradas, pagos de crédito, gastos y entregas, traslados,
    créditos por cliente, el conteo, los anulados (tachados) y el resumen por cuenta."""
    vigentes = [m for m in r["movimientos"] if not m["anulado"]]
    cortos = nombres_cortos([c["cuenta"] for c in r["totales"]["por_cuenta"]])
    ventas, pagos, salidas, traslados = [], [], [], []
    for m in vigentes:
        fila = {"hora": _hora(m), "guia": m.get("guia") or "", "detalle": _detalle(m), "pago": _pago(m, cortos),
                "valor": m["valor"], "comprobante": m.get("comprobante") or "", "credito": bool(m.get("es_credito"))}
        if m["tipo"] == "ingreso" and m.get("categoria_clave") == "recaudo":
            fila["detalle"] = m.get("tercero") or m.get("descripcion") or ""
            pagos.append(fila)
        elif m["tipo"] == "ingreso":
            fila["n"] = len(ventas) + 1
            ventas.append(fila)
        elif m["tipo"] == "egreso":
            fila["entrega"] = caja_srv.es_entrega(m)
            fila["cierre"] = m.get("origen") == "cierre"
            fila["concepto"] = m.get("descripcion") or m.get("categoria") or ("Entrega a la propietaria"
                                                                              if fila["entrega"] else "Gasto")
            if m.get("tercero") and m["tercero"] not in fila["concepto"]:
                fila["concepto"] += f" · {m['tercero']}"
            salidas.append(fila)
        else:
            fila["concepto"] = m.get("descripcion") or f"De {m.get('cuenta')} a {m.get('cuenta_destino')}"
            fila["de"], fila["a"] = m.get("cuenta") or "", m.get("cuenta_destino") or ""
            fila["cierre"] = m.get("origen") == "cierre"
            traslados.append(fila)
    salidas.sort(key=lambda f: f["entrega"])                # primero los gastos, después las entregas
    creditos: dict[str, dict] = {}
    for m in vigentes:
        if m.get("es_credito"):
            c = creditos.setdefault(m.get("tercero") or "Sin cliente", {"cliente": m.get("tercero") or "Sin cliente",
                                                                          "guias": 0, "valor": 0, "sin_pagar": 0})
            c["guias"] += 1
            c["valor"] += m["valor"]
            if not (m.get("cobrado_en") or m.get("pagado_con_id")):
                c["sin_pagar"] += m["valor"] - (m.get("abonado") or 0)      # el saldo (movimientos_dia trae abonado)
    conteo = []
    cierre = r.get("cierre") or {}
    datos = cierre.get("conteo") or {}
    if r.get("cerrado") and isinstance(datos, dict):
        for den in sorted({int(k) for k in datos if str(k).isdigit()} | set(denominaciones), reverse=True):
            cantidad = int(datos.get(str(den)) or 0)
            if cantidad:
                conteo.append({"texto": f"$ {den:,}".replace(",", ".").replace(" ", NBSP), "cantidad": cantidad,
                               "valor": den * cantidad})
        if datos.get("otros"):
            conteo.append({"texto": "Otros (monedas sueltas)", "cantidad": None, "valor": int(datos["otros"])})
    consignacion = next((m.get("cuenta_destino") for m in vigentes
                         if m.get("origen") == "cierre" and m["tipo"] == "transferencia"), None)
    # QA1-cajero-05: con más de 12 ventas la lista es una sola tabla que la hoja reparte en dos (caja.css,
    # .doc-lista-cols): se lee en orden en cada hoja impresa, de la primera mitad a la segunda
    return {"ventas": ventas, "lista_larga": len(ventas) > 12,
            "pagos": pagos, "salidas": salidas, "traslados": traslados, "consignacion_cierre": consignacion,
            "creditos": sorted(creditos.values(), key=lambda c: -c["valor"]), "conteo": conteo,
            "gastos": [s for s in salidas if not s["entrega"]], "entregas": [s for s in salidas if s["entrega"]],
            "anulados": [_anulado(m, cortos) for m in r["movimientos"] if m["anulado"]],
            "resumen": _resumen_por_cuenta(r["totales"])}


@router.get("/imprimir/caja/{fecha}", response_class=HTMLResponse)
def imprimir_caja(fecha: str, request: Request, conn: sqlite3.Connection = Depends(get_conn),
                  usuario: dict = Depends(usuario_actual)):
    try:
        fecha = fecha_en_rango(fecha)
    except ErrorValidacion:
        return RedirectResponse("/caja", status_code=303)
    if not puede_ver_dia(conn, usuario, fecha):
        return comun.ir_sin_permiso("movimientos")
    r = caja_srv.resumen_dia(conn, fecha)
    denominaciones = caja_srv.denominaciones(conn)
    return comun.render(request, "imprimir_caja.html", "imprimir_caja", comun.titulo_de("imprimir_caja"),
                        r=r, hoja=hoja_del_dia(r, denominaciones), fecha_larga=fecha_larga(fecha),
                        denominaciones=denominaciones)


# ---------------------------------------------------------------------------------------------------------------------
# Resumen, base, cierre y reapertura
# ---------------------------------------------------------------------------------------------------------------------
def _certipostal(conn: sqlite3.Connection, r: dict) -> dict | None:
    """Estado de la comparación con el reporte de Certipostal (área Caja · mes), si el día tiene guías."""
    if not r["totales"].get("n_guias"):
        return None
    try:
        estado = conciliacion.estado_dia(conn, r["fecha"])
        diferencias = None
        if estado == "diferencias":
            diferencias = (conciliacion.resumen(conn, r["fecha"], r["fecha"]).get(r["fecha"]) or {}).get("diferencias")
        return {"estado": estado, "diferencias": diferencias}
    except Exception:                      # es solo una marca: si la comparación falla, la caja se abre igual
        log.warning("No se pudo leer la comparación con el reporte del %s", r["fecha"], exc_info=True)
        return None


def dia_completo(conn: sqlite3.Connection, fecha: str) -> dict:
    """El día con todo lo que la pantalla necesita."""
    r = caja_srv.resumen_dia(conn, fecha)
    r["denominaciones"] = caja_srv.denominaciones(conn)
    r["avisos"] = {"venta_desde": claves_config.leer_entero(conn, "aviso_venta_desde"),
                   "gasto_desde": claves_config.leer_entero(conn, "aviso_gasto_desde")}
    r["largos_guia"] = caja_srv.largos_guia(conn)
    r["comprobante_automatico"] = claves_config.leer_si_no(conn, "comprobante_automatico")
    r["certipostal"] = _certipostal(conn, r)
    return r


@router.get("/api/caja/diferencias")
def caja_diferencias(desde: str | None = None, hasta: str | None = None, conn: sqlite3.Connection = Depends(get_conn),
                     usuario: dict = Depends(usuario_actual)):
    """F07, la URL del contrato: la tabla de diferencias de cuadre del área Caja · mes (app/web/calendario.py), con
    su misma regla de permisos. Va antes de /api/caja/{fecha}, que si no tomaba «diferencias» por una fecha (400)."""
    from . import calendario as calendario_web     # aquí: los módulos web no se importan entre sí al cargar

    return calendario_web.api_diferencias(desde, hasta, conn, usuario)


@router.get("/api/caja/{fecha}")
def caja_dia(fecha: str, conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    fecha = fecha_en_rango(fecha)
    _exigir_dia(conn, usuario, fecha)
    return comun.json_en_hilo(dia_completo(conn, fecha))   # REN-02: la caja se recarga a cada rato


class BaseIn(BaseModel):
    base: int
    nota: str | None = None


@router.post("/api/caja/{fecha}/base")
def caja_base(fecha: str, data: BaseIn, conn: sqlite3.Connection = Depends(get_conn),
              usuario: dict = Depends(usuario_actual)):
    fecha = fecha_en_rango(fecha)
    _exigir_dia(conn, usuario, fecha)          # F15: la base de un día que no puede abrir, tampoco
    valor_razonable(data.base, "La base")
    with db.transaccion(conn):
        caja_srv.guardar_base(conn, fecha, data.base, usuario["id"], data.nota)
    return comun.json_en_hilo(dia_completo(conn, fecha))


class CierreIn(BaseModel):
    conteo: dict[str, int] = {}
    entrega: int = 0
    cuenta_entrega_id: int | None = None
    observaciones: str | None = None


def _conteo_valido(conteo: dict[str, int]) -> dict[str, int]:
    """Cada clave es una denominacion (numero entero positivo, solo cifras 0-9) u "otros"; cantidades razonables."""
    for den, cantidad in conteo.items():
        # isascii: "²" o "١٠٠" pasan isdigit() pero int() falla o los lee como otro numero
        if den != "otros" and not (den.isascii() and den.isdigit() and 0 < int(den) <= 1_000_000):
            raise ErrorValidacion("El conteo de billetes y monedas no es válido. Recargue la página e intente de nuevo.")
        if den == "otros":
            valor_razonable(cantidad, "El valor de «otros» del conteo")
        elif cantidad is not None and abs(cantidad) > 1_000_000:
            raise ErrorValidacion("Una cantidad del conteo es demasiado grande. Revise que esté bien escrita.")
    return conteo


def _copia_tras_cierre(s: Settings) -> None:
    """La copia de seguridad después de cerrar (Copias de seguridad). Nunca tumba el cierre: si falla, se anota."""
    try:
        respaldo.copia_tras_cierre(s)
    except Exception:
        log.warning("No se pudo hacer la copia de seguridad después de cerrar la caja.", exc_info=True)


@router.post("/api/caja/{fecha}/cerrar")
def caja_cerrar(fecha: str, data: CierreIn, tareas: BackgroundTasks, conn: sqlite3.Connection = Depends(get_conn),
                s: Settings = Depends(settings), usuario: dict = Depends(usuario_actual)):
    fecha = fecha_en_rango(fecha)
    conteo = _conteo_valido(data.conteo)
    valor_razonable(data.entrega, "La entrega")
    with db.transaccion(conn):     # "ya esta cerrado" se revisa dentro: dos cierres a la vez no duplican la entrega
        caja_srv.cerrar(conn, fecha, conteo, data.entrega, data.cuenta_entrega_id, data.observaciones, usuario["id"])
    tareas.add_task(_copia_tras_cierre, s)
    return comun.json_en_hilo(dia_completo(conn, fecha))


class ReabrirIn(BaseModel):
    motivo: str | None = None


@router.post("/api/caja/{fecha}/reabrir")
def caja_reabrir(fecha: str, data: ReabrirIn | None = None, conn: sqlite3.Connection = Depends(get_conn),
                 usuario: dict = Depends(requiere_admin)):
    fecha = fecha_en_rango(fecha)
    with db.transaccion(conn):
        if caja_srv.dia_cerrado(conn, fecha):     # si ya esta abierta (doble clic) no se hace nada
            caja_srv.reabrir(conn, fecha, usuario["id"], data.motivo if data else None)
    return comun.json_en_hilo(dia_completo(conn, fecha))


# ---------------------------------------------------------------------------------------------------------------------
# Comprobante de egreso (F19)
# ---------------------------------------------------------------------------------------------------------------------
@router.get("/api/comprobantes/siguiente")
def comprobante_siguiente(conn: sqlite3.Connection = Depends(get_conn)):
    return {"numero": comprobantes_srv.siguiente(conn),
            "automatico": claves_config.leer_si_no(conn, "comprobante_automatico")}


@router.get("/api/comprobantes/{numero}")
def comprobante_usos(numero: str, fecha: str | None = None, conn: sqlite3.Connection = Depends(get_conn),
                     usuario: dict = Depends(usuario_actual)):
    f = fecha_valida(fecha) if fecha else None
    r = comprobantes_srv.usos(conn, numero[:LARGO_NUMERO], f)
    if not (usuario.get("rol") == "admin" or tiene_permiso(conn, usuario, "movimientos")):
        r["usos"] = [{"fecha": u["fecha"], "n": u["n"], "valor": None} for u in r["usos"]]
    return r


@router.get("/imprimir/comprobante/{numero}", response_class=HTMLResponse)
def imprimir_comprobante(numero: str, request: Request, fecha: str | None = None,
                         conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    f = None
    if fecha:
        try:
            f = fecha_en_rango(fecha)
        except ErrorValidacion:
            return RedirectResponse("/caja", status_code=303)
    numero = numero.strip()[:LARGO_NUMERO]
    c = comprobantes_srv.para_imprimir(conn, numero, f)
    if not c:
        cuando = f" el {fecha_corta(f)}" if f else ""
        raise HTTPException(status_code=404, detail=f"No hay gastos con el comprobante {numero}{cuando}.")
    if not puede_ver_dia(conn, usuario, c["fecha"]):
        return comun.ir_sin_permiso("movimientos")
    return comun.render(request, "imprimir_comprobante.html", "imprimir_comprobante", TITULO_COMPROBANTE,
                        c=c, fecha_larga=fecha_larga(c["fecha"]))
