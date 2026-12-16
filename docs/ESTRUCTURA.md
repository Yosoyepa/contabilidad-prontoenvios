# Estructura de la capa web

Guía para quien mantiene el programa: dónde está cada pantalla y cada ruta, qué recibe toda plantilla, cómo se
manejan los errores y la seguridad, y cómo agregar una pantalla, una ruta o un cambio de la base de datos.

Tecnología: FastAPI + plantillas Jinja2 + Alpine.js en el navegador + SQLite. Todo corre en el computador del
negocio; nada sale a internet.

## 1. Arranque y orden de las capas

`app/main.py` → `create_app(settings)`:

1. `settings.ensure_dirs()` y `db.inicializar(db_path, respaldos_dir)` (crea la base o aplica los cambios
   pendientes; ver la sección 8).
2. Crea la aplicación sin documentación automática (`/docs`, `/redoc` y `/openapi.json` no existen) y baja el
   intervalo de relevo entre hilos (`sys.setswitchinterval(0.0005)`, REN-03).
3. Middlewares, de afuera hacia adentro:
   `CabecerasDeSeguridad` → `LimiteDeEnvio` → `ErroresInesperados` → `SessionMiddleware` → rutas.
4. Monta `/static` e incluye los routers **solo** (`main.incluir_routers`): todo módulo de `app/web/` que defina
   `router` (y `publico`, sus rutas sin sesión, antes que `router`), en orden de nombre, menos los módulos de apoyo
   `comun`, `deps`, `errores`, `seguridad` y `subidas` (`main.MODULOS_DE_APOYO`). Para un área nueva basta con crear
   `app/web/<area>.py`: `app/main.py` no se toca.
5. `errores.registrar(app)`: respuestas de error en español.

Todos los routers, salvo los `publico` (hoy solo `sesion.publico`: `/login`, `/primer-uso` y sus pasos para
recuperar una copia, `/salir`, `/salud`, `/favicon.ico`, `POST /api/sesion/ingresar` y restablecer la contraseña),
exigen sesión: `APIRouter(dependencies=[Depends(usuario_actual)])`.

## 2. Módulos

### De apoyo y compartidos (`app/web/`)

| Módulo | Qué tiene |
|---|---|
| `comun.py` | Plantillas Jinja2 (`templates`), filtros `pesos`, `fecha_corta`, `fecha_larga`, `marca_tiempo`, `valor_en_letras`, función `estatico()`, el `MENU` (`menu_para()`, `puede_ver()`, `titulo_de()`, `TITULOS_FUERA_DEL_MENU`), `Negocio`, `permisos_para()`, `copia_de_seguridad()`, `render()`, `render_bloque()` y `pagina()` (contrato de la sección 4), y `json_en_hilo()` para las respuestas JSON grandes (sección 10.9). |
| `deps.py` | Dependencias: `get_conn`, `settings`, `usuario_actual`, `usuario_de`, `iniciar_sesion`, `requiere_admin`, `requiere_permiso`, `tiene_permiso`, `mensaje_sin_permiso`, `desde_este_computador`, `solo_este_computador`, `fecha_valida`, `verificar_dia_abierto`, `verificar_dia_guardado`, `mensaje_dia_cerrado` (la frase del día cerrado, la misma en todas las pantallas), `valor_razonable`, `movimiento_completo`, `carpeta_para`, `destino_seguro`, y `Rechazo` (error con datos para la pantalla). Sesión de 14 horas desde la última actividad. |
| `errores.py` | Manejadores de error, página de error y middleware `ErroresInesperados` (sección 5). |
| `seguridad.py` | `CabecerasDeSeguridad`, `LimiteDeEnvio`, `FrenoDeIngreso` (sección 6). |
| `subidas.py` | Lectura de archivos subidos con límite, archivos para importar (`guardar_para_importar`, `ruta_token`, `descartar`) y acceso al importador. |
| `sesion.py` | Entrar (página y API), salir, primer uso (también recuperando una copia de seguridad), restablecer la contraseña, cambio de la propia contraseña, `GET /salud` y `GET /favicon.ico` (públicas). |
| `catalogos.py` | Lo que piden todas las pantallas: catálogos, categoría sugerida y búsqueda rápida de clientes (con lo que deben, sección 10.8). |
| `adjuntos.py` | Soportes (fotos y PDF): listar, subir, ver y borrar. `respuesta_archivo()` y `guardar_soportes()` los usa también `admin.py` (escáner). |
| `buscar.py` | Búsqueda global de la barra superior (`GET /api/buscar`). |
| `pendientes.py` | Lista de pendientes y su conteo para el menú. |
| `escritorio.py` | Diálogos de Windows para elegir carpeta o archivo y abrir carpetas del programa (solo administradora). |
| `muestra.py` | `/muestra` y `/imprimir/muestra` (páginas de muestra de Base visual). |

### Qué archivo es de qué área

Cada área tiene sus archivos: pantalla, JavaScript, hoja de estilos, servicios, revisiones de Pendientes y pruebas
(la sección 3 los trae todos, con sus rutas, sus claves de configuración y lo que deja en la bitácora).
`tests/rutas/<modulo>.txt` es del área dueña del módulo. Un archivo de otra área o de las partes comunes no se cambia
de paso: el cambio se pide a quien lo mantiene, pensando en todas las pantallas que lo usan.

| Área | Rutas (`app/web/`) | Sección |
|---|---|---|
| Inicio | `app/web/inicio.py` | 3.1 |
| Caja del día | `app/web/caja.py` | 3.2 |
| Caja · mes y comparación con Certipostal | `app/web/calendario.py` | 3.3 |
| Movimientos, Buscar guía y Clasificar gastos | `app/web/movimientos.py`, `app/web/guias.py` | 3.4 |
| Cartera y Clientes | `app/web/cartera.py` | 3.5 |
| Bancos y Nequi | `app/web/cuentas.py` | 3.6 |
| Informes y meses cerrados | `app/web/informes.py`, `app/web/meses.py` | 3.7 |
| Configuración | `app/web/admin.py` | 3.8 |
| Copias de seguridad, Historial y Ayuda | `app/web/copias.py`, `app/web/historial.py`, `app/web/ayuda.py` | 3.9 |
| Importar | `app/web/importar.py` | 3.10 |
| Partes comunes | `app/web/sesion.py`, `app/web/adjuntos.py`, `app/web/catalogos.py`, `app/web/buscar.py`, `app/web/pendientes.py`, `app/web/escritorio.py`, `app/web/muestra.py` | 3.11 |

Lo que no es de ningún área:

| Quién | Archivos |
|---|---|
| Servicios compartidos | `app/main.py`, `app/db.py`, `app/util.py`, `app/config.py`, `app/claves_config.py` (claves nuevas solo aquí), `app/seed.py`, `app/migraciones/`, `app/servidor.py`, `run.py`; en `app/services/`: `movimientos.py`, `abonos.py`, `periodos.py`, `pendientes.py`, `pendientes_base.py`, `buscar.py`, `escritorio.py`, `auth.py`, `recuperar_clave.py`, `terceros.py`, `adjuntos.py`; en `app/web/`: `comun.py`, `deps.py`, `errores.py`, `seguridad.py`, `subidas.py` y los módulos de la sección 3.11; `conftest.py`, `docs/ESTRUCTURA.md` |
| Base visual | `base.html`, `_suelta.html`, `_componentes.html`, `_documento.html`, `_iconos.html`, `login.html`, `primer_uso.html`, `error.html`, `muestra.html`, `imprimir_muestra.html`, `static/css/sistema.css`, `static/img/`, `static/fonts/`, `docs/INTERFAZ.md` (parte visual) |
| Interacción | `static/js/app.js`, `static/js/modales.js`, `_modales.html`, `_dialogos.html`, `_buscador.html`, `tests/navegador/pruebas-nucleo.html`, `docs/INTERFAZ.md` (JavaScript común) |
| Nadie (no se toca) | `app/ventana.py` (motor de la ventana), `app/schema.sql` (versión 1), `lanzador/` |
| Instalador y modo caja (guía en `docs/INSTALADOR.md`) | `instalador/` (`construir.py` arma el paquete; `instalar.py`, `motor.py`, `sistema.py`, `interfaz/`), `app/red.py` (buscar el computador principal), `[puesto]` de `config.ini`; pruebas `test_instalador.py`, `test_puesto.py`, `test_red.py` |

`static/js/app.js` es común a todas las pantallas: `api()` (llamadas JSON con el mensaje de error del servidor),
`avisar()` y `avisarError()`, `confirmar()`, formato de pesos y fechas (`pesos`, `fechaCorta`, `fechaLarga`,
`marcaTiempo`, con la misma salida que los filtros del servidor), atajos de teclado, lector de códigos (pistola),
buscador, panel de ayuda y utilidades; `static/js/modales.js`, el editor de movimientos y los soportes (guía completa en
`docs/INTERFAZ.md`).

## 3. Áreas: archivos, rutas, servicios, claves y bitácora

Una subsección por área. **Rutas**: todas las `GET` responden también `HEAD`; las `/api/...` responden JSON y las
demás, páginas o archivos. Cada módulo con rutas tiene su inventario `tests/rutas/<modulo>.txt` (`METODO RUTA
funcion`, una por renglón; `#` comenta), que `tests/test_estructura_web.py::test_inventario_de_rutas_por_area`
compara con la aplicación; `tests/test_rutas_unicas.py` revisa que cada router se incluya una vez, que ningún método y
ruta se repita ni quede tapado por otro anterior, y que lo que enlazan las plantillas, el JavaScript y el servidor
exista. Si agrega, quita o mueve una ruta, cambie el archivo de su módulo y la tabla de su área aquí
(`tests/test_estructura_web.py` compara las dos). **Claves de configuración**: las de la tabla `config` (sección 8,
punto 7). **Bitácora**: `acción` / `entidad` de cada `db.bitacora(...)`; la frase que ve la persona sale de
`services/historial.py`. `GET /static/{archivo}` (archivos fijos) lo monta `app/main.py`.

### 3.1 Inicio

La página principal: lo de hoy, el mes, la cartera y los saldos, la lista de pendientes y la puesta en marcha (F06),
según lo que puede ver cada persona.

- **Archivos**: `app/web/inicio.py`; `inicio.html`; `js/inicio.js`; `css/paginas/inicio.css`
- **Servicios**: `services/tablero.py` (`calcular`: los bloques del tablero, con el día solo para el cajero sin la
  casilla «informes»), `services/puesta_en_marcha.py` (los siete pasos: `calcular`, `marcar`, `ocultar`); lee
  `services/caja.py`, `cartera.py`, `cuentas.py` e `informes.py`, y la lista de `GET /api/pendientes`
- **Claves de configuración**: `puesta_en_marcha_oculta`, `puesta_en_marcha_marcas` y `pistola_probada` (las escribe);
  lee `cartera_depurada`, `carpeta_respaldo_externo`, `respaldo_externo_ultimo` y los datos del negocio para deducir
  los pasos
- **Bitácora**: `puesta_en_marcha_mostrar`, `puesta_en_marcha_ocultar`, `puesta_en_marcha_paso` / `puesta_en_marcha`
- **Pruebas**: `test_inicio_frases_con_punto.py`, `test_inicio_pantalla.py`, `test_inicio_puesta_en_marcha.py`,
  `test_inicio_tablero.py`

Rutas (`tests/rutas/inicio.txt`):

| Ruta | Módulo | Función |
|---|---|---|
| `GET /` | `inicio.py` | `pagina_inicio` |
| `GET /api/tablero` | `inicio.py` | `tablero` |
| `GET /api/puesta-en-marcha` | `inicio.py` | `ver_puesta_en_marcha` |
| `PUT /api/puesta-en-marcha/pasos/{clave}` | `inicio.py` | `marcar_paso` |
| `PUT /api/puesta-en-marcha/oculta` | `inicio.py` | `ocultar_puesta_en_marcha` |

### 3.2 Caja del día

Registrar ventas, créditos, pagos de créditos, gastos y entregas (con la pistola o a mano), la base, el cuadre al
cerrar, la reapertura, la hoja del día y el comprobante de egreso (F19).

- **Archivos**: `app/web/caja.py`; `caja.html`, `imprimir_caja.html`, `imprimir_comprobante.html`; `js/caja.js`;
  `css/paginas/caja.css`. La comparación con el reporte de Certipostal la trae de Caja · mes (`_caja_reporte.html`,
  `js/caja_reporte.js`, `css/paginas/caja_reporte.css`)
- **Servicios**: `services/caja.py` (`resumen_dia`, `guardar_base`, `cerrar`, `reabrir`, `denominaciones`,
  `cuenta_caja`, `es_entrega`), `services/comprobantes.py` (`siguiente`, `usos`, `para_imprimir`); usa
  `conciliacion.resumen` (estado frente al reporte) y, después de cerrar, `respaldo.copia_tras_cierre` en segundo
  plano. Lo que se registra va por `POST /api/movimientos` (sección 3.4)
- **Claves de configuración**: `denominaciones` (billetes y monedas del conteo), `aviso_venta_desde`,
  `aviso_gasto_desde` (F16), `comprobante_automatico` (F19) y `respaldo_automatico` (copia al cerrar)
- **Bitácora**: `base_caja`, `cerrar_caja`, `reabrir_caja` / `cierre`
- **Pendientes**: `caja_sin_comparar` (`services/pendientes_caja.py`); `caja_sin_cerrar` y `diferencias_caja` son de
  `pendientes_base.py`
