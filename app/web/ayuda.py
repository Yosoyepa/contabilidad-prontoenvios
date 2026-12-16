"""Ayuda (F18): la pagina /ayuda (ayuda.html) y un tema (ayuda/<tema>.html).

- GET /ayuda: todos los temas que la persona puede leer, con su indice, el buscador y «Acerca del programa».
- GET /ayuda/{tema}: muestra templates/ayuda/<tema>.html si existe; si no (o si el nombre no es valido), el indice.
  El nombre del tema solo puede tener minusculas sin tilde, numeros, - y _ (como el nombre del archivo).
- GET /ayuda/manual-de-uso.pdf: el Manual de uso (docs/Manual de uso.pdf) para leerlo en el navegador (asi lo lee
  otro equipo de la red); 404 con la frase si no esta.
- POST /api/ayuda/abrir-manual: en este computador abre el manual en el lector de PDF de Windows, en su propia ventana
  ({ok: true}); desde otro equipo no abre nada aqui ({ok: false, url}: js/ayuda.js lleva a esa url). Lo usa el boton
  «Manual de uso (PDF)» de la ayuda (data-abrir-manual), para cualquiera que haya entrado.
- ?panel=1 (en /ayuda y en /ayuda/{tema}), para el panel lateral de ayuda (un iframe): la misma plantilla con
  `panel=True`. base.html, con `panel`, pinta un documento completo sin barras ni menu (sistema.css, sin app.js ni
  Alpine) con el bloque `contenido` dentro (BS-1). Asi el tema llega con sus estilos y con lo que la plantilla hace
  fuera del bloque ({% set %}, {% from ... import %}).

Cada plantilla recibe el contrato de render() mas:
  tema         el nombre pedido si es valido (tambien cuando se muestra el indice porque ese tema no tiene plantilla);
               None en /ayuda
  panel        bool
  textos       {clave: Markup} el bloque «tema» de cada plantilla ayuda/<clave>.html, ya armado con este mismo
               contexto: la pagina entera muestra el texto completo de cada tema (y su buscador lo encuentra), y el
               panel tiene a mano los demas temas. Un tema que falla al armarse se deja fuera (queda en el registro).
  teclas_pago  [{tecla, nombre}] las formas de pago de la caja con su tecla, como las arma caja.js (F1 Efectivo,
               F2 Nequi 1…, F4 Crédito), en orden de tecla
  acerca       {carpeta, este_computador, puesta}: la carpeta de los datos (solo la administradora), si la peticion
               viene de este computador («Abrir la carpeta») y la puesta en marcha {hechos, total, completa, oculta}
               (solo la administradora; None si no se pudo calcular)
"""
from __future__ import annotations

import logging
import os
import re
import sqlite3

import jinja2
from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, HTMLResponse
from markupsafe import Markup

from ..config import BASE_DIR
from ..services import escritorio as escritorio_srv
from ..services import puesta_en_marcha
from . import comun
from .deps import Rechazo, desde_este_computador, get_conn, usuario_actual

log = logging.getLogger("contabilidad.ayuda")

router = APIRouter(dependencies=[Depends(usuario_actual)])

TEMA_VALIDO = re.compile(r"[a-z0-9][a-z0-9_-]{0,59}")
MANUAL_PDF = BASE_DIR / "docs" / "Manual de uso.pdf"
URL_MANUAL = "/ayuda/manual-de-uso.pdf"
SIN_MANUAL = "No se encuentra el manual de uso en la carpeta del programa."


def _al_dia(nombre: str) -> jinja2.Template:
    """La plantilla `nombre` como la encuentra hoy el cargador de plantillas.

    La ayuda arma todos los temas en cada peticion, asi que tiene en memoria cada ayuda/<clave>.html. Si despues
    aparece otra plantilla con ese nombre antes en la ruta de busqueda (una carpeta de plantillas puesta encima, como
    en las pruebas), la de memoria ya no es la que corresponde: se vacia la memoria de plantillas y se carga de nuevo.
    """
    env = comun.templates.env
    plantilla = env.get_template(nombre)
    try:
        _, archivo, _ = env.loader.get_source(env, nombre)
    except jinja2.TemplateNotFound:
        return plantilla
    if archivo and plantilla.filename and os.path.normcase(os.path.abspath(archivo)) != os.path.normcase(
            os.path.abspath(plantilla.filename)):
        if env.cache is not None:
            env.cache.clear()
        plantilla = env.get_template(nombre)
    return plantilla


def plantilla_de_tema(tema: str) -> str | None:
    """Nombre de la plantilla del tema si es valido y existe; si no, None."""
    if not TEMA_VALIDO.fullmatch(tema or ""):
        return None
    nombre = f"ayuda/{tema}.html"
    try:
        _al_dia(nombre)
    except jinja2.TemplateNotFound:
        return None
    return nombre


def temas_con_plantilla() -> list[str]:
    """Claves de los temas que tienen su plantilla ayuda/<clave>.html (las partes compartidas, como _partes.html, no
    son temas: su nombre no es valido)."""
    try:
        nombres = comun.templates.env.list_templates(extensions=["html"])
    except (TypeError, AttributeError):          # un cargador que no sabe listar: solo la frase corta de cada tema
        return []
    claves = {n[len("ayuda/"):-len(".html")] for n in nombres if n.startswith("ayuda/") and n.count("/") == 1}
    return sorted(c for c in claves if TEMA_VALIDO.fullmatch(c))


