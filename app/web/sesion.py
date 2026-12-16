"""Sesion: ingreso, salida, primer uso, cambio de la propia contrasena, restablecerla y /salud.

- Ingreso (API-07): tras varias contrasenas equivocadas hay que esperar (seguridad.FrenoDeIngreso; 429 con el tiempo
  que falta). Cada fallo queda en la bitacora con el usuario escrito y el equipo. El mismo freno vale para el ingreso
  de la pagina (POST /login) y para el de los dialogos (POST /api/sesion/ingresar).
- POST /api/sesion/ingresar {usuario, clave} -> {usuario: {id, usuario, nombre, rol}} y la cookie de sesion: volver a
  entrar sin perder la pantalla cuando la sesion vence, y «Cambiar de persona». Bitacora: «cambio_de_persona» si ya
  habia otra persona con sesion, «iniciar_sesion» si no. 401 si la clave no sirve; 429 si hay que esperar.
- /login?volver=/ruta (IS-2) y el campo oculto `volver` del formulario (BS-4): despues de ingresar se vuelve ahi (solo
  rutas de este programa: deps.destino_seguro). Si una pagina pide sesion porque la que traia vencio o se anulo, se
  llega a /login?vencida=1 (la plantilla dice «Su sesion termino»).
- Restablecer la contrasena desde este computador (5b, services/recuperar_clave.py): POST /api/sesion/restablecer/
  iniciar {usuario} -> {ok: true} y POST /api/sesion/restablecer/confirmar {usuario, codigo, nueva} -> {ok: true};
  solo desde este computador (403 desde otro equipo), con freno de intentos (429).
- Primer uso en 3 pasos (BS-2): POST /primer-uso crea la administradora y lleva a /primer-uso?paso=2; los pasos 2 y 3
  se muestran con la sesion de la administradora.
- Primer uso con una copia (F02, «Ya tengo una copia de seguridad»): GET /primer-uso/copia, POST /primer-uso/copia
  (cuadro de Windows y resumen de la copia) y POST /primer-uso/recuperar {ruta}. Solo sin usuarios ni movimientos (con
  movimientos, el paso 1 dice cuantos hay y las tres rutas vuelven a el) y solo desde este computador; la recuperacion
  queda en la bitacora (recuperar_copia, «desde el primer uso»).
- Salir y cambiar la contrasena anulan las demas sesiones del usuario (API-08; ver deps.py).
- GET /salud (API-06) es publica: dice que en este puerto corre este programa, sin datos del negocio.
"""
from __future__ import annotations

import logging
import sqlite3
import threading

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel

from .. import __version__, db
from ..config import APP_DIR
from ..services import auth, escritorio, recuperar_clave, respaldo
from ..util import ErrorValidacion, hoy_local
from . import comun, copias
from .deps import (MENSAJE_SOLO_ESTE_COMPUTADOR, Rechazo, desde_este_computador, destino_seguro, get_conn,
                   iniciar_sesion, solo_este_computador, tiene_permiso, usuario_actual, usuario_de)
from .seguridad import FrenoDeIngreso, duracion

log = logging.getLogger("contabilidad")

publico = APIRouter()
router = APIRouter(dependencies=[Depends(usuario_actual)])

MENSAJE_INGRESO_FALLIDO = "Usuario o contraseña incorrectos."
# Sin usuario no hay a quién revisarle la contraseña: no es un intento fallido (ni cuenta para el freno ni va a la
# bitácora) y login.html marca «Usuario» (error sin nada escrito), como el cuadro «Su sesión terminó» (QA1-cajero-20)
MENSAJE_SIN_USUARIO = "Escriba su usuario."


@publico.get("/salud")
def salud(request: Request):
    """Para saber si en este puerto corre este programa (run.py, la caja y el instalador: app/red.py). Sin datos del
    negocio: el nombre del computador (lo ve quien instala una caja), la version, la huella de la carpeta de datos y si
    atiende a otros computadores de la red (`red`, host distinto de 127.0.0.1)."""
    import socket

    settings = request.app.state.settings
    return {"app": "contabilidad", "version": __version__, "instancia": settings.identificador,
            "equipo": socket.gethostname(), "red": settings.acepta_red}


