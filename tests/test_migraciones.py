"""Pruebas de la capa de datos: migraciones por nombre (db.inicializar), copia «antes-de-actualizar», fechas
protegidas en la base, db.transaccion y claves nuevas de configuracion (app/claves_config.py).

La base "v1" se crea como la creaba la version anterior del programa: SCHEMA_V1 (copia textual de app/schema.sql de
esa version, la linea base) con executescript, su semilla y datos de uso.
"""
from __future__ import annotations

import re
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import claves_config, db, migraciones
from app.config import APP_DIR, Settings
from app.migraciones import ConexionDeMigracion, Migracion, dividir_sql
from app.services import abonos
from app.util import ErrorValidacion

# ---------------------------------------------------------------------------------------------------------------------
# Base de la version anterior (v1)
# ---------------------------------------------------------------------------------------------------------------------
SCHEMA_V1 = """-- Esquema de la base de datos (SQLite). Valores de dinero en pesos enteros (COP).
-- Fechas como texto ISO: 'YYYY-MM-DD'; fecha y hora 'YYYY-MM-DD HH:MM:SS'.

CREATE TABLE IF NOT EXISTS config (
  clave TEXT PRIMARY KEY,
  valor TEXT
);

CREATE TABLE IF NOT EXISTS usuarios (
  id INTEGER PRIMARY KEY,
  usuario TEXT NOT NULL UNIQUE COLLATE NOCASE,
  nombre TEXT NOT NULL,
  clave_hash TEXT NOT NULL,
  rol TEXT NOT NULL DEFAULT 'cajero' CHECK (rol IN ('admin', 'cajero')),
  activo INTEGER NOT NULL DEFAULT 1,
  creado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Donde esta el dinero: caja (efectivo), Nequi 1, Nequi 2, bancos...
CREATE TABLE IF NOT EXISTS cuentas (
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL UNIQUE,
  tipo TEXT NOT NULL CHECK (tipo IN ('efectivo', 'digital', 'banco')),
  clave TEXT UNIQUE,            -- clave logica usada por el importador: efectivo, nequi1, nequi2, banco
  atajo TEXT,                   -- tecla rapida en la caja (F1..F8)
  activa INTEGER NOT NULL DEFAULT 1,
  orden INTEGER NOT NULL DEFAULT 0,
  saldo_inicial INTEGER NOT NULL DEFAULT 0,
  fecha_saldo_inicial TEXT
);

CREATE TABLE IF NOT EXISTS categorias (
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL,
  tipo TEXT NOT NULL CHECK (tipo IN ('ingreso', 'egreso')),
  clave TEXT UNIQUE,            -- clave estable para el codigo: envios, recaudo, otros_ingresos, otros_gastos...
  activa INTEGER NOT NULL DEFAULT 1,
  UNIQUE (nombre, tipo)
);

-- Categorizacion automatica por palabras clave (texto sin tildes y en minusculas)
CREATE TABLE IF NOT EXISTS reglas (
  id INTEGER PRIMARY KEY,
  patron TEXT NOT NULL,
  categoria_id INTEGER NOT NULL REFERENCES categorias(id) ON DELETE CASCADE,
  prioridad INTEGER NOT NULL DEFAULT 100
);

-- Clientes, proveedores, empleados
CREATE TABLE IF NOT EXISTS terceros (
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL,
  nombre_norm TEXT NOT NULL UNIQUE,
  tipo TEXT NOT NULL DEFAULT 'cliente' CHECK (tipo IN ('cliente', 'proveedor', 'empleado', 'otro')),
  documento TEXT,
  telefono TEXT,
  correo TEXT,
  direccion TEXT,
  notas TEXT,
  creado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS importaciones (
  id INTEGER PRIMARY KEY,
  archivo TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  plantilla TEXT NOT NULL,      -- caja_diaria | mensual | reporte_plataforma
  opciones TEXT,                -- JSON
  resumen TEXT,                 -- JSON
  creado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  creado_por INTEGER REFERENCES usuarios(id),
  deshecha INTEGER NOT NULL DEFAULT 0
);

-- Todo movimiento de dinero. Una venta a credito (es_credito=1) aun no es dinero:
-- no tiene cuenta hasta que se cobra; el cobro es otro movimiento (categoria recaudo)
-- y la venta queda enlazada en pagado_con_id.
CREATE TABLE IF NOT EXISTS movimientos (
  id INTEGER PRIMARY KEY,
  fecha TEXT NOT NULL,
  tipo TEXT NOT NULL CHECK (tipo IN ('ingreso', 'egreso', 'transferencia')),
  cuenta_id INTEGER REFERENCES cuentas(id),
  cuenta_destino_id INTEGER REFERENCES cuentas(id),
  categoria_id INTEGER REFERENCES categorias(id),
  valor INTEGER NOT NULL CHECK (valor >= 0),
  es_credito INTEGER NOT NULL DEFAULT 0,
  pagado_con_id INTEGER REFERENCES movimientos(id) ON DELETE SET NULL,
  cobrado_en TEXT,                         -- fecha en que se cobro (o se dio por saldado) el credito
  guia TEXT,
  orden TEXT,
  comprobante TEXT,
  tercero_id INTEGER REFERENCES terceros(id),
  destino TEXT,
  destinatario TEXT,
  descripcion TEXT,
  origen TEXT NOT NULL DEFAULT 'manual',   -- manual | escaner | reporte | importacion | cobro | cierre
  importacion_id INTEGER REFERENCES importaciones(id) ON DELETE CASCADE,
  ref_origen TEXT,                         -- hoja!celda del Excel de donde vino
  anulado INTEGER NOT NULL DEFAULT 0,
  motivo_anulacion TEXT,
  creado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  creado_por INTEGER REFERENCES usuarios(id),
  modificado_en TEXT,
  CHECK (tipo <> 'transferencia' OR (cuenta_id IS NOT NULL AND cuenta_destino_id IS NOT NULL AND cuenta_id <> cuenta_destino_id)),
  CHECK (es_credito = 1 OR cuenta_id IS NOT NULL),
  CHECK (es_credito = 0 OR tipo = 'ingreso')
);
CREATE INDEX IF NOT EXISTS ix_mov_fecha ON movimientos(fecha);
CREATE INDEX IF NOT EXISTS ix_mov_guia ON movimientos(guia);
CREATE INDEX IF NOT EXISTS ix_mov_tercero ON movimientos(tercero_id);
CREATE INDEX IF NOT EXISTS ix_mov_importacion ON movimientos(importacion_id);
CREATE INDEX IF NOT EXISTS ix_mov_credito ON movimientos(es_credito, pagado_con_id);
-- pagado_con_id referencia a movimientos: sin este indice cada DELETE recorre toda la tabla
CREATE INDEX IF NOT EXISTS ix_mov_pagado ON movimientos(pagado_con_id);

-- Apertura y cierre (cuadre) de caja por dia
CREATE TABLE IF NOT EXISTS cierres (
  fecha TEXT PRIMARY KEY,
  base_inicial INTEGER NOT NULL DEFAULT 0,
  conteo TEXT,                  -- JSON {"100000": 3, "50000": 2, ..., "monedas": 4500}
  efectivo_contado INTEGER,
  efectivo_esperado INTEGER,
  diferencia INTEGER,
  entrega_cierre INTEGER NOT NULL DEFAULT 0,
  queda_en_caja INTEGER,
  observaciones TEXT,
  cerrado INTEGER NOT NULL DEFAULT 0,
  cerrado_por INTEGER REFERENCES usuarios(id),
  cerrado_en TEXT,
  importacion_id INTEGER REFERENCES importaciones(id) ON DELETE CASCADE
);

-- Control de duplicados al importar libros: un bloque (dia + fuente) solo una vez
CREATE TABLE IF NOT EXISTS dias_importados (
  fecha TEXT NOT NULL,
  fuente TEXT NOT NULL,         -- caja_diaria | mensual_dia | mensual_bancos | mensual_cartera | mensual_resumen
  huella TEXT NOT NULL,
  hoja TEXT,
  importacion_id INTEGER NOT NULL REFERENCES importaciones(id) ON DELETE CASCADE,
  PRIMARY KEY (fecha, fuente)
);

-- Catalogo de guias tomado de los reportes de la plataforma (Certipostal)
CREATE TABLE IF NOT EXISTS guias_plataforma (
  guia TEXT PRIMARY KEY,
  fecha TEXT,
  hora TEXT,
  origen TEXT,
  destino TEXT,
  valor INTEGER,
  remitente TEXT,
  remitente_doc TEXT,
  remitente_tel TEXT,
  destinatario TEXT,
  direccion TEXT,
  estado TEXT,
  tipo_servicio TEXT,
  codigo_impresion TEXT,
  orden TEXT,
  forma_pago TEXT,
  importacion_id INTEGER REFERENCES importaciones(id) ON DELETE SET NULL,
  actualizado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS ix_gp_codigo ON guias_plataforma(codigo_impresion);

-- Fotos y documentos escaneados (soportes)
CREATE TABLE IF NOT EXISTS adjuntos (
  id INTEGER PRIMARY KEY,
  movimiento_id INTEGER REFERENCES movimientos(id) ON DELETE CASCADE,
  fecha TEXT,                   -- soporte del dia (p. ej. planilla de cierre firmada)
  tercero_id INTEGER REFERENCES terceros(id) ON DELETE CASCADE,
  nombre TEXT NOT NULL,
  ruta TEXT NOT NULL,           -- relativa a la carpeta de adjuntos
  tipo_mime TEXT,
  tamano INTEGER,
  sha256 TEXT,
  descripcion TEXT,
  creado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  creado_por INTEGER REFERENCES usuarios(id)
);
CREATE INDEX IF NOT EXISTS ix_adj_mov ON adjuntos(movimiento_id);
CREATE INDEX IF NOT EXISTS ix_adj_fecha ON adjuntos(fecha);

-- Bitacora de cambios (quien hizo que y cuando)
CREATE TABLE IF NOT EXISTS bitacora (
  id INTEGER PRIMARY KEY,
  fecha_hora TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  usuario_id INTEGER REFERENCES usuarios(id),
  accion TEXT NOT NULL,
  entidad TEXT,
  entidad_id INTEGER,
  detalle TEXT
);
"""

