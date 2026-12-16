"""Escaner de documentos en Windows (WIA) y carpeta de escaneos.

* `escanear`: abre el dialogo de escaneo de Windows en el PC donde corre el programa y
  devuelve la imagen escaneada. Funciona con escaneres compatibles con WIA (casi todos). Un escaneo a la vez.
  API-14: PowerShell con su ruta completa, salida leida como bytes (UTF-8; si no, la pagina OEM de la consola) y los
  codigos de WIA traducidos a frases propias (`mensaje`). La ruta web solo lo permite desde este computador.
* `archivos_recientes`: lista lo que el software del escaner guardo en una carpeta.
* `archivo_de_carpeta` / `leer_de_carpeta` (API-13): solo fotos y PDF que esten directamente en la carpeta
  configurada (ni subcarpetas ni otros tipos de archivo).
* `acceso_en_red` (API-14 c): direccion para abrir el programa desde otro equipo o el celular, si el programa acepta
  conexiones de la red (host 0.0.0.0 o una IP de este equipo en config.ini).
"""
from __future__ import annotations

import ipaddress
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from .movimientos import ErrorValidacion

EXT_ESCANEO = {".jpg", ".jpeg", ".png", ".pdf", ".tif", ".tiff", ".bmp", ".webp"}
TAMANO_MAXIMO = 30 * 1024 * 1024   # igual que un soporte

_escaneando = threading.Lock()

SIN_ESCANER = "No se encontró un escáner conectado a este computador. Revise que esté encendido y conectado."
# Codigos de error de WIA (WiaDef.h) -> frase para la persona
_CODIGOS = {
    "80210001": "El escáner tuvo un error. Apáguelo, enciéndalo de nuevo e intente otra vez.",
    "80210002": "Hay papel atascado en el escáner. Retírelo con cuidado e intente de nuevo.",
    "80210003": "El escáner no tiene papel. Ponga el documento e intente de nuevo.",
    "80210004": "El escáner tiene un problema con el papel. Revise el documento e intente de nuevo.",
    "80210005": "El escáner está apagado o desconectado. Enciéndalo, revise el cable e intente de nuevo.",
    "80210006": "El escáner está ocupado. Espere a que termine e intente de nuevo.",
    "80210007": "El escáner se está calentando. Espere un momento e intente de nuevo.",
    "80210008": "El escáner necesita atención: revise su pantalla o sus luces e intente de nuevo.",
    "80210009": "El escáner se desconectó durante el escaneo. Revise el cable e intente de nuevo.",
    "8021000A": "Se perdió la comunicación con el escáner. Revise el cable e intente de nuevo.",
    "8021000B": "El escáner no aceptó la orden. Intente de nuevo.",
    "8021000C": "El escáner no acepta esa configuración. Intente de nuevo con otras opciones.",
    "8021000D": "El escáner está bloqueado (seguro de transporte). Desbloquéelo e intente de nuevo.",
    "8021000E": "El programa del escáner tuvo un error. Si se repite, reinicie el computador.",
    "8021000F": "El programa del escáner respondió algo que no se entiende. Si se repite, reinicie el computador.",
    "80210015": SIN_ESCANER,
    "80210016": "La tapa del escáner está abierta. Ciérrela e intente de nuevo.",
    "80210017": "La lámpara del escáner está apagada. Espere a que encienda e intente de nuevo.",
    "80210020": "El escáner tomó varias hojas a la vez. Póngalas de una en una e intente de nuevo.",
}
_CODIGO = re.compile(r"0x([0-9a-fA-F]{8})")

