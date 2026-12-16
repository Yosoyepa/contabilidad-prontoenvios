"""Cambios de la estructura de la base de datos (migraciones), identificados por nombre.

COMO FUNCIONA
- app/schema.sql es la linea base (version 1) y YA NO SE CAMBIA: nada nuevo se le agrega. En la tabla de control
  `migraciones(nombre, aplicada_en)` queda registrada como "m0001_base_v1".
- Cada cambio posterior es un archivo de este paquete llamado mNNNN_descripcion.py. db.inicializar(), al abrir el
  programa, aplica los que la base no tenga, en orden de NOMBRE, cada uno en su propia transaccion: o se aplica
  completo y queda registrado, o no queda nada de el (y el programa no abre, con un mensaje claro). Antes de aplicar
  cambios a una base con movimientos se guarda una copia "..._antes-de-actualizar.db" en la carpeta de las copias
  (datos/copias; en datos de una version anterior, datos/respaldos).
- Como cada cambio se reconoce por su nombre y no por un numero de version, varias personas pueden agregar cambios a
  la vez, cada una en su propio archivo, sin tocar una lista central. Si dos eligen el mismo numero no pasa nada:
  el nombre completo los distingue y se aplican en orden alfabetico.
- config.schema_version queda solo como dato informativo (1 + cambios aplicados).

COMO AGREGAR UNA MIGRACION
1. Cree app/migraciones/mNNNN_descripcion.py: NNNN es el numero siguiente al mas alto que vea (cuatro cifras) y la
   descripcion va en minusculas, sin tildes, con guion bajo. Ejemplo: m0003_conciliacion_observaciones.py.
2. Dentro defina:
       \"\"\"Una linea que diga que cambia y para que (F05, SER-01...).\"\"\"
       NOMBRE = "m0003_conciliacion_observaciones"     # igual al nombre del archivo, sin .py
       PASOS = [
           "ALTER TABLE conciliaciones ADD COLUMN revisada_motivo TEXT",   # texto: una o varias sentencias con ';'
           llenar_motivos,                                                 # o una funcion aplicar(conn)
       ]
   Un paso de texto puede traer varias sentencias separadas por ';' (tambien CREATE TRIGGER ... END;). Un paso
   funcion recibe la conexion (filas como sqlite3.Row) y hace lo que necesite con conn.execute(...) y
   conn.executemany(...).
3. Use las ayudas de este modulo para que el cambio no falle si una parte ya existe: agregar_columna(conn, tabla,
   columna, definicion), columnas(conn, tabla), existe_tabla(conn, tabla); y CREATE TABLE/INDEX/TRIGGER IF NOT EXISTS.
4. Agregue una prueba en tests/test_migraciones.py (al menos: base nueva y base de la version anterior con datos).

REGLAS
- Nunca cambie el NOMBRE ni el contenido de una migracion que ya se entrego: las bases que la tienen no la vuelven a
  aplicar. Si hay que corregir algo, haga otra migracion.
- Dentro de un paso no use conn.commit(), conn.rollback(), `with conn:`, conn.executescript() ni sentencias BEGIN,
  COMMIT o ROLLBACK: cerrarian la transaccion antes de tiempo. El paso funcion recibe una ConexionDeMigracion que no
  los permite: la migracion falla sin cambiar nada.
- Las llaves foraneas estan apagadas mientras corre la migracion (asi un DROP TABLE no borra en cascada) y al final se
  exige que el cambio no haya dejado referencias rotas. Para cambiar una columna o una restriccion de una tabla que
  ya existe use el procedimiento de SQLite: CREATE TABLE nueva; INSERT INTO nueva SELECT ...; DROP TABLE vieja;
  ALTER TABLE nueva RENAME TO vieja; y vuelva a crear sus indices y disparadores.
- Datos de fabrica (categorias, reglas, cuentas): agreguelos en app/seed.py para las bases nuevas y, para las que ya
  existen, en una migracion que no haga nada si la tabla esta vacia (en una base nueva sembrar() corre despues de las
  migraciones y crea todo). Ejemplo: categorias_de_fabrica en m0002_base_v2.py.
- Claves nuevas de config: no van en migraciones; se declaran en app/claves_config.py con su valor por defecto.
- Un paso no debe depender de codigo que cambie con el tiempo (servicios, seed.py): escriba en la migracion los datos
  tal como deben quedar en ese momento.
"""
from __future__ import annotations