- **La base y los cambios después del cierre** (QA1-cifras-01 y -02): `resumen_dia` trae `ultimo_cierre {fecha, queda,
  cambio}` (`cambio`: el efectivo que entró o salió ese día después de contarlo, que va en la base propuesta),
  `cambios_tras_cierre` (el día cambió) y `base_tras_cierre {base_al_cerrar, base_ahora, diferencia_al_cerrar,
  diferencia_ahora}` (se cerró con la base que se proponía y hoy la propuesta es otra). `caja.bases_tras_cierre(conn,
  desde, hasta)` da lo mismo para un rango: la vista Mes (`calendario.mes`, `diferencias`) y Pendientes
  (`caja_cambio_tras_cierre`, `diferencias_caja`) usan `diferencia_ahora` y dicen «Cambió». `_cuadre` y
  `_cambios_tras_cierre` las usa también `calendario.py`: no cambiarles nombre ni argumentos
- **Pruebas**: `test_caja_comprobantes.py`, `test_caja_dia.py`, `test_caja_pantalla.py`, `test_caja_qa1.py`,
  `test_caja_ronda2.py`, `test_caja_mes_base_tras_cierre.py`

Rutas (`tests/rutas/caja.txt`) (`GET /caja/mes` sin el mes la toma `/caja/{fecha}` y lleva al mes de hoy):

| Ruta | Módulo | Función |
|---|---|---|
| `GET /caja` | `caja.py` | `pagina_caja` |
| `GET /caja/{fecha}` | `caja.py` | `pagina_caja_fecha` |
| `GET /imprimir/caja/{fecha}` | `caja.py` | `imprimir_caja` |
| `GET /imprimir/comprobante/{numero}` | `caja.py` | `imprimir_comprobante` |
| `GET /api/caja/diferencias` | `caja.py` | `caja_diferencias` |
| `GET /api/caja/{fecha}` | `caja.py` | `caja_dia` |
| `POST /api/caja/{fecha}/base` | `caja.py` | `caja_base` |
| `POST /api/caja/{fecha}/cerrar` | `caja.py` | `caja_cerrar` |
| `POST /api/caja/{fecha}/reabrir` | `caja.py` | `caja_reabrir` |
| `GET /api/comprobantes/siguiente` | `caja.py` | `comprobante_siguiente` |
| `GET /api/comprobantes/{numero}` | `caja.py` | `comprobante_usos` |

### 3.3 Caja · mes y comparación con Certipostal

La vista Mes de la caja (F07), las diferencias de cuadre y la comparación de la caja de un día con el reporte de
Certipostal (F05).

- **Archivos**: `app/web/calendario.py`; `caja_mes.html`, `_caja_reporte.html` (la comparación; la incluyen
  `caja_mes.html` y `caja.html`); `js/caja_mes.js`, `js/caja_reporte.js`; `css/paginas/caja_mes.css`,
  `css/paginas/caja_reporte.css`
- **Servicios**: `services/calendario.py` (`mes`, `diferencias`), `services/conciliacion.py` (`leer_archivo`,
  `guardar_reporte`, `comparar`, `resumen`, `agregar`, `usar_valor`, `usar_guia`, `dias_sin_comparar`); el archivo se
  lee con `importers/plataforma.py` y el catálogo de guías (`guias_plataforma`) se guarda con el importador
  (`runner.commit`)
- **Claves de configuración**: `aviso_diferencia_caja`
- **Bitácora**: `agregar_del_reporte`, `comparar_reporte`, `observacion_reporte`, `quitar_comparacion` /
  `conciliacion`. Agregar o corregir ventas desde la comparación deja además `crear` o `editar` / `movimiento`
- **Pruebas**: `test_calendario_api.py`, `test_calendario_cambios_tras_cierre.py`,
  `test_calendario_frases_con_punto.py`, `test_calendario_pantalla.py`, `test_calendario_pendientes.py`,
  `test_calendario_servicio.py`, `test_conciliacion_api.py`, `test_conciliacion_foco.py`,
  `test_conciliacion_servicio.py`

Rutas (`tests/rutas/calendario.txt`):

| Ruta | Módulo | Función |
|---|---|---|
| `GET /caja/mes/{mes}` | `calendario.py` | `pagina_mes` |
| `GET /api/calendario` | `calendario.py` | `api_calendario` |
| `GET /api/calendario/diferencias` | `calendario.py` | `api_diferencias` |
| `POST /api/conciliacion/otros-dias` | `calendario.py` | `api_otros_dias` |
| `GET /api/conciliacion/{fecha}` | `calendario.py` | `api_comparacion` |
| `POST /api/conciliacion/{fecha}/reporte` | `calendario.py` | `api_cargar_reporte` |
| `POST /api/conciliacion/{fecha}/observacion` | `calendario.py` | `api_observacion` |
| `POST /api/conciliacion/{fecha}/quitar` | `calendario.py` | `api_quitar` |
| `POST /api/conciliacion/{fecha}/agregar` | `calendario.py` | `api_agregar` |
| `POST /api/conciliacion/{fecha}/usar-valor` | `calendario.py` | `api_usar_valor` |
| `POST /api/conciliacion/{fecha}/usar-guia` | `calendario.py` | `api_usar_guia` |

### 3.4 Movimientos, Buscar guía y Clasificar gastos

El libro de movimientos (registrar, ver, editar, anular, restaurar, filtrar, exportar e imprimir), la consulta de una
guía (GU3, GU4) y clasificar gastos en lote (F09).

- **Archivos**: `app/web/movimientos.py`, `app/web/guias.py`; `movimientos.html`, `clasificar.html`, `guias.html`,
  `imprimir_movimientos.html`; `js/movimientos.js`, `js/clasificar.js`, `js/guias.js`; `css/paginas/movimientos.css`,
  `css/paginas/clasificar.css`, `css/paginas/guias.css`. El editor de un movimiento es común (`_modales.html`,
  `js/modales.js`)
- **Servicios**: `services/movimientos.py` (compartido: `crear`, `actualizar`, `anular`, `restaurar`, `limites`),
  `services/gastos.py` (`grupos`, `clasificar`, `deshacer`, `coincidencias_de_regla`, `reaplicar_regla`),
  `services/categorizar.py` (categoría sugerida y palabras clave), `services/buscar.py` (`condicion_movimientos`: el
  mismo filtro del buscador), `services/terceros.py`; `exporters/excel.py` (Excel de movimientos y piezas que usan los
  demás libros)
- **Claves de configuración**: ninguna propia
- **Bitácora**: `anular`, `crear`, `editar`, `restaurar` / `movimiento`; `clasificar`, `deshacer_clasificacion` /
  `gastos`; `reaplicar_regla` / `regla`; `crear` / `regla` al recordar una palabra clave (`services/categorizar.py`)
- **Pendientes**: `gastos_sin_clasificar` (`services/pendientes_gastos.py`); `gastos_sin_soporte` y `guias_repetidas`
  son de `pendientes_base.py`
- **Pruebas**: `test_movimientos_cartera_al_cierre.py`, `test_movimientos_guias.py`, `test_movimientos_migracion.py`,
  `test_movimientos_pantalla.py`, `test_movimientos_servidor.py`, `test_movimientos_soportes.py`,
  `test_gastos_clasificar.py`, `test_exportar.py`

Rutas (`tests/rutas/movimientos.txt`, `tests/rutas/guias.txt`):

| Ruta | Módulo | Función |
|---|---|---|
| `GET /movimientos` | `movimientos.py` | `pagina_movimientos` |
| `GET /movimientos/clasificar` | `movimientos.py` | `pagina_clasificar` |
| `GET /api/movimientos` | `movimientos.py` | `listar_movimientos` |
| `POST /api/movimientos` | `movimientos.py` | `crear_movimiento` |
| `GET /api/movimientos/exportar` | `movimientos.py` | `exportar_movimientos` |
| `GET /api/movimientos/{mov_id}` | `movimientos.py` | `ver_movimiento` |
| `PUT /api/movimientos/{mov_id}` | `movimientos.py` | `editar_movimiento` |
| `POST /api/movimientos/{mov_id}/anular` | `movimientos.py` | `anular_movimiento` |
| `POST /api/movimientos/{mov_id}/restaurar` | `movimientos.py` | `restaurar_movimiento` |
| `GET /imprimir/movimientos` | `movimientos.py` | `imprimir_movimientos` |
| `GET /api/gastos/grupos` | `movimientos.py` | `grupos_de_gastos` |
| `POST /api/gastos/clasificar` | `movimientos.py` | `clasificar_gastos` |
| `POST /api/gastos/deshacer` | `movimientos.py` | `deshacer_clasificacion` |
| `GET /api/reglas/{regla_id}/coincidencias` | `movimientos.py` | `coincidencias_de_regla` |
| `POST /api/reglas/{regla_id}/aplicar` | `movimientos.py` | `aplicar_regla` |
| `GET /guias` | `guias.py` | `pagina_guias` |
| `GET /api/guias` | `guias.py` | `buscar_guias` |
| `GET /api/guias/{codigo}` | `guias.py` | `consultar_guia` |

### 3.5 Cartera y Clientes

Los créditos pendientes por cliente, el pago de créditos, el recibo, el estado de cuenta, el recordatorio, depurar la
cartera importada (F01) y los clientes.

- **Archivos**: `app/web/cartera.py`; `cartera.html`, `cartera_depurar.html`, `clientes.html`,
  `imprimir_estado_cuenta.html`, `imprimir_recibo.html`; `js/cartera.js`, `js/cartera_depurar.js`, `js/clientes.js`;
  `css/paginas/cartera.css`, `css/paginas/clientes.css`
- **Servicios**: `services/cartera.py` (`resumen`, `detalle`, `cobrar`, `recibo` (el de un pago anulado sale marcado
  «ANULADO» con su fecha), `estado_cuenta`, `recordatorio`,
  `pagos_probables`, `enlazar_pagos`, `asignar_cliente`, `dar_por_pagados`, `deshacer_lote`, `terminar_depuracion`),
  `services/terceros.py` (compartido: buscar, ficha, parecidos, unificar, completar desde el reporte);
  `exporters/excel_cartera.py`
- **Claves de configuración**: `cartera_plazo_dias`, `texto_recordatorio` y `cartera_depurada` (la escribe
  `POST /api/cartera/depurar/terminar`)
- **Bitácora**: `asignar_cliente`, `deshacer_enlace`, `deshacer_pagados`, `enlazar_pagos`, `marcar_cartera_depurada`,
  `quitar_cliente`, `saldar_historico` / `cartera`; `borrar`, `copiar_del_reporte`, `crear`, `editar`, `unificar` /
  `tercero`. El pago de créditos deja `crear` / `movimiento`
- **Pendientes**: `depurar_cartera` (`services/pendientes_cartera.py`); `cartera_vencida` es de `pendientes_base.py`
- **Pruebas**: `test_cartera_abonos.py`, `test_cartera_api.py`, `test_cartera_cierres.py`, `test_cartera_depurar.py`,
  `test_cartera_servicio.py`, `test_clientes_api.py`, `test_terceros.py`

Rutas (`tests/rutas/cartera.txt`):

| Ruta | Módulo | Función |
|---|---|---|
| `GET /cartera` | `cartera.py` | `pagina_cartera` |
| `GET /cartera/depurar` | `cartera.py` | `pagina_depurar` |
| `GET /clientes` | `cartera.py` | `pagina_clientes` |
| `GET /imprimir/estado-cuenta/{tercero_id}` | `cartera.py` | `imprimir_estado_cuenta` |
| `GET /imprimir/recibo/{movimiento_id}` | `cartera.py` | `imprimir_recibo` |
| `GET /api/cartera` | `cartera.py` | `cartera` |
| `GET /api/cartera/exportar.xlsx` | `cartera.py` | `cartera_excel` |
| `GET /api/cartera/guia/{codigo}` | `cartera.py` | `cartera_guia` |
| `GET /api/cartera/cliente/{tercero_id}` | `cartera.py` | `cartera_cliente` |
| `GET /api/cartera/cliente/{tercero_id}/estado-cuenta` | `cartera.py` | `estado_cuenta` |
| `GET /api/cartera/cliente/{tercero_id}/estado-cuenta.xlsx` | `cartera.py` | `estado_cuenta_excel` |
| `GET /api/cartera/cliente/{tercero_id}/recordatorio` | `cartera.py` | `recordatorio` |
| `POST /api/cartera/cobrar` | `cartera.py` | `cartera_cobrar` |
| `POST /api/cartera/pago/{pago_id}/anular` | `cartera.py` | `cartera_anular_pago` |
| `POST /api/cartera/saldar-historico` | `cartera.py` | `cartera_saldar` |
| `GET /api/cartera/saldar-historico/vista-previa` | `cartera.py` | `cartera_saldar_vista` |
| `POST /api/cartera/saldar-historico/deshacer` | `cartera.py` | `cartera_deshacer` |
| `POST /api/cartera/depurar/deshacer` | `cartera.py` | `cartera_deshacer` |
| `GET /api/cartera/depurar` | `cartera.py` | `depurar_resumen` |
| `GET /api/cartera/depurar/pagos-probables` | `cartera.py` | `depurar_pagos_probables` |
| `POST /api/cartera/depurar/enlazar` | `cartera.py` | `depurar_enlazar` |
| `POST /api/cartera/desenlazar/{credito_id}` | `cartera.py` | `depurar_desenlazar` |
| `GET /api/cartera/sin-cliente` | `cartera.py` | `depurar_sin_cliente` |
| `POST /api/cartera/asignar-cliente` | `cartera.py` | `depurar_asignar` |
| `POST /api/cartera/depurar/terminar` | `cartera.py` | `depurar_terminar` |
| `GET /api/clientes` | `cartera.py` | `listar_clientes` |
| `GET /api/terceros` | `cartera.py` | `listar_terceros` |
| `GET /api/terceros/parecidos` | `cartera.py` | `terceros_parecidos` |
| `GET /api/terceros/{tid}/ficha` | `cartera.py` | `ficha_tercero` |
| `POST /api/terceros` | `cartera.py` | `crear_tercero` |
| `PUT /api/terceros/{tid}` | `cartera.py` | `editar_tercero` |
| `PATCH /api/terceros/{tid}` | `cartera.py` | `cambiar_tercero` |
| `DELETE /api/terceros/{tid}` | `cartera.py` | `borrar_tercero` |
| `POST /api/terceros/{tid}/completar-desde-reporte` | `cartera.py` | `completar_tercero` |
| `POST /api/terceros/unificar` | `cartera.py` | `unificar_terceros` |

