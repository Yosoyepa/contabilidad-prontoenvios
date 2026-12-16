-- Esquema de la base de datos (SQLite). Valores de dinero en pesos enteros (COP).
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
