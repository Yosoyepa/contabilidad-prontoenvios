"""Cartera: deshacer lo que hace «Depurar la cartera importada» (F01).

- cartera_lotes: cada vez que se unen pagos con su crédito, se dan por pagados créditos antiguos o se asigna cliente a
  varios créditos queda un lote: identificador, tipo, resumen (JSON), quién y cuándo, y deshecho_en al deshacerlo.
  Los créditos dados por pagados llevan el lote en movimientos.saldado_lote (columna de m0002_base_v2).
- cartera_enlaces: por cada crédito unido con un pago que ya existía (el pago de Excel que se anotó como venta), el
  pago y la categoría que tenía ese pago antes de pasar a «Recaudo de cartera», para devolvérsela al deshacer.
Solo agrega tablas e índices nuevos: no cambia nada de lo que ya existe.
"""
from __future__ import annotations

NOMBRE = "m0014_cartera"

TABLAS = """
CREATE TABLE IF NOT EXISTS cartera_lotes (
  lote TEXT PRIMARY KEY CHECK (length(lote) BETWEEN 1 AND 64),
  tipo TEXT NOT NULL CHECK (tipo IN ('enlazar', 'saldar', 'asignar')),
  resumen TEXT,
  creado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  creado_por INTEGER REFERENCES usuarios(id),
  deshecho_en TEXT,
  deshecho_por INTEGER REFERENCES usuarios(id)
);
CREATE TABLE IF NOT EXISTS cartera_enlaces (
  credito_id INTEGER PRIMARY KEY REFERENCES movimientos(id) ON DELETE CASCADE,
  pago_id INTEGER NOT NULL REFERENCES movimientos(id) ON DELETE CASCADE,
  categoria_antes INTEGER REFERENCES categorias(id) ON DELETE SET NULL,
  lote TEXT,
  creado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  creado_por INTEGER REFERENCES usuarios(id)
);
CREATE INDEX IF NOT EXISTS ix_cartera_enlaces_pago ON cartera_enlaces(pago_id);
CREATE INDEX IF NOT EXISTS ix_cartera_enlaces_lote ON cartera_enlaces(lote);
CREATE INDEX IF NOT EXISTS ix_cartera_lotes_tipo ON cartera_lotes(tipo, creado_en);
"""

PASOS = [TABLAS]
