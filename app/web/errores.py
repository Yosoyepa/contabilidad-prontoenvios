"""Errores: respuestas en espanol, pagina de error propia y registro del detalle (API-12, API-15, SER-15).

- Las rutas /api/ responden siempre JSON {"detail": "mensaje para la persona"}.
- Una pagina que no existe (404) o un fallo inesperado (500) al abrir una pagina muestra error.html.
- Todo fallo inesperado queda en el registro del programa (logger "contabilidad", con el detalle tecnico) y la
  persona ve un mensaje claro, sin detalles tecnicos.

Codigos que usa la capa web: 400 dato no valido (ErrorValidacion, restricciones de la base, numero que no cabe en la
base, texto con un caracter que no se puede guardar), 401 sesion terminada,
403 solo administrador / sin permiso / peticion de otro sitio, 404 no existe, 409 guia repetida, 413 envio muy grande,
422 datos incompletos (formato), 423 caja del dia cerrada (cajero) o mes cerrado (todos, F14),
429 demasiados intentos de ingreso, 503 base ocupada (intente de nuevo), 500 error inesperado.

`detail` es siempre la frase lista para mostrar. Algunas respuestas traen ademas datos para la pantalla, al lado de
`detail` (no dentro): {"detail": frase, "mensaje": frase, ...datos} (deps.Rechazo y periodos.MesCerrado). Ver
docs/ESTRUCTURA.md, «Servicios compartidos».
"""
from __future__ import annotations

import html
import logging
import sqlite3
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .. import db
from ..services.periodos import MesCerrado
from ..util import ErrorValidacion
from . import comun
from .deps import NoAutenticado, destino_seguro, usuario_de_sesion

log = logging.getLogger("contabilidad")

MENSAJE_500 = ("Ocurrió un error inesperado. Intente de nuevo; si vuelve a pasar, avise a quien le da soporte al "
               "programa. El detalle quedó anotado en el registro del programa.")
MENSAJE_SESION = "Su sesión terminó. Vuelva a entrar."
MENSAJE_NUMERO_GRANDE = "Un número es demasiado grande. Revise que esté bien escrito."
MENSAJE_CARACTERES = ("El texto tiene un carácter que no se puede guardar (por ejemplo, un emoji incompleto). "
                      "Bórrelo o escriba el texto de nuevo.")
TEXTOS_PAGINA = {
    404: ("No se encontró la página", "La página que busca no existe. Revise la dirección o vuelva al inicio."),
    500: ("Algo salió mal", MENSAJE_500),
}
_RESPALDO_HTML = """<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><title>{titulo}</title>
<style>body{{font-family:system-ui,sans-serif;margin:48px;color:#1f2933}}a{{color:#1f4e79}}</style></head>
<body><h1>{titulo}</h1><p>{mensaje}</p><p><a href="/">Volver al inicio</a></p></body></html>"""


# ---------------------------------------------------------------------------------------------------------------------
# Pagina o datos
# ---------------------------------------------------------------------------------------------------------------------
def quiere_pagina(request: Request) -> bool:
    """La peticion es el navegador abriendo una pagina (no un pedido de datos de las pantallas ni un archivo /static)."""
    if request.url.path.startswith(("/api/", "/static/")) or request.method not in ("GET", "HEAD"):
        return False
    h = request.headers
    if h.get("sec-fetch-dest") == "document" or h.get("sec-fetch-mode") == "navigate":
        return True
    return "text/html" in h.get("accept", "")


def pagina_de_error(request: Request, codigo: int) -> Response:
    titulo, mensaje = TEXTOS_PAGINA.get(codigo, TEXTOS_PAGINA[500])
    try:
        if getattr(request.state, "usuario", None) is None:
            request.state.usuario = usuario_de_sesion(request)
        return comun.render(request, "error.html", "error", titulo, status_code=codigo, codigo=codigo,
                            mensaje=mensaje)
    except Exception:   # si la plantilla tambien falla, una pagina fija
        log.exception("No se pudo mostrar la página de error")
        return HTMLResponse(_RESPALDO_HTML.format(titulo=html.escape(titulo), mensaje=html.escape(mensaje)),
                            status_code=codigo)


def respuesta_500(request: Request) -> Response:
    if quiere_pagina(request):
        return pagina_de_error(request, 500)
    return JSONResponse({"detail": MENSAJE_500}, status_code=500)


