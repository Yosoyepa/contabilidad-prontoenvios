# Contabilidad Prontoenvíos

Programa de escritorio para la contabilidad diaria de un punto de correo certificado (Certipostal): caja del día con
pistola de códigos de barras, gastos con soportes, cartera (créditos y abonos), cuentas de efectivo, Nequi y bancos,
informes y cierre de mes. Reemplaza los libros de Excel «CONTROL CAJA DIARIA» e «INGRESOS Y EGRESOS <MES>» y puede
importar todos los libros antiguos de esas plantillas.

Versión 1.1.0 · Windows 10 y 11 · Python 3.14 portátil · FastAPI, Jinja2 y Alpine.js · SQLite

## Resumen

El programa está en uso en la oficina desde diciembre de 2026: un portátil hace de computador principal y los demás
computadores trabajan como cajas por la red local, sin internet. La historia de los libros de Excel quedó migrada.
Lo que sigue (continuidad del principal, nube y modo sin conexión) son planes.

- [Resumen ejecutivo](docs/RESUMEN_EJECUTIVO.md)
- [Planes a futuro](docs/PLANES_A_FUTURO.md)

## Cómo funciona en la oficina

- **Un computador principal** guarda los datos (base SQLite, soportes y copias de seguridad) y atiende a los demás por
  la red local, en el puerto 8765 (o uno de los 29 siguientes si está ocupado).
- **Las cajas** son instalaciones completas del programa sin datos propios: abren la ventana del programa del
  principal. Lo encuentran solas: por la dirección guardada, por el nombre del equipo o recorriendo la red.
- **No hace falta internet:** basta el router. Sin el principal encendido y con Contabilidad abierta, las cajas no
  pueden trabajar.
- **El rol decide lo que cada persona puede hacer,** no el computador. Solo funcionan en el principal: escanear con el
  escáner, los cuadros de Windows para elegir carpetas o archivos, abrir carpetas del programa, recuperar una copia
  desde un archivo y «¿Olvidó su contraseña?».

Instalar, actualizar, dar el permiso para las cajas y resolver problemas: [docs/INSTALADOR.md](docs/INSTALADOR.md).

## Requisitos

- Windows 10 u 11 de 64 bits.
- Microsoft Edge (viene con Windows): el programa se abre en su propia ventana de Edge en modo aplicación. Sin Edge ni
  Chrome se abre en el navegador predeterminado.
- Para preparar el entorno desde el código: internet la primera vez (descarga Python y las librerías).

## Preparar el entorno desde el código

La carpeta `runtime\` (Python portátil y librerías) no está en el repositorio. Se rehace con:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File instalar.ps1 -Dev
```

`instalar.ps1` descarga de python.org el Python 3.14.10 embebido (amd64) en `runtime\python`, habilita
`site-packages`, instala pip y las versiones exactas de `requirements.lock`. Con `-Dev` instala además
`requirements-dev.txt` (pytest y httpx). No instala nada en Windows ni cambia el PATH. `instalar.bat` hace lo mismo
sin `-Dev`.

## Abrir el programa

```powershell
runtime\python\pythonw.exe run.py --ventana
```