# Semilla de la version anterior (recortada en categorias y reglas)
CONFIG_V1 = {
    "nombre_negocio": "Prontoenvíos",
    "descripcion_negocio": "Correo certificado · Punto Certipostal",
    "nit": "",
    "ciudad": "Pasto, Nariño",
    "denominaciones": "[100000, 50000, 20000, 10000, 5000, 2000, 1000, 500, 200, 100, 50]",
    "carpeta_escaneos": "",
    "respaldo_automatico": "si",
    "schema_version": "1",
}
CUENTAS_V1 = [(1, "Efectivo (caja)", "efectivo", "efectivo", "F1", 1), (2, "Nequi 1", "digital", "nequi1", "F2", 2),
              (3, "Nequi 2", "digital", "nequi2", "F3", 3), (4, "Banco Caja Social", "banco", "banco", None, 4)]
PRESTAMOS_V1 = "Préstamos (dinero prestado o devuelto)"
CATEGORIAS_V1 = [
    # clave, nombre, tipo, prioridad, patrones
    ("envios", "Envíos y guías", "ingreso", 100, ()),
    ("recaudo", "Recaudo de cartera (pago de créditos)", "ingreso", 10, ("pago credito*", "abono*")),
    ("otros_ingresos", "Otros ingresos", "ingreso", 100, ()),
    ("transporte", "Transporte y mensajería", "egreso", 40, ("taxi*", "pasaje*")),
    ("prestamos", PRESTAMOS_V1, "egreso", 15, ("prestamo*", "presto", "prestado*")),
    ("servicios_publicos", "Servicios públicos e internet", "egreso", 10, ("internet*", "luz")),
    ("otros_gastos", "Otros gastos", "egreso", 100, ()),
]

M0002 = "m0002_base_v2"
TABLAS_NUEVAS = {"migraciones", "gastos_fijos", "conciliaciones", "conciliacion_guias", "verificaciones_saldo",
                 "meses_cerrados"}
COLUMNAS_NUEVAS = {"movimientos": {"saldado_lote", "gasto_fijo_id", "token_envio"},
                   "usuarios": {"sesiones_desde"},
                   "adjuntos": {"borrado_en", "borrado_por"}}
INDICES_NUEVOS = {"ix_bitacora_entidad", "ix_bitacora_fecha", "ix_mov_saldado_lote", "ix_mov_gasto_fijo",
                  "ux_mov_token_envio", "ix_mov_comprobante", "ix_adj_tercero", "ix_concguia_guia", "ix_verif_cuenta"}
DISPARADORES_NUEVOS = {"tr_movimientos_fecha_valida", "tr_movimientos_fecha_valida_cambio", "tr_cierres_fecha_valida",
                       "tr_cierres_fecha_valida_cambio"}


def crear_base_v1(ruta: Path, *, con_datos: bool = True, prestamos: str | None = PRESTAMOS_V1,
                  corresponsales: str | None = None) -> Path:
    """Base como la dejaba la version anterior del programa.

    prestamos: nombre de esa categoria (None = la base no la tiene, como las creadas con la semilla mas antigua).
    corresponsales: si se da, la persona ya habia creado (sin clave) una categoria de gasto con ese nombre.
    """
    conn = sqlite3.connect(str(ruta))
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA_V1)
        with conn:
            conn.executemany("INSERT INTO config(clave, valor) VALUES (?, ?)", CONFIG_V1.items())
            conn.executemany("INSERT INTO cuentas(id, nombre, tipo, clave, atajo, orden) VALUES (?, ?, ?, ?, ?, ?)",
                             CUENTAS_V1)
            for clave, nombre, tipo, prioridad, patrones in CATEGORIAS_V1:
                if clave == "prestamos":
                    if prestamos is None:
                        continue
                    nombre = prestamos
                cat = conn.execute("INSERT INTO categorias(clave, nombre, tipo) VALUES (?, ?, ?)",
                                   (clave, nombre, tipo)).lastrowid
                conn.executemany("INSERT INTO reglas(patron, categoria_id, prioridad) VALUES (?, ?, ?)",
                                 [(p, cat, prioridad) for p in patrones])
            if corresponsales:
                conn.execute("INSERT INTO categorias(nombre, tipo) VALUES (?, 'egreso')", (corresponsales,))
            if con_datos:
                _datos_de_uso(conn)
    finally:
        conn.close()
    return ruta


def _datos_de_uso(conn: sqlite3.Connection) -> None:
    cat = dict(conn.execute("SELECT clave, id FROM categorias WHERE clave IS NOT NULL").fetchall())
    conn.execute("INSERT INTO usuarios(id, usuario, nombre, clave_hash, rol) VALUES "
                 "(1, 'admin', 'Administradora', 'x', 'admin'), (2, 'caja', 'Cajero', 'x', 'cajero')")
    conn.execute("INSERT INTO terceros(id, nombre, nombre_norm) VALUES (1, 'Juan Pérez', 'JUAN PEREZ')")
    conn.execute("INSERT INTO importaciones(id, archivo, sha256, plantilla, creado_por) "
                 "VALUES (1, 'caja marzo.xlsx', 'abc123', 'caja_diaria', 1)")
    movimientos = [
        # id, fecha, tipo, cuenta, destino, categoria, valor, credito, cobrado_en, guia, comprobante, tercero, origen,
        # importacion, anulado
        (1, "2026-03-02", "ingreso", None, None, cat["envios"], 15000, 1, "2026-03-05", "G100", None, 1, "manual",
         None, 0),
        (2, "2026-03-02", "ingreso", 1, None, cat["envios"], 8000, 0, None, "G101", None, None, "importacion", 1, 0),
        (3, "2026-03-05", "ingreso", 1, None, cat["recaudo"], 15000, 0, None, None, None, 1, "cobro", None, 0),
        (4, "2026-03-05", "egreso", 1, None, cat["transporte"], 5000, 0, None, None, "2997", None, "manual", None, 0),
        (5, "2026-03-06", "transferencia", 1, 2, None, 20000, 0, None, None, None, None, "manual", None, 0),
        (6, "2026-03-06", "egreso", 1, None, cat["otros_gastos"], 3000, 0, None, None, None, None, "manual", None, 1),
        # Fecha mal escrita que la version anterior dejaba pasar (SER-09): la actualizacion no la toca
        (7, "2026-3-7", "ingreso", 1, None, cat["envios"], 9000, 0, None, "G102", None, None, "manual", None, 0),
    ]
    conn.executemany("INSERT INTO movimientos(id, fecha, tipo, cuenta_id, cuenta_destino_id, categoria_id, valor, "
                     "es_credito, cobrado_en, guia, comprobante, tercero_id, origen, importacion_id, anulado) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", movimientos)
    conn.execute("UPDATE movimientos SET pagado_con_id = 3 WHERE id = 1")
    conn.execute("INSERT INTO cierres(fecha, base_inicial, cerrado, cerrado_por) VALUES ('2026-03-02', 100000, 1, 1)")
    conn.execute("INSERT INTO dias_importados(fecha, fuente, huella, hoja, importacion_id) "
                 "VALUES ('2026-03-02', 'caja_diaria', 'h1', 'MARZO 2', 1)")
    conn.execute("INSERT INTO guias_plataforma(guia, fecha, valor, importacion_id) VALUES ('G100', '2026-03-02', 15000, 1)")
    conn.execute("INSERT INTO adjuntos(id, movimiento_id, nombre, ruta, creado_por) "
                 "VALUES (1, 4, 'factura.jpg', '2026/03/factura.jpg', 1)")
    conn.execute("INSERT INTO bitacora(usuario_id, accion, entidad, entidad_id) VALUES (1, 'crear', 'movimiento', 4)")


# ---------------------------------------------------------------------------------------------------------------------
# Ayudas
# ---------------------------------------------------------------------------------------------------------------------
def _tablas(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}


def _objetos(conn: sqlite3.Connection, tipo: str) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = ?", (tipo,))}


def _columnas_por_tabla(ruta: Path) -> dict[str, list[str]]:
    with closing(sqlite3.connect(str(ruta))) as c:
        return {t: [r[1] for r in c.execute(f"PRAGMA table_info({t})")] for t in sorted(_tablas(c))}


def _datos(ruta: Path, columnas: dict[str, list[str]]) -> dict[str, list[tuple]]:
    """Filas de cada tabla, solo con las columnas indicadas, en orden de rowid."""
    with closing(sqlite3.connect(str(ruta))) as c:
        return {t: c.execute(f"SELECT {', '.join(cs)} FROM {t} ORDER BY rowid").fetchall() for t, cs in columnas.items()}


