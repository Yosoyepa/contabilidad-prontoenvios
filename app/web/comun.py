"""Comun a todas las pantallas: plantillas Jinja2, menu y render() con el contrato de base.html.

Contrato: TODA plantilla que se muestre con render() recibe exactamente estas variables (ademas de las propias de cada
pantalla, que se pasan en **contexto):

    usuario   {id, usuario, nombre, rol} de la sesion, o None (ingreso, primer uso, paginas de error sin sesion)
    es_admin  bool
    menu      lista de grupos {grupo, items: [{clave, titulo, url, icono, activo}]}, ya filtrada por rol y por lo que
              puede ver el cajero (en Jinja sirven `g.items` y `g['items']`: ver _Grupo)
    pagina    clave de la pantalla actual ("caja", "movimientos"...; fuera del menu: "login", "error"...)
    titulo    titulo de la pantalla (el mismo del menu)
    negocio   datos del negocio (Negocio, un dict): nombre, nit, direccion, telefono, ciudad, correo, responsable,
              pie_documentos y descripcion; texto vacio si falta. Escrito solo, {{ negocio }}, da el nombre (como
              antes, cuando era texto) y negocio == "texto" compara el nombre; {{ negocio|tojson }} da el dict.
    hoy       fecha de hoy 'AAAA-MM-DD' (reloj de este PC)
    ahora     fecha y hora 'AAAA-MM-DD HH:MM:SS' del reloj de este PC (p. ej. «Emitido el ...» de los documentos:
              {{ ahora|marca_tiempo }})
    version   version del programa
    permisos  {"informes", "bancos", "movimientos", "cartera"} -> bool: lo que puede ver esta persona (F15). La
              administradora, todo; el cajero, lo que diga Configuracion; sin sesion, nada.
    copia     ultima copia de seguridad de la base (pie de la barra lateral y del ingreso):
              {momento 'AAAA-MM-DD HH:MM:SS', texto «hoy, 8:02 a. m.» / «ayer, …» / «4 dic, …», al_dia: de hoy o de
              ayer}, o None si no hay ninguna

Filtros de Jinja para todas las plantillas (misma salida que app.js): pesos, fecha_corta, fecha_larga, marca_tiempo,
valor_en_letras y con_punto (la frase con su punto final, sin repetirlo tras «p. m.» o «S.A.»: {{ texto|con_punto }})
(ver app/util.py).

Respuestas JSON grandes (REN-02): una ruta sincrona que devuelve mucho (extracto, caja del dia, movimientos...) debe
terminar con `return comun.json_en_hilo(datos)`. Si devuelve el dict, FastAPI lo convierte en el bucle de eventos, que
atiende a todos, y mientras tanto la caja no responde; asi el JSON se arma en el hilo de trabajo de la peticion.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from urllib.parse import urlencode

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .. import __version__, claves_config, db
from ..config import APP_DIR
from ..services import respaldo
from ..util import (MESES_CORTOS, ahora, con_punto, fecha_corta, fecha_larga, hoy_local, marca_tiempo, pesos,
                    valor_en_letras)

log = logging.getLogger("contabilidad")

PLANTILLAS = APP_DIR / "templates"
templates = Jinja2Templates(directory=str(PLANTILLAS))

NEGOCIO_POR_DEFECTO = "Prontoenvíos"
# Bloque de las plantillas con el contenido de la pantalla (sin menu ni barra): lo usa /ayuda/{tema}?panel=1.
BLOQUE_CONTENIDO = "contenido"


def estatico(ruta: str) -> str:
    """URL de un archivo de /static con su fecha de modificacion: el navegador siempre toma la ultima version."""
    try:
        v = str(int((APP_DIR / "static" / ruta).stat().st_mtime))
    except OSError:
        v = __version__
    return f"/static/{ruta}?v={v}"


templates.env.globals["version"] = __version__
templates.env.globals["estatico"] = estatico
templates.env.filters["pesos"] = pesos
templates.env.filters["fecha_corta"] = fecha_corta
templates.env.filters["fecha_larga"] = fecha_larga
templates.env.filters["marca_tiempo"] = marca_tiempo
templates.env.filters["valor_en_letras"] = valor_en_letras
templates.env.filters["con_punto"] = con_punto


# ---------------------------------------------------------------------------------------------------------------------
# Respuestas JSON grandes (REN-02)
# ---------------------------------------------------------------------------------------------------------------------
class RespuestaJSON(JSONResponse):
    """JSONResponse que convierte con json.dumps directo: lo que este no conoce (fechas, Decimal, conjuntos...) pasa
    por jsonable_encoder de FastAPI, uno por uno, y sale igual que si FastAPI hubiera convertido todo."""

    def render(self, content: Any) -> bytes:
        return json.dumps(content, ensure_ascii=False, allow_nan=False, indent=None, separators=(",", ":"),
                          default=jsonable_encoder).encode("utf-8")


def json_en_hilo(datos: Any, status_code: int = 200) -> JSONResponse:
    """Respuesta JSON ya armada, para el final de una ruta sincrona (`def`, no `async def`) que devuelve mucho.

    FastAPI corre la ruta en un hilo de trabajo, pero el dict que devuelve lo convierte despues en el bucle de eventos,
    que atiende todas las peticiones: con el extracto de todo el rango (4 MB) eso frenaba la caja ~0,4 s (REN-02).
    Armada aqui, la conversion queda en el hilo de la ruta y FastAPI entrega la respuesta tal cual. Mismo contenido.
    """
    return RespuestaJSON(datos, status_code=status_code)


# ---------------------------------------------------------------------------------------------------------------------
# Menu
# ---------------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Opcion:
    clave: str
    titulo: str
    url: str
    icono: str
    solo_admin: bool = False
    permiso: str | None = None     # casilla de «Lo que puede ver el cajero» que la muestra (F15)


MENU: tuple[tuple[str, tuple[Opcion, ...]], ...] = (
    ("Operación", (
        Opcion("inicio", "Inicio", "/", "inicio"),
        Opcion("caja", "Caja del día", "/caja", "caja"),
        Opcion("guias", "Buscar guía", "/guias", "guia"),
        Opcion("cartera", "Cartera", "/cartera", "cartera"),
    )),
    ("Libros", (
        Opcion("movimientos", "Movimientos", "/movimientos", "movimientos", permiso="movimientos"),
        Opcion("cuentas", "Bancos y Nequi", "/cuentas", "banco", permiso="bancos"),
        Opcion("clientes", "Clientes", "/clientes", "clientes"),
        Opcion("informes", "Informes", "/informes", "informes", permiso="informes"),
    )),
    ("Administración", (
        Opcion("importar", "Importar Excel", "/importar", "importar", solo_admin=True),
        Opcion("configuracion", "Configuración", "/configuracion", "configuracion"),
        Opcion("ayuda", "Ayuda", "/ayuda", "ayuda"),
    )),
)
OPCIONES: dict[str, Opcion] = {o.clave: o for _, opciones in MENU for o in opciones}
# Titulo de las pantallas que no estan en el menu
TITULOS_FUERA_DEL_MENU = {"login": "Entrar", "primer_uso": "Primer uso", "imprimir_caja": "Cierre de caja",
                          "error": "Algo salió mal", "muestra": "Muestra del sistema",
                          "imprimir_muestra": "Documento de muestra"}
# A donde va quien abre una pantalla que no puede ver (y donde empieza el cajero sin «Informes y utilidad», sesion.py).
# Con ir_sin_permiso llega con ?sin-permiso=<casilla> y base.html le dice por qué (QA1-cajero-17).
DESTINO_SIN_PERMISO = "/caja"
PARAMETRO_SIN_PERMISO = "sin-permiso"


def titulo_de(pagina: str) -> str:
    if pagina in OPCIONES:
        return OPCIONES[pagina].titulo
    return TITULOS_FUERA_DEL_MENU.get(pagina, "")


def puede_ver(usuario: dict | None, clave: str, permisos: dict | None = None) -> bool:
    """True si la persona puede ver esa pantalla. `permisos` (de permisos_de) solo cuenta para el cajero; sin
    permisos se mira solo el rol."""
    if not usuario:
        return False
    o = OPCIONES.get(clave)
    if o is None:
        return True
    if usuario.get("rol") == "admin":
        return True
    if o.solo_admin:
        return False
    return o.permiso is None or permisos is None or bool(permisos.get(o.permiso, True))


class _Items(list):
    """Opciones de un grupo. Tambien se puede llamar, como dict.items() (ver _Grupo)."""

    def __init__(self, opciones: list, grupo: dict):
        super().__init__(opciones)
        self._grupo = grupo

    def __call__(self):
        return dict.items(self._grupo)


class _Grupo(dict):
    """{"grupo": ..., "items": [...]}. En Jinja `g.items` buscaria primero el metodo items() de dict; aqui devuelve la
    lista de opciones, y `g.items()` sigue funcionando como en cualquier dict (tojson incluido)."""

    @property
    def items(self):  # type: ignore[override]
        return _Items(self["items"], self)


def menu_para(usuario: dict | None, pagina: str, permisos: dict | None = None) -> list[dict]:
    """Menu del contrato: grupos con las opciones que la persona puede ver. Sin sesion, vacio."""
    if not usuario:
        return []
    salida = []
    for grupo, opciones in MENU:
        items = [{"clave": o.clave, "titulo": o.titulo, "url": o.url, "icono": o.icono, "activo": o.clave == pagina}
                 for o in opciones if puede_ver(usuario, o.clave, permisos)]
        if items:
            salida.append(_Grupo(grupo=grupo, items=items))
    return salida


# ---------------------------------------------------------------------------------------------------------------------
# Datos del negocio y permisos
# ---------------------------------------------------------------------------------------------------------------------
# clave de config -> clave en `negocio`
CLAVES_NEGOCIO = {"nombre_negocio": "nombre", "nit": "nit", "direccion": "direccion", "telefono": "telefono",
                  "ciudad": "ciudad", "correo": "correo", "responsable": "responsable",
                  "pie_documentos": "pie_documentos", "descripcion_negocio": "descripcion"}


class Negocio(dict):
    """Datos del negocio para las plantillas: {nombre, nit, direccion, telefono, ciudad, correo, responsable,
    pie_documentos, descripcion}, todos texto ('' si falta; el nombre, NEGOCIO_POR_DEFECTO).

    Se usaba como texto (el nombre): {{ negocio }}, f"{negocio}" y negocio == "Prontoenvíos" siguen dando el nombre.
    En Jinja: negocio.nit o negocio['nit']; {{ negocio|tojson }} entrega el dict completo.
    """

    CAMPOS = tuple(CLAVES_NEGOCIO.values())

    def __init__(self, datos: dict | None = None):
        datos = datos or {}
        super().__init__({c: str(datos.get(c) or "") for c in self.CAMPOS})
        if not self["nombre"]:
            self["nombre"] = NEGOCIO_POR_DEFECTO

    def __str__(self) -> str:
        return self["nombre"]

    def __format__(self, especificacion: str) -> str:
        return format(str(self), especificacion)

    def __eq__(self, otro) -> bool:
        if isinstance(otro, str):
            return self["nombre"] == otro
        return dict.__eq__(self, otro)

    def __ne__(self, otro) -> bool:
        return not self.__eq__(otro)

    __hash__ = None  # type: ignore[assignment]


def leer_negocio(conn: sqlite3.Connection) -> Negocio:
    """Datos del negocio en una sola consulta."""
    marcas = ", ".join("?" * len(CLAVES_NEGOCIO))
    guardado = {r[0]: r[1] for r in conn.execute(f"SELECT clave, valor FROM config WHERE clave IN ({marcas})",
                                                 tuple(CLAVES_NEGOCIO))}
    return Negocio({campo: guardado.get(clave) for clave, campo in CLAVES_NEGOCIO.items()})


PERMISOS_COMPLETOS = {k: True for k in claves_config.PERMISOS_CAJERO}
NADA_VISIBLE = {k: False for k in claves_config.PERMISOS_CAJERO}


def permisos_para(conn: sqlite3.Connection, usuario: dict | None) -> dict[str, bool]:
    """Lo que puede ver la persona (F15): la administradora todo, el cajero lo de Configuracion, sin sesion nada."""
    if not usuario:
        return dict(NADA_VISIBLE)
    if usuario.get("rol") == "admin":
        return dict(PERMISOS_COMPLETOS)
    return claves_config.leer_permisos(conn)


def _datos_de_la_base(request: Request, usuario: dict | None) -> tuple[Negocio, dict[str, bool]]:
    """Negocio y permisos. Usa la conexion de la peticion si hay; si la base falla, valores fijos."""
    conn: sqlite3.Connection | None = getattr(request.state, "conn", None)
    propia = None
    try:
        if conn is None:
            propia = conn = db.conectar(request.app.state.settings.db_path)
        permisos = getattr(request.state, "permisos", None)
        if permisos is None:
            permisos = request.state.permisos = permisos_para(conn, usuario)
        return leer_negocio(conn), permisos
    except Exception as e:  # una pagina de error no debe fallar porque la base fallo
        log.warning("No se pudieron leer los datos del negocio: %s", e)
        return Negocio(), (dict(PERMISOS_COMPLETOS) if usuario and usuario.get("rol") == "admin" else dict(NADA_VISIBLE))
    finally:
        if propia is not None:
            propia.close()


# ---------------------------------------------------------------------------------------------------------------------
# render
# ---------------------------------------------------------------------------------------------------------------------
def copia_de_seguridad(request: Request) -> dict | None:
    """La copia de seguridad mas reciente, como la muestran la barra lateral y el ingreso (variable `copia`)."""
    try:
        momento = respaldo.ultima(request.app.state.settings)
    except Exception as e:  # el pie de la pantalla no debe fallar por esto
        log.warning("No se pudo revisar la ultima copia de seguridad: %s", e)
        return None
    if momento is None:
        return None
    m = datetime.fromtimestamp(momento)
    dias = (date.today() - m.date()).days
    hora = marca_tiempo(m).split(", ", 1)[1]
    if dias == 0:
        texto = f"hoy, {hora}"
    elif dias == 1:
        texto = f"ayer, {hora}"
    elif m.year == date.today().year:
        texto = f"{m.day} {MESES_CORTOS[m.month - 1]}, {hora}"
    else:
        texto = marca_tiempo(m)
    return {"momento": m.strftime("%Y-%m-%d %H:%M:%S"), "texto": texto, "al_dia": 0 <= dias <= 1}


def contexto_base(request: Request, pagina: str, titulo: str) -> dict:
    """Variables del contrato (ver el comienzo de este archivo) para una plantilla."""
    usuario = getattr(request.state, "usuario", None)
    negocio, permisos = _datos_de_la_base(request, usuario)
    return {
        "usuario": usuario,
        "es_admin": bool(usuario and usuario.get("rol") == "admin"),
        "menu": menu_para(usuario, pagina, permisos),
        "pagina": pagina,
        "titulo": titulo,
        "negocio": negocio,
        "hoy": hoy_local(),
        "ahora": ahora(),
        "version": __version__,
        "permisos": permisos,
        "copia": copia_de_seguridad(request),
    }


def render(request: Request, plantilla: str, pagina: str, titulo: str, *, status_code: int = 200,
           headers: dict | None = None, **contexto) -> HTMLResponse:
    """Muestra una plantilla con el contrato completo. `contexto` agrega las variables propias de la pantalla
    (no reemplace las del contrato: base.html cuenta con ellas)."""
    ctx = contexto_base(request, pagina, titulo)
    ctx.update(contexto)
    return templates.TemplateResponse(request, plantilla, ctx, status_code=status_code, headers=headers)


def render_bloque(request: Request, plantilla: str, bloque: str, pagina: str, titulo: str,
                  **contexto) -> HTMLResponse:
    """Solo un bloque de la plantilla (p. ej. BLOQUE_CONTENIDO, sin menu ni barra), con el contrato completo. Si la
    plantilla no tiene ese bloque, la plantilla entera."""
    ctx = contexto_base(request, pagina, titulo)
    ctx.update(contexto)
    ctx.setdefault("request", request)
    tmpl = templates.env.get_template(plantilla)
    if bloque in tmpl.blocks:
        texto = "".join(tmpl.blocks[bloque](tmpl.new_context(ctx)))
    else:
        texto = tmpl.render(ctx)
    return HTMLResponse(texto)


def pagina(request: Request, clave: str, plantilla: str | None = None, **contexto) -> HTMLResponse:
    """Atajo para las pantallas del menu: plantilla <clave>.html y el titulo del menu. Si la persona no puede ver
    esa pantalla (rol o permisos del cajero), la lleva a la caja con el aviso de por que (ir_sin_permiso)."""
    usuario = getattr(request.state, "usuario", None)
    if usuario and usuario.get("rol") != "admin" and OPCIONES.get(clave) and OPCIONES[clave].permiso:
        _, permisos = _datos_de_la_base(request, usuario)
        if not puede_ver(usuario, clave, permisos):
            return ir_sin_permiso(OPCIONES[clave].permiso)
    return render(request, plantilla or f"{clave}.html", clave, titulo_de(clave), **contexto)


# ---------------------------------------------------------------------------------------------------------------------
# Pantalla que no puede ver (F15, QA1-cajero-17)
# ---------------------------------------------------------------------------------------------------------------------
def ir_sin_permiso(permiso: str) -> RedirectResponse:
    """A la caja de hoy, con el aviso de la casilla que le falta: para toda pagina o documento que el cajero abra por la
    direccion (Atras, un marcador, la casilla que se apago con la pantalla abierta) y no pueda ver. Antes llegaba a la
    caja sin saber por que. Una casilla desconocida lleva a la caja sin aviso."""
    if permiso in claves_config.PERMISOS_CAJERO:
        return RedirectResponse(f"{DESTINO_SIN_PERMISO}?{PARAMETRO_SIN_PERMISO}={permiso}", status_code=303)
    return RedirectResponse(DESTINO_SIN_PERMISO, status_code=303)


def aviso_sin_permiso(request: Request | None, permisos: dict | None) -> dict | None:
    """Para base.html (global de Jinja): {titulo, detalle, direccion} del aviso de quien llego con
    ?sin-permiso=<casilla>, con la frase de la API y de la vista Mes (deps.mensaje_sin_permiso partida en el primer
    punto: «No tiene permiso para ver los movimientos de otros días» y «Si lo necesita, pídale a la administradora…»);
    direccion: la misma sin ?sin-permiso= (base.html la pone en la barra para que recargar no repita el aviso). None si
    de verdad no le falta esa casilla (la administradora, el cajero que ya la tiene, un enlace escrito a mano)."""
    try:
        casilla = request.query_params.get(PARAMETRO_SIN_PERMISO) if request is not None else None
        if not casilla or casilla not in claves_config.PERMISOS_CAJERO or not isinstance(permisos, dict):
            return None
        if permisos.get(casilla, True):
            return None
        resto = [(k, v) for k, v in request.query_params.multi_items() if k != PARAMETRO_SIN_PERMISO]
        direccion = request.url.path + (f"?{urlencode(resto)}" if resto else "")
    except Exception:  # una pagina de error sin peticion completa no debe fallar por el aviso
        return None
    from .deps import mensaje_sin_permiso   # deps importa comun al usarse: aqui, no al cargar el modulo
    titulo, _, detalle = mensaje_sin_permiso(casilla).partition(". ")
    return {"titulo": titulo, "detalle": detalle, "direccion": direccion}


templates.env.globals["aviso_sin_permiso"] = aviso_sin_permiso


def en_el_principal(request: Request | None) -> bool:
    """Para _modales.html (global de Jinja): si la página se abrió en el computador principal, donde están el escáner de
    documentos y las ventanas de Windows (deps.desde_este_computador). En una caja o un celular, «Escanear» lo dice de
    una vez, sin intentarlo. Sin petición (una página de error), True: el servidor decide al escanear."""
    if request is None or not hasattr(request, "client"):
        return True
    from .deps import desde_este_computador   # deps importa comun al usarse: aqui, no al cargar el modulo
    try:
        return desde_este_computador(request)
    except Exception:
        return True


templates.env.globals["en_el_principal"] = en_el_principal
