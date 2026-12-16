# Manual de uso · taller

Esta carpeta arma el **Manual de uso** del programa en PDF: toma capturas reales del programa con datos inventados,
les dibuja encima los recuadros, los números de los pasos, el puntero del mouse y las teclas, reparte el texto en
páginas tamaño carta y revisa el resultado antes de entregarlo. El texto del manual está en `contenido\`, un archivo
por capítulo; el resto es el motor y el diseño.

Lo que hay que saber para escribir los capítulos que faltan está aquí. Qué va en cada capítulo lo dice `PLAN.md`;
cómo se escribe, `GUIA-DE-REDACCION.md`.

---

## 1. Generar el manual

Desde la carpeta del programa (la que tiene `runtime\` y `app\`):

```
runtime\python\python.exe docs\manual\generar.py
```

Deja el manual completo en `docs\Manual de uso.pdf`. No necesita internet ni instalar nada: usa el Python del
programa y Microsoft Edge (viene con Windows), sin abrir ventanas.

| Opción | Qué hace |
|---|---|
| (ninguna) | El manual completo: hace todas las capturas y deja `docs\Manual de uso.pdf`. |
| `--muestra` | Solo lo que dice `[muestra]` en `contenido\manual.toml`. Deja `docs\manual\salida\muestra.pdf`. |
| `--capitulo CLAVE` | Solo ese capítulo (por su `clave`) o ese tema (por su `id`). Se puede repetir. Deja `salida\manual-CLAVE.pdf`. Los números de capítulo y de sección son los del manual completo. |
| `--sin-capturas` | No abre el programa: usa las capturas que ya están en `capturas\`. Para cambios de texto o de diseño; tarda segundos. |
| `--png` | Además, una imagen por página en `salida\paginas-<nombre>\`, para revisar a ojo. |
| `--salida RUTA.pdf` | Otro nombre o lugar para el PDF. |

Para trabajar en un capítulo, lo más rápido es:

```
runtime\python\python.exe docs\manual\generar.py --capitulo caja-del-dia --png
```

y mirar las imágenes de `salida\paginas-manual-caja-del-dia\`. Si solo cambió el texto, agregue `--sin-capturas`.

### Qué dice al terminar

- Una línea por página con lo que sobra abajo («libre abajo: 12.4 mm»).
- `Aviso: …` para lo que conviene mirar pero no impide el PDF (por ejemplo, una tecla dibujada que no encontró un
  lugar del todo libre).
- Si algo está mal, dice **No se pudo generar el manual** y la razón (archivo, tema, figura, página y qué hacer; ver
  la sección 8). En ese caso el PDF anterior no se toca.

### Datos, puertos y carpetas de la corrida

- Las capturas se hacen con el programa corriendo en una **carpeta propia de la corrida**
  (`salida\_trabajo\corrida-<PID>\datos`) con datos inventados (`motor\datos_demo.py`). Nunca se abren los datos
  reales (`datos\`) ni la base de prueba. La carpeta de la corrida se borra al terminar.
- Las personas de muestra son Marta Ruiz, la administradora (usuario `marta`), y Raúl Galeano, el cajero (usuario
  `raul`). Sus contraseñas se inventan en cada corrida, viven solo en memoria y no se escriben en ningún archivo.
- El negocio de muestra es «Prontoenvíos · Correo certificado · Punto Certipostal», Pasto. Clientes, guías (12 cifras
  que empiezan por 9000) y valores son inventados. Las fechas son relativas al día de la corrida: 54 días hábiles
  registrados en el programa (sin domingos) hasta hoy, y antes 34 días de historia traída de un libro de Excel de
  muestra. Cada día tiene su propio sorteo: lo que se ve (ventas, guías, nombres) es siempre lo mismo, pero las fechas
  de las figuras cambian con cada corrida, y la hora de cada registro es la de la corrida (los datos se cargan por la
  API del programa, como lo haría una persona, en unos 30 segundos). Los escenarios D0 a D13 (`PLAN.md`, 4.3) y cómo
  se usa cada uno en una figura: sección 4.6.
- La corrida crea además un perfil de Windows de muestra (`corrida-<PID>\perfil-usuario`, con Descargas, Documentos y
  Escritorio) y el programa corre con él: las carpetas que sugiere el programa (Importar Excel, la carpeta de escaneos)
  son las de ese perfil, con los archivos de muestra (4.6), nunca las de quien genera.

| Variable de entorno | Por defecto | Para qué |
|---|---|---|
| `MANUAL_TRABAJO` | `docs\manual\salida\_trabajo` | Dónde va la carpeta de cada corrida (`corrida-<PID>`: datos de muestra, capturas nuevas y perfiles de Edge). Se borra al terminar. |
| `MANUAL_PROGRAMA` | dos carpetas arriba de `docs\manual` | La carpeta del programa (la que tiene `app\` y `runtime\`), si la carpeta del manual es una copia que no está dentro del programa. |
| `MANUAL_PUERTO_PROGRAMA` | 8811 | El programa con los datos de muestra. |
| `MANUAL_DEVTOOLS_CAPTURAS` | 9511 | Edge sin ventana que toma las capturas. |
| `MANUAL_DEVTOOLS_IMPRESION` | 9512 | Edge sin ventana que arma las páginas e imprime el PDF. |
| `MANUAL_PUERTO_INSTALADOR` | el del programa más 100 (8911) | El instalador de las figuras de `programa = "instalador"` (4.7). Solo se abre si el capítulo tiene una. |

Si uno de esos puertos está ocupado, el mensaje lo dice; cambie el puerto con su variable, por ejemplo
`$env:MANUAL_PUERTO_PROGRAMA = "8821"` en PowerShell antes de correr `generar.py`. Al terminar (bien o mal) se cierran
el programa y Edge. Si la corrida se interrumpe (Ctrl+C, la ventana cerrada), Windows los cierra con ella: van en un
mismo grupo de procesos. Si algo quedó vivo, la corrida siguiente lo cierra al empezar y lo dice («Se cerró …, que
dejó abierto una corrida anterior interrumpida»).

### Datos de muestra: ningún nombre de una persona real

Los nombres de `motor\datos_demo.py` (personas del programa, clientes, clientes a crédito y destinatarios) son
inventados y ninguno puede ser el de una persona de verdad. Si agrega o cambia uno, revíselo antes de generar:

1. Copie la base de datos del programa y los libros de Excel de la oficina a una carpeta temporal fuera del programa.
   Nunca trabaje sobre los originales.
2. En esa misma carpeta, con un script que no se guarda en el programa, lea los nombres de `datos_demo.py` (con
   `ast`, sin importarlo), quíteles tildes y mayúsculas y busque en los textos de las copias el nombre completo y el
   primer nombre con el último apellido.
3. El script imprime solo cuántas coincidencias hay, nunca los nombres reales. Si hay alguna, cambie ese nombre por
   una combinación poco común y repita.
4. Borre la carpeta temporal.

La última revisión (9 de diciembre de 2026, con todos los nombres de D0 a D13: personas, clientes, clientes a crédito,
el cliente de los abonos, destinatarios, las tres formas de «Cooperativa Los Andes», el «Pagado a» de los gastos y
los datos del negocio; 44 nombres en total) se hizo contra copias de la base de prueba y de los libros y reportes de
la oficina, y dio cero coincidencias. Los teléfonos de muestra siguen un patrón
que se nota inventado (`300 000 00 01`, `300 000 00 02`…).

### Trabajar en paralelo

Una sola corrida a la vez por carpeta del manual: al empezar, `generar.py` toma el candado `salida\.corriendo`, con
su número de proceso. Si otra corrida está en marcha, lo dice y no toca nada. Para que dos personas generen a la vez:

- Cada una trabaja en su propia copia de la carpeta del manual. Si la copia no está dentro del programa, la variable
  `MANUAL_PROGRAMA` dice dónde está.
- Cada corrida usa sus propios puertos (`MANUAL_PUERTO_PROGRAMA`, `MANUAL_DEVTOOLS_CAPTURAS` y
  `MANUAL_DEVTOOLS_IMPRESION`), distintos de los de la otra. El del instalador sale solo (el del programa más 100) o
  de `MANUAL_PUERTO_INSTALADOR`. Los de cada redactor están en `PLAN.md`, 6.1.
- Para dejar la carpeta de trabajo en otro lugar (por ejemplo, una carpeta temporal), use `MANUAL_TRABAJO`.

Por ejemplo, en PowerShell, con el programa en `C:\Contabilidad` y la copia del manual en `C:\Copias\manual`:

```
$env:MANUAL_PROGRAMA = "C:\Contabilidad"
$env:MANUAL_PUERTO_PROGRAMA = "8821"; $env:MANUAL_DEVTOOLS_CAPTURAS = "9521"; $env:MANUAL_DEVTOOLS_IMPRESION = "9522"
C:\Contabilidad\runtime\python\python.exe C:\Copias\manual\generar.py --capitulo caja-del-dia --png
```

### Tiempos

La muestra (18 capturas y 1 dibujo) tarda cerca de dos minutos: unos segundos por captura, más la carga de los
datos de muestra (unos 30 segundos, una vez por corrida). El manual completo tarda en proporción a sus figuras. Con
`--sin-capturas`, unos 10 segundos.

### Probar el Taller

Después de cambiar el motor o el diseño (no hace falta al escribir contenido):

```
runtime\python\python.exe docs\manual\probar_taller.py
```

En una copia temporal de esta carpeta, genera cada capítulo solo (`--capitulo`) y el manual completo con la forma
del PLAN de la ronda 2 (18 capítulos, unas 91 secciones, un contenido de 5 páginas y 8 capítulos en la portadilla de
la parte 2): a los capítulos que tienen menos secciones que esa forma (hoy el 3, el 5 y el 11) les agrega secciones
de relleno al final, en la copia. Lo hace tres veces, con más o menos relleno, para que el final del contenido caiga
en distintos lugares de la página. Usa las capturas guardadas (`capturas\`). Tarda unos cinco minutos, borra la copia
al terminar y dice «Prueba superada» o qué falló. Usa los puertos de las variables de arriba. Pasó el 9 de diciembre
por la tarde: los 19 capítulos solos y el manual de 139 a 148 páginas.

---

## 2. Cómo está hecho

```
docs\manual\
  generar.py            el comando que arma el manual
  probar_taller.py      la prueba del Taller, en una copia (sección 1, «Probar el Taller»)
  contenido\            el texto: manual.toml y un .toml por capítulo (con sus figuras)
  estilo\               manual.css, paginar.js, plantillas\ (documento, portada, portadilla, contraportada) y
                        recursos\ (Instrument Sans con su licencia, logos de EU Logística del Sur, ícono del programa)
  motor\                el código (ver abajo)
  capturas\             <id>.png y <id>.json de cada figura (se generan; se pueden borrar)
  salida\               HTML intermedio, PDF de la muestra o de un capítulo, imágenes de las páginas
  PLAN.md               qué va en cada capítulo (lo escribe «Plan y redacción»)
  GUIA-DE-REDACCION.md  cómo se escribe (lo escribe «Plan y redacción»)