def _volcado(ruta: Path) -> list[str]:
    """Estructura y datos completos de la base, para comprobar que nada cambio."""
    with closing(sqlite3.connect(str(ruta))) as c:
        return list(c.iterdump())


def _esquema(ruta: Path) -> list[tuple]:
    with closing(sqlite3.connect(str(ruta))) as c:
        return sorted(c.execute("SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"))


def _registradas(ruta: Path) -> list[str]:
    with closing(sqlite3.connect(str(ruta))) as c:
        return [r[0] for r in c.execute("SELECT nombre FROM migraciones ORDER BY nombre")]


def _copias(carpeta: Path) -> list[Path]:
    return sorted(carpeta.glob("*antes-de-actualizar*")) if carpeta.exists() else []


def _nombres_reales() -> list[str]:
    return [m.nombre for m in migraciones.descubrir()]


def _con_migraciones(monkeypatch, *extra: Migracion) -> list[str]:
    """Hace que el programa vea, ademas de las migraciones reales, las de prueba. Devuelve todos los nombres."""
    lista = sorted([*migraciones.descubrir(), *extra], key=lambda m: m.nombre)
    monkeypatch.setattr(migraciones, "descubrir", lambda: list(lista))
    return [m.nombre for m in lista]


# ---------------------------------------------------------------------------------------------------------------------
# Base nueva
# ---------------------------------------------------------------------------------------------------------------------
def test_base_nueva_completa(tmp_path):
    ruta = tmp_path / "contabilidad.db"
    db.inicializar(ruta)
    assert _registradas(ruta) == [db.BASE] + _nombres_reales()
    assert M0002 in _registradas(ruta)
    with closing(db.conectar(ruta)) as c:
        assert TABLAS_NUEVAS <= _tablas(c)
        for tabla, nuevas in COLUMNAS_NUEVAS.items():
            assert nuevas <= migraciones.columnas(c, tabla), tabla
        assert INDICES_NUEVOS <= _objetos(c, "index")
        assert DISPARADORES_NUEVOS <= _objetos(c, "trigger")
        assert db.get_config(c, "schema_version") == str(db.version_esquema()) == str(len(_registradas(ruta)))
        categorias = dict(c.execute("SELECT clave, nombre FROM categorias WHERE clave IS NOT NULL").fetchall())
        assert categorias["prestamos"] == "Préstamos y anticipos"
        assert categorias["corresponsales"] == "Corresponsales y mensajeros"
        reglas = {r[0] for r in c.execute("SELECT r.patron FROM reglas r JOIN categorias k ON k.id = r.categoria_id "
                                          "WHERE k.clave = 'prestamos'")}
        assert reglas == {"prestamo*", "presto", "prestado*"}
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
        # Las claves nuevas de config no se guardan: se usan sus valores por defecto
        guardadas = {r[0] for r in c.execute("SELECT clave FROM config")}
        assert not guardadas & set(claves_config.POR_CLAVE)
    assert not (tmp_path / "copias").exists()        # base nueva: no hay nada que copiar
    with closing(sqlite3.connect(str(ruta))) as c:
        assert db.revisar_migraciones(c)["pendientes"] == []


def test_base_nueva_y_base_actualizada_quedan_con_la_misma_estructura(tmp_path):
    nueva = tmp_path / "nueva.db"
    db.inicializar(nueva)
    vieja = crear_base_v1(tmp_path / "vieja.db")
    db.inicializar(vieja)
    assert _esquema(nueva) == _esquema(vieja)


def test_schema_sql_sigue_siendo_la_linea_base():
    """app/schema.sql no se cambia (los cambios van en app/migraciones): debe crear exactamente la estructura v1."""
    def estructura(sql: str) -> list[tuple]:
        with closing(sqlite3.connect(":memory:")) as c:
            c.executescript(sql)
            filas = c.execute("SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")
            return sorted((t, n, tb, " ".join(re.sub(r"--[^\n]*", " ", s or "").split())) for t, n, tb, s in filas)

    assert estructura((APP_DIR / "schema.sql").read_text(encoding="utf-8")) == estructura(SCHEMA_V1)


# ---------------------------------------------------------------------------------------------------------------------
# Base de la version anterior
# ---------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("prestamos, esperado", [
    (PRESTAMOS_V1, "Préstamos y anticipos"),        # nombre de fabrica anterior: se actualiza
    (None, "Préstamos y anticipos"),                # semilla mas antigua, sin la categoria: se crea con sus reglas
    ("Préstamos a empleados", "Préstamos a empleados"),  # nombre que eligio la persona: se respeta
])
def test_base_v1_con_datos_se_actualiza_sin_perder_nada(tmp_path, prestamos, esperado):
    ruta = crear_base_v1(tmp_path / "contabilidad.db", prestamos=prestamos)
    columnas_v1 = _columnas_por_tabla(ruta)
    antes = _datos(ruta, columnas_v1)

    db.inicializar(ruta)

    despues = _datos(ruta, columnas_v1)
    for tabla in columnas_v1:
        if tabla not in ("config", "categorias", "reglas", "cuentas"):
            assert despues[tabla] == antes[tabla], tabla
    # m0017: la cuenta activa sin tecla guarda la que le daba la caja (el banco, F5); lo demas de las cuentas no cambia
    i = columnas_v1["cuentas"].index("atajo")
    assert [f[:i] + f[i + 1:] for f in despues["cuentas"]] == [f[:i] + f[i + 1:] for f in antes["cuentas"]]
    assert [f[i] for f in despues["cuentas"]] == ["F1", "F2", "F3", "F5"]
    config_antes, config_despues = dict(antes["config"]), dict(despues["config"])
    assert config_despues["schema_version"] == str(db.version_esquema())
    assert all(config_despues[k] == v for k, v in config_antes.items() if k != "schema_version")
    assert set(antes["reglas"]) <= set(despues["reglas"])
    assert _registradas(ruta) == [db.BASE] + _nombres_reales()

    with closing(db.conectar(ruta)) as c:
        categorias = dict(c.execute("SELECT clave, nombre FROM categorias WHERE clave IS NOT NULL").fetchall())
        assert categorias["prestamos"] == esperado
        assert categorias["corresponsales"] == "Corresponsales y mensajeros"
        # m0015: el nombre de fabrica anterior pasa al del glosario (decision 6)
        assert categorias["recaudo"] == "Pagos de créditos"
        # las demas categorias no cambian
        previas = {fila[0]: fila for fila in antes["categorias"]}
        for fila in despues["categorias"]:
            if fila[0] in previas and fila[3] not in ("prestamos", "recaudo", "propietaria"):
                assert fila == previas[fila[0]]
        reglas_prestamos = {r[0] for r in c.execute(
            "SELECT r.patron FROM reglas r JOIN categorias k ON k.id = r.categoria_id WHERE k.clave = 'prestamos'")}
        assert reglas_prestamos == {"prestamo*", "presto", "prestado*"}
        assert c.execute("SELECT COUNT(*) FROM reglas r JOIN categorias k ON k.id = r.categoria_id "
                         "WHERE k.clave = 'corresponsales'").fetchone()[0] == 0
        # columnas nuevas vacias en las filas que ya existian
        assert c.execute("SELECT COUNT(*) FROM movimientos WHERE saldado_lote IS NOT NULL OR gasto_fijo_id IS NOT NULL "
                         "OR token_envio IS NOT NULL").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM adjuntos WHERE borrado_en IS NOT NULL").fetchone()[0] == 0
        assert TABLAS_NUEVAS <= _tablas(c)
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []

    # Copia completa de la base tal como estaba, con «antes-de-actualizar» en el nombre
    copias = _copias(tmp_path / "copias")
    assert len(copias) == 1
    copia = copias[0]
    assert re.fullmatch(r"contabilidad_\d{8}_\d{6}_antes-de-actualizar\.db", copia.name)
    assert not Path(f"{copia}-wal").exists()
    assert _datos(copia, columnas_v1) == antes
    with closing(sqlite3.connect(str(copia))) as c:
        assert "migraciones" not in _tablas(c)
        assert c.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        assert c.execute("PRAGMA quick_check").fetchone()[0] == "ok"


def test_categoria_que_la_persona_ya_habia_creado_se_adopta(tmp_path):
    ruta = crear_base_v1(tmp_path / "contabilidad.db", corresponsales="Corresponsales y mensajeros")
    with closing(sqlite3.connect(str(ruta))) as c:
        propia = c.execute("SELECT id FROM categorias WHERE nombre = 'Corresponsales y mensajeros'").fetchone()[0]
    db.inicializar(ruta)
    with closing(db.conectar(ruta)) as c:
        filas = c.execute("SELECT id, clave FROM categorias WHERE nombre = 'Corresponsales y mensajeros'").fetchall()
        assert [tuple(f) for f in filas] == [(propia, "corresponsales")]