# Icono de la pestana (lo genera lanzador/hacer_icono.py)
FAVICON = APP_DIR / "static" / "favicon.ico"


@publico.get("/favicon.ico", include_in_schema=False)
def favicon():
    if not FAVICON.is_file():
        raise HTTPException(status_code=404, detail="No se encontró lo que busca.")
    return FileResponse(FAVICON, media_type="image/x-icon", headers={"Cache-Control": "max-age=86400"})


# ---------------------------------------------------------------- ingreso
def _pantalla_ingreso(request: Request, *, error: str | None = None, escrito: str = "", status_code: int = 200,
                      headers: dict | None = None, volver: str | None = None,
                      sesion_vencida: bool = False) -> HTMLResponse:
    # «¿Olvidó su contraseña?» ofrece restablecerla solo en este computador (las rutas lo exigen: 403 desde una caja);
    # en otro equipo dice qué hacer
    return comun.render(request, "login.html", "login", comun.titulo_de("login"), status_code=status_code,
                        headers=headers, error=error, usuario_escrito=escrito, volver=volver,
                        sesion_vencida=sesion_vencida, este_computador=desde_este_computador(request))


def _freno(request: Request) -> FrenoDeIngreso:
    return request.app.state.freno


def _equipo(request: Request) -> str:
    return request.client.host if request.client else "desconocido"


def mensaje_espera(espera: int) -> str:
    return f"Demasiados intentos con una contraseña equivocada. Espere {duracion(espera)} y vuelva a intentarlo."


def _rechazo_por_espera(espera: int) -> Rechazo:
    r = Rechazo(429, mensaje_espera(espera), espera=espera)
    r.headers = {"Retry-After": str(espera)}
    return r


def _autenticar(request: Request, conn: sqlite3.Connection, escrito: str, clave: str) -> tuple[dict | None, int]:
    """(usuario, 0) si la clave sirve; (None, 0) si no (cuenta como intento fallido y queda en la bitacora);
    (None, segundos) si hay que esperar (la clave ni se revisa)."""
    clave_usuario, equipo = escrito.lower(), _equipo(request)
    espera = _freno(request).espera(clave_usuario, equipo)
    if espera:
        return None, espera
    u = auth.autenticar(conn, escrito, clave)
    if not u:
        _freno(request).fallo(clave_usuario, equipo)
        with db.transaccion(conn):
            existe = db.escalar(conn, "SELECT id FROM usuarios WHERE usuario = ?", (clave_usuario,))
            db.bitacora(conn, None, "inicio_fallido", "usuario", existe, f"«{escrito[:60]}» desde {equipo}")
        return None, 0
    _freno(request).exito(clave_usuario, equipo)
    return u, 0


@publico.get("/login", response_class=HTMLResponse)
def login(request: Request, volver: str | None = None, vencida: str | None = None,
          conn: sqlite3.Connection = Depends(get_conn)):
    if not auth.hay_usuarios(conn):
        return RedirectResponse("/primer-uso", status_code=303)
    destino = destino_seguro(volver)
    if destino:
        request.session["volver"] = destino     # IS-2: POST /login vuelve ahi aunque el formulario no lo mande
    return _pantalla_ingreso(request, volver=destino, sesion_vencida=bool(vencida))


@publico.post("/login", response_class=HTMLResponse)
def login_post(request: Request, usuario: str = Form(""), clave: str = Form(""), volver: str = Form(""),
               conn: sqlite3.Connection = Depends(get_conn)):
    escrito = (usuario or "").strip()[:100]
    destino = destino_seguro(volver) or destino_seguro(request.session.get("volver"))
    if not escrito:
        return _pantalla_ingreso(request, error=MENSAJE_SIN_USUARIO, escrito="", status_code=401, volver=destino)
    u, espera = _autenticar(request, conn, escrito, clave)
    if espera:
        return _pantalla_ingreso(request, escrito=escrito, status_code=429, headers={"Retry-After": str(espera)},
                                 error=mensaje_espera(espera), volver=destino)
    if not u:
        return _pantalla_ingreso(request, error=MENSAJE_INGRESO_FALLIDO, escrito=escrito, status_code=401,
                                 volver=destino)
    iniciar_sesion(request, u)
    with db.transaccion(conn):
        db.bitacora(conn, u["id"], "iniciar_sesion", "usuario", u["id"], f"desde {_equipo(request)}")
    return RedirectResponse(destino or pantalla_de_inicio(conn, u), status_code=303)


