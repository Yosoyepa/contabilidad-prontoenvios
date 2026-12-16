"""Modo servidor: lo usa Contabilidad.exe para iniciar el programa sin consola.

A diferencia de `run.py` a secas (pensado para verlo en una consola), aqui:
  - no se imprime nada ni se abre el navegador: la ventana la abre el lanzador;
  - los errores quedan en datos/registro/programa.log;
  - si el puerto configurado esta ocupado se toma otro libre;
  - el programa se apaga cuando el lanzador lo pide (evento de Windows) o cuando el lanzador desaparece;
  - el archivo de estado (clave=valor) que lee el lanzador dice ok=1 solo cuando el servidor de verdad empezo a
    atender (API-14 g); si no arranca, dice ok=0 y error=<frase en espanol para la persona>. Los errores con mensaje
    ya redactado (configuracion, actualizacion de la base, base ocupada) van tal cual; los demas, con una frase
    general y el detalle en el registro (nunca «NombreDeExcepcion: texto en ingles»).
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import socket
import sys
import threading
from pathlib import Path

from . import __version__
from .config import ErrorDeConfiguracion, Settings, cargar_settings

log = logging.getLogger("contabilidad")

PUERTOS_ALTERNOS = 30
# Una caja (config.ini con [puesto], docs/INSTALADOR.md) trabaja con los datos del computador principal: no abre
# servidor propio
MENSAJE_CAJA = ("Este computador es una caja de Contabilidad: trabaja con los datos del computador principal y no abre "
                "un programa propio. Ábralo con el acceso directo «Contabilidad».")


class ErrorDeArranque(Exception):
    """Fallo al iniciar con un mensaje ya redactado para la persona (el lanzador lo muestra tal cual)."""


def configurar_registro(settings: Settings) -> Path:
    """Registro de errores en un archivo que rota (3 archivos de 1 MB)."""
    carpeta = settings.data_dir / "registro"
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / "programa.log"
    manejador = logging.handlers.RotatingFileHandler(ruta, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"))
    raiz = logging.getLogger()
    for h in list(raiz.handlers):
        raiz.removeHandler(h)
    raiz.addHandler(manejador)
    raiz.setLevel(logging.WARNING)
    for nombre in ("contabilidad", "uvicorn", "uvicorn.error"):
        logging.getLogger(nombre).setLevel(logging.INFO)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    return ruta


def abrir_socket(host: str, puerto: int) -> socket.socket:
    """Escucha en el puerto configurado; si esta ocupado prueba los siguientes y al final uno cualquiera."""
    candidatos = [puerto + i for i in range(PUERTOS_ALTERNOS)] + [0]
    ultimo: OSError | None = None
    for p in candidatos:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # en Windows evita compartir el puerto con otro programa
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind((host, p))
            s.listen(128)
            s.set_inheritable(False)
            return s
        except OSError as e:
            ultimo = e
            s.close()
    raise OSError(f"No hay un puerto libre para iniciar el programa ({ultimo}).")


def escribir_estado(ruta: str | None, datos: dict) -> None:
    """Archivo clave=valor (UTF-8), escrito de una sola vez para que el lanzador nunca lo lea a medias."""
    if not ruta:
        return
    destino = Path(ruta)
    texto = "".join(f"{k}={str(v).replace(chr(13), ' ').replace(chr(10), ' ')}\n" for k, v in datos.items())
    temporal = destino.with_name(destino.name + ".tmp")
    temporal.write_text(texto, encoding="utf-8")
    os.replace(temporal, destino)


def _vigilar_salida(detener, nombre_evento: str | None, pid_padre: int | None) -> None:
    """Hilo que espera la orden de salir (evento con nombre) o la muerte del lanzador, y entonces apaga el servidor."""
    if os.name != "nt" or not (nombre_evento or pid_padre):
        return
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenEventW.restype = wintypes.HANDLE
    k32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.WaitForMultipleObjects.restype = wintypes.DWORD
    k32.WaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD]
    sincronizar = 0x00100000
    manijas = []
    if nombre_evento:
        h = k32.OpenEventW(sincronizar, False, nombre_evento)
        if h:
            manijas.append(h)
        else:
            log.warning("No se pudo abrir el evento de salida %s (error %s)", nombre_evento, ctypes.get_last_error())
    if pid_padre:
        h = k32.OpenProcess(sincronizar, False, pid_padre)
        if h:
            manijas.append(h)
        else:  # el lanzador ya no existe: no tiene sentido seguir
            log.warning("El lanzador (pid %s) ya no existe; se apaga el programa.", pid_padre)
            detener()
            return
    if not manijas:
        return

    def esperar() -> None:
        arreglo = (wintypes.HANDLE * len(manijas))(*manijas)
        k32.WaitForMultipleObjects(len(manijas), arreglo, False, 0xFFFFFFFF)
        log.info("Se pidió cerrar el programa.")
        detener()

    threading.Thread(target=esperar, name="vigilar-salida", daemon=True).start()


def _argumento(argv: list[str], nombre: str) -> str | None:
    if nombre in argv:
        i = argv.index(nombre)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


def mensaje_inesperado(ruta_registro: Path | str | None) -> str:
    """Frase para un fallo de arranque sin mensaje propio (el detalle tecnico queda en el registro)."""
    donde = f" El detalle quedó anotado en «{ruta_registro}»." if ruta_registro else ""
    return f"No se pudo iniciar el programa por un error inesperado.{donde} Vuelva a abrirlo; si sigue igual, " \
           "pida ayuda con ese archivo."


def mensaje_de_arranque(error: BaseException, ruta_registro: Path | str | None = None) -> str:
    """Lo que ve la persona cuando el programa no arranca: el mensaje ya redactado o la frase general."""
    from . import db

    if isinstance(error, (ErrorDeArranque, ErrorDeConfiguracion, db.ErrorDeMigracion, db.BaseOcupada)):
        return str(error)
    return mensaje_inesperado(ruta_registro)


def crear_app_o_explicar(settings: Settings):
    """create_app(settings) con los errores de la base explicados (ErrorDeArranque con la frase para la persona).
    El orden importa: ErrorDeMigracion y BaseOcupada traen su mensaje; sqlite3.DatabaseError no."""
    import sqlite3

    from . import db
    from .main import create_app

    try:
        return create_app(settings)
    except (db.ErrorDeMigracion, db.BaseOcupada, ErrorDeConfiguracion) as e:   # ya redactados: tal cual
        raise ErrorDeArranque(str(e)) from e
    except sqlite3.DatabaseError as e:
        raise ErrorDeArranque(
            f"No se pudo abrir la base de datos: {db.explicar_error(e)}. Si el problema sigue, recupere la última "
            f"copia de seguridad de la carpeta «{settings.respaldos_dir}».") from e
    except OSError as e:
        raise ErrorDeArranque(
            f"No se puede usar la carpeta de datos «{settings.data_dir}»: no existe o no se puede escribir en ella. "
            "Revise que la carpeta del programa esté en un lugar donde usted pueda guardar archivos.") from e


def servidor_que_avisa(config, al_arrancar):
    """uvicorn.Server que llama `al_arrancar()` cuando de verdad empezo a atender (no antes: si el arranque falla,
    nunca se llama)."""
    import uvicorn

    class Servidor(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started and not self.should_exit:
                al_arrancar()

    return Servidor(config)


def ejecutar(argv: list[str]) -> int:
    """Punto de entrada de `run.py --servidor [--estado ARCHIVO] [--evento NOMBRE] [--padre PID]`."""
    ruta_estado = _argumento(argv, "--estado")
    nombre_evento = _argumento(argv, "--evento")
    pid_txt = _argumento(argv, "--padre")
    pid_padre = int(pid_txt) if pid_txt and pid_txt.isdigit() else None
    ruta_registro: Path | None = None
    try:
        settings = cargar_settings()
        if settings.es_puesto:
            raise ErrorDeArranque(MENSAJE_CAJA)
        try:
            settings.ensure_dirs()
            ruta_registro = configurar_registro(settings)
        except OSError as e:
            raise ErrorDeArranque(
                f"No se puede usar la carpeta de datos «{settings.data_dir}»: no existe o no se puede escribir en ella. "
                "Revise que la carpeta del programa esté en un lugar donde usted pueda guardar archivos.") from e
        log.info("Iniciando Contabilidad %s (datos en %s)", __version__, settings.data_dir)

        import uvicorn

        app = crear_app_o_explicar(settings)
        try:
            sock = abrir_socket(settings.host, settings.puerto)
        except OSError as e:
            raise ErrorDeArranque(f"No se pudo iniciar el programa: {e}") from e
        puerto = sock.getsockname()[1]
        if puerto != settings.puerto:
            log.warning("El puerto %s estaba ocupado; se usa el %s.", settings.puerto, puerto)
        config = uvicorn.Config(app, log_config=None, log_level="info", access_log=False,
                                timeout_graceful_shutdown=3)

        def listo() -> None:          # API-14 g: ok=1 solo cuando ya atiende peticiones
            escribir_estado(ruta_estado, {
                "ok": 1, "puerto": puerto, "url": f"http://127.0.0.1:{puerto}/", "datos": settings.data_dir,
                "registro": ruta_registro, "version": __version__, "pid": os.getpid(),
            })
            log.info("Listo en el puerto %s.", puerto)

        servidor = servidor_que_avisa(config, listo)

        def detener() -> None:
            servidor.should_exit = True

        _vigilar_salida(detener, nombre_evento, pid_padre)
        try:
            servidor.run(sockets=[sock])
        except SystemExit as e:       # uvicorn sale asi si no pudo arrancar (el motivo quedo en el registro)
            if not servidor.started:
                raise ErrorDeArranque(mensaje_inesperado(ruta_registro)) from e
            raise
        if not servidor.started:
            raise ErrorDeArranque(mensaje_inesperado(ruta_registro))
        log.info("Programa cerrado.")
        return 0
    except Exception as e:  # cualquier fallo de arranque debe llegar al lanzador con un mensaje claro
        log.exception("No se pudo iniciar el programa")
        mensaje = mensaje_de_arranque(e, ruta_registro)
        try:
            escribir_estado(ruta_estado, {"ok": 0, "error": mensaje, "registro": ruta_registro or ""})
        except OSError:
            pass
        if sys.stderr is not None:          # con pythonw.exe no hay donde escribir
            print(mensaje, file=sys.stderr)
        return 1