@pytest.mark.parametrize("recaudo, propietaria, esperado", [
    # nombres de fabrica anteriores: pasan a los del glosario (decisiones 6 y 7)
    ("Recaudo de cartera (pago de créditos)", "Retiros y envíos a la propietaria",
     ("Pagos de créditos", "Entregas a la propietaria")),
    # nombres que eligio la persona: se respetan
    ("Abonos de clientes", "Lo que se lleva la dueña", ("Abonos de clientes", "Lo que se lleva la dueña")),
])
def test_m0015_nombres_del_glosario_en_las_categorias_del_sistema(tmp_path, recaudo, propietaria, esperado):
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    with closing(sqlite3.connect(str(ruta))) as c, c:
        c.execute("UPDATE categorias SET nombre = ? WHERE clave = 'recaudo'", (recaudo,))
        c.execute("INSERT INTO categorias(clave, nombre, tipo) VALUES ('propietaria', ?, 'egreso')", (propietaria,))
        reglas_antes = c.execute("SELECT patron, categoria_id, prioridad FROM reglas ORDER BY id").fetchall()
    db.inicializar(ruta)
    with closing(db.conectar(ruta)) as c:
        nombres = dict(c.execute("SELECT clave, nombre FROM categorias WHERE clave IN ('recaudo', 'propietaria')"))
        assert (nombres["recaudo"], nombres["propietaria"]) == esperado
        # las palabras de las reglas no cambian (clasifican descripciones del banco)
        reglas = [tuple(r) for r in c.execute("SELECT patron, categoria_id, prioridad FROM reglas ORDER BY id")]
        assert reglas[:len(reglas_antes)] == reglas_antes


def test_m0015_no_choca_con_una_categoria_que_ya_se_llama_asi(tmp_path):
    """Si la persona ya creo (sin clave) una categoria «Pagos de créditos», la del sistema conserva su nombre: la tabla
    no admite dos categorias del mismo tipo con el mismo nombre."""
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    with closing(sqlite3.connect(str(ruta))) as c, c:
        c.execute("INSERT INTO categorias(nombre, tipo) VALUES ('Pagos de créditos', 'ingreso')")
    db.inicializar(ruta)
    with closing(db.conectar(ruta)) as c:
        filas = {f["nombre"]: f["clave"] for f in c.execute(
            "SELECT clave, nombre FROM categorias WHERE nombre IN ('Pagos de créditos', "
            "'Recaudo de cartera (pago de créditos)')")}
        assert filas == {"Pagos de créditos": None, "Recaudo de cartera (pago de créditos)": "recaudo"}


# m0018: abonos en Cartera. Lo demás de la migración (ninguna cifra cambia, lo que no recibe parte, las uniones de
# Depurar, las llaves y la copia de la base real) está en test_migracion_abonos.py
M0018 = "m0018_abonos"


def _llave_primaria(c: sqlite3.Connection, tabla: str) -> list[str]:
    return [r[1] for r in sorted((r for r in c.execute(f"PRAGMA table_info({tabla})") if r[5]), key=lambda r: r[5])]


def test_m0018_base_nueva_tiene_pagos_creditos_y_enlaces_con_llave_doble(conn):
    assert conn.execute("SELECT 1 FROM migraciones WHERE nombre = ?", (M0018,)).fetchone()
    assert migraciones.columnas(conn, "pagos_creditos") == {"id", "pago_id", "credito_id", "valor", "fecha",
                                                            "creado_en", "creado_por"}
    assert migraciones.columnas(conn, "cartera_enlaces") == {"credito_id", "pago_id", "categoria_antes", "lote",
                                                             "creado_en", "creado_por"}
    assert _llave_primaria(conn, "cartera_enlaces") == ["credito_id", "pago_id"]
    assert {"ix_pagos_creditos_credito", "ix_cartera_enlaces_pago", "ix_cartera_enlaces_lote"} <= _objetos(conn, "index")
    cuenta = conn.execute("SELECT id FROM cuentas ORDER BY id LIMIT 1").fetchone()[0]
    with conn:
        credito = conn.execute("INSERT INTO movimientos(fecha, tipo, valor, es_credito) "
                               "VALUES ('2026-03-10', 'ingreso', 20000, 1)").lastrowid
        pago, otro = (conn.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, valor) VALUES (?, 'ingreso', ?, 5000)",
                                   (fecha, cuenta)).lastrowid for fecha in ("2026-03-12", "2026-03-13"))
        conn.execute("INSERT INTO pagos_creditos(pago_id, credito_id, valor, fecha) VALUES (?, ?, 5000, '2026-03-12')",
                     (pago, credito))
    insertar = "INSERT INTO pagos_creditos(pago_id, credito_id, valor, fecha) VALUES (?, ?, ?, ?)"
    _rechaza(conn, insertar, (otro, credito, 0, "2026-03-13"))               # una parte es mayor que 0
    _rechaza(conn, insertar, (otro, credito, 1000, "2026-3-13"))             # fecha AAAA-MM-DD que existe
    _rechaza(conn, insertar, (otro, credito, 1000, "2026-02-30"))
    _rechaza(conn, insertar, (pago, credito, 1000, "2026-03-12"))            # una parte por pago y guía
    _rechaza(conn, insertar, (9999, credito, 1000, "2026-03-12"))            # el pago existe
    with conn:      # una guía puede recibir varias ventas unidas al depurar; la misma pareja se reemplaza
        conn.execute("INSERT INTO cartera_enlaces(credito_id, pago_id, lote) VALUES (?, ?, 'E1')", (credito, pago))
        conn.execute("INSERT INTO cartera_enlaces(credito_id, pago_id, lote) VALUES (?, ?, 'E2')", (credito, otro))
        conn.execute("INSERT OR REPLACE INTO cartera_enlaces(credito_id, pago_id, lote) VALUES (?, ?, 'E3')",
                     (credito, otro))
    assert [tuple(r) for r in conn.execute("SELECT pago_id, lote FROM cartera_enlaces ORDER BY pago_id")] == [
        (pago, "E1"), (otro, "E3")]
    _rechaza(conn, "INSERT INTO cartera_enlaces(credito_id, pago_id) VALUES (?, ?)", (credito, pago))
    with conn:      # borrar el pago borra su parte y su unión (es solo una red: el programa las borra antes)
        conn.execute("DELETE FROM movimientos WHERE id = ?", (pago,))
    assert conn.execute("SELECT COUNT(*) FROM pagos_creditos").fetchone()[0] == 0
    assert [tuple(r) for r in conn.execute("SELECT credito_id, pago_id FROM cartera_enlaces")] == [(credito, otro)]
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_m0018_base_anterior_crea_una_parte_por_credito_pagado(tmp_path):
    """El crédito de la base v1 que pagó el pago 3 de Cartera ($ 15.000, el 5 de marzo) recibe una parte por su valor,
    con la fecha en que quedó pagado; sigue pagado como estaba y cumple las invariantes de abonos."""
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    db.inicializar(ruta)
    assert M0018 in _registradas(ruta)
    with closing(db.conectar(ruta)) as c:
        assert [tuple(r) for r in c.execute("SELECT pago_id, credito_id, valor, fecha, creado_por FROM pagos_creditos")] \
            == [(3, 1, 15000, "2026-03-05", None)]
        assert tuple(c.execute("SELECT cobrado_en, pagado_con_id FROM movimientos WHERE id = 1").fetchone()) == (
            "2026-03-05", 3)
        assert db.escalar(c, f"SELECT {abonos.SALDO} FROM movimientos m WHERE m.id = 1") == 0
        assert _llave_primaria(c, "cartera_enlaces") == ["credito_id", "pago_id"]
        assert abonos.revisar_invariantes(c) == []
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []


def test_base_v1_sin_movimientos_no_necesita_copia(tmp_path):
    ruta = crear_base_v1(tmp_path / "contabilidad.db", con_datos=False)
    db.inicializar(ruta)
    assert _registradas(ruta) == [db.BASE] + _nombres_reales()
    assert not (tmp_path / "copias").exists()


def test_copia_en_la_carpeta_indicada(tmp_path):
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    db.inicializar(ruta, carpeta_respaldos=tmp_path / "otra carpeta")
    assert len(_copias(tmp_path / "otra carpeta")) == 1
    assert not (tmp_path / "copias").exists()
    assert not (tmp_path / "respaldos").exists()


def test_el_programa_guarda_la_copia_en_su_carpeta_de_respaldos(tmp_path):
    from app.main import create_app

    ajustes = Settings(data_dir=tmp_path / "datos", secret_key="prueba")
    ajustes.data_dir.mkdir()
    crear_base_v1(ajustes.db_path)
    create_app(ajustes)
    assert ajustes.respaldos_dir == ajustes.data_dir / "copias"      # la persona ve «copias» (decisión 9)
    assert len(_copias(ajustes.respaldos_dir)) == 1
    assert _registradas(ajustes.db_path) == [db.BASE] + _nombres_reales()
    assert not (ajustes.data_dir / "respaldos").exists()


def test_datos_de_antes_siguen_con_su_carpeta_respaldos(tmp_path):
    """Unos datos de una versión anterior ya tienen <datos>/respaldos con sus copias: se sigue usando esa carpeta (no
    se mueve ni se renombra nada) y la copia de antes de actualizar va allí."""
    from app.main import create_app

    ajustes = Settings(data_dir=tmp_path / "datos", secret_key="prueba")
    (ajustes.data_dir / "respaldos").mkdir(parents=True)
    vieja = ajustes.data_dir / "respaldos" / "contabilidad_20260101_080000_manual.db"
    crear_base_v1(vieja)
    crear_base_v1(ajustes.db_path)
    create_app(ajustes)
    assert ajustes.respaldos_dir == ajustes.data_dir / "respaldos"
    assert not (ajustes.data_dir / "copias").exists()
    assert vieja.exists()
    assert len(_copias(ajustes.respaldos_dir)) == 1          # la de antes de actualizar, junto a la vieja