def textos_de_temas(contexto: dict) -> dict[str, Markup]:
    """{clave: texto} con el bloque «tema» de cada plantilla de tema, armado con `contexto`."""
    textos: dict[str, Markup] = {}
    for clave in temas_con_plantilla():
        try:
            plantilla = _al_dia(f"ayuda/{clave}.html")
            bloque = plantilla.blocks.get("tema")
            if bloque is None:
                continue
            texto = "".join(bloque(plantilla.new_context(dict(contexto)))).strip()
        except Exception as e:  # noqa: BLE001 - un tema con un error no tumba la ayuda
            log.warning("No se pudo armar el tema de ayuda «%s»: %s", clave, e)
            continue
        if texto:
            textos[clave] = Markup(texto)
    return textos


# Como armarPagos() de static/js/caja.js: F4 es siempre «Crédito» y cada cuenta activa usa la tecla guardada en
# Configuración › Cuentas (F1 a F9) si nadie la tomó antes. La que no tiene tecla no recibe otra (R2-09): no sale aquí y
# en la caja se elige con un clic.
TECLA_CREDITO = "F4"


def _teclas_pago(conn: sqlite3.Connection) -> list[dict]:
    """[{tecla, nombre}] las formas de pago de la caja con su tecla, en orden de tecla (Crédito incluido)."""
    try:
        filas = conn.execute("SELECT nombre, atajo FROM cuentas WHERE activa = 1 ORDER BY orden, id").fetchall()
    except sqlite3.Error as e:
        log.warning("No se pudieron leer las teclas de las cuentas: %s", e)
        return []
    usadas = {TECLA_CREDITO}
    lista = []
    for nombre, atajo in filas:
        tecla = (atajo or "").strip().upper()
        if re.fullmatch(r"F[1-9]", tecla) and tecla not in usadas:
            usadas.add(tecla)
            lista.append({"tecla": tecla, "nombre": nombre})
    lista.append({"tecla": TECLA_CREDITO, "nombre": "Crédito"})
    return sorted(lista, key=lambda p: int(p["tecla"][1:]))


def _acerca(request: Request, conn: sqlite3.Connection, es_admin: bool) -> dict:
    acerca = {"carpeta": None, "este_computador": desde_este_computador(request), "puesta": None}
    if not es_admin:
        return acerca                              # API-19: el cajero no ve rutas de este computador
    try:
        acerca["carpeta"] = str(request.app.state.settings.data_dir.resolve())
    except OSError:
        acerca["carpeta"] = str(request.app.state.settings.data_dir)
    try:
        p = puesta_en_marcha.calcular(conn)
        acerca["puesta"] = {k: p[k] for k in ("hechos", "total", "completa", "oculta")}
    except Exception as e:  # noqa: BLE001 - la ayuda se ve aunque la puesta en marcha falle
        log.warning("No se pudo calcular la puesta en marcha para la ayuda: %s", e)
    return acerca


def _ayuda(request: Request, conn: sqlite3.Connection, usuario: dict, plantilla: str, tema: str | None,
           panel: bool) -> HTMLResponse:
    titulo = comun.titulo_de("ayuda")
    es_admin = usuario.get("rol") == "admin"
    propio = {"tema": tema, "panel": bool(panel), "teclas_pago": _teclas_pago(conn),
              "acerca": _acerca(request, conn, es_admin)}
    contexto = comun.contexto_base(request, "ayuda", titulo)
    contexto.update(propio)
    contexto["request"] = request
    return comun.render(request, plantilla, "ayuda", titulo, textos=textos_de_temas(contexto), **propio)


@router.get(URL_MANUAL)              # antes de /ayuda/{tema}, que si no se lo quedaria
def manual_de_uso():
    if not MANUAL_PDF.is_file():
        raise Rechazo(404, SIN_MANUAL)
    return FileResponse(MANUAL_PDF, media_type="application/pdf",
                        headers={"Content-Disposition": 'inline; filename="Manual de uso.pdf"'})


@router.post("/api/ayuda/abrir-manual")
def abrir_manual(request: Request):
    if not desde_este_computador(request):
        return {"ok": False, "url": URL_MANUAL}
    if not MANUAL_PDF.is_file():
        raise Rechazo(404, SIN_MANUAL)
    escritorio_srv.abrir_carpeta(MANUAL_PDF)       # os.startfile: el lector de PDF de Windows, en su propia ventana
    return {"ok": True}


@router.get("/ayuda", response_class=HTMLResponse)
def pagina_ayuda(request: Request, panel: bool = False, conn: sqlite3.Connection = Depends(get_conn),
                 usuario: dict = Depends(usuario_actual)):
    return _ayuda(request, conn, usuario, "ayuda.html", None, panel)


@router.get("/ayuda/{tema}", response_class=HTMLResponse)
def pagina_ayuda_tema(tema: str, request: Request, panel: bool = False, conn: sqlite3.Connection = Depends(get_conn),
                      usuario: dict = Depends(usuario_actual)):
    plantilla = plantilla_de_tema(tema)
    if plantilla is None:       # el indice, con el tema pedido (si el nombre es valido) para que lo busque o lo nombre
        return _ayuda(request, conn, usuario, "ayuda.html", tema if TEMA_VALIDO.fullmatch(tema or "") else None, panel)
    return _ayuda(request, conn, usuario, plantilla, tema, panel)
