"""Aplicacion web (FastAPI) de la contabilidad de Prontoenvios.

La capa web esta en app/web/, un modulo por area (ver docs/ESTRUCTURA.md). Orden de los middlewares, de afuera hacia
adentro: CabecerasDeSeguridad (cabeceras y peticiones de otros sitios) -> LimiteDeEnvio (tamano de lo enviado) ->
ErroresInesperados (500 con registro) -> SessionMiddleware (cookie de sesion) -> rutas.

Routers: create_app incluye solo, en orden de nombre, todo modulo de app/web que defina `router` (y `publico`, las
rutas sin sesion, antes que `router`), menos los modulos de apoyo (MODULOS_DE_APOYO). Para agregar un area basta con
crear app/web/<area>.py con su `router`: este archivo no se toca.
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
import sys
from contextlib import asynccontextmanager
from types import ModuleType

from fastapi import APIRouter, FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import __version__, db
from .config import APP_DIR, Settings, cargar_settings
from .services import recuperar_clave, respaldo
from .web import errores
from .web.deps import SESION_SEGUNDOS
from .web.seguridad import CabecerasDeSeguridad, FrenoDeIngreso, LimiteDeEnvio

log = logging.getLogger("contabilidad")

# Modulos de app/web que no son un area: no se incluyen aunque definan `router`.
MODULOS_DE_APOYO = ("comun", "deps", "errores", "seguridad", "subidas")

# REN-03: en Windows la espera por el turno del interprete se cuenta en milisegundos enteros; por debajo de 1 ms el
# relevo entre hilos es inmediato y una exportacion larga deja de frenar las peticiones de la caja (de ~1,5 s a ~0,1 s).
INTERVALO_DE_RELEVO = 0.0005


def modulos_con_rutas(paquete: ModuleType | None = None) -> list[ModuleType]:
    """Modulos del paquete (app.web por defecto) que definen `router` o `publico`, en orden de nombre."""
    if paquete is None:
        from . import web as paquete
    salida = []
    for info in sorted(pkgutil.iter_modules(paquete.__path__), key=lambda m: m.name):
        if info.ispkg or info.name.startswith("_") or info.name in MODULOS_DE_APOYO:
            continue
        modulo = importlib.import_module(f"{paquete.__name__}.{info.name}")
        if any(isinstance(getattr(modulo, nombre, None), APIRouter) for nombre in ("publico", "router")):
            salida.append(modulo)
    return salida


def incluir_routers(app: FastAPI, paquete: ModuleType | None = None) -> None:
    for modulo in modulos_con_rutas(paquete):
        for nombre in ("publico", "router"):      # publico primero: no pide sesion
            router = getattr(modulo, nombre, None)
            if isinstance(router, APIRouter):
                app.include_router(router)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or cargar_settings()
    settings.ensure_dirs()
    db.inicializar(settings.db_path, settings.respaldos_dir)
    sys.setswitchinterval(INTERVALO_DE_RELEVO)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Lo que dejaron las copias en datos/temp (paquetes de «Descargar todo», copias a medio armar) se borra al
        # arrancar aunque la copia automatica este apagada (PE-25). Con la copia automatica encendida,
        # automatico_si_corresponde lo vuelve a mirar y ya no encuentra nada.
        try:
            respaldo.limpiar_temp(settings, al_arrancar=True)
        except Exception as e:  # no lanza error; si algo raro pasa, el programa abre igual
            log.warning("No se pudo limpiar la carpeta temporal al arrancar: %s", e)
        try:
            conn = db.conectar(settings.db_path)
            try:
                activo = (db.get_config(conn, "respaldo_automatico", "si") or "si") == "si"
            finally:
                conn.close()
            if activo:
                respaldo.automatico_si_corresponde(settings)
        except Exception as e:  # un respaldo fallido no debe impedir trabajar
            log.warning("No se pudo guardar la copia de seguridad automatica: %s", e)
        yield

    # Sin /docs ni /openapi.json (API-16): la API es solo para las pantallas del programa.
    app = FastAPI(title="Contabilidad Prontoenvíos", version=__version__, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.freno = FrenoDeIngreso()
    app.state.codigos_clave = recuperar_clave.Codigos()     # codigos para restablecer la contrasena (5b)
    app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, session_cookie="contabilidad_sesion",
                       max_age=SESION_SEGUNDOS, same_site="lax", https_only=False)
    app.add_middleware(errores.ErroresInesperados)
    app.add_middleware(LimiteDeEnvio)
    app.add_middleware(CabecerasDeSeguridad)
    app.mount("/static", StaticFiles(directory=str(APP_DIR / "static")), name="static")
    incluir_routers(app)
    errores.registrar(app)
    return app