def test_segunda_apertura_no_cambia_nada(tmp_path):
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    db.inicializar(ruta)
    archivos = sorted(p.name for p in (tmp_path / "copias").iterdir())
    with closing(sqlite3.connect(str(ruta))) as observador:
        registro = observador.execute("SELECT nombre, aplicada_en FROM migraciones ORDER BY nombre").fetchall()
        version = observador.execute("PRAGMA data_version").fetchone()[0]

        db.inicializar(ruta)

        # data_version solo cambia cuando otra conexion guarda algo: nadie escribio nada
        assert observador.execute("PRAGMA data_version").fetchone()[0] == version
        assert observador.execute("SELECT nombre, aplicada_en FROM migraciones ORDER BY nombre").fetchall() == registro
        assert sorted(p.name for p in (tmp_path / "copias").iterdir()) == archivos   # ni otra copia
        # Control: si otra conexion guarda algo, data_version si cambia
        with closing(db.conectar(ruta)) as otra:
            with otra:
                db.set_config(otra, "prueba", "1")
        assert observador.execute("PRAGMA data_version").fetchone()[0] != version


def test_revisar_migraciones_no_cambia_nada(tmp_path):
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    antes = _volcado(ruta)
    with closing(sqlite3.connect(str(ruta))) as c:
        estado = db.revisar_migraciones(c)
    assert estado == {"aplicadas": [], "pendientes": [db.BASE] + _nombres_reales(), "desconocidas": [], "version": 1}
    assert _volcado(ruta) == antes
    db.inicializar(ruta)
    with closing(sqlite3.connect(str(ruta))) as c:
        estado = db.revisar_migraciones(c)
    assert estado["pendientes"] == [] and estado["desconocidas"] == []
    assert estado["version"] == db.version_esquema()


def test_dos_aperturas_a_la_vez(tmp_path):
    """Dos ventanas del programa abiertas al mismo tiempo: cada cambio se aplica una sola vez."""
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    errores: list[BaseException] = []
    barrera = threading.Barrier(2)

    def abrir():
        try:
            barrera.wait()
            db.inicializar(ruta)
        except BaseException as e:       # noqa: BLE001 - se revisa abajo
            errores.append(e)

    hilos = [threading.Thread(target=abrir) for _ in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(60)
    assert errores == []
    assert _registradas(ruta) == [db.BASE] + _nombres_reales()
    with closing(db.conectar(ruta)) as c:
        assert c.execute("SELECT COUNT(*) FROM categorias WHERE clave = 'corresponsales'").fetchone()[0] == 1
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert not list((tmp_path / "copias").glob("*.tmp"))


# ---------------------------------------------------------------------------------------------------------------------
# Fechas protegidas en la base (SER-09, SER-16)
# ---------------------------------------------------------------------------------------------------------------------
FECHAS_MALAS = ["10/03/2026", "2026-3-10", "2026-02-30", "0025-03-10", "1999-12-31", "2100-01-01",
                "2026-03-10T10:00", "2026-03-10 10:00:00", ""]


@pytest.mark.parametrize("mala", FECHAS_MALAS)
def test_la_base_no_acepta_fechas_mal_escritas(conn, mala):
    with pytest.raises(sqlite3.IntegrityError, match="Fecha no válida"):
        conn.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, valor) VALUES (?, 'ingreso', 1, 1000)", (mala,))
    with pytest.raises(sqlite3.IntegrityError, match="Fecha no válida"):
        conn.execute("INSERT INTO movimientos(fecha, tipo, valor, es_credito, cobrado_en) "
                     "VALUES ('2026-03-10', 'ingreso', 1000, 1, ?)", (mala,))
    with pytest.raises(sqlite3.IntegrityError, match="Fecha no válida"):
        conn.execute("INSERT INTO cierres(fecha) VALUES (?)", (mala,))
    conn.rollback()


def test_la_base_acepta_fechas_correctas(conn):
    with conn:
        for fecha in ("2000-01-01", "2026-03-10", "2024-02-29", "2099-12-31"):
            conn.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, valor) VALUES (?, 'ingreso', 1, 1000)", (fecha,))
            conn.execute("INSERT INTO cierres(fecha) VALUES (?)", (fecha,))
        conn.execute("INSERT INTO movimientos(fecha, tipo, valor, es_credito, cobrado_en) "
                     "VALUES ('2026-03-10', 'ingreso', 1000, 1, NULL)")


def test_filas_viejas_con_fecha_mal_escrita_se_pueden_seguir_usando(tmp_path):
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    db.inicializar(ruta)
    with closing(db.conectar(ruta)) as c:
        with c:      # cambiar otra cosa de la fila (anularla) no exige corregir la fecha
            c.execute("UPDATE movimientos SET anulado = 1, motivo_anulacion = 'prueba' WHERE id = 7")
        with pytest.raises(sqlite3.IntegrityError, match="Fecha no válida"):
            c.execute("UPDATE movimientos SET fecha = '2026-3-8' WHERE id = 7")
        c.rollback()
        with c:
            c.execute("UPDATE movimientos SET fecha = '2026-03-07' WHERE id = 7")
        assert c.execute("SELECT fecha FROM movimientos WHERE id = 7").fetchone()[0] == "2026-03-07"


# ---------------------------------------------------------------------------------------------------------------------
# Migraciones que fallan
# ---------------------------------------------------------------------------------------------------------------------
def _suma_uno_a_los_valores(conn):
    conn.execute("UPDATE movimientos SET valor = valor + 1")


FALLA_A_LA_MITAD = Migracion("m9990_falla_a_la_mitad", (
    "CREATE TABLE prueba_falla (x INTEGER); INSERT INTO prueba_falla VALUES (1)",
    "ALTER TABLE movimientos ADD COLUMN prueba_columna TEXT",
    _suma_uno_a_los_valores,
    "INSERT INTO tabla_que_no_existe VALUES (1)",
))


def test_migracion_que_falla_a_la_mitad_deja_la_base_como_estaba(tmp_path, monkeypatch):
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    db.inicializar(ruta)                      # al dia con las migraciones reales
    antes = _volcado(ruta)
    _con_migraciones(monkeypatch, FALLA_A_LA_MITAD)

    with pytest.raises(db.ErrorDeMigracion) as info:
        db.inicializar(ruta)

    error = info.value
    texto = str(error)
    assert error.migracion == FALLA_A_LA_MITAD.nombre
    assert f"«{FALLA_A_LA_MITAD.nombre}»" in texto
    assert "quedó como estaba" in texto
    assert error.copia is not None and error.copia.exists() and str(error.copia) in texto
    assert "antes-de-actualizar" in error.copia.name
    assert _volcado(ruta) == antes            # nada del cambio quedo a medias
    assert _volcado(error.copia) == antes     # y la copia es la base de antes del intento

    monkeypatch.undo()                        # el programa sin ese cambio sigue abriendo la base
    db.inicializar(ruta)
    assert _volcado(ruta) == antes


def test_migracion_corregida_se_aplica_al_reintentar(tmp_path, monkeypatch):
    """SER-03 a): el ALTER TABLE del intento fallido no queda a medias, asi que la version corregida entra limpia."""
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    valores = dict(_datos(ruta, {"movimientos": ["id", "valor"]})["movimientos"])
    _con_migraciones(monkeypatch, FALLA_A_LA_MITAD)
    with pytest.raises(db.ErrorDeMigracion):
        db.inicializar(ruta)
    monkeypatch.undo()
    corregida = Migracion(FALLA_A_LA_MITAD.nombre, FALLA_A_LA_MITAD.pasos[:3])     # sin el paso que fallaba
    nombres = _con_migraciones(monkeypatch, corregida)
    db.inicializar(ruta)
    assert _registradas(ruta) == [db.BASE] + nombres
    with closing(db.conectar(ruta)) as c:
        assert "prueba_columna" in migraciones.columnas(c, "movimientos")
        assert [r[0] for r in c.execute("SELECT x FROM prueba_falla")] == [1]
        assert dict(c.execute("SELECT id, valor FROM movimientos").fetchall()) == {k: v + 1 for k, v in valores.items()}
    assert len(_copias(tmp_path / "copias")) == 2      # una copia por intento


def test_migracion_que_falla_en_una_base_v1(tmp_path, monkeypatch):
    """Los cambios anteriores al que falla quedan aplicados y registrados; el que falla, no."""
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    valores = _datos(ruta, {"movimientos": ["id", "valor"]})
    reales = _nombres_reales()
    _con_migraciones(monkeypatch, FALLA_A_LA_MITAD)
    with pytest.raises(db.ErrorDeMigracion, match=FALLA_A_LA_MITAD.nombre):
        db.inicializar(ruta)
    assert _registradas(ruta) == [db.BASE] + reales
    assert _datos(ruta, {"movimientos": ["id", "valor"]}) == valores
    with closing(sqlite3.connect(str(ruta))) as c:
        assert "prueba_falla" not in _tablas(c)
        assert "prueba_columna" not in migraciones.columnas(c, "movimientos")
        version = c.execute("SELECT valor FROM config WHERE clave = 'schema_version'").fetchone()[0]
        assert version == str(1 + len(reales))          # cuenta solo los cambios que si quedaron
    copias = _copias(tmp_path / "copias")
    assert len(copias) == 1 and _datos(copias[0], {"movimientos": ["id", "valor"]}) == valores


