"""Conexion a SQLite, transacciones y actualizacion de la estructura de la base (migraciones).

- conectar(ruta): conexion con llaves foraneas, WAL y espera de hasta 15 s si otro esta escribiendo; trae la funcion
  SQL sin_tildes(texto) para buscar sin tildes ni mayusculas.
- transaccion(conn): bloque "revisar y escribir" que no se puede intercalar con otra escritura (SER-01, API-04).
- inicializar(ruta): crea o pone al dia la base. La linea base es app/schema.sql (version 1, ya no se cambia) y cada
  cambio posterior es un archivo de app/migraciones/ (ver como se agrega uno en app/migraciones/__init__.py).
"""
from __future__ import annotations

import os
import sqlite3
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator

from .config import APP_DIR, carpeta_de_copias
from .util import texto_comparable

# Nombre con que la tabla `migraciones` registra la linea base (app/schema.sql).
BASE = "m0001_base_v1"

SQL_TABLA_CONTROL = """CREATE TABLE IF NOT EXISTS migraciones (
  nombre TEXT NOT NULL PRIMARY KEY,
  aplicada_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
)"""

MENSAJE_OCUPADA = "El programa está ocupado guardando otra operación. Intente de nuevo en unos segundos."


class ErrorDeMigracion(Exception):
    """La base no se pudo crear o poner al dia. El mensaje ya esta redactado para la persona: digalo tal cual.

    `migracion`: nombre del cambio que fallo (si aplica). `copia`: ruta de la copia hecha antes de actualizar, o None.
    """

    def __init__(self, mensaje: str, *, migracion: str | None = None, copia: Path | None = None):
        super().__init__(mensaje)
        self.migracion = migracion
        self.copia = copia


class BaseOcupada(sqlite3.OperationalError):
    """Otra operacion tuvo la base ocupada mas tiempo del que se espera (busy_timeout). Responder 503 con str(e)."""


# Errores de SQLite que pueden salir al abrir el programa, en palabras de la persona (el texto original va al registro)
_ERRORES_DE_BASE = (
    ("file is not a database", "el archivo de la base de datos no es una base de datos o está dañado"),
    ("malformed", "la base de datos está dañada"),
    ("unable to open database file", "no se pudo abrir el archivo de la base de datos"),
    ("disk i/o error", "el disco no respondió al leer o guardar la base de datos"),
    ("database or disk is full", "el disco está lleno"),
    ("readonly database", "la base de datos está marcada como de solo lectura"),
    ("locked", "otro programa tiene la base de datos ocupada"),
    ("busy", "otro programa tiene la base de datos ocupada"),
)


def explicar_error(error: BaseException) -> str:
    """Frase corta en espanol para un error de SQLite («la base de datos está dañada»), sin el texto en ingles."""
    texto = str(error).lower()
    for clave, frase in _ERRORES_DE_BASE:
        if clave in texto:
            return frase
    return "la base de datos no respondió como se esperaba"