# ---------------------------------------------------------------------------------------------------------------------
# Datos incompletos (422): nombres de los campos en espanol
# ---------------------------------------------------------------------------------------------------------------------
NOMBRES_CAMPOS = {
    "body": "datos", "fecha": "fecha", "tipo": "tipo", "valor": "valor", "cuenta_id": "cuenta",
    "cuenta_destino_id": "cuenta de destino", "categoria_id": "categoría", "tercero_id": "cliente",
    "tercero_nombre": "cliente", "es_credito": "a crédito", "guia": "guía", "guias": "guías", "orden": "orden",
    "comprobante": "comprobante", "destino": "destino", "destinatario": "destinatario", "descripcion": "descripción",
    "origen": "origen", "permitir_duplicado": "permitir guía repetida", "token_envio": "identificador del envío",
    "motivo": "motivo", "base": "base", "conteo": "conteo de billetes y monedas", "entrega": "entrega",
    "cuenta_entrega_id": "cuenta de la entrega", "observaciones": "observaciones", "credito_ids": "créditos",
    "hasta_fecha": "fecha límite", "anio": "año", "mes": "mes", "desde": "fecha inicial", "hasta": "fecha final",
    "pagina": "página", "por_pagina": "filas por página", "limite": "límite", "q": "búsqueda", "estado": "estado",
    "codigo": "número de guía", "nombre": "nombre", "usuario": "usuario", "clave": "contraseña", "clave2":
    "contraseña repetida", "actual": "contraseña actual", "nueva": "contraseña nueva", "rol": "rol",
    "activo": "activo", "activa": "activa", "atajo": "atajo", "saldo_inicial": "saldo inicial",
    "fecha_saldo_inicial": "fecha del saldo inicial", "patron": "palabra clave", "prioridad": "prioridad",
    "documento": "documento", "telefono": "teléfono", "correo": "correo", "direccion": "dirección",
    "notas": "notas", "conservar_id": "cliente que se conserva", "eliminar_ids": "clientes que se unen",
    "archivos": "archivos", "archivo": "archivo", "movimiento_id": "movimiento", "token": "archivo",
    "opciones": "opciones", "ruta": "ruta", "subcarpetas": "subcarpetas", "cliente": "cliente",
    "mov_id": "movimiento", "adjunto_id": "soporte", "cuenta": "cuenta", "texto": "texto",
}
_PROBLEMAS = {
    "missing": "falta", "int_parsing": "debe ser un número entero", "int_type": "debe ser un número entero",
    "int_from_float": "debe ser un número entero", "float_parsing": "debe ser un número",
    "bool_parsing": "debe ser sí o no", "bool_type": "debe ser sí o no", "string_type": "debe ser un texto",
    "list_type": "debe ser una lista", "dict_type": "no tiene el formato esperado",
    "model_attributes_type": "no tiene el formato esperado", "json_invalid": "no se pudo leer",
    "greater_than_equal": "es menor que lo permitido", "greater_than": "es menor que lo permitido",
    "less_than_equal": "es mayor que lo permitido", "less_than": "es mayor que lo permitido",
    "string_too_long": "es demasiado largo", "string_too_short": "es demasiado corto",
}


def nombre_campo(loc) -> str:
    partes = [p for p in (loc or ()) if isinstance(p, str)]
    if len(partes) > 1 and partes[0] in ("body", "query", "path", "header", "cookie", "form"):
        partes = partes[1:]
    clave = partes[-1] if partes else "body"
    return NOMBRES_CAMPOS.get(clave, clave.replace("_", " "))


def mensaje_datos_no_validos(errores: list[dict]) -> str:
    vistos: list[str] = []
    for e in errores:
        texto = f"{nombre_campo(e.get('loc'))} ({_PROBLEMAS.get(e.get('type', ''), 'no es válido')})"
        if texto not in vistos:
            vistos.append(texto)
    return f"Datos incompletos o no válidos: {', '.join(vistos)}."


# ---------------------------------------------------------------------------------------------------------------------
# Errores de la base
# ---------------------------------------------------------------------------------------------------------------------
_TABLAS = {"cuentas": "una cuenta", "categorias": "una categoría", "terceros": "un cliente", "usuarios": "un usuario",
           "reglas": "una regla", "cierres": "un cierre de caja", "movimientos": "un movimiento"}


def mensaje_integridad(error: sqlite3.IntegrityError) -> str:
    texto = str(error)
    if texto.startswith("FOREIGN KEY constraint failed"):
        return "La cuenta, categoría o cliente elegido ya no existe. Actualice la página e intente de nuevo."
    if texto.startswith("UNIQUE constraint failed"):
        tabla = texto.split(":", 1)[-1].strip().split(".", 1)[0]
        return f"Ya existe {_TABLAS.get(tabla, 'un registro')} con esos datos."
    if texto.startswith("NOT NULL constraint failed"):
        return "Falta un dato obligatorio. Revise el formulario e intente de nuevo."
    if texto.startswith("CHECK constraint failed"):
        return "Algún dato no es válido. Revise los valores e intente de nuevo."
    return texto   # mensaje de una regla de la base (RAISE), ya escrito para la persona


def _es_ocupada(error: sqlite3.OperationalError) -> bool:
    texto = str(error).lower()
    return isinstance(error, db.BaseOcupada) or "locked" in texto or "busy" in texto