```

| Archivo de `motor\` | Qué hace |
|---|---|
| `rutas.py` | Las carpetas (todas relativas a `docs\manual`), los puertos y dónde está Edge. |
| `contenido.py` | Lee y revisa los TOML: cualquier error sale con el archivo, el tema y lo que falta, antes de capturar. |
| `programa.py`, `servidor_programa.py` | Arrancan el programa en su puerto, con la carpeta de datos de la corrida. |
| `procesos.py` | El candado de la carpeta del manual y el grupo de procesos de la corrida (el programa y Edge se cierran con ella). |
| `datos_demo.py` | Crea el mes de operación inventada por la API del programa, como lo haría una persona (nunca con SQL). |
| `instalador_muestra.py`, `_correr_instalador.py` | Abren el instalador de verdad para una figura del capítulo 11, con las variables de prueba (4.7), y lo dejan todo como estaba al cerrarlo. |
| `cdp.py` | Maneja Edge sin ventana por DevTools: navegar, teclado, ratón, capturas, PDF. |
| `capturas.py` | Por cada figura: entra con la persona que pide, hace las acciones, mide los controles en la página y guarda el recorte y las marcas. Las capturas de una corrida pasan a `capturas\` todas juntas y solo si todas salieron bien; las que ya no usa ninguna figura se borran. Cada una anota la huella de las pantallas del programa (plantillas, CSS y JavaScript): con `--sin-capturas`, si el programa cambió, avisa qué capturas son de otra versión. |
| `figuras.py` | Dibuja en vector (SVG) los recuadros, números, puntero, cursor de texto, teclas, el marco de ventana y los dibujos propios. |
| `marcado.py` | El marcado del texto (negrita, teclas, rutas, referencias). |
| `componer.py` | Arma el HTML del manual: portada, índice, temas, figuras y referencias. |
| `estilo\paginar.js` | En Edge: reparte las piezas en páginas fijas, mide cada página y falla si algo no cabe o queda chico. Mientras reparte, los números de página del índice y de las referencias valen «000», el más ancho; los de verdad se ponen al final, así una referencia que llega al borde de la página no se pasa cuando recibe su número. |
| `imprimir.py`, `pdf_a_png.ps1` | Revisan el PDF (páginas, letra incrustada, enlaces, marcadores contra los títulos, título) y lo pasan a imágenes. |

El recorrido de una corrida: leer y revisar el contenido → capturas (primero las de etapa `primer-uso`, sobre el
programa vacío; luego se cargan los datos de muestra y se hacen las demás) → armar el HTML → repartir en páginas y
medir → imprimir el PDF → revisar el PDF.

---

## 3. El contenido

### 3.1 `contenido\manual.toml`

```toml
titulo = "Manual de uso"
producto = "Contabilidad de la oficina"
negocio = "Prontoenvíos"                                   # va como texto aparte, nunca junto al logo
negocio_detalle = ["Correo certificado · Punto Certipostal", "Pasto, Nariño"]
lead = "Las tareas de cada día, paso a paso, con las pantallas del programa."
# version = "1.0.0"    si no se escribe, sale la del programa (app\__init__.py)

[[parte]]               # las partes, en este orden
clave = "inicio"        # «inicio» = los preliminares: sin número ni portadilla
titulo = "Antes de empezar"
portadilla = false

[[parte]]
clave = "dia-a-dia"
titulo = "El día a día"
resumen = "Lo que se hace cada día en la oficina."         # sale en la portadilla de la parte

[muestra]               # lo que sale con --muestra: capítulos (clave) o temas (id)
incluye = ["preliminares", "abrir-y-entrar"]
sin_portadilla = ["consulta"]                              # partes que en la muestra van sin portadilla
```

La fecha de la portada y de la contraportada es el mes en que se genera. Las partes de hoy son `inicio`, `dia-a-dia`,
`administracion` y `consulta` (`PLAN.md`, 3.2). La portadilla de una parte lista sus capítulos, cada uno con su
`resumen`, sin las secciones (esas van en el contenido); `portadilla = false` la quita. Si una parte tiene tantos
capítulos que la lista no cabe, el Taller aprieta la portadilla por pasos (menos aire arriba, el resumen más chico y,
al final, sin resumen). `probar_taller.py` lo comprueba con la forma del PLAN, que tiene 8 capítulos en la parte 2.

### 3.2 Un capítulo: `contenido\NN-nombre.toml`

Un archivo por capítulo. El nombre del archivo solo sirve para encontrarlo: use los de `PLAN.md`, apartado 4.4, que
empiezan con el número del capítulo en el PLAN (`03-caja-del-dia.toml`).

```toml
clave = "caja-del-dia"          # minúsculas, sin tildes, con guiones; único en todo el manual
parte = "dia-a-dia"             # una clave de [[parte]] de manual.toml: dia-a-dia, administracion o consulta
titulo = "La caja del día"
orden = 3                       # el número del capítulo en PLAN.md (los preliminares, 0)
quien = "El cajero"             # para quién es: sale en «Quién» de cada tema
resumen = "…"                   # una línea: qué se aprende; sale en la portadilla de la parte

[[figura]]                      # opcional: figuras que no son de un tema en particular (se declaran igual que en 4)
...

[[tema]]
...
```

Cada capítulo lleva el número de su `orden`, aunque falten capítulos anteriores (en la muestra, el 4 va después del
2), y sus temas se numeran 4.1, 4.2… en el orden del archivo. Los números deben quedar en orden de una parte a la
siguiente; no repita un `orden`. Un capítulo de un solo tema con su mismo título (por ejemplo «Teclas rápidas») va
sin número de sección: se nombra como capítulo. En el índice no sale para quién es cada capítulo: solo la marca «Solo
la administradora», junto al capítulo si todos sus temas llevan `solo_administradora = true`, o si no, junto a cada
tema que la lleve.

### 3.3 Un tema

Cada tema empieza en una página nueva. Si no cabe en una, sigue en la siguiente con «(continúa)».

```toml
[[tema]]
id = "registrar-venta-pistola"  # minúsculas, sin tildes, con guiones; único en todo el manual
titulo = "Registrar una venta con la pistola"
para_que = "Una oración: para qué sirve la tarea."
donde = "((Caja del día))"      # «Dónde»: la pantalla o el camino por el menú
quien = "El cajero"             # si no se escribe, el del capítulo; quien = "" lo quita de la cabeza
solo_administradora = true      # en vez de «Quién», el sello «Solo la administradora»
tipo = "tarea"                  # tarea (por defecto), referencia, texto, problemas o convenciones (hoy no cambia el dibujo)

[[tema.figura]]                 # las figuras del tema (sección 4)
...

