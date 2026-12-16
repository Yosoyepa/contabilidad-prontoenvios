"""Escritorio de Windows desde el programa: cuadros para elegir una carpeta o un archivo, y carpetas en el Explorador.

Todo pasa en la pantalla del computador donde corre el programa; por eso las rutas /api/escritorio/* (web/escritorio.py)
solo atienden a la administradora y solo desde ese computador.

- elegir_carpeta(titulo, inicial=None) y elegir_archivo(titulo, tipos, inicial=None) -> ruta elegida o None si la
  persona cancela. Es el cuadro moderno de Windows (IFileOpenDialog; FOS_PICKFOLDERS para carpetas) por ctypes, sin
  instalar nada. COM se inicia como STA en el hilo de la peticion (si ese hilo ya tenia COM en otro modo, el cuadro va
  en un hilo propio). Duena: la ventana del programa (Edge en modo aplicacion, la halla app/ventana.py); el cuadro sale
  encima y la ventana queda bloqueada mientras esta abierto. Si no se halla, sale sin duena y se trae al frente.
  Un cuadro a la vez: CuadroOcupado si ya hay uno abierto.
  `tipos`: [{"nombre": "Excel", "patron": "*.xlsx;*.xls"}, ...] (validar_tipos dice que se acepta).
- carpeta(settings, conn, cual) -> Path de una carpeta del programa; `cual` en CARPETAS. La ruta la resuelve el
  servidor (datos, respaldos e importaciones de la configuracion; externa y escaneos de lo que se eligio en
  Configuracion), nunca una que mande el navegador.
- abrir_carpeta(ruta): la abre en el Explorador. mostrar_archivo(ruta): abre su carpeta con el archivo seleccionado.
  Las pruebas reemplazan estas dos funciones para no abrir ventanas.
"""
from __future__ import annotations

import logging
import os
import re
import subprocess
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Callable

from .. import db
from ..util import ErrorValidacion

log = logging.getLogger("contabilidad")

CARPETAS = ("datos", "respaldos", "externa", "escaneos", "importaciones")
TITULO_MAXIMO = 120
TIPOS_MAXIMO = 10
_PATRON = re.compile(r"\*\.(\*|[0-9A-Za-z_\-]{1,15})(;\*\.(\*|[0-9A-Za-z_\-]{1,15}))*")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class CuadroOcupado(Exception):
    """Ya hay un cuadro de Windows abierto (se abre uno a la vez)."""


# ---------------------------------------------------------------------------------------------------------------------
# Carpetas del programa
# ---------------------------------------------------------------------------------------------------------------------
_DE_LA_CONFIGURACION = {
    "externa": ("carpeta_respaldo_externo", "la carpeta de la segunda copia", "Copias de seguridad"),
    "escaneos": ("carpeta_escaneos", "la carpeta de escaneos", "Configuración"),
}


def carpeta(settings, conn: sqlite3.Connection, cual: str) -> Path:
    """Carpeta del programa que se puede abrir. ErrorValidacion (400) con la frase si no existe o no se ha elegido."""
    if cual not in CARPETAS:
        raise ErrorValidacion(f"Carpeta no válida. Use una de estas: {', '.join(CARPETAS)}.")
    if cual in _DE_LA_CONFIGURACION:
        clave, nombre, donde = _DE_LA_CONFIGURACION[cual]
        texto = (db.get_config(conn, clave, "") or "").strip()
        if not texto:
            raise ErrorValidacion(f"Todavía no ha elegido {nombre}. Elíjala en {donde}.")
        ruta = Path(texto)
        if not ruta.is_dir():
            raise ErrorValidacion(f"No se encuentra {nombre} («{texto}»). Si es una memoria USB o un disco externo, "
                                  f"conéctelo; si no, elija otra en {donde}.")
        return ruta
    ruta = {"datos": settings.data_dir, "respaldos": settings.respaldos_dir,
            "importaciones": settings.importaciones_dir}[cual]
    ruta.mkdir(parents=True, exist_ok=True)          # son del programa: si faltan, se crean
    return ruta


def abrir_carpeta(ruta: Path) -> None:
    """Abre la carpeta en el Explorador de Windows."""
    os.startfile(str(ruta))  # type: ignore[attr-defined]


