"""Seguridad comun a todas las rutas.

- CabecerasDeSeguridad (API-16): cabeceras de seguridad en todas las respuestas; rechazo (403) de las peticiones que
  cambian datos enviadas desde otra pagina (cabecera Origin de otro sitio) y (400) de las que llegan con un nombre de
  sitio de internet en Host (una pagina de internet que hace que su dominio apunte a este PC, "DNS rebinding").
- LimiteDeEnvio (API-17): tamano maximo de lo que se envia en una peticion (413 con un mensaje claro). El limite por
  archivo lo revisa cada ruta (ver subidas.py).
- FrenoDeIngreso (API-07): espera creciente tras contrasenas equivocadas, por usuario y por equipo. Nunca bloquea
  para siempre.
Son middlewares ASGI puros (no BaseHTTPMiddleware).
"""
from __future__ import annotations

import ipaddress
import json
import math
import threading
import time
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MB = 1024 * 1024

# Compatible con Alpine.js ('unsafe-eval') y con los <script> y estilos que hoy van dentro de las plantillas
# ('unsafe-inline'). No permite nada de fuera del programa. Las pantallas solo se pueden mostrar dentro del mismo
# programa (por ejemplo, la impresion en un marco), nunca dentro de otra pagina.
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; object-src 'none'; "
       "base-uri 'self'; form-action 'self'; frame-ancestors 'self'")
CABECERAS = (
    ("x-content-type-options", "nosniff"),
    ("x-frame-options", "SAMEORIGIN"),
    ("referrer-policy", "same-origin"),
    ("content-security-policy", CSP),
)
METODOS_SEGUROS = {"GET", "HEAD", "OPTIONS"}
MENSAJE_OTRO_SITIO = ("Por seguridad se rechazó esta acción porque no vino de las pantallas del programa. "
                      "Recargue la página e intente de nuevo.")
MENSAJE_DIRECCION = ("Esta dirección no sirve para abrir el programa. Ábralo con la dirección de este computador "
                     "(por ejemplo http://127.0.0.1:8765) o con la que muestra el programa para los otros equipos.")
# Nombres de la red local que no se pueden registrar en internet
_SUFIJOS_LOCALES = (".local", ".lan", ".home", ".localdomain", ".internal", ".home.arpa", ".localhost")


async def _responder_json(send: Send, estado: int, detalle: str, extra: dict | None = None) -> None:
    cuerpo = json.dumps({"detail": detalle}, ensure_ascii=False).encode("utf-8")
    cabeceras = [(b"content-type", b"application/json"), (b"content-length", str(len(cuerpo)).encode())]
    for k, v in (extra or {}).items():
        cabeceras.append((k.encode("latin-1"), v.encode("latin-1")))
    await send({"type": "http.response.start", "status": estado, "headers": cabeceras})
    await send({"type": "http.response.body", "body": cuerpo})


def host_permitido(host: str | None) -> bool:
    """True si el programa se abrio con una IP, con localhost o con un nombre de la red local (sin punto, o terminado
    en .local, .lan...). Un dominio de internet en Host es una pagina ajena que hizo apuntar su nombre a este PC."""
    if host is None:
        return True
    texto = host.strip().lower()
    if texto.startswith("["):                       # IPv6 entre corchetes, con o sin puerto
        return texto.find("]") > 1
    nombre = texto.rsplit(":", 1)[0] if texto.count(":") == 1 else texto
    nombre = nombre.rstrip(".")
    if not nombre:
        return False
    try:
        ipaddress.ip_address(nombre)
        return True
    except ValueError:
        pass
    return "." not in nombre or nombre.endswith(_SUFIJOS_LOCALES)


def mismo_origen(scope: Scope) -> bool:
    """False si la peticion la envio otra pagina (Origin de otro sitio, o "null")."""
    h = Headers(scope=scope)
    origen = h.get("origin")
    if origen is not None:
        if origen.strip().lower() == "null":
            return False
        partes = urlsplit(origen.strip())
        return bool(partes.netloc) and partes.netloc.lower() == (h.get("host") or "").lower()
    # Sin Origin (programas que no son navegadores, o navegadores antiguos): solo se rechaza lo que el navegador
    # marca como enviado desde otro sitio.
    return h.get("sec-fetch-site", "same-origin").lower() in ("same-origin", "none")


class CabecerasDeSeguridad:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        es_api = scope.get("path", "").startswith("/api/")

        async def enviar(mensaje: Message) -> None:
            if mensaje["type"] == "http.response.start":
                cabeceras = MutableHeaders(scope=mensaje)
                for nombre, valor in CABECERAS:
                    if nombre not in cabeceras:
                        cabeceras[nombre] = valor
                if es_api and "cache-control" not in cabeceras:
                    cabeceras["cache-control"] = "no-store"
            await send(mensaje)

        if not host_permitido(Headers(scope=scope).get("host")):
            await _responder_json(enviar, 400, MENSAJE_DIRECCION)
            return
        if scope.get("method", "GET") not in METODOS_SEGUROS and not mismo_origen(scope):
            await _responder_json(enviar, 403, MENSAJE_OTRO_SITIO)
            return
        await self.app(scope, receive, enviar)


# ---------------------------------------------------------------------------------------------------------------------
# Tamano de lo que se envia
# ---------------------------------------------------------------------------------------------------------------------
# Maximo por peticion. Se pueden cambiar (las pruebas lo hacen); el maximo por archivo esta en subidas.py.
LIMITES = {"soportes": 130 * MB, "importar": 60 * MB, "reporte": 25 * MB, "general": 5 * MB}
# Si lo anunciado no pasa de esto, se recibe y se descarta antes de responder (el navegador muestra el mensaje en
# lugar de "conexion interrumpida"); si es mas, se responde de una vez.
DESCARTAR_HASTA = 300 * MB


