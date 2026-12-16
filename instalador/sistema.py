"""Lo que el instalador hace en Windows (docs/INSTALADOR.md).

- Dónde se instala: %LOCALAPPDATA%\\Programs\\Contabilidad (por usuario, sin permisos de administrador).
- Accesos directos «Contabilidad» en el Escritorio y en el menú Inicio (con app/ventana.py: el mismo ícono y el mismo
  AppUserModelID que la ventana del programa instalado).
- La entrada de «Aplicaciones instaladas»: HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\
  EULogisticaDelSur.Contabilidad.
- El permiso para las cajas: una regla de entrada del Firewall de Windows solo para el pythonw.exe instalado (TCP
  8765-8794, perfiles Privado y Dominio) y, si la red de la oficina está como Pública, pasarla a Privada. Necesita un
  permiso de Windows (UAC): se pide una sola vez, con PowerShell elevado y esperando la respuesta. El estado se
  consulta sin permisos (Get-NetFirewallRule y Get-NetConnectionProfile).
- Lo que no se puede borrar mientras el instalador corre (su propio runtime, al desinstalar desde la carpeta
  instalada): un PowerShell oculto espera a que el instalador termine y lo borra.

Pruebas: con CONTABILIDAD_PRUEBA=<carpeta> nada toca el sistema de verdad. La instalación va a <carpeta>\\Programs,
los accesos directos a <carpeta>\\Escritorio y <carpeta>\\Menu Inicio (app/ventana.py), la entrada de Windows a
HKCU\\Software\\ContabilidadEU-pruebas\\<huella de la carpeta>\\EULogisticaDelSur.Contabilidad, y el permiso de Windows
se simula: CONTABILIDAD_PRUEBA_PERMISO=si (lo da, por defecto) o no (lo niega); su estado queda en
<carpeta>\\permiso.json. «Abrir Contabilidad» tampoco abre el programa: deja constancia en <carpeta>\\abierto.json.
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import logging
import os
import re
import subprocess
import time
import winreg
from ctypes import wintypes
from pathlib import Path

from app import ventana
from app.config import ErrorDeConfiguracion, cargar_settings

log = logging.getLogger("contabilidad.instalador")

CLAVE_APP = "EULogisticaDelSur.Contabilidad"
RAIZ_DESINSTALAR = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
RAIZ_PRUEBAS = r"Software\ContabilidadEU-pruebas"
NOMBRE = "Contabilidad"
PUBLICADOR = "EU Logística del Sur"
NOMBRE_REGLA = "ContabilidadEU-cajas"
PUERTOS_REGLA = "8765-8794"
VARIABLE_PERMISO = "CONTABILIDAD_PRUEBA_PERMISO"
ACCESO_ALTERNO = "Contabilidad (EU Logística del Sur).lnk"   # si ya hay un «Contabilidad.lnk» de otro programa

CREATE_NO_WINDOW = 0x08000000


# ---------------------------------------------------------------------------------------------------------------------
# Carpetas y huellas
# ---------------------------------------------------------------------------------------------------------------------
def prueba() -> Path | None:
    return ventana.carpeta_de_prueba()


def _huella(texto: str) -> str:
    return hashlib.sha1(texto.lower().encode("utf-8")).hexdigest()[:10]


def carpeta_programas() -> Path:
    """%LOCALAPPDATA%\\Programs (en las pruebas, <prueba>\\Programs)."""
    p = prueba()
    if p:
        return p / "Programs"
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Programs"


def carpeta_destino() -> Path:
    return carpeta_programas() / NOMBRE


PREFIJO = "\\\\?\\"


def largo(ruta) -> str:
    """La ruta completa con el prefijo \\\\?\\ de Windows: así se leen y se escriben archivos de más de 260
    caracteres aunque Windows no tenga activadas las rutas largas (el paquete puede estar en una carpeta muy
    adentro)."""
    texto = str(ruta)
    if texto.startswith(PREFIJO):
        return texto
    texto = os.path.abspath(texto)
    if texto.startswith("\\\\"):                       # carpeta compartida: \\equipo\carpeta
        return PREFIJO + "UNC\\" + texto[2:]
    return PREFIJO + texto


def sin_prefijo(texto) -> str:
    """La ruta como la ve la persona (sin \\\\?\\)."""
    texto = str(texto or "")
    if texto.startswith(PREFIJO + "UNC\\"):
        return "\\\\" + texto[len(PREFIJO) + 4:]
    return texto[len(PREFIJO):] if texto.startswith(PREFIJO) else texto


def real(ruta: Path) -> Path:
    """La ruta como la ve la copia instalada (Path.resolve): de ella sale su huella (app/ventana.py: id_copia)."""
    try:
        return Path(ruta).resolve()
    except OSError:
        return Path(os.path.abspath(ruta))


def ident(destino: Path) -> str:
    """La huella de la copia instalada en `destino`: su candado, su perfil de ventana y su AppUserModelID."""
    return ventana.id_copia(real(destino))


def pythonw(destino: Path) -> Path:
    return Path(destino) / "runtime" / "python" / "pythonw.exe"


def programa_abierto(destino: Path) -> bool:
    return ventana.programa_abierto(ident(destino))


def cerrar_programa(destino: Path) -> bool:
    """Cierra esa copia del programa como si la persona cerrara su ventana. Si no tiene ventana porque espera en un
    cuadro de Windows (una caja que no encuentra el computador principal: «Reintentar / Cancelar»), lo cancela.
    False si no encontró nada que cerrar."""
    if ventana.cerrar_programa(ident(destino)):
        return True
    return cancelar_cuadros(destino) > 0


WM_COMMAND = 0x0111
IDCANCEL = 2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def imagen_de(pid: int) -> str:
    """El ejecutable de un proceso (ruta completa), o "" si no se puede saber."""
    h = ventana.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        ruta = ctypes.create_unicode_buffer(32768)
        tam = wintypes.DWORD(len(ruta))
        return ruta.value if ventana.QueryFullProcessImageNameW(h, 0, ruta, ctypes.byref(tam)) else ""
    finally:
        ventana.CloseHandle(h)


def cuadros_de(es_del_programa) -> list[int]:
    """Los cuadros de Windows (clase #32770) visibles de los procesos para los que `es_del_programa(pid)` es True
    (nunca los de este mismo proceso)."""
    hallados: list[int] = []
    propio = os.getpid()

    def cada(h, _):
        if not ventana.IsWindowVisible(h):
            return True
        clase = ctypes.create_unicode_buffer(16)
        ventana.GetClassNameW(h, clase, 16)
        if clase.value != "#32770":
            return True
        dueno = wintypes.DWORD()
        ventana.GetWindowThreadProcessId(h, ctypes.byref(dueno))
        if dueno.value != propio and es_del_programa(dueno.value):
            hallados.append(h)
        return True

    ventana.EnumWindows(ventana.WNDENUMPROC(cada), 0)
    return hallados


def cancelar_cuadros(destino: Path) -> int:
    """Pulsa «Cancelar» en los cuadros de Windows que tiene abiertos esa copia del programa (su pythonw.exe). Cuántos."""
    exe = str(pythonw(real(destino))).lower()
    hs = cuadros_de(lambda pid: imagen_de(pid).lower() == exe)
    for h in hs:
        ventana.PostMessageW(h, WM_COMMAND, IDCANCEL, 0)
    return len(hs)


def abrir_programa(destino: Path) -> bool:
    """Abre la copia instalada como lo hace su acceso directo (pythonw.exe run.py --ventana). En las pruebas
    (CONTABILIDAD_PRUEBA) no se abre nada: el programa atendería en los puertos de verdad y abriría su ventana. Queda
    constancia en <prueba>\\abierto.json, como el permiso simulado."""
    ejecutable, argumentos = ventana.comando_para_abrir(real(destino))
    comando = [str(ejecutable), str(real(destino) / "run.py"), "--ventana"]
    p = prueba()
    if p is not None:
        try:
            p.mkdir(parents=True, exist_ok=True)
            (p / "abierto.json").write_text(json.dumps({"carpeta": str(real(destino)), "comando": comando,
                                                        "hora": time.strftime("%Y-%m-%d %H:%M:%S")},
                                                       ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError as e:
            log.warning("No se pudo dejar la constancia de abrir: %s", e)
        log.info("Prueba: no se abre Contabilidad (%s)", real(destino))
        return True
    if not ejecutable.exists():
        return False
    try:
        subprocess.Popen(comando, cwd=str(real(destino)),
                         close_fds=True, creationflags=0x00000008 | 0x00000200)  # DETACHED_PROCESS, NEW_PROCESS_GROUP
        return True
    except OSError as e:
        log.warning("No se pudo abrir Contabilidad: %s", e)
        return False


# ---------------------------------------------------------------------------------------------------------------------
# Entrada de «Aplicaciones instaladas»
# ---------------------------------------------------------------------------------------------------------------------
def clave_registro() -> str:
    p = prueba()
    if p:
        return rf"{RAIZ_PRUEBAS}\{_huella(str(p))}\{CLAVE_APP}"
    return rf"{RAIZ_DESINSTALAR}\{CLAVE_APP}"


def leer_registro() -> dict | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave_registro()) as clave:
            valores = {}
            i = 0
            while True:
                try:
                    nombre, valor, _ = winreg.EnumValue(clave, i)
                except OSError:
                    break
                valores[nombre] = valor
                i += 1
            return valores
    except OSError:
        return None


def escribir_registro(valores: dict) -> None:
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, clave_registro(), 0, winreg.KEY_WRITE) as clave:
        for nombre, valor in valores.items():
            if isinstance(valor, bool) or isinstance(valor, int):
                winreg.SetValueEx(clave, nombre, 0, winreg.REG_DWORD, int(valor))
            else:
                winreg.SetValueEx(clave, nombre, 0, winreg.REG_SZ, str(valor))


def _borrar_arbol(raiz, ruta: str) -> None:
    try:
        with winreg.OpenKey(raiz, ruta, 0, winreg.KEY_READ) as clave:
            hijas = []
            i = 0
            while True:
                try:
                    hijas.append(winreg.EnumKey(clave, i))
                except OSError:
                    break
                i += 1
        for hija in hijas:
            _borrar_arbol(raiz, rf"{ruta}\{hija}")
        winreg.DeleteKey(raiz, ruta)
    except FileNotFoundError:
        pass


def borrar_registro() -> None:
    """Quita la entrada de Windows (en las pruebas, también las claves de prueba que queden vacías)."""
    _borrar_arbol(winreg.HKEY_CURRENT_USER, clave_registro())
    p = prueba()
    if p:
        for ruta in (rf"{RAIZ_PRUEBAS}\{_huella(str(p))}", RAIZ_PRUEBAS):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, ruta)     # solo si quedó vacía
            except OSError:
                pass


def tamano_kb(carpeta: Path, sin: tuple[str, ...] = ("datos",)) -> int:
    total = 0
    inicio = largo(carpeta)                                 # también los archivos de más de 260 caracteres
    for raiz, carpetas, archivos in os.walk(inicio):
        if raiz == inicio:
            carpetas[:] = [c for c in carpetas if c.lower() not in sin]
        for a in archivos:
            try:
                total += os.path.getsize(os.path.join(raiz, a))
            except OSError:
                pass
    return max(1, total // 1024)


def registrar(destino: Path, version: str) -> None:
    destino = real(destino)
    exe = pythonw(destino)
    escribir_registro({
        "DisplayName": NOMBRE,
        "DisplayVersion": version,
        "Publisher": PUBLICADOR,
        "DisplayIcon": str(ventana.icono_de(destino)),
        "InstallLocation": str(destino),
        "InstallDate": time.strftime("%Y%m%d"),
        "EstimatedSize": tamano_kb(destino),
        "NoModify": 1,
        "NoRepair": 1,
        "UninstallString": f'"{exe}" -I "{destino / "instalador" / "instalar.py"}" --desinstalar',
    })


# ---------------------------------------------------------------------------------------------------------------------
# Accesos directos
# ---------------------------------------------------------------------------------------------------------------------
def carpetas_de_accesos() -> list[Path]:
    return [c for c in (ventana.carpeta_escritorio(), ventana.carpeta_menu_inicio()) if c is not None]


def crear_accesos(destino: Path) -> list[Path]:
    """«Contabilidad» en el Escritorio y en el menú Inicio, que abre la copia instalada. Uno de este programa que abre
    otra copia se reemplaza; uno ajeno con el mismo nombre no se toca (el nuestro va con otro nombre)."""
    destino = real(destino)
    ejecutable, argumentos = ventana.comando_para_abrir(destino)
    id_app = f"{ventana.ID_APP}.{ident(destino)}"
    hechos: list[Path] = []
    for carpeta in carpetas_de_accesos():
        lnk = carpeta / f"{ventana.TITULO}.lnk"
        if lnk.exists() and not ventana.es_de_este_programa(ventana.leer_acceso_directo(lnk)):
            lnk = carpeta / ACCESO_ALTERNO
        if ventana.crear_acceso_directo(lnk, ejecutable, argumentos, destino, ventana.icono_de(destino),
                                        ventana.DESCRIPCION, id_app):
            hechos.append(lnk)
        else:
            log.warning("No se pudo crear el acceso directo %s", lnk)
    try:   # el programa no vuelve a crear uno que la persona borre (app/ventana.py: asegurar_accesos_directos)
        marca = ventana.carpeta_local() / f"accesos-{ident(destino)}.txt"
        marca.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
    except OSError:
        pass
    return hechos


def lugares_de(accesos: list[Path]) -> list[dict]:
    """[{lugar: «escritorio» o «inicio», nombre}] de unos accesos directos (para decir con qué nombre quedaron)."""
    lugares = {"escritorio": ventana.carpeta_escritorio(), "inicio": ventana.carpeta_menu_inicio()}
    salida = []
    for lnk in accesos:
        lnk = Path(lnk)
        for lugar, carpeta in lugares.items():
            if carpeta is not None and str(lnk.parent).lower() == str(carpeta).lower():
                salida.append({"lugar": lugar, "nombre": lnk.stem})
    return salida


def datos_de_copia(copia: Path) -> Path | None:
    """La carpeta de datos de otra copia del programa según su config.ini (sin cambiarlo), o None si es una caja."""
    archivo = Path(copia) / "config.ini"
    if archivo.is_file():
        try:
            s = cargar_settings(archivo, base_dir=Path(copia))
        except ErrorDeConfiguracion:
            return Path(copia) / "datos"
        return None if s.es_puesto else s.data_dir
    return Path(copia) / "datos"


def otras_copias(destino: Path) -> list[dict]:
    """Las otras copias del programa, con datos, que abren hoy los accesos directos «Contabilidad» del Escritorio o
    del menú Inicio: crear_accesos los hará abrir la copia de `destino`. [{carpeta, datos}], sin repetir."""
    destino = real(destino)
    vistas: set[str] = set()
    salida: list[dict] = []
    for carpeta in carpetas_de_accesos():
        lnk = carpeta / f"{ventana.TITULO}.lnk"
        try:
            if not lnk.exists():
                continue
            info = ventana.leer_acceso_directo(lnk)
            if not ventana.es_de_este_programa(info):
                continue
            copia = ventana.copia_que_abre(info)
            if copia is None or str(real(copia)).lower() == str(destino).lower() or str(copia).lower() in vistas:
                continue
            vistas.add(str(copia).lower())
            datos = datos_de_copia(copia)
            if datos is not None and (datos / "contabilidad.db").is_file():
                salida.append({"carpeta": str(copia), "datos": str(datos)})
        except OSError as e:
            log.warning("No se pudo revisar el acceso directo %s: %s", lnk, e)
    return salida


def accesos_de(destino: Path) -> list[Path]:
    """Los accesos directos del Escritorio y del menú Inicio que abren la copia instalada en `destino`."""
    destino = real(destino)
    salida: list[Path] = []
    for carpeta in carpetas_de_accesos():
        try:
            candidatos = list(carpeta.glob("*.lnk"))
        except OSError:
            continue
        for lnk in candidatos:
            info = ventana.leer_acceso_directo(lnk)
            if not ventana.es_de_este_programa(info):
                continue
            copia = ventana.copia_que_abre(info)
            if copia is not None and str(copia).lower() == str(destino).lower():
                salida.append(lnk)
    return salida


def quitar_accesos(destino: Path) -> list[Path]:
    quitados = []
    for lnk in accesos_de(destino):
        try:
            lnk.unlink()
            quitados.append(lnk)
        except OSError as e:
            log.warning("No se pudo quitar el acceso directo %s: %s", lnk, e)
    return quitados


# ---------------------------------------------------------------------------------------------------------------------
# PowerShell
# ---------------------------------------------------------------------------------------------------------------------
def powershell() -> str:
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0",
                        "powershell.exe")


def _codificar(script: str) -> str:
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


# PowerShell también cierra las comillas simples con las tipográficas (‘ ’ ‚ ‛): dentro de '...' todas se doblan.
_COMILLAS_PS = "'‘’‚‛"


def _texto_ps(valor) -> str:
    """Un texto (una ruta) entre comillas simples de PowerShell, tal cual."""
    return "'" + "".join(c * 2 if c in _COMILLAS_PS else c for c in str(valor)) + "'"


def _pagina_oem() -> str:
    try:
        return f"cp{ctypes.windll.kernel32.GetOEMCP()}"
    except Exception:
        return "cp850"


def ejecutar_powershell(script: str, espera: float = 40.0) -> tuple[int, str]:
    """Ejecuta un script sin ventana y sin permisos especiales. (código de salida, lo que escribió)."""
    try:
        r = subprocess.run([powershell(), "-NoProfile", "-NonInteractive", "-EncodedCommand", _codificar(script)],
                           capture_output=True, timeout=espera, creationflags=CREATE_NO_WINDOW,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("PowerShell no respondió: %s", e)
        return -1, ""
    return r.returncode, r.stdout.decode(_pagina_oem(), errors="replace")


# ---------------------------------------------------------------------------------------------------------------------
# Permiso para las cajas: estado
# ---------------------------------------------------------------------------------------------------------------------
_CONSULTA = """
$ErrorActionPreference = 'SilentlyContinue'
$regla = Get-NetFirewallRule -Name '%(regla)s'
$programa = ''
$activa = $false
if ($regla) {
  $programa = [string](($regla | Get-NetFirewallApplicationFilter).Program)
  $activa = ([string]$regla.Enabled -eq 'True')
}
$redes = @(Get-NetConnectionProfile | Where-Object { [string]$_.IPv4Connectivity -eq 'LocalNetwork' -or [string]$_.IPv4Connectivity -eq 'Internet' } | ForEach-Object { @{ nombre = [string]$_.Name; categoria = [string]$_.NetworkCategory; interfaz = [string]$_.InterfaceAlias; ips = @(Get-NetIPAddress -InterfaceIndex $_.InterfaceIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { -not ([string]$_.IPAddress).StartsWith('169.254.') } | ForEach-Object { [string]$_.IPAddress }) } })
@{ regla = [bool]$regla; activa = $activa; programa = $programa; redes = $redes } | ConvertTo-Json -Compress -Depth 4
"""


def _archivo_simulado() -> Path:
    return prueba() / "permiso.json"


def _simulado() -> dict:
    try:
        datos = json.loads(_archivo_simulado().read_text(encoding="utf-8"))
        if isinstance(datos, dict):
            return datos
    except (OSError, ValueError):
        pass
    return {"regla": False, "activa": False, "programa": "",
            "redes": [{"nombre": "Red de prueba", "categoria": "Public", "interfaz": "Ethernet"}]}


def _guardar_simulado(datos: dict) -> None:
    _archivo_simulado().parent.mkdir(parents=True, exist_ok=True)
    _archivo_simulado().write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")


def estado_permiso(destino: Path) -> dict:
    """Cómo está hoy el permiso para las cajas en este computador (sin pedir permisos):
    {consultado, regla (existe), de_esta_copia (para el pythonw.exe instalado y activa), redes [{nombre, categoria,
    interfaz, ips (sus IPv4: con ellas las cajas encuentran este computador)}], publicas [nombres], listo (las cajas
    pueden entrar)}."""
    if prueba():
        datos = _simulado()
        consultado = True
    else:
        codigo, salida = ejecutar_powershell(_CONSULTA % {"regla": NOMBRE_REGLA})
        try:
            datos = json.loads(salida.strip() or "null")
            consultado = isinstance(datos, dict)
        except ValueError:
            datos, consultado = None, False
        if not consultado:
            log.warning("No se pudo consultar el Firewall (código %s): %s", codigo, salida[:300])
            datos = {"regla": False, "activa": False, "programa": "", "redes": []}
    redes = datos.get("redes") or []
    if isinstance(redes, dict):
        redes = [redes]
    esperado = str(pythonw(real(destino))).lower()
    de_esta = bool(datos.get("regla")) and bool(datos.get("activa")) and \
        str(datos.get("programa") or "").lower() == esperado
    publicas = [str(r.get("nombre") or r.get("interfaz") or "") for r in redes
                if str(r.get("categoria")).lower() == "public"]
    return {"consultado": consultado, "regla": bool(datos.get("regla")), "de_esta_copia": de_esta,
            "redes": redes, "publicas": publicas, "listo": de_esta and not publicas}


# ---------------------------------------------------------------------------------------------------------------------
# Permiso para las cajas: pedirlo (UAC)
# ---------------------------------------------------------------------------------------------------------------------
_DAR = """
$ErrorActionPreference = 'Stop'
$codigo = 0
$programa = %(programa)s
try {
  Remove-NetFirewallRule -Name '%(regla)s' -ErrorAction SilentlyContinue
  New-NetFirewallRule -Name '%(regla)s' -DisplayName 'Contabilidad: cajas de la oficina' -Description 'Deja entrar a las cajas de la oficina al programa Contabilidad de este computador.' -Group 'Contabilidad' -Direction Inbound -Action Allow -Program $programa -Protocol TCP -LocalPort %(puertos)s -Profile Private,Domain | Out-Null
} catch { $codigo = $codigo -bor 1 }
try {
  Get-NetFirewallApplicationFilter -Program $programa -ErrorAction SilentlyContinue | Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object { [string]$_.Direction -eq 'Inbound' -and [string]$_.Action -eq 'Block' } | Remove-NetFirewallRule -ErrorAction SilentlyContinue
} catch { $codigo = $codigo -bor 4 }
try {
  Get-NetConnectionProfile | Where-Object { [string]$_.NetworkCategory -eq 'Public' -and ([string]$_.IPv4Connectivity -eq 'LocalNetwork' -or [string]$_.IPv4Connectivity -eq 'Internet') } | Set-NetConnectionProfile -NetworkCategory Private
} catch { $codigo = $codigo -bor 2 }
exit $codigo
"""

_QUITAR = """
$codigo = 0
try { Remove-NetFirewallRule -Name '%(regla)s' -ErrorAction Stop } catch { if (Get-NetFirewallRule -Name '%(regla)s' -ErrorAction SilentlyContinue) { $codigo = 1 } }
exit $codigo
"""


class SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def _como_administrador(script: str, ventana_padre: int = 0, espera: float = 180.0) -> str:
    """Pide el permiso de Windows (UAC) y ejecuta el script. «si», «no» (la persona no dio el permiso) o «error»."""
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    shell32.ShellExecuteExW.argtypes = (ctypes.POINTER(SHELLEXECUTEINFOW),)
    k32.WaitForSingleObject.restype = wintypes.DWORD
    k32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    k32.GetExitCodeProcess.restype = wintypes.BOOL
    k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040 | 0x00000100            # SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC
    info.hwnd = ventana_padre or None               # el aviso de Windows sale delante de la ventana del instalador
    info.lpVerb = "runas"
    info.lpFile = powershell()
    info.lpParameters = f"-NoProfile -NonInteractive -WindowStyle Hidden -EncodedCommand {_codificar(script)}"
    info.nShow = 0                                  # SW_HIDE
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        error = ctypes.get_last_error()
        log.info("Permiso de Windows: no se dio (error %s)", error)
        return "no" if error == 1223 else "error"   # ERROR_CANCELLED: la persona eligió «No»
    if not info.hProcess:
        return "error"
    try:
        k32.WaitForSingleObject(info.hProcess, int(espera * 1000))
        codigo = wintypes.DWORD()
        k32.GetExitCodeProcess(info.hProcess, ctypes.byref(codigo))
        log.info("Permiso de Windows: el script terminó con %s", codigo.value)
        return "si" if codigo.value == 0 else "error"
    finally:
        k32.CloseHandle(info.hProcess)


def _respuesta_simulada() -> str:
    texto = os.environ.get(VARIABLE_PERMISO, "si").strip().lower()
    return "no" if texto in ("no", "0", "negar") else ("error" if texto == "error" else "si")


def dar_permiso(destino: Path, ventana_padre: int = 0) -> str:
    """Regla del Firewall para las cajas y red de la oficina como Privada, con un solo permiso de Windows.
    «si», «no» o «error»."""
    programa = pythonw(real(destino))
    if prueba():
        respuesta = _respuesta_simulada()
        if respuesta == "si":
            datos = _simulado()
            datos.update({"regla": True, "activa": True, "programa": str(programa)})
            for r in datos.get("redes") or []:
                if str(r.get("categoria")).lower() == "public":
                    r["categoria"] = "Private"
            _guardar_simulado(datos)
        return respuesta
    script = _DAR % {"regla": NOMBRE_REGLA, "programa": _texto_ps(programa), "puertos": PUERTOS_REGLA}
    return _como_administrador(script, ventana_padre)


def quitar_permiso(ventana_padre: int = 0) -> str:
    """Quita la regla del Firewall para las cajas (la red queda como esté). «si», «no» o «error»."""
    if prueba():
        respuesta = _respuesta_simulada()
        if respuesta == "si":
            datos = _simulado()
            datos.update({"regla": False, "activa": False, "programa": ""})
            _guardar_simulado(datos)
        return respuesta
    return _como_administrador(_QUITAR % {"regla": NOMBRE_REGLA}, ventana_padre)


# ---------------------------------------------------------------------------------------------------------------------
# Borrar cuando el instalador termine
# ---------------------------------------------------------------------------------------------------------------------
_BORRAR_DESPUES = """
$ErrorActionPreference = 'SilentlyContinue'
Wait-Process -Id %(pid)s -Timeout 600
$rutas = @(%(rutas)s)
for ($i = 0; $i -lt 60; $i++) {
  $quedan = @($rutas | Where-Object { Test-Path -LiteralPath $_ })
  if ($quedan.Count -eq 0) { break }
  foreach ($r in $quedan) { Remove-Item -LiteralPath $r -Recurse -Force }
  Start-Sleep -Milliseconds 500
}
%(carpeta)s
"""
_BORRAR_CARPETA_VACIA = """$carpeta = %s
if ((Test-Path -LiteralPath $carpeta) -and -not (Get-ChildItem -LiteralPath $carpeta -Force)) { Remove-Item -LiteralPath $carpeta -Force }
"""


def borrar_al_terminar(rutas: list[Path], carpeta: Path | None = None, pid: int | None = None) -> bool:
    """Un PowerShell oculto espera a que este proceso termine y borra esas rutas (y `carpeta`, si queda vacía)."""
    if not rutas:
        return True
    script = _BORRAR_DESPUES % {"pid": int(pid or os.getpid()), "rutas": ", ".join(_texto_ps(r) for r in rutas),
                                "carpeta": _BORRAR_CARPETA_VACIA % _texto_ps(carpeta) if carpeta else ""}
    try:
        subprocess.Popen([powershell(), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                          "-EncodedCommand", _codificar(script)],
                         creationflags=CREATE_NO_WINDOW | 0x00000200, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError as e:
        log.warning("No se pudo dejar programado el borrado: %s", e)
        return False


# ---------------------------------------------------------------------------------------------------------------------
# Versión
# ---------------------------------------------------------------------------------------------------------------------
_VERSION = re.compile(r"""__version__\s*=\s*["']([^"']+)["']""")


def version_en(carpeta: Path) -> str:
    """La versión del programa que está en esa carpeta (app/__init__.py), o "" si no se puede leer."""
    try:
        m = _VERSION.search((Path(carpeta) / "app" / "__init__.py").read_text(encoding="utf-8"))
        return m.group(1) if m else ""
    except OSError:
        return ""


def comparar_versiones(a: str, b: str) -> int:
    """-1, 0 o 1 (a < b, a == b, a > b). Lo que no es número se compara como 0."""
    def partes(v):
        return [int(x) if x.isdigit() else 0 for x in re.split(r"[.\-]", v or "0")]
    pa, pb = partes(a), partes(b)
    largo = max(len(pa), len(pb))
    pa += [0] * (largo - len(pa))
    pb += [0] * (largo - len(pb))
    return (pa > pb) - (pa < pb)