def test_mensaje_sin_copia_cuando_no_hay_movimientos(tmp_path, monkeypatch):
    ruta = tmp_path / "contabilidad.db"
    db.inicializar(ruta)
    _con_migraciones(monkeypatch, FALLA_A_LA_MITAD)
    with pytest.raises(db.ErrorDeMigracion) as info:
        db.inicializar(ruta)
    assert info.value.copia is None
    assert "no tenía movimientos" in str(info.value)


def _borra_la_caja(conn):
    conn.execute("DELETE FROM cuentas WHERE clave = 'efectivo'")    # los movimientos de la caja quedarian sin cuenta


def test_migracion_que_deja_referencias_rotas_se_rechaza(tmp_path, monkeypatch):
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    db.inicializar(ruta)
    antes = _volcado(ruta)
    _con_migraciones(monkeypatch, Migracion("m9991_rompe_referencias", (_borra_la_caja,)))
    with pytest.raises(db.ErrorDeMigracion, match="referencias rotas"):
        db.inicializar(ruta)
    assert _volcado(ruta) == antes


def _confirma_a_mitad(conn):
    conn.execute("CREATE TABLE prueba_commit (x INTEGER)")
    conn.commit()


def _usa_with(conn):
    with conn:
        conn.execute("CREATE TABLE prueba_with (x INTEGER)")


def _usa_executescript(conn):
    conn.executescript("CREATE TABLE prueba_script (x INTEGER);")


def _commit_en_sql(conn):
    conn.execute("CREATE TABLE prueba_sql (x INTEGER)")
    conn.execute("COMMIT")


@pytest.mark.parametrize("paso", [
    _confirma_a_mitad, _usa_with, _usa_executescript, _commit_en_sql,
    "CREATE TABLE prueba_texto (x INTEGER); COMMIT; CREATE TABLE prueba_texto2 (x INTEGER)",
    "CREATE TABLE prueba_end (x INTEGER); /* fin */ END TRANSACTION",
    "ROLLBACK",
    "BEGIN; CREATE TABLE prueba_begin (x INTEGER)",
], ids=["commit", "with", "executescript", "commit-sql", "texto-commit", "texto-end", "texto-rollback", "texto-begin"])
def test_paso_que_cierra_la_transaccion_se_rechaza(tmp_path, monkeypatch, paso):
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    db.inicializar(ruta)
    antes = _volcado(ruta)
    _con_migraciones(monkeypatch, Migracion("m9992_cierra_la_transaccion", (paso,)))
    with pytest.raises(db.ErrorDeMigracion, match="m9992_cierra_la_transaccion"):
        db.inicializar(ruta)
    assert _volcado(ruta) == antes


def test_savepoint_dentro_de_una_migracion_si_se_permite(tmp_path, monkeypatch):
    ruta = tmp_path / "contabilidad.db"
    db.inicializar(ruta)
    nombres = _con_migraciones(monkeypatch, Migracion("m0100_con_savepoint", (
        "SAVEPOINT intento; CREATE TABLE prueba_sp (x INTEGER); ROLLBACK TO intento; RELEASE intento; "
        "CREATE TABLE prueba_sp2 (x INTEGER)",)))
    db.inicializar(ruta)
    assert _registradas(ruta) == [db.BASE] + nombres
    with closing(sqlite3.connect(str(ruta))) as c:
        assert "prueba_sp" not in _tablas(c) and "prueba_sp2" in _tablas(c)


def test_base_guardada_por_una_version_mas_reciente(tmp_path):
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    db.inicializar(ruta)
    with closing(sqlite3.connect(str(ruta))) as c, c:
        c.execute("INSERT INTO migraciones(nombre) VALUES ('m9999_de_una_version_futura')")
    antes = _volcado(ruta)
    with pytest.raises(db.ErrorDeMigracion, match="versión más reciente") as info:
        db.inicializar(ruta)
    assert "m9999_de_una_version_futura" in str(info.value)
    assert _volcado(ruta) == antes
    assert len(_copias(tmp_path / "copias")) == 1          # solo la de la primera actualizacion


def test_si_no_se_puede_hacer_la_copia_no_se_cambia_nada(tmp_path):
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    antes = _volcado(ruta)
    (tmp_path / "copias").write_text("esto es un archivo, no una carpeta", encoding="utf-8")
    with pytest.raises(db.ErrorDeMigracion, match="no se pudo guardar la copia") as info:
        db.inicializar(ruta)
    assert "no se cambió nada" in str(info.value)
    assert _volcado(ruta) == antes


# ---------------------------------------------------------------------------------------------------------------------
# Migraciones nuevas (varias personas en paralelo) y procedimiento para cambiar una tabla
# ---------------------------------------------------------------------------------------------------------------------
def test_migraciones_de_varias_personas_se_aplican_por_nombre(tmp_path, monkeypatch):
    ruta = tmp_path / "contabilidad.db"
    db.inicializar(ruta)
    paso = "CREATE TABLE IF NOT EXISTS orden_prueba (quien TEXT); INSERT INTO orden_prueba VALUES ('{}')"
    nombres = _con_migraciones(monkeypatch,                         # mismo numero, nombres distintos
                               Migracion("m0100_de_una_persona", (paso.format("una"),)),
                               Migracion("m0100_de_otra_persona", (paso.format("otra"),)))
    db.inicializar(ruta)
    assert _registradas(ruta) == [db.BASE] + nombres
    with closing(db.conectar(ruta)) as c:
        assert [r[0] for r in c.execute("SELECT quien FROM orden_prueba ORDER BY rowid")] == ["otra", "una"]
        assert db.get_config(c, "schema_version") == str(len(nombres) + 1)
    assert not (tmp_path / "copias").exists()        # sin movimientos no hace falta copia


RECONSTRUIR_CUENTAS = """
CREATE TABLE cuentas_nueva (
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL UNIQUE,
  tipo TEXT NOT NULL CHECK (tipo IN ('efectivo', 'digital', 'banco')),
  clave TEXT UNIQUE,
  atajo TEXT,
  activa INTEGER NOT NULL DEFAULT 1 CHECK (activa IN (0, 1)),
  orden INTEGER NOT NULL DEFAULT 0,
  saldo_inicial INTEGER NOT NULL DEFAULT 0,
  fecha_saldo_inicial TEXT
);
INSERT INTO cuentas_nueva(id, nombre, tipo, clave, atajo, activa, orden, saldo_inicial, fecha_saldo_inicial)
  SELECT id, nombre, tipo, clave, atajo, activa, orden, saldo_inicial, fecha_saldo_inicial FROM cuentas;
DROP TABLE cuentas;
ALTER TABLE cuentas_nueva RENAME TO cuentas;
"""


def test_reconstruir_una_tabla_con_el_procedimiento_documentado(tmp_path, monkeypatch):
    """Las llaves foraneas estan apagadas durante la migracion: DROP TABLE no borra ni falla por las referencias."""
    ruta = crear_base_v1(tmp_path / "contabilidad.db")
    db.inicializar(ruta)
    columnas = {"cuentas": ["id", "nombre", "tipo", "clave", "saldo_inicial"],
                "movimientos": ["id", "cuenta_id", "cuenta_destino_id", "valor"]}
    antes = _datos(ruta, columnas)
    _con_migraciones(monkeypatch, Migracion("m0100_reconstruir_cuentas", (RECONSTRUIR_CUENTAS,)))
    db.inicializar(ruta)
    assert _datos(ruta, columnas) == antes
    with closing(db.conectar(ruta)) as c:
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
        assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError):
            c.execute("UPDATE cuentas SET activa = 5 WHERE id = 1")       # la restriccion nueva ya rige


# ---------------------------------------------------------------------------------------------------------------------
# Descubrimiento y forma de las migraciones
# ---------------------------------------------------------------------------------------------------------------------
def test_descubrir_migraciones():
    lista = migraciones.descubrir()
    nombres = [m.nombre for m in lista]
    assert nombres == sorted(set(nombres))
    assert M0002 in nombres and db.BASE not in nombres
    archivos = sorted(p.stem for p in Path(migraciones.__file__).parent.glob("m[0-9][0-9][0-9][0-9]_*.py"))
    assert nombres == archivos                            # NOMBRE igual al nombre del archivo
    assert all(m.pasos and m.descripcion for m in lista)
    assert db.version_esquema() == len(nombres) + 1


@pytest.mark.parametrize("nombre, pasos", [
    ("m0003", ["SELECT 1"]),
    ("M0003_mayusculas", ["SELECT 1"]),
    ("m0003_con-guion", ["SELECT 1"]),
    (None, ["SELECT 1"]),
    (db.BASE, ["SELECT 1"]),
    ("m0003_sin_pasos", []),
    ("m0003_texto_suelto", "SELECT 1"),
    ("m0003_paso_raro", [42]),
])
def test_migracion_mal_escrita(nombre, pasos):
    modulo = SimpleNamespace(NOMBRE=nombre, PASOS=pasos, __doc__=None)
    with pytest.raises(db.ErrorDeMigracion, match="mal escrito"):
        migraciones._revisar_modulo("m0003_prueba", modulo)


