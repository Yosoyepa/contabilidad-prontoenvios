"""Restablecer la contrasena desde este computador, sin consola (API-14 d).

Quien esta frente al computador del programa ya tiene acceso a sus archivos, asi que esto equivale a
`run.py --restablecer-clave` sin exigir una consola:
  1. iniciar(): codigo de 6 cifras que vale VIGENCIA_SEGUNDOS (10 minutos) y sirve una sola vez; se escribe en
     <carpeta de datos>/RESTABLECER-CONTRASEÑA.txt con una frase que explica para que es. Si el usuario no existe, el
     archivo lo dice (con los usuarios que si hay) y no trae codigo; la respuesta de la ruta es la misma.
  2. confirmar(): con el codigo, la contrasena nueva (mismas reglas de largo), las sesiones abiertas de esa persona se
     anulan (usuarios.sesiones_desde) y el archivo se borra.
Los codigos viven en memoria (Codigos, uno por aplicacion: app.state.codigos_clave): si el programa se cierra, se
pide otro. Las rutas (web/sesion.py) exigen que la peticion venga de este computador y frenan los intentos.
"""
from __future__ import annotations

import hmac
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from .. import db
from ..util import ErrorValidacion, marca_tiempo
from . import auth

log = logging.getLogger("contabilidad")

ARCHIVO = "RESTABLECER-CONTRASEÑA.txt"
VIGENCIA_SEGUNDOS = 10 * 60
MENSAJE_CODIGO_MALO = "El código no es correcto. Cópielo tal cual del archivo RESTABLECER-CONTRASEÑA.txt."
MENSAJE_CODIGO_VENCIDO = ("El código venció o ya se usó. Pida otro con «Pedir otro código»: vale 10 minutos y sirve "
                          "una sola vez.")


class CodigoMalo(ErrorValidacion):
    """Codigo equivocado, vencido o no pedido (400; la ruta lo cuenta como intento fallido)."""


class Codigos:
    """Codigos vigentes por usuario (uno a la vez: pedir otro anula el anterior)."""

    def __init__(self, reloj=time.monotonic) -> None:
        self.reloj = reloj
        self._datos: dict[int, tuple[str, float]] = {}
        self._candado = threading.Lock()

    def nuevo(self, usuario_id: int) -> str:
        codigo = f"{secrets.randbelow(10 ** 6):06d}"
        with self._candado:
            self._datos[usuario_id] = (codigo, self.reloj() + VIGENCIA_SEGUNDOS)
        return codigo

    def revisar(self, usuario_id: int | None, codigo: str) -> str:
        """'bien', 'malo' o 'vencido' (vencido tambien si no se pidio o ya se uso)."""
        with self._candado:
            dato = self._datos.get(usuario_id) if usuario_id is not None else None
            if dato is None:
                return "vencido"
            if self.reloj() > dato[1]:
                del self._datos[usuario_id]
                return "vencido"
        return "bien" if hmac.compare_digest(dato[0], codigo) else "malo"

    def gastar(self, usuario_id: int) -> None:
        with self._candado:
            self._datos.pop(usuario_id, None)


def solo_cifras(codigo: str | None) -> str:
    return re.sub(r"\D", "", codigo or "")[:12]


def _escribir(ruta: Path, lineas: list[str]) -> None:
    """Texto para el Bloc de notas: UTF-8 con BOM y saltos de linea de Windows, escrito de una sola vez."""
    temporal = ruta.with_name(ruta.name + ".tmp")
    temporal.write_bytes(("\r\n".join(lineas) + "\r\n").encode("utf-8-sig"))
    os.replace(temporal, ruta)


def iniciar(conn: sqlite3.Connection, carpeta_datos: Path, codigos: Codigos, usuario_escrito: str,
            equipo: str) -> Path:
    """Escribe el archivo con el codigo (o con la explicacion si el usuario no existe) y devuelve su ruta."""
    escrito = (usuario_escrito or "").strip()[:100]
    u = db.fila(conn, "SELECT id, usuario, nombre FROM usuarios WHERE usuario = ? AND activo = 1", (escrito.lower(),))
    ruta = Path(carpeta_datos) / ARCHIVO
    if u is None:
        activos = [r[0] for r in conn.execute("SELECT usuario FROM usuarios WHERE activo = 1 ORDER BY usuario")]
        _escribir(ruta, [
            "Contabilidad: restablecer la contraseña",
            "",
            f"No hay ningún usuario «{escrito}» activo en el programa, así que no se generó un código.",
            f"Los usuarios del programa son: {', '.join(activos) or '(ninguno)'}.",
            "Vuelva a la pantalla para entrar y escriba uno de ellos en «¿Olvidó su contraseña?».",
            "",
            "Puede borrar este archivo.",
        ])
        with db.transaccion(conn):
            db.bitacora(conn, None, "restablecer_clave_pedido", "usuario", None,
                        f"usuario «{escrito[:60]}» que no existe; desde {equipo}")
        return ruta
    codigo = codigos.nuevo(u["id"])
    vence = marca_tiempo(datetime.now().replace(microsecond=0) + timedelta(seconds=VIGENCIA_SEGUNDOS))
    _escribir(ruta, [
        "Contabilidad: restablecer la contraseña",
        "",
        f"Código para poner una contraseña nueva a {u['nombre']} (usuario «{u['usuario']}»):",
        "",
        f"    {codigo}",
        "",
        "Escríbalo en la pantalla para entrar, donde lo pidió, junto con la contraseña nueva.",
        f"Vale 10 minutos (hasta el {vence}) y sirve una sola vez.",
        "Si usted no lo pidió, borre este archivo: sin el código nadie puede cambiar la contraseña.",
    ])
    with db.transaccion(conn):
        db.bitacora(conn, None, "restablecer_clave_pedido", "usuario", u["id"], f"código enviado al archivo; desde {equipo}")
    return ruta


def usuario_id(conn: sqlite3.Connection, usuario_escrito: str) -> int | None:
    return db.escalar(conn, "SELECT id FROM usuarios WHERE usuario = ? AND activo = 1",
                      ((usuario_escrito or "").strip().lower()[:100],))


def confirmar(conn: sqlite3.Connection, carpeta_datos: Path, codigos: Codigos, usuario_escrito: str, codigo: str,
              nueva: str, equipo: str) -> int:
    """Cambia la contrasena si el codigo sirve. ErrorValidacion con la frase para la persona si no; CodigoMalo si el
    codigo no es el que se dio (cuenta como intento fallido)."""
    uid = usuario_id(conn, usuario_escrito)
    estado = codigos.revisar(uid, solo_cifras(codigo))
    if estado != "bien":
        with db.transaccion(conn):
            db.bitacora(conn, None, "restablecer_clave_fallido", "usuario", uid,
                        f"código {'equivocado' if estado == 'malo' else 'vencido o no pedido'}; desde {equipo}")
        raise CodigoMalo(MENSAJE_CODIGO_MALO if estado == "malo" else MENSAJE_CODIGO_VENCIDO)
    with db.transaccion(conn):
        auth.cambiar_clave(conn, uid, nueva)             # ErrorValidacion si es corta: el codigo sigue sirviendo
        db.bitacora(conn, None, "restablecer_clave", "usuario", uid, f"con el código del archivo; desde {equipo}")
    codigos.gastar(uid)
    try:
        (Path(carpeta_datos) / ARCHIVO).unlink(missing_ok=True)
    except OSError as e:
        log.warning("No se pudo borrar %s: %s", ARCHIVO, e)
    return uid