import importlib
import pkgutil
import re
import sqlite3
from dataclasses import dataclass
from typing import Callable, Union

Paso = Union[str, Callable[[sqlite3.Connection], object]]

PATRON_NOMBRE = re.compile(r"m[0-9]{4}_[a-z0-9_]+")
_IDENTIFICADOR = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class Migracion:
    nombre: str
    pasos: tuple
    descripcion: str = ""


def _revisar_modulo(archivo: str, modulo) -> Migracion:
    """Valida NOMBRE y PASOS de un modulo de migracion; ErrorDeMigracion si estan mal escritos."""
    from ..db import BASE, ErrorDeMigracion

    nombre = getattr(modulo, "NOMBRE", None)
    pasos = getattr(modulo, "PASOS", None)
    problema = None
    if not isinstance(nombre, str) or not PATRON_NOMBRE.fullmatch(nombre):
        problema = "NOMBRE debe ser un texto como «m0003_descripcion» (minúsculas, cifras y guion bajo)"
    elif nombre == BASE:
        problema = f"el nombre «{BASE}» está reservado para la línea base (schema.sql)"
    elif not isinstance(pasos, (list, tuple)) or not pasos:
        problema = "PASOS debe ser una lista con al menos un paso"
    elif any(not (isinstance(p, str) or callable(p)) for p in pasos):
        problema = "cada paso debe ser un texto SQL o una función aplicar(conn)"
    if problema:
        raise ErrorDeMigracion(f"El programa está incompleto o dañado: el cambio de la base de datos «{archivo}» está "
                               f"mal escrito ({problema}).")
    doc = (getattr(modulo, "__doc__", None) or "").strip()
    return Migracion(nombre=nombre, pasos=tuple(pasos), descripcion=doc.splitlines()[0] if doc else "")


def descubrir() -> list[Migracion]:
    """Todas las migraciones de este paquete (archivos mNNNN_*.py), ordenadas por NOMBRE."""
    from ..db import ErrorDeMigracion

    encontradas: dict[str, Migracion] = {}
    for info in pkgutil.iter_modules(__path__):
        if not PATRON_NOMBRE.fullmatch(info.name):
            continue
        try:
            modulo = importlib.import_module(f"{__name__}.{info.name}")
        except Exception as e:
            raise ErrorDeMigracion(f"El programa está incompleto o dañado: no se pudo cargar el cambio de la base de "
                                   f"datos «{info.name}». Detalle para soporte: {type(e).__name__}: {e}") from e
        m = _revisar_modulo(info.name, modulo)
        if m.nombre in encontradas:
            raise ErrorDeMigracion(f"El programa está incompleto o dañado: dos cambios de la base de datos usan el "
                                   f"mismo NOMBRE «{m.nombre}».")
        encontradas[m.nombre] = m
    return [encontradas[n] for n in sorted(encontradas)]


def _tiene_codigo(texto: str) -> bool:
    sin_comentarios = re.sub(r"--[^\n]*|/\*.*?\*/", " ", texto, flags=re.S)
    return bool(sin_comentarios.replace(";", " ").strip())


def dividir_sql(texto: str) -> list[str]:
    """Separa un texto SQL en sentencias completas (respeta ';' dentro de textos, comentarios y CREATE TRIGGER)."""
    sentencias: list[str] = []
    partes = texto.split(";")
    actual = ""
    for i, parte in enumerate(partes):
        ultima = i == len(partes) - 1
        actual += parte if ultima else parte + ";"
        if not ultima and sqlite3.complete_statement(actual):
            if _tiene_codigo(actual):
                sentencias.append(actual.strip())
            actual = ""
    if _tiene_codigo(actual):
        sentencias.append(actual.strip())      # ultima sentencia sin ';' (si esta incompleta, SQLite dara el error)
    return sentencias