Listas largas por partes (QA1-cifras-04): `GET /api/cartera/cliente/{tercero_id}?pagos=N` trae los N pagos más
recientes (100 si no se pide) y `n_pagos` (todos); los cobrados son los 200 más recientes y `n_cobrados` dice cuántos
hay. `GET /api/cartera/depurar?lotes=N` trae los N cambios más recientes de «Lo hecho» (30 si no se pide), `n_lotes` y
`lotes_vigentes`. `GET /api/cartera/depurar/pagos-probables` trae `cerrados {n, mensaje}` (o null) y, en cada par que
no se puede unir, `mes_cerrado` con el motivo (la regla de los meses cerrados después de la fecha: sección 10.1).

Depurar no une como abono: «Pagos que ya aparecen» no propone un pago de créditos de Cartera (tiene partes en
`pagos_creditos`, sea pago completo o abono) ni una guía con abonos, y `POST /api/cartera/depurar/enlazar` los deja en
`omitidos` con su motivo aunque se pidan a mano («Ese pago ya se registró en Cartera como pago de créditos.»; «Esta guía
tiene abonos por $ X: lo que falta se registra en Cartera.»).

Cada pago de `GET /api/cartera/cliente/{tercero_id}` trae `motivo_anular`: None si se puede anular, o la frase del 423
que respondería `POST /api/cartera/pago/{pago_id}/anular` (mes del pago cerrado; la caja de ese día cerrada, solo para
el cajero; un mes cerrado después). «Anular» de «Pagos recibidos» sale apagado con esa frase, como en el editor.

### 3.6 Bancos y Nequi

Los saldos de las cuentas, el extracto de cada una, los saldos iniciales, el ajuste al cuadre, la verificación de
saldos (F11) y crear o cambiar cuentas (desde Configuración › Cuentas).

- **Archivos**: `app/web/cuentas.py`; `cuentas.html`; `js/cuentas.js`; `css/paginas/cuentas.css`. La sección Cuentas
  de Configuración (`config/_cuentas.html`, `js/configuracion.js`) usa estas rutas
- **Servicios**: `services/cuentas.py` (`saldos`, `extracto`, `propuestas_partida`, `fijar_saldos_iniciales`,
  `ajustar_al_cuadre`, `verificar`, `verificaciones`, `guardar_cuenta`); `exporters/excel_cuentas.py`
- **Claves de configuración**: `aviso_verificacion_dias`
- **Bitácora**: `activar`, `ajustar_saldo_cuadre`, `crear`, `desactivar`, `editar`, `saldo_inicial`,
  `saldo_punto_partida`, `verificar_saldo` / `cuenta`
- **Pendientes**: `cuentas_sin_verificar` (`services/pendientes_cuentas.py`); `cuentas_sin_saldo` es de
  `pendientes_base.py`
- **Pruebas**: `test_cuentas_admin.py`, `test_cuentas_extracto.py`, `test_cuentas_pantalla.py`,
  `test_cuentas_saldos.py`, `test_cuentas_verificar.py`, `test_saldos_iniciales.py`

Rutas (`tests/rutas/cuentas.txt`) (`/api/cuentas/saldos-de-partida` y `?saldos=partida` son nombres internos: la
pantalla dice «Saldos iniciales»):

| Ruta | Módulo | Función |
|---|---|---|
| `GET /cuentas` | `cuentas.py` | `pagina_cuentas` |
| `GET /api/cuentas` | `cuentas.py` | `listar_cuentas` |
| `POST /api/cuentas` | `cuentas.py` | `crear_cuenta` |
| `POST /api/cuentas/saldos-iniciales` | `cuentas.py` | `guardar_saldos_iniciales` |
| `PUT /api/cuentas/{cuenta_id}` | `cuentas.py` | `editar_cuenta` |
| `GET /api/cuentas/saldos` | `cuentas.py` | `cuentas_saldos` |
| `GET /api/cuentas/saldos-de-partida` | `cuentas.py` | `cuentas_saldos_de_partida` |
| `GET /api/cuentas/{cuenta_id}/extracto` | `cuentas.py` | `cuentas_extracto` |
| `GET /api/cuentas/{cuenta_id}/extracto.xlsx` | `cuentas.py` | `cuentas_extracto_excel` |
| `GET /api/cuentas/{cuenta_id}/movimientos/{mov_id}` | `cuentas.py` | `cuentas_movimiento` |
| `POST /api/cuentas/{cuenta_id}/ajustar-al-cuadre` | `cuentas.py` | `ajustar_al_cuadre` |
| `GET /api/cuentas/{cuenta_id}/verificaciones` | `cuentas.py` | `cuentas_verificaciones` |
| `POST /api/cuentas/{cuenta_id}/verificar` | `cuentas.py` | `verificar_saldo` |

### 3.7 Informes y meses cerrados

El informe del mes y del año (con su Excel), el comparativo (F17), los pagos por persona (F09), el consecutivo de
comprobantes (F19), la revisión antes de cerrar, cerrar y reabrir el mes (F14), la carpeta del mes para el contador y
los documentos del informe y de las entregas (F12).

- **Archivos**: `app/web/informes.py`, `app/web/meses.py`; `informes.html`, `imprimir_informe.html`,
  `imprimir_entregas.html`; `js/informes.js`; `css/paginas/informes.css`
- **Servicios**: `services/informes.py` (`mensual`, `anual`, `comparativo`, `beneficiarios`, `comprobantes`,
  `entregas`, `revision`, `cartera_al`, `cantidad`), `services/periodos.py` (compartido, sección 10.1);
  `exporters/excel_informes.py`. Los gastos fijos del mes llegan de `GET /api/gastos-fijos/mes` (sección 3.8)
- **Claves de configuración**: `aviso_soporte_desde` y `aviso_verificacion_dias` (revisión antes de cerrar; en 0, su
  punto dice que el aviso está apagado en Configuración, como en Pendientes)
- **Bitácora**: `cerrar_mes`, `reabrir_mes` / `mes`
- **Pruebas**: `test_informes_abonos.py`, `test_informes_api.py`, `test_informes_cantidades.py`,
  `test_informes_excel.py`, `test_informes_impreso.py`, `test_informes_meses_sin_libro.py`, `test_informes_pantalla.py`, `test_informes_servicio.py`,
  `test_informes_sin_numero.py`, `test_periodos.py`

Rutas (`tests/rutas/informes.txt`, `tests/rutas/meses.txt`):

| Ruta | Módulo | Función |
|---|---|---|
| `GET /informes` | `informes.py` | `pagina_informes` |
| `GET /api/informes/mensual` | `informes.py` | `informe_mensual` |
| `GET /api/informes/mensual.xlsx` | `informes.py` | `informe_mensual_xlsx` |
| `GET /api/informes/mensual/revision` | `informes.py` | `informe_revision` |
| `GET /api/informes/anual` | `informes.py` | `informe_anual` |
| `GET /api/informes/anual.xlsx` | `informes.py` | `informe_anual_xlsx` |
| `GET /api/informes/anios` | `informes.py` | `informe_anios` |
| `GET /api/informes/comparativo` | `informes.py` | `informe_comparativo` |
| `GET /api/informes/beneficiarios` | `informes.py` | `informe_beneficiarios` |
| `GET /api/informes/comprobantes` | `informes.py` | `informe_comprobantes` |
| `GET /imprimir/informe/{anio}/{mes}` | `informes.py` | `imprimir_informe` |
| `GET /imprimir/entregas` | `informes.py` | `imprimir_entregas` |
| `GET /api/meses-cerrados` | `meses.py` | `listar_meses_cerrados` |
| `POST /api/meses/{anio}/{mes}/cerrar` | `meses.py` | `cerrar_mes` |
| `POST /api/meses/{anio}/{mes}/reabrir` | `meses.py` | `reabrir_mes` |
| `GET /api/meses/{anio}/{mes}/paquete` | `meses.py` | `paquete_mes` |

### 3.8 Configuración

Una página por sección (`/configuracion/{seccion}`): datos del negocio, avisos y plazos, cuentas, categorías y
palabras clave, gastos fijos (F10), usuarios y lo que ve el cajero, mi contraseña y escáner, pistola y conteo. Las
secciones Copias e Historial son de la sección 3.9.

- **Archivos**: `app/web/admin.py` (`SECCIONES`: clave, título, grupo y plantilla de cada sección);
  `configuracion.html` y `config/_negocio.html`, `_avisos.html`, `_cuentas.html`, `_categorias.html`,
  `_gastos_fijos.html`, `_usuarios.html`, `_mi_clave.html`, `_escaner.html`; `js/configuracion.js`;
  `css/paginas/configuracion.css`
- **Servicios**: `services/categorizar.py` (categorías y palabras clave), `services/gastos_fijos.py` (`listar`,
  `del_mes`, `sugerencias`, `enlazar`, `soltar`), `services/auth.py` (usuarios y contraseñas), `services/escaner.py`
  (escaneo de Windows, carpeta de escaneos, uso desde otro equipo); la sección Cuentas usa `services/cuentas.py` y el
  escáner guarda soportes con `services/adjuntos.py`
- **Claves de configuración**: las de siempre (`admin.CLAVES_CONFIG`): `nombre_negocio`, `descripcion_negocio`, `nit`,
  `ciudad`, `carpeta_escaneos`, `denominaciones`, `respaldo_automatico`; y las editables de `app/claves_config.py`:
  `direccion`, `telefono`, `correo`, `responsable`, `pie_documentos` (Negocio); `fecha_inicio_uso`,
  `aviso_soporte_desde`, `aviso_diferencia_caja`, `cartera_plazo_dias`, `aviso_respaldo_dias`,
  `aviso_verificacion_dias`, `aviso_venta_desde`, `aviso_gasto_desde`, `comprobante_automatico`, `texto_recordatorio`
  (Avisos y plazos, `admin.AVISOS`); `permisos_cajero` (Usuarios y permisos); `pistola_probada` (la prueba de la
  pistola, en Escáner). Todas se guardan con `PUT /api/config`
- **Bitácora**: `borrar`, `crear` / `regla`; `configurar` / `config`; `crear`, `editar` / `categoria`; `crear`,
  `editar` / `usuario`; `borrar`, `crear`, `editar` / `gasto_fijo`; `enlazar_gasto_fijo`, `soltar_gasto_fijo` /
  `movimiento`; el escáner deja `subir` / `adjunto`
- **Pendientes**: `gastos_fijos` y `gastos_fijos_valor` (`services/pendientes_config.py`)
- **Tecla de cada cuenta**: la guardada en `cuentas.atajo`, la que muestra y deja elegir la sección Cuentas, es la
  única: la caja (`js/caja.js`, `armarPagos`) y la ayuda (`app/web/ayuda.py`, `_teclas_pago`) la leen y no inventan
  otra; una cuenta «Sin tecla» se elige en la caja con un clic. F4 es siempre Crédito. «Agregar cuenta» propone la
  primera libre; `m0017_teclas_de_las_cuentas` guardó en las bases que ya existían la que la caja les daba (R2-09)
- **Pruebas**: `test_config_api.py`, `test_config_cuentas_sin_saldo_inicial.py`, `test_config_cuentas_teclas.py`,
  `test_config_escaner.py`, `test_config_pagina.py`, `test_gastos_fijos_api.py`, `test_gastos_fijos_servicio.py`,
  `test_gastos_fijos_sugerencias_boton.py`, `test_teclas_de_las_cuentas.py`

Rutas (`tests/rutas/admin.txt`):