class IngresarIn(BaseModel):
    usuario: str = ""
    clave: str = ""


@publico.post("/api/sesion/ingresar")
def api_ingresar(data: IngresarIn, request: Request, conn: sqlite3.Connection = Depends(get_conn)):
    """Ingreso desde un dialogo (sesion vencida o «Cambiar de persona»): la pantalla sigue donde estaba."""
    escrito = (data.usuario or "").strip()[:100]
    if not escrito:
        raise HTTPException(status_code=401, detail=MENSAJE_SIN_USUARIO)
    u, espera = _autenticar(request, conn, escrito, data.clave or "")
    if espera:
        raise _rechazo_por_espera(espera)
    if not u:
        raise HTTPException(status_code=401, detail=MENSAJE_INGRESO_FALLIDO)
    anterior = usuario_de(conn, request.session)
    iniciar_sesion(request, u)
    equipo = _equipo(request)
    with db.transaccion(conn):
        if anterior and anterior["id"] != u["id"]:
            db.bitacora(conn, u["id"], "cambio_de_persona", "usuario", u["id"],
                        f"antes estaba {anterior['nombre']} ({anterior['usuario']}); desde {equipo}")
        else:
            db.bitacora(conn, u["id"], "iniciar_sesion", "usuario", u["id"], f"desde {equipo}")
    return {"usuario": {"id": u["id"], "usuario": u["usuario"], "nombre": u["nombre"], "rol": u["rol"]}}


def pantalla_de_inicio(conn: sqlite3.Connection, usuario: dict) -> str:
    """A donde llega quien ingresa sin una pagina pendiente: Inicio, o la caja si es un cajero sin la casilla
    «informes» (F15: su Inicio solo tendria el resumen del dia)."""
    return "/" if tiene_permiso(conn, usuario, "informes") else comun.DESTINO_SIN_PERMISO


# ---------------------------------------------------------------- salida
def _salir(request: Request, conn: sqlite3.Connection) -> RedirectResponse:
    u = usuario_de(conn, request.session)
    if u:
        with db.transaccion(conn):
            auth.anular_sesiones(conn, u["id"])     # tambien las de otros equipos o navegadores
            db.bitacora(conn, u["id"], "cerrar_sesion", "usuario", u["id"], None)
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@publico.get("/salir")
def salir(request: Request, conn: sqlite3.Connection = Depends(get_conn)):
    return _salir(request, conn)


@publico.post("/salir")
def salir_post(request: Request, conn: sqlite3.Connection = Depends(get_conn)):
    return _salir(request, conn)


# ---------------------------------------------------------------- primer uso
PASOS_CON_SESION = ("2", "3")     # 2: datos del negocio (PUT /api/config); 3: saldos (POST /api/cuentas/saldos-iniciales)