_SCRIPT_WIA = r"""
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$salida = $args[0]
try {
  $dlg = New-Object -ComObject WIA.CommonDialog
} catch {
  Write-Output 'ERROR_SIN_WIA'; exit 3
}
try {
  # 1 = escaner; formato JPEG; mostrar dialogo de Windows; no lanzar error al cancelar
  $img = $dlg.ShowAcquireImage(1, 0, 0, '{B96B3CAE-0728-11D3-9D7B-0000F81EF32E}', $false, $true, $false)
} catch {
  $ex = $_.Exception
  $msg = $ex.Message
  # El codigo de WIA (0x8021....) viene en la excepcion de COM, a veces envuelta en otra
  $codigo = '0x{0:X8}' -f $ex.HResult
  $e = $ex
  while ($e -ne $null) {
    $c = '0x{0:X8}' -f $e.HResult
    if ($c.StartsWith('0x8021')) { $codigo = $c; break }
    $e = $e.InnerException
  }
  if ($codigo -eq '0x80210015' -or $msg -match '0x80210015' -or $msg -match 'No WIA device') { Write-Output 'ERROR_SIN_ESCANER'; exit 4 }
  Write-Output ('ERROR ' + $codigo + ' ' + $msg); exit 5
}
if ($img -eq $null) { Write-Output 'CANCELADO'; exit 2 }
if ($img.FormatID -ne '{B96B3CAE-0728-11D3-9D7B-0000F81EF32E}') {
  $proc = New-Object -ComObject WIA.ImageProcess
  $proc.Filters.Add($proc.FilterInfos.Item('Convert').FilterID)
  $proc.Filters.Item(1).Properties.Item('FormatID').Value = '{B96B3CAE-0728-11D3-9D7B-0000F81EF32E}'
  $proc.Filters.Item(1).Properties.Item('Quality').Value = 85
  $img = $proc.Apply($img)
}
if (Test-Path $salida) { Remove-Item $salida -Force }
$img.SaveFile($salida)
Write-Output 'OK'
"""


def disponible() -> bool:
    return sys.platform == "win32"


def powershell() -> str:
    """Ruta completa de PowerShell de Windows (API-14): no depende del PATH del proceso que inicia el programa."""
    ruta = Path(os.environ.get("SystemRoot") or r"C:\Windows") / "System32" / "WindowsPowerShell" / "v1.0" / \
        "powershell.exe"
    return str(ruta) if ruta.is_file() else "powershell.exe"


def _texto(datos: bytes | None) -> str:
    """Lo que escribio PowerShell: UTF-8 (el script lo pide) o, si no lo es, la pagina OEM de la consola (850)."""
    datos = datos or b""
    try:
        return datos.decode("utf-8")
    except UnicodeDecodeError:
        return datos.decode("cp850", errors="replace")


def mensaje(salida: str) -> str:
    """Frase para la persona a partir de la ultima linea del script (CANCELADO, ERROR_SIN_ESCANER, ERROR_SIN_WIA o
    «ERROR 0x8021.... texto de Windows»)."""
    salida = (salida or "").strip()
    if salida == "CANCELADO":
        return "Escaneo cancelado."
    if salida == "ERROR_SIN_ESCANER":
        return SIN_ESCANER
    if salida == "ERROR_SIN_WIA":
        return "Windows no tiene disponible el servicio de escaneo (WIA). Use la carpeta de escaneos o una foto."
    codigo = _CODIGO.search(salida)
    if codigo:
        hexa = codigo.group(1).upper()
        if hexa in _CODIGOS:
            return _CODIGOS[hexa]
        return (f"No se pudo escanear (código 0x{hexa}). Revise el escáner e intente de nuevo; si se repite, "
                "use la carpeta de escaneos.")
    return "No se pudo escanear. Revise que el escáner esté encendido y conectado e intente de nuevo."