def mostrar_archivo(ruta: Path) -> None:
    """Abre la carpeta del archivo en el Explorador con el archivo seleccionado (si no se puede, solo la carpeta)."""
    explorador = Path(os.environ.get("SystemRoot") or r"C:\Windows") / "explorer.exe"
    try:
        # explorer.exe exige /select,"ruta" tal cual (sin comillas alrededor de todo el argumento)
        subprocess.Popen(f'"{explorador}" /select,"{Path(ruta)}"', close_fds=True)
    except OSError as e:
        log.warning("No se pudo mostrar %s en el Explorador (%s); se abre la carpeta.", ruta, e)
        abrir_carpeta(Path(ruta).parent)


# ---------------------------------------------------------------------------------------------------------------------
# Validacion de lo que pide la pantalla
# ---------------------------------------------------------------------------------------------------------------------
def limpiar_titulo(titulo: str | None, defecto: str) -> str:
    texto = _CONTROL.sub(" ", titulo or "").strip()[:TITULO_MAXIMO]
    return texto or defecto


def validar_tipos(tipos) -> list[tuple[str, str]]:
    """[(nombre, patron)] a partir de [{nombre, patron}] (o tuplas). Patron: «*.xlsx», «*.xlsx;*.xls» o «*.*»."""
    salida = []
    for t in list(tipos or []):
        if isinstance(t, dict):
            nombre, patron = t.get("nombre"), t.get("patron")
        elif isinstance(t, (tuple, list)) and len(t) == 2:
            nombre, patron = t
        else:                                            # modelo de pydantic u objeto con esos atributos
            nombre, patron = getattr(t, "nombre", None), getattr(t, "patron", None)
        nombre = _CONTROL.sub(" ", str(nombre or "")).strip()[:80]
        patron = re.sub(r"\s+", "", str(patron or ""))
        if not nombre or not _PATRON.fullmatch(patron):
            raise ErrorValidacion(f"Tipo de archivo no válido: «{nombre or patron}». Use un patrón como *.xlsx o "
                                  "*.xlsx;*.xls.")
        salida.append((nombre, patron))
    if len(salida) > TIPOS_MAXIMO:
        raise ErrorValidacion(f"Son demasiados tipos de archivo: el máximo es {TIPOS_MAXIMO}.")
    return salida


def _inicial(texto: str | None) -> Path | None:
    """Carpeta o archivo donde empieza el cuadro: solo una ruta completa que exista (si no, la de siempre)."""
    if not texto or len(texto) > 400 or _CONTROL.search(texto):
        return None
    try:
        ruta = Path(texto)
        return ruta if ruta.is_absolute() and ruta.exists() else None
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------------------------------------------------------
# Cuadros de Windows
# ---------------------------------------------------------------------------------------------------------------------
_un_cuadro = threading.Lock()


def elegir_carpeta(titulo: str | None = None, inicial: str | None = None,
                   al_mostrar: Callable[[int], None] | None = None) -> str | None:
    """Ruta de la carpeta elegida, o None si la persona cancela."""
    return _elegir(limpiar_titulo(titulo, "Elegir una carpeta"), True, [], _inicial(inicial), al_mostrar)


def elegir_archivo(titulo: str | None = None, tipos=(), inicial: str | None = None,
                   al_mostrar: Callable[[int], None] | None = None) -> str | None:
    """Ruta del archivo elegido, o None si la persona cancela."""
    return _elegir(limpiar_titulo(titulo, "Elegir un archivo"), False, validar_tipos(tipos), _inicial(inicial),
                   al_mostrar)


def ventana_del_programa() -> int | None:
    """La ventana del programa (Edge en modo aplicacion) para que sea la duena del cuadro, o None."""
    try:
        from ..ventana import Ventana, carpeta_local, id_copia

        ventanas = Ventana(carpeta_local(), id_copia()).ventanas()
        return ventanas[0] if ventanas else None
    except Exception as e:  # sin ventana (por ejemplo, abierto con run.py en el navegador): el cuadro va sin duena
        log.info("No se halló la ventana del programa para el cuadro: %s", e)
        return None


def _elegir(titulo: str, es_carpeta: bool, tipos: list[tuple[str, str]], inicial: Path | None,
            al_mostrar: Callable[[int], None] | None) -> str | None:
    if os.name != "nt":
        raise ErrorValidacion("Esta opción solo funciona en Windows.")
    if not _un_cuadro.acquire(blocking=False):
        raise CuadroOcupado()
    try:
        pedido = _Pedido(titulo, es_carpeta, tipos, inicial, ventana_del_programa(), al_mostrar or _traer_al_frente)
        return _mostrar(pedido)
    finally:
        _un_cuadro.release()