[[tema.bloque]]                 # el contenido, en orden (sección 3.4)
...
```

Un `id` de tema no puede ser igual a la `clave` de un capítulo. Un tema se puede pasar de un archivo a otro sin
romper nada: las referencias van por el `id`.

### 3.4 Los bloques

Cada `[[tema.bloque]]` lleva una sola cosa:

| Bloque | Cómo se escribe | Qué sale |
|---|---|---|
| Texto | `texto = """Un párrafo.` ⏎⏎ `Otro párrafo."""` | Párrafos (una línea en blanco los separa). Un párrafo que termina en «:» presenta lo que sigue (una lista, una tabla): como un subtítulo, nunca queda solo al pie de una página. |
| Subtítulo | `subtitulo = "Si la caja no cuadra"` | Un subtítulo dentro del tema (no va al índice). |
| Pasos | `pasos = ["Primero…", "Después…"]` | Pasos numerados; la numeración sigue en todo el tema, también después de un subtítulo (una tarea larga partida en dos listas). Con `inicio = N`, ese bloque se numera desde N: con `inicio = 1`, un segundo procedimiento del mismo tema empieza otra vez en 1 (vale también en `paso`). Los números de las marcas de su figura (`numero`) siguen la misma cuenta. |
| Pasos con figura | `pasos = [...]` y `figura = "id"` | La figura al lado de los pasos si cabe a su tamaño (hasta unos 110 mm impresos); si no, arriba, con los pasos debajo. Se fuerza con `disposicion = "al_lado"` o `"debajo"` (los pasos debajo de la figura). |
| Un paso | `paso = "…"` (y si quiere `figura = "id"`) | Un paso; la figura va dentro del paso, debajo del texto. |
| Figura sola | `figura = "id"` | La figura del ancho que le toque, sin pasos. `leyenda = "…"` cambia su leyenda. |
| Figuras en fila | `figuras = ["id-1", "id-2"]` | Dos o tres figuras lado a lado (se achican para caber). |
| Zonas | `zonas = [{ numero = 1, nombre = "El menú.", texto = "…" }]` | Lista numerada de las partes de una pantalla. Con `figura = "id"`, al lado de la figura si cabe; si no, debajo (`disposicion`, como en los pasos). |
| Notas | `consejo = "…"`, `atencion = "…"` o `importante = "…"` | Nota con filete e ícono. `titulo = "…"` cambia el rótulo. |
| Tabla | `tabla = { columnas = ["Tecla", "Qué hace"], anchos = [26, 74], filas = [["…", "…"]] }` | Tabla (anchos en %). Si no cabe, se parte por filas y repite la cabeza. |
| Lista | `lista = ["…", "…"]` | Viñetas (úselas poco: casi siempre son pasos). |
| Problema | `problema = "Sale «…»."` y `solucion = "…"` | Fila «Qué pasa / Qué hacer» (la cabeza sale sola). |
| Término | `termino = "Base"` y `definicion = "…"` | Fila de glosario. Con `ver = "id"` (una sección o la clave de un capítulo), debajo dice dónde se explica, con su página y su enlace: «Sección 3.2, página 22.». Un id que no existe detiene el motor. |
| Muestras | `muestras = [{ simbolo = "numero", texto = "…" }]` | Solo para «Cómo usar este manual»: cómo se ve cada marca. `columnas = 2`, `figura = "id"`. Símbolos: numero, recuadro, puntero, doble-clic, cursor, tecla, negrita, ruta, solo, consejo, atencion, importante (con `ejemplo = "…"` para tecla, negrita y ruta). |

### 3.5 El marcado del texto

| Se escribe | Sale | Para |
|---|---|---|
| `**Guardar**` | **Guardar** | Nombres de botones, campos, menús y pantallas, tal como se ven. |
| `[[Enter]]`, `[[Ctrl+B]]`, `[[F1]]`, `[[↓]]` | tapas de tecla | Teclas, en el texto, las tablas y las leyendas: «presione la tecla `[[Enter]]`», «presione `[[Ctrl+B]]`». Nombres: Enter, Esc, Tab, Mayús, Ctrl, Alt, Supr, Inicio, Fin, Espacio, Retroceso, Bloq Mayús, Windows, flechas (↑ ↓ ← → o arriba, abajo…). `[[Más]]` es la tecla +. «tecla» y la tapa que sigue no se separan al final del renglón, ni la tapa del punto o la coma que la sigue. |
| `((Configuración › Usuarios y permisos))` | Configuración › Usuarios y permisos | El camino por el menú, en «Dónde» y en referencias cortas (una solución del capítulo de problemas). Separe con «›», nunca con «>». En los pasos, con palabras: «En **Configuración**, haga clic en **Usuarios y permisos**». |
| `{3}` | el círculo del paso 3 | Nombrar un paso o una marca de figura en el texto. |
| `sección @[entrar]`, `capítulo @[problemas-frecuentes]` | sección 1.2, página 6 (con enlace) | Referencias. Escriba antes «sección» (un tema) o «capítulo» (un capítulo, o el tema de un capítulo de un solo tema, como `capítulo @[teclas]`); también vale después de «y» o de una coma. El compositor lo revisa. Los preliminares no se nombran así (no tienen número): nómbrelos por su título. |
| `«…»` | «…» | Mensajes del programa, tal cual y sin negrita. También lo que la persona escribe como ejemplo («15000»). |
| `\\*`, `\\[`, `\\(`, `\\{`, `\\@` | el carácter | Escribir esos caracteres sin marcado. Entre comillas dobles de TOML la barra va doble (`"\\*"`); entre comillas simples (`'\*'`), sencilla. |

En los TOML, un texto largo va entre `"""` y una barra `\` al final de la línea la une con la siguiente. Una línea en
blanco dentro del texto empieza otro párrafo. En la muestra o con `--capitulo`, una referencia a un tema que no está
en ese PDF sale con su número, sin página ni enlace.

---

## 4. Las figuras

Una figura se declara en el tema que la usa (`[[tema.figura]]`) y se muestra desde un bloque (`figura = "id"`). Toda
figura declarada debe usarse; toda figura usada debe estar declarada.

### 4.1 Ejemplo

```toml
[[tema.figura]]
id = "entrar-formulario"                 # también es el nombre de capturas\entrar-formulario.png
pantalla = "/login"                      # la ruta que se abre
sesion = "ninguna"                       # sin entrar (la pantalla Entrar)
acciones = [                             # lo que se hace antes de capturar, como una persona
  { escribir = "{usuario_cajero}", en = "#usuario" },
  { escribir = "{clave_cajero}", en = "#clave" },
]
contexto = [".ingreso-cabeza"]           # que el recorte incluya también el título
margen = [24, 96, 24, 24]                # px de pantalla alrededor: arriba, derecha, abajo, izquierda
leyenda = "La pantalla **Entrar** con el usuario y la contraseña escritos."

[[tema.figura.marca]]                    # paso 1: escribir
en = "#usuario"
tipo = "escribir"

[[tema.figura.marca]]                    # paso 2: escribir
en = "#clave"
tipo = "escribir"

[[tema.figura.marca]]                    # paso 3: clic…
en = "#form-ingreso button[type=submit]"
tipo = "clic"

[[tema.figura.marca]]                    # …o la tecla Enter, en el mismo botón y sin número propio
en = "#form-ingreso button[type=submit]"
tipo = "tecla"
tecla = "Enter"
numero = 0

[[tema.bloque]]
pasos = [
  "En **Usuario**, escriba su usuario.",
  "En **Contraseña**, escriba su contraseña.",
  "Haga clic en **Entrar** o presione la tecla [[Enter]].",
]
figura = "entrar-formulario"
```

### 4.2 Las claves de una figura

| Clave | Valores | Qué hace |
|---|---|---|
| `id` | minúsculas con guiones | Nombre de la figura y de su captura. Único en el manual. |
| `pantalla` | `"/ruta"` | La pantalla que se abre (obligatoria, menos en los dibujos). |
| `sesion` | `administradora` (por defecto), `cajero`, `ninguna` | Con quién se entra antes de abrir la pantalla. `ninguna`: sin entrar (Entrar, primer uso). |
| `permisos_cajero` | lista con `"informes"`, `"bancos"`, `"movimientos"`, `"cartera"`; `[]` = ninguna | Solo con `sesion = "cajero"`: las casillas de «Lo que puede ver el cajero» que tiene encendidas durante esta figura (D10). Sin la clave, las cuatro (así quedan los datos). Después de la figura se vuelven a encender todas. |
| `etapa` | `normal` (por defecto), `primer-uso` | `primer-uso`: se captura primero, sobre el programa vacío, en el orden en que está declarada. |
| `acciones` | lista (4.4) | Lo que se hace antes de la captura. |
| `despues` | lista (4.4) | Lo que se hace después de la captura (por ejemplo, pasar al siguiente paso del primer uso). |
| `recorte` | `"auto"` (por defecto), `"pantalla"`, `"#selector"` | `auto`: alrededor de las marcas, sus etiquetas y el `contexto`. `pantalla`: la pantalla entera (no cumple la regla de la letra, 4.5). Un selector: ese elemento (y las marcas, si quedan afuera). |
| `margen` | `24` o `[arriba, derecha, abajo, izquierda]` | px de pantalla alrededor del recorte. Dé más donde deba ir un número o una tecla, y abajo y a la derecha del puntero de un clic. Después el motor ajusta el borde: no corta renglones por la mitad, quita las franjas de otra parte de la pantalla que quedaron en el borde (el menú oscuro, el fondo), deja un poco de aire bajo el último renglón y deja entero el puntero. Lo que se recorta nunca pasa del borde de la ventana: si no cabe, desplace la pantalla (4.4). |
| `contexto` | lista de selectores | Lo que el recorte automático debe incluir además de las marcas (un título, una franja de totales). |
| `ocultar` | lista de selectores | Lo que no debe verse en la captura (lo de atrás de un menú, un pie que quedaría cortado). |
| `velo_liso` | `true` | El fondo de un cuadro, liso, sin la pantalla de atrás. |
| `foco` | `true` | Deja el foco donde quedó (un campo marcado, una lista abierta). Si no, se quita antes de capturar. |
| `atenuar` | `true` | Oscurece un poco todo menos lo recuadrado. |
| `marco` | `true` | La ventana entera, con la barra de título dibujada («Contabilidad»). A 1366 px no cumple la regla de la letra (4.5): no se usa en este manual. |
| `vista_general` | `true` | La pantalla entera para mostrar cómo es; solo marcas de tipo `zona`. Tampoco cumple la regla de la letra (4.5). |
| `ancho` | mm | Ancho impreso. Si no se da: el natural (0,2 mm por px de pantalla) o el de la página en una vista general. |
| `leyenda` | texto con marcado | La leyenda de la figura. |
| `dibujo` | `"acceso-directo"` | Un dibujo propio en vez de una captura: el Escritorio de Windows, que no se captura. |
| `ventana` | `[ancho, alto]` en px (de 320 a 2400) | El tamaño de la ventana para esta figura. Sin la clave, 1366 × 697 (el portátil de la oficina); las del instalador, 760 × 560. Sirve para una pantalla más alta sin desplazar (`[1366, 900]`) o para ver lo que sale con 1760 px o más. |
| `programa` | `contabilidad` (por defecto), `instalador` | `instalador`: la figura es de la ventana **Instalar Contabilidad** (4.7), no lleva `sesion`, `etapa` ni `permisos_cajero`. |
| `equipo` | `principal` (por defecto), `caja` | Solo en el instalador: el computador de muestra, CONTABILIDAD-1 (192.168.1.20, el principal) o CONTABILIDAD-2 (192.168.1.21, una caja). |
| `red` | `con-principal` (por defecto), `sin-principal` | Solo en el instalador: si el principal de muestra responde en la red de la oficina (para **Caja**: encontrado o no encontrado). |
| `permiso` | `si` (por defecto), `no`, `error` | Solo en el instalador: lo que contesta la persona al permiso de Windows para las cajas (simulado: el cuadro de Windows no se captura). |
| `pausar` | `copia`, `permiso` | Solo en el instalador: lo detiene mientras copia o mientras espera el permiso, para capturar esa pantalla. |

### 4.3 Las marcas

| Clave | Valores | Qué hace |
|---|---|---|
| `en` | selector | El control marcado. |
| `tipo` | `clic`, `doble-clic`, `escribir`, `tecla`, `zona` | `clic`: recuadro y puntero. `doble-clic`: recuadro y puntero con las dos ondas. `escribir`: recuadro y cursor de texto al final de lo escrito. `tecla`: la tapa de la tecla junto al control. `zona`: solo recuadro (una parte de la pantalla). |
| `tecla` | `"Enter"`, `"Ctrl+B"`, `"F1"` | La tecla de una marca `tecla`. |
| `numero` | entero | El número que lleva. Si no se da, el siguiente paso del bloque. `0`: sin número. |
| `punta` | `[x, y]` | Solo en `clic` y `doble-clic`: dónde cae la punta del puntero, en fracciones del ancho y del alto del control (0 a 1). Si no se da, justo después del texto del control; si el texto llega casi al borde del control, al pie del texto, con la flecha debajo. |
| `recuadro` | `false` | Sin recuadro (solo el número). Sirve para que se vea el anillo de foco del botón que viene marcado sin otro marco pegado a él: en una pregunta, los dos botones van así. |
| `todos` | `true` | Solo en `zona`: un recuadro alrededor de todo lo que se ve de lo que cumple el selector (una columna de campos, dos textos seguidos). |
| `lado` | `izquierda`, `derecha`, `arriba`, `abajo`, `esquina`, `esquina-der`, `esquina-abajo`, `esquina-abajo-der`, `arriba-der`, `abajo-der`, `dentro`, `junto` | Dónde va el número. Si no se da, el lugar que menos tape. `junto` (solo en `escribir`): dentro del campo, a la derecha del cursor; sirve cuando el mismo campo ya lleva otro número afuera (por ejemplo, [[Ctrl+B]] con el 1 y lo que se escribe con el 2). Un control pegado al borde de la ventana no deja lugar de ese lado (el recorte no pasa del borde): dé aire con un `js` comentado, como `06-nuevo-boton` (`padding-right` en `.encabezado-acciones`). |

Los números: las marcas sin `numero` toman, en orden, los números de los pasos del bloque que muestra la figura (si el
bloque trae los pasos 4 a 7, la primera marca lleva el 4). Si un paso nombra dos cosas (un campo y su repetición),
las dos marcas llevan el mismo `numero`. Un número fuera de los pasos del bloque es un error. Como mucho cinco números
por figura (`PLAN.md`, 4.1; el compositor lo revisa): si hacen falta más, dos figuras o un recorte. En una figura sin
pasos (figura sola, zonas) los números van de 1 en adelante.

El motor comprueba al capturar que cada control existe, se ve y que la punta del puntero cae sobre él. Los recuadros,
números y teclas buscan solos un lugar que no tape texto, otros controles ni las otras marcas (puntero, cursor). Un
mismo control con clic y tecla lleva un solo recuadro; la tecla va a la derecha del control, o del puntero si el
puntero sale por ese lado. Los números van, si hay lugar, a la izquierda, a la derecha, abajo o arriba; `arriba` y
`abajo` los alinean con el borde izquierdo del recuadro. En un botón sin texto (el de ayuda, una X), ponga la punta
abajo a la derecha (`punta = [0.84, 0.82]`) para que no tape el signo. Avisa (sin impedir el PDF) si el borde de la
figura corta el puntero, si un número o una tecla tapa la pantalla y si dos recuadros quedan a menos de 2 mm.

### 4.4 Las acciones

| Acción | Qué hace |
|---|---|
| `{ escribir = "texto", en = "#campo" }` | Hace clic en el campo, borra lo que tenga y escribe tecla por tecla. Comprueba que quedó escrito. |
| `{ escribir = "texto" }` | Escribe donde esté el foco. |
| `{ clic = "selector" }`, `{ doble_clic = "selector" }` | Clic (o doble clic) en el centro del control. |
| `{ mover = "selector" }` | Pasa el ratón por encima (si es la última acción, se queda ahí). |
| `{ tecla = "Ctrl+B" }` | Una tecla o combinación: Enter, Esc, Tab, abajo, arriba, izquierda, derecha, Inicio, Fin, Supr, Retroceso, Espacio, F1…, con Ctrl, Mayús o Alt. |
| `{ esperar = "selector", segundos = 10 }` | Espera a que el control aparezca y se vea. |
| `{ esperar_url = "/ruta?x=1", segundos = 10 }` | Espera a que el programa llegue a esa pantalla. |
| `{ pausa = 0.4 }` | Espera unos segundos (para que termine una animación). |
| `{ ir = "/ruta" }` | Abre otra pantalla. |
| `{ desplazar = "selector" }` | Trae el control al centro de la pantalla. |
| `{ subir = "{libro_caja}\|{libro_mensual}", en = "selector" }` | Elige uno o varios archivos (separados por `\|`) en un campo de archivo de la pantalla, sin abrir el cuadro de Windows: lo que pasa después de elegir en él. `en` es el campo (por defecto, el primer `input[type=file]` de la página; el campo suele estar oculto, basta que exista). Use los archivos de muestra (4.6). Campos: Importar Excel `.imp input[x-ref=archivos]`; cuadro **Soportes** `.soportes input[x-ref=archivos]`; reporte de Certipostal en la caja `input[x-ref=archivo]`. |
| `{ quitar_foco = true }` | Quita el foco. |
| `{ js = "…" }` | Último recurso, solo para preparar la vista. Nunca para cambiar datos (los datos se preparan en `datos_demo.py`) ni para poner un rótulo o un mensaje que el programa no muestra. Sirve para los arreglos de una captura que admite la guía de redacción (apartado 8): bajar o correr un cuadro, dar aire, desplazar la página (`window.scrollTo(0, 60)`; el motor captura lo que se ve después de desplazar). Cada arreglo lleva un comentario en el archivo. |

**Selectores.** CSS (`#usuario`, `.buscador input`, `#filas-saldos tr:nth-child(2) input`). Para elegir por el texto
que se ve, agregue `>>` y el texto: `button >> Guardar y terminar`, `#menu-usuario .menu-opcion >> Mi contraseña`.
Cuenta el primer elemento que se vea. Ojo: `>> texto` busca el texto como parte (sin mayúsculas) y también en el
`aria-label`: `>> Anular` tomó el lápiz «Abrir el pago (para corregirlo o anularlo)» de **Pagos recibidos**. Si dos
controles comparten la palabra, use el `aria-label` con `^=` (`.ca-pagos li button[aria-label^='Anular el pago']`).
Prefiera ids y clases propias de la pantalla (están en `app\templates\`).
Los que usa la muestra, probados:

| Pantalla | Selectores |
|---|---|
| Entrar (`/login`, `sesion = "ninguna"`) | `#usuario`, `#clave`, `#form-ingreso button[type=submit]`, `#olvido summary`, `#r-usuario`, `#restablecer-1 button`, `#r-codigo`, `#r-nueva`, `#r-nueva2`, `#restablecer-2 button[type=submit]` |
| Primer uso (`/primer-uso`, etapa `primer-uso`) | `#nombre`, `#usuario`, `#clave`, `#clave2`, `button[type=submit] >> Crear la cuenta y seguir`, `#fecha_saldos`, `#filas-saldos input`, `button[type=submit] >> Guardar y terminar` |
| Marco de todas las pantallas | `.lateral`, `.lateral-nav`, `.superior`, `.superior-datos`, `.superior-usuario`, `#menu-usuario .menu-opcion >> Cambiar de persona`, `.buscador input`, `.buscador-lista .resultado`, `.encabezado-titulo`, `.encabezado-acciones`, `.btn-ayuda`, `.pagina-interior`, `.panel-lateral`, `.panel-lateral-cabeza`, `#avisos .toast` |
| Cuadros comunes | `.dialogo.confirmacion` (y su `[data-principal]`, el botón que lo hace), `.dialogo[aria-labelledby=dlg-persona-titulo]`, `#dlg-persona-usuario`, `#dlg-persona-clave`, `.dialogo[aria-labelledby=dlg-miclave-titulo]`, `#dlg-miclave-actual`, `#dlg-miclave-nueva`, `#dlg-miclave-repetir`, `.dialogo[aria-labelledby=dlg-sesion-titulo]`, `#dlg-sesion-clave` |

Vistos en el recorrido del 7 de diciembre (sin probar todavía en una figura; compruébelos con `--capitulo`):

| Pantalla | Selectores |
|---|---|
| Caja del día (`/caja`) | `#caja-guia`, `#caja-valor`, `#caja-orden`, `#caja-base`, `button.pago >> Crédito` (y las demás formas de pago), `button.btn-primario.btn-l` (**Registrar**), `button >> Agregar gasto`, `button >> Cerrar caja`, `button[title^='Comparar la caja']` (**Comparar con el reporte**, a cualquier ancho), `#caja-acciones-boton` (**Más**; a 1366 px trae `#caja-acciones-menu button >> Soportes`, `#caja-acciones-menu button >> Imprimir` y, en un día cerrado con la administradora, `#caja-acciones-menu button >> Reabrir la caja`; probados el 9 de diciembre), `button[title^='Fotos y documentos']` (**Soportes** del día, solo con 1760 px o más), `button.salida` (un gasto o una entrega de la lista), `#caja-linea`, `.franja` |
| Inicio (`/`) | `#puesta-en-marcha`, `.puesta-pasos` (con `/?puesta-en-marcha=1`) |
| Importar Excel (`/importar`) | `.imp`, `.imp-nav`, `.imp-panel`, `.imp input[x-ref=archivos]`, `button >> Elegir carpeta…`, `button >> Revisar` |
| Configuración (`/configuracion/<sección>`) | `#cfg-pistola`, `#cfg-carpeta`, `#cfg-texto_recordatorio`, `#t-permisos` (lo que ve el cajero), `#segunda-copia`, `button >> Agregar persona`, `button >> Agregar gasto fijo`, `button >> Agregar cuenta`, `button >> Agregar categoría` |
| Cuadro **Soportes** | `.soportes`, `.soportes input[x-ref=archivos]`, `button >> Traer de la carpeta de escaneos`, `#dlg-soportes-carpeta` |

Después de escribir en un buscador o un filtro, espere el resultado con `esperar` (por ejemplo
`{ esperar = ".buscador-lista .resultado" }`) y una `pausa` corta: la lista se arma después de escribir.

**Textos que se cambian solos** al hacer las acciones:

| Se escribe | Se cambia por |
|---|---|
| `{clave}` | La contraseña de la persona de la figura (en el primer uso, la de la administradora). |
| `{clave_cajero}`, `{clave_administradora}` | La contraseña de esa persona. |
| `{usuario_cajero}`, `{usuario_administradora}` | Su usuario (`raul`, `marta`). |
| `{nombre_cajero}`, `{nombre_administradora}` | Su nombre («Raúl Galeano», «Marta Ruiz»). |
| `{guia_hoy}` | Una guía registrada hoy en los datos de muestra (12 cifras). |
| `{guia_corta}` | Las 4 últimas cifras de esa guía. |
| `{valor_hoy}` | Su valor («$ 13.800»). |
| `{cliente_credito}` | Un cliente a crédito («Inmobiliaria Altamira»). |
| `{busqueda}` | Una palabra para buscar («Altamira»). |
| `{codigo}` | El código de 6 cifras para restablecer la contraseña (lo lee del archivo que crea el programa). |
| `{hoy}`, `{dia_sin_cerrar}`… | Los datos de cada escenario: fechas, números, rutas de archivos (la lista, en 4.6). |

Los textos con llaves se cambian también en `pantalla`, en los selectores de las acciones y de las marcas, en
`contexto`, `recorte` y `ocultar`, y dentro de un `js`. Lo que no se conoce queda igual (por eso un `js` puede llevar
sus propias llaves).

### 4.5 Reglas de tamaño

- Impreso, el texto de la pantalla dentro de una figura no puede quedar por debajo de **6,5 pt**, tampoco en una
  vista general. El compositor lo calcula y falla si no se cumple: recorte menos pantalla, oculte lo que no hace
  falta o deje la figura más ancha (debajo de los pasos).
- Una figura al lado de los pasos deja al menos 62 mm para los pasos.
- Ninguna pieza (figura, fila de figura y pasos) puede ser más alta que una página (unos 237 mm).

La cuenta: letra impresa (pt) = letra en px × ancho impreso (mm) ÷ ancho del recorte (px) × 2,835. El ancho del
recorte incluye el `margen` (24 px por lado si no se cambia). Sin `ancho`, la figura sale a escala natural (0,2 mm por
px): ahí la letra de 12 px queda en 6,8 pt, pero la de 11 px en 6,2 y la de 10 px en 5,7, así que un recorte con
teclas (Ctrl+G, Enter: 11 px) pide `ancho` un 5 % mayor que el natural, y un documento impreso (10 px), un 15 %.
Ancho máximo del recorte, con su margen, según su letra más chica:

| Letra más chica | Al lado de los pasos (hasta 109,9 mm) | A todo el ancho (hasta 177,9 mm) |
|---|---|---|
| 10 px (documentos impresos) | 479 px | 776 px |
| 11 px (teclas) | 527 px | 853 px |
| 12 px (encabezados de tabla, notas) | 575 px | 931 px |
| 13 px | 623 px | 1009 px |
| 14 px | 671 px | 1086 px |

Zonas medidas el 7 de diciembre de 2026 con los datos de muestra (ancho en px de pantalla, sin margen, y su letra más
chica). Las marcadas «probada» salieron en un capítulo de prueba de 19 figuras, con la letra en regla:

| Pantalla | Recorte | Ancho | Letra | Cómo cabe |
|---|---|---|---|---|
| Caja del día | `form.registro` (el registro), probada | 748 | 12 | a todo el ancho |
| | `.caja-libro` (registro, lista y franja de abajo) o `div.desplaza.libro` (la lista) | 748 | 12 | a todo el ancho |
| | `.caja-margen` (gastos, entregas y cuadre), probada | 360 | 11 | al lado, `ancho = 86` |
| | `.margen-seccion.cuadre` (cuadre de efectivo) | 359 | 13 | al lado |
| | `.caja-pie` (la franja de abajo) | 748 | 12 | a todo el ancho |
| | `.encabezado-titulo` (el día, las flechas, el estado, Día · Mes) | 559 | 13 | al lado |
| | `.encabezado-acciones` (Comparar con el reporte, Más, Cerrar caja; medida el 9 de diciembre, R2-10: volver a probarla) | 421 | 11 en el recorte | al lado |
| | `.banda-interior` (franja de otro día) angostada a 760 px, probada | 760 | 13 | a todo el ancho |
| | `.dialogo-reporte` (comparar con el reporte), probada | 880 | 12 | a todo el ancho, `margen = 8` |
| | `.dialogo.soportes`, probada | 880 | 13 | a todo el ancho, `margen = 8` |
| Inicio | `#puesta-en-marcha` angostada a 820 px, probada | 820 | 13 | a todo el ancho, `margen = 10` |
| | las columnas, `.inicio-hojas .columnas > section` | 462 y 646 | 13 y 12 | al lado; a todo el ancho |
| Buscar guía | `.gu-caja`; `.gu-reporte` | 646; 462 | 13 | a todo el ancho; al lado |
| Cartera | `.ca-zona` (la lista); `.ca-d` (el cliente) | 692; 398 | 12 | a todo el ancho; al lado |
| Clientes | `.cl-zona`; `.cl-d` | 692; 398 | 12 | a todo el ancho; al lado |
| Movimientos | `.movimientos.hoja` angostada a 880 px, probada | 880 | 12 | a todo el ancho, `margen = 8` |
| Bancos y Nequi | `section.cu-lista` (las cuentas); `#cu-panel` (el extracto) | 300; 794 | 12 | al lado; a todo el ancho |
| | los cuadros de saldos iniciales y de verificar (`.dialogo`) | 640; 880 | 12 | a todo el ancho (el de 880, `margen = 8`) |
| Informes | las columnas del mes (`.columnas-7-5 > div`) | 646 y 462 | 12 | a todo el ancho; al lado |
| Importar Excel | `.imp-panel`, probada | 854 | 13 | a todo el ancho, `margen = 10` |
| Depurar la cartera | `.dep-paso-caja`, probada | 852 | 12 | a todo el ancho, `margen = 10` |
| Configuración | `nav.config-nav` (el índice); `.config-cuerpo` (la sección) | 216; 870 | 12 | al lado; a todo el ancho, `margen = 8` |
| | `section[aria-labelledby=t-pistola]`, probada | 427 | 13 | al lado |
| Documentos | comprobante y recibo (`.doc-hoja`, media carta), probados | 528 | 10 | `ancho = 134` |
| | caja, informe, estado de cuenta y entregas: `.doc-cabeza` (probada), tablas, `.doc-firmas`, `.doc-recibi` | 710 | 10 u 11 | `ancho = 160` a `175` |
| | **Imprimir** de la vista (`.doc-barra .fin`), probada | 165 | 12 | al lado |

No caben, ni con poco margen (piden más de 178 mm): la pantalla entera; el encabezado y la franja enteros (1110 y
1150 px); `.gu-busqueda` y `.gu-cabeza`; Movimientos, Clasificar y la vista Mes sin angostar; el panel de Informes
entero; la hoja carta entera de un documento (816 px con letra de 10). Se parten en dos figuras, se recorta lo que
nombra el paso (`recorte = "auto"` con `contexto`) o se angostan.

Angostar un bloque que ocupa todo el ancho (no cambia ningún texto: el programa lo acomoda como en una ventana más
angosta; diga en un comentario que la figura está angostada):

```toml
acciones = [
  { js = "document.querySelector('.movimientos.hoja').style.maxWidth = '880px'" },
  { pausa = 0.5 },
]
recorte = ".movimientos.hoja"
margen = 8
```

Con el recorte de una columna (`.caja-margen`, `.caja-libro`), el margen deja ver un filo de la columna vecina:
bájelo de ese lado (`margen = [arriba, derecha, abajo, izquierda]`). Un número de zona puesto dentro de un bloque
grande (`lado = "dentro"`) puede tapar un poco la pantalla: el motor lo avisa y no impide el PDF.

### 4.6 Los datos de muestra para cada figura

Los escenarios D0 a D13 de `PLAN.md` (4.3) los arma `motor\datos_demo.py` en cada corrida, por la API del programa,
con las fechas contadas desde el día de la corrida. Al terminar deja un resumen con los datos que una figura necesita;
cada uno se escribe entre llaves (4.4). Las fechas van como `AAAA-MM-DD`, listas para una ruta (`/caja/{ayer}`).

| Escenario | Sesión | Ruta o acción | Llaves |
|---|---|---|---|
| D0 Programa vacío (primer uso) | `ninguna`, `etapa = "primer-uso"` | `/primer-uso`, `/primer-uso/copia` | — (se capturan antes de cargar los datos) |
| D1 Hoy, abierto por el cajero: 36 registros (ventas en efectivo, Nequi 1 y 2, 3 a crédito, 2 ingresos sin guía, 1 pago de crédito con recibo), 4 gastos con comprobante (2 con soporte), 1 entrega, una guía anulada y vuelta a registrar, una venta con el valor cambiado | `cajero` (o `administradora`) | `/caja`, `/guias?g={guia_hoy}`, `/imprimir/comprobante/{comprobante}`, `/imprimir/recibo/{recibo_id}` | `{hoy}`, `{guia_hoy}`, `{guia_corta}`, `{valor_hoy}`, `{guia_anulada}`, `{movimiento_anulado}`, `{guia_cambiada}`, `{movimiento_cambiado}`, `{comprobante}` (su gasto «Almuerzo» dice «Pagado a» `{pagado_a}`, un nombre inventado), `{recibo_id}`, `{soporte}` (una foto para `subir`), `{traslado_hoy}` (el traslado de $ 150.000 «Paso de Nequi 1 al banco», 3.10); el día tiene además un soporte propio, «Planilla de despacho de las sacas» |
| D2 Días cerrados y sin cerrar | `administradora` | `/caja/{ayer}` (faltante de $ 2.000 con observación), `/caja/{anteayer}` (cuadrado), `/caja/{dia_sin_cerrar}`, `/caja/{dia_reabierto}` (reabierto y vuelto a cerrar), `/imprimir/caja/{ayer}` | `{ayer}`, `{anteayer}`, `{dia_sin_cerrar}`, `{dia_reabierto}`, `{guia_ayer}` y `{valor_ayer}` (una venta de contado de ayer: escrita otra vez en la caja de hoy sale «Esta guía ya se registró el … por …», 3.7) |
| D3 Cartera: un cliente con 12 créditos en los cuatro tramos, uno al día, créditos sin cliente | `administradora`; el cajero con `permisos_cajero` | `/cartera?cliente={cliente_credito_id}`, `/cartera?cliente={cliente_credito_id}&vencidos=1`, `/clientes?id={cliente_al_dia_id}`, `/imprimir/estado-cuenta/{cliente_credito_id}` | `{cliente_credito}`, `{cliente_credito_id}`, `{guia_credito}` (su crédito más reciente sin pagar), `{cliente_al_dia}`, `{cliente_al_dia_id}`, `{busqueda}` |
| D4 El reporte de Certipostal de hoy (en Descargas), ya comparado: 3 guías que faltan, 1 con un dígito cambiado, 1 con valor distinto | `administradora` | `/caja` y clic en `button[title^='Comparar la caja']`; para subirlo otra vez, `{ subir = "{reporte_certipostal}", en = "input[x-ref=archivo]" }` | `{reporte_certipostal}`, `{guia_reporte}`, `{guia_digitada}`, `{guia_valor_distinto}` |
| D5 Meses: el antepasado cerrado, el anterior sin cerrar, el actual abierto | `administradora` | `/caja/mes/{mes_cerrado}`, `/informes?anio={mes_sin_cerrar_anio}&mes={mes_sin_cerrar_numero}`, `/imprimir/informe/{mes_cerrado_ruta}` | `{mes_actual}`, `{mes_cerrado}`, `{mes_sin_cerrar}` (`AAAA-MM`), `{mes_cerrado_ruta}`, `{mes_sin_cerrar_ruta}` (`AAAA/M`), `{mes_cerrado_anio}`, `{mes_cerrado_numero}`, `{mes_sin_cerrar_anio}`, `{mes_sin_cerrar_numero}` |
| D6 Dos libros de Excel sin importar (caja diaria, con una hoja sin el año, y libro mensual), en Descargas | `administradora` | `/importar` con `{ subir = "{libro_caja}\|{libro_mensual}", en = ".imp input[x-ref=archivos]" }`, o «Buscar en» Descargas | `{libro_caja}`, `{libro_mensual}`, `{carpeta_descargas}` |
| D7 Historia importada sin depurar (34 días): pagos probables, créditos sin cliente, «Cooperativa Los Andes» escrita de tres formas | `administradora` | `/cartera/depurar?paso=1` a `?paso=4` (`?paso=5`: Lo hecho), `/importar?ver=hechas` | `{cliente_repetido}`, `{cliente_repetido_id}` |
| D8 Saldos iniciales en Efectivo, Nequi 1 y Banco Caja Social; Nequi 2 sin él; Nequi 1 verificado con $ 14.000 de diferencia | `administradora` | `/cuentas`, `/cuentas?cuenta={cuenta_nequi1}`, `/cuentas?saldos=partida`, `/cuentas?verificar={cuenta_nequi1}` | `{cuenta_efectivo}`, `{cuenta_nequi1}`, `{cuenta_nequi2}`, `{cuenta_banco}` |
| D9 Gastos fijos: arriendo pagado, energía atrasada, internet por vencer, agua cada dos meses, quincenas | `administradora` | `/configuracion/gastos-fijos`, `/informes` | — |
| D10 Lo que ve el cajero | `cajero` con `permisos_cajero = [...]` | cualquier ruta; sin «informes», al entrar va a `/caja` | — |
| D11 Copias: una por cada cierre y una a mano, y la segunda copia en una carpeta «Memoria USB» de la corrida | `administradora` | `/configuracion/copias` | `{carpeta_segunda_copia}` |
| D12 Historial con cambios de las dos personas | `administradora` | `/configuracion/historial` | — |
| D13 Abonos: «Julián Montenegro» (`{cliente_abonos}`) con cuatro créditos; hace 7 días, un pago de $ 20.000 que paga la más antigua y abona $ 6.200 a la siguiente; hace 4, un abono de $ 10.000 por Nequi 1; y uno de $ 5.000, anulado, en el día sin cerrar. La guía abonada queda debiendo $ 5.800 de $ 22.000 | `administradora`; el cajero con `permisos_cajero` | `/cartera?cliente={cliente_abonos_id}` (con **Pagos recibidos**), `/guias?g={guia_abonada}`, `/imprimir/recibo/{recibo_abono_id}`, `/imprimir/recibo/{recibo_abono_dos_id}` | `{cliente_abonos}`, `{cliente_abonos_id}`, `{guia_abonada}` (dos abonos y saldo), `{guia_pagada_con_abono}`, `{recibo_abono_id}` (abono a una guía), `{recibo_abono_dos_id}` (paga una y abona a otra), `{pago_anulado_id}` |
| Carpeta de escaneos (13.7, 15.2): dos escaneos en `Documentos\Documentos escaneados` del perfil de muestra, ya elegida en Configuración; la pistola, sin probar | `administradora` o `cajero` | `/configuracion/escaner`; cuadro **Soportes** › **Traer de la carpeta de escaneos** | `{carpeta_escaneos}` |

Otras llaves del resumen: `{movimientos}`, `{guias}`, `{cerrados}`, `{clientes}`, `{importaciones}` (cuántos hay),
`{nombre_negocio}`, `{inicio_uso}` (el primer día registrado en el programa; lo de antes es historia importada),
`{mes_actual}` y `{pagado_a}`. Las listas (`guias_faltan`, `clientes_credito`) no se pueden escribir entre llaves.

D7 (ronda 2): los pares «crédito y venta que lo paga» caen en meses abiertos: `12-depurar-1` muestra tres «Para
unir» y, en «Para revisar», una venta por un valor distinto y otra del mismo día. Desde el 9 de diciembre por la tarde
el programa ya no pone ahí los pagos de **Cartera** ni las guías con abonos (antes salía el abono de $ 10.000 de D13).

Documentos más altos que la ventana (el recibo, el estado de cuenta): con la ventana de 1366 × 697 salen cortados.
Use `ventana = [1366, 900]` y un `ancho` de unos 140 mm (el recibo, de letra de 10 px, pide al menos 138 mm para
6,5 pt), como `05-recibo-abono`.

Recetas de la ronda 2 (capítulo 3, probadas el 9 de diciembre):

| Figura | Cómo se hizo |
|---|---|
| `03-traslado` | Cuadro de la entrega abierto con `button[title^='Agregar una entrega']`; la cuenta de destino (`#t-a`) se elige con un `js` que pone el valor y lanza el evento `change` (así el cuadro pasa a **Traslado entre cuentas**); después `escribir` en `#t-valor` y `#t-nota`. No se registra. |
| `03-editar` | `js = "editarMovimiento({ id: {movimiento_cambiado} });"` y `contexto` con la cabeza de la historia y `.editor-movimiento .dialogo-pie`: solo la parte de abajo del editor. |
| `03-anular` | Clic por `js` en el primer `button[aria-label=Anular]` de la lista y el motivo en `#dlg-confirmacion-motivo`; recorte `.dialogo.confirmacion`. No se anula. |
| `03-reabrir-motivo` | `/caja/{ayer}`: **Más** (`#caja-acciones-boton`), **Reabrir la caja** y el motivo; recorte `.dialogo.confirmacion`. No se reabre. |
| `03-caja-cerrada-cajero`, `03-otro-dia` | `sesion = "cajero"` en `/caja/{ayer}` o `/caja/{dia_sin_cerrar}`; la franja `.banda-interior` angostada a 760 px. |

La prueba de la pistola (15.1), probada el 7 de diciembre: sale «La pistola funciona». Como guarda «pistola
probada», deja hecho ese paso de la puesta en marcha; las figuras se capturan en el orden del manual y la del 11.3
va antes, así que muestra el paso sin hacer, como se quiere.

```toml
pantalla = "/configuracion/escaner"
acciones = [
  { js = """const e = document.getElementById('cfg-pistola'); e.focus(); e.value = ''; const g = '{guia_hoy}'; \
let i = 0; const paso = () => { if (i < g.length) { const c = g[i++]; e.value += c; \
e.dispatchEvent(new KeyboardEvent('keydown', {key: c, bubbles: true})); setTimeout(paso, 18); } \
else { e.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true})); } }; paso();""" },
  { esperar = "#cfg-pistola-resultado .aviso", segundos = 5 },
  { pausa = 0.5 },
]
recorte = "section[aria-labelledby=t-pistola]"
```

Lo que conviene saber al mirar las capturas:
- La columna HORA de la caja muestra la hora de la corrida en todos los registros, los de hoy y los de días
  anteriores (todos casi a la misma hora); las copias de seguridad también. Para el manual final conviene generar en
  horario de oficina (por ejemplo, 10 de la mañana), así la hora se ve natural.
- Las figuras se capturan en el orden del manual sobre los mismos datos: lo que una figura deja guardado (un soporte
  subido, la pistola probada) se ve en las que siguen. Una figura que solo muestra un cuadro no debe hacer clic en
  el botón que guarda.
- El historial empieza con varios «Entró al programa» de la preparación: filtre o recorte.
- La puesta en marcha queda sin hacer en cuatro pasos (11.3); el NIT del negocio está vacío a propósito.
- La segunda copia está en el mismo disco que los datos: **Copias de seguridad** lo advierte.
- Las rutas de los archivos (Descargas, la carpeta de escaneos, la segunda copia) son las de la carpeta de la corrida:
  si una figura las muestra, recórtelas u ocúltelas.
- Edge corre sin barras de desplazamiento (`--hide-scrollbars`, `motor\cdp.py`). En el Edge de la oficina ocupan
  10 px: una figura puede mostrar un poco más de lugar del que hay de verdad. En la caja no cambia nada (la lista
  reserva el lugar de la barra); en otra pantalla, no diga en el texto que algo «cabe justo» sin probarlo con una
  ventana 10 px más angosta (`ventana = [1356, 697]`).

### 4.7 Las figuras del instalador

Las figuras de la ventana **Instalar Contabilidad** (capítulo 11) llevan `programa = "instalador"`. Para cada una, el
motor abre el instalador de verdad (`instalador\instalar.py`, por `motor\_correr_instalador.py`) con las variables de
prueba de `docs\INSTALADOR.md`, sin ventana, y lo captura por DevTools como una pantalla más:
- Todo lo que instala (la copia del programa, los accesos directos, su registro) queda en la carpeta de la corrida y
  se borra al terminar la figura, con la entrada de prueba que deja en `HKCU\Software\ContabilidadEU-pruebas`. No
  toca el Escritorio, el menú Inicio ni el Firewall de este computador, ni el programa instalado de la oficina.
- El computador de muestra (`equipo`) es CONTABILIDAD-1 (192.168.1.20, el principal) o CONTABILIDAD-2 (192.168.1.21,
  una caja), en la red «Prontoenvios». Con `red = "con-principal"` el principal de muestra responde en
  192.168.1.20:8765 (es el programa de la corrida); con `sin-principal`, nadie. Nada sale a la red de verdad.
- El permiso de Windows para las cajas se simula (`permiso`): el cuadro de Windows no se captura (es del sistema, como
  el Escritorio). Las carpetas se ven como en el computador de Marta Ruiz (`C:\Users\marta\…`).
- La ventana mide 760 × 560 (lo de adentro de la ventana de 760 × 600). Con `marco = true` sale con su barra de
  título dibujada, con el título de la ventana («Instalar Contabilidad»); a ese tamaño la letra cumple la regla de
  4.5 (probado el 9 de diciembre).
- `pausar = "copia"` o `"permiso"` detiene el instalador en esa pantalla hasta capturarla (si no, pasa de largo).
- Usa el puerto del programa más 100 (`MANUAL_PUERTO_INSTALADOR`). Cada figura abre y cierra su propio instalador:
  unos 15 segundos (la de «Listo» espera a que termine de copiar: déle `segundos = 180` en su `esperar`).
- Su huella es la de `instalador\interfaz` e `instalar.py`: si cambian sus textos, `--sin-capturas` avisa que esas
  capturas son de otra versión.

Selectores (probados el 9 de diciembre; las pantallas son `section[data-pantalla=…]`):

| Pantalla | Selectores |
|---|---|
| Para qué es este computador (`uso`) | `section[data-pantalla=uso] label.opcion:has(input[value=principal])` (o `value=caja`), `section[data-pantalla=uso] .btn-primario` (**Siguiente**) |
| El principal (`principal`) | `section[data-pantalla=principal] label.opcion`, `section[data-pantalla=principal] input[type=checkbox]` (las cajas de la oficina), `section[data-pantalla=principal] .aviso-info`, `section[data-pantalla=principal] .btn-primario` |
| Confirmar (`confirmar`) | `section[data-pantalla=confirmar] .btn-primario` (**Instalar**; al actualizar, **Actualizar** o **Reparar**; al cambiar opciones, **Guardar los cambios**) |
| Listo (`final`) | `section[data-pantalla=final] .btn-primario` (**Abrir Contabilidad**: espérelo, no haga clic) |
| Caja (`caja`) | `section[data-pantalla=caja] fieldset.opciones label.opcion` (el principal encontrado), `section[data-pantalla=caja] .aviso-alerta` (no se encontró), `#texto-principal` (escribir el nombre o la dirección) |

Ejemplo (la pantalla del permiso, con las cajas marcadas):

```toml
[[tema.figura]]
id = "11-instalar-permiso"
programa = "instalador"
pantalla = "/"
pausar = "permiso"
acciones = [
  { clic = "section[data-pantalla=uso] label.opcion:has(input[value=principal])" },
  { clic = "section[data-pantalla=uso] .btn-primario" },
  { esperar = "section[data-pantalla=principal] label.opcion" },
  # la casilla de las cajas, marcada (con un clic: no se cambian datos)
  { js = "const c = document.querySelector('section[data-pantalla=principal] input[type=checkbox]'); if (!c.checked) c.click();" },
  { clic = "section[data-pantalla=principal] .btn-primario" },
  { esperar = "section[data-pantalla=confirmar] .btn-primario" },
  { clic = "section[data-pantalla=confirmar] .btn-primario" },
]
recorte = "pantalla"
leyenda = "Contabilidad espera el permiso de Windows para las cajas."
```

`permiso = "no"` se probó el 9 de diciembre (`11-instalar-sin-permiso`). La pantalla de un computador que ya tiene
Contabilidad (**Actualizar**, **Cambiar opciones**, **Desinstalar**) no tiene todavía una clave propia, porque cada
figura empieza sin nada instalado: `11-ya-instalada` instala el principal de muestra y, con un `js` comentado en el
archivo, hace lo mismo que la ventana al abrirse (lee el estado y va a «inicio»). Una clave `instalado = true` lo
reemplazaría (pedido pendiente). Los textos del instalador de su última ronda (`trabajo\instalador\corregir-2\
textos-cambiados.md`, 16:10) se compararon con el capítulo 11 y el 17 al armar la ronda 2.

---

## 5. Cómo agregar un capítulo

1. Busque el capítulo en `PLAN.md`: su número (`NN` y `orden`), su parte (`dia-a-dia` para los capítulos 1 a 6,
   `administracion` para 7 a 14, `consulta` para 15 a 18) y sus secciones, con sus títulos y figuras.
2. Cree `contenido\NN-nombre.toml` con `clave`, `parte`, `titulo`, `orden`, `quien` y `resumen` (sección 3.2).
3. Escriba sus temas, uno por tarea, con `para_que`, `donde` y los bloques (secciones 3.3 a 3.5). Escriba los pasos
   mirando el programa: no invente comportamientos.
4. Declare las figuras (sección 4) junto a los pasos que las usan.
5. Genere solo ese capítulo y mire cada página:
   `runtime\python\python.exe docs\manual\generar.py --capitulo LA-CLAVE --png`.
6. Cuando esté bien, genere el manual completo.

Un capítulo nuevo, completo y mínimo (el 16 de la muestra, `16-teclas.toml`, es así):

```toml
clave = "pistola-y-escaner"
parte = "consulta"
titulo = "Pistola y escáner"
orden = 15
quien = "El cajero y la administradora"
resumen = "Leer las guías con la pistola y escanear los soportes."

[[tema]]
id = "usar-la-pistola"
titulo = "Usar la pistola"
para_que = "La pistola lee el número de la guía y lo escribe por usted."
donde = "Cualquier pantalla"

[[tema.bloque]]
texto = """…"""
```

Para lo demás, los archivos de la muestra sirven de ejemplo: `01-abrir-y-entrar.toml` (pasos con figuras recortadas,
un dibujo, el código de 6 cifras), `02-conocer-la-pantalla.toml` (zonas, arreglos de una captura, una pregunta),
`04-buscar-guia.toml` (una figura con teclas) y `17-problemas.toml` (filas «Qué pasa / Qué hacer»).

## 6. Cómo agregar una figura

1. Abra la pantalla en el programa y decida qué pasos va a mostrar (como mucho cinco números).
2. Busque los selectores en la plantilla de la pantalla (`app\templates\…`): ids, clases propias o `selector >> texto`.
3. Declare la figura en su tema: `id`, `pantalla`, `sesion` y las `acciones` que dejan la pantalla como en el paso
   (abrir un cuadro, escribir, elegir).
4. Agregue una marca por cosa que el texto nombre: `clic` donde se hace clic, `escribir` donde se escribe, `tecla` si
   el paso tiene atajo, `zona` para señalar una parte sin hacer clic.
5. Muéstrela desde el bloque de sus pasos (`figura = "id"`).
6. Genere el capítulo con `--png` y revise: que el puntero caiga sobre el control y se vea entero, que los números no
   tapen texto, que el recorte no corte renglones a la mitad. Si hace falta: `contexto` para incluir un título, `margen` para dar lugar
   a un número, `ocultar` para lo que estorba, `punta` o `lado` para mover el puntero o un número, `recorte` para
   encuadrar un solo elemento.
7. Si la pantalla necesita datos que la muestra no tiene (un día cerrado, un reporte de Certipostal…), agréguelos en
   `motor\datos_demo.py` por la API del programa, con nombres y números inventados.

Un dibujo nuevo (algo que no se puede capturar, como el Escritorio) es una función en `motor\figuras.py` que devuelve
el SVG y sus marcas, y su nombre en `DIBUJOS` (`motor\contenido.py`); vea `_acceso_directo()` como ejemplo. Lo que
el programa muestra se captura siempre, aunque sea un ejemplo: el de «Cómo usar este manual» es el cuadro **Cambiar de
persona** real (figura `ejemplo-marcas` de `00-preliminares.toml`).

---

## 7. Reglas

**Diseño** (lo cumplen el CSS y el compositor; no lo cambie sin razón):

- Carta vertical (215,9 × 279,4 mm), páginas fijas: el índice da páginas exactas y el compositor mide cada página.
- Solo Instrument Sans, 400 y 700. Texto de 10 a 11 pt; nada por debajo de 8 pt (el compositor lo revisa).
- Colores de la marca: azul noche, turquesa, papel (variables de `manual.css`). Sin degradados, sombras decorativas,
  tarjetas de colores, emojis ni ilustraciones genéricas.
- Logo de EU Logística del Sur: a color sobre blanco o papel, negativo sobre azul noche, blanco sobre turquesa; sin
  deformarlo, recolorearlo, girarlo ni ponerle sombra; con su área de respeto; impreso, el horizontal de al menos
  30 mm, el vertical de 22 mm y el monograma de 12 mm. Prontoenvíos y Certipostal no son parte de la marca: van como
  texto aparte, nunca junto al logo.

**Figuras:**

- Capturas reales del programa con los datos de muestra. Nunca datos reales ni la base de prueba. El Escritorio de
  Windows y otros programas no se capturan: se dibujan.
- El número de la marca es el número del paso. Nada marcado que el texto no nombre.
- Puntero solo donde hay que hacer clic; cursor de texto donde se escribe; tecla junto al control cuando el paso tiene
  atajo.
- La pantalla entera solo para mostrar cómo es una pantalla (zonas). Para los pasos, recortes que se lean.
- El texto nunca nombra la fecha que se ve en una figura (cambia con el día de la corrida).

**Texto** (detalle en `GUIA-DE-REDACCION.md`):

- Español de Colombia, de usted, frases cortas, sin signos de exclamación ni emojis.
- Nombres de botones, campos, menús y pantallas en negrita y tal como se ven. Mensajes del programa entre comillas
  latinas, sin negrita. Teclas con `[[…]]`. Camino por el menú con «›» solo en «Dónde» y en referencias cortas; en
  los pasos, con palabras.
- Lo que el texto dice del programa se comprueba en el programa o en sus plantillas: no se inventa.
- Referencias con `sección @[id]` o `capítulo @[clave]`, nunca con el número escrito a mano.

---

## 8. Si algo sale mal

| El mensaje dice | Qué hacer |
|---|---|
| `… no se conoce «X». Se puede usar: …` | Una clave mal escrita en el TOML. |
| `… está mal escrito: …` | Error de sintaxis del TOML (comillas, corchetes, `=`, una barra `\` sola entre comillas dobles). |
| `Marcado sin cerrar cerca de: …` / `Referencia mal escrita cerca de: …` | Falta cerrar `**`, `[[`, `((`, o el id de `@[…]` no va en minúsculas con guiones. |
| `la figura «X» no está declarada` / `Figuras declaradas que ningún bloque muestra` | Declare la figura o úsela en un bloque. |
| `la referencia @[X] no es el id de ningún tema…` / `escriba «sección @[X]»` | Corrija el id o la palabra antes de la referencia. |
| `@[X] está en los preliminares, que no llevan número` | Nombre esa parte por su título, sin referencia. |
| `No existe el capítulo o tema «X»` | La clave de `--capitulo` (o de `[muestra]`) está mal escrita; el mensaje dice cuáles hay. |
| `marca N («…») no está en la página` / `… está en la página pero no se ve` | Revise el selector y las acciones (¿se abrió el cuadro?, ¿hace falta `esperar`?). |
| `la punta del puntero no cae sobre «X» sino sobre …` | Marque el control que recibe el clic (el botón, no su ícono) o mueva la punta con `punta = [x, y]`. |
| `la pantalla no llegó a «/ruta»` / `no se pudo escribir en «…»` | Una acción no hizo lo que se esperaba: revise el orden de las acciones y los selectores. |
| `el texto de la pantalla saldría a X pt` | Recorte menos pantalla, menos `contexto`, o la figura debajo de los pasos (`disposicion = "debajo"`). |
| `lleva el número N, pero los pasos de su bloque van del A al B` | Ponga `numero` en la marca o muestre la figura con los pasos que le tocan. |
| `lleva N números y como mucho van cinco` | Parta la figura en dos o recorte una parte de la pantalla. |
| `la pieza «…» mide X mm de alto y en una página caben Y mm` | Achique la figura (`ancho`, recorte) o parta el bloque en dos. |
| `la pieza «…» se pasa X mm del borde de abajo` / `… se sale X mm por el lado` | Lo mismo: achique la figura o parta el bloque. |
| `la página queda solo con «…»; lo que sigue no cabe debajo` | Lo que sigue al título no cabe en esa página: el mensaje dice qué achicar o partir. Si es una pieza del Taller (índice, portadilla), avise a quien lo mantiene. |
| `hay texto a X pt (mínimo 8 pt)` / `hay texto que no está en Instrument Sans` | Algo del CSS quedó chico o con otra letra. |
| `Falta la captura de la figura «X»` / `Faltan capturas de: …` | Genere sin `--sin-capturas`. |
| `El puerto N ya está en uso` / `El puerto N de DevTools ya está en uso` | Cierre lo que lo use o cambie el puerto (sección 1). Si lo dejó abierto una corrida interrumpida de esta carpeta, la corrida siguiente lo cierra sola. |
| `Ya hay una corrida del manual en marcha (PID N) en esta carpeta` | Espere a que termine, o trabaje en una copia (sección 1, «Trabajar en paralelo»). |
| `la pantalla «/ruta» respondió 404` (o 500) / `la pantalla tiene archivos o pedidos con error` | La ruta de `pantalla` está mal escrita, o el programa tiene un error en esa pantalla en este momento. |
| `Los capítulos no quedan en orden de número` | Revise `orden` y `parte` de cada capítulo (sección 3.2). |
| `No se encontró Microsoft Edge` | Edge hace falta para las capturas y el PDF. |
| `El programa no arrancó para las capturas` | El programa tiene un error en ese momento; el registro sale debajo. Intente de nuevo cuando el programa arranque bien. |
| `El PDF no quedó bien: …` | La revisión final del PDF (páginas, letra incrustada, enlaces, marcadores, título) encontró algo: el mensaje dice qué. |
| `Aviso: Figura «X»: el número N tapa un poco…` / `la tecla … tapa un poco…` | No impide el PDF. Dé más `margen` de ese lado o elija `lado`. |
| `Aviso: Figura «X»: el borde de la figura corta el puntero…` | Dé más `margen` abajo o a la derecha, o mueva la punta (`punta`). Si el control está al pie de la ventana, desplace la pantalla (4.4). |
| `Aviso: Figura «X»: dos recuadros quedan a N mm` | Marque uno solo, use una zona que abarque los dos o ponga `recuadro = false` en una marca. |
| `Aviso: Estas capturas son de otra versión de las pantallas del programa…` | Las pantallas cambiaron desde la última captura: genere sin `--sin-capturas`. |
| `Aviso: Los marcadores del PDF no siguen los títulos…` / `Al PDF le faltan marcadores…` | El panel de marcadores del PDF sale del texto que se pinta en cada título (`h1` parte, `h2` capítulo, `h3` tema). Un título escondido con `display: none` o recortado no da marcador: los que no se ven usan las clases `oculto` y `oculto-en-linea` de `estilo\manual.css`. Avise a quien mantiene el Taller si el mensaje nombra un título del contenido. |
| `error interno del Taller (no es un error del contenido)` | El detalle queda en `salida\error.txt`: avise a quien mantiene el Taller. |
| `Aviso: Consola del programa durante las capturas: …` | El programa escribió un error mientras se capturaba: mire si la figura salió bien. |
| `Aviso: Base de la caja…`, `Cierre de la caja…`, `Copia de seguridad: …` | Una parte de los datos de muestra no se pudo crear (la API del programa cambió): ajuste `motor\datos_demo.py`. |

---

## 9. Al final del proyecto

1. Con las pantallas definitivas, escriba los capítulos que faltan según `PLAN.md` y genere el manual completo:
   `runtime\python\python.exe docs\manual\generar.py --png`.
2. Revise todas las páginas en `salida\paginas-manual-de-uso\`.
3. En la entrega, esta carpeta pasa a `<raíz>\programa\docs\manual`; no depende de dónde esté (busca el programa dos
   carpetas arriba, o donde diga `MANUAL_PROGRAMA`). El PDF queda en `<raíz>\programa\docs\Manual de uso.pdf`;
   cópielo además a la raíz.
4. La versión de la portada sale sola del programa; la fecha es el mes en que se genera.

La muestra de hoy (`--muestra`) tiene los capítulos de `[muestra]` en `manual.toml`, hechos con las pantallas que ya
estaban estables (Entrar, primer uso, el marco de las pantallas, Ayuda y los cuadros comunes).