def test_dividir_sql():
    texto = """
    -- comentario; con punto y coma
    CREATE TABLE a (x TEXT DEFAULT 'uno;dos');
    /* bloque; */ INSERT INTO a VALUES ('tres;cuatro');
    CREATE TABLE b (y TEXT);
    CREATE TRIGGER t AFTER INSERT ON a BEGIN INSERT INTO b VALUES ('x;y'); INSERT INTO b VALUES ('z'); END;
    -- solo un comentario al final;
    """
    partes = dividir_sql(texto)
    assert len(partes) == 4
    assert partes[0].endswith("CREATE TABLE a (x TEXT DEFAULT 'uno;dos');")
    assert partes[3].startswith("CREATE TRIGGER t") and partes[3].endswith("END;")
    with closing(sqlite3.connect(":memory:")) as c:
        for parte in partes:
            c.execute(parte)
        c.execute("INSERT INTO a VALUES ('w')")        # el disparador ya existe: copia sus dos filas en b
        assert c.execute("SELECT x FROM a ORDER BY rowid").fetchall() == [("tres;cuatro",), ("w",)]
        assert c.execute("SELECT y FROM b ORDER BY rowid").fetchall() == [("x;y",), ("z",)]
    assert dividir_sql("SELECT 1") == ["SELECT 1"]
    assert dividir_sql("  -- nada\n ;  ") == []


def test_conexion_de_migracion():
    with closing(sqlite3.connect(":memory:")) as c:
        c.execute("BEGIN")
        envuelta = ConexionDeMigracion(c)
        envuelta.execute("CREATE TABLE x (n INTEGER)")
        envuelta.executemany("INSERT INTO x VALUES (?)", [(1,), (2,)])
        assert envuelta.execute("SELECT COUNT(*) FROM x").fetchone()[0] == 2
        assert envuelta.in_transaction
        for prohibido in ("commit", "rollback", "executescript", "close", "cursor"):
            with pytest.raises(RuntimeError):
                getattr(envuelta, prohibido)
        with pytest.raises(RuntimeError):
            envuelta.isolation_level = None
        with pytest.raises(RuntimeError):
            envuelta.execute("  -- comentario\n commit")
        envuelta.execute("SAVEPOINT s")
        envuelta.execute("ROLLBACK TO s")
        envuelta.execute("RELEASE s")
        assert c.in_transaction


# ---------------------------------------------------------------------------------------------------------------------
# db.transaccion (API-04, SER-01)
# ---------------------------------------------------------------------------------------------------------------------
INSERTAR_GUIA = ("INSERT INTO movimientos(fecha, tipo, cuenta_id, valor, guia) "
                 "VALUES ('2026-03-10', 'ingreso', 1, 1000, ?)")


def _contar_guia(ruta: Path, guia: str) -> int:
    with closing(db.conectar(ruta)) as c:
        return c.execute("SELECT COUNT(*) FROM movimientos WHERE guia = ?", (guia,)).fetchone()[0]


def test_transaccion_evita_duplicados_entre_dos_conexiones(db_path):
    """Dos peticiones a la vez que revisan "¿ya existe la guia?" y luego guardan: solo una la guarda."""
    resultados: list[str] = []
    errores: list[BaseException] = []
    barrera = threading.Barrier(4)

    def registrar():
        try:
            with closing(db.conectar(db_path)) as conn:
                barrera.wait()
                with db.transaccion(conn):
                    existe = conn.execute("SELECT 1 FROM movimientos WHERE guia = 'G-500'").fetchone()
                    time.sleep(0.15)        # ventana para que otra conexion intente lo mismo
                    if existe:
                        resultados.append("repetida")
                    else:
                        conn.execute(INSERTAR_GUIA, ("G-500",))
                        resultados.append("guardada")
        except BaseException as e:      # noqa: BLE001 - se revisa abajo
            errores.append(e)

    hilos = [threading.Thread(target=registrar) for _ in range(4)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(60)
    assert errores == []
    assert sorted(resultados) == ["guardada", "repetida", "repetida", "repetida"]
    assert _contar_guia(db_path, "G-500") == 1


def test_sin_transaccion_la_misma_revision_si_duplica(db_path):
    """Control: el mismo "revisar y luego guardar" sin db.transaccion deja pasar el duplicado."""
    barrera = threading.Barrier(2)
    errores: list[BaseException] = []

    def registrar():
        try:
            with closing(db.conectar(db_path)) as conn:
                existe = conn.execute("SELECT 1 FROM movimientos WHERE guia = 'G-600'").fetchone()
                barrera.wait()              # las dos ya revisaron y no encontraron nada
                if not existe:
                    with conn:
                        conn.execute(INSERTAR_GUIA, ("G-600",))
        except BaseException as e:      # noqa: BLE001 - se revisa abajo
            errores.append(e)

    hilos = [threading.Thread(target=registrar) for _ in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(60)
    assert errores == []
    assert _contar_guia(db_path, "G-600") == 2


def test_transaccion_confirma_al_salir(db_path, conn):
    with db.transaccion(conn) as c:
        assert c is conn and conn.in_transaction
        db.set_config(conn, "prueba", "1")
    assert not conn.in_transaction
    with closing(db.conectar(db_path)) as otra:
        assert db.get_config(otra, "prueba") == "1"


def test_transaccion_revierte_si_hay_error(conn):
    with pytest.raises(ValueError):
        with db.transaccion(conn):
            db.set_config(conn, "prueba", "1")
            raise ValueError("falla")
    assert not conn.in_transaction
    assert db.get_config(conn, "prueba") is None


def test_transaccion_anidada_se_une_a_la_abierta(conn):
    with pytest.raises(RuntimeError):
        with db.transaccion(conn):
            db.set_config(conn, "a", "1")
            with db.transaccion(conn):
                db.set_config(conn, "b", "2")
            assert conn.in_transaction          # el bloque interno no confirmo
            raise RuntimeError("falla despues del bloque interno")
    assert db.get_config(conn, "a") is None and db.get_config(conn, "b") is None

    db.set_config(conn, "c", "3")               # abre una transaccion implicita
    assert conn.in_transaction
    with db.transaccion(conn):
        db.set_config(conn, "d", "4")
    assert conn.in_transaction                  # la decide quien la abrio
    conn.rollback()
    assert db.get_config(conn, "c") is None and db.get_config(conn, "d") is None


def test_transaccion_con_la_base_ocupada(db_path):
    with closing(db.conectar(db_path)) as a, closing(db.conectar(db_path)) as b:
        b.execute("PRAGMA busy_timeout = 100")
        a.execute("BEGIN IMMEDIATE")
        with pytest.raises(db.BaseOcupada) as info:
            with db.transaccion(b):
                pass
        assert isinstance(info.value, sqlite3.OperationalError)
        assert str(info.value) == db.MENSAJE_OCUPADA
        assert not b.in_transaction
        a.rollback()
        with db.transaccion(b):
            db.set_config(b, "libre", "si")
        assert db.get_config(a, "libre") == "si"


# ---------------------------------------------------------------------------------------------------------------------
# Restricciones de las tablas y columnas nuevas
# ---------------------------------------------------------------------------------------------------------------------
def _rechaza(conn: sqlite3.Connection, sql: str, parametros=()) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, parametros)
    conn.rollback()


def test_restricciones_de_las_tablas_nuevas(conn):
    servicios = conn.execute("SELECT id FROM categorias WHERE clave = 'servicios_publicos'").fetchone()[0]
    envios = conn.execute("SELECT id FROM categorias WHERE clave = 'envios'").fetchone()[0]
    nequi = conn.execute("SELECT id FROM cuentas WHERE clave = 'nequi1'").fetchone()[0]
    with conn:
        conn.execute("INSERT INTO usuarios(id, usuario, nombre, clave_hash, rol) VALUES (1, 'admin', 'A', 'x', 'admin')")
        gasto_fijo = conn.execute("INSERT INTO gastos_fijos(nombre, dia, valor_aprox, cada_meses, mes_inicio, "
                                  "categoria_id, cuenta_id, patron) VALUES ('Internet', 10, 90000, 1, '2026-01', ?, 1, "
                                  "'internet*, claro')", (servicios,)).lastrowid

    # gastos_fijos (F10)
    _rechaza(conn, "INSERT INTO gastos_fijos(nombre, dia) VALUES ('INTERNET', 5)")       # nombre repetido
    _rechaza(conn, "INSERT INTO gastos_fijos(nombre, dia) VALUES ('  ', 5)")
    _rechaza(conn, "INSERT INTO gastos_fijos(nombre, dia) VALUES ('Agua', 32)")
    _rechaza(conn, "INSERT INTO gastos_fijos(nombre, dia, cada_meses) VALUES ('Agua', 5, 0)")
    _rechaza(conn, "INSERT INTO gastos_fijos(nombre, dia, mes_inicio) VALUES ('Agua', 5, '2026-13')")
    _rechaza(conn, "INSERT INTO gastos_fijos(nombre, dia, valor_aprox) VALUES ('Agua', 5, -1)")
    _rechaza(conn, "INSERT INTO gastos_fijos(nombre, dia, categoria_id) VALUES ('Agua', 5, 9999)")
    # conciliaciones (F05)
    _rechaza(conn, "INSERT INTO conciliaciones(fecha) VALUES ('2026-3-10')")
    _rechaza(conn, "INSERT INTO conciliacion_guias(fecha, guia) VALUES ('2026-03-11', 'G1')")   # sin conciliacion
    # verificaciones_saldo (F11)
    _rechaza(conn, "INSERT INTO verificaciones_saldo(cuenta_id, fecha, saldo_programa, saldo_real, diferencia) "
                   "VALUES (?, '2026-03-10', 100, 150, 40)", (nequi,))                    # diferencia mal calculada
    _rechaza(conn, "INSERT INTO verificaciones_saldo(cuenta_id, fecha, saldo_programa, saldo_real, diferencia) "
                   "VALUES (?, '2026-02-30', 100, 150, 50)", (nequi,))
    # meses_cerrados (F14)
    _rechaza(conn, "INSERT INTO meses_cerrados(anio, mes) VALUES (2026, 13)")
    _rechaza(conn, "INSERT INTO meses_cerrados(anio, mes) VALUES (1999, 1)")
    _rechaza(conn, "INSERT INTO meses_cerrados(anio, mes, totales) VALUES (2026, 1, 'no es JSON')")
    # columnas nuevas
    _rechaza(conn, "INSERT INTO usuarios(usuario, nombre, clave_hash, sesiones_desde) VALUES ('u', 'U', 'x', '2026-03-10')")
    _rechaza(conn, "INSERT INTO adjuntos(nombre, ruta, borrado_en) VALUES ('a', 'a', 'ayer')")
    _rechaza(conn, "INSERT INTO adjuntos(nombre, ruta, borrado_en, borrado_por) "
                   "VALUES ('a', 'a', '2026-03-10 10:00:00', 999)")
    _rechaza(conn, "INSERT INTO movimientos(fecha, tipo, cuenta_id, valor, saldado_lote) "
                   "VALUES ('2026-03-10', 'ingreso', 1, 1000, 'lote-1')")                    # no es credito
    _rechaza(conn, "INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, gasto_fijo_id) "
                   "VALUES ('2026-03-10', 'ingreso', 1, ?, 1000, ?)", (envios, gasto_fijo))   # solo gastos
    _rechaza(conn, "INSERT INTO movimientos(fecha, tipo, cuenta_id, valor, token_envio) "
                   "VALUES ('2026-03-10', 'ingreso', 1, 1000, 'corto')")

    with conn:
        conn.execute("INSERT INTO conciliaciones(fecha, guias_reporte, valor_reporte, cargada_por) "
                     "VALUES ('2026-03-10', 2, 23000, 1)")
        conn.executemany("INSERT INTO conciliacion_guias(fecha, guia, valor) VALUES ('2026-03-10', ?, ?)",
                         [("G1", 15000), ("G2", 8000)])
        conn.execute("INSERT INTO verificaciones_saldo(cuenta_id, fecha, saldo_programa, saldo_real, diferencia, "
                     "usuario_id) VALUES (?, '2026-03-10', 100, 150, 50, 1)", (nequi,))
        conn.execute("INSERT INTO meses_cerrados(anio, mes, cerrado_por, totales) VALUES (2026, 2, 1, ?)",
                     ('{"ingresos": 1000, "egresos": 500}',))
        conn.execute("UPDATE usuarios SET sesiones_desde = '2026-03-10 08:00:00' WHERE id = 1")
        conn.execute("INSERT INTO adjuntos(nombre, ruta, borrado_en, borrado_por) "
                     "VALUES ('a.jpg', 'a.jpg', '2026-03-10 10:00:00', 1)")
        credito = conn.execute("INSERT INTO movimientos(fecha, tipo, valor, es_credito, saldado_lote) "
                               "VALUES ('2026-03-10', 'ingreso', 1000, 1, 'lote-1')").lastrowid
        pago = conn.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, gasto_fijo_id, "
                            "token_envio) VALUES ('2026-03-10', 'egreso', 1, ?, 90000, ?, 'token-0001')",
                            (servicios, gasto_fijo)).lastrowid
    _rechaza(conn, "INSERT INTO conciliacion_guias(fecha, guia) VALUES ('2026-03-10', 'G1')")   # guia repetida
    _rechaza(conn, "INSERT INTO meses_cerrados(anio, mes) VALUES (2026, 2)")                  # mes ya cerrado
    _rechaza(conn, "INSERT INTO movimientos(fecha, tipo, cuenta_id, valor, token_envio) "
                   "VALUES ('2026-03-10', 'ingreso', 1, 1000, 'token-0001')")                 # envio repetido (SER-01)
    assert conn.execute("SELECT saldado_lote FROM movimientos WHERE id = ?", (credito,)).fetchone()[0] == "lote-1"

    with conn:      # borrar la conciliacion borra sus guias; borrar el gasto fijo deja el pago sin enlace
        conn.execute("DELETE FROM conciliaciones WHERE fecha = '2026-03-10'")
        conn.execute("DELETE FROM gastos_fijos WHERE id = ?", (gasto_fijo,))
    assert conn.execute("SELECT COUNT(*) FROM conciliacion_guias").fetchone()[0] == 0
    assert conn.execute("SELECT gasto_fijo_id FROM movimientos WHERE id = ?", (pago,)).fetchone()[0] is None
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