def _hay_movimientos(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT EXISTS (SELECT 1 FROM movimientos)").fetchone()[0] == 1


def _lo_que_hay(conn: sqlite3.Connection) -> str:
    """Los datos que ya trae la base sin usuarios (por ejemplo, los Excel importados al instalar), en palabras:
    «11.754 movimientos, del 1 de octubre de 2024 al 17 de julio de 2026». "" si no tiene movimientos. El paso 1 lo
    dice y entonces no ofrece «Ya tengo una copia de seguridad» (la copia reemplazaria esos datos)."""
    n, desde, hasta = conn.execute("SELECT COUNT(*), MIN(fecha), MAX(fecha) FROM movimientos").fetchone()
    return _movimientos_en_palabras(n, desde, hasta) if n else ""


@publico.get("/primer-uso", response_class=HTMLResponse)
def primer_uso(request: Request, paso: str | None = None, conn: sqlite3.Connection = Depends(get_conn)):
    if auth.hay_usuarios(conn):
        u = usuario_de(conn, request.session)
        if u is None:
            return RedirectResponse("/login", status_code=303)
        if u["rol"] != "admin" or paso not in PASOS_CON_SESION:
            return RedirectResponse(pantalla_de_inicio(conn, u), status_code=303)
        request.state.usuario = u
        return comun.render(request, "primer_uso.html", "primer_uso", comun.titulo_de("primer_uso"), error=None,
                            datos={}, paso=int(paso))
    return comun.render(request, "primer_uso.html", "primer_uso", comun.titulo_de("primer_uso"), error=None,
                        datos={}, paso=1, lo_que_hay=_lo_que_hay(conn))


@publico.post("/primer-uso", response_class=HTMLResponse)
def primer_uso_post(request: Request, negocio: str = Form(""), nombre: str = Form(""), usuario: str = Form(""),
                    clave: str = Form(""), clave2: str = Form(""), conn: sqlite3.Connection = Depends(get_conn)):
    if auth.hay_usuarios(conn):
        return RedirectResponse("/login", status_code=303)
    datos = {"negocio": negocio, "nombre": nombre, "usuario": usuario}
    try:
        if clave != clave2:
            raise ErrorValidacion("Las contraseñas no coinciden.")
        with db.transaccion(conn):
            if auth.hay_usuarios(conn):        # se revisa dentro: dos personas a la vez no crean dos administradores
                return RedirectResponse("/login", status_code=303)
            uid = auth.crear_usuario(conn, usuario, nombre, clave, "admin")
            if negocio.strip():
                db.set_config(conn, "nombre_negocio", negocio.strip()[:120])
            # F03: Pendientes mira la operacion diaria desde hoy (la historia que se importe despues no la llena)
            if not (db.get_config(conn, "fecha_inicio_uso") or "").strip():
                db.set_config(conn, "fecha_inicio_uso", hoy_local())
            db.bitacora(conn, uid, "primer_uso", "usuario", uid, None)
    except ErrorValidacion as e:
        return comun.render(request, "primer_uso.html", "primer_uso", comun.titulo_de("primer_uso"),
                            status_code=400, error=str(e), datos=datos, paso=1, lo_que_hay=_lo_que_hay(conn))
    iniciar_sesion(request, db.fila(conn, "SELECT * FROM usuarios WHERE id = ?", (uid,)))
    return RedirectResponse("/primer-uso?paso=2", status_code=303)      # BS-2: sigue con los datos del negocio


# ---------------------------------------------------------------- primer uso: «Ya tengo una copia de seguridad» (F02)
# Solo mientras no hay usuarios ni movimientos, y solo desde este computador (el cuadro de Windows sale en esta
# pantalla). Si la base ya trae movimientos (por ejemplo, los Excel importados al instalar), las tres rutas vuelven al
# paso 1 sin recuperar nada: la copia los reemplazaría sin avisar. Para cambiar unos datos que ya existen está
# Configuración › Copias de seguridad (muestra lo que se perdería, pide la contraseña y permite deshacer).
#   GET  /primer-uso/copia        explica y ofrece «Buscar la copia…»
#   POST /primer-uso/copia        abre el cuadro de Windows, revisa la copia elegida y muestra lo que trae
#   POST /primer-uso/recuperar    {ruta}: la recupera (sin contraseña: todavía no hay datos ni usuarios) y ofrece
#                                 «Entrar» con los usuarios de la copia (si no trae usuarios, crear la cuenta)
TIPOS_COPIA = [("Copia de la contabilidad (.db o .zip)", "*.db;*.zip")]
_recuperando_primer_uso = threading.Lock()


def _sin_copia_en_el_primer_uso(conn: sqlite3.Connection) -> RedirectResponse | None:
    """A dónde va quien pide recuperar una copia en el primer uso cuando ya no toca: /login si ya hay usuarios; el
    paso 1 si la base ya trae movimientos (allí dice cuántos). None si se puede seguir."""
    if auth.hay_usuarios(conn):
        return RedirectResponse("/login", status_code=303)
    if _hay_movimientos(conn):
        return RedirectResponse("/primer-uso", status_code=303)
    return None


def _pantalla_copia(request: Request, estado: str, *, error: str | None = None, info: dict | None = None,
                    status_code: int = 200) -> HTMLResponse:
    """Primer uso en modo «recuperar una copia»: estado elegir | revisar | listo."""
    return comun.render(request, "primer_uso.html", "primer_uso", "Recuperar una copia de seguridad",
                        status_code=status_code, error=None, datos={}, paso=1,
                        recuperacion={"estado": estado, "error": error, "info": info})


def _movimientos_en_palabras(n: int, desde: str | None, hasta: str | None) -> str:
    """«11.754 movimientos, del 1 de octubre de 2024 al 17 de julio de 2026» (n > 0)."""
    fin = respaldo.dia_texto(hasta)
    # con años distintos, las dos fechas llevan el año: «del 1 de octubre de 2024 al 7 de diciembre de 2026», no
    # «… al 7 de diciembre», que se lee como del primer año (QA1-administradora-13, pedido de Bancos y Nequi)
    if desde and hasta and desde[:4] != hasta[:4] and not fin.endswith(hasta[:4]):
        fin += f" de {hasta[:4]}"
    return f"{respaldo._miles(n)} {'movimiento' if n == 1 else 'movimientos'}, del {respaldo.dia_texto(desde)} al {fin}"


def _lo_que_trae(info: dict) -> dict:
    """Resumen de la copia para la pantalla, ya en palabras."""
    n = info.get("movimientos") or 0
    movimientos = _movimientos_en_palabras(n, info.get("desde"), info.get("hasta")) if n else "Ninguno"
    return {"nombre": info.get("nombre"), "ruta": info.get("ruta"), "fecha_copia": info.get("fecha_copia"),
            "movimientos": movimientos, "negocio": info.get("negocio") or "", "usuarios": info.get("usuarios") or [],
            "soportes": info.get("soportes") or 0, "anterior": bool(info.get("anterior")),
            "hasta": respaldo.dia_texto(info.get("hasta")) if info.get("hasta") else ""}


@publico.get("/primer-uso/copia", response_class=HTMLResponse)
def primer_uso_copia(request: Request, conn: sqlite3.Connection = Depends(get_conn)):
    otra = _sin_copia_en_el_primer_uso(conn)
    if otra:
        return otra
    return _pantalla_copia(request, "elegir")


@publico.post("/primer-uso/copia", response_class=HTMLResponse)
def primer_uso_buscar_copia(request: Request, conn: sqlite3.Connection = Depends(get_conn)):
    otra = _sin_copia_en_el_primer_uso(conn)
    if otra:
        return otra
    if not desde_este_computador(request):
        return _pantalla_copia(request, "elegir", error=MENSAJE_SOLO_ESTE_COMPUTADOR, status_code=403)
    try:
        ruta = escritorio.elegir_archivo("Elegir la copia de seguridad", TIPOS_COPIA)
    except escritorio.CuadroOcupado:
        return _pantalla_copia(request, "elegir", status_code=409,
                               error="Ya hay un cuadro de Windows abierto. Ciérrelo y vuelva a intentarlo.")
    except ErrorValidacion as e:
        return _pantalla_copia(request, "elegir", error=str(e), status_code=400)
    if not ruta:
        return _pantalla_copia(request, "elegir")        # canceló el cuadro
    try:
        info = respaldo.revisar(request.app.state.settings, copias.ruta_de_archivo(ruta))
    except ErrorValidacion as e:
        return _pantalla_copia(request, "elegir", error=str(e), status_code=400)
    return _pantalla_copia(request, "revisar", info=_lo_que_trae(info))


@publico.post("/primer-uso/recuperar", response_class=HTMLResponse)
def primer_uso_recuperar(request: Request, ruta: str = Form(""), conn: sqlite3.Connection = Depends(get_conn)):
    if not desde_este_computador(request):
        return _pantalla_copia(request, "elegir", error=MENSAJE_SOLO_ESTE_COMPUTADOR, status_code=403)
    if not _recuperando_primer_uso.acquire(blocking=False):
        return _pantalla_copia(request, "elegir", status_code=409,
                               error="Ya se está recuperando la copia. Espere un momento y abra el programa de nuevo.")
    try:
        # se revisa con el candado tomado: dos envíos no recuperan dos veces, y nunca encima de unos movimientos que
        # ya están (por ejemplo, los Excel importados al instalar)
        otra = _sin_copia_en_el_primer_uso(conn)
        if otra:
            return otra
        try:
            resultado = respaldo.recuperar(request.app.state.settings, copias.ruta_de_archivo(ruta),
                                           como="primer_uso")
        except ErrorValidacion as e:
            return _pantalla_copia(request, "elegir", error=str(e), status_code=400)
    finally:
        _recuperando_primer_uso.release()
    request.session.clear()
    return _pantalla_copia(request, "listo", info={**_lo_que_trae(resultado["copia"]),
                                                    "traidos": resultado["soportes"]})


# ---------------------------------------------------------------- contrasena propia
class ClaveIn(BaseModel):
    actual: str
    nueva: str


@router.post("/api/mi-clave")
def cambiar_mi_clave(data: ClaveIn, request: Request, conn: sqlite3.Connection = Depends(get_conn),
                     usuario: dict = Depends(usuario_actual)):
    guardada = db.escalar(conn, "SELECT clave_hash FROM usuarios WHERE id = ?", (usuario["id"],))
    if not auth.verificar_clave(data.actual, guardada):
        raise ErrorValidacion("La contraseña actual no es correcta.")
    with db.transaccion(conn):
        marca = auth.cambiar_clave(conn, usuario["id"], data.nueva)
        db.bitacora(conn, usuario["id"], "cambiar_clave", "usuario", usuario["id"], "la cambió la misma persona")
    request.session["t"] = marca   # esta sesion sigue abierta; las demas quedaron anuladas
    return {"ok": True}


# ---------------------------------------------------------------- restablecer la contrasena desde este computador
class RestablecerIn(BaseModel):
    usuario: str = ""


class ConfirmarIn(BaseModel):
    usuario: str = ""
    codigo: str = ""
    nueva: str = ""


def _llave_freno(usuario: str) -> str:
    return f"restablecer:{(usuario or '').strip().lower()[:100]}"      # aparte del ingreso de ese usuario


@publico.post("/api/sesion/restablecer/iniciar", dependencies=[Depends(solo_este_computador)])
def restablecer_iniciar(data: RestablecerIn, request: Request, conn: sqlite3.Connection = Depends(get_conn)):
    """Deja el codigo en <datos>/RESTABLECER-CONTRASEÑA.txt y abre esa carpeta. Igual respuesta si el usuario no
    existe (el archivo lo explica)."""
    carpeta = request.app.state.settings.data_dir
    try:
        ruta = recuperar_clave.iniciar(conn, carpeta, request.app.state.codigos_clave, data.usuario,
                                       _equipo(request))
    except OSError as e:
        log.warning("No se pudo escribir el archivo para restablecer la contraseña: %s", e)
        raise ErrorValidacion(f"No se pudo dejar el código en la carpeta de datos («{carpeta}»). Revise que se pueda "
                              "guardar en ella e intente de nuevo.")
    try:
        escritorio.mostrar_archivo(ruta)
    except OSError as e:          # el codigo ya esta en el archivo: se puede abrir la carpeta a mano
        log.warning("No se pudo abrir la carpeta de datos en el Explorador: %s", e)
    return {"ok": True}


@publico.post("/api/sesion/restablecer/confirmar", dependencies=[Depends(solo_este_computador)])
def restablecer_confirmar(data: ConfirmarIn, request: Request, conn: sqlite3.Connection = Depends(get_conn)):
    llave, equipo = _llave_freno(data.usuario), _equipo(request)
    espera = _freno(request).espera(llave, equipo)
    if espera:
        raise _rechazo_por_espera(espera)
    try:
        recuperar_clave.confirmar(conn, request.app.state.settings.data_dir, request.app.state.codigos_clave,
                                  data.usuario, data.codigo, data.nueva, equipo)
    except recuperar_clave.CodigoMalo:
        _freno(request).fallo(llave, equipo)
        raise
    _freno(request).exito(llave, equipo)
    return {"ok": True}
