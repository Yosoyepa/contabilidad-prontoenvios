"""Cartera: abonos. Un pago de crédito puede pagar una parte de una guía, que queda con saldo hasta pagarla toda.

- pagos_creditos (nueva): lo que cada pago le dio a cada guía a crédito, una «parte»: pago, crédito, valor (mayor que
  0) y fecha (la del pago), con quién y cuándo. El saldo de una guía es su valor menos sus partes; queda pagada cuando
  sus partes suman su valor. La leen y la escriben app/services/abonos.py y quienes lo usan.
- Cada crédito pagado con un pago recibe una parte por su valor completo, con la fecha en que quedó pagado
  (cobrado_en): así ninguna cifra cambia (la cartera al cierre de cada mes, lo de cada cliente, la caja). Solo si el
  crédito no está anulado ni dado por pagado, tiene cobrado_en con una fecha y su pago es un ingreso vigente; lo demás
  queda como está, sin parte y con su pagado_con_id. El usuario de la parte es el del pago, si existe.
- cartera_enlaces (m0014) se rehace con la llave (credito_id, pago_id): una guía puede recibir varias ventas unidas al
  depurar la cartera. Las mismas columnas, en el mismo orden, y los mismos datos.
No cambia ningún movimiento.
"""
from __future__ import annotations

import sqlite3

from . import existe_tabla

NOMBRE = "m0018_abonos"

PAGOS_CREDITOS = """
CREATE TABLE IF NOT EXISTS pagos_creditos (
  id INTEGER PRIMARY KEY,
  pago_id INTEGER NOT NULL REFERENCES movimientos(id) ON DELETE CASCADE,
  credito_id INTEGER NOT NULL REFERENCES movimientos(id) ON DELETE CASCADE,
  valor INTEGER NOT NULL CHECK (valor > 0),
  fecha TEXT NOT NULL CHECK (fecha IS date(fecha)),
  creado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  creado_por INTEGER REFERENCES usuarios(id),
  UNIQUE (pago_id, credito_id)
);
CREATE INDEX IF NOT EXISTS ix_pagos_creditos_credito ON pagos_creditos(credito_id, fecha);
"""

# La fecha en que el crédito quedó pagado (cobrado_en, la que usa la cartera al cierre); si no es una fecha, la del pago
_FECHA = ("CASE WHEN substr(c.cobrado_en, 1, 10) IS date(substr(c.cobrado_en, 1, 10)) THEN substr(c.cobrado_en, 1, 10) "
          "WHEN substr(p.fecha, 1, 10) IS date(substr(p.fecha, 1, 10)) THEN substr(p.fecha, 1, 10) END")

PARTES_DE_LOS_PAGADOS = f"""
INSERT INTO pagos_creditos (pago_id, credito_id, valor, fecha, creado_en, creado_por)
SELECT c.pagado_con_id, c.id, c.valor, {_FECHA},
       COALESCE(p.creado_en, datetime('now', 'localtime')),
       (SELECT u.id FROM usuarios u WHERE u.id = p.creado_por)
FROM movimientos c JOIN movimientos p ON p.id = c.pagado_con_id
WHERE c.es_credito = 1 AND c.valor > 0 AND c.anulado = 0 AND c.cobrado_en IS NOT NULL AND c.saldado_lote IS NULL
  AND p.anulado = 0 AND p.tipo = 'ingreso' AND p.es_credito = 0
  AND {_FECHA} IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM pagos_creditos x WHERE x.pago_id = c.pagado_con_id AND x.credito_id = c.id)
ORDER BY c.pagado_con_id, c.id;
"""

ENLACES_NUEVA = """
CREATE TABLE cartera_enlaces_nueva (
  credito_id INTEGER NOT NULL REFERENCES movimientos(id) ON DELETE CASCADE,
  pago_id INTEGER NOT NULL REFERENCES movimientos(id) ON DELETE CASCADE,
  categoria_antes INTEGER REFERENCES categorias(id) ON DELETE SET NULL,
  lote TEXT,
  creado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  creado_por INTEGER REFERENCES usuarios(id),
  PRIMARY KEY (credito_id, pago_id)
)"""

_COLUMNAS_ENLACES = "credito_id, pago_id, categoria_antes, lote, creado_en, creado_por"


def _llave_primaria(conn: sqlite3.Connection, tabla: str) -> list[str]:
    return [r[1] for r in sorted((r for r in conn.execute(f"PRAGMA table_info({tabla})") if r[5]), key=lambda r: r[5])]


def enlaces_con_llave_doble(conn: sqlite3.Connection) -> None:
    """cartera_enlaces con la llave (credito_id, pago_id), con el procedimiento de SQLite para cambiar una tabla."""
    if existe_tabla(conn, "cartera_enlaces") and _llave_primaria(conn, "cartera_enlaces") == ["credito_id", "pago_id"]:
        return
    conn.execute(ENLACES_NUEVA)
    if existe_tabla(conn, "cartera_enlaces"):
        conn.execute(f"INSERT INTO cartera_enlaces_nueva ({_COLUMNAS_ENLACES}) "
                     f"SELECT {_COLUMNAS_ENLACES} FROM cartera_enlaces ORDER BY rowid")
        conn.execute("DROP TABLE cartera_enlaces")
    conn.execute("ALTER TABLE cartera_enlaces_nueva RENAME TO cartera_enlaces")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_cartera_enlaces_pago ON cartera_enlaces(pago_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_cartera_enlaces_lote ON cartera_enlaces(lote)")


PASOS = [PAGOS_CREDITOS, PARTES_DE_LOS_PAGADOS, enlaces_con_llave_doble]