| Ruta | Módulo | Función |
|---|---|---|
| `GET /configuracion` | `admin.py` | `pagina_configuracion` |
| `GET /configuracion/{seccion}` | `admin.py` | `pagina_seccion` |
| `GET /api/config` | `admin.py` | `ver_config` |
| `PUT /api/config` | `admin.py` | `guardar_config` |
| `GET /api/categorias` | `admin.py` | `listar_categorias` |
| `POST /api/categorias` | `admin.py` | `crear_categoria` |
| `PUT /api/categorias/{cat_id}` | `admin.py` | `editar_categoria` |
| `POST /api/reglas` | `admin.py` | `crear_regla` |
| `DELETE /api/reglas/{regla_id}` | `admin.py` | `borrar_regla` |
| `GET /api/reglas/probar` | `admin.py` | `probar_reglas` |
| `GET /api/usuarios` | `admin.py` | `listar_usuarios` |
| `POST /api/usuarios` | `admin.py` | `crear_usuario` |
| `PUT /api/usuarios/{uid}` | `admin.py` | `editar_usuario` |
| `POST /api/escaner/escanear` | `admin.py` | `escanear` |
| `GET /api/escaner/carpeta` | `admin.py` | `archivos_escaneados` |
| `GET /escaner/carpeta/{nombre}` | `admin.py` | `ver_escaneado` |
| `POST /api/escaner/carpeta/adjuntar` | `admin.py` | `adjuntar_desde_carpeta` |
| `GET /api/gastos-fijos` | `admin.py` | `listar_gastos_fijos` |
| `GET /api/gastos-fijos/mes` | `admin.py` | `gastos_fijos_del_mes` |
| `GET /api/gastos-fijos/sugerencias` | `admin.py` | `sugerir_gastos_fijos` |
| `POST /api/gastos-fijos/sugerencias` | `admin.py` | `agregar_sugerencias` |
| `POST /api/gastos-fijos` | `admin.py` | `crear_gasto_fijo` |
| `PUT /api/gastos-fijos/{gid}` | `admin.py` | `editar_gasto_fijo` |
| `DELETE /api/gastos-fijos/{gid}` | `admin.py` | `borrar_gasto_fijo` |
| `GET /api/gastos-fijos/{gid}/candidatos` | `admin.py` | `candidatos_de_pago` |
| `POST /api/gastos-fijos/{gid}/pagos` | `admin.py` | `enlazar_pago` |
| `DELETE /api/gastos-fijos/{gid}/pagos/{movimiento_id}` | `admin.py` | `soltar_pago` |

### 3.9 Copias de seguridad, Historial de cambios y Ayuda

Las copias (automática al abrir y al cerrar la caja, manual, segunda copia fuera del computador, recuperar y deshacer,
F02), el Historial de cambios (la bitácora en frases, F13) y la Ayuda con su panel «?» (F18).

- **Archivos**: `app/web/copias.py`, `app/web/historial.py`, `app/web/ayuda.py`; las secciones `config/_copias.html` y
  `config/_historial.html` de Configuración, `ayuda.html` y `ayuda/<tema>.html` (un tema por pantalla y por tarea;
  `ayuda/_partes.html`: piezas comunes); `js/config_copias.js`, `js/config_historial.js`, `js/ayuda.js`;
  `css/paginas/ayuda.css`
- **Servicios**: `services/respaldo.py` (`crear`, `automatico_si_corresponde` al arrancar (una base sin ninguna persona,
  con el primer uso sin terminar, no se copia), `copia_tras_cierre`,
  `copiar_a_externo`, `revisar`, `comparar`, `recuperar`, `deshacer`, `paquete_completo`, `estado`),
  `services/historial.py` (`frase`, `enlace`, `consultar`, `historia_de_movimiento`, `excel`; `CONOCIDAS` lista las
  acciones con frase propia); el primer uso con una copia está en `app/web/sesion.py`
- **Claves de configuración**: `respaldo_automatico`, `carpeta_respaldo_externo` y `respaldo_externo_ultimo` (las
  escribe el programa), `aviso_respaldo_dias`
- **Bitácora**: `clave_equivocada`, `copia_manual`, `descargar_copia`, `descargar_paquete`, `copia_fallida`,
  `recuperar_copia` / `copia`; `carpeta_copias` / `config`
- **Pendientes**: `copia_fallida`, `copia_vieja`, `copia_externa` (`services/pendientes_copias.py`)
- **Pruebas**: `test_copias_api.py`, `test_copias_pendientes.py`, `test_copias_primer_uso.py`,
  `test_copias_servicio.py`, `test_historial_api.py`, `test_historial_deshacer_regla.py`, `test_historial_frases.py`,
  `test_historial_soportes.py`, `test_ayuda_botones_cortos.py`, `test_ayuda_manual.py`, `test_ayuda_pagina.py`

Rutas (`tests/rutas/copias.txt`, `tests/rutas/historial.txt`, `tests/rutas/ayuda.txt`):

| Ruta | Módulo | Función |
|---|---|---|
| `GET /api/copias` | `copias.py` | `estado_copias` |
| `POST /api/copias` | `copias.py` | `copiar_ahora` |
| `POST /api/copias/externa` | `copias.py` | `segunda_copia_ahora` |
| `PUT /api/copias/carpeta-externa` | `copias.py` | `elegir_carpeta_externa` |
| `DELETE /api/copias/carpeta-externa` | `copias.py` | `quitar_carpeta_externa` |
| `GET /api/copias/paquete` | `copias.py` | `descargar_todo` |
| `GET /api/copias/{nombre}/descargar` | `copias.py` | `descargar_copia` |
| `POST /api/copias/desde-archivo/resumen` | `copias.py` | `resumen_archivo` |
| `POST /api/copias/desde-archivo/recuperar` | `copias.py` | `recuperar_archivo` |
| `GET /api/copias/{nombre}/resumen` | `copias.py` | `resumen_copia` |
| `POST /api/copias/{nombre}/recuperar` | `copias.py` | `recuperar_copia` |
| `POST /api/copias/deshacer` | `copias.py` | `deshacer_recuperacion` |
| `GET /api/historial` | `historial.py` | `ver_historial` |
| `GET /api/historial/excel` | `historial.py` | `excel_historial` |
| `GET /api/movimientos/{movimiento_id}/historia` | `historial.py` | `historia_de_movimiento` |
| `GET /ayuda` | `ayuda.py` | `pagina_ayuda` |
| `GET /ayuda/{tema}` | `ayuda.py` | `pagina_ayuda_tema` |
| `GET /ayuda/manual-de-uso.pdf` | `ayuda.py` | `manual_de_uso` |
| `POST /api/ayuda/abrir-manual` | `ayuda.py` | `abrir_manual` |

### 3.10 Importar

Traer los libros de Excel (caja diaria y libro mensual) y los reportes de Certipostal: subir o tomar de una ruta,
vista previa, confirmar, historial y deshacer (solo la administradora).

- **Archivos**: `app/web/importar.py` (los archivos subidos los guarda `app/web/subidas.py` con un nombre-token);
  `importar.html`; `js/importar.js`; `css/paginas/importar.css`
- **Servicios**: `app/importers/runner.py` (`preview`, `commit`, `deshacer`, `detalle`; omite los días de meses
  cerrados y los de antes que cambiarían su cartera al cierre, ver 10.1), `caja_diaria.py`, `mensual.py`,
  `plataforma.py` (reportes de Certipostal) y `common.py`
- **Claves de configuración**: ninguna
- **Bitácora**: `deshacer_importacion`, `importar`, `reemplazar_dias` / `importacion`; `anular` / `movimiento`
- **Pruebas**: `test_importar_avisos.py`, `test_importar_cartera_al_cierre.py`,
  `test_importar_correcciones.py`, `test_importar_nombres.py`, `test_importar_pantalla.py`,
  `test_importar_revision.py`, `test_importar_sin_nada_nuevo.py`, `test_importar_textos.py`, `test_importar_web.py`,
  `test_importers.py`

Rutas (`tests/rutas/importar.txt`):

| Ruta | Módulo | Función |
|---|---|---|
| `GET /importar` | `importar.py` | `pagina_importar` |
| `POST /api/importar/subir` | `importar.py` | `importar_subir` |
| `POST /api/importar/desde-ruta` | `importar.py` | `importar_desde_ruta` |
| `GET /api/importar/carpetas-sugeridas` | `importar.py` | `importar_carpetas_sugeridas` |
| `POST /api/importar/carpeta` | `importar.py` | `importar_listar_carpeta` |
| `POST /api/importar/vista-previa` | `importar.py` | `importar_vista_previa` |
| `POST /api/importar/confirmar` | `importar.py` | `importar_confirmar` |
| `GET /api/importaciones` | `importar.py` | `listar_importaciones` |
| `GET /api/importaciones/{importacion_id}` | `importar.py` | `detalle_importacion` |
| `POST /api/importaciones/{importacion_id}/deshacer` | `importar.py` | `deshacer_importacion` |

### 3.11 Partes comunes

Lo que usan todas las pantallas: entrar y salir, primer uso, soportes, catálogos, búsqueda global, pendientes, cuadros
de Windows y la muestra del sistema.

- **Archivos**: `app/web/sesion.py`, `app/web/adjuntos.py`, `app/web/catalogos.py`, `app/web/buscar.py`,
  `app/web/pendientes.py`, `app/web/escritorio.py`, `app/web/muestra.py`; `login.html`, `primer_uso.html` y
  `error.html` (sobre `_suelta.html`), `muestra.html`, `imprimir_muestra.html`
- **Servicios**: `services/auth.py`, `services/recuperar_clave.py`, `services/adjuntos.py`, `services/buscar.py`,
  `services/pendientes.py` y `pendientes_base.py`, `services/escritorio.py`, `services/terceros.py`,
  `services/categorizar.py` (secciones 10.3 a 10.8); `services/abonos.py` (los abonos de la cartera, sección 10.12)
- **Claves de configuración**: `nombre_negocio` y `fecha_inicio_uso` (al crear la administradora); `/api/catalogos`
  entrega `denominaciones` y `carpeta_escaneos`
- **Bitácora**: `cambiar_clave`, `cambio_de_persona`, `cerrar_sesion`, `iniciar_sesion`, `inicio_fallido`,
  `primer_uso`, `restablecer_clave`, `restablecer_clave_fallido`, `restablecer_clave_pedido` / `usuario`; `borrar`,
  `subir` / `adjunto`
- **Pendientes**: las revisiones base de `services/pendientes_base.py`: `caja_sin_cerrar`, `guias_repetidas`,
  `diferencias_caja`, `cartera_vencida`, `gastos_sin_soporte`, `cuentas_sin_saldo`
- **Pruebas**: `test_sesion.py`, `test_copias_sesion_sin_usuario.py`, `test_primer_uso_con_datos.py`, `test_seguridad.py`, `test_buscar.py`,
  `test_pendientes.py`, `test_escritorio.py`, `test_paginas_base.py`, `test_errores.py`, `test_servicios_sin_permiso.py`,
  `test_servicios_frases_con_punto.py`, `test_interaccion_avisos.py`; de los abonos, `test_abonos_modelo.py`,
  `test_saldo_abonos.py` y `test_migracion_abonos.py`

Rutas (`tests/rutas/sesion.txt`, `tests/rutas/adjuntos.txt`, `tests/rutas/catalogos.txt`, `tests/rutas/buscar.txt`,
`tests/rutas/pendientes.txt`, `tests/rutas/escritorio.txt`, `tests/rutas/muestra.txt`):

| Ruta | Módulo | Función |
|---|---|---|
| `GET /salud` | `sesion.py` | `salud` |
| `GET /favicon.ico` | `sesion.py` | `favicon` |
| `GET /login` | `sesion.py` | `login` |
| `POST /login` | `sesion.py` | `login_post` |
| `GET /primer-uso` | `sesion.py` | `primer_uso` |
| `POST /primer-uso` | `sesion.py` | `primer_uso_post` |
| `GET /primer-uso/copia` | `sesion.py` | `primer_uso_copia` |
| `POST /primer-uso/copia` | `sesion.py` | `primer_uso_buscar_copia` |
| `POST /primer-uso/recuperar` | `sesion.py` | `primer_uso_recuperar` |
| `GET /salir` | `sesion.py` | `salir` |
| `POST /salir` | `sesion.py` | `salir_post` |
| `POST /api/mi-clave` | `sesion.py` | `cambiar_mi_clave` |
| `POST /api/sesion/ingresar` | `sesion.py` | `api_ingresar` |
| `POST /api/sesion/restablecer/iniciar` | `sesion.py` | `restablecer_iniciar` |
| `POST /api/sesion/restablecer/confirmar` | `sesion.py` | `restablecer_confirmar` |
| `GET /adjuntos/{adjunto_id}/{nombre}` | `adjuntos.py` | `ver_adjunto` |
| `GET /api/adjuntos` | `adjuntos.py` | `listar_adjuntos` |
| `POST /api/adjuntos` | `adjuntos.py` | `subir_adjuntos` |
| `DELETE /api/adjuntos/{adjunto_id}` | `adjuntos.py` | `borrar_adjunto` |
| `GET /api/catalogos` | `catalogos.py` | `catalogos` |
| `GET /api/categorizar` | `catalogos.py` | `categorizar` |
| `GET /api/terceros/buscar` | `catalogos.py` | `buscar_terceros` |
| `GET /api/buscar` | `buscar.py` | `buscar` |
| `GET /api/pendientes` | `pendientes.py` | `ver_pendientes` |
| `GET /api/pendientes/conteo` | `pendientes.py` | `conteo_pendientes` |
| `POST /api/escritorio/elegir-carpeta` | `escritorio.py` | `elegir_carpeta` |
| `POST /api/escritorio/elegir-archivo` | `escritorio.py` | `elegir_archivo` |
| `POST /api/escritorio/abrir-carpeta` | `escritorio.py` | `abrir_carpeta` |
| `GET /muestra` | `muestra.py` | `pagina_muestra` |
| `GET /imprimir/muestra` | `muestra.py` | `imprimir_muestra` |

