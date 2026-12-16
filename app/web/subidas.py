"""Archivos que llegan por la web: limite por archivo (API-17) y archivos para importar.

El limite por peticion lo pone seguridad.LimiteDeEnvio antes de leer nada; aqui se revisa cada archivo antes de
leerlo completo, con un mensaje que dice cual archivo y cuanto pesa.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi import HTTPException, UploadFile

from ..config import Settings
from ..util import ErrorValidacion

MB = 1024 * 1024
POR_ARCHIVO = {"soportes": 30 * MB, "importar": 50 * MB, "reporte": 20 * MB}
MAX_SOPORTES_POR_ENVIO = 20
EXT_IMPORTABLES = {".xlsx", ".xlsm", ".csv"}


def megas(n: int) -> str:
    return f"{n / MB:.1f}".replace(".", ",") + " MB"


def demasiado_grande(nombre: str, tamano: int, limite: int) -> ErrorValidacion:
    return ErrorValidacion(f"«{nombre}» pesa {megas(tamano)}; el máximo por archivo es {limite // MB} MB.")


def leer_subida(archivo: UploadFile, limite: int, defecto: str) -> tuple[str, bytes]:
    """(nombre sin carpetas, contenido) de un archivo recibido; ErrorValidacion si pasa del limite."""
    nombre = Path(str(archivo.filename or "").replace("\\", "/")).name or defecto
    if archivo.size is not None and archivo.size > limite:
        raise demasiado_grande(nombre, archivo.size, limite)
    archivo.file.seek(0)
    contenido = archivo.file.read(limite + 1)
    if len(contenido) > limite:
        raise demasiado_grande(nombre, max(len(contenido), archivo.size or 0), limite)
    return nombre, contenido


# ---------------------------------------------------------------------------------------------------------------------
# Archivos para importar (carpeta <datos>/importaciones)
# ---------------------------------------------------------------------------------------------------------------------
def runner():
    """El importador de libros (app/importers/runner.py)."""
    try:
        from ..importers import runner as modulo
    except ImportError as e:  # pragma: no cover - el importador es un modulo aparte
        raise HTTPException(status_code=503, detail="El importador de Excel no está disponible en esta instalación.") from e
    return modulo


def revisar_importable(nombre: str) -> None:
    if Path(nombre).suffix.lower() not in EXT_IMPORTABLES:
        raise ErrorValidacion("Solo se pueden importar archivos de Excel (.xlsx, .xlsm) o reportes .csv.")


def guardar_para_importar(s: Settings, contenido: bytes, nombre: str) -> tuple[str, bool]:
    """Guarda el archivo y devuelve (token, nuevo). El token es la ruta relativa dentro de la carpeta de importaciones;
    `nuevo` es False si ese mismo archivo ya estaba guardado."""
    nombre = Path(str(nombre).replace("\\", "/")).name
    revisar_importable(nombre)
    carpeta = s.importaciones_dir / hashlib.sha256(contenido).hexdigest()[:16]
    destino = carpeta / nombre
    nuevo = not destino.exists()
    carpeta.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(contenido)
    return f"{carpeta.name}/{nombre}", nuevo


def ruta_token(s: Settings, token: str) -> Path:
    base = s.importaciones_dir.resolve()
    try:
        p = (base / token).resolve()
    except (OSError, ValueError):
        p = base
    if base not in p.parents or not p.is_file():
        # En la oficina los archivos se eligen o se sueltan en la ventana: no se «suben» (PE-24)
        raise HTTPException(status_code=404, detail="El archivo ya no está guardado en el programa. Vuelva a elegirlo.")
    return p


def descartar(s: Settings, token: str) -> None:
    """Borra un archivo recien guardado que no sirvio (y su carpeta si queda vacia)."""
    try:
        p = ruta_token(s, token)
        p.unlink()
        p.parent.rmdir()
    except (HTTPException, OSError):
        pass