class _Pedido:
    def __init__(self, titulo, es_carpeta, tipos, inicial, dueno, al_mostrar):
        self.titulo, self.es_carpeta, self.tipos, self.inicial = titulo, es_carpeta, tipos, inicial
        self.dueno, self.al_mostrar = dueno, al_mostrar


_W = None   # funciones de Windows (se cargan la primera vez)


def _windows():
    global _W
    if _W is None:
        import ctypes
        from ctypes import wintypes

        class W:
            pass

        w = W()
        w.ctypes, w.wintypes = ctypes, wintypes
        ole32 = ctypes.WinDLL("ole32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        def api(dll, nombre, restype, *argtypes):
            f = getattr(dll, nombre)
            f.restype, f.argtypes = restype, argtypes
            return f

        hresult = ctypes.c_long
        w.HRESULT = hresult
        w.CoInitializeEx = api(ole32, "CoInitializeEx", hresult, ctypes.c_void_p, wintypes.DWORD)
        w.CoUninitialize = api(ole32, "CoUninitialize", None)
        w.CoCreateInstance = api(ole32, "CoCreateInstance", hresult, ctypes.c_void_p, ctypes.c_void_p,
                                 wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
        w.CoTaskMemFree = api(ole32, "CoTaskMemFree", None, ctypes.c_void_p)
        w.SHCreateItemFromParsingName = api(shell32, "SHCreateItemFromParsingName", hresult, wintypes.LPCWSTR,
                                            ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
        w.WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        w.EnumThreadWindows = api(user32, "EnumThreadWindows", wintypes.BOOL, wintypes.DWORD, w.WNDENUMPROC,
                                  wintypes.LPARAM)
        w.GetClassNameW = api(user32, "GetClassNameW", ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
        w.IsWindowVisible = api(user32, "IsWindowVisible", wintypes.BOOL, wintypes.HWND)
        w.GetForegroundWindow = api(user32, "GetForegroundWindow", wintypes.HWND)
        w.GetWindowThreadProcessId = api(user32, "GetWindowThreadProcessId", wintypes.DWORD, wintypes.HWND,
                                         ctypes.c_void_p)
        w.AttachThreadInput = api(user32, "AttachThreadInput", wintypes.BOOL, wintypes.DWORD, wintypes.DWORD,
                                  wintypes.BOOL)
        w.SetWindowPos = api(user32, "SetWindowPos", wintypes.BOOL, wintypes.HWND, wintypes.HWND, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT)
        w.SetForegroundWindow = api(user32, "SetForegroundWindow", wintypes.BOOL, wintypes.HWND)
        w.BringWindowToTop = api(user32, "BringWindowToTop", wintypes.BOOL, wintypes.HWND)
        w.GetCurrentThreadId = api(kernel32, "GetCurrentThreadId", wintypes.DWORD)

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                        ("Data4", ctypes.c_ubyte * 8)]

        class FILTRO(ctypes.Structure):          # COMDLG_FILTERSPEC
            _fields_ = [("pszName", wintypes.LPCWSTR), ("pszSpec", wintypes.LPCWSTR)]

        def guid(texto):
            u = uuid.UUID(texto)
            g = GUID(u.time_low, u.time_mid, u.time_hi_version)
            ctypes.memmove(g.Data4, u.bytes[8:], 8)
            return g

        w.GUID, w.FILTRO, w.guid = GUID, FILTRO, guid
        _W = w
    return _W


CLSID_FILE_OPEN_DIALOG = "DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7"
IID_FILE_OPEN_DIALOG = "D57C7288-D4AD-4768-BE02-9D969532D960"
IID_SHELL_ITEM = "43826D1E-E718-42EE-BC55-A1E261C37BFE"
COINIT_APARTMENTTHREADED = 0x2
COINIT_DISABLE_OLE1DDE = 0x4
CLSCTX_INPROC_SERVER = 0x1
FOS_NOCHANGEDIR = 0x8
FOS_PICKFOLDERS = 0x20
FOS_FORCEFILESYSTEM = 0x40
FOS_PATHMUSTEXIST = 0x800
FOS_FILEMUSTEXIST = 0x1000
SIGDN_FILESYSPATH = 0x80058000
CANCELADO = 0x800704C7 - 2 ** 32          # HRESULT_FROM_WIN32(ERROR_CANCELLED)
OTRO_MODO = 0x80010106 - 2 ** 32          # RPC_E_CHANGED_MODE
# Indices en la tabla de IFileOpenDialog (IUnknown 0-2, IModalWindow 3, IFileDialog 4-26) y de IShellItem
_RELEASE, _SHOW, _SET_FILE_TYPES, _SET_FILE_TYPE_INDEX, _SET_OPTIONS, _GET_OPTIONS = 2, 3, 4, 5, 9, 10
_SET_FOLDER, _SET_FILE_NAME, _SET_TITLE, _GET_RESULT = 12, 15, 17, 20
_GET_DISPLAY_NAME = 5


def _llamar(objeto, indice: int, argtypes: tuple = (), *args) -> int:
    w = _windows()
    tabla = w.ctypes.cast(objeto, w.ctypes.POINTER(w.ctypes.POINTER(w.ctypes.c_void_p))).contents
    return w.ctypes.WINFUNCTYPE(w.HRESULT, w.ctypes.c_void_p, *argtypes)(tabla[indice])(objeto, *args)


def _soltar(objeto) -> None:
    if objeto is not None and objeto.value:
        _llamar(objeto, _RELEASE)


def _mostrar(pedido: _Pedido) -> str | None:
    """Inicia COM (STA) en este hilo y muestra el cuadro; si el hilo ya usa COM en otro modo, en un hilo propio."""
    w = _windows()
    hr = w.CoInitializeEx(None, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE)
    if hr == OTRO_MODO:
        return _en_hilo_propio(pedido)
    if hr < 0:
        raise OSError(f"No se pudo preparar el cuadro de Windows (código {hr & 0xFFFFFFFF:#010x}).")
    try:
        return _cuadro(pedido)
    finally:
        w.CoUninitialize()


def _en_hilo_propio(pedido: _Pedido) -> str | None:
    resultado: dict = {}

    def correr():
        try:
            resultado["ruta"] = _mostrar(pedido)
        except BaseException as e:  # se vuelve a lanzar en el hilo de la peticion
            resultado["error"] = e

    hilo = threading.Thread(target=correr, name="cuadro-de-windows", daemon=True)
    hilo.start()
    hilo.join()
    if "error" in resultado:
        raise resultado["error"]
    return resultado.get("ruta")


def _cuadro(pedido: _Pedido) -> str | None:
    w = _windows()
    ct, wt = w.ctypes, w.wintypes
    dialogo = ct.c_void_p()
    hr = w.CoCreateInstance(ct.byref(w.guid(CLSID_FILE_OPEN_DIALOG)), None, CLSCTX_INPROC_SERVER,
                            ct.byref(w.guid(IID_FILE_OPEN_DIALOG)), ct.byref(dialogo))
    if hr != 0 or not dialogo.value:
        raise OSError(f"No se pudo abrir el cuadro de Windows (código {hr & 0xFFFFFFFF:#010x}).")
    try:
        opciones = wt.DWORD()
        _llamar(dialogo, _GET_OPTIONS, (ct.POINTER(wt.DWORD),), ct.byref(opciones))
        extra = FOS_FORCEFILESYSTEM | FOS_NOCHANGEDIR | FOS_PATHMUSTEXIST
        extra |= FOS_PICKFOLDERS if pedido.es_carpeta else FOS_FILEMUSTEXIST
        _llamar(dialogo, _SET_OPTIONS, (wt.DWORD,), opciones.value | extra)
        _llamar(dialogo, _SET_TITLE, (wt.LPCWSTR,), pedido.titulo)
        if pedido.tipos and not pedido.es_carpeta:
            filtros = (w.FILTRO * len(pedido.tipos))(*[w.FILTRO(n, p) for n, p in pedido.tipos])
            _llamar(dialogo, _SET_FILE_TYPES, (wt.UINT, ct.POINTER(w.FILTRO)), len(pedido.tipos), filtros)
            _llamar(dialogo, _SET_FILE_TYPE_INDEX, (wt.UINT,), 1)
        if pedido.inicial is not None:
            carpeta_inicial = pedido.inicial if pedido.inicial.is_dir() else pedido.inicial.parent
            _poner_carpeta(dialogo, carpeta_inicial)
            if pedido.inicial.is_file() and not pedido.es_carpeta:
                _llamar(dialogo, _SET_FILE_NAME, (wt.LPCWSTR,), pedido.inicial.name)

        terminado = threading.Event()
        vigia = threading.Thread(target=_vigilar, args=(w.GetCurrentThreadId(), terminado, pedido.al_mostrar),
                                 name="cuadro-al-frente", daemon=True)
        vigia.start()
        try:
            hr = _llamar(dialogo, _SHOW, (wt.HWND,), pedido.dueno)
            if hr not in (0, CANCELADO) and pedido.dueno:      # la ventana duena ya no existe: sin duena
                log.info("El cuadro no abrió con la ventana del programa como dueña (código %#010x).",
                         hr & 0xFFFFFFFF)
                hr = _llamar(dialogo, _SHOW, (wt.HWND,), None)
        finally:
            terminado.set()
        if hr == CANCELADO:
            return None
        if hr != 0:
            raise OSError(f"El cuadro de Windows falló (código {hr & 0xFFFFFFFF:#010x}).")
        return _resultado(dialogo)
    finally:
        _soltar(dialogo)


def _poner_carpeta(dialogo, ruta: Path) -> None:
    w = _windows()
    ct = w.ctypes
    item = ct.c_void_p()
    if w.SHCreateItemFromParsingName(str(ruta), None, ct.byref(w.guid(IID_SHELL_ITEM)), ct.byref(item)) == 0:
        try:
            _llamar(dialogo, _SET_FOLDER, (ct.c_void_p,), item)
        finally:
            _soltar(item)


def _resultado(dialogo) -> str | None:
    w = _windows()
    ct, wt = w.ctypes, w.wintypes
    item = ct.c_void_p()
    if _llamar(dialogo, _GET_RESULT, (ct.POINTER(ct.c_void_p),), ct.byref(item)) != 0 or not item.value:
        return None
    try:
        texto = ct.c_void_p()
        if _llamar(item, _GET_DISPLAY_NAME, (wt.DWORD, ct.POINTER(ct.c_void_p)), SIGDN_FILESYSPATH,
                   ct.byref(texto)) != 0 or not texto.value:
            return None
        try:
            return ct.wstring_at(texto.value)
        finally:
            w.CoTaskMemFree(texto)
    finally:
        _soltar(item)


def ventana_del_cuadro(hilo: int) -> int | None:
    """La ventana visible del cuadro (clase #32770) que abrio ese hilo, o None si todavia no aparece."""
    w = _windows()
    hallada: list[int] = []

    def cada(h, _):
        clase = w.ctypes.create_unicode_buffer(16)
        w.GetClassNameW(h, clase, 16)
        if clase.value == "#32770" and w.IsWindowVisible(h):
            hallada.append(h)
            return False
        return True

    w.EnumThreadWindows(hilo, w.WNDENUMPROC(cada), 0)
    return hallada[0] if hallada else None


def _vigilar(hilo: int, terminado: threading.Event, al_mostrar: Callable[[int], None], espera: float = 15.0) -> None:
    """Espera a que aparezca el cuadro y llama `al_mostrar(hwnd)` (por defecto, traerlo al frente)."""
    fin = time.monotonic() + espera
    while not terminado.is_set() and time.monotonic() < fin:
        h = ventana_del_cuadro(hilo)
        if h:
            try:
                al_mostrar(h)
            except Exception as e:
                log.info("No se pudo traer al frente el cuadro: %s", e)
            return
        terminado.wait(0.05)


def _traer_al_frente(h: int) -> None:
    """Pone el cuadro encima y con el foco aunque el programa no sea la ventana activa: se une un momento a la entrada
    del hilo de la ventana activa (Windows solo deja activar ventanas a quien tiene el foco)."""
    w = _windows()
    activa = w.GetForegroundWindow()
    suyo = w.GetWindowThreadProcessId(activa, None) if activa else 0
    mio = w.GetCurrentThreadId()
    unido = bool(suyo and suyo != mio and w.AttachThreadInput(mio, suyo, True))
    try:
        sin_mover = 0x0002 | 0x0001 | 0x0040          # SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW
        w.SetWindowPos(h, -1, 0, 0, 0, 0, sin_mover)  # HWND_TOPMOST y de vuelta: queda arriba sin quedar fijo
        w.SetWindowPos(h, -2, 0, 0, 0, 0, sin_mover)
        w.BringWindowToTop(h)
        w.SetForegroundWindow(h)
    finally:
        if unido:
            w.AttachThreadInput(mio, suyo, False)