`GET /salud` responde siempre `{"app": "contabilidad", "version": ..., "instancia": ..., "equipo": ..., "red": ...}`
(el nombre del computador y si atiende a la red; sin datos del negocio). No pide sesión: la usa `run.py` para saber si
el programa ya está abierto en un puerto, y las cajas y el instalador (`app/red.py`) para encontrar el computador
principal antes de entrar. El nombre del computador ya lo ve cualquiera en la red de la oficina.
`GET /favicon.ico` entrega `static/favicon.ico` (lo genera `lanzador/hacer_icono.py`), sin sesión.

## 4. Contrato de las plantillas: `render()`

Toda pantalla se muestra con `comun.render(request, plantilla, pagina, titulo, **contexto)` o con el atajo
`comun.pagina(request, clave)` (plantilla `<clave>.html` y título del menu). Toda plantilla recibe exactamente estas
variables, además de las propias de la pantalla que se pasan en `**contexto`:

| Variable | Valor |
|---|---|
| `usuario` | `{id, usuario, nombre, rol}` de la sesión, o `None` (Entrar, primer uso, páginas de error sin sesión) |
| `es_admin` | `True` si el rol es `admin` |
| `menu` | lista de grupos `{grupo, items: [{clave, titulo, url, icono, activo}]}`, ya filtrada por rol y por lo que puede ver el cajero; vacía sin sesión |
| `pagina` | clave de la pantalla actual (`"caja"`, `"movimientos"`...; Caja · mes, Clasificar gastos y Depurar la cartera llevan la de su pantalla del menú). Fuera del menú: `"login"`, `"primer_uso"`, `"error"`, `"muestra"`, `"imprimir_muestra"` y los documentos `"imprimir_caja"`, `"imprimir_comprobante"`, `"imprimir_recibo"`, `"imprimir_estado_cuenta"`, `"imprimir_informe"`, `"imprimir_entregas"`, `"imprimir_movimientos"` |
| `titulo` | título de la pantalla (el mismo del menu) |
| `negocio` | datos del negocio, un dict (`comun.Negocio`) con `nombre`, `nit`, `direccion`, `telefono`, `ciudad`, `correo`, `responsable`, `pie_documentos` y `descripcion`, todos texto (vacío si falta; el nombre, «Prontoenvíos» si la base falla). Escrito solo, `{{ negocio }}`, da el nombre, como cuando era texto; `negocio == "Prontoenvíos"` compara el nombre; `{{ negocio.nit }}` o `{{ negocio['nit'] }}` un dato; `{{ negocio\|tojson }}` el dict completo |
| `hoy` | fecha de hoy `AAAA-MM-DD` según el reloj de este computador |
| `ahora` | fecha y hora `AAAA-MM-DD HH:MM:SS` del reloj de este computador (p. ej. «Emitido el …» de los documentos: `{{ ahora\|marca_tiempo }}`) |
| `version` | versión del programa |
| `permisos` | `{"informes", "bancos", "movimientos", "cartera"}` → `True`/`False`: lo que puede ver la persona (F15). Administradora: todo `True`; cajero: lo que se eligió en Configuración (por defecto todo `True`); sin sesión: todo `False` |
| `copia` | última copia de seguridad de la base (pie de la barra lateral y de Entrar): `{momento: "AAAA-MM-DD HH:MM:SS", texto: "hoy, 8:02 a. m." \| "ayer, …" \| "4 dic, …" \| "4 dic 2025, …", al_dia: True si es de hoy o de ayer}`, o `None` si no hay ninguna (`comun.copia_de_seguridad`, `respaldo.ultima`) |

Filtros de Jinja en todas las plantillas (`app/util.py`, misma salida que las funciones de `app.js`):

| Filtro | Ejemplo | Salida |
|---|---|---|
| `pesos` | `{{ -19000\|pesos }}` | `$ 1.234.567`; negativo `− $ 19.000` (menos U+2212; los espacios son U+00A0 y no se parten); `None` → vacío. Para textos corrientes (mensajes, bitácora), `util.formato_pesos`: lo mismo con espacios normales |
| `fecha_corta` | `{{ '2025-08-26'\|fecha_corta }}` | `26/08/2025` |
| `fecha_larga` | `{{ hoy\|fecha_larga }}` | `martes 26 de agosto de 2025` (minúscula; en un título `\|capitalize`) |
| `marca_tiempo` | `{{ '2026-12-06 14:04:00'\|marca_tiempo }}` | `6 dic 2026, 2:04 p. m.` con U+00A0 antes de `p.` y entre `p.` y `m.`; solo fecha → `6 dic 2026` |
| `valor_en_letras` | `{{ 186000\|valor_en_letras }}` | `CIENTO OCHENTA Y SEIS MIL PESOS M/CTE` |

Función de Jinja en todas las plantillas: `en_el_principal(request)` (`app/web/comun.py`) es `True` si la página se
abrió en el computador principal y `False` en una caja o un celular (`deps.desde_este_computador`). El cuadro Soportes
la usa para decir, sin intentarlo, que el escáner de documentos se usa en el computador principal.

Otras formas de mostrar una plantilla:

- `comun.render_bloque(request, plantilla, bloque, pagina, titulo, **contexto)`: solo un bloque de la plantilla, con
  el contrato completo (la usa `/ayuda/{tema}?panel=1` con el bloque `contenido`, `comun.BLOQUE_CONTENIDO`). Toda
  pantalla pone su contenido en `{% block contenido %}` de `base.html`.
- `comun.pagina(request, clave)`: si la persona no puede ver esa pantalla del menu (permisos del cajero), la lleva a
  `/caja` (303).

En Jinja el menu se recorre así (sirven `g.items` y `g['items']`; `menu|tojson` también funciona):

```jinja
{% for g in menu %}
  <h4>{{ g.grupo }}</h4>
  {% for o in g.items %}
    <a href="{{ o.url }}" class="{{ 'activo' if o.activo }}">{{ o.titulo }}</a>
  {% endfor %}
{% endfor %}
```

El menu (`comun.MENU`):

| Grupo | Clave | Título | URL | Ícono | Quién lo ve |
|---|---|---|---|---|---|
| Operación | `inicio` | Inicio | `/` | `inicio` | todos |
| Operación | `caja` | Caja del día | `/caja` | `caja` | todos |
| Operación | `guias` | Buscar guía | `/guias` | `guia` | todos |
| Operación | `cartera` | Cartera | `/cartera` | `cartera` | todos |
| Libros | `movimientos` | Movimientos | `/movimientos` | `movimientos` | todos (cajero: casilla `movimientos`) |
| Libros | `cuentas` | Bancos y Nequi | `/cuentas` | `banco` | todos (cajero: casilla `bancos`) |
| Libros | `clientes` | Clientes | `/clientes` | `clientes` | todos |
| Libros | `informes` | Informes | `/informes` | `informes` | todos (cajero: casilla `informes`) |
| Administración | `importar` | Importar Excel | `/importar` | `importar` | solo administrador |
| Administración | `configuracion` | Configuración | `/configuracion` | `configuracion` | todos (el cajero solo cambia su contraseña) |
| Administración | `ayuda` | Ayuda | `/ayuda` | `ayuda` | todos |

Ya no hay compatibilidad con las plantillas anteriores: el menu llega solo en grupos (no en tuplas), no existen
`activo`, `descripcion_negocio` ni `hoy_largo` (use `pagina`, `negocio.descripcion` y `hoy|fecha_larga`) y
Entrar recibe lo escrito en `usuario_escrito` (`usuario` es siempre la sesión o `None`). Una plantilla que todavía
nombre esas variables las ve vacías, sin error.

## 5. Errores

Las rutas `/api/` responden siempre JSON `{"detail": "mensaje para la persona"}`; las páginas muestran
`error.html` (o una página fija si esa plantilla falla). Todo fallo inesperado queda en el registro del programa
(logger `contabilidad`, con el detalle técnico) y la persona ve un mensaje claro.

| Código | Cuándo |
|---|---|
| 400 | Dato no válido (`util.ErrorValidacion`), restricción de la base (`sqlite3.IntegrityError`), dirección (Host) de internet, número que no cabe en la base (`OverflowError`, p. ej. un id de 30 cifras; al abrir una página: la de «no existe»), texto con un carácter partido que no se puede guardar (`UnicodeEncodeError`), código para restablecer la contraseña equivocado o vencido |
| 401 | Sesión terminada (una página lleva a `/login?vencida=1` si la sesión que traía venció o se anuló, o a `/login` si no traía; después de entrar vuelve a la página pedida). Entrar por la API con la contraseña equivocada |
| 403 | Solo administrador; sin la casilla del cajero (F15, trae `permiso`); opción que solo se usa en este computador (trae `motivo: "otro_equipo"`); petición que cambia datos enviada desde otro sitio |
| 404 | No existe (al abrir una página: página de error propia) |
| 405 | Acción no disponible en esa dirección (al abrir una página: la misma página de «no existe») |
| 409 | Guía repetida (trae `guia`, `fecha`, `movimiento_id`, `valor`); ya hay un cuadro de Windows abierto (`motivo: "cuadro_abierto"`) |
| 413 | Envío demasiado grande |
| 422 | Datos incompletos o con formato equivocado (mensaje con nombres de campo en español) |
| 423 | Mes cerrado, para todos (F14; trae `cerrado: "mes"`, `anio`, `mes`, `cerrado_en`); caja del día cerrada, para el cajero (trae `cerrado: "dia"`, `fecha`) |
| 429 | Demasiados intentos de entrar o de restablecer la contraseña (trae `espera` en segundos y la cabecera `Retry-After`) |
| 503 | Base ocupada: intente de nuevo (cabecera `Retry-After: 5`) |
| 500 | Error inesperado |

Para responder un error desde una ruta: `raise ErrorValidacion("mensaje")` (400),
`raise HTTPException(status_code=..., detail="mensaje")` o, si la pantalla necesita datos además de la frase,
`raise Rechazo(codigo, "frase", dato=valor, ...)` (`deps.Rechazo`). El mensaje lo lee la persona: español claro, sin
términos técnicos.

Forma de la respuesta: `{"detail": "frase lista para mostrar"}`. Con `Rechazo` (y con el mes cerrado) los datos van al
lado de `detail`, nunca dentro: `{"detail": frase, "mensaje": frase, ...datos}`. Ejemplos (409, 423 y 403):

```text
{"detail": "La guía 700000000001 ya se registró el martes 10 de marzo por $ 12.000.", "mensaje": "…",
 "guia": "700000000001", "fecha": "2026-03-10", "movimiento_id": 81, "valor": 12000}
{"detail": "Octubre de 2026 está cerrado desde el 3 de noviembre. Para cambiarlo, la administradora debe reabrir el mes en Informes.",
 "mensaje": "…", "cerrado": "mes", "anio": 2026, "mes": 10, "cerrado_en": "2026-11-03 09:12:40"}
{"detail": "No tiene permiso para ver los saldos de bancos y Nequi. …", "mensaje": "…", "permiso": "bancos"}
```

## 6. Seguridad

- Sesión: cookie firmada `contabilidad_sesion` (`HttpOnly`, `SameSite=Lax`), 14 horas desde la última actividad.
  `usuarios.sesiones_desde` anula las sesiones iniciadas antes (salir, cambio de contraseña, usuario desactivado;
  ver `services/auth.anular_sesiones` y `deps.usuario_de`).
- Entrar: `FrenoDeIngreso` impone una espera creciente tras contraseñas equivocadas (por usuario y por equipo) y
  cada fallo queda en la bitácora. Contraseñas: mínimo 8 caracteres para administradores y 6 para cajeros.
- `CabecerasDeSeguridad`: `Content-Security-Policy` sin nada de fuera del programa, `X-Frame-Options: SAMEORIGIN`,
  `nosniff`, `Referrer-Policy`, `Cache-Control: no-store` en `/api/`; rechaza las peticiones que cambian datos
  enviadas desde otro sitio (403) y las que llegan con un nombre de sitio de internet en Host (400).
- `LimiteDeEnvio`: tamaño máximo por petición (`seguridad.LIMITES`: soportes 130 MB, importar 60 MB, reporte
  25 MB, lo demás 5 MB); por archivo, `subidas.POR_ARCHIVO` (soportes 30 MB, importar 50 MB, reporte 20 MB) y
  hasta 20 soportes por envío.
- Soportes: solo fotos y PDF; el tipo sale de la extensión (tabla fija) y se revisa el contenido. Se entregan con
  su tipo fijo, `nosniff` y sin quedar guardados en el navegador; un archivo viejo que no sea foto ni PDF no se
  entrega (404). Borrar un soporte lo marca (`borrado_en`, `borrado_por`), pasa el archivo a la papelera de la
  carpeta de datos y lo anota en la bitácora; un cajero no borra soportes de un día cerrado (423).
- El cajero no ve rutas de este computador: `/api/config` no las trae y la carpeta de escaneos se muestra solo por
  su nombre (`deps.carpeta_para`).
- Revisar y escribir van en la misma transacción: `with db.transaccion(conn):` y dentro
  `verificar_dia_abierto(conn, fecha, usuario)` (devuelve la fecha normalizada: guarde esa). Crear un movimiento
  acepta `token_envio` para que un reintento no lo duplique.

## 7. Cómo agregar una pantalla o una ruta

