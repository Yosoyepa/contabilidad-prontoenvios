"""Usuarios y contrasenas (PBKDF2-SHA256, solo libreria estandar).

- Largo minimo (API-07): 8 caracteres para un administrador y 6 para un cajero, al crear o cambiar la contrasena (las
  contrasenas que ya existen siguen sirviendo).
- autenticar() tarda lo mismo si el usuario no existe (calcula una clave de mentira): no deja adivinar usuarios.
- anular_sesiones() (API-08): las sesiones abiertas de un usuario dejan de valer; cambiar_clave() lo hace siempre.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta

from ..db import escalar, fila
from .movimientos import ErrorValidacion

_ITERACIONES = 240_000
MINIMO_CLAVE = {"admin": 8, "cajero": 6}
ROLES = ("admin", "cajero")

_hash_de_mentira: str | None = None


def hash_clave(clave: str) -> str:
    sal = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), bytes.fromhex(sal), _ITERACIONES)
    return f"pbkdf2_sha256${_ITERACIONES}${sal}${dk.hex()}"


def verificar_clave(clave: str, guardado: str) -> bool:
    try:
        _alg, iteraciones, sal, esperado = guardado.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), bytes.fromhex(sal), int(iteraciones))
    except (ValueError, TypeError, AttributeError):
        return False
    return hmac.compare_digest(dk.hex(), esperado)


def _clave_de_mentira() -> str:
    global _hash_de_mentira
    if _hash_de_mentira is None:
        _hash_de_mentira = hash_clave(secrets.token_hex(8))
    return _hash_de_mentira


def validar_clave(clave: str | None, rol: str) -> None:
    minimo = MINIMO_CLAVE.get(rol, max(MINIMO_CLAVE.values()))
    if len(clave or "") < minimo:
        quien = "un administrador" if rol == "admin" else "un cajero"
        raise ErrorValidacion(f"La contraseña de {quien} debe tener al menos {minimo} caracteres.")


def hay_usuarios(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] > 0


LARGO_USUARIO = 40
LARGO_NOMBRE = 80


def validar_nombre(nombre: str | None) -> str:
    """Nombre de la persona (como sale en la pantalla y en el historial), sin espacios de sobra."""
    nombre = " ".join((nombre or "").split())
    if not nombre:
        raise ErrorValidacion("Escriba el nombre de la persona.")
    if len(nombre) > LARGO_NOMBRE:
        raise ErrorValidacion(f"El nombre es muy largo (máximo {LARGO_NOMBRE} caracteres).")
    return nombre


def validar_usuario(usuario: str | None) -> str:
    """Usuario para entrar: una sola palabra, en minúsculas."""
    usuario = (usuario or "").strip().lower()
    if not usuario:
        raise ErrorValidacion("Escriba el usuario para entrar, por ejemplo «ana».")
    if any(c.isspace() for c in usuario):
        raise ErrorValidacion("El usuario para entrar no puede tener espacios. Use, por ejemplo, «ana.gomez».")
    if len(usuario) > LARGO_USUARIO:
        raise ErrorValidacion(f"El usuario es muy largo (máximo {LARGO_USUARIO} caracteres).")
    return usuario


def crear_usuario(conn: sqlite3.Connection, usuario: str, nombre: str, clave: str, rol: str = "cajero") -> int:
    usuario = validar_usuario(usuario)
    nombre = validar_nombre(nombre)
    if rol not in ROLES:
        raise ErrorValidacion("Rol no válido: elija administrador o cajero.")
    validar_clave(clave, rol)
    if conn.execute("SELECT 1 FROM usuarios WHERE usuario = ?", (usuario,)).fetchone():
        raise ErrorValidacion("Ese usuario ya existe.")
    return conn.execute(
        "INSERT INTO usuarios(usuario, nombre, clave_hash, rol) VALUES (?, ?, ?, ?)",
        (usuario, nombre, hash_clave(clave), rol),
    ).lastrowid


def autenticar(conn: sqlite3.Connection, usuario: str, clave: str) -> dict | None:
    u = fila(conn, "SELECT * FROM usuarios WHERE usuario = ? AND activo = 1", ((usuario or "").strip().lower(),))
    if u is None:
        verificar_clave(clave or "", _clave_de_mentira())   # mismo tiempo que con un usuario que si existe
        return None
    return u if verificar_clave(clave or "", u["clave_hash"]) else None


_FORMATO_MARCA = "%Y-%m-%d %H:%M:%S"


def anular_sesiones(conn: sqlite3.Connection, usuario_id: int) -> str:
    """Las sesiones abiertas de este usuario dejan de valer (ver web/deps.py).

    Devuelve la marca 'AAAA-MM-DD HH:MM:SS' (un segundo despues de ahora): una sesion que deba seguir abierta toma esa
    marca como su inicio. Cada marca es mayor que la anterior, aunque se anule dos veces en el mismo segundo o el reloj
    del PC se haya atrasado: asi una sesion que recibio la marca anterior tambien queda anulada.
    """
    marca = datetime.now().replace(microsecond=0) + timedelta(seconds=1)
    anterior = escalar(conn, "SELECT sesiones_desde FROM usuarios WHERE id = ?", (usuario_id,))
    if anterior:
        try:
            marca = max(marca, datetime.strptime(anterior, _FORMATO_MARCA) + timedelta(seconds=1))
        except ValueError:
            pass
    texto = marca.strftime(_FORMATO_MARCA)
    conn.execute("UPDATE usuarios SET sesiones_desde = ? WHERE id = ?", (texto, usuario_id))
    return texto


def cambiar_clave(conn: sqlite3.Connection, usuario_id: int, clave: str) -> str:
    """Pone la contrasena nueva y anula las sesiones abiertas del usuario. Devuelve la marca de anular_sesiones()."""
    rol = escalar(conn, "SELECT rol FROM usuarios WHERE id = ?", (usuario_id,))
    if rol is None:
        raise ErrorValidacion("El usuario no existe.")
    validar_clave(clave, rol)
    conn.execute("UPDATE usuarios SET clave_hash = ? WHERE id = ?", (hash_clave(clave), usuario_id))
    return anular_sesiones(conn, usuario_id)