def tipo_de_envio(ruta: str) -> str:
    if ruta == "/api/adjuntos":
        return "soportes"
    if ruta == "/api/importar/subir":
        return "importar"
    if ruta.startswith("/api/conciliacion/") and ruta.endswith("/reporte"):     # el reporte de Certipostal (Caja · mes)
        return "reporte"
    return "general"


def mensaje_muy_grande(limite: int) -> str:
    return (f"Lo que intenta enviar es demasiado grande: el máximo es {limite // MB} MB por envío. "
            "Envíe menos archivos a la vez o archivos más pequeños.")


class LimiteDeEnvio:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method", "GET") in METODOS_SEGUROS:
            await self.app(scope, receive, send)
            return
        limite = LIMITES[tipo_de_envio(scope.get("path", ""))]
        anunciado = Headers(scope=scope).get("content-length")
        if anunciado is not None and anunciado.strip().isdigit() and int(anunciado) > limite:
            if int(anunciado) <= DESCARTAR_HASTA:
                await _descartar(receive)
            await _responder_json(send, 413, mensaje_muy_grande(limite), {"connection": "close"})
            return

        recibido = 0
        excedido = False
        respondido = False

        async def recibir() -> Message:
            nonlocal recibido, excedido
            if excedido:
                return {"type": "http.disconnect"}
            mensaje = await receive()
            if mensaje["type"] == "http.request":
                recibido += len(mensaje.get("body", b""))
                if recibido > limite:
                    excedido = True
                    return {"type": "http.disconnect"}
            return mensaje

        async def enviar(mensaje: Message) -> None:
            nonlocal respondido
            if excedido:   # lo que responda la ruta se cambia por el aviso de tamano
                if mensaje["type"] == "http.response.start" and not respondido:
                    respondido = True
                    await _responder_json(send, 413, mensaje_muy_grande(limite), {"connection": "close"})
                return
            await send(mensaje)

        try:
            await self.app(scope, recibir, enviar)
        except Exception:
            if not excedido:
                raise
        if excedido and not respondido:
            await _responder_json(send, 413, mensaje_muy_grande(limite), {"connection": "close"})


async def _descartar(receive: Receive) -> None:
    leido = 0
    while leido <= DESCARTAR_HASTA:
        mensaje = await receive()
        if mensaje["type"] != "http.request":
            return
        leido += len(mensaje.get("body", b""))
        if not mensaje.get("more_body", False):
            return


# ---------------------------------------------------------------------------------------------------------------------
# Intentos de ingreso
# ---------------------------------------------------------------------------------------------------------------------
def duracion(segundos: int) -> str:
    """'45 segundos', '1 minuto', '15 minutos'."""
    if segundos < 60:
        return "1 segundo" if segundos <= 1 else f"{segundos} segundos"
    minutos = math.ceil(segundos / 60)
    return "1 minuto" if minutos == 1 else f"{minutos} minutos"


class FrenoDeIngreso:
    """Cuenta las contrasenas equivocadas por usuario escrito y por equipo (IP).

    Desde el intento fallido numero `umbral` hay que esperar `espera_inicial` segundos, y el doble con cada fallo
    siguiente, hasta `espera_maxima`. Una hora sin fallos lo olvida todo, y un ingreso correcto borra la cuenta de ese
    usuario y de ese equipo. Mientras hay que esperar, la contrasena ni se revisa (y no cuenta como otro fallo).
    """

    def __init__(self, umbral_usuario: int = 5, umbral_equipo: int = 20, espera_inicial: int = 30,
                 espera_maxima: int = 15 * 60, olvido: int = 3600, reloj=time.monotonic) -> None:
        self.umbral_usuario = umbral_usuario
        self.umbral_equipo = umbral_equipo
        self.espera_inicial = espera_inicial
        self.espera_maxima = espera_maxima
        self.olvido = olvido
        self.reloj = reloj
        self._fallos: dict[tuple[str, str], list] = {}   # (tipo, clave) -> [fallos seguidos, momento del ultimo]
        self._candado = threading.Lock()

    def _vigente(self, llave: tuple[str, str], ahora: float) -> list | None:
        dato = self._fallos.get(llave)
        if dato and ahora - dato[1] > self.olvido:
            del self._fallos[llave]
            return None
        return dato

    def _falta(self, llave: tuple[str, str], umbral: int, ahora: float) -> float:
        dato = self._vigente(llave, ahora)
        if not dato or dato[0] < umbral:
            return 0.0
        espera = min(self.espera_inicial * 2 ** min(dato[0] - umbral, 20), self.espera_maxima)
        return max(0.0, dato[1] + espera - ahora)

    def espera(self, usuario: str, equipo: str) -> int:
        """Segundos que faltan para poder intentar de nuevo (0 = puede intentar ya)."""
        with self._candado:
            ahora = self.reloj()
            falta = max(self._falta(("u", usuario), self.umbral_usuario, ahora),
                        self._falta(("e", equipo), self.umbral_equipo, ahora))
        return math.ceil(falta)

    def fallo(self, usuario: str, equipo: str) -> None:
        with self._candado:
            ahora = self.reloj()
            for llave in (("u", usuario), ("e", equipo)):
                dato = self._vigente(llave, ahora)
                self._fallos[llave] = [(dato[0] if dato else 0) + 1, ahora]
            if len(self._fallos) > 5000:   # no crece sin fin
                for llave in [k for k, v in self._fallos.items() if ahora - v[1] > self.olvido]:
                    del self._fallos[llave]

    def exito(self, usuario: str, equipo: str) -> None:
        with self._candado:
            self._fallos.pop(("u", usuario), None)
            self._fallos.pop(("e", equipo), None)
