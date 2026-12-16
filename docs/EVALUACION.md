# Evaluación: ¿adaptar un proyecto open source o construir desde cero?

Fecha de la investigación: 6 de diciembre de 2026.

## 1. Cómo se lleva hoy la contabilidad (lo que se encontró en los Excel)

### `CONTROL CAJA DIARIA.xlsx` (y sus copias (1)…(5), "..", "Copia de…")
* Un libro con **una hoja por día** (≈223 hojas: octubre 2024 → agosto 2025) más la hoja
  `FORMATO CUADRE DE CAJA` (formato impreso con firma).
* Cada hoja tiene tres bloques:
  1. **Guías vendidas**: `No. | GUIA | ORDEN | EFECTIVO | NEQUI 1 | NEQUI 2 | CRÉDITOS`.
     La columna ORDEN se usa para número de orden, recibo, cliente o descripción
     ("acompañamiento", "envío WhatsApp", "recibo 77261", el nombre de un cliente…).
  2. **Gastos**: `DETALLE | EFECTIVO | NEQUI` (cafetería, transporte, despachos, pagos a
     personas, envío de dinero a la propietaria, agua…), a veces con número de comprobante.
  3. **Cuadre**: `EFECTIVO − GASTOS − ENTREGAS = TOTAL`, `NEQUI`, `total día`.
* El formato cambió al menos 4 veces (oct-2024 sin columna de créditos y con "POR COBRAR"
  calculado a mano; nov-2024 con CRÉDITOS; ene-2025 con dos cuentas Nequi; jun-2025 con
  "total día").

### `INGRESOS Y EGRESOS JULIO - 2026.xlsm` (libro mensual)
* `menu` con botones (las macros **solo navegan entre hojas**; el botón
  "registro de clientes" nunca se programó).
* Hojas por día (`1`, `2`, `3-4`, …) con **CONTADOS** (`guía | Destino | Total |
  reseiver_name`, pegado del reporte de la plataforma) y **GASTOS** (`DETALLE | TOTAL`).
* `ingresos y egresos`: tabla por día con VENTAS, GASTOS, SALDO acumulado y columna
  BANCOS CAJA SOCIAL, más un **contador de billetes** (100.000 … 1.000).
* `control bancos`: entradas por guía/remitente (transferencias), salidas (pagos,
  GMF 4×1000, comprobantes) y saldo, con anotaciones de conciliación.
* `CUENTAS POR COBRAR`: créditos por mes (día, guía, destino, total, remitente).

### Reportes de la plataforma Certipostal (`report_*.csv`, ≈270 archivos en Descargas)
* Versión corta: `Guía; Destino; Total; sender_name; reseiver_name`.
* Versión completa: más de 150 columnas (estado, fecha de creación, tipo de servicio,
  remitente con documento y teléfono, destinatario, dirección, código de impresión…).
* También hay copias en `.xlsx` (por ejemplo `11.xlsx`, `28 noviembre.xlsx`).

## 2. Problemas detectados en los Excel (el programa los evita)

1. **Totales que no suman todas las filas.** Ejemplo: hoja `09-08-2025`, la fórmula de
   CRÉDITOS es `SUM(G19:G81)` y deja por fuera el crédito de $12.000 de la fila 13; la de
   NEQUI 2 es `SUM(F17:F81)` y omite las filas 2 a 16. El importador recalcula todo desde
   las filas y reporta cada diferencia.
2. **Fechas mal escritas en el nombre de la hoja**: `13-06-2005`, `24-03-2025` (está entre el
   23 y el 25 de abril), `04-03-2025` (abril), `08-07-2025` (agosto), `06052025` (junio),
   `22 y 24-01-2025` (febrero), `18y20-01-205`. El importador las corrige por contexto y
   las muestra para confirmar.
3. **Texto en columnas de dinero** (p. ej. "ENVIO WHATSAPP" en EFECTIVO).
4. **Caracteres dañados** por abrir CSV con la codificación equivocada (`PEQUEÃ‘O` →
   `PEQUEÑO`, `GuÃ­a` → `Guía`).
5. **Varias copias del mismo libro**: si se importan todas se duplicaría la información.
   El importador detecta días ya importados.
6. **El mismo cliente escrito de varias formas** (con tratamiento y un solo apellido en una hoja, con los dos
   nombres y los dos apellidos en otra), lo que impide saber cuánto debe cada cliente.

## 3. Proyectos open source revisados (datos de GitHub al 6-dic-2026)