Esta copia usa su propia carpeta `datos\` (vacía al principio) y no cambia los datos ni los accesos directos de una
instalación que funcione. En un computador sin el programa instalado, la primera vez crea «Contabilidad» en el
Escritorio y en el menú Inicio; para evitarlo, agregue `--sin-accesos`. Puerto, acceso en red y carpeta de datos:
`config.ini`. `Iniciar Contabilidad.bat` abre el programa en modo consola, en el navegador (si falta `runtime\`, antes
lo prepara con `instalar.ps1`).

Instalado, el programa queda en `%LOCALAPPDATA%\Programs\Contabilidad` y sus datos en la carpeta `datos` de esa
instalación (base, soportes y copias). Se abre con «Contabilidad» en el Escritorio o en el menú Inicio
(`runtime\python\pythonw.exe run.py --ventana`).

## Pruebas

```powershell
runtime\python\python.exe -m pytest
```

Unas 2.000 pruebas. Unas pocas se omiten si no se indica una copia de datos reales (variables `IMPORTADOR_MUESTRAS`,
`ABONOS_COPIA_BASE` y `CONTABILIDAD_BASE_V1`) o si no se pide abrir los cuadros de Windows de verdad
(`CONTABILIDAD_PROBAR_CUADROS=1`). Esas copias de datos reales nunca van al repositorio.

## Armar el instalador

```powershell
runtime\python\python.exe -I instalador\construir.py "..\Instalador de Contabilidad"
```

Deja la carpeta «Instalador de Contabilidad» (`Instalar Contabilidad.cmd` y `programa\`), sin datos, sin pruebas y sin
documentos de desarrollo. Si esa carpeta ya tiene un instalador anterior, lo reemplaza; si tiene otros archivos, se
detiene sin tocarlos. Se lleva a cada computador en una memoria USB y se abre con doble clic en «Instalar
Contabilidad». **La ruta probada es la copia por memoria USB.** Un instalador descargado de internet (por ejemplo, un
.zip de GitHub) no se ha probado en estos computadores: Windows marca los archivos descargados y el Control inteligente
de aplicaciones podría bloquearlos.

## Documentación

| Documento | Qué tiene |
|---|---|
| [docs/RESUMEN_EJECUTIVO.md](docs/RESUMEN_EJECUTIVO.md) | Qué es, en qué estado está, riesgos y próximos pasos |
| [docs/PLANES_A_FUTURO.md](docs/PLANES_A_FUTURO.md) | Continuidad del principal, nube y modo sin conexión |
| [docs/INSTALADOR.md](docs/INSTALADOR.md) | Principal y cajas, permisos, actualizar, desinstalar, problemas |
| [docs/ESTRUCTURA.md](docs/ESTRUCTURA.md) | Estructura del código, rutas y base de datos |
| [docs/INTERFAZ.md](docs/INTERFAZ.md) | Guía de la interfaz: componentes y reglas |
| [docs/MANUAL.md](docs/MANUAL.md) | Reglas con que se leen los libros de Excel |
| [docs/EVALUACION.md](docs/EVALUACION.md) | Por qué se construyó desde cero (proyectos de código abierto revisados) |
| [docs/manual/LEEME.md](docs/manual/LEEME.md) | El taller que genera el Manual de uso con datos inventados |
| [docs/Manual de uso.pdf](docs/Manual%20de%20uso.pdf) | El manual para quien usa el programa (también en Ayuda › Manual de uso) |

## Estructura del código

```
app/
  main.py            aplicación FastAPI (sesiones, rutas, errores)
  config.py          config.ini y rutas de datos; red.py = computador principal y cajas
  ventana.py         ventana propia del programa y accesos directos; servidor.py = solo el servidor
  schema.sql, db.py  base SQLite (WAL); migraciones/ = cambios de la base; seed.py = datos iniciales
  services/          lógica: movimientos, caja (cuadre/cierre), cartera y abonos, cuentas, informes,
                     categorizar (reglas), terceros, adjuntos, escaner (WIA), respaldo, auth
  importers/         lectura de las plantillas Excel: caja_diaria, mensual, plataforma (CSV/xlsx);
                     runner.py = detección, vista previa, importación y deshacer
  exporters/         libros de Excel: listados (excel.py), informes, cartera y cuentas (excel_*.py)
  web/               rutas: API JSON y páginas, un módulo por área (ver docs/ESTRUCTURA.md)
  templates/, static/ interfaz (Jinja2 + Alpine.js, sin compilación; guía en docs/INTERFAZ.md)
instalador/          el instalador (motor.py, sistema.py, instalar.py, interfaz/) y construir.py
lanzador/            el ícono y el lanzador .exe (no se usa: lo bloquea el Control inteligente)
docs/manual/         el taller del Manual de uso
tests/               pruebas (pytest)
```

## Convenciones

Dinero en pesos enteros (COP), fechas ISO `AAAA-MM-DD`. Una venta a crédito es un ingreso con `es_credito = 1` y sin
cuenta; su pago es otro ingreso de categoría `recaudo` (origen `cobro`). Un pago puede cubrir varias guías o solo una
parte de una (abono): lo que le da a cada guía queda en `pagos_creditos`, y el saldo de una guía es su valor menos esas
partes (`services/abonos.py`). Las entregas a la propietaria (categoría `propietaria`) no son gasto: los informes las
muestran aparte, como entregas.

## Control inteligente de aplicaciones

En los computadores de la oficina el Control inteligente de aplicaciones de Windows bloquea los `.exe` nuevos sin firma
(también `Contabilidad.exe`, que se compila de `lanzador/`) y no admite excepciones por programa: una exclusión de
Microsoft Defender no lo cambia. Por eso la entrada es un acceso directo a `pythonw.exe` (firmado por la Python
Software Foundation) y el instalador se abre con `Instalar Contabilidad.cmd`. Un `.exe` propio necesitaría un
certificado de firma de código.

## Si alguien olvida su contraseña

Nadie puede verla. En el computador principal, en la pantalla para entrar, «¿Olvidó su contraseña?» la restablece
desde ese computador. También se puede desde PowerShell:

```powershell
& "$env:LOCALAPPDATA\Programs\Contabilidad\runtime\python\python.exe" "$env:LOCALAPPDATA\Programs\Contabilidad\run.py" --restablecer-clave <usuario>
```

## Datos y privacidad

El repositorio no lleva datos del negocio: la carpeta `datos\` (base, soportes, copias y registro) y cualquier copia de
datos quedan fuera por `.gitignore`. El Manual de uso, sus capturas y las pruebas usan clientes y cifras inventados.
Conviene que el repositorio sea privado.
