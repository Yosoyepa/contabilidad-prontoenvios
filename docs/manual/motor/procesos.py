"""Los procesos que abre una corrida del taller (el programa y Edge) y el candado de la carpeta del manual.

- Candado: salida/.corriendo, creado con O_EXCL y con el PID de la corrida. Si ya existe y ese proceso sigue vivo, la
  corrida nueva se detiene sin tocar nada («Ya hay una corrida en marcha»). Si el proceso ya no existe (una corrida que
  se interrumpió), el candado se recupera y se cierran los procesos que esa corrida dejó vivos.
- Grupo de procesos (Job Object de Windows con «matar al cerrar»): el programa y Edge entran al grupo apenas arrancan.
  Si generar.py se cierra de cualquier forma (Ctrl+C, la ventana cerrada, un error), Windows cierra todo el grupo.
- procesos.json, en la carpeta de trabajo de la corrida: PID y hora de inicio de cada proceso abierto. Sirve para cerrar
  los que una corrida interrumpida haya dejado vivos (la hora de inicio evita cerrar otro proceso con el mismo PID).
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .rutas import SALIDA, TRABAJO_BASE, ErrorDelManual

CANDADO = SALIDA / ".corriendo"
_SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_k32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_SET_QUOTA = 0x0100
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JobObjectExtendedLimitInformation = 9
STILL_ACTIVE = 259


class _IO(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                                  "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _Basica(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wt.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wt.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wt.DWORD), ("SchedulingClass", wt.DWORD)]


class _Extendida(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _Basica), ("IoInfo", _IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


_grupo = None


def _grupo_de_procesos():
    """El Job Object de esta corrida (se crea una vez). None si Windows no lo permite: queda el cierre normal."""
    global _grupo
    if _grupo is not None or _k32 is None:
        return _grupo
    _k32.CreateJobObjectW.restype = wt.HANDLE
    h = _k32.CreateJobObjectW(None, None)
    if not h:
        return None
    info = _Extendida()
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not _k32.SetInformationJobObject(wt.HANDLE(h), JobObjectExtendedLimitInformation, ctypes.byref(info),
                                        ctypes.sizeof(info)):
        _k32.CloseHandle(wt.HANDLE(h))
        return None
    _grupo = h          # se cierra solo cuando termina este proceso: entonces Windows cierra todo el grupo
    return _grupo


def _hora_de_inicio(pid: int) -> int | None:
    """Hora de inicio del proceso (FILETIME como entero) o None si no existe."""
    if _k32 is None:
        return None
    _k32.OpenProcess.restype = wt.HANDLE
    h = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        creado, salida, kernel, usuario = wt.FILETIME(), wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
        codigo = wt.DWORD()
        if not _k32.GetExitCodeProcess(wt.HANDLE(h), ctypes.byref(codigo)) or codigo.value != STILL_ACTIVE:
            return None
        if not _k32.GetProcessTimes(wt.HANDLE(h), ctypes.byref(creado), ctypes.byref(salida), ctypes.byref(kernel),
                                    ctypes.byref(usuario)):
            return None
        return (creado.dwHighDateTime << 32) | creado.dwLowDateTime
    finally:
        _k32.CloseHandle(wt.HANDLE(h))


def vivo(pid: int) -> bool:
    return _hora_de_inicio(pid) is not None


def anotar(proc: subprocess.Popen, que: str, puerto: int, trabajo: Path) -> None:
    """Mete el proceso en el grupo de la corrida y lo anota en procesos.json."""
    grupo = _grupo_de_procesos()
    if grupo and _k32 is not None:
        manija = getattr(proc, "_handle", None)
        if manija:
            _k32.AssignProcessToJobObject(wt.HANDLE(grupo), wt.HANDLE(int(manija)))
    archivo = Path(trabajo) / "procesos.json"
    lista = []
    if archivo.is_file():
        try:
            lista = json.loads(archivo.read_text(encoding="utf-8"))
        except ValueError:
            lista = []
    lista.append({"pid": proc.pid, "inicio": _hora_de_inicio(proc.pid), "que": que, "puerto": puerto})
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(json.dumps(lista, indent=1), encoding="utf-8")


def cerrar_arbol(pid: int) -> None:
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   creationflags=_SIN_VENTANA)


def _cerrar_sobrantes(trabajo: Path) -> list[str]:
    """Cierra los procesos que dejó vivos una corrida interrumpida (los de su procesos.json)."""
    cerrados = []
    archivo = trabajo / "procesos.json"
    if not archivo.is_file():
        return cerrados
    try:
        lista = json.loads(archivo.read_text(encoding="utf-8"))
    except ValueError:
        return cerrados
    for p in lista:
        inicio = _hora_de_inicio(int(p.get("pid", 0)))
        if inicio is not None and inicio == p.get("inicio"):
            cerrar_arbol(int(p["pid"]))
            cerrados.append(f"{p.get('que', 'proceso')} (PID {p['pid']}, puerto {p.get('puerto')})")
    return cerrados


# ------------------------------------------------------------------------------------------------- candado
def tomar_candado() -> list[str]:
    """Toma el candado de la carpeta del manual. Devuelve lo que limpió de una corrida interrumpida."""
    SALIDA.mkdir(parents=True, exist_ok=True)
    limpiado: list[str] = []
    for _ in range(2):
        try:
            fd = os.open(CANDADO, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                otro = int(CANDADO.read_text(encoding="ascii").split()[0])
            except (OSError, ValueError, IndexError):
                otro = 0
            if otro and otro != os.getpid() and vivo(otro):
                raise ErrorDelManual(f"Ya hay una corrida del manual en marcha (PID {otro}) en esta carpeta. Espere a "
                                     "que termine. Para trabajar en paralelo, use una copia de la carpeta del manual "
                                     "(LEEME, «Trabajar en paralelo»).") from None
            # La corrida anterior se interrumpió: se cierran sus procesos y se recupera el candado
            if otro:
                vieja = TRABAJO_BASE / f"corrida-{otro}"
                limpiado += _cerrar_sobrantes(vieja)
                shutil.rmtree(vieja, ignore_errors=True)
            try:
                CANDADO.unlink()
            except OSError:
                pass
            continue
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(f"{os.getpid()} {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        return limpiado
    raise ErrorDelManual(f"No se pudo tomar el candado {CANDADO}. Bórrelo a mano si no hay otra corrida en marcha.")


def soltar_candado() -> None:
    try:
        if CANDADO.is_file() and CANDADO.read_text(encoding="ascii").split()[0] == str(os.getpid()):
            CANDADO.unlink()
    except (OSError, IndexError):
        pass


# ------------------------------------------------------------------------------------------------- puertos
def quien_usa(puerto: int) -> str:
    """«el proceso python.exe (PID 1234)» o «otro proceso» si no se puede saber."""
    try:
        r = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, errors="replace",
                           creationflags=_SIN_VENTANA, timeout=15)
        for linea in r.stdout.splitlines():
            m = re.search(r"(?:127\.0\.0\.1|0\.0\.0\.0|\[::1?\]):(\d+)\s+\S+\s+LISTEN\w*\s+(\d+)", linea)
            if m and int(m.group(1)) == puerto:
                pid = int(m.group(2))
                t = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True,
                                   text=True, errors="replace", creationflags=_SIN_VENTANA, timeout=15)
                nombre = t.stdout.strip().split(",")[0].strip('"') if t.stdout.strip().startswith('"') else "?"
                return f"el proceso {nombre} (PID {pid})"
    except (OSError, subprocess.SubprocessError):
        pass
    return "otro proceso"