def escanear(timeout: int = 300) -> tuple[bytes, str]:
    """Escanea un documento con el dialogo de Windows. Devuelve (contenido_jpg, nombre)."""
    if not disponible():
        raise ErrorValidacion("El escaneo directo solo funciona en Windows.")
    if not _escaneando.acquire(blocking=False):
        raise ErrorValidacion("Ya hay un escaneo en curso. Espere a que termine e intente de nuevo.")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "escanear.ps1"
            script.write_text(_SCRIPT_WIA, encoding="utf-8-sig")
            salida = Path(tmp) / "escaneo.jpg"
            try:
                res = subprocess.run(
                    [powershell(), "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(script),
                     str(salida)],
                    capture_output=True, timeout=timeout,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except subprocess.TimeoutExpired:
                raise ErrorValidacion("El escaneo tardó demasiado y se canceló. Intente de nuevo.") from None
            except OSError:
                raise ErrorValidacion("No se pudo abrir el escaneo de Windows en este computador.") from None
            lineas = _texto(res.stdout).strip().splitlines()
            estado = lineas[-1].strip() if lineas else ""
            if estado != "OK" or not salida.exists():
                raise ErrorValidacion(mensaje(estado or _texto(res.stderr)))
            return salida.read_bytes(), time.strftime("escaneo_%Y%m%d_%H%M%S.jpg")
    finally:
        _escaneando.release()


def carpetas_sugeridas() -> list[str]:
    """Carpetas donde suelen quedar los escaneos (solo las de escaneos: ni Imagenes ni Descargas)."""
    inicio = Path(os.environ.get("USERPROFILE", str(Path.home())))
    candidatas = [
        inicio / "Documents" / "Scanned Documents",
        inicio / "Documents" / "Documentos escaneados",
        inicio / "Documentos" / "Documentos escaneados",
        inicio / "OneDrive" / "Documents" / "Scanned Documents",
        inicio / "OneDrive" / "Documentos" / "Documentos escaneados",
    ]
    return [str(p) for p in candidatas if p.is_dir()]


def archivos_recientes(carpeta: str, limite: int = 40) -> list[dict]:
    base = Path(carpeta)
    if not carpeta or not base.is_dir():
        raise ErrorValidacion("La carpeta de escaneos no existe. Configúrela en Configuración.")
    archivos = []
    for p in base.iterdir():
        if p.is_file() and p.suffix.lower() in EXT_ESCANEO:
            st = p.stat()
            archivos.append({"nombre": p.name, "tamano": st.st_size, "modificado": st.st_mtime})
    archivos.sort(key=lambda a: a["modificado"], reverse=True)
    for a in archivos:
        a["modificado"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(a["modificado"]))
    return archivos[:limite]


def archivo_de_carpeta(carpeta: str, nombre: str) -> Path | None:
    """Ruta del archivo `nombre` si es una foto o PDF que esta directamente en la carpeta; si no, None."""
    if not carpeta or not nombre or nombre != Path(str(nombre).replace("\\", "/")).name:
        return None
    try:
        base = Path(carpeta).resolve()
        archivo = (base / nombre).resolve()
    except (OSError, ValueError):
        return None
    if archivo.parent != base or archivo.suffix.lower() not in EXT_ESCANEO or not archivo.is_file():
        return None
    return archivo


def leer_de_carpeta(carpeta: str, nombre: str) -> bytes:
    archivo = archivo_de_carpeta(carpeta, nombre)
    if archivo is None:
        raise ErrorValidacion("Archivo no válido: solo se pueden tomar fotos o PDF de la carpeta de escaneos.")
    if archivo.stat().st_size > TAMANO_MAXIMO:
        raise ErrorValidacion(f"El archivo supera los {TAMANO_MAXIMO // (1024 * 1024)} MB permitidos.")
    return archivo.read_bytes()


# ---------------------------------------------------------------------------------------------------------------------
# Usar el programa desde otro equipo o el celular (API-14 c)
# ---------------------------------------------------------------------------------------------------------------------
def direcciones_de_red() -> list[str]:
    """Direcciones IPv4 de este computador en la red de la oficina (sin las de este mismo equipo ni las automaticas
    169.254.x.x, que no sirven para que otro equipo entre)."""
    try:
        datos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return []
    salida: list[str] = []
    for *_, direccion in datos:
        ip = direccion[0]
        try:
            valor = ipaddress.IPv4Address(ip)
        except ValueError:
            continue
        if valor.is_loopback or valor.is_link_local or ip in salida:
            continue
        salida.append(ip)
    return salida


def acceso_en_red(host: str, puerto: int) -> dict:
    """{en_red: el programa acepta conexiones de otros equipos, direcciones: ['http://IP:puerto/', ...]} segun el host
    de config.ini (127.0.0.1 = solo este computador; 0.0.0.0 = todas las direcciones de este equipo; o una IP)."""
    host = (host or "").strip()
    try:
        if not host or ipaddress.ip_address(host).is_loopback:
            return {"en_red": False, "direcciones": []}
    except ValueError:
        return {"en_red": False, "direcciones": []}
    ips = direcciones_de_red() if host == "0.0.0.0" else [host]
    return {"en_red": True, "direcciones": [f"http://{ip}:{puerto}/" for ip in ips]}