1. Póngala en el módulo de su área (`app/web/<area>.py`). Una página:
   ```python
   @router.get("/mi-pantalla", response_class=HTMLResponse)
   def pagina_mi_pantalla(request: Request):
       return comun.pagina(request, "mi_pantalla")          # o comun.render(request, "x.html", "clave", "Título", dato=...)
   ```
   Una ruta de datos: `@router.get("/api/...")` que devuelve un `dict` o una lista.
2. Si va en el menu, agregue una `Opcion` en `comun.MENU` (con `solo_admin=True` si es solo para administradores y
   `permiso="..."` si depende de una casilla de lo que ve el cajero). Si no va en el menu, ponga su título en
   `comun.TITULOS_FUERA_DEL_MENU`. (`comun.py` es de Servicios compartidos: pídalo.)
3. Lo que escribe en la base va dentro de `with db.transaccion(conn):`, con las revisiones (día cerrado, repetidos)
   dentro de la misma transacción. Use `requiere_admin` para lo que solo hace el administrador y
   `requiere_permiso("...")` para lo que depende de lo que ve el cajero (sección «Servicios compartidos»).
4. Un área nueva: cree `app/web/<area>.py` con `router = APIRouter(dependencies=[Depends(usuario_actual)])` (y, si
   tiene rutas sin sesión, `publico = APIRouter()`). Se incluye sola; `app/main.py` no se toca.
5. Escriba la ruta en `tests/rutas/<modulo>.txt` (cree el archivo si el módulo es nuevo), en la tabla de su área
   en la sección 3 y una prueba en `tests/test_<tema>.py`. La prueba de contrato revisa que toda página del menu reciba
   las variables de la sección 4. Las fixtures comunes (`app`, `admin`, `cajero`, `cuentas`, `sql`, `permisos`,
   `venta`, `entrar`) están en `conftest.py`, que no se edita.

## 8. Cómo agregar un cambio de la base de datos (migración)

Las instrucciones completas están al comienzo de `app/migraciones/__init__.py`. En resumen:

1. `app/schema.sql` es la versión 1 y no se cambia. Cada cambio es un archivo nuevo
   `app/migraciones/mNNNN_descripcion.py` (número siguiente al más alto, descripción en minúsculas, sin tildes).
2. El archivo define `NOMBRE = "mNNNN_descripcion"` (igual al nombre del archivo) y `PASOS = [...]`: textos SQL o
   funciones `aplicar(conn)`. Use `agregar_columna(conn, tabla, columna, definicion)`, `columnas()`,
   `existe_tabla()` y `CREATE ... IF NOT EXISTS` para que el cambio no falle si una parte ya existe.
3. Dentro de un paso no use `commit`, `rollback`, `with conn:`, `executescript` ni `BEGIN/COMMIT`.
4. Nunca cambie una migración ya entregada: si hay que corregir algo, haga otra.
5. Al abrir el programa, `db.inicializar()` aplica las pendientes, cada una en su transacción, y guarda antes una
   copia `..._antes-de-actualizar.db` si la base tiene movimientos. Si algo falla, la base queda como estaba y el
   programa no abre, con un mensaje claro (`db.ErrorDeMigracion`).
6. Agregue una prueba en `tests/test_migraciones.py` (base nueva y base de la versión anterior con datos).
   `tests/test_migraciones_integracion.py` las aplica todas sobre (a) una base nueva, (b) una base de la versión
   anterior con su historia (la carpeta o el .db de la variable `CONTABILIDAD_BASE_V1`, copiado; sin la variable, la
   de `test_migraciones.py`) y (c) una base que ya estaba en la versión 2 con parte de las migraciones: las tres
   quedan con la misma estructura, todo registrado en `migraciones` en orden y sin perder datos, y abrirlas otra vez
   no cambia nada.
7. Claves nuevas de configuración no van en migraciones: se declaran en `app/claves_config.py` (valor por
   defecto y validación). `PUT /api/config` las acepta (`NOMBRES_EDITABLES`, `normalizar()`) y `GET /api/config`
   las muestra (`valores()`).

**Pagos de créditos y abonos** (`m0018_abonos`; el servicio que los lee y los escribe está en la sección 10.12):

| Tabla o columnas | Qué guardan |
|---|---|
| `pagos_creditos` | Lo que cada pago le dio a cada guía a crédito, una «parte»: `pago_id` y `credito_id` (filas de `movimientos`; quien borra un movimiento borra antes sus partes, la cascada es solo una red), `valor` (mayor que 0), `fecha` (la del pago, `AAAA-MM-DD`), `creado_en` y `creado_por`. Una parte por pago y guía (`UNIQUE (pago_id, credito_id)`); índice `ix_pagos_creditos_credito (credito_id, fecha)`. El saldo de una guía es su valor menos sus partes |
| `movimientos.cobrado_en`, `pagado_con_id`, `saldado_lote` | Siguen diciendo si una guía está pagada: `cartera.PENDIENTE` no cambió. En una guía pagada con pagos son el resumen de sus partes (fecha y pago de la última, por fecha y número de pago) y solo los escribe `abonos.recalcular`. Una guía dada por pagada tiene `cobrado_en` y `saldado_lote`, sin pago |
| `cartera_enlaces` | Las uniones de «Depurar la cartera» (m0014), con la llave `(credito_id, pago_id)` desde m0018: una guía puede recibir varias ventas unidas. `INSERT OR REPLACE` reemplaza la misma pareja; deshacer una unión borra esa pareja, no las demás de la guía |

Al instalar, `m0018_abonos` dio a cada crédito pagado con un pago una parte por su valor completo, con la fecha de
`cobrado_en`, si el crédito no estaba anulado ni dado por pagado y su pago era un ingreso vigente: ninguna cifra de la
cartera cambió (lo comprueba `test_migracion_abonos.py`, también sobre una copia de la base real). Lo demás quedó como
estaba, sin parte y con su `pagado_con_id` (un crédito anulado o dado por pagado, uno sin `cobrado_en`, uno cuyo pago
está anulado o es un gasto): lo que de eso está pagado se lee como pagado completo por ese pago, y anular el pago lo
suelta como antes.

## 9. Pruebas

Desde la carpeta del programa:

```
runtime\python\python.exe -m pytest -q
```

Las pruebas usan siempre una carpeta temporal y una configuración propia (`Settings(data_dir=tmp_path, ...)`);
nunca el `config.ini` ni los datos reales. Las de cada área están en su subsección de la sección 3; estas son las de
todo el programa:

| Archivo | Qué prueba |
|---|---|
| `test_estructura_web.py` | Inventario de rutas por área (`tests/rutas/*.txt`) y las tablas de la sección 3, registro automático de los routers, menú por rol y contrato de `render()` en todas las pantallas |
| `test_rutas_unicas.py` | Cada router una vez, ningún método y ruta repetido ni tapado por otro, y que lo que enlazan las plantillas, el JavaScript y el servidor (y los temas de ayuda que se abren) exista |
| `test_reglas_del_programa.py` | En todo `app/`: sin `style=`, sin `confirm(`, `prompt(` ni `alert(`, sin pestañas ni ventanas nuevas, sin marcas de trabajo pendiente y sin lo que se retiró |
| `test_paginas_base.py` | `/muestra`, `/imprimir/muestra`, `/favicon.ico`, `/ayuda/{tema}` (y `?panel=1`) y el dict `negocio` |
| `test_base_visual.py`, `test_base_visual_pedidos.py`, `test_base_visual_primer_uso.py`, `test_dialogos_base.py` | Íconos, reglas de las plantillas de la base, páginas que deben verse y piezas comunes que encajan entre sí |
| `test_formatos.py`, `test_fechas.py` | `pesos`, `fecha_corta`, `fecha_larga`, `marca_tiempo` y `valor_en_letras` (función y filtro de Jinja); `normalizar_fecha` |
| `test_seguridad.py` | Día cerrado, soportes, peticiones simultáneas, entrar y sesiones, escáner, cabeceras, tamaños, lo que ve el cajero |
| `test_errores.py` | Mensajes de error, página de error, base ocupada, 404 de lo que no existe |
| `test_config.py` | `config.ini`, clave de las sesiones, `/salud` y el modo consola de `run.py` |
| `test_arranque.py` | Arranque sin consola: «listo» solo cuando atiende, mensajes de arranque en español, `run.py` con `pythonw.exe` |
| `test_migraciones.py`, `test_migraciones_integracion.py` | Cambios de la base (sección 8) |
| `test_periodos.py` | Mes cerrado (F14): una prueba por cada entrada protegida (API y servicios), cerrar y reabrir, importador |
| `test_permisos.py` | Lo que ve el cajero (F15): una prueba por ruta |
| `test_pendientes.py`, `test_servicios_pedidos.py` | Pendientes (F03): registro, revisiones base, roles, API y tiempo del conteo; frases con fechas en palabras |
| `test_buscar.py` | Búsqueda global (F08) y la misma comparación en el filtro de Movimientos; tiempo con 12.000 movimientos |
| `test_sesion.py` | Entrar por la API, `?volver=`, sesión vencida, restablecer la contraseña, primer uso en 3 pasos, `ahora` |
| `test_escritorio.py` | Cuadros de Windows y carpetas (sin pantalla); con `CONTABILIDAD_PROBAR_CUADROS=1`, también el cuadro de verdad |
| `test_rendimiento.py` | Intervalo de relevo y JSON armado en el hilo de trabajo en las rutas pesadas (REN-02, REN-03) |
| `test_revision_base.py` | Hallazgos de la revisión independiente: números enormes o infinitos, conteo con cifras raras, pago de demasiados créditos, textos con caracteres partidos, sumas del Excel iguales al informe, `--restablecer-clave` con una base sin actualizar |
| `test_api.py`, `test_core.py` | Funcionamiento de las pantallas y del núcleo contable |

`tests/navegador/pruebas-nucleo.html` prueba en el navegador las funciones de `app.js` (formatos, `api()`, diálogos,
teclado, pistola). El programa no la sirve: se abre con un servidor de desarrollo que monte esa carpeta (ver
`docs/INTERFAZ.md`, sección 26).

## 10. Servicios compartidos

Piezas del servidor que usan varias pantallas. Son de Servicios compartidos: un área que necesite un cambio lo pide.
Las pruebas de cada parte están en el archivo que se indica.

### 10.1 Mes cerrado (F14) — `app/services/periodos.py`, `app/web/meses.py`, `test_periodos.py`

La regla vive en los servicios (no en las rutas), para que ninguna pantalla ni el importador la salten. Con fecha de
un mes cerrado nadie, ni la administradora, puede: crear, editar (cuentan la fecha anterior y la nueva), anular ni
restaurar movimientos; cerrar o reabrir la caja de un día ni cambiar su base; cobrar créditos con fecha de pago en ese
mes; dar por pagados créditos hasta un día de ese mes; borrar soportes de sus movimientos o de sus días; importar días
de ese mes (`runner.commit` los omite y lo dice en los avisos, `omitidos.mes_cerrado`) ni deshacer una importación que
los tenga. Sí se puede cobrar en un mes abierto un crédito vendido en un mes cerrado, y agregar soportes que faltaban,
siempre que no haya meses cerrados después de la fecha del cobro: lo que da una guía por pagada en una fecha o la
devuelve a pendiente cambia la cartera al cierre de cada mes cerrado desde esa fecha (QA1-administradora-02). Cartera
(cobrar, dar por pagados, unir o soltar un pago, deshacer un lote) y Movimientos (crear, anular, restaurar un crédito o
cambiarle «a crédito», el valor o la fecha; anular un pago de créditos o cambiarle la fecha) lo rechazan con
`periodos.CierrePosterior` (una `MesCerrado`: 423 con el primero de esos meses y una frase que dice qué hacer). Deshacer
una importación también (`runner.cierres_de_la_cartera`; su vista previa lo dice en `mes_cerrado`). Importar tampoco
trae los días de antes que cambiarían la cartera al cierre de un mes cerrado: los que traen créditos sin pagar a ese
cierre o el pago de uno de esos créditos, y los que al reemplazarse cambiarían los créditos sin pagar a ese cierre
(`runner._proteger_cartera_al_cierre`, la misma cuenta en la vista previa y al confirmar: `cartera_cerrada`,
`totales.dias_cartera_cerrada`, `aviso_cartera_cerrada` y `omitidos.cartera_cerrada`). Si aun así la cartera al cierre
cambiara, `runner.commit` responde con `periodos.CierrePosterior` y no guarda nada (R2-13).

**La cartera al cierre, con abonos** (sección 10.12). Lo que se debía al cierre de un mes es la suma de los saldos, al
último día del mes, de los créditos vendidos hasta ese día que seguían pendientes ese día. Mientras el mes esté cerrado
nada la cambia: ni un abono con fecha de ese mes o anterior, ni anular o mover un pago, ni dar por pagados. Es la regla
de arriba con «parte» donde decía «pago»: toda operación que crea, borra o mueve una parte con fecha D, o que deja una
guía pagada o pendiente en la fecha D, revisa los meses cerrados desde el mes de D (el de D con la frase de siempre y
los posteriores con `CierrePosterior`). La aplican `cartera.cobrar`, `movimientos.anular` y `actualizar`, Depurar (unir,
con o sin dar por pagado lo que falta, y deshacer), dar por pagados (por fecha o por guías elegidas) e Importar (vista
previa, `commit` con su foto de la cartera y `deshacer`). En SQL es `SUM(abonos.saldo_al(...))` de los créditos no
anulados con `fecha <= X` y `(cobrado_en IS NULL OR cobrado_en > X)`.