# ---------------------------------------------------------------------------------------------------------------------
# Claves nuevas de config (app/claves_config.py)
# ---------------------------------------------------------------------------------------------------------------------
def test_lista_de_claves_nuevas():
    claves = [c.clave for c in claves_config.CLAVES_CONFIG_NUEVAS]
    assert len(claves) == len(set(claves))
    from app.seed import CONFIG_INICIAL
    assert not set(CONFIG_INICIAL) & set(claves)
    for c in claves_config.CLAVES_CONFIG_NUEVAS:
        assert c.tipo in claves_config.TIPOS, c.clave
        assert c.etiqueta and c.para_que and c.propuesta, c.clave
        assert claves_config.normalizar(c.clave, c.defecto) == c.defecto, c.clave      # el defecto es valido
        if c.tipo == "entero":
            assert c.minimo <= int(c.defecto) <= c.maximo, c.clave
    assert set(claves_config.NOMBRES_EDITABLES) == {c.clave for c in claves_config.CLAVES_CONFIG_NUEVAS if c.editable}
    assert "carpeta_respaldo_externo" not in claves_config.NOMBRES_EDITABLES


def test_leer_claves_nuevas(conn):
    assert claves_config.valores(conn) == {c: claves_config.DEFECTOS[c] for c in claves_config.NOMBRES_EDITABLES}
    assert claves_config.leer_entero(conn, "cartera_plazo_dias") == 30
    assert claves_config.leer_si_no(conn, "comprobante_automatico") is True
    assert claves_config.leer_si_no(conn, "puesta_en_marcha_oculta") is False
    assert claves_config.leer_permisos(conn) == {"informes": True, "bancos": True, "movimientos": True, "cartera": True}

    with conn:
        for clave, valor in [("cartera_plazo_dias", "45"), ("aviso_venta_desde", "$ 250.000"),
                             ("permisos_cajero", {"informes": False}), ("comprobante_automatico", "No"),
                             ("fecha_inicio_uso", "2026-03-10T08:00"), ("correo", "  ventas@prontoenvios.co "),
                             ("texto_recordatorio", "")]:
            db.set_config(conn, clave, claves_config.normalizar(clave, valor))
    assert claves_config.leer_entero(conn, "cartera_plazo_dias") == 45
    assert claves_config.leer_entero(conn, "aviso_venta_desde") == 250000
    assert claves_config.leer_permisos(conn) == {"informes": False, "bancos": True, "movimientos": True,
                                                 "cartera": True}
    assert claves_config.leer_si_no(conn, "comprobante_automatico") is False
    assert claves_config.leer(conn, "fecha_inicio_uso") == "2026-03-10"
    assert claves_config.leer(conn, "correo") == "ventas@prontoenvios.co"
    assert claves_config.leer(conn, "texto_recordatorio") == claves_config.TEXTO_RECORDATORIO   # vacio = de fabrica

    with conn:      # lo guardado danado no tumba el programa: se usa el valor por defecto
        db.set_config(conn, "cartera_plazo_dias", "muchos")
        db.set_config(conn, "permisos_cajero", "{roto")
    assert claves_config.leer_entero(conn, "cartera_plazo_dias") == 30
    assert all(claves_config.leer_permisos(conn).values())
    with pytest.raises(KeyError):
        claves_config.leer(conn, "clave_que_no_existe")
    with pytest.raises(KeyError):
        claves_config.leer_entero(conn, "correo")


@pytest.mark.parametrize("clave, valor", [
    ("cartera_plazo_dias", "0"), ("cartera_plazo_dias", "abc"), ("aviso_gasto_desde", "-5"),
    ("aviso_respaldo_dias", "100000"), ("correo", "sin arroba"), ("fecha_inicio_uso", "10/03/2026"),
    ("comprobante_automatico", "tal vez"), ("permisos_cajero", {"todo": True}),
    ("permisos_cajero", {"informes": "no"}), ("permisos_cajero", "[1, 2]"), ("telefono", "3" * 41),
    ("respaldo_externo_ultimo", "2026-03-10"),
])
def test_valores_de_config_que_no_sirven(clave, valor):
    with pytest.raises(ErrorValidacion):
        claves_config.normalizar(clave, valor)