# Sentencias que abririan, confirmarian o desharian la transaccion de la migracion (ROLLBACK TO un SAVEPOINT si vale)
_CONTROL_TRANSACCION = re.compile(
    r"(?:\s+|--[^\n]*(?:\n|$)|/\*.*?\*/)*(BEGIN|COMMIT|END|ROLLBACK(?!\s+(?:TRANSACTION\s+)?TO\b)|VACUUM)\b",
    re.I | re.S)


def _revisar_sentencia(sql) -> None:
    m = _CONTROL_TRANSACCION.match(sql) if isinstance(sql, str) else None
    if m:
        raise RuntimeError(f"un paso usa «{m.group(1).upper()}»: dentro de una migración no se abre, confirma ni "
                           "deshace la transacción (cada migración ya corre en la suya)")


class ConexionDeMigracion:
    """Lo que recibe un paso funcion: la conexion de la migracion, sin lo que cerraria su transaccion.

    Funciona como la conexion normal (execute, executemany, in_transaction, total_changes...), pero commit(),
    rollback(), executescript(), close(), backup(), `with conn:` y las sentencias BEGIN/COMMIT/END/ROLLBACK lanzan
    RuntimeError: asi un paso mal escrito no puede dejar la base a medio cambiar.
    """

    __slots__ = ("_conn",)
    _PROHIBIDOS = frozenset({"commit", "rollback", "executescript", "close", "backup", "cursor"})

    def __init__(self, conn: sqlite3.Connection):
        object.__setattr__(self, "_conn", conn)

    def __getattr__(self, nombre: str):
        if nombre in self._PROHIBIDOS:
            raise RuntimeError(f"un paso usa conn.{nombre}(): dentro de una migración no se confirma ni se deshace "
                               "la transacción (cada migración ya corre en la suya); use conn.execute")
        return getattr(self._conn, nombre)

    def __setattr__(self, nombre: str, valor) -> None:
        raise RuntimeError(f"un paso intenta cambiar conn.{nombre}: dentro de una migración no se cambia la conexión")

    def __enter__(self):
        raise RuntimeError("un paso usa `with conn:`, que confirma la transacción antes de tiempo")

    def __exit__(self, *_):
        return False

    def execute(self, sql, parametros=()):
        _revisar_sentencia(sql)
        return self._conn.execute(sql, parametros)

    def executemany(self, sql, parametros):
        _revisar_sentencia(sql)
        return self._conn.executemany(sql, parametros)


def aplicar_paso(conn: sqlite3.Connection, paso: Paso) -> None:
    """Ejecuta un paso dentro de la transaccion abierta: texto SQL (sentencia por sentencia) o funcion aplicar(conn),
    que recibe una ConexionDeMigracion."""
    if isinstance(paso, str):
        for sentencia in dividir_sql(paso):
            _revisar_sentencia(sentencia)
            conn.execute(sentencia)
    elif callable(paso):
        paso(conn if isinstance(conn, ConexionDeMigracion) else ConexionDeMigracion(conn))
    else:
        raise TypeError(f"Paso de migración no válido: {paso!r}")


# ---------------------------------------------------------------------------------------------------------------------
# Ayudas para escribir migraciones que no fallen si una parte ya existe
# ---------------------------------------------------------------------------------------------------------------------
def _identificador(nombre: str) -> str:
    if not _IDENTIFICADOR.fullmatch(nombre or ""):
        raise ValueError(f"Nombre de tabla o columna no válido: {nombre!r}")
    return nombre


def existe_tabla(conn: sqlite3.Connection, tabla: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (tabla,)).fetchone() is not None


def columnas(conn: sqlite3.Connection, tabla: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({_identificador(tabla)})")}


def agregar_columna(conn: sqlite3.Connection, tabla: str, columna: str, definicion: str) -> bool:
    """ALTER TABLE tabla ADD COLUMN columna definicion, solo si la columna no existe. True si la agrego.

    Recuerde las condiciones de SQLite para ADD COLUMN: sin PRIMARY KEY ni UNIQUE (use un indice unico aparte), y si
    lleva REFERENCES su valor por defecto debe ser NULL.
    """
    if columna in columnas(conn, tabla):
        return False
    conn.execute(f"ALTER TABLE {_identificador(tabla)} ADD COLUMN {_identificador(columna)} {definicion}")
    return True
