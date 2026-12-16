"""Base v2: tablas y columnas de las funciones nuevas (F01, F05, F09, F10, F11, F13, F14), sesiones anulables (API-08),
soportes que se borran sin perder el archivo (API-03), marca contra envios repetidos (SER-01) y fechas siempre
AAAA-MM-DD en movimientos y cierres (SER-09, SER-16, FRO-09).

Las claves nuevas de config no van aqui: estan en app/claves_config.py con su valor por defecto.
Fechas: 'AAAA-MM-DD'; fecha y hora: 'AAAA-MM-DD HH:MM:SS' (hora local, como util.ahora()). Dinero: pesos enteros.
"""
from __future__ import annotations

import sqlite3

from . import agregar_columna

NOMBRE = "m0002_base_v2"

# Condiciones reutilizadas en las restricciones
_FECHA_HORA = "GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9] [0-9][0-9]:[0-9][0-9]:[0-9][0-9]'"

TABLAS = """
-- F10. Pagos que se repiten (internet, energia, agua...). El pago se reconoce por las palabras de `patron`
-- (mismo formato que reglas.patron, separadas por coma: 'internet*, claro') salvo que tenga alguna de `excluir`,
-- o por el enlace explicito movimientos.gasto_fijo_id.
CREATE TABLE IF NOT EXISTS gastos_fijos (
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (length(trim(nombre)) > 0),
  dia INTEGER NOT NULL CHECK (dia BETWEEN 1 AND 31),           -- dia del mes en que se paga (31 = ultimo dia)
  valor_aprox INTEGER NOT NULL DEFAULT 0 CHECK (valor_aprox >= 0),
  cada_meses INTEGER NOT NULL DEFAULT 1 CHECK (cada_meses BETWEEN 1 AND 12),
  mes_inicio TEXT CHECK (mes_inicio IS NULL OR (mes_inicio GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'
                                               AND substr(mes_inicio, 6, 2) BETWEEN '01' AND '12')),
                                                               -- 'AAAA-MM' del primer pago; con cada_meses dice que meses toca
  categoria_id INTEGER REFERENCES categorias(id),
  cuenta_id INTEGER REFERENCES cuentas(id),                    -- cuenta con la que se suele pagar
  patron TEXT,
  excluir TEXT,
  activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1)),
  creado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- F05. Comparacion de la caja de un dia con el reporte de Certipostal: que traia el reporte de ese dia.
-- Lo que falta o sobra se calcula en vivo contra los movimientos del dia (no se guarda).
CREATE TABLE IF NOT EXISTS conciliaciones (
  fecha TEXT NOT NULL PRIMARY KEY CHECK (fecha IS date(fecha)),
  archivo TEXT,                                                -- nombre del archivo del reporte
  importacion_id INTEGER REFERENCES importaciones(id) ON DELETE SET NULL,
  guias_reporte INTEGER NOT NULL DEFAULT 0 CHECK (guias_reporte >= 0),
  valor_reporte INTEGER NOT NULL DEFAULT 0 CHECK (valor_reporte >= 0),
  cargada_por INTEGER REFERENCES usuarios(id),
  cargada_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  revisada_por INTEGER REFERENCES usuarios(id),                -- quien dejo la observacion / dio por revisada
  revisada_en TEXT,
  observaciones TEXT
);

-- F05. Guias que traia el reporte de ese dia (el catalogo guias_plataforma se sobrescribe con cada reporte).
-- Al cargar otro reporte para el mismo dia: DELETE de estas filas y volver a insertar (no INSERT OR REPLACE en
-- conciliaciones: actualizar con ON CONFLICT(fecha) DO UPDATE).
CREATE TABLE IF NOT EXISTS conciliacion_guias (
  fecha TEXT NOT NULL REFERENCES conciliaciones(fecha) ON DELETE CASCADE,
  guia TEXT NOT NULL CHECK (length(trim(guia)) > 0),           -- normalizada con util.normalizar_guia
  valor INTEGER NOT NULL DEFAULT 0 CHECK (valor >= 0),
  PRIMARY KEY (fecha, guia)
);

-- F11. Verificacion del saldo de Nequi o banco contra lo que muestra la aplicacion.
CREATE TABLE IF NOT EXISTS verificaciones_saldo (
  id INTEGER PRIMARY KEY,
  cuenta_id INTEGER NOT NULL REFERENCES cuentas(id),
  fecha TEXT NOT NULL CHECK (fecha IS date(fecha)),            -- saldo al final de ese dia
  saldo_programa INTEGER NOT NULL,
  saldo_real INTEGER NOT NULL,
  diferencia INTEGER NOT NULL,
  punto_partida INTEGER NOT NULL DEFAULT 0 CHECK (punto_partida IN (0, 1)),  -- 1 = se tomo como nuevo saldo de partida
  observaciones TEXT,
  usuario_id INTEGER REFERENCES usuarios(id),
  creado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  CHECK (diferencia = saldo_real - saldo_programa)
);

-- F14. Meses cerrados: nadie crea, cambia ni anula movimientos con fecha de un mes cerrado (la regla va en los
-- servicios). Reabrir = borrar la fila, con motivo en la bitacora.
CREATE TABLE IF NOT EXISTS meses_cerrados (
  anio INTEGER NOT NULL CHECK (anio BETWEEN 2000 AND 2099),
  mes INTEGER NOT NULL CHECK (mes BETWEEN 1 AND 12),
  cerrado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  cerrado_por INTEGER REFERENCES usuarios(id),
  totales TEXT CHECK (totales IS NULL OR json_valid(totales)), -- JSON con los totales del informe al cerrar
  observaciones TEXT,
  PRIMARY KEY (anio, mes)
);
"""