| Función | Qué hace |
|---|---|
| `mes_cerrado(conn, fecha) -> dict \| None` | Fila del mes de esa fecha si está cerrado |
| `verificar_mes_abierto(conn, fecha)` | Lanza `periodos.MesCerrado` (→ 423) si el mes está cerrado |
| `verificar_meses_abiertos(conn, fechas)` | Lo mismo para varias fechas |
| `cerrados(conn) -> {(anio, mes): fila}` | Todos, para revisar muchas fechas con una consulta |
| `cerrados_desde(conn, fecha, hasta=None, todos=None)` | Los cerrados desde el mes de `fecha` (y antes del de `hasta`), en orden: la regla de la cartera al cierre |
| `CierrePosterior(cierres, frase)`, `frase_cartera_al_cierre(cierres, para)` | El 423 de un mes cerrado DESPUÉS de la fecha («Noviembre de 2025 está cerrado y su cartera al cierre cambiaría. Para anular este pago, …») |
| `estado(conn, fecha)`, `estado_mes(conn, anio, mes)` | `{anio, mes, nombre, desde, hasta, cerrado_en, mensaje}` o `None` |
| `cerrar_mes(conn, anio, mes, usuario_id, observaciones)` | Guarda los totales del informe mensual en ese momento; bitácora |
| `reabrir_mes(conn, anio, mes, usuario_id, motivo)` | Motivo obligatorio; bitácora |

Frase del 423: «Octubre de 2026 está cerrado desde el 3 de noviembre. Para cambiarlo, la administradora debe reabrir
el mes en Informes.» (forma de la respuesta en la sección 5).

Rutas: `GET /api/meses-cerrados` (cualquier sesión; `totales` y `observaciones` solo para quien ve los informes),
`POST /api/meses/{anio}/{mes}/cerrar {observaciones?}` (solo meses que ya terminaron; si ya estaba cerrado no cambia
nada) y `POST /api/meses/{anio}/{mes}/reabrir {motivo}` (motivo obligatorio), las dos solo de la administradora.

**Proteger una entrada nueva** (cualquier servicio que escriba algo con fecha):

```python
with db.transaccion(conn):
    fecha = normalizar_fecha(fecha)              # lo que se revisa es lo mismo que se guarda
    periodos.verificar_mes_abierto(conn, fecha)  # ANTES de escribir, dentro de la misma transacción
    ...                                          # si cambia una fecha, revise la anterior y la nueva
```

En una ruta, `deps.verificar_dia_abierto(conn, fecha, usuario)` hace las dos cosas (mes cerrado para todos y caja
cerrada para el cajero) y devuelve la fecha normalizada. Agregue una prueba en su archivo con un mes cerrado.

### 10.2 Lo que ve el cajero (F15) — `app/web/deps.py`, `test_permisos.py`

Clave `permisos_cajero` (`claves_config.leer_permisos(conn)`): casillas `informes`, `bancos` (pantalla «Bancos y
Nequi»), `movimientos` y `cartera`; por defecto todas verdaderas (el programa queda como antes hasta que la
administradora decida). La administradora siempre pasa.

| Ruta | Sin la casilla |
|---|---|
| `/api/informes/*` (`informes`) | 403 |
| `/api/cuentas`, `/api/cuentas/saldos`, `/api/cuentas/{id}/extracto` (`bancos`) | 403 |
| `/api/movimientos`, su exportación e `/imprimir/movimientos` (`movimientos`) | Solo los de hoy y los que registró esa persona; la lista trae `solo_hoy_y_propios: true`. Es la red de seguridad del servidor, no una vista: la pantalla Movimientos no es para él (fila de las páginas) y, si la casilla se apaga con la pantalla abierta, `movimientos.js` lo lleva a la caja como al recargar |
| `/api/cartera` (`cartera`) | 403; `/api/cartera/cliente/{id}` y cobrar sí (el cliente que tiene al frente); `/api/terceros` sin saldos |
| `/api/tablero` (`informes`, `cartera`, `bancos`) | Sin `informes`, solo el bloque del día (`mes` y `cartera` en `null`, `serie` y `saldos` vacíos); sin `cartera` o sin `bancos`, sin esa parte. `reducido: true` si falta alguna |
| `/api/buscar` (`movimientos`) | Solo movimientos de hoy y propios |
| Páginas del menú con `permiso` (Movimientos, Bancos y Nequi, Informes) | No están en su menú; la dirección lleva (303) a `/caja?sin-permiso=<casilla>` y la caja dice por qué (`comun.ir_sin_permiso`) |

`/api/catalogos`, `/api/caja/{fecha}` y `/api/terceros/buscar` nunca se restringen. El contrato de render filtra el
menú y lleva `permisos`.

**Proteger una ruta nueva**: `@router.get("/api/...", dependencies=[Depends(requiere_permiso("bancos"))])` (o
`usuario: dict = Depends(requiere_permiso("bancos"))`, que devuelve el usuario). Para recortar en vez de negar:
`tiene_permiso(conn, usuario, "movimientos")`. Respuesta 403: `{detail, mensaje, permiso}`. Una casilla nueva se
agrega en `claves_config.PERMISOS_CAJERO` (pídala).

### 10.3 Pendientes (F03) — `app/services/pendientes.py`, `pendientes_base.py`, `test_pendientes.py`

`GET /api/pendientes` → `{total, items: [{clave, nivel: "alta"|"media"|"baja", titulo, detalle, cantidad, valor,
enlace, texto_enlace}]}`; `GET /api/pendientes/conteo` → `{total}` (lo pide el menú en cada página: mediana 4,7 ms
con los datos de prueba, contando la conexión). Nada se marca: cada línea desaparece cuando se resuelve.

**Cómo agrega un área sus revisiones** (sin tocar `pendientes.py`): cree `app/services/pendientes_<area>.py` con uno
de estos nombres, que se importan solos si existen: `pendientes_caja`, `pendientes_cartera`, `pendientes_cuentas`,
`pendientes_gastos`, `pendientes_config`, `pendientes_copias`.

```python
from . import pendientes

@pendientes.revision("gastos_sin_clasificar", roles=("admin",), orden=60)   # permiso="informes" (opcional)
def gastos_sin_clasificar(conn, ctx):
    ...                                   # solo lectura; ctx.hoy, ctx.desde_uso, ctx.es_admin, ctx.usuario_id,
    return [{"titulo": "Clasificar 14 gastos de este mes", "detalle": "...", "cantidad": 14, "valor": 954979,
             "enlace": "/movimientos?tipo=gasto", "texto_enlace": "Clasificar", "nivel": "media"}]
```

`ctx.config.texto(clave)`, `.entero(clave)` y `.si_no(clave)` leen las claves de `claves_config.py` con su valor por
defecto (`fecha_inicio_uso`, `aviso_soporte_desde`, `aviso_diferencia_caja`, `cartera_plazo_dias`,
`aviso_respaldo_dias`…). Si una revisión falla, queda en el registro (`contabilidad.pendientes`) y las demás siguen.
El cajero ve solo lo suyo: filtre con `ctx.es_admin` y `ctx.usuario_id`. Revisiones base (`pendientes_base.py`):
`caja_sin_cerrar`, `guias_repetidas`, `diferencias_caja`, `gastos_sin_soporte`, `cartera_vencida`, `cuentas_sin_saldo`.
Las de cada área están en su subsección de la sección 3. Al crear la administradora (primer uso), `fecha_inicio_uso`
queda en hoy si estaba vacía.

### 10.4 Búsqueda global (F08) — `app/services/buscar.py`, `app/web/buscar.py`, `test_buscar.py`

`GET /api/buscar?q=&limite=8` (forma completa en `app/web/buscar.py`): `{q, movimientos, clientes, guias, dias,
ver_todos: {url, total} | null}`. Sin tildes, eñes ni mayúsculas; guía exacta y parecida, código de barras, cliente,
descripción, comprobante, orden y valor escrito («15000», «15.000», «$ 15.000»); una fecha escrita («14/07/2025»,
«14 jul», «ayer») da el día. Con los datos de prueba (11.000 movimientos) la búsqueda tarda 7 a 9 ms (14 ms el peor
caso); la petición completa por HTTP, 15 a 19 ms de mediana.

`buscar.condicion_movimientos(conn, q)` es la condición que usa también `GET /api/movimientos?q=`: lo que encuentra
el buscador es lo que muestra Movimientos. `ver_todos.url` lleva a `/movimientos?q=<texto>&todas=1&estado=todos` (o,
para una fecha, `?desde=D&hasta=D&estado=todos`): la pantalla de Movimientos debe tomar de su URL `q`, `todas=1` (sin
rango de fechas), `estado`, `tipo`, `soporte`, `valor_min`, `desde` y `hasta`.

Filtros de `GET /api/movimientos` (y de su exportación y su documento): `desde`, `hasta`, `q`, `cuenta_id`,
`categoria_id`, `tercero_id`, `tipo` (`ingreso`: ventas de contado, pagos de créditos y otros ingresos; `gasto`:
egresos que no son entregas; `entrega`: a la propietaria, también la del cierre; `credito`; `transferencia`
(traslados); `egreso`: gastos y entregas), `soporte=sin|con`, `valor_min=N`, `estado=todos|anulados`,
`importacion=<id>` (lo que trajo ese archivo), `orden`, `pagina` y `por_pagina`.

### 10.5 Sesión — `app/web/sesion.py`, `app/services/recuperar_clave.py`, `test_sesion.py`

| Ruta | Qué hace |
|---|---|
| `POST /api/sesion/ingresar {usuario, clave}` | 200 `{usuario: {id, usuario, nombre, rol}}` y la cookie nueva; 401 clave equivocada; 429 con `espera`. Mismo freno que `/login`. Bitácora `cambio_de_persona` si había otra persona con sesión, `iniciar_sesion` si no; también los fallidos |
| `GET /login?volver=/ruta`, campo `volver` de `POST /login` | Después de entrar vuelve a esa ruta (solo rutas del programa: `deps.destino_seguro`) |
| `POST /api/mi-clave {actual, nueva}` | `{ok: true}`; anula las demás sesiones de la persona, esta sigue |
| `POST /api/sesion/restablecer/iniciar {usuario}` | Solo desde este computador (403 si no). Código de 6 cifras, 10 minutos, una sola vez, en `<datos>\RESTABLECER-CONTRASEÑA.txt`; abre esa carpeta. Siempre `{ok: true}`, aunque el usuario no exista |
| `POST /api/sesion/restablecer/confirmar {usuario, codigo, nueva}` | También solo desde este computador. `{ok: true}`; cambia la contraseña (8 caracteres administradora, 6 cajero), borra el archivo, anula las sesiones y deja bitácora. Código malo o vencido: 400; muchos intentos: 429 |
| `POST /primer-uso` → `/primer-uso?paso=2` → `?paso=3` | Paso 1 crea la administradora; los pasos 2 (negocio, `PUT /api/config`) y 3 (saldos iniciales, sección 10.7) van con su sesión. Mientras no hay nadie, la base no se copia al arrancar (no hay nada que guardar) |
| `GET /primer-uso/copia`, `POST /primer-uso/copia`, `POST /primer-uso/recuperar` | «Ya tengo una copia de seguridad»: solo sin usuarios ni movimientos (con movimientos, las tres vuelven al paso 1, que dice cuántos hay) y solo desde este computador; el cuadro de Windows elige la copia, se muestra lo que trae y se recupera (bitácora `recuperar_copia`) |

Los códigos viven en memoria: si el programa se cierra, se pide otro.

### 10.6 Escritorio de Windows — `app/services/escritorio.py`, `app/web/escritorio.py`, `test_escritorio.py`

Solo administradora y solo desde este computador (403 `motivo: "otro_equipo"`); un cuadro a la vez (409
`motivo: "cuadro_abierto"`). El cuadro sale encima de la ventana del programa.

- `POST /api/escritorio/elegir-carpeta {titulo, inicial?}` → `{ruta}` (`null` si cancela).
- `POST /api/escritorio/elegir-archivo {titulo, tipos: [{nombre, patron}], inicial?}` → `{ruta}`; `patron` como
  `*.xlsx;*.xls`.
- `POST /api/escritorio/abrir-carpeta {cual}` → `{ok, ruta}`; `cual`: `datos`, `respaldos`, `externa`, `escaneos`,
  `importaciones`. La ruta la resuelve el servidor; si `externa` o `escaneos` no se han elegido, 400 con la frase.

En Python: `escritorio.elegir_carpeta(titulo, inicial)`, `elegir_archivo(titulo, tipos, inicial)`,
`carpeta(settings, conn, cual)`, `abrir_carpeta(ruta)`, `mostrar_archivo(ruta)`.

### 10.7 Saldos iniciales en bloque — `app/services/cuentas.py`, `app/web/cuentas.py`, `test_saldos_iniciales.py`

`POST /api/cuentas/saldos-iniciales {fecha, saldos: [{cuenta_id, valor}]}` (solo administradora; `saldo_inicial`
sirve en vez de `valor`, como lo manda el primer uso) → `{ok: true, cambiadas: N}`. Fija `saldo_inicial` y
`fecha_saldo_inicial` de cada cuenta, todo o nada, con una línea de bitácora (`saldo_inicial`) por cuenta que cambió.
400 con la frase si la fecha no es válida o es posterior a hoy, si un valor falta, es negativo o es absurdo, si una
cuenta no existe o aparece dos veces. En Python: `cuentas.fijar_saldos_iniciales(conn, fecha, [(cuenta_id, valor)],
usuario_id)` dentro de `db.transaccion`.

