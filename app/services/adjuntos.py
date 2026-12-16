"""Soportes: fotos y documentos escaneados asociados a movimientos, dias o clientes.

- Tipos (API-02): solo fotos y PDF. El tipo sale de la extension con una tabla fija (TIPOS); el tipo que declare el
  navegador no se usa. Ademas el contenido debe empezar como una imagen o un PDF de verdad.
- Borrar (API-03): marcar_borrado() deja la fila con borrado_en y borrado_por (el soporte ya no aparece en ningun lado)
  y mover_a_papelera() pasa el archivo a <datos>/papelera con la misma ruta relativa. Nada se pierde.
- Las consultas de soportes deben filtrar `borrado_en IS NULL`.
- Bitacora: cada soporte guardado deja «subir» «adjunto» con el detalle «nombre (movimiento N, día AAAA-MM-DD,
  huella ...)», la misma forma que deja «borrar».
- Reintentos (IS-4): quien sube soportes manda `token_envio` (el mismo en cada reintento del mismo envío). Si ya hay
  soportes con ese token, guardar_lote() devuelve esos y no guarda otra vez. Con varios archivos, el primero lleva
  el token y los demás «token#2», «token#3»... (columna adjuntos.token_envio, índice único; migración m0013).
  Ayudante para quien adjunta desde otra parte (escáner, carpeta de escaneos): guardar_lote(..., token_envio=).
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import sqlite3
import time
import uuid
from datetime import date
from pathlib import Path

from ..db import bitacora, fila, filas, transaccion
from ..util import ahora, normalizar_fecha
from . import periodos
from .movimientos import ErrorValidacion

log = logging.getLogger("contabilidad")

TIPOS = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif", ".webp": "image/webp",
    ".bmp": "image/bmp", ".tif": "image/tiff", ".tiff": "image/tiff", ".heic": "image/heic", ".heif": "image/heif",
    ".pdf": "application/pdf",
}
EXTENSIONES = set(TIPOS)
# Los que el navegador muestra como imagen (TIFF y HEIC se descargan)
SE_VEN_COMO_IMAGEN = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}
TAMANO_MAXIMO = 30 * 1024 * 1024  # 30 MB
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_TOKEN = re.compile(r"[0-9A-Za-z_.:\-]{8,100}")


def token_valido(token: str | None) -> str | None:
    """El token del envio limpio, None si no vino; ErrorValidacion si no tiene la forma de tokenEnvio()."""
    token = (token or "").strip()
    if not token:
        return None
    if not _TOKEN.fullmatch(token):
        raise ErrorValidacion("El identificador del envío no es válido. Recargue la página e intente de nuevo.")
    return token


def token_de(token: str, posicion: int) -> str:
    """Token de cada archivo de un envio: el primero, el del envio; los demas, «token#2», «token#3»..."""
    return token if posicion == 0 else f"{token}#{posicion + 1}"


def ya_guardados(conn: sqlite3.Connection, token: str) -> list[int]:
    """Ids de los soportes que ya guardo ese envio (vacio si es la primera vez)."""
    return [f["id"] for f in filas(conn, "SELECT id FROM adjuntos WHERE token_envio = ? OR token_envio GLOB ? "
                                         "ORDER BY id", (token, token + "#*"))]


def extension(nombre: str | None) -> str:
    return Path(nombre or "").suffix.lower()


def tipo_de(nombre: str | None) -> str | None:
    """Tipo de contenido segun la extension (tabla fija), o None si no es un soporte permitido."""
    return TIPOS.get(extension(nombre))


def es_imagen(nombre: str | None) -> bool:
    return extension(nombre) in SE_VEN_COMO_IMAGEN


def parece_foto_o_pdf(contenido: bytes) -> bool:
    """El archivo empieza como una imagen (JPEG, PNG, GIF, WEBP, BMP, TIFF, HEIC) o un PDF."""
    c = contenido[:1024]
    return (c.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a", b"BM", b"II*\x00", b"MM\x00*"))
            or (c[:4] == b"RIFF" and c[8:12] == b"WEBP")
            or c[4:8] == b"ftyp"
            or b"%PDF-" in c)


def nombre_limpio(nombre: str | None, defecto: str = "soporte") -> str:
    """Nombre sin carpetas ni caracteres de control, de largo razonable (conserva la extension)."""
    limpio = _CONTROL.sub("", Path(str(nombre or "").replace("\\", "/")).name).strip() or defecto
    if len(limpio) > 150:
        ext = extension(limpio)[:10]
        limpio = limpio[:150 - len(ext)] + ext
    return limpio


