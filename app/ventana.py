"""Abre Contabilidad en su propia ventana, con el servidor dentro del mismo proceso.

Es la forma normal de abrir el programa. Los accesos directos «Contabilidad» (Escritorio y menú Inicio) y
Contabilidad.exe ejecutan:
    runtime\\python\\pythonw.exe run.py --ventana
pythonw.exe está firmado digitalmente (Python Software Foundation), así que Windows 11 con «Control inteligente
de aplicaciones» lo deja abrir; un .exe propio sin una firma comprada puede quedar bloqueado.

Qué hace:
  1. Si el programa ya está abierto, trae su ventana al frente y termina.
  2. Reserva el puerto y abre la ventana de inmediato (Edge o Chrome en modo aplicación, con un perfil propio),
     antes de cargar el programa, para que se vea rápido.
  3. Carga el programa y atiende en ese puerto; la ventana se llena en cuanto está listo.
  4. Al cerrar la ventana apaga el servidor y termina.
La primera vez crea los accesos directos del Escritorio y del menú Inicio. Errores: datos/registro/programa.log.

En una caja (config.ini con [puesto], docs/INSTALADOR.md) no hay servidor propio: busca el computador principal
(app/red.py: la dirección guardada y, si no responde o ya es otro, en la red), guarda su dirección nueva si cambió y
abre la misma ventana en él. Si no lo encuentra, un cuadro de Windows con «Reintentar» y «Cancelar».

Pruebas: con CONTABILIDAD_PRUEBA=<carpeta> el Escritorio, el menú Inicio y la carpeta local de la ventana quedan
dentro de esa carpeta (nada toca el sistema de verdad; lo usa también el instalador).
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import os
import subprocess
import sys
import threading
import time
import uuid
import winreg
from ctypes import wintypes
from pathlib import Path

from . import __version__
from .config import BASE_DIR, ErrorDeConfiguracion, cargar_settings
from .servidor import abrir_socket, configurar_registro, crear_app_o_explicar, mensaje_de_arranque

log = logging.getLogger("contabilidad")

TITULO = "Contabilidad"
DESCRIPCION = "Contabilidad · EU Logística del Sur"
ID_APP = "EULogisticaDelSur.Contabilidad"
ICONO = BASE_DIR / "lanzador" / "contabilidad.ico"

# ------------------------------------------------------------------ Windows
HRESULT = ctypes.c_long
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_u32 = ctypes.WinDLL("user32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32", use_last_error=True)
_ole32 = ctypes.WinDLL("ole32", use_last_error=True)


def _api(dll, nombre: str, restype, *argtypes):
    funcion = getattr(dll, nombre)
    funcion.restype = restype
    funcion.argtypes = argtypes
    return funcion


CreateMutexW = _api(_k32, "CreateMutexW", wintypes.HANDLE, ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
OpenMutexW = _api(_k32, "OpenMutexW", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
CreateEventW = _api(_k32, "CreateEventW", wintypes.HANDLE, ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
OpenEventW = _api(_k32, "OpenEventW", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
SetEvent = _api(_k32, "SetEvent", wintypes.BOOL, wintypes.HANDLE)
WaitForSingleObject = _api(_k32, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
CloseHandle = _api(_k32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
CreateFileW = _api(_k32, "CreateFileW", wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                   ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
OpenProcess = _api(_k32, "OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
GetExitCodeProcess = _api(_k32, "GetExitCodeProcess", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
QueryFullProcessImageNameW = _api(_k32, "QueryFullProcessImageNameW", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD,
                                  wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
EnumWindows = _api(_u32, "EnumWindows", wintypes.BOOL, WNDENUMPROC, wintypes.LPARAM)
GetWindowThreadProcessId = _api(_u32, "GetWindowThreadProcessId", wintypes.DWORD, wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
IsWindowVisible = _api(_u32, "IsWindowVisible", wintypes.BOOL, wintypes.HWND)
GetWindow = _api(_u32, "GetWindow", wintypes.HWND, wintypes.HWND, wintypes.UINT)
GetClassNameW = _api(_u32, "GetClassNameW", ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
GetWindowTextLengthW = _api(_u32, "GetWindowTextLengthW", ctypes.c_int, wintypes.HWND)
IsIconic = _api(_u32, "IsIconic", wintypes.BOOL, wintypes.HWND)
ShowWindow = _api(_u32, "ShowWindow", wintypes.BOOL, wintypes.HWND, ctypes.c_int)
SetForegroundWindow = _api(_u32, "SetForegroundWindow", wintypes.BOOL, wintypes.HWND)
PostMessageW = _api(_u32, "PostMessageW", wintypes.BOOL, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
MessageBoxW = _api(_u32, "MessageBoxW", ctypes.c_int, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT)

CoInitializeEx = _api(_ole32, "CoInitializeEx", HRESULT, ctypes.c_void_p, wintypes.DWORD)
CoCreateInstance = _api(_ole32, "CoCreateInstance", HRESULT, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                        ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
CoTaskMemFree = _api(_ole32, "CoTaskMemFree", None, ctypes.c_void_p)
SHGetKnownFolderPath = _api(_shell32, "SHGetKnownFolderPath", HRESULT, ctypes.c_void_p, wintypes.DWORD,
                            wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p))
SHGetPropertyStoreForWindow = _api(_shell32, "SHGetPropertyStoreForWindow", HRESULT, wintypes.HWND, ctypes.c_void_p,
                                   ctypes.POINTER(ctypes.c_void_p))

ERROR_ALREADY_EXISTS = 183
WM_CLOSE = 0x0010
SW_RESTORE = 9
GW_OWNER = 4
MB_ICONERROR = 0x10
MB_ICONWARNING = 0x30
MB_ICONINFORMATION = 0x40
MB_SETFOREGROUND = 0x10000
MB_TOPMOST = 0x40000
MB_RETRYCANCEL = 0x5
IDRETRY = 4
SYNCHRONIZE = 0x00100000
INVALID_HANDLE = ctypes.c_void_p(-1).value
VARIABLE_PRUEBA = "CONTABILIDAD_PRUEBA"


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


def _guid(texto: str) -> GUID:
    u = uuid.UUID(texto)
    g = GUID(u.time_low, u.time_mid, u.time_hi_version)
    ctypes.memmove(g.Data4, u.bytes[8:], 8)
    return g


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]


class PROPVARIANT(ctypes.Structure):  # 24 bytes en 64 bits; solo se usa con VT_LPWSTR
    _fields_ = [("vt", wintypes.USHORT), ("r1", wintypes.USHORT), ("r2", wintypes.USHORT), ("r3", wintypes.USHORT),
                ("valor", ctypes.c_void_p), ("relleno", ctypes.c_void_p)]


CLSID_SHELL_LINK = "00021401-0000-0000-C000-000000000046"
IID_SHELL_LINK_W = "000214F9-0000-0000-C000-000000000046"
IID_PERSIST_FILE = "0000010B-0000-0000-C000-000000000046"
IID_PROPERTY_STORE = "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"
FMTID_APP_USER_MODEL = "9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"
FOLDERID_DESKTOP = "B4BFCC3A-DB2C-424C-B029-7FE99A87C641"
FOLDERID_PROGRAMS = "A77F5D77-2E2B-44C3-A6A2-ABA601054A51"
# System.AppUserModel.*: ID = 5, RelaunchCommand = 2, RelaunchIconResource = 3, RelaunchDisplayNameResource = 4


def _com(objeto: ctypes.c_void_p, indice: int, argtypes: tuple = (), *args) -> int:
    """Llama al método número `indice` de la tabla virtual de un objeto COM."""
    tabla = ctypes.cast(objeto, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    metodo = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, *argtypes)(tabla[indice])
    return metodo(objeto, *args)


def _consultar(objeto: ctypes.c_void_p, iid: str) -> ctypes.c_void_p | None:
    otro = ctypes.c_void_p()
    hr = _com(objeto, 0, (ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)), ctypes.byref(_guid(iid)), ctypes.byref(otro))
    return otro if hr == 0 and otro.value else None


def _soltar(objeto: ctypes.c_void_p | None) -> None:
    if objeto is not None and objeto.value:
        _com(objeto, 2)


def _poner_propiedades(tienda: ctypes.c_void_p, valores: dict[int, str]) -> bool:
    """Escribe propiedades System.AppUserModel.* (texto) en un IPropertyStore y las confirma."""
    ok = True
    for pid, texto in valores.items():
        clave = PROPERTYKEY(_guid(FMTID_APP_USER_MODEL), pid)
        memoria = ctypes.create_unicode_buffer(texto)
        valor = PROPVARIANT(vt=31)  # VT_LPWSTR; SetValue copia el texto
        valor.valor = ctypes.cast(memoria, ctypes.c_void_p).value
        hr = _com(tienda, 6, (ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT)), ctypes.byref(clave), ctypes.byref(valor))
        ok = ok and hr == 0
    return _com(tienda, 7) == 0 and ok


def carpeta_conocida(folder_id: str) -> Path | None:
    puntero = ctypes.c_void_p()
    if SHGetKnownFolderPath(ctypes.byref(_guid(folder_id)), 0, None, ctypes.byref(puntero)) != 0 or not puntero.value:
        return None
    try:
        return Path(ctypes.wstring_at(puntero.value))
    finally:
        CoTaskMemFree(puntero)


def carpeta_de_prueba() -> Path | None:
    """La carpeta de CONTABILIDAD_PRUEBA (pruebas de la caja y del instalador), o None en el uso normal."""
    texto = os.environ.get(VARIABLE_PRUEBA, "").strip().strip('"')
    return Path(texto) if texto else None


def carpeta_escritorio() -> Path | None:
    """El Escritorio de la persona (en las pruebas, <prueba>\\Escritorio)."""
    prueba = carpeta_de_prueba()
    return prueba / "Escritorio" if prueba else carpeta_conocida(FOLDERID_DESKTOP)


def carpeta_menu_inicio() -> Path | None:
    """La carpeta «Programas» del menú Inicio de la persona (en las pruebas, <prueba>\\Menu Inicio)."""
    prueba = carpeta_de_prueba()
    return prueba / "Menu Inicio" if prueba else carpeta_conocida(FOLDERID_PROGRAMS)


def aviso(texto: str, icono: int = MB_ICONERROR) -> None:
    MessageBoxW(None, texto, TITULO, icono | MB_SETFOREGROUND | MB_TOPMOST)


def preguntar_reintentar(texto: str) -> bool:
    """Cuadro de Windows con «Reintentar» y «Cancelar». True si la persona eligió Reintentar."""
    return MessageBoxW(None, texto, TITULO, MB_RETRYCANCEL | MB_ICONWARNING | MB_SETFOREGROUND | MB_TOPMOST) == IDRETRY


# ------------------------------------------------------------------ accesos directos
def _nuevo_enlace() -> ctypes.c_void_p | None:
    CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED; repetirlo en el mismo hilo no hace daño
    enlace = ctypes.c_void_p()
    hr = CoCreateInstance(ctypes.byref(_guid(CLSID_SHELL_LINK)), None, 1, ctypes.byref(_guid(IID_SHELL_LINK_W)),
                          ctypes.byref(enlace))
    return enlace if hr == 0 and enlace.value else None


def leer_acceso_directo(lnk: Path) -> dict | None:
    """Destino, argumentos y descripción de un acceso directo (None si no se puede leer)."""
    enlace = _nuevo_enlace()
    if enlace is None:
        return None
    archivo = None
    try:
        archivo = _consultar(enlace, IID_PERSIST_FILE)
        if archivo is None or _com(archivo, 5, (wintypes.LPCWSTR, wintypes.DWORD), str(lnk), 0) != 0:  # Load
            return None
        destino = ctypes.create_unicode_buffer(1024)
        argumentos = ctypes.create_unicode_buffer(2048)
        descripcion = ctypes.create_unicode_buffer(1024)
        _com(enlace, 3, (wintypes.LPWSTR, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD), destino, 1024, None, 4)  # GetPath (SLGP_RAWPATH)
        _com(enlace, 10, (wintypes.LPWSTR, ctypes.c_int), argumentos, 2048)  # GetArguments
        _com(enlace, 6, (wintypes.LPWSTR, ctypes.c_int), descripcion, 1024)  # GetDescription
        return {"destino": destino.value, "argumentos": argumentos.value, "descripcion": descripcion.value}
    finally:
        _soltar(archivo)
        _soltar(enlace)


def crear_acceso_directo(lnk: Path, destino: Path, argumentos: str, carpeta: Path, icono: Path, descripcion: str,
                         id_app: str) -> bool:
    enlace = _nuevo_enlace()
    if enlace is None:
        return False
    tienda = archivo = None
    try:
        texto = (wintypes.LPCWSTR,)
        _com(enlace, 20, texto, str(destino))  # SetPath
        _com(enlace, 11, texto, argumentos)  # SetArguments
        _com(enlace, 9, texto, str(carpeta))  # SetWorkingDirectory
        _com(enlace, 7, texto, descripcion)  # SetDescription
        if icono.exists():
            _com(enlace, 17, (wintypes.LPCWSTR, ctypes.c_int), str(icono), 0)  # SetIconLocation
        tienda = _consultar(enlace, IID_PROPERTY_STORE)
        if tienda is not None:  # el mismo ID que la ventana: la barra de tareas los reconoce como un solo programa
            _poner_propiedades(tienda, {5: id_app})
        archivo = _consultar(enlace, IID_PERSIST_FILE)
        if archivo is None:
            return False
        lnk.parent.mkdir(parents=True, exist_ok=True)
        return _com(archivo, 6, (wintypes.LPCWSTR, wintypes.BOOL), str(lnk), True) == 0  # Save
    finally:
        _soltar(tienda)
        _soltar(archivo)
        _soltar(enlace)


# ------------------------------------------------------------------ navegador
def buscar_navegador() -> str | None:
    """Microsoft Edge (viene con Windows) o, si no está, Google Chrome."""
    candidatos: list[str] = []
    pf86 = os.environ.get("ProgramFiles(x86)", "")
    pf = os.environ.get("ProgramFiles", "")
    local = os.environ.get("LOCALAPPDATA", "")
    for exe in ("msedge.exe", "chrome.exe"):
        for raiz in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(raiz, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as clave:
                    valor, _ = winreg.QueryValueEx(clave, "")
                    if valor:
                        candidatos.append(str(valor).strip('"'))
            except OSError:
                pass
        if exe == "msedge.exe":
            candidatos += [os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"),
                           os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe")]
        else:
            candidatos += [os.path.join(pf, r"Google\Chrome\Application\chrome.exe"),
                           os.path.join(pf86, r"Google\Chrome\Application\chrome.exe"),
                           os.path.join(local, r"Google\Chrome\Application\chrome.exe")]
    for c in candidatos:
        if c and os.path.isfile(c):
            return c
    return None


def preparar_perfil(perfil: Path) -> None:
    """Perfil propio de la ventana: sin ofrecer guardar contraseñas, sin autocompletar y sin traductor."""
    try:
        (perfil / "Default").mkdir(parents=True, exist_ok=True)
        preferencias = perfil / "Default" / "Preferences"
        if not preferencias.exists():
            preferencias.write_text(json.dumps({
                "credentials_enable_service": False, "credentials_enable_autosignin": False,
                "profile": {"password_manager_enabled": False, "name": TITULO},
                "autofill": {"enabled": False, "profile_enabled": False, "credit_card_enabled": False},
                "translate": {"enabled": False}, "translate_blocked_languages": ["es"],
                "browser": {"has_seen_welcome_page": True, "check_default_browser": False},
                "download": {"prompt_for_download": False},
            }), encoding="utf-8")
        estado = perfil / "Local State"
        if not estado.exists():
            estado.write_text(json.dumps({"background_mode": {"enabled": False}}), encoding="utf-8")
    except OSError as e:
        log.warning("No se pudo preparar el perfil de la ventana: %s", e)


def proceso_vivo(pid: int, nombre_exe: str) -> bool:
    h = OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        codigo = wintypes.DWORD()
        if not GetExitCodeProcess(h, ctypes.byref(codigo)) or codigo.value != 259:  # STILL_ACTIVE
            return False
        ruta = ctypes.create_unicode_buffer(1024)
        largo = wintypes.DWORD(1024)
        return bool(QueryFullProcessImageNameW(h, 0, ruta, ctypes.byref(largo))) and \
            os.path.basename(ruta.value).lower() == nombre_exe.lower()
    finally:
        CloseHandle(h)


def ventanas_de(pid: int) -> list[int]:
    """Ventanas principales visibles (con título) de un proceso de Edge/Chrome."""
    encontradas: list[int] = []

    def cada(h, _):
        if not IsWindowVisible(h) or GetWindow(h, GW_OWNER):
            return True
        dueno = wintypes.DWORD()
        GetWindowThreadProcessId(h, ctypes.byref(dueno))
        if dueno.value != pid:
            return True
        clase = ctypes.create_unicode_buffer(80)
        GetClassNameW(h, clase, 80)
        if clase.value.startswith("Chrome_WidgetWin") and GetWindowTextLengthW(h) > 0:
            encontradas.append(h)
        return True

    EnumWindows(WNDENUMPROC(cada), 0)
    return encontradas


def traer_al_frente(h: int) -> bool:
    if IsIconic(h):
        ShowWindow(h, SW_RESTORE)
    return bool(SetForegroundWindow(h))


class Ventana:
    """La ventana del programa: el navegador en modo aplicación con un perfil propio de esta copia del programa."""

    def __init__(self, local: Path, ident: str):
        self.perfil = local / f"ventana-{ident}"
        self.archivo_pid = local / f"ventana-{ident}.pid"
        self.navegador = buscar_navegador()
        self.proceso: subprocess.Popen | None = None
        try:  # navegador que quedó abierto de una sesión anterior con este mismo perfil (caso raro)
            self.pid_anterior = int(self.archivo_pid.read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            self.pid_anterior = 0

    def abrir(self, url: str) -> bool:
        if not self.navegador:
            return False
        preparar_perfil(self.perfil)
        argumentos = [
            self.navegador, f"--app={url}", f"--user-data-dir={self.perfil}", "--no-first-run",
            "--no-default-browser-check", "--disable-background-mode", "--disable-component-update", "--disable-sync",
            "--hide-crash-restore-bubble", "--disk-cache-size=20971520", "--lang=es",
            "--disable-features=Translate,msEdgeTranslate,msHubApps,AutofillServerCommunication",
            "--start-maximized",  # programa de oficina: siempre a pantalla completa
        ]
        self.proceso = subprocess.Popen(argumentos, close_fds=True)
        log.info("Ventana abierta con %s (pid %s)", os.path.basename(self.navegador), self.proceso.pid)
        return True

    def pid(self) -> int:
        if self.proceso is not None and self.proceso.poll() is None:
            return self.proceso.pid
        if self.pid_anterior and self.navegador and proceso_vivo(self.pid_anterior, os.path.basename(self.navegador)):
            return self.pid_anterior
        return 0

    def ventanas(self) -> list[int]:
        pid = self.pid()
        return ventanas_de(pid) if pid else []

    def perfil_en_uso(self) -> bool:
        """El navegador tiene abierto «lockfile» en el perfil, sin compartir, mientras tenga alguna ventana."""
        candado = self.perfil / "lockfile"
        if not candado.exists():
            return False
        h = CreateFileW(str(candado), 0xC0000000, 0, None, 3, 0, None)  # lectura+escritura, sin compartir, OPEN_EXISTING
        if h is None or h == INVALID_HANDLE:
            return ctypes.get_last_error() in (5, 32)  # acceso denegado / en uso
        CloseHandle(h)
        return False

    def abierta(self) -> bool:
        return (self.proceso is not None and self.proceso.poll() is None) or self.perfil_en_uso()

    def esperar(self, segundos: float) -> list[int]:
        inicio = time.monotonic()
        while time.monotonic() - inicio < segundos:
            vs = self.ventanas()
            if vs:
                return vs
            if time.monotonic() - inicio > 3 and not self.abierta():
                return []
            time.sleep(0.12)
        return []

    def guardar_pid(self, h: int) -> None:
        dueno = wintypes.DWORD()
        GetWindowThreadProcessId(h, ctypes.byref(dueno))
        try:
            self.archivo_pid.write_text(str(dueno.value), encoding="ascii")
        except OSError:
            pass

    def borrar_pid(self) -> None:
        try:
            self.archivo_pid.unlink()
        except OSError:
            pass

    def cerrar(self) -> None:
        for h in self.ventanas():
            PostMessageW(h, WM_CLOSE, 0, 0)


# ------------------------------------------------------------------ flujo principal
def id_copia(base: Path = BASE_DIR) -> str:
    """Identifica una copia del programa por su carpeta (permite tener dos copias sin que se mezclen). El instalador
    la calcula para la carpeta instalada: la misma huella que esa copia calcula de sí misma."""
    return hashlib.sha1(str(base).lower().encode("utf-8")).hexdigest()[:10]


def carpeta_local() -> Path:
    """%LOCALAPPDATA%\\ContabilidadEU: el perfil de la ventana y sus archivos de control (no son datos del negocio).
    En las pruebas (CONTABILIDAD_PRUEBA), <prueba>\\Local\\ContabilidadEU."""
    prueba = carpeta_de_prueba()
    raiz = prueba / "Local" if prueba else Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    carpeta = raiz / "ContabilidadEU"
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta


def icono_de(base: Path = BASE_DIR) -> Path:
    return base / "lanzador" / "contabilidad.ico"


def comando_para_abrir(base: Path | None = None) -> tuple[Path, str]:
    """El ejecutable firmado (pythonw.exe) y los argumentos con los que se abre una copia del programa (por defecto,
    esta; el instalador la pide para la carpeta instalada, con su propio runtime)."""
    if base is None or Path(base) == BASE_DIR:
        base = BASE_DIR
        ejecutable = Path(sys.executable)
        pythonw = ejecutable.with_name("pythonw.exe")
        ejecutable = pythonw if pythonw.exists() else ejecutable
    else:
        ejecutable = Path(base) / "runtime" / "python" / "pythonw.exe"
    return ejecutable, f'"{Path(base) / "run.py"}" --ventana'


def es_de_este_programa(acceso: dict | None) -> bool:
    """True si un acceso directo leído con leer_acceso_directo es de Contabilidad (de esta copia o de otra)."""
    return bool(acceso) and ("--ventana" in acceso["argumentos"] or acceso["descripcion"] == DESCRIPCION)


def copia_que_abre(acceso: dict) -> Path | None:
    """La carpeta de la copia del programa que abre un acceso directo de Contabilidad («"...\\run.py" --ventana»)."""
    partes = acceso["argumentos"].split('"')
    script = partes[1] if len(partes) > 2 else ""
    return Path(script).parent if script.lower().endswith("run.py") else None


def programa_abierto(ident: str) -> bool:
    """True si esa copia del programa está abierta en este computador (su candado Local\\ContabilidadEU-<id>)."""
    h = OpenMutexW(SYNCHRONIZE, False, f"Local\\ContabilidadEU-{ident}")
    if h:
        CloseHandle(h)
        return True
    return ctypes.get_last_error() == 5      # existe, pero sin permiso para abrirlo


def cerrar_programa(ident: str, local: Path | None = None) -> bool:
    """Cierra la ventana de esa copia del programa, como si la persona la cerrara (el programa se apaga solo).
    False si no se encontró su ventana."""
    if not programa_abierto(ident):
        return False
    try:
        pid = int(((local or carpeta_local()) / f"ventana-{ident}.pid").read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return False
    ventanas = ventanas_de(pid)
    for h in ventanas:
        PostMessageW(h, WM_CLOSE, 0, 0)
    return bool(ventanas)


def marcar_barra_de_tareas(h: int, ident: str) -> bool:
    """Identidad de la ventana en la barra de tareas: icono y nombre propios; anclarla vuelve a abrir el programa."""
    tienda = ctypes.c_void_p()
    if SHGetPropertyStoreForWindow(h, ctypes.byref(_guid(IID_PROPERTY_STORE)), ctypes.byref(tienda)) != 0 or not tienda.value:
        return False
    try:
        ejecutable, argumentos = comando_para_abrir()
        return _poner_propiedades(tienda, {
            5: f"{ID_APP}.{ident}",
            3: f"{ICONO},0",
            2: f'"{ejecutable}" {argumentos}',
            4: TITULO,
        })
    finally:
        _soltar(tienda)


def asegurar_accesos_directos(ident: str, local: Path) -> None:
    """La primera vez crea «Contabilidad» en el Escritorio y en el menú Inicio. Después solo arregla los que
    apunten a una carpeta que ya no existe (la persona movió el programa); nunca vuelve a crear uno que borraron."""
    if "--sin-accesos" in sys.argv or (os.environ.get("CONTABILIDAD_DATOS") and carpeta_de_prueba() is None):
        return  # pruebas: no tocar el Escritorio (con CONTABILIDAD_PRUEBA van a las carpetas de prueba)
    ejecutable, argumentos = comando_para_abrir()
    marca = local / f"accesos-{ident}.txt"
    primera_vez = not marca.exists()
    for carpeta in (carpeta_escritorio(), carpeta_menu_inicio()):
        if carpeta is None:
            continue
        lnk = carpeta / f"{TITULO}.lnk"
        try:
            if lnk.exists():
                actual = leer_acceso_directo(lnk)
                if not es_de_este_programa(actual):
                    continue  # no es de este programa: no se toca
                partes = actual["argumentos"].split('"')
                script = partes[1] if len(partes) > 2 else ""
                if actual["destino"] and Path(actual["destino"]).exists() and script and Path(script).exists():
                    continue  # funciona (abre esta copia u otra que sigue existiendo): no se toca
            elif not primera_vez:
                continue  # la persona lo borró: no se vuelve a crear
            ok = crear_acceso_directo(lnk, ejecutable, argumentos, BASE_DIR, ICONO, DESCRIPCION, f"{ID_APP}.{ident}")
            log.info("Acceso directo %s: %s", lnk, "listo" if ok else "no se pudo crear")
        except OSError as e:
            log.warning("Acceso directo %s: %s", lnk, e)
    if primera_vez:
        try:
            marca.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
        except OSError:
            pass


class Estado:
    """Lo que comparten el hilo principal (servidor) y el vigilante (ventana)."""

    def __init__(self):
        self.cerrar = threading.Event()
        self.servidor = None

    def pedir_cierre(self) -> None:
        self.cerrar.set()
        if self.servidor is not None:
            self.servidor.should_exit = True


def _vigilar(ventana: Ventana, abierta: bool, url: str, activar: int, estado: Estado, ident: str, local: Path,
             puesto: bool = False) -> None:
    try:
        if not abierta:
            # Sin Edge ni Chrome: el navegador predeterminado, y este aviso sirve de botón para cerrar el programa.
            os.startfile(url)
            if puesto:   # la caja no tiene nada que cerrar: el programa sigue en el computador principal
                aviso("Contabilidad está abierta en su navegador.", MB_ICONINFORMATION)
                return
            aviso("Contabilidad está abierta en su navegador.\n\nCuando termine de trabajar, haga clic en Aceptar para cerrar el programa.",
                  MB_ICONINFORMATION)
            return
        hs = ventana.esperar(25)
        if hs:
            ventana.guardar_pid(hs[0])
            CoInitializeEx(None, 2)
            for h in hs:
                log.info("Barra de tareas: %s", "lista" if marcar_barra_de_tareas(h, ident) else "sin cambios")
        else:
            log.warning("No se detectó la ventana del programa.")
        try:
            asegurar_accesos_directos(ident, local)
        except Exception:  # un acceso directo nunca debe impedir trabajar
            log.exception("No se pudieron revisar los accesos directos")
        cerradas = 0
        while not estado.cerrar.is_set():
            if WaitForSingleObject(activar, 300) == 0:  # alguien abrió el programa otra vez: traer la ventana
                vs = ventana.ventanas()
                if vs:
                    traer_al_frente(vs[0])
            if ventana.abierta():
                cerradas = 0
            else:
                cerradas += 1
                if cerradas >= 3:  # ~1 s sin ventana: la persona cerró el programa
                    log.info("Se cerró la ventana.")
                    return
    except Exception:
        log.exception("Falló la vigilancia de la ventana")
    finally:
        estado.pedir_cierre()


def _activar_la_abierta(ident: str, local: Path) -> None:
    """Ya hay una copia abierta: se trae su ventana al frente (este proceso acaba de recibir el clic, así que puede)."""
    try:
        pid = int((local / f"ventana-{ident}.pid").read_text(encoding="ascii").strip())
        vs = ventanas_de(pid)
        if vs and traer_al_frente(vs[0]):
            return
    except (OSError, ValueError):
        pass
    h = OpenEventW(0x0002, False, f"Local\\ContabilidadEU-activar-{ident}")  # EVENT_MODIFY_STATE
    if h:
        SetEvent(h)
        CloseHandle(h)


def _ejecutar_puesto(settings, ident: str, local: Path, activar: int) -> int:
    """Caja: sin servidor propio. Busca el computador principal, guarda su dirección si cambió y abre la ventana de
    siempre en él; termina cuando se cierra la ventana. Si no lo encuentra: «Reintentar» o «Cancelar»."""
    from . import red

    try:  # el registro de la caja (no hay datos del negocio en ella)
        configurar_registro(settings)
    except OSError:
        pass
    threading.excepthook = lambda a: log.error("Error en el hilo %s", a.thread.name if a.thread else "?",
                                               exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    log.info("Abriendo Contabilidad %s como caja de %s", __version__, settings.principal)
    while True:
        hallado = red.localizar(settings.principal, settings.instancia_principal, settings.equipo_principal)
        if hallado is not None:
            break
        log.warning("No se encontró el computador principal (%s).", settings.principal)
        if not preguntar_reintentar(f"{red.SIN_PRINCIPAL}\n\nHaga clic en Reintentar para buscarlo otra vez."):
            return 1
    red.recordar(settings, hallado)
    url = hallado["url"]
    log.info("Computador principal: %s (%s)", hallado["equipo"] or "?", url)
    ventana = Ventana(local, ident)
    estado = Estado()
    try:
        abierta = ventana.abrir(url)
    except OSError:
        log.exception("No se pudo abrir la ventana")
        abierta = False
    _vigilar(ventana, abierta, url, activar, estado, ident, local, puesto=True)   # vuelve al cerrar la ventana
    ventana.borrar_pid()
    log.info("Caja cerrada.")
    return 0


def ejecutar(argv: list[str]) -> int:
    """Punto de entrada de `pythonw.exe run.py --ventana`."""
    ident = id_copia()
    local = carpeta_local()
    unica = CreateMutexW(None, False, f"Local\\ContabilidadEU-{ident}")
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        _activar_la_abierta(ident, local)
        return 0
    activar = CreateEventW(None, False, False, f"Local\\ContabilidadEU-activar-{ident}")
    try:
        settings = cargar_settings()
    except ErrorDeConfiguracion as e:  # sin consola: si no se avisa aquí, el programa no abriría y no diría por qué
        aviso(f"No se pudo iniciar Contabilidad.\n\n{e}")
        return 1
    if settings.es_puesto:
        try:
            return _ejecutar_puesto(settings, ident, local, activar)
        finally:
            CloseHandle(activar)
            CloseHandle(unica)
    try:
        settings.ensure_dirs()
        configurar_registro(settings)
    except OSError:
        aviso(f"No se puede usar la carpeta de datos «{settings.data_dir}»: no existe o no se puede escribir en ella.\n\n"
              "Revise que la carpeta del programa esté en un lugar donde usted pueda guardar archivos.")
        return 1
    threading.excepthook = lambda a: log.error("Error en el hilo %s", a.thread.name if a.thread else "?",
                                               exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    log.info("Abriendo Contabilidad %s (datos en %s)", __version__, settings.data_dir)
    registro = settings.data_dir / "registro" / "programa.log"
    try:
        sock = abrir_socket(settings.host, settings.puerto)
    except OSError as e:
        log.exception("Sin puerto")
        aviso(f"No se pudo iniciar Contabilidad.\n\n{mensaje_de_arranque(e, registro)}")
        return 1
    puerto = sock.getsockname()[1]
    if puerto != settings.puerto:
        log.warning("El puerto %s estaba ocupado; se usa el %s.", settings.puerto, puerto)
    url = f"http://127.0.0.1:{puerto}/"
    ventana = Ventana(local, ident)
    estado = Estado()
    try:
        abierta = ventana.abrir(url)
    except OSError:
        log.exception("No se pudo abrir la ventana")
        abierta = False
    threading.Thread(target=_vigilar, args=(ventana, abierta, url, activar, estado, ident, local),
                     name="vigilar-ventana", daemon=True).start()
    try:
        import uvicorn

        app = crear_app_o_explicar(settings)  # los errores de la base llegan ya redactados para la persona
        servidor = uvicorn.Server(uvicorn.Config(app, log_config=None, log_level="info", access_log=False,
                                                 timeout_graceful_shutdown=3))
    except Exception as e:
        log.exception("No se pudo iniciar el programa")
        estado.cerrar.set()
        ventana.cerrar()
        # sin consola: nunca «TipoDeError: detalle» ni textos de SQLite en inglés (SR-1)
        aviso(f"No se pudo iniciar Contabilidad.\n\n{mensaje_de_arranque(e, registro)}")
        return 1
    estado.servidor = servidor
    if estado.cerrar.is_set():  # cerraron la ventana mientras cargaba
        return 0
    servidor.run(sockets=[sock])
    if not estado.cerrar.is_set():  # el servidor se detuvo sin que nadie cerrara la ventana
        log.error("El servidor se detuvo de forma inesperada.")
        ventana.cerrar()
        aviso("Contabilidad se detuvo de forma inesperada.\n\nVuelva a abrir el programa. Sus datos están guardados.",
              MB_ICONWARNING)
    ventana.borrar_pid()
    log.info("Programa cerrado.")
    CloseHandle(activar)
    CloseHandle(unica)
    return 0