### 10.8 Terceros — `app/services/terceros.py`, `test_terceros.py`

- `GET /api/terceros/buscar?q=&tipo=` → `[{id, nombre, tipo, documento, telefono, pendiente, n_pendientes,
  dias_mas_antiguo}]` (hasta 15; desde 2 letras; sin tildes ni títulos; primero el nombre exacto). `pendiente` y
  `n_pendientes`: créditos vigentes sin cobrar; `dias_mas_antiguo`: días desde el más antiguo (`null` si no debe
  nada). F04: la caja lo muestra al fiar («Debe $ 186.000 en 12 guías; la más antigua, de hace 64 días»). `tipo`
  opcional: `cliente`, `proveedor`, `empleado`, `otro`.
- `terceros.obtener_o_crear(conn, nombre, tipo="cliente")`: el que ya existe conserva su tipo; un tipo que no es de
  la lista da 400. `terceros.tipo_para_movimiento(tipo)`: cliente para una venta, proveedor para un gasto, otro para
  una transferencia. `POST /api/movimientos` y `PUT /api/movimientos/{id}` aceptan `tercero_tipo` (si no llega, ese): el beneficiario de un
  gasto ya no se crea como cliente (F09).

### 10.9 Respuestas grandes y rendimiento (REN-02, REN-03) — `app/main.py`, `app/web/comun.py`, `test_rendimiento.py`

- `create_app` baja el intervalo de relevo entre hilos a 0,5 ms (`main.INTERVALO_DE_RELEVO`): en Windows, con 1 ms
  o más, una exportación a Excel frenaba cada lectura de la pistola hasta 1,1 s.
- Una ruta síncrona que devuelve mucho termina con `return comun.json_en_hilo(datos)`: el JSON se arma en el hilo de
  la petición y no en el que atiende a todos. Lo usan, entre otras, `/api/cuentas/{id}/extracto`,
  `/api/caja/{fecha}` (y lo que la cambia), `/api/calendario`, `/api/conciliacion/{fecha}`, `/api/cartera`,
  `/api/cartera/cliente/{id}`, `/api/movimientos`, `/api/informes/*`, `/api/historial` y `/api/tablero`.

Medición de la revisión de rendimiento (datos de prueba, cajero leyendo guía + caja sin pausa; el guion de la
medición no viaja con el programa):

| Servidor | Extracto de todo el rango, solo | Cajero durante el Excel de «Todo» (máx. / lecturas de más de 300 ms) | Cajero durante 6 extractos (máx. / de más de 300 ms) |
|---|---|---|---|
| Sin arreglos (relevo 5 ms) | 506–509 ms | 1.140 ms / 2 | 614–706 ms / 6 |
| Solo el relevo de 0,5 ms | 508–510 ms | 90–166 ms / 0 | 560–714 ms / 6 |
| Relevo + `json_en_hilo` (actual) | 160–168 ms | 152–161 ms / 0 | 82–154 ms / 0 |

Con el cajero leyendo sin pausa, el Excel de «Todo» tarda ~4,5 s en vez de ~2,5 s porque comparten el procesador; al
ritmo real de la pistola la diferencia es pequeña.

### 10.10 Utilidades — `app/util.py`, `test_formatos.py`, `test_fechas.py`

`pesos`, `formato_pesos`, `fecha_corta`, `fecha_larga`, `marca_tiempo` y `valor_en_letras` (también filtros de
Jinja, sección 4); `hoy_local()`, `ahora()`; `normalizar_fecha(valor, campo, mostrar_valor=True)` (400 con la
frase; años 2000 a 2099; con `mostrar_valor=False` la frase no repite lo escrito);
`texto_comparable` (sin tildes ni mayúsculas; en SQL, la función `sin_tildes(texto)` de cada conexión) y
`normalizar_nombre` (además sin títulos como «Dra.»).

### 10.11 Arranque sin consola — `app/servidor.py`, `run.py`, `test_arranque.py`

- El archivo de estado que lee la ventana dice `ok=1` solo cuando el servidor ya atiende peticiones; si no arranca,
  `ok=0` y `error=<frase en español>`.
- Los errores con frase propia llegan tal cual (`ErrorDeConfiguracion`, `db.ErrorDeMigracion`, `db.BaseOcupada`);
  una base dañada dice «No se pudo abrir la base de datos: …» con la última copia de seguridad; cualquier otro
  error, una frase
  general con la ruta del registro (nunca «NombreDeExcepcion: texto en inglés»).
- `run.py` funciona con `pythonw.exe` en todos sus modos: uvicorn sin su configuración de registro
  (`log_config=None`) y, sin consola, los mensajes salen en un cuadro de Windows.

### 10.12 Abonos — `app/services/abonos.py`, `test_abonos_modelo.py`, `test_migracion_abonos.py`

Un pago de créditos puede pagar guías completas o solo una parte de una guía (un abono): la guía queda con saldo hasta
pagarla toda. Lo que cada pago le dio a cada guía es una «parte» (`pagos_creditos`, sección 8). La regla del saldo
vive solo aquí: toda pantalla o servicio que muestre lo que se debe (Cartera, Clientes, la caja, Movimientos, Buscar
guía, Informes, Inicio, Pendientes, Importar) lo toma de este módulo, y nadie escribe `cobrado_en` ni `pagado_con_id`
de una guía pagada con pagos sin pasar por él. Solo importa de `app/db.py` y `app/util.py`: lo usan `movimientos.py`
(que `cartera.py` importa) y los demás servicios sin ciclos. Sus funciones reciben la conexión y no confirman nada: se
llaman dentro de la transacción del servicio (`db.transaccion`), que revisa antes lo suyo (el mes cerrado, sección
10.1; las fechas; lo que la pantalla mostró) y escribe la bitácora.

| Estado de la guía | `cobrado_en` | `pagado_con_id` | `saldado_lote` |
|---|---|---|---|
| Pendiente (saldo mayor que 0) | NULL | NULL | NULL |
| Pagada con pagos (sus partes suman su valor) | fecha de la última parte | pago de la última parte, por (fecha, pago_id) | NULL |
| Dada por pagada | la fecha del lote | NULL | el lote |

Expresiones SQL (alias `m`, el crédito):

| Expresión | Qué es |
|---|---|
| `PENDIENTE` | La condición de `cartera.PENDIENTE`, escrita aquí para no importar `cartera.py` (una prueba revisa que sea la misma) |
| `ABONADO`, `SALDO` | La suma de las partes de la guía (0 si no tiene) y su valor menos eso |
| `CON_ABONOS` | «Crédito con abonos»: pendiente y con alguna parte. Es la única regla de esa etiqueta |
| `abonado_al(marca)`, `saldo_al(marca)` | Lo mismo con las partes de esa fecha o antes; `marca` es el parámetro con nombre de la consulta (`":corte"` si no se da). Es la cartera al cierre de la sección 10.1 |
| `ES_ABONO` | Con alias `pc` (la parte) y `c` (la guía): la parte no fue la que terminó de pagarla |

```python
from app.services import abonos

# lo que debe cada cliente hoy
conn.execute(f"SELECT m.tercero_id, SUM({abonos.SALDO}) FROM movimientos m WHERE {abonos.PENDIENTE} GROUP BY 1")
# lo que se debía al cierre de septiembre
conn.execute(f"SELECT SUM({abonos.saldo_al(':x')}) FROM movimientos m WHERE m.es_credito = 1 AND m.anulado = 0 "
             "AND m.fecha <= :x AND (m.cobrado_en IS NULL OR m.cobrado_en > :x)", {"x": "2026-09-30"})
```

| Función | Qué hace |
|---|---|
| `aplicar(conn, pago_id, partes, usuario_id=None) -> [credito_id]` | Le da a cada guía su parte del pago (`[(credito_id, valor)]` o `[{credito_id, valor}]`), con la fecha del pago, y recalcula. El pago debe ser un ingreso vigente que no es crédito; cada guía, pendiente («Algún crédito ya no está pendiente. Actualice la página.»), y ninguna parte pasa de lo que la guía debe en ese momento («A la guía {g} le tocan {parte} y debe {saldo}: no puede recibir más de lo que debe.»). Una parte de $ 0 no se guarda; una guía de $ 0 queda pagada con el pago. Devuelve las guías que entraron |
| `recalcular(conn, credito_ids) -> [credito_id]` | Deja `cobrado_en` y `pagado_con_id` como dicen las partes (la tabla de arriba). No toca guías anuladas, dadas por pagadas, de $ 0 ni las que apuntan a un pago sin tener partes (lo que dejó la migración). Devuelve las que cambiaron |
| `quitar_pago(conn, pago_id) -> [credito_id]` | Al anular un pago: borra sus partes (cada guía vuelve a deber lo que ese pago le dio y conserva sus otros abonos), suelta también las guías que lo apuntan sin parte y recalcula. Una guía dada por pagada sigue así. Devuelve todas las guías que tocaba (para `creditos_soltados`) |
| `mover_fecha(conn, pago_id, fecha) -> [credito_id]` | Pone la fecha nueva del pago en sus partes y recalcula (la guía que termina de pagarse puede cambiar). No deja un abono después del día en que una guía se dio por pagada («La guía {g} se dio por pagada el {dd/mm/aaaa}: este pago no puede quedar con una fecha posterior.»). La fecha del movimiento y las demás revisiones son de quien cambia el pago |
| `saldos(conn, credito_ids) -> {id: {id, valor, abonado, saldo, fecha, guia, tercero_id}}` | Lo que debe ahora cada guía pendiente, de la más antigua a la más reciente |
| `repartir(guias, valor) -> [(credito_id, parte)]` | Reparte un valor de la guía más antigua a la más reciente, cada una hasta su saldo; las que quedan en 0 no entran. Sin valor: «Escriba un valor mayor que cero.»; si pasa de lo que deben: «El valor es mayor que lo que deben las guías marcadas ({pesos}). Devuelva el cambio y registre {pesos}.» |
| `partes_de_pago(conn, pago_id)` | Por guía: `credito_id`, `guia`, `fecha`, `valor`, `tercero_id`, `parte`, `debia`, `queda`, `termino`. «Debía» cuenta las partes anteriores por (fecha, pago_id): las mismas cifras cada vez que se imprime el recibo |
| `partes_de_credito(conn, credito_id)` | Por pago: `pago_id`, `fecha`, `parte`, `cuenta`, `cuenta_id`, `origen`, `debia`, `queda`, `termino` |
| `resumen_credito(conn, credito_id)` | `{valor, abonado, saldo, n_pagos, primer_pago, ultimo_pago, pendiente}` (`None` si no es un crédito) |
| `revisar_invariantes(conn) -> [frase]` | Lo que no cumple I1 a I6; vacía si todo está bien. Para las pruebas de cualquier área |

Invariantes de lo que el programa escribe:

- I1. La suma de las partes de una guía nunca pasa de su valor.
- I2. Una guía no anulada ni dada por pagada tiene `cobrado_en` si y solo si sus partes suman su valor.
- I3. `pagado_con_id` es el pago de la parte más reciente, por (fecha, pago_id), de una guía pagada, y NULL en las
  demás.
- I4. Toda parte tiene la fecha de su pago, y su pago es un ingreso vigente que no es crédito.
- I5. Una guía anulada no tiene partes; un pago anulado tampoco.
- I6. Una guía dada por pagada no tiene partes con fecha posterior a su `cobrado_en`.

Lo que la migración dejó como estaba (sección 8) puede no cumplirlas: un crédito que apunta a un pago sin tener partes
se lee como antes (pagado completo por ese pago, si tiene `cobrado_en`), `recalcular` no lo toca, y `quitar_pago` y
`mover_fecha` lo tratan como antes. Por eso un pago se arma siempre con `abonos.aplicar` (o `cartera.cobrar`), también
en las pruebas: con `UPDATE movimientos SET pagado_con_id = …` la guía quedaría pagada sin partes, como lo que dejó la
migración, y `revisar_invariantes` la señalaría.

Depurar la cartera no crea partes: une una guía sin abonos con la venta que la pagó, como antes (`cartera.enlazar_pagos`),
y «Deshacer» la suelta (`cartera.deshacer_enlace`).

Pruebas: `test_abonos_modelo.py` (el modelo y las invariantes después de cada operación), `test_saldo_abonos.py` (el
saldo en la caja, Inicio, Clientes, Buscar guía y Pendientes) y `test_migracion_abonos.py`
(la migración no cambia ninguna cifra). Con la variable `ABONOS_COPIA_BASE`, esta última compara también sobre una
copia de la base real; nunca sobre la carpeta `datos` del programa (la rechaza). La copia se hace con el programa
cerrado, copiando el archivo, y la prueba trabaja sobre esa copia. La base de `datos` nunca se abre con SQLite, ni en
solo lectura: está en modo WAL y SQLite deja junto a ella los archivos `-shm` y `-wal`. Si junto a la base hay un
`contabilidad.db-wal` con contenido (el programa no se cerró bien), se copia también, como `real.db-wal`.

```powershell
Copy-Item 'datos\contabilidad.db' '<carpeta>\real.db'
$env:ABONOS_COPIA_BASE = '<carpeta>\real.db'
& .\runtime\python\python.exe -m pytest -q -s tests\test_migracion_abonos.py
Remove-Item Env:\ABONOS_COPIA_BASE
```