# ---------------------------------------------------------------------------------------------------------------------
# Manejadores
# ---------------------------------------------------------------------------------------------------------------------
def _no_autenticado(request: Request, exc: NoAutenticado) -> Response:
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": MENSAJE_SESION}, status_code=401)
    if request.method == "GET":
        volver = destino_seguro(request.url.path + (f"?{request.url.query}" if request.url.query else ""))
        if volver and "session" in request.scope:
            request.session["volver"] = volver     # despues de ingresar se vuelve a esta pagina
    # BS-4: si traia una sesion que vencio o se anulo, el ingreso dice «Su sesion termino» (la primera visita no)
    vencida = getattr(request.state, "sesion_vencida", False)
    return RedirectResponse("/login?vencida=1" if vencida else "/login", status_code=303)


async def _error_validacion(request: Request, exc: ErrorValidacion) -> Response:
    return JSONResponse({"detail": str(exc)}, status_code=400)


async def _datos_no_validos(request: Request, exc: RequestValidationError) -> Response:
    return JSONResponse({"detail": mensaje_datos_no_validos(list(exc.errors()))}, status_code=422)


_EN_INGLES = {
    "Not Found": "No se encontró lo que busca.",
    "Method Not Allowed": "Esa acción no está disponible en esta dirección.",
    "There was an error parsing the body": "No se pudieron leer los datos enviados. Intente de nuevo.",
}


def _detalle(exc: StarletteHTTPException):
    detalle = exc.detail
    if isinstance(detalle, str):
        if detalle in _EN_INGLES:
            return _EN_INGLES[detalle]
        try:
            if detalle == HTTPStatus(exc.status_code).phrase:
                return "No se pudo completar la solicitud."
        except ValueError:
            pass
    return detalle


def _http(request: Request, exc: StarletteHTTPException) -> Response:
    if exc.status_code in (404, 405) and quiere_pagina(request):
        return pagina_de_error(request, 404)
    cuerpo = {"detail": _detalle(exc)}
    datos = getattr(exc, "datos", None)          # deps.Rechazo: datos para la pantalla, al lado de la frase
    if datos:
        cuerpo.update({"mensaje": cuerpo["detail"], **datos})
    return JSONResponse(cuerpo, status_code=exc.status_code, headers=getattr(exc, "headers", None))


async def _mes_cerrado(request: Request, exc: MesCerrado) -> Response:
    return JSONResponse({"detail": exc.mensaje, **exc.datos()}, status_code=423)


async def _integridad(request: Request, exc: sqlite3.IntegrityError) -> Response:
    log.warning("Dato rechazado por la base en %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse({"detail": mensaje_integridad(exc)}, status_code=400)


def _operacional(request: Request, exc: sqlite3.OperationalError) -> Response:
    if _es_ocupada(exc):
        log.warning("Base ocupada en %s %s: %s", request.method, request.url.path, exc)
        return JSONResponse({"detail": db.MENSAJE_OCUPADA}, status_code=503, headers={"Retry-After": "5"})
    log.error("Error de la base en %s %s", request.method, request.url.path, exc_info=exc)
    return respuesta_500(request)


def _numero_grande(request: Request, exc: OverflowError) -> Response:
    """Un numero que no cabe (p. ej. un id de 30 cifras: SQLite guarda enteros de hasta 19). Antes era un error 500."""
    log.warning("Número demasiado grande en %s %s: %s", request.method, request.url.path, exc, exc_info=exc)
    if quiere_pagina(request):
        return pagina_de_error(request, 404)
    return JSONResponse({"detail": MENSAJE_NUMERO_GRANDE}, status_code=400)


def _caracteres_no_validos(request: Request, exc: UnicodeEncodeError) -> Response:
    """Un texto con un caracter partido (mitad de un emoji) que SQLite no puede guardar. Antes era un error 500."""
    log.warning("Texto con caracteres no válidos en %s %s: %s", request.method, request.url.path, exc, exc_info=exc)
    return JSONResponse({"detail": MENSAJE_CARACTERES}, status_code=400)


def registrar(app: FastAPI) -> None:
    app.add_exception_handler(NoAutenticado, _no_autenticado)
    app.add_exception_handler(ErrorValidacion, _error_validacion)
    app.add_exception_handler(MesCerrado, _mes_cerrado)
    app.add_exception_handler(RequestValidationError, _datos_no_validos)
    app.add_exception_handler(StarletteHTTPException, _http)
    app.add_exception_handler(sqlite3.IntegrityError, _integridad)
    app.add_exception_handler(sqlite3.OperationalError, _operacional)
    app.add_exception_handler(OverflowError, _numero_grande)
    app.add_exception_handler(UnicodeEncodeError, _caracteres_no_validos)


class ErroresInesperados:
    """Cualquier error que nadie manejo: queda en el registro con el detalle y la persona ve un mensaje claro (500)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        iniciada = False

        async def enviar(mensaje: Message) -> None:
            nonlocal iniciada
            if mensaje["type"] == "http.response.start":
                iniciada = True
            await send(mensaje)

        try:
            await self.app(scope, receive, enviar)
        except Exception:
            log.exception("Error inesperado en %s %s", scope.get("method"), scope.get("path"))
            if iniciada:   # la respuesta ya habia empezado: no se puede cambiar
                return
            request = Request(scope, receive)
            respuesta = await run_in_threadpool(respuesta_500, request)
            await respuesta(scope, receive, send)