def conectar(db_path: Path | str) -> sqlite3.Connection:
    """Conexion con las opciones del programa y la funcion SQL sin_tildes(texto) (= util.texto_comparable:
    minusculas, sin tildes ni eñes; para buscar, SER-07)."""
    conn = sqlite3.connect(str(db_path), timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.create_function("sin_tildes", 1, texto_comparable, deterministic=True)
    return conn


# ---------------------------------------------------------------------------------------------------------------------
# Transacciones
# ---------------------------------------------------------------------------------------------------------------------
def _es_ocupada(e: sqlite3.OperationalError) -> bool:
    codigo = getattr(e, "sqlite_errorcode", None)
    return codigo in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or "locked" in str(e) or "busy" in str(e)


@contextmanager
def transaccion(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Bloque que revisa y escribe como una sola operacion.

        with db.transaccion(conn):
            if ya_existe(...):          # la revision queda DENTRO: nadie puede escribir entre revisar y guardar
                raise ...
            conn.execute("INSERT ...")

    - Abre BEGIN IMMEDIATE: toma el turno de escritura antes de la primera lectura. Si otra conexion (otra peticion,
      otro equipo) esta escribiendo, espera a que termine (busy_timeout de conectar, 15 s); si sigue ocupada, lanza
      BaseOcupada (subclase de sqlite3.OperationalError) con un mensaje para la persona.
    - Al salir sin error confirma (COMMIT); si hay un error, revierte todo (ROLLBACK) y deja pasar el error.
    - Si la conexion ya tiene una transaccion abierta, no abre otra: el bloque se integra a la existente y quien la
      abrio decide al final si confirma o revierte (si un error del bloque interno se captura afuera, lo que el bloque
      interno ya escribio sigue dentro de la transaccion externa).
    - Dentro del bloque no use `with conn:`, conn.commit() ni executescript(): cierran la transaccion antes de tiempo.
    """
    if conn.in_transaction:
        yield conn
        return
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as e:
        if _es_ocupada(e):
            raise BaseOcupada(MENSAJE_OCUPADA) from e
        raise
    try:
        yield conn
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    try:
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise


# ---------------------------------------------------------------------------------------------------------------------
# Creacion y actualizacion de la base
# ---------------------------------------------------------------------------------------------------------------------
def _tablas(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _aplicadas(conn: sqlite3.Connection) -> list[str]:
    if "migraciones" not in _tablas(conn):
        return []
    return [r[0] for r in conn.execute("SELECT nombre FROM migraciones ORDER BY nombre")]


def revisar_migraciones(conn: sqlite3.Connection) -> dict:
    """Estado de la base frente a este programa, sin cambiar nada.

    Devuelve {"aplicadas": [...], "pendientes": [...], "desconocidas": [...], "version": n}:
    - pendientes: cambios que este programa aplicaria al abrirla (la linea base BASE si la base no la tiene registrada);
    - desconocidas: cambios que tiene la base y este programa no conoce (la guardo una version mas reciente);
    - version: dato informativo, 1 + cambios aplicados (el mismo numero que config.schema_version).
    Sirve, por ejemplo, para revisar una copia de seguridad antes de restaurarla.
    """
    from . import migraciones

    conocidas = [m.nombre for m in migraciones.descubrir()]
    aplicadas = _aplicadas(conn)
    pendientes = ([] if BASE in aplicadas else [BASE]) + [n for n in conocidas if n not in aplicadas]
    desconocidas = [n for n in aplicadas if n != BASE and n not in conocidas]
    return {"aplicadas": aplicadas, "pendientes": pendientes, "desconocidas": desconocidas,
            "version": 1 + len([n for n in aplicadas if n != BASE])}


def version_esquema() -> int:
    """Version de la base que espera este programa: 1 (schema.sql) + cambios de app/migraciones/."""
    from . import migraciones

    return 1 + len(migraciones.descubrir())


def _tiene_movimientos(conn: sqlite3.Connection) -> bool:
    if "movimientos" not in _tablas(conn):
        return False
    return bool(conn.execute("SELECT EXISTS (SELECT 1 FROM movimientos)").fetchone()[0])


def _copia_antes_de_actualizar(conn: sqlite3.Connection, carpeta: Path) -> Path:
    """Copia completa de la base con la API de respaldo de SQLite, en <carpeta>/contabilidad_..._antes-de-actualizar.db."""
    temporal: Path | None = None        # .tmp reservado por esta llamada (solo ese se borra si algo falla)
    try:
        carpeta.mkdir(parents=True, exist_ok=True)
        marca = time.strftime("%Y%m%d_%H%M%S")
        n = 1
        while True:
            # El nombre se reserva creando el .tmp de forma exclusiva: dos aperturas a la vez no chocan
            destino = carpeta / f"contabilidad_{marca}_antes-de-actualizar{'' if n == 1 else f'_{n}'}.db"
            reserva = destino.with_name(destino.name + ".tmp")
            if not destino.exists():
                try:
                    os.close(os.open(reserva, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                    temporal = reserva
                    break
                except FileExistsError:
                    pass
            n += 1
        copia = sqlite3.connect(str(temporal))
        try:
            conn.backup(copia)
            copia.execute("PRAGMA journal_mode = DELETE")      # un solo archivo, sin -wal al lado
            revision = copia.execute("PRAGMA quick_check").fetchone()[0]
        finally:
            copia.close()
        if revision != "ok":
            raise sqlite3.DatabaseError(f"la copia no pasó la revisión de SQLite ({revision})")
        os.replace(temporal, destino)
        return destino
    except (OSError, sqlite3.Error) as e:
        if temporal is not None:
            try:
                temporal.unlink(missing_ok=True)
            except OSError:
                pass
        raise ErrorDeMigracion(
            "Esta versión del programa necesita actualizar la base de datos, pero antes no se pudo guardar la copia de "
            f"seguridad en la carpeta «{carpeta}». Por seguridad no se cambió nada: la base de datos sigue como estaba. "
            "Revise que haya espacio en el disco y que esa carpeta se pueda modificar, y abra el programa otra vez. "
            f"Detalle para soporte: {type(e).__name__}: {e}") from e


def _anotar_version(conn: sqlite3.Connection) -> None:
    """config.schema_version = 1 + cambios aplicados (dato informativo). Solo escribe si cambia."""
    if "config" not in _tablas(conn):
        return
    version = str(1 + conn.execute("SELECT COUNT(*) FROM migraciones WHERE nombre <> ?", (BASE,)).fetchone()[0])
    if get_config(conn, "schema_version") != version:
        set_config(conn, "schema_version", version)


def _violaciones_llaves(conn: sqlite3.Connection) -> Counter:
    """Referencias rotas entre tablas, contadas por (tabla, tabla referida, llave)."""
    return Counter((r[0], r[2], r[3]) for r in conn.execute("PRAGMA foreign_key_check"))


def _mensaje_fallo(nombre: str, error: BaseException, copia: Path | None) -> str:
    if copia:
        respaldo = f"Antes de intentarlo se guardó una copia de seguridad en «{copia}»."
    else:
        respaldo = "No hizo falta copia de seguridad porque la base aún no tenía movimientos."
    return (f"No se pudo actualizar la base de datos para esta versión del programa: falló el cambio «{nombre}». "
            "La base de datos quedó como estaba antes de ese cambio; no se perdió ni se modificó información. "
            f"{respaldo} Cierre el programa y pida ayuda a quien le da soporte técnico, con este mensaje. "
            f"Detalle para soporte: {type(error).__name__}: {error}")


def _ejecutar_migracion(conn: sqlite3.Connection, nombre: str, pasos: Iterable, copia: Path | None) -> bool:
    """Aplica un cambio en su propia transaccion y lo registra. False si ya estaba aplicado (p. ej. por otro proceso).

    Las llaves foraneas se apagan mientras dura (procedimiento recomendado por SQLite para cambiar tablas: asi un
    DROP TABLE no borra en cascada) y al final se exige que el cambio no haya dejado referencias rotas nuevas.
    """
    from .migraciones import aplicar_paso

    if conn.in_transaction:
        conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as e:
            if not _es_ocupada(e):
                raise ErrorDeMigracion(_mensaje_fallo(nombre, e, copia), migracion=nombre, copia=copia) from e
            raise ErrorDeMigracion(
                "No se pudo actualizar la base de datos porque otro programa o computador la está usando. Cierre las "
                "otras ventanas del programa y ábralo de nuevo. No se cambió nada. "
                f"Detalle para soporte: {type(e).__name__}: {e}", migracion=nombre, copia=copia) from e
        try:
            conn.execute(SQL_TABLA_CONTROL)
            if conn.execute("SELECT 1 FROM migraciones WHERE nombre = ?", (nombre,)).fetchone():
                conn.commit()
                return False
            antes = _violaciones_llaves(conn)
            for paso in pasos:
                aplicar_paso(conn, paso)
                if not conn.in_transaction:
                    raise RuntimeError("un paso cerró la transacción (no use commit, `with conn:` ni executescript "
                                       "dentro de una migración)")
            nuevas = _violaciones_llaves(conn) - antes
            if nuevas:
                (tabla, referida, _), cantidad = next(iter(nuevas.items()))
                raise RuntimeError(f"el cambio deja {sum(nuevas.values())} referencias rotas entre tablas "
                                   f"(por ejemplo, {cantidad} en «{tabla}» hacia «{referida}»)")
            conn.execute("INSERT INTO migraciones(nombre) VALUES (?)", (nombre,))
            _anotar_version(conn)
            conn.commit()
            return True
        except Exception as e:
            if conn.in_transaction:
                conn.rollback()
            raise ErrorDeMigracion(_mensaje_fallo(nombre, e, copia), migracion=nombre, copia=copia) from e
        except BaseException:
            if conn.in_transaction:
                conn.rollback()
            raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def inicializar(db_path: Path | str, carpeta_respaldos: Path | str | None = None) -> None:
    """Crea la base si no existe o la pone al dia con esta version del programa.

    1. Si la base ya tiene cambios que este programa no conoce (la guardo una version mas reciente): ErrorDeMigracion,
       sin tocar nada.
    2. Si hay cambios pendientes y la base tiene movimientos: copia de seguridad con la API de respaldo de SQLite en
       <carpeta_respaldos> (por defecto la carpeta de las copias junto a la base: config.carpeta_de_copias), con
       «antes-de-actualizar» en el nombre.
    3. Linea base: si la base no la tiene registrada (base nueva, o una base de antes de las migraciones), se aplica
       app/schema.sql (todo es IF NOT EXISTS) y se registra como BASE en la tabla de control `migraciones`.
    4. Cada cambio pendiente de app/migraciones/, en orden de NOMBRE, en su propia transaccion (BEGIN IMMEDIATE ...
       COMMIT; ROLLBACK si falla, con ErrorDeMigracion que dice que paso, que la base quedo como estaba y donde esta
       la copia), y se registra en `migraciones`; en la misma transaccion se anota config.schema_version (dato
       informativo: 1 + cambios aplicados).
    5. Datos de fabrica (seed.sembrar).
    Si no hay nada que hacer no escribe nada.
    """
    from . import migraciones
    from .seed import sembrar

    db_path = Path(db_path)
    respaldos = Path(carpeta_respaldos) if carpeta_respaldos else carpeta_de_copias(db_path.parent)
    lista = migraciones.descubrir()
    conn = conectar(db_path)
    try:
        conocidas = {m.nombre for m in lista}
        aplicadas = set(_aplicadas(conn))
        desconocidas = sorted(n for n in aplicadas if n != BASE and n not in conocidas)
        if desconocidas:
            raise ErrorDeMigracion(
                "Estos datos fueron actualizados por una versión más reciente del programa (tienen cambios que esta "
                f"versión no conoce: {', '.join(desconocidas)}). Ábralos con la versión más reciente del programa. "
                "No se cambió nada en la base de datos.")
        pendientes = [m for m in lista if m.nombre not in aplicadas]
        copia = None
        if (BASE not in aplicadas or pendientes) and _tiene_movimientos(conn):
            copia = _copia_antes_de_actualizar(conn, respaldos)
        if BASE not in aplicadas:
            esquema = (APP_DIR / "schema.sql").read_text(encoding="utf-8")
            _ejecutar_migracion(conn, BASE, [esquema], copia)
        for m in pendientes:
            _ejecutar_migracion(conn, m.nombre, m.pasos, copia)
        with transaccion(conn):
            sembrar(conn)
            _anotar_version(conn)
    finally:
        conn.close()


# ---------------------------------------------------------------------------------------------------------------------
# Consultas de uso comun
# ---------------------------------------------------------------------------------------------------------------------
def get_config(conn: sqlite3.Connection, clave: str, defecto: str | None = None) -> str | None:
    row = conn.execute("SELECT valor FROM config WHERE clave = ?", (clave,)).fetchone()
    return row["valor"] if row and row["valor"] is not None else defecto


def set_config(conn: sqlite3.Connection, clave: str, valor: str | None) -> None:
    conn.execute(
        "INSERT INTO config(clave, valor) VALUES(?, ?) ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor",
        (clave, valor),
    )


def _params(params: Iterable[Any] | dict) -> tuple | dict:
    return params if isinstance(params, dict) else tuple(params)


def filas(conn: sqlite3.Connection, sql: str, params: Iterable[Any] | dict = ()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, _params(params)).fetchall()]


def fila(conn: sqlite3.Connection, sql: str, params: Iterable[Any] | dict = ()) -> dict | None:
    r = conn.execute(sql, _params(params)).fetchone()
    return dict(r) if r else None


def escalar(conn: sqlite3.Connection, sql: str, params: Iterable[Any] | dict = (), defecto: Any = None) -> Any:
    r = conn.execute(sql, _params(params)).fetchone()
    if r is None or r[0] is None:
        return defecto
    return r[0]


def bitacora(conn: sqlite3.Connection, usuario_id: int | None, accion: str, entidad: str | None = None,
             entidad_id: int | None = None, detalle: str | None = None) -> None:
    conn.execute(
        "INSERT INTO bitacora(usuario_id, accion, entidad, entidad_id, detalle) VALUES (?, ?, ?, ?, ?)",
        (usuario_id, accion, entidad, entidad_id, detalle),
    )