def columnas_nuevas(conn: sqlite3.Connection) -> None:
    # F01: identifica los creditos que cerro cada «dar por pagados» (para mostrarlos y deshacerlos).
    agregar_columna(conn, "movimientos", "saldado_lote",
                    "TEXT CHECK (saldado_lote IS NULL OR (es_credito = 1 AND length(saldado_lote) BETWEEN 1 AND 64))")
    # F10: enlace explicito del pago con su gasto fijo.
    agregar_columna(conn, "movimientos", "gasto_fijo_id",
                    "INTEGER REFERENCES gastos_fijos(id) ON DELETE SET NULL "
                    "CHECK (gasto_fijo_id IS NULL OR tipo = 'egreso')")
    # SER-01: identificador que la pantalla genera al abrir un formulario; un segundo envio con el mismo token
    # encuentra el movimiento ya guardado en lugar de crear otro (indice unico ux_mov_token_envio).
    agregar_columna(conn, "movimientos", "token_envio",
                    "TEXT CHECK (token_envio IS NULL OR length(token_envio) BETWEEN 8 AND 100)")
    # API-08: las sesiones iniciadas antes de esta fecha y hora dejan de valer (salir, cambio de contrasena).
    agregar_columna(conn, "usuarios", "sesiones_desde", f"TEXT CHECK (sesiones_desde IS NULL OR sesiones_desde {_FECHA_HORA})")
    # API-03: borrar un soporte lo marca; el archivo sigue en el disco hasta que se depure.
    agregar_columna(conn, "adjuntos", "borrado_en", f"TEXT CHECK (borrado_en IS NULL OR borrado_en {_FECHA_HORA})")
    agregar_columna(conn, "adjuntos", "borrado_por", "INTEGER REFERENCES usuarios(id)")


INDICES = """
-- F13: historial por movimiento (o por dia, usuario...) y por fechas.
CREATE INDEX IF NOT EXISTS ix_bitacora_entidad ON bitacora(entidad, entidad_id);
CREATE INDEX IF NOT EXISTS ix_bitacora_fecha ON bitacora(fecha_hora);
-- F01: deshacer un «dar por pagados».
CREATE INDEX IF NOT EXISTS ix_mov_saldado_lote ON movimientos(saldado_lote) WHERE saldado_lote IS NOT NULL;
-- F10: pagos enlazados a un gasto fijo (y la llave foranea al borrar un gasto fijo).
CREATE INDEX IF NOT EXISTS ix_mov_gasto_fijo ON movimientos(gasto_fijo_id);
-- SER-01: un mismo envio no se guarda dos veces.
CREATE UNIQUE INDEX IF NOT EXISTS ux_mov_token_envio ON movimientos(token_envio) WHERE token_envio IS NOT NULL;
-- F19: «el comprobante 2997 ya se usó el 14 de julio».
CREATE INDEX IF NOT EXISTS ix_mov_comprobante ON movimientos(comprobante) WHERE comprobante IS NOT NULL;
-- F04: documentos del cliente en su ficha (y la llave foranea al unificar clientes).
CREATE INDEX IF NOT EXISTS ix_adj_tercero ON adjuntos(tercero_id);
-- F05 / F08 / F16: ¿en que reporte de Certipostal aparece esta guia?
CREATE INDEX IF NOT EXISTS ix_concguia_guia ON conciliacion_guias(guia);
-- F11: ultima verificacion de cada cuenta.
CREATE INDEX IF NOT EXISTS ix_verif_cuenta ON verificaciones_saldo(cuenta_id, fecha, id);
"""