| Proyecto | ★ | Licencia | Tecnología | Estado | Encaje con el negocio |
|---|---|---|---|---|---|
| Firefly III | 25.4k | AGPL-3.0 | PHP/Laravel + MySQL/SQLite | activo | Finanzas **personales**. Buenas reglas y adjuntos; sin caja diaria, cuadre, guías ni cartera por cliente. |
| Actual Budget | 30.7k | MIT | TypeScript | activo | Presupuesto personal por sobres. No aplica. |
| ezBookkeeping | 6.2k | MIT | Go + Vue | activo | Finanzas personales ligero, fotos por transacción e importación CSV. Modelo personal: habría que reescribir gran parte. |
| Akaunting | 10.4k | **BSL 1.1** (no es open source pleno) | PHP/Laravel + MySQL | activo | Contabilidad PyME genérica; licencia restrictiva y pesado para un PC de oficina. |
| Bigcapital | 4.3k | AGPL-3.0 | Node/React + MySQL + Redis (Docker) | activo | Partida doble completa; demasiado complejo para una caja diaria. |
| Dolibarr | 7.9k | GPL-3.0 | PHP + MySQL | activo | ERP modular con punto de venta y cierre de caja; enorme y obliga a tratar cada guía como "producto". |
| Open Source POS | 4.5k | MIT | PHP/CodeIgniter + MySQL | activo | POS con lector de código de barras y cuadres, pensado para inventario de productos, no para guías únicas. |
| ERPNext | 41.9k | GPL-3.0 | Python/Frappe | activo | ERP completo; requiere servidor Linux. |
| Odoo Community | 56.3k | LGPL-3.0 | Python | activo | ERP; muy pesado. |
| Frappe Books | 5.0k | AGPL-3.0 | Electron | **archivado** | Contabilidad de escritorio; ya no se mantiene. |
| Invoice Ninja | 10.7k | **Elastic License 2.0** | PHP/Laravel | activo | Facturación; licencia no open source. |
| Crater | 8.4k | AGPL-3.0 | PHP/Laravel | sin cambios desde ago-2024 | Facturación. |
| GnuCash | 4.4k | GPL | C (escritorio) | activo | Partida doble de escritorio; no se adapta al flujo de guías. |

Búsquedas en español ("control de caja", "ingresos egresos") y de sistemas de mensajería
("courier management system") solo devolvieron proyectos académicos o personales con
0–70 estrellas, en su mayoría **sin licencia** (legalmente no se pueden reutilizar) y sin
mantenimiento. El más cercano, *CajaPyme* (11★), no tiene licencia.

## 4. Decisión: construir desde cero, sobre bases probadas

1. **Ningún proyecto modela el flujo de un punto Certipostal**: guía → forma de pago
   (efectivo / Nequi 1 / Nequi 2 / crédito) → gastos del día → cuadre → cartera por cliente
   → informe mensual. En cualquier fork habría que escribir esa lógica igualmente.
2. **Adaptar un ERP** (Dolibarr, Akaunting, Bigcapital) implica mantener una copia de
   cientos de miles de líneas, con servidor web, PHP/Node, MySQL o Docker, que este PC no
   tiene; además la interfaz quedaría compleja para el personal.
3. **Las apps de finanzas personales** (Firefly III, ezBookkeeping) están bien hechas, pero
   su modelo es de "cuentas personales"; forzarlas cuesta más que construir.
4. **Licencias**: Akaunting (BSL) e Invoice Ninja (ELv2) tienen restricciones; las AGPL
   obligan a entregar el código a quien use el sistema por red.
5. **El importador de las plantillas propias es la parte más difícil** y no existe en
   ningún proyecto: hay que escribirlo de todos modos.

Lo que sí se toma de esos proyectos son **ideas** (no código):
* Reglas de categorización automática de gastos (Firefly III).
* Fotos/soportes adjuntos a cada movimiento (ezBookkeeping).
* Cuadre de caja por forma de pago con sobrante/faltante (Open Source POS, Dolibarr TakePOS).
* Importación con vista previa y opción de deshacer (Firefly III Data Importer).

### Base técnica elegida (todo con licencias MIT/BSD/Apache)
* **Python 3.14 portátil** dentro de la carpeta del programa (no se instala nada en Windows).
* **FastAPI + Uvicorn**: servidor local; se abre en el navegador. Puede usarse desde otros
  PCs o celulares de la oficina si se activa la red local.
* **SQLite**: toda la información en un solo archivo, fácil de copiar (copias de seguridad).
* **openpyxl**: lectura de los Excel antiguos y exportación de informes a Excel.
* **Alpine.js**: interfaz rápida sin herramientas de compilación.
* Escáner de documentos por **WIA** de Windows (sin drivers adicionales) y carpeta de
  escaneos; pistola de código de barras como teclado (no requiere configuración).