def validar(nombre: str, contenido: bytes) -> None:
    """ErrorValidacion si el archivo no se puede guardar como soporte."""
    if extension(nombre) not in EXTENSIONES:
        raise ErrorValidacion(f"«{nombre}» no se puede guardar: solo se permiten fotos (JPG, PNG, WEBP, HEIC...) o "
                              "documentos PDF.")
    if not contenido:
        raise ErrorValidacion(f"«{nombre}» está vacío.")
    if len(contenido) > TAMANO_MAXIMO:
        raise ErrorValidacion(f"«{nombre}» supera los {TAMANO_MAXIMO // (1024 * 1024)} MB permitidos por archivo.")
    if not parece_foto_o_pdf(contenido):
        raise ErrorValidacion(f"«{nombre}» no parece una foto ni un PDF. Revise que sea el archivo correcto.")


def guardar(conn: sqlite3.Connection, carpeta: Path, contenido: bytes, nombre: str, *,
            movimiento_id: int | None = None, fecha: str | None = None, tercero_id: int | None = None,
            descripcion: str | None = None, usuario_id: int | None = None, tipo_mime: str | None = None,
            escritos: list[Path] | None = None, token_envio: str | None = None) -> int:
    """Guarda el archivo y su fila. `tipo_mime` se ignora (el tipo sale de la extension). Si se pasa `escritos`, se
    le agrega la ruta del archivo escrito (para borrarlo si la transaccion se revierte). `token_envio`: el de ESTE
    archivo (ver token_de); para un envio completo use guardar_lote()."""
    nombre = nombre_limpio(nombre)
    validar(nombre, contenido)
    if not (movimiento_id or fecha or tercero_id):
        raise ErrorValidacion("Indique a qué movimiento, día o cliente pertenece el soporte.")
    if fecha:
        fecha = normalizar_fecha(fecha)
    mov = fila(conn, "SELECT id, fecha FROM movimientos WHERE id = ?", (movimiento_id,)) if movimiento_id else None
    if movimiento_id and not mov:
        raise ErrorValidacion("El movimiento no existe.")
    if tercero_id and not fila(conn, "SELECT id FROM terceros WHERE id = ?", (tercero_id,)):
        raise ErrorValidacion("El cliente no existe.")
    ext = extension(nombre)
    hoy = date.today()
    relativa = Path(f"{hoy:%Y}") / f"{hoy:%m}" / f"{uuid.uuid4().hex}{ext}"
    destino = carpeta / relativa
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(contenido)
    huella = hashlib.sha256(contenido).hexdigest()
    try:
        aid = conn.execute(
            """INSERT INTO adjuntos(movimiento_id, fecha, tercero_id, nombre, ruta, tipo_mime, tamano, sha256,
                                    descripcion, creado_por, token_envio) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (movimiento_id, fecha, tercero_id, nombre, relativa.as_posix(), TIPOS[ext], len(contenido),
             huella, descripcion, usuario_id, token_envio),
        ).lastrowid
        # La misma forma del detalle de «borrar» (historial la sabe leer): nombre (movimiento N, dia AAAA-MM-DD...)
        dia = (mov["fecha"] if mov else None) or fecha
        bitacora(conn, usuario_id, "subir", "adjunto", aid,
                 f"{nombre} (movimiento {movimiento_id or '-'}, día {dia or '-'}"
                 + (f", cliente {tercero_id}" if tercero_id else "") + f", huella {huella[:16]})")
    except BaseException:
        destino.unlink(missing_ok=True)
        raise
    if escritos is not None:
        escritos.append(destino)
    return aid


def guardar_lote(conn: sqlite3.Connection, carpeta: Path, archivos: list[tuple[str, bytes]], *,
                 movimiento_id: int | None = None, fecha: str | None = None, tercero_id: int | None = None,
                 descripcion: str | None = None, usuario_id: int | None = None,
                 token_envio: str | None = None) -> tuple[list[int], bool]:
    """Guarda varios soportes en una sola transaccion: o quedan todos o ninguno (sin archivos sueltos en el disco).

    Con `token_envio`, un reintento del mismo envio no duplica: devuelve los ids que ya guardo. Devuelve
    (ids, repetido). Revisa todos los archivos antes de escribir el primero."""
    token = token_valido(token_envio)
    for nombre, contenido in archivos:
        validar(nombre_limpio(nombre), contenido)
    fecha = normalizar_fecha(fecha) if fecha else None
    escritos: list[Path] = []
    creados: list[int] = []
    try:
        with transaccion(conn):
            if token:
                previos = ya_guardados(conn, token)
                if previos:
                    return previos, True
            for i, (nombre, contenido) in enumerate(archivos):
                creados.append(guardar(conn, carpeta, contenido, nombre, movimiento_id=movimiento_id, fecha=fecha,
                                       tercero_id=tercero_id, descripcion=descripcion, usuario_id=usuario_id,
                                       escritos=escritos, token_envio=token_de(token, i) if token else None))
    except BaseException:
        for p in escritos:
            p.unlink(missing_ok=True)
        raise
    return creados, False


def ruta(carpeta: Path, adjunto: dict) -> Path:
    p = (carpeta / adjunto["ruta"]).resolve()
    if carpeta.resolve() not in p.parents:
        raise ErrorValidacion("Ruta de archivo no válida.")
    return p


def dia_del_soporte(conn: sqlite3.Connection, adjunto: dict) -> str | None:
    """Dia al que pertenece un soporte: la fecha de su movimiento o, si es de un dia, su fecha."""
    if adjunto.get("movimiento_id"):
        m = fila(conn, "SELECT fecha FROM movimientos WHERE id = ?", (adjunto["movimiento_id"],))
        if m and m["fecha"]:
            return m["fecha"]
    return adjunto.get("fecha")


def marcar_borrado(conn: sqlite3.Connection, adjunto: dict, usuario_id: int | None, dia: str | None = None) -> None:
    """Borrado logico: la fila queda con borrado_en y borrado_por, y la bitacora dice que era y de donde.
    Un soporte de un mes cerrado no se borra (periodos.MesCerrado, 423)."""
    if dia is None:
        dia = dia_del_soporte(conn, adjunto)
    periodos.verificar_mes_abierto(conn, dia)
    conn.execute("UPDATE adjuntos SET borrado_en = ?, borrado_por = ? WHERE id = ? AND borrado_en IS NULL",
                 (ahora(), usuario_id, adjunto["id"]))
    detalle = (f"{adjunto['nombre']} (movimiento {adjunto.get('movimiento_id') or '-'}, día {dia or '-'}"
               + (f", cliente {adjunto['tercero_id']}" if adjunto.get("tercero_id") else "")
               + f", huella {str(adjunto.get('sha256') or '-')[:16]})")
    bitacora(conn, usuario_id, "borrar", "adjunto", adjunto["id"], detalle)


def mover_a_papelera(carpeta: Path, papelera: Path, adjunto: dict) -> Path | None:
    """Mueve el archivo de un soporte borrado a la papelera (misma ruta relativa). None si no se pudo."""
    try:
        origen = ruta(carpeta, adjunto)
        destino = papelera / Path(adjunto["ruta"])
        if not origen.is_file():
            return None
        destino.parent.mkdir(parents=True, exist_ok=True)
        os.replace(origen, destino)
        return destino
    except (OSError, ErrorValidacion) as e:
        log.warning("No se pudo mover a la papelera el soporte %s: %s", adjunto.get("id"), e)
        return None


def eliminar(conn: sqlite3.Connection, carpeta: Path, adjunto_id: int, usuario_id: int | None = None) -> None:
    """Compatibilidad: ahora es un borrado logico (el archivo no se toca; ver mover_a_papelera)."""
    a = fila(conn, "SELECT * FROM adjuntos WHERE id = ? AND borrado_en IS NULL", (adjunto_id,))
    if a:
        marcar_borrado(conn, a, usuario_id)


def limpiar_huerfanos(conn: sqlite3.Connection, carpeta: Path, papelera: Path | None = None,
                      minutos: int = 60) -> int:
    """Archivos de la carpeta de soportes que ninguna fila menciona (p. ej. de un envio que fallo).

    No se borran: se mueven a <papelera>/huerfanos (por defecto, la carpeta "papelera" junto a la de soportes). Solo
    los que tienen mas de `minutos` (un soporte que se esta guardando en este momento aun no tiene su fila).
    """
    usados = {r[0] for r in conn.execute("SELECT ruta FROM adjuntos")}
    destino_base = (papelera or carpeta.parent / "papelera") / "huerfanos"
    limite = time.time() - minutos * 60
    movidos = 0
    for archivo in list(carpeta.rglob("*")):
        try:
            if not archivo.is_file() or archivo.stat().st_mtime > limite:
                continue
            relativa = archivo.relative_to(carpeta).as_posix()
            if relativa in usados:
                continue
            destino = destino_base / relativa
            destino.parent.mkdir(parents=True, exist_ok=True)
            os.replace(archivo, destino)
            movidos += 1
        except OSError as e:
            log.warning("No se pudo apartar el archivo sin soporte %s: %s", archivo, e)
    return movidos