# SER-09, SER-16, FRO-09: la fecha de un movimiento o de un cierre siempre es un dia real 'AAAA-MM-DD' entre 2000 y
# 2099. Los servicios ya la normalizan (util.normalizar_fecha); esto la protege de cualquier otro camino. Al cambiar
# una fila solo se revisa el valor que cambia (una fila vieja con otra fecha no impide, p. ej., cobrar el credito).
def _mala(c: str) -> str:
    return f"({c} IS NOT date({c}) OR {c} NOT BETWEEN '2000-01-01' AND '2099-12-31')"


_MENSAJE = "'Fecha no válida: use AAAA-MM-DD, con año entre 2000 y 2099.'"

FECHAS = f"""
CREATE TRIGGER IF NOT EXISTS tr_movimientos_fecha_valida BEFORE INSERT ON movimientos
WHEN {_mala("NEW.fecha")} OR (NEW.cobrado_en IS NOT NULL AND {_mala("NEW.cobrado_en")})
BEGIN SELECT RAISE(ABORT, {_MENSAJE}); END;

CREATE TRIGGER IF NOT EXISTS tr_movimientos_fecha_valida_cambio BEFORE UPDATE OF fecha, cobrado_en ON movimientos
WHEN (NEW.fecha IS NOT OLD.fecha AND {_mala("NEW.fecha")})
  OR (NEW.cobrado_en IS NOT OLD.cobrado_en AND NEW.cobrado_en IS NOT NULL AND {_mala("NEW.cobrado_en")})
BEGIN SELECT RAISE(ABORT, {_MENSAJE}); END;

CREATE TRIGGER IF NOT EXISTS tr_cierres_fecha_valida BEFORE INSERT ON cierres
WHEN {_mala("NEW.fecha")}
BEGIN SELECT RAISE(ABORT, {_MENSAJE}); END;

CREATE TRIGGER IF NOT EXISTS tr_cierres_fecha_valida_cambio BEFORE UPDATE OF fecha ON cierres
WHEN NEW.fecha IS NOT OLD.fecha AND {_mala("NEW.fecha")}
BEGIN SELECT RAISE(ABORT, {_MENSAJE}); END;
"""

# F09. Categorias de fabrica de la v2, tal como deben quedar (seed.py tiene las mismas para las bases nuevas).
# clave, nombre, tipo, reglas que se crean solo junto con la categoria, nombre de fabrica anterior.
# - "prestamos" ya existia en las bases creadas con una semilla reciente ("Préstamos (dinero prestado o devuelto)")
#   y no existe en las mas antiguas: se crea con sus reglas de fabrica o se le pone el nombre nuevo.
# - "corresponsales" es nueva y no trae reglas: la clasificacion la hace la persona (F09) o sus propias reglas.
CATEGORIAS = (
    ("prestamos", "Préstamos y anticipos", "egreso", ((15, ("prestamo*", "presto", "prestado*")),),
     "Préstamos (dinero prestado o devuelto)"),
    ("corresponsales", "Corresponsales y mensajeros", "egreso", (), None),
)


def categorias_de_fabrica(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT COUNT(*) FROM categorias").fetchone()[0] == 0:
        return      # base nueva: seed.sembrar() crea todas las categorias de fabrica despues de las migraciones
    for clave, nombre, tipo, reglas, nombre_anterior in CATEGORIAS:
        por_clave = conn.execute("SELECT id, nombre FROM categorias WHERE clave = ?", (clave,)).fetchone()
        por_nombre = conn.execute("SELECT id, clave FROM categorias WHERE nombre = ? AND tipo = ?",
                                  (nombre, tipo)).fetchone()
        if por_clave:
            # Se cambia el nombre solo si conserva el de fabrica (no se pisa un nombre que eligio la persona)
            if nombre_anterior and por_clave[1] == nombre_anterior and not por_nombre:
                conn.execute("UPDATE categorias SET nombre = ? WHERE id = ?", (nombre, por_clave[0]))
            continue
        if por_nombre:
            if por_nombre[1] is None:       # la persona ya la habia creado con ese nombre: se adopta
                conn.execute("UPDATE categorias SET clave = ? WHERE id = ?", (clave, por_nombre[0]))
            continue
        cat_id = conn.execute("INSERT INTO categorias(clave, nombre, tipo) VALUES (?, ?, ?)",
                              (clave, nombre, tipo)).lastrowid
        for prioridad, patrones in reglas:
            for patron in patrones:
                conn.execute("INSERT INTO reglas(patron, categoria_id, prioridad) VALUES (?, ?, ?)",
                             (patron, cat_id, prioridad))


PASOS = [TABLAS, columnas_nuevas, INDICES, FECHAS, categorias_de_fabrica]
