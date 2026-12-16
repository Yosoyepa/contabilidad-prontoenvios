# Manual de uso · Plan del contenido

Documento de trabajo para quienes escriben el manual, para el Taller del manual (motor, estilo y capturas) y para la
revisión de cada capítulo. No va dentro del PDF. Se lee junto con `GUIA-DE-REDACCION.md`, que dice cómo se escribe.

Borrador del 6 de diciembre de 2026. Puesto al día el 7 de diciembre con el programa integrado: cada capítulo se
recorrió pantalla por pantalla con los datos de muestra del motor y los rótulos, botones, pestañas, teclas y mensajes
de este plan son los de la pantalla final. Las secciones que ya están escritas en `contenido\` tienen aquí el mismo
número, el mismo título y las mismas figuras. Si un capítulo cambia de número, de título o de parte, se cambia primero
aquí.

Puesto al día el 9 de diciembre de 2026, al juntar los capítulos de los redactores: la tabla de 3.2 tiene las páginas
medidas en el manual completo y el apartado 11, lo que queda por hacer. Donde un capítulo escrito tiene otras secciones
que el apartado 5 (otro orden, secciones juntas o partidas), manda el capítulo escrito; el apartado 5 queda como guía
para las secciones que faltan.

Puesto al día otra vez el 9 de diciembre por la tarde, para la ronda 2 del manual, con el programa de ese día: la
ronda 2 de correcciones (`qa\ronda-2\pedidos.md`, los 11 pedidos «para el Manual»), los abonos en **Cartera**
(`trabajo\abonos\final.md`: manda sobre `diseno.md`), el instalador y las cajas conectadas (`docs\INSTALADOR.md`) y lo
de la ronda 1 que faltaba en el manual. Lo que cambia en cada capítulo está en su parte del apartado 5 con la marca
**(ronda 2)**; quién escribe qué, en el apartado 6.1; el id de cada sección para las referencias cruzadas, en el
apartado 6.3.

Puesto al día al armar la ronda 2 (9 de diciembre, de las 17:00 a las 18:15): los capítulos de los redactores A, B y C
juntos en `contenido\`, el capítulo 17 con las filas de los tres, las citas `# ref` cambiadas por `@[id]` y los textos
que el programa cambió a las 16:30 y a las 17:00 (`trabajo\defectos-1630` y `defectos-1700`). El manual completo, con
capturas nuevas de las 109 figuras, salió con 152 páginas y sin avisos (3.2). Lo que falta está en el apartado 11.

---

## 1. Lo esencial

- Un solo PDF, «Manual de uso», con la identidad de EU Logística del Sur, capturas reales del programa con datos de
  muestra y, sobre cada captura, recuadros, puntero del mouse y números que dicen dónde hacer clic.
- Dos lectores: el **cajero**, que trabaja en la caja todo el día, y la **administradora**, que hace todo lo demás.
  Cada capítulo dice arriba para quién es.
- Tres partes, de lo más usado a lo menos usado: **El día a día** (capítulos 1 a 6), **Administración** (7 a 14) y
  **Consulta** (15 a 18). 152 páginas con portada, contenido, portadillas y contraportada, medidas el 9 de diciembre
  al armar la ronda 2 (3.2); 3.3 dice qué recortar si se quiere más corto.
- La oficina trabaja con un **computador principal** (guarda la contabilidad y debe estar encendido con el programa
  abierto) y, si hay cajas, el **computador de una caja**, que se conecta a él por la red. Las dos cosas se instalan
  con **Instalar Contabilidad** (capítulo 11); el programa ya no se abre desde una carpeta de Descargas.
- Cada sección es una tarea («Cobrar un crédito»), no una pantalla («Módulo de cartera»).
- Todas las pantallas son las finales (2.2). Los rótulos de este plan se copiaron de ellas el 7 de diciembre de 2026;
  donde la pantalla todavía no dice lo que decide el glosario, el manual la describe como está y la diferencia va en
  el apartado 9.

## 2. Cómo leer este plan

### 2.1 Marcas

| Marca | Qué quiere decir |
|---|---|
| [confirmar en la pantalla final] | Lo que el recorrido del 7 de diciembre no pudo ver en la pantalla (un cuadro de Windows, un caso que los datos de muestra no tienen). Quien redacta lo comprueba en el programa antes de escribirlo. |
| [preguntar a la dueña] | Depende de una decisión de la propietaria (lista en el apartado 10). |
| [Taller] | Lo resuelve el Taller del manual: motor, estilo, datos de muestra o capturas. |

Los rótulos van en **negrita** y los mensajes del programa entre «comillas», copiados de la pantalla final. Al redactar
se vuelven a mirar en el programa, letra por letra: si algo cambió, manda la pantalla (guía de redacción, apartado 15).

### 2.2 Estado de las pantallas el 7 de diciembre de 2026

El programa está integrado: todas las pantallas, cuadros y documentos son los finales y se pueden capturar con los
datos de muestra (4.3). Lo que no se captura:

| Qué | Por qué | Qué se hace |
|---|---|---|
| El Escritorio de Windows y el ícono **Contabilidad** (1.1, 2.4) | No es el programa. | Dibujo del motor (`dibujo = "acceso-directo"`). |
| Las ventanas de Windows para elegir una carpeta (**Elegir carpeta…** en Importar Excel, **Elegir dónde guardarla…** y **Cambiar…** de la segunda copia, **Elegir carpeta…** del escáner) o un archivo (**Elegir archivos…** en Importar Excel, **Elegir el archivo…** de Recuperar, **Buscar la copia…** del primer uso) | Son de Windows, no del programa. | Sin figura: el paso lo dice en texto. La figura muestra el botón y, en otra, el resultado (el motor deja elegidos la carpeta de la segunda copia y la de escaneos, y sube los archivos con la acción `subir`). |
| El cuadro de imprimir de Edge (Ctrl+P en un documento) | Es del navegador. | Sin figura: se captura la vista del documento (`/imprimir/…`) con su botón **Imprimir**. |
| El escáner (**Escanear**, cuadro de Windows WIA) | Necesita el aparato. | Sin figura del cuadro; sí la lista **Archivos recientes de la carpeta de escaneos** del cuadro **Soportes**. |
| La pistola leyendo | Es un aparato. | La figura muestra el campo con la guía ya escrita, como la deja la pistola. |

Las rutas que muestra el programa (segunda copia, carpeta de escaneos, **Acerca del programa**) son las de la carpeta
de la corrida del Taller: el texto no las nombra y la figura las recorta o las deja como dato de ejemplo.

### 2.3 Fuentes

- Lo primero, el programa mismo: la pantalla con los datos de muestra (`generar.py --capitulo … --png`) y sus
  plantillas (`app\templates\`, `app\static\js\`). Si una fuente de esta lista dice otra cosa, manda la pantalla.
- `analisis\CONTEXTO.md` y `analisis\PRINCIPIOS-DISENO.md`: qué es el programa, quién lo usa, reglas del negocio.
- `analisis\funciones.md`: funciones nuevas F01 a F19.
- `analisis\ui.md`: inventario de lo que hace hoy cada pantalla (nada de eso se pierde en la fase B).
- `planes\fase-b.js`: encargo de cada pantalla final. `planes\fase-d.md`: entrega.
- `docs\ESTRUCTURA.md` y `docs\INTERFAZ.md` (glosario G18, formatos, textos; y en su parte «JavaScript común»:
  teclas, cuadros, avisos, pistola).
- `app\web\comun.py` (menú), plantillas actuales, `app\claves_config.py` (rótulos de configuración), `app\ventana.py`
  (mensajes al abrir).
- Diseño «Libro mayor»: `diseno\libro\caja.html`, `inicio.html` y `NOTAS.md`.
- `docs\MANUAL.md`: el manual viejo (revisión en el apartado 8).

(Las carpetas `analisis`, `planes`, `trabajo` y `diseno` están en el espacio de trabajo de esta sesión, no en el
programa.)

---

## 3. Lectores, partes y páginas

### 3.1 Los dos lectores

- **El cajero.** Conoce las guías, la pistola y el efectivo. No conoce términos contables ni de computadores. Lee los
  capítulos 1 a 6 al empezar y vuelve cuando algo sale distinto. Necesita: abrir, entrar, la caja completa, buscar
  una guía, cobrar un crédito, clientes, pistola, teclas y problemas frecuentes.
- **La administradora.** Maneja todo el programa: revisa el día y el mes, cobra la cartera, cuadra Nequi y el banco,
  cierra el mes, configura, guarda copias. Lee todo el manual; lo que más usa está en la parte 2.
- Lo que ve el cajero depende de cuatro casillas (sección 13.5). El programa viene con las cuatro encendidas; el manual
  se escribe así y en cada capítulo de la parte 2 dice qué casilla lo muestra.
- En el texto: «la administradora» es quien maneja el programa con la cuenta de administrador; «la propietaria» es
  quien recibe las entregas de dinero. Pueden ser la misma persona [preguntar a la dueña].

### 3.2 Partes y capítulos

| N.º | Capítulo | Para | Páginas | Cómo se sabe |
|---|---|---|---|---|
| — | Portada, «Cómo usar este manual» y contenido | todos | 7 | Medido: portada, 1; «Cómo usar», 2; el contenido de 18 capítulos y 90 secciones, 4 (`probar_taller.py` prueba que quepa). |
| | **Parte 1. El día a día** | | | |
| 1 | Abrir el programa y entrar | todos | 6 | Medido: 6 secciones (1.1 con el acceso directo instalado y la caja). |
| 2 | Conocer la pantalla | todos | 5 | Medido: 4 secciones. |
| 3 | La caja del día | cajero (la administradora: reabrir y corregir días cerrados) | 22 | Medido: 17 secciones. |
| 4 | Buscar una guía y comparar con el reporte de Certipostal | cajero y administradora | 7 | Medido: 4 secciones. |
| 5 | Cartera: cobrar los créditos | cajero cobra; la administradora, todo | 11 | Medido: 8 secciones (con recibir un abono, anular un pago y el recibo del abono). |
| 6 | Clientes | cajero y administradora | 6 | Medido: 6 secciones. |
| | **Parte 2. Administración** | | | |
| 7 | Inicio y pendientes | administradora (el cajero ve una versión corta) | 5 | Medido: 3 secciones. |
| 8 | Movimientos y clasificar gastos | administradora (cajero con permiso) | 7 | Medido: 5 secciones. |
| 9 | Bancos y Nequi | administradora (cajero con permiso) | 7 | Medido: 5 secciones. |
| 10 | Informes, calendario y cierre del mes | administradora (cajero con permiso, sin cierre de mes) | 7 | Medido: 4 secciones (el año, comparar, pagos por persona y la carpeta del mes van dentro de ellas). |
| 11 | Instalar, la primera vez y la puesta en marcha | administradora | 13 | Medido: 6 secciones (con instalar el principal, una caja y cambiar la instalación, y sus figuras de la ventana del instalador). |
| 12 | Importar los libros de Excel y depurar la cartera | administradora | 9 | Medido: 5 secciones. |
| 13 | Configuración | administradora | 12 | Medido: 8 secciones (la primera, el índice de Configuración). |
| 14 | Copias de seguridad e historial de cambios | administradora | 7 | Medido: 4 secciones. |
| | **Parte 3. Consulta** | | | |
| 15 | Pistola y escáner | todos | 4 | Medido: 2 secciones. |
| 16 | Teclas rápidas | todos | 2 | Medido: las de todo el programa, la caja, cada pantalla, el buscador y los cuadros. |
| 17 | Problemas frecuentes | todos | 7 | Medido, con las filas de los tres redactores (en una caja, al instalar, abonos). |
| 18 | Glosario | todos | 4 | Medido. |
| — | Portadillas de las tres partes y contraportada | todos | 4 | Las pone el motor. |
| | **Total** | | **152** | |

Cómo se midió (9 de diciembre de 2026, al armar la ronda 2): el manual completo, `generar.py --png`, con los 19
archivos de `contenido\` y capturas nuevas de las 109 figuras, sin avisos del motor: 152 páginas, 555 enlaces internos
y 110 marcadores. Frente al cálculo de la preparación (unas 142), el 11 pasó de 10 a 13 páginas y el 17 de 4 a 7; el 3,
el 8, el 10, el 16 y el 18 tienen una más, y el 5, una menos. El cálculo del 7 de diciembre daba 97: el manual creció
por las figuras (salen a escala natural, 0,2 mm por píxel de la captura, o más grandes cuando la letra lo pide, 4.2),
por las páginas que siguen un tema con poco texto y por lo nuevo de la ronda 2 (abonos, instalador y cajas). Para un
manual más corto, ver 3.3 (sus cuentas son del cálculo de 97 páginas y se rehacen con esta tabla).

### 3.3 Si hay que recortar

Si la dueña prefiere un manual más corto (preguntas 1 y 17 del apartado 10), recortar en este orden. Cada paso dice
cuánto ahorra, contado sobre la tabla de 3.2; todos juntos llevan el manual de unas 97 a unas 86 páginas:

1. Capítulo 12 a 2 páginas si la puesta en marcha la hace quien instala (las reglas de lectura de los libros pasan a
   un recuadro): ahorra 3.
2. Capítulo 11 a 2 páginas por la misma razón: ahorra 2.
3. Capítulo 2 dentro del capítulo 1 (una sola figura de las partes de la pantalla; 2.4, imprimir, dentro de 3.13, cerrar
   la caja): ahorra 2.
4. Capítulo 10: «Comparar» y «Pagos por persona» en una sola sección corta, sin figura: ahorra 1.
5. Capítulo 6 dentro del capítulo 5: ahorra 1.
6. Una sola figura por sección en los capítulos 8, 9 y 13: ahorra 2.

Nunca se recorta el capítulo 3 ni el 17. Menos de unas 85 páginas no se logra sin quitar tareas: con letra legible
(4.2), una figura con sus pasos ocupa entre media página y una página entera.

---

## 4. Figuras

### 4.1 Qué se marca en una captura

| Marca | Qué le dice al lector | Cuándo |
|---|---|---|
| Número (1, 2, 3…) | «Este es el paso N.» | Siempre que haya pasos: el número de la marca es el número del paso. Si un paso nombra dos cosas, las dos llevan el mismo número. Los pasos sin nada que señalar no llevan marca. |
| Recuadro | «Aquí está lo que nombra el paso.» | Campo, botón, casilla o fila. |
| Puntero del mouse | «Haga clic aquí.» | Solo donde hay que hacer clic; uno por paso. |
| Tecla | «O presione esta tecla.» | Junto al recuadro cuando el paso tiene atajo (F1, Enter, Ctrl+G). |
| Cursor de texto | «Escriba aquí.» | En el campo donde el paso pide escribir. |
| Zona | «Mire esta parte.» | Para explicar una parte de la pantalla sin hacer clic (franja de totales, un aviso). Sin puntero. |

Reglas: como mucho cinco números por figura (si hay más, dos figuras o un recorte); la marca nunca tapa el texto del
botón; nada marcado que el texto no nombre. Cómo se escribe cada marca en el archivo de contenido (`clic`,
`doble-clic`, `escribir`, `tecla` y `zona`, con las opciones `recuadro` y `todos`): `LEEME.md`. El motor avisa si un
número tapa la pantalla, si dos recuadros quedan muy juntos o si el borde de la figura corta el puntero.

En este plan cada figura va en una línea con: identificador, recorte (qué zona y su selector: 4.2 y LEEME 4.5),
datos y estado que necesita, y marcas. Ejemplo:

`03-venta-pistola` · recorte del registro (`form.registro`) · D1, una guía recién leída con su valor · (1) **Guía**:
recuadro · (3) **Efectivo**: recuadro + tecla F1 · (4) **Registrar**: recuadro + puntero + tecla Enter.

### 4.2 Reglas de las capturas

- Ventana de 1366 × 697, el área de página del portátil de la oficina. Un solo tamaño de ventana en todo el manual.
- Ninguna figura es la pantalla entera. Impresa a lo ancho de la página (178 mm), la pantalla de 1366 píxeles deja
  la letra en 4 a 5 pt, y el motor no arma una figura con letra de menos de 6,5 pt (LEEME 4.5). Cada figura es un
  recorte: una columna, un cuadro, una franja o los botones que nombra el paso. En este plan cada figura dice su
  recorte; los anchos medidos de cada zona, con su letra más chica, están en LEEME 4.5 (probados el 7 de diciembre
  con un capítulo de prueba de 19 figuras: todas salen).
- Lo que ocupa todo el ancho de la pantalla (la franja de un día que no es hoy, la puesta en marcha, Movimientos, la
  vista Mes) se angosta antes de capturarlo con una acción `js` que le pone un ancho máximo de 760 a 880 px: el
  programa lo acomoda como en una ventana más angosta y no cambia ningún texto. El archivo de contenido lo dice en
  un comentario.
- Si el recorte lleva texto de 10 u 11 px (las teclas como Ctrl+G, los documentos impresos), la figura se agranda
  con `ancho` (en mm); si no alcanza, el motor dice a cuántos pt saldría la letra y con qué ancho.
- Siempre con datos de muestra (4.3). Nunca con los datos reales ni con la base de prueba, que tiene clientes reales.
- El programa está integrado: las capturas que saca el motor son las definitivas.
- El puntero lo dibuja el Taller; la captura no lleva el puntero de Windows.
- Fecha de «hoy»: los datos de muestra se generan alrededor del día en que se captura (4.3). El texto nunca nombra la
  fecha que se ve en una figura.
- Sesión de la figura: la de Marta Ruiz, la administradora, salvo donde lo que ve el cajero cambia (7.1, 13.5 y la
  caja de un día cerrado en 3.13): ahí, la de Raúl Galeano, el cajero (`sesion = "cajero"`). Para mostrar lo que ve el
  cajero con casillas apagadas, la figura dice cuáles quedan encendidas (`permisos_cajero`, LEEME 4.2); después de la
  captura el motor las deja otra vez todas encendidas.
- Una figura por tarea, como mucho dos. Una tarea de dos pasos no lleva figura.
- No se capturan el Escritorio de Windows, accesos directos reales ni ventanas de otros programas o de Windows (2.2).
  Donde haga falta (1.1, 2.4) va una ilustración hecha por el motor, como la del ícono **Contabilidad** en 1.1; los
  cuadros de Windows para elegir una carpeta o un archivo no llevan figura (14.2, 12.2, 15.2).
- Lo que se puede arreglar en una captura (ocultar partes, correr un cuadro, dar aire, desplazar la pantalla) y lo que
  no (un rótulo o un mensaje que el programa no muestra): guía de redacción, apartado 8. Cada arreglo lleva su
  comentario en el archivo de contenido.
- Las figuras no muestran el texto de la ayuda del programa (en 2.2, solo la parte de arriba del panel): se escribió
  aparte y puede decir las cosas de otra manera (guía de redacción, apartado 8; apartado 9, n.º 19).

### 4.3 Datos de muestra

Inventados de principio a fin. El negocio se ve como en el programa («Prontoenvíos · Correo certificado · Punto
Certipostal»): es la oficina dueña del manual. Todo lo demás es inventado.

- Personas del programa: Marta Ruiz, la administradora (usuario `marta`), y Raúl Galeano, el cajero (usuario `raul`).
  Sus contraseñas se sortean en cada corrida y solo viven en la memoria del motor: no se escriben en ningún archivo y
  nunca aparecen en el manual.
- Clientes a crédito: «Inmobiliaria Altamira» (el de los 12 créditos), «Estudio Jurídico Arcos» (al día),
  «Cooperativa Los Andes» (escrito de tres formas en los libros importados), «Paula Andrade», «Mateo Guerrero» y
  «Julián Montenegro» (el de los abonos, D13), con teléfonos de un patrón que se nota inventado (300 000 00 01…). De
  contado: «Sofía Villota», «Tomás Eraso» y diez más. Destinatarios: dieciséis personas inventadas. «Pagado a» del
  almuerzo de hoy: «Rosalba Cuaical». Revisados el 7 y otra vez el 9 de diciembre de 2026 todos los nombres de
  `motor\datos_demo.py` contra la base de prueba y los libros y reportes de la oficina: ninguna coincidencia. Si se
  agrega o cambia un nombre, se repite la revisión (LEEME, «Datos de muestra»), sin copiar los nombres reales a ningún
  archivo.
- Guías: 12 cifras que empiezan por 9000 (por ejemplo 900012340017), para que no coincidan con guías reales y no
  disparen el aviso de largo.
- Destinos: municipios de Nariño y algunas ciudades (Ipiales, Túquerres, Sandoná, Cali, Bogotá).
- Valores: los de una oficina real: guías de $ 10.000 a $ 25.000; gastos de $ 3.000 a $ 60.000; base de $ 100.000;
  al cerrar se entrega lo contado menos la base, y los viernes se consigna en el banco.
- Fechas: todo cuenta hacia atrás desde el día de la corrida («hoy»). En el programa hay 54 días hábiles (sin
  domingos) antes de hoy, y antes de ellos 34 días hábiles de historia importada de dos libros de Excel. Cada día tiene
  su propio sorteo: ventas, guías y nombres no dependen de la fecha; cambian solo los sábados (menos ventas), los
  viernes, los días de pago del mes y en qué días caen los créditos de cada tramo.

Los escenarios están todos en `motor\datos_demo.py`, por la API del programa, y se cargan en unos 30 segundos al
empezar cada corrida. Con qué sesión, en qué ruta y con qué día relativo se ve cada uno: LEEME, 4.6.

| Escenario | Qué tiene | Para |
|---|---|---|
| D0 | Programa sin datos: el primer uso de verdad (figuras de etapa `primer-uso`). | 11.3 |
| D1 | Hoy abierto por el cajero: base de $ 100.000; 30 ventas con guía (efectivo, Nequi 1, Nequi 2), 3 a crédito, 2 ingresos sin guía, 1 pago de crédito con su recibo, 4 gastos con comprobante (2 con soporte; el almuerzo, «Pagado a» Rosalba Cuaical), 1 entrega a la propietaria; una guía anulada («Número de guía mal digitado») y vuelta a registrar; una venta con el valor cambiado; un traslado de $ 150.000 de Nequi 1 al banco («Paso de Nequi 1 al banco»); un soporte del día sin movimiento («Planilla de despacho de las sacas»). | 2, 3, 4, 7 |
| D2 | Ayer cerrado con un faltante de $ 2.000 y observación; anteayer cerrado y cuadrado; hace 3 días hábiles, sin cerrar; hace 5, reabierto («Faltó registrar el taxi de la tarde.») y vuelto a cerrar. | 3.13 a 3.16, 7, 10.6 |
| D3 | Inmobiliaria Altamira con 12 créditos sin pagar en los cuatro tramos de antigüedad; Estudio Jurídico Arcos al día; 5 créditos importados sin cliente. | 3.5, 5, 6 |
| D4 | El reporte de Certipostal de hoy (un `.csv` en Descargas), ya subido y comparado: 3 guías que faltan en la caja, 1 en la caja con un dígito cambiado, 1 con valor distinto. | 4.3 |
| D5 | El mes antepasado cerrado por la administradora; el anterior, terminado y sin cerrar; el actual, abierto. | 10.7, 17 |
| D6 | Dos libros de Excel sin importar, con la forma de los de la oficina, en Descargas: uno de caja diaria (una hoja sin el año: fecha deducida) y uno mensual. | 12 |
| D7 | La historia importada sin depurar: créditos importados cuya venta posterior de la misma guía está en la operación, en meses abiertos (Depurar los deja unir: 3 «Para unir»; «Para revisar»: uno con valor distinto, uno del mismo día y, por un defecto del programa, el abono de una sola guía de D13), créditos sin cliente y «Cooperativa Los Andes» escrita de tres formas. | 12.5 |
| D8 | Saldo inicial en Efectivo, Nequi 1 y Banco Caja Social; Nequi 2 sin él; Nequi 1 verificado con $ 14.000 de diferencia. | 9, 7.1 |
| D9 | Gastos fijos: arriendo pagado, energía atrasada, internet por vencer y agua (cada dos meses), además de las quincenas. | 13.6, 10.1, 7.2 |
| D10 | Lo que ve el cajero: con las cuatro casillas encendidas (así quedan los datos) o con las que diga la figura (`permisos_cajero`). | 7.1, 13.5 |
| D11 | Copias de seguridad (una por cada cierre y una a mano) y una segunda copia guardada en una carpeta «Memoria USB» de la carpeta de la corrida. | 14 |
| D12 | Historial con cambios de las dos personas: la anulación con motivo y el cambio de valor del cajero hoy, la reapertura de la administradora, el cierre del mes. | 14.4, 8.3 |
| D13 | Abonos: «Julián Montenegro» con 4 créditos de hace 13, 11, 8 y 6 días ($ 13.800, $ 22.000, $ 15.000 y $ 12.700). Hace 7 días abonó $ 20.000 en efectivo: pagó la más antigua y dejó la segunda con $ 15.800 (recibo `{recibo_abono_dos_id}`); hace 4, $ 10.000 por Nequi 1 a la segunda (recibo `{recibo_abono_id}`); en el día sin cerrar, un abono de $ 5.000 que se anuló (`{pago_anulado_id}`). Queda: debe $ 33.500 en 3 guías; la segunda, «abonado $ 16.200 de $ 22.000», saldo $ 5.800; **Pagos recibidos** 2. | 5, 4.2, 8.3 |
| Instalador | El instalador de verdad (fuentes de `instalador\`) en modo de prueba, sin tocar este computador: el principal de muestra CONTABILIDAD-1 (192.168.1.20), una caja CONTABILIDAD-2 (192.168.1.21), la red «Prontoenvios» como pública, carpetas como en `C:\Users\marta`. Con `red = "con-principal"` la caja encuentra al principal (es el programa de la corrida); con `"sin-principal"`, no. LEEME, 4.7. | 1.1, 11, 17 |

Además: dos recibos escaneados en la carpeta de escaneos de la persona de muestra, ya elegida en **Configuración ›
Escáner, pistola y conteo** (capítulo 15); la pistola, «Sin probar».

### 4.4 Archivos de contenido

Un archivo por capítulo en `contenido\` (`00-preliminares`, `01-abrir-y-entrar`, `02-conocer-la-pantalla`,
`03-caja-del-dia`, `04-buscar-guia`, `05-cartera`, `06-clientes`, `07-inicio`, `08-movimientos`, `09-bancos-y-nequi`,
`10-informes`, `11-primera-vez`, `12-importar`, `13-configuracion`, `14-copias-e-historial`, `15-pistola-y-escaner`,
`16-teclas`, `17-problemas`, `18-glosario`). La forma de cada archivo la fija `LEEME.md`:

- `orden` es el número del capítulo en este plan; `parte`, la clave de su parte en `contenido\manual.toml`
  (`dia-a-dia`, `administracion` o `consulta`; los preliminares, `inicio`).
- Cada figura de este plan se llama como su captura. Las de la muestra van sin el número del capítulo
  (`entrar-formulario`, `ayuda-panel`); los nombres de los capítulos por escribir (`03-venta-pistola`) son
  provisionales. Ninguno se repite en el manual.
- Las referencias a otra sección se escriben con su id («sección @[buscar]», «capítulo @[problemas-frecuentes]»): el
  motor pone el número y la página. Los números de este plan sirven para hablar entre redactores, no para el texto.

---

## 5. Capítulo por capítulo

Formato de cada sección: para quién, pantalla, funciones (F01 a F19), estado; pasos en borrador (ya en el estilo de la
guía de redacción); qué explicar; figuras; «Atención» (lo que no se puede deshacer y lo que bloquea un día o un mes
cerrado).

Los pasos son borrador. Al redactar se aplican las reglas de la guía: una acción por paso (algunos pasos de aquí juntan
dos y se parten), como mucho siete pasos por lista, y los números de las figuras se ajustan a la numeración final.

### Preliminares · todos · 7 páginas

- **Portada.** Logo horizontal de EU Logística del Sur a color sobre papel; título «Manual de uso»; el nombre del
  programa, «Contabilidad de la oficina»; abajo, «Versión 1.0.0» (la de `app\__init__.py`) y el mes de la edición,
  que pone el motor.
  La muestra pone el nombre de la oficina («Prontoenvíos», «Correo certificado · Punto Certipostal», «Pasto, Nariño»)
  como texto aparte, lejos del logo [preguntar a la dueña si lo quiere]. Prontoenvíos y Certipostal no son parte de la
  marca EU: no se usan como marca del manual.
- **Índice.** Partes, capítulos y secciones con su página. Junto a un capítulo, solo la marca «Solo la administradora»
  cuando el cajero no lo usa; para quién es cada capítulo lo dice su primera página.
- **Cómo usar este manual** (1 página):
  - Para quién es cada parte. Si es la primera vez que se abre el programa en este computador, empezar por el
    capítulo 11.
  - Cómo leer las figuras: el número es el paso; el puntero es «haga clic aquí»; la tecla es el atajo.
  - Los recuadros «Atención» y «Consejo» y la marca «Solo la administradora» (guía de redacción, apartado 9).
  - El programa guarda cada registro al momento: no hay que guardar al terminar.
  - La ayuda del programa («?» en cada pantalla) dice lo mismo en corto.
  - Figura `ejemplo-marcas` · recorte de un botón de muestra con número, recuadro, puntero y tecla, y una línea que
    explica cada marca. Escrito en la muestra (`00-preliminares`).

### Capítulo 1. Abrir el programa y entrar · todos · 6 páginas

Funciones: F13 (cambiar de persona). Pantallas finales.

Escrito en la muestra (`01-abrir-y-entrar`) antes de que se cerraran los cuadros comunes: cuatro rótulos de ese
archivo ya no son los de la pantalla y su redactor los corrige (apartado 11): en **Cambiar de persona** el botón es
**Entrar** (no «Ingresar»); en **Mi contraseña**, **Cambiar la contraseña** y la casilla **Mostrar la contraseña**; en
«Su sesión terminó», **Otro usuario** (no «Ir al ingreso»).

#### 1.1 Abrir y cerrar el programa
Para: todos · Pantalla: Escritorio de Windows (dibujo del motor)

Pasos:
1. En el Escritorio, haga doble clic en **Contabilidad**. También está en el menú Inicio de Windows.
2. Espere unos segundos. Se abre la ventana **Contabilidad** con la pantalla **Entrar**.

Explicar:
- Si el programa ya estaba abierto, el doble clic trae su ventana al frente; no se abre otra.
- Para cerrar el programa, cierre la ventana con la X de arriba a la derecha. Lo registrado ya quedó guardado.
- La ventana se puede anclar a la barra de tareas de Windows: con clic derecho en su ícono, **Anclar a la barra de
  tareas**; ese ícono vuelve a abrir el programa (el nombre de la opción es de Windows).
- (Ronda 2) El programa ahora se instala con **Instalar Contabilidad** (capítulo 11, secciones `instalar-principal`
  e `instalar-caja`): el instalador crea el acceso directo «Contabilidad» en el Escritorio y en el menú Inicio. Quitar
  «Quien instala abre el programa por primera vez desde su carpeta…»: ya no es así.
- (Ronda 2) En el computador de una caja el mismo acceso directo abre la contabilidad del computador principal (la caja
  no guarda datos propios): el principal debe estar encendido y con Contabilidad abierta. Si la caja no lo encuentra,
  un cuadro de Windows dice qué revisar, con **Reintentar** y **Cancelar** (capítulo 17, fila nueva). Cada persona de
  caja entra con su usuario (1.2).

Figuras (escrita en la muestra, tema `abrir-el-programa`): `acceso-directo` · ilustración del ícono **Contabilidad**
hecha por el motor (no una captura del Escritorio) · ícono: recuadro + puntero. El cuadro de Windows de la caja no se
captura (es de Windows): va en el texto.

Atención: si sale un mensaje que empieza con «No se pudo iniciar Contabilidad.», ver el capítulo 17.

#### 1.2 Entrar
Para: todos · Pantalla: **Entrar** · estable

Pasos:
1. En **Usuario**, escriba su usuario.
2. En **Contraseña**, escriba su contraseña. El ojo de la derecha muestra lo escrito.
3. Haga clic en **Entrar** o presione Enter.

Explicar:
- La administradora llega a **Inicio**. El cajero llega a **Inicio** si tiene la casilla **Informes y utilidad**
  (13.5) y, si no, a **Caja del día**.
- Si la tecla Bloq Mayús está encendida, sale «Las mayúsculas están activadas.».
- Cada persona entra con su usuario: lo que registra queda a su nombre (historial, 14.4).

Figuras (escrita en la muestra, tema `entrar`): `entrar-formulario` · la pantalla **Entrar** · **Usuario** ·
**Contraseña** · **Entrar**: recuadro + puntero + tecla Enter.

#### 1.3 Si olvidó su contraseña
Para: todos · Pantalla: **Entrar** · estable

- Otra persona con cuenta de administrador le pone una contraseña nueva en **Configuración › Usuarios y permisos**
  (13.5). Así se hace casi siempre con el cajero.
- Si no hay otra cuenta de administrador, se restablece con un código de 6 cifras, en el computador donde está el
  programa:

Pasos:
1. En **Entrar**, haga clic en **¿Olvidó su contraseña?**.
2. En **Usuario**, escriba su usuario y haga clic en **Restablecer desde este computador**.
3. Se abre una carpeta con un archivo. Ábralo: trae un código de 6 cifras.
4. Escriba el código en **Código de 6 cifras**.
5. Escriba la contraseña nueva en **Contraseña nueva** y otra vez en **Repítala**.
6. Haga clic en **Guardar la contraseña nueva**.

Resultado: «Listo. Ya puede entrar con la contraseña nueva.».

Explicar:
- El código vale 10 minutos y sirve una vez; si venció, **Pedir otro código**.
- Solo funciona en el computador donde está el programa, porque allí se abre la carpeta.
- (Ronda 2, redactor A) Con cajas, ese es el computador principal: en el computador de una caja la pantalla **Entrar**
  ofrece igual **Restablecer desde este computador**, pero al hacer clic sale «Esta opción solo se puede usar en el
  computador donde está instalado el programa, porque abre una ventana de Windows en esa pantalla.». El manual dice
  «en el computador principal» (defecto reportado el 9 de diciembre: la pantalla dice «este computador» también en la
  caja).
- Mínimo 8 caracteres para una cuenta de administrador y 6 para una de cajero.
- Nadie puede ver una contraseña guardada, ni siquiera la administradora: cuando se olvida, se pone una nueva. (Así se
  entiende la frase del primer uso «nadie puede recuperarla».)

Figuras:
- `olvido-usuario` · «¿Olvidó su contraseña?» abierto · **¿Olvidó su contraseña?**: recuadro + puntero ·
  **Usuario** · **Restablecer desde este computador**: recuadro + puntero.
- `olvido-codigo` · recorte del formulario del código, con el recorrido real sobre datos de muestra · **Código de
  6 cifras** · **Contraseña nueva** y **Repítala** · **Guardar la contraseña nueva**: recuadro + puntero.

Escrita en la muestra (tema `olvido-la-contrasena`), con los pasos partidos de a una acción: siete pasos.

Atención: quien tenga acceso a este computador puede restablecer la contraseña de la administradora. Conviene que
Windows pida contraseña al encender [preguntar a la dueña].

#### 1.4 Cambiar de persona sin cerrar el programa
Para: todos · Pantalla: cualquiera (menú de la persona) · estable · F13

Pasos:
1. Haga clic en su nombre, arriba a la derecha.
2. Haga clic en **Cambiar de persona**.
3. Quien va a trabajar escribe su **Usuario** y su **Contraseña**.
4. Haga clic en **Entrar**.

Resultado: la pantalla sigue donde estaba, ahora con la otra persona. «Lo registrado queda guardado a nombre de quien
lo hizo.»

Figuras:
- `menu-persona` · recorte del menú de la persona abierto · nombre: recuadro + puntero · **Cambiar de persona**:
  recuadro + puntero.
- `cambiar-persona` · recorte del cuadro · **Usuario** y **Contraseña** · **Entrar**: recuadro + puntero + tecla
  Enter.

Escrita en la muestra (tema `cambiar-de-persona`).

#### 1.5 Cambiar su contraseña
Para: todos · Pantalla: menú de la persona → **Mi contraseña** · estable

Pasos:
1. Haga clic en su nombre, arriba a la derecha, y luego en **Mi contraseña**.
2. Escriba la **Contraseña actual**.
3. Escriba la **Contraseña nueva** y repítala en **Repita la contraseña nueva**.
4. Haga clic en **Cambiar la contraseña**.

Explicar: al menos 8 caracteres (administrador) o 6 (cajero); el programa aconseja «Mejor una frase fácil de recordar
que una palabra corta.»; la casilla **Mostrar la contraseña**; «Si tiene el programa abierto en otro computador, allá
tendrá que volver a entrar.». Nadie puede verla; si la olvida, se cambia desde este computador (1.3).

Figuras (escrita en la muestra, tema `cambiar-su-contrasena`): `mi-contrasena` · recorte del cuadro · **Contraseña
actual** · **Contraseña nueva** y **Repita la contraseña nueva** · **Cambiar la contraseña**: recuadro + puntero +
tecla Enter.

#### 1.6 Salir y volver a entrar
Para: todos · estable

- Salir: su nombre → **Salir**. Vuelve a **Entrar**. Se usa al dejar el computador.
- A las 14 horas de haber entrado, el programa pide la contraseña en el cuadro «Su sesión terminó» («Por seguridad,
  la sesión se cerró. Escriba su contraseña para seguir donde estaba: lo que tenía en esta pantalla no se pierde.»).
  Se escribe la **Contraseña** y se hace clic en **Seguir trabajando**. **Otro usuario** lleva a **Entrar**.

Figuras (escrita en la muestra, tema `salir`): `sesion-termino` · recorte del cuadro «Su sesión terminó» ·
**Contraseña** · **Seguir trabajando**: recuadro + puntero + tecla Enter.

### Capítulo 2. Conocer la pantalla · todos · 5 páginas

Funciones: F18 (ayuda). Estable: el marco ya es el final.

#### 2.1 Reconocer las partes de la pantalla
Texto: una línea por parte. El título de cada pantalla es el mismo nombre del menú.

Figuras (escritas en la muestra, tema `partes-de-la-pantalla`), una por parte, con las zonas numeradas de corrido y
su lista debajo:
- `menu-lateral` · recorte del menú de la izquierda · zonas: (1) **Operación** · (2) **Libros** ·
  (3) **Administración** · (4) la copia de seguridad y la versión, abajo.
- `barra-buscar` · recorte del buscador y del título de la pantalla · zonas: (5) el buscador · (6) el título y el
  botón de ayuda (?).
- `barra-datos` · recorte de la barra de arriba · zonas: (7) la oficina y la fecha de hoy · (8) su nombre.

Explicar lo que no ve el cajero: **Importar Excel**; en **Configuración**, solo **Mi contraseña**; y, si tiene las
casillas apagadas, **Movimientos**, **Bancos y Nequi** o **Informes** (13.5).

#### 2.2 Abrir la ayuda de la pantalla
Para: todos · F18

Pasos:
1. Haga clic en el botón de ayuda (?), junto al título de la pantalla, o presione F1. En la caja, F1 es
   **Efectivo**: use el botón.
2. Para cerrar el panel, haga clic en la X o presione Esc.

Explicar: el panel se abre a la derecha y no tapa el trabajo: se puede seguir escribiendo con él abierto. **Otros
temas** muestra los demás; **Ver toda la ayuda** abre **Ayuda**, con un buscador (**Buscar en la ayuda**) y la lista
de temas. Ahí, **Acerca del programa** dice la versión y cuándo se hizo la última copia de seguridad, y a la
administradora, en qué carpeta están los datos, con **Abrir la carpeta** (lo que pregunta soporte). Las secciones de
**Ayuda**: **Paso a paso** (once tareas, de «Abrir la caja» a «Traer los libros de Excel»), **Las pantallas** y
**Además** (**Buscar en todo el programa**, **Teclas rápidas**, **Acerca del programa**). El programa no abre este
manual: el PDF se entrega aparte.

Figuras (escritas en la muestra, tema `ayuda-de-la-pantalla`): `ayuda-boton` · recorte del título con el botón de
ayuda · botón: recuadro + puntero + tecla F1. `ayuda-panel` · recorte de la parte de arriba del panel, sin el texto
del tema · X: recuadro + puntero + tecla Esc.

#### 2.3 Atender los avisos y las preguntas del programa
Para: todos · estable

Explicar:
- Aviso abajo a la izquierda: confirma lo hecho; se va a los 8 segundos (se queda mientras el mouse está encima);
  trae **Deshacer** cuando se puede.
- Aviso dentro de la pantalla: junto a lo que afecta; dice qué pasó y qué hacer.
- Franja en la parte de arriba: cuando cambia toda la pantalla (otro día, caja cerrada, mes cerrado).
- Pregunta antes de algo delicado: el título nombra lo concreto («¿Anular la guía 900012340017?»), el texto dice qué
  pasa, el botón rojo dice la acción; a veces pide **Motivo**. Qué botón viene marcado (el que responde a Enter) se
  comprueba en cada pregunta: el texto no lo promete para todas.
- Si se cierra un cuadro con algo escrito, pregunta «¿Descartar lo que escribió?», con **Seguir escribiendo** marcado.
- Un movimiento anulado no se borra: queda tachado y no suma. No se escribe «nada se borra»: hay cosas que sí se
  borran, y cada capítulo lo dice en su «Atención» (4.3, 6.3, 6.4 y 12.4).
- Ctrl+S responde «No hace falta guardar»: cada registro queda guardado al momento.

Figuras (escritas en la muestra, tema `avisos-y-preguntas`):
- `aviso-guardar` · recorte del aviso que sale con Ctrl+S, abajo a la izquierda.
- `pregunta-descartar` · recorte de «¿Descartar lo que escribió?» · zonas: (1) la pregunta · (2) el botón que lo
  hace · (3) el botón para no hacerlo. Los dos botones van sin recuadro: el único marco que se ve en ellos es el
  anillo del foco, que muestra cuál viene marcado.

Si se quiere, `aviso-guardar` se puede cambiar por el aviso con **Deshacer** que sale al registrar en la caja, y
agregar la pregunta «¿Anular …?», que pide el motivo (ejemplo del campo: «Por ejemplo: se registró dos veces»).

#### 2.4 Imprimir o guardar en PDF
Para: todos

Pasos:
1. En la pantalla, haga clic en **Imprimir** o presione Ctrl+P (en la caja, a 1366 px, el botón es solo el ícono de la
   impresora, arriba a la derecha). Se abre el documento como una hoja.
2. Revise el documento y haga clic en **Imprimir** (arriba a la derecha) o presione Ctrl+P.
3. Se abre el cuadro de impresión. Elija la impresora o, para un archivo, guardar como PDF [confirmar en la pantalla
   final: es el cuadro de imprimir de Edge, que el motor no captura; el nombre de la opción se copia de ese cuadro].
4. Haga clic en **Imprimir** en ese cuadro.

Explicar: todos los documentos se ven primero como una hoja, con **Volver** e **Imprimir** arriba y una nota que dice
el papel («Carta, vertical. Revise el documento antes de imprimirlo.»). Carta: hoja de la caja del día, informe del
mes, estado de cuenta, relación de entregas y lista de movimientos; media carta: recibo de pago y comprobante de
egreso [preguntar a la dueña: impresora y papel].

Figuras: `02-documento` · recorte de la cabeza de la hoja de la caja de ayer (`/imprimir/caja/{ayer}`, `.doc-cabeza`,
`ancho = 160`) · zona: el título del documento. `02-imprimir` · recorte de **Imprimir**, arriba a la derecha
(`.doc-barra .fin`) · (2) **Imprimir**: recuadro + puntero + tecla Ctrl+P. **Volver**, arriba a la izquierda, va en
el texto: la barra entera no cabe con letra legible (4.2). Las dos, probadas el 7 de diciembre.

### Capítulo 3. La caja del día · cajero · 22 páginas

Funciones: F02, F04, F05, F07, F12, F16, F19. Rótulos copiados de la pantalla final (**Caja del día**, `/caja`).

Entrada del capítulo (una página): la caja reemplaza la hoja de control de caja diaria. La pantalla entera no cabe
con letra legible (4.2): van dos figuras, D1, sesión del cajero. `03-caja-partes` · recorte de la columna de la
izquierda (`.caja-libro`, a todo el ancho) · zonas: (1) **Registrar una venta**: guía, valor y forma de pago (F1 a
F5) · (2) la lista de ventas del día (N.º, HORA, GUÍA, DETALLE, FORMA DE PAGO, VALOR) · (3) la franja de abajo
(**Efectivo (caja)**, **Nequi 1**, **Nequi 2**, **Banco Caja Social**, **Pagos de créditos**, **A crédito**,
**Vendido hoy**). `03-caja-margen` · recorte de la columna de la derecha (`.caja-margen`, al lado del texto,
`ancho = 86` por las teclas de 11 px; probada) · zonas con `numero = 4` y `5`: (4) **Gastos del negocio** y
**Entregas a la propietaria** · (5) **Cuadre de efectivo**. Lo de arriba va en el texto (o en un recorte de
`.encabezado-acciones`, `ancho = 104`): la fecha, el estado («Caja abierta»), **Vista de la caja: Día | Mes**,
**Comparar con el reporte**, **Más** y **Cerrar caja**. Los botones dicen siempre su rótulo completo (R2-10): con
menos de 1760 px (el portátil de la oficina tiene 1366), **Soportes**, **Imprimir** y, en un día cerrado, **Reabrir la
caja** van en el menú **Más**. El manual nombra lo que se ve a 1366 px.

(Ronda 2) Lo que cambia en el archivo escrito (`03-caja-del-dia.toml`, redactor A), con las frases exactas de
`qa\ronda-2\pedidos.md`:
- PEDIDO-R2-10-manual, cambios 1 a 3: el texto de las partes de la caja («… **Comparar con el reporte** (de
  Certipostal), **Más**, con **Soportes** e **Imprimir**, y **Cerrar caja**…»), ver la hoja otra vez («haga clic en
  **Más**… y luego en **Imprimir**, o presione [[Ctrl+P]]») y reabrir (`donde`, el paso y la figura `03-reabrir` con el
  menú **Más** abierto). Sin esos cambios la figura `03-reabrir` no sale: su marca ya no encuentra «Reabrir».
- PEDIDO-R2-03-manual: volver a sacar `03-caja-margen`; «Hay más abajo» va ahora en su propio renglón, debajo de la
  lista, y no tapa ninguno.
- PEDIDO-R2-02-manual: el comentario de `03-cierre-conteo` y el paso de **Se entrega a** («elija a la derecha, en **Se
  entrega a**: **La propietaria, en efectivo** o, bajo **Consignación a**, la cuenta»); volver a sacar la figura.
- La figura `03-comprobante` ya muestra «Pagado a» con un nombre inventado (Rosalba Cuaical, D1).
- Las cinco secciones que faltan (3.7, 3.10, 3.11, 3.12 y 3.16), con los id del apartado 6.3 y sus datos de muestra
  (D1, D2).

#### 3.1 Empezar el día: la base
Para: cajero · Pantalla: **Caja del día**

Explicar: la base es el dinero que hay en la caja al empezar el día. El programa propone lo que quedó en el último
cierre.

Pasos:
1. Abra **Caja del día**.
2. Cuente el dinero de la caja.
3. Compare con **Base al abrir la caja**, en **Cuadre de efectivo**.
4. Si no es igual, escriba lo que contó en ese mismo campo y presione Enter.

Explicar:
- Si la base que se escribe no es lo que quedó en el último cierre, el programa pregunta «¿Abrir la caja con $ …?» y
  pide una **Nota** (ejemplo del campo: «Por ejemplo: la propietaria dejó $ 50.000 más»); queda anotada.
- Si un día anterior quedó sin cerrar, la caja lo avisa: ese efectivo entra en la base. Lo primero es cerrar ese día
  (3.13).

Figuras: `03-base` · recorte de **Cuadre de efectivo** · (3) **Base al abrir la caja**: recuadro + puntero.

Atención: con el día cerrado la base no se cambia («El día ya está cerrado.»).

#### 3.2 Registrar una venta con la pistola
Para: cajero · Pantalla: **Caja del día** · F16

Pasos:
1. Pase la pistola por el código de barras de la guía. El número aparece en **Guía** y el cursor pasa a **Valor**.
2. Si la guía está en un reporte de Certipostal ya cargado, el valor aparece solo y la línea de abajo dice «En el
   reporte de Certipostal: …». Si no, sale «Guía nueva: no está en el reporte de Certipostal. Escriba el valor.».
3. Elija la forma de pago: **Efectivo (caja)** (F1), **Nequi 1** (F2), **Nequi 2** (F3), **Crédito** (F4) o
   **Banco Caja Social** (F5). Si no elige, queda **Efectivo (caja)**: después de cada venta vuelve a ella.
4. Presione Enter o haga clic en **Registrar**.

Resultado: la venta aparece de primera en la lista y la línea bajo el registro lo confirma («Guía … registrada por
$ … en …, a las …»), con **Deshacer** (Ctrl+Z); el cursor vuelve a **Guía** para la siguiente.

Explicar:
- La línea bajo el registro dice siempre qué pasa; en reposo: «Lea la guía con la pistola o escríbala y presione
  Enter. F1 a F9 cambian la forma de pago.». Un sonido distinto avisa cuando algo no está bien (guía repetida, falta
  el valor, día cerrado).
- La pistola funciona aunque el cursor esté en otro campo de la caja.
- Para ir rápido: con el cursor en **Valor**, pase la pistola por la guía siguiente. Si la anterior estaba completa, se
  registra sola; si no, sale el aviso «La guía … no se registró» («Le faltaba el valor. Se leyó la …»), con **Volver a
  ella**.
- **Registro rápido** (interruptor junto a **Orden**): encendido, una guía que está en el reporte de Certipostal se
  registra sola al leerla, con el valor del reporte y la forma de pago elegida (los créditos no).
- **Deshacer** anula la venta con el motivo «Deshecho al registrar»; el aviso que sale trae **Restaurar**.

Figuras:
- `03-venta-pistola` · recorte del registro (`form.registro`, a todo el ancho) · D1, una guía recién leída con su
  valor · (1) **Guía**: recuadro · (2) **Valor**:
  recuadro · (3) **Efectivo (caja)**: recuadro + tecla F1 · (4) **Registrar**: recuadro + puntero + tecla Enter.
- `03-venta-aviso` · recorte de la línea bajo el registro · zona: la venta registrada con **Deshacer**.

Atención: día cerrado, el cajero no registra: «No se leyó la guía …: La caja de este día está cerrada: solo se puede
consultar.». Mes cerrado, nadie registra («… está cerrado: solo se puede consultar.»).

#### 3.3 Registrar una venta escribiendo la guía
Para: cajero · F16

Pasos:
1. Haga clic en **Guía** y escriba el número.
2. Presione Enter. El programa busca la guía.
3. Escriba el **Valor**, sin puntos ni signo: 15000 queda como $ 15.000.
4. Elija la forma de pago y presione Enter.

Explicar (avisos que no bloquean):
- Largo raro escrito a mano: «La guía tiene 11 cifras; las de esta oficina suelen tener 12 o 13. Revise que esté bien
  escrita.». Es solo un aviso: si el número está bien, se registra igual.
- Venta de $ 200.000 o más: el programa pregunta antes de registrarla, «¿La guía … vale $ …?» («Es más de lo que
  suele valer una venta en esta oficina. Revise que no tenga ceros de más.»), con **Sí, registrar** y **Corregir el
  valor**. El valor se cambia en **Configuración › Avisos y plazos** (13.2).
- Valor distinto al del reporte: «… En el reporte figura por $ 12.000.».

Figuras: `03-guia-escrita` · recorte del registro con el aviso de largo · (1) **Guía** · zona: aviso.

#### 3.4 Registrar una venta sin guía
Para: cajero

Explicar: sobres, fotocopias, notificaciones por WhatsApp o correo.

Pasos:
1. Deje **Guía** vacío y presione Enter. El cursor pasa a **Valor**.
2. Escriba el **Valor**.
3. Haga clic en **Más datos** y escriba en **Detalle** qué se vendió (el ejemplo del campo: «Por ejemplo:
   fotocopias»).
4. Elija la forma de pago y presione Enter.

Explicar: el programa pone la categoría según las palabras del detalle.

Figuras: `03-venta-sin-guia` · recorte del registro con **Más datos** abierto · (3) **Más datos**: recuadro + puntero ·
(3) **Detalle**: recuadro · (4) **Registrar**: recuadro + tecla Enter.

#### 3.5 Vender a crédito
Para: cajero · F04

Pasos:
1. Lea o escriba la guía y escriba el **Valor**.
2. Haga clic en **Crédito** o presione F4.
3. En **Cliente del crédito** (aparece al elegir **Crédito**), escriba el nombre y elíjalo en la lista si ya existe.
   Si es nuevo, escríbalo completo.
4. Presione Enter.

Explicar:
- Bajo el nombre aparece cuánto debe ya el cliente: «Debe $ 186.000 en 12 guías; la más antigua, de hace 64 días.».
  No impide fiar.
- Si la guía está en el reporte de Certipostal, el programa pone como cliente a quien la envía (el remitente del
  reporte); se puede cambiar.
- El crédito cuenta en lo vendido del día, pero no entra a ninguna cuenta hasta que se paga. Queda en **Cartera**.
- Sin cliente no se registra: «Escriba el cliente del crédito.».

Figuras: `03-credito` · recorte del registro (`form.registro`) · D3, «{cliente_credito}» en **Cliente del crédito** ·
(2) **Crédito**: recuadro + puntero + tecla F4 · (3) **Cliente del crédito**: recuadro · zona: la línea «Debe…» · (4)
**Registrar**: recuadro + tecla Enter.

#### 3.6 Cobrar un crédito desde la caja
Para: cajero · F04

Explicar: cuando un cliente paga una guía que se le fió, de cualquier día.

Pasos:
1. Elija primero con qué pagó el cliente: **Efectivo (caja)** (F1), **Nequi 1** (F2) u otra cuenta.
2. Pase la pistola por la guía, o escríbala y presione Enter.
3. La línea bajo el registro dice «Crédito sin pagar del …: (cliente), $ ….».
4. Haga clic en **Registrar el pago**.

Resultado: «Pago del crédito de la guía … registrado por $ … en Efectivo (caja).», con **Deshacer**. El pago entra a
la caja de hoy como pago de crédito, no como venta nueva (cuenta en **Pagos de créditos**, en la franja de abajo), y
la guía sale de **Cartera**.

Explicar: si está elegido **Crédito**, el programa pide «Elija con qué pagó (F1, F2…) y presione otra vez «Registrar
el pago».». **Ver** abre el crédito. Para cobrar varias guías del mismo cliente, es más rápido **Cartera** (5.2).

Figuras: `03-cobrar-credito` · recorte del registro con la línea del crédito sin pagar · D3, la guía `{guia_credito}`
· (1) **Efectivo (caja)**: recuadro + tecla F1 · (3) la línea: zona · (4) **Registrar el pago**: recuadro + puntero.

(Ronda 2) La caja del día no registra abonos: cobra la guía completa, como siempre. Un abono (el cliente paga solo una
parte) se registra en **Cartera** (sección `registrar-un-abono`, capítulo 5). Lo que dice la caja de una guía que ya
tiene abonos (el valor que cobra, el saldo) [confirmar en la pantalla final] con la guía `{guia_abonada}` de D13, que
debe $ 5.800 de $ 22.000. La franja de abajo y el aviso de créditos sin pagar cuentan por saldo.

Atención:
- Con una guía a crédito sin pagar, la línea no ofrece **Registrarla otra vez**: solo **Registrar el pago** y **Ver**.
- Si se deshace o se anula un pago de crédito, el crédito vuelve a **Cartera** («… el crédito quedó otra vez sin
  pagar.») y ese pago anulado no se puede restaurar («Este pago soltó sus créditos al anularse. Regístrelo de nuevo
  desde Cartera.»): hay que registrar el pago otra vez.

#### 3.7 Si la guía ya se registró · id `guia-ya-registrada` (por escribir, ronda 2)
Para: cajero · Datos: la guía `{guia_ayer}` (vendida ayer en efectivo por `{valor_ayer}`, D2): escríbala en **Guía**
en la caja de hoy (`{ escribir = "{guia_ayer}", en = "#caja-guia" }` y [[Enter]]). Con `{guia_credito}` (un crédito
sin pagar, D3) sale la otra forma, con el pago del crédito (3.6).

Explicar (revisado el 9 de diciembre en `app\static\js\caja.js`, `lineaRepetida`; el texto de la ayuda **Registrar
ventas con la pistola** dice lo mismo): suena el error, la guía se pone en rojo y la línea bajo los campos dice cuándo
y por cuánto se registró: «Esta guía ya se registró el <día> por $ X en <cuenta>.» (o «en esta caja», si es de hoy),
con dos botones:
- **Ver**: abre ese registro.
- **Registrarla otra vez**: de verdad es otra venta con el mismo número (poco común). El programa pregunta antes de
  guardarla dos veces [confirmar en la pantalla: «La guía … ya se registró …», **Sí, guardar de todas formas** o **No,
  revisar**].
- Si fue una lectura repetida, no se registra nada: borre la guía del campo y siga.
Si la guía es un crédito sin pagar, la línea dice «Crédito sin pagar del <día>: <cliente>, $ X.» y ofrece registrar el
pago (3.6); si el crédito ya se pagó, «Ya se registró el <día> a crédito de <cliente> por $ X; ya está pagada.».

Figuras: `03-guia-repetida` · recorte del registro (`form.registro`, probado en 4.5) con la guía en rojo y su línea ·
(1) la línea con el día y el valor · (2) **Registrarla otra vez** · (3) **Ver**.

#### 3.8 Registrar un gasto
Para: cajero · F09, F16, F19

Pasos:
1. En **Gastos del negocio**, haga clic en **Agregar gasto** o presione Ctrl+G. Se abre **Gasto del negocio**.
2. En **Concepto**, escriba qué se pagó (ejemplo del campo: «cafetería, papelería, pago del domicilio»). El programa
   propone la categoría.
3. Escriba el **Valor** y elija con qué se pagó en **Pagado con** (de entrada, **Efectivo (caja)**).
4. Revise la **Categoría** («La pone el programa») y cámbiela si no corresponde.
5. En **Comprobante**, deje el número que propone el programa o escriba el del talonario.
6. Si se le pagó a una persona o empresa, escríbala en **Pagado a**.
7. Haga clic en **Registrar gasto**.

Explicar:
- Opcionales del cuadro: **Guía relacionada** y **Recibo o soporte** (**Adjuntar recibo**: «Foto o PDF. También puede
  arrastrarlo aquí.»).
- La casilla **Imprimir el comprobante** (abajo, cuando hay número): hoja de media carta con número, fecha, a quién se
  pagó, concepto, valor en números y en letras, cuenta y las firmas «Elaboró» y «Recibí conforme» con cédula.
- Si el número de comprobante ya se usó otro día: «El comprobante 215 ya se usó el 14 de julio». No impide guardar,
  porque un comprobante puede cubrir varios gastos del mismo día.
- Gasto de $ 500.000 o más: el programa pregunta antes («¿El gasto «…» vale $ …?»). Gasto de $ 100.000 o más sin
  soporte: aparece en Pendientes.
- La foto o el escaneo del recibo, después: 3.11.

Figuras:
- `03-gasto` · recorte del cuadro **Gasto del negocio** lleno · (2) **Concepto** · (3) **Valor** y **Pagado con** ·
  (5) **Comprobante** · (7) **Registrar gasto**: recuadro + puntero.
- `03-comprobante` · recorte del comprobante (`/imprimir/comprobante/{comprobante}`, media carta, `.doc-hoja`,
  `ancho = 134`; probado) · zona:
  firmas.

Atención: dinero que se le entrega a la propietaria no es un gasto: va por 3.9. La lista de categorías del gasto no
trae «Entregas a la propietaria»; si el concepto lo parece, el cuadro avisa «Parece una entrega a la propietaria: no
es un gasto del negocio.», con **Registrarla como entrega**.

#### 3.9 Registrar una entrega a la propietaria
Para: cajero (y administradora) · F12

Pasos:
1. En **Entregas a la propietaria**, haga clic en **Agregar** o presione Ctrl+E. Se abre **Entrega a la
   propietaria**.
2. Escriba el **Valor**.
3. Elija de dónde sale el dinero en **Sale de** (de entrada, **Efectivo (caja)**). **Va a** queda en **La
   propietaria**.
4. Si quiere, escriba una **Nota** y haga clic en **Registrar la entrega**.

Explicar:
- La entrega baja lo que debe haber en la caja, pero no es un gasto del negocio: no baja la utilidad. En
  **Informes** se resta aparte («Queda»).
- Al cerrar la caja también se puede entregar el efectivo (3.13).
- La relación de entregas con firma de recibido se imprime en **Informes** (10.5).

Figuras: `03-entrega` · recorte del cuadro **Entrega a la propietaria** · (2) **Valor** · (3) **Sale de** ·
(4) **Registrar la entrega**: recuadro + puntero. El paso 1 (**Agregar**, Ctrl+E) va en la figura de las partes de la
caja o sin figura.

#### 3.10 Consignar o pasar dinero de una cuenta a otra · id `trasladar-entre-cuentas` (por escribir, ronda 2)
Para: cajero (y administradora) · Pantalla: **Caja del día**, el mismo cuadro de la entrega · Datos: hoy (D1) ya hay
un traslado de $ 150.000 de Nequi 1 al banco («Paso de Nequi 1 al banco»; su id, `{traslado_hoy}`): se ve en la lista
de la derecha y en el **Cuadre de efectivo**. La figura abre el cuadro y elige las cuentas, sin registrar.

Explicar: consignar el efectivo en el banco, sacar de Nequi para la caja o pasar de Nequi 1 a Nequi 2 es un traslado:
no es venta ni gasto; solo cambia dónde está el dinero. En la caja se ve en **Traslados entre cuentas** y en el
**Cuadre de efectivo** («Traslados con otras cuentas»).

Pasos:
1. En **Entregas a la propietaria**, haga clic en **Agregar** o presione Ctrl+E.
2. En **Sale de**, elija la cuenta de donde sale.
3. En **Va a**, elija la cuenta que recibe. El cuadro pasa a llamarse **Traslado entre cuentas**.
4. Escriba el **Valor** y haga clic en **Registrar el traslado**.

Explicar: desde **Bancos y Nequi** se hace lo mismo con **Registrar movimiento** (9.2).

Figuras: `03-traslado` · recorte del cuadro **Traslado entre cuentas** · (2) **Sale de** · (3) **Va a** ·
(4) **Registrar el traslado**: recuadro + puntero.

#### 3.11 Agregar soportes: foto o escaneo del recibo · id `agregar-soportes` (por escribir, ronda 2)
Para: cajero y administradora · Datos: hoy (D1) hay dos gastos con soporte y un soporte del día sin movimiento
(«Planilla de despacho de las sacas»); en Documentos del perfil de muestra, la carpeta de escaneos con dos archivos.

Pasos:
1. En la fila de la venta, haga clic en **Soportes**; en un gasto, haga clic en el gasto y luego en **Soportes**. Para
   papeles del día que no son de un registro, haga clic en **Más**, arriba a la derecha, y luego en **Soportes** (a
   1760 px o más, **Soportes** está a la vista: «Fotos y documentos de las ventas y los gastos del día»; R2-10).
2. En el cuadro **Soportes**, elija cómo: **Subir archivo o foto**, **Escanear** o **Traer de la carpeta de
   escaneos** (en un celular o una tableta sale también **Tomar foto**). También se puede arrastrar el archivo al
   cuadro o pegar una imagen copiada con Ctrl+V («Arrastre aquí fotos o PDF, o elija cómo agregarlos. También puede
   pegar una imagen copiada con Ctrl+V.»).
3. El soporte aparece en la lista; haga clic en él para verlo grande.

Explicar: fotos y PDF; «Cada soporte queda guardado apenas lo agrega.». **Traer de la carpeta de escaneos** muestra
«Archivos recientes de la carpeta de escaneos», cada uno con **Agregar** (capítulo 15; en la muestra hay dos,
«Escaneo 1.png» y «Escaneo 2.png»). Lo que hay en la carpeta de escaneos lo pueden ver todas las personas del programa.

Figuras: `03-soportes` · recorte del cuadro **Soportes** (`.dialogo.soportes`, `margen = 8`; probado) de un gasto de hoy
(D1 tiene dos con soporte) · (2) **Subir archivo o foto**, **Escanear** y **Traer de la carpeta de escaneos** · (3) el
soporte: recuadro + puntero. El motor sube un archivo con la acción
`{ subir = "{soporte}", en = ".soportes input[x-ref=archivos]" }` (LEEME, 4.4): sin `en`, el primer campo de archivo de
la caja es el del reporte de Certipostal. El motor captura como computador de escritorio: **Tomar foto** no sale.

Atención: quitar un soporte pide confirmación («¿Quitar el soporte «…»?»): deja de verse en el programa y el archivo
queda en la papelera de la carpeta de datos.

#### 3.12 Deshacer, corregir o anular un registro · id `corregir-o-anular` (por escribir, ronda 2)
Para: cajero (día abierto) y administradora · F13 · Datos: hoy (D1) la guía `{guia_anulada}` está anulada
(«Número de guía mal digitado», movimiento `{movimiento_anulado}`) y vuelta a registrar; la venta de la guía
`{guia_cambiada}` tiene el valor cambiado por el cajero (movimiento `{movimiento_cambiado}`).

(Ronda 2) Reglas nuevas que esta sección dice una sola vez (8.3 y 5.4 remiten aquí):
- Abonos: una guía con abonos no se anula ni cambia de valor o de tipo: «Esta guía tiene abonos por $ X. Para
  anularla, anule primero esos pagos.». Anular un pago de créditos devuelve a cada guía lo que ese pago le dio (conserva
  sus otros abonos) y no se restaura. Un pago que reparte entre guías no baja de lo que reparte: «Este pago reparte $ X
  entre sus guías: su valor no puede quedar por debajo de eso. Si está mal, anúlelo.».
- Ronda 1: un crédito o un pago de créditos de un mes con meses cerrados después no se anula ni se cambia: «<Mes> está
  cerrado y su cartera al cierre cambiaría. Para anular este pago, la administradora debe reabrir el mes en
  Informes.» (la frase cambia con lo que se intenta: `app\services\periodos.py`, `frase_cartera_al_cierre`), y el
  cuadro **Editar movimiento** apaga **Anular** y **Restaurar**. Con los datos de muestra no hay un caso así a la mano:
  si no se puede mostrar, va en texto, sin figura [confirmar en la pantalla final].

Pasos (recién hecho):
1. En la línea bajo el registro, haga clic en **Deshacer**, o presione Ctrl+Z fuera de un campo con texto. La venta
   deshecha vuelve al formulario para corregirla.

Pasos (después):
1. En la fila del registro, haga clic en **Ver o corregir** (o, con la fila elegida, presione Enter).
2. En **Editar movimiento**, cambie lo que haga falta y haga clic en **Guardar cambios**.
3. Para anularlo: en la fila, **Anular** (o la tecla Supr); escriba el **Motivo de la anulación** (opcional; ejemplo
   del campo: «Por ejemplo: se registró dos veces») y haga clic en **Sí, anular la guía** (el botón nombra lo que se
   anula).

Explicar:
- Lo anulado no se borra: queda tachado, no suma y se ve quién lo anuló y por qué («Deja de contar en la caja, en las
  cuentas y en los informes. Queda registrado quién lo anuló y por qué, y se puede restaurar.»). El aviso trae
  **Restaurar**.
- Lo que el programa no deja cambiar, y qué hacer:
  - Un crédito ya pagado no cambia de valor ni deja de ser crédito: anule primero el pago.
  - Un pago de crédito no cambia de tipo ni de valor: anúlelo y regístrelo de nuevo.
  - Anular un pago de crédito devuelve sus guías a **Cartera**.
  - La entrega hecha al cerrar la caja no se anula ni se cambia aparte («Esta entrega se registró al cerrar la caja»
    · «Para anularla, reabra la caja de ese día.»): se reabre la caja (3.15).
- En el mismo cuadro, **Historia de este movimiento** muestra quién lo creó y cada cambio.

Figuras: `03-editar` · recorte del cuadro **Editar movimiento** de la venta cuyo valor cambió el cajero hoy (guía
`{guia_cambiada}`) · (2) **Valor** y **Guardar cambios**: recuadro + puntero en el botón · zona: **Historia de este
movimiento**. La anulación: `03-anular` · recorte de «¿Anular …?» con el motivo escrito.

Atención:
- Un pago de crédito anulado y la entrega de un cierre anulada no se pueden restaurar.
- Día cerrado: el cajero no edita ni anula («La caja del … ya está cerrada. Pida a la administradora que la
  reabra.»). La administradora sí, y la caja avisa que el día cambió después del cierre (3.15).
- Mes cerrado: nadie edita ni anula.

#### 3.13 Cerrar la caja
Para: cajero · F02, F05, F12

Explicar cuándo: al final del día, después de la última venta y, si se hace, después de comparar con el reporte de
Certipostal (4.3).

Pasos (contar):
1. Haga clic en **Cerrar caja**, arriba a la derecha. Se abre **Cerrar la caja del …** («Cuente los billetes y las
   monedas que hay en la caja. Enter o la flecha abajo pasan al siguiente.»).
2. En la columna **Cantidad**, escriba cuántos billetes y monedas hay de cada valor; lo suelto, en **Otras monedas o
   sueltos**.
3. Mire el resultado junto a **Contado**: **Cuadra**, **Falta** o **Sobra**, con la diferencia.

Pasos (entregar y cerrar):
4. En **Se entrega al cerrar**, escriba lo que entrega o use **Todo lo contado**, **Dejar $ … de base** o **Nada**.
5. Si entrega algo, elija en **Se entrega a**: **La propietaria, en efectivo** o **Consignación a** una cuenta.
6. Revise **Queda en la caja para mañana**.
7. Si hay diferencia, explíquela en **Observaciones** (el campo dice «explique la diferencia»).
8. Haga clic en **Cerrar caja** o en **Cerrar e imprimir**.

(La guía pide como mucho 7 pasos por lista: aquí van dos listas, la segunda sigue la numeración.)

Explicar:
- Abajo, el cuadro dice cómo va el conteo: «Falta contar $ …», «Cuadra con lo registrado» o «Sobran $ …».
- Qué debe haber en caja (**Debe haber en caja**): la **Base al abrir la caja**, más lo **Recibido en efectivo**, menos
  los **Gastos en efectivo** y las **Entregas en efectivo**, más o menos los **Traslados**.
- El cuadro muestra si la caja se comparó con el reporte de Certipostal («Coincide con el reporte de Certipostal»,
  «2 diferencias con el reporte de Certipostal» o «Sin comparar con el reporte de Certipostal», con **Comparar** o
  **Revisar**). No impide cerrar.
- Si hay diferencia, el programa pregunta antes de cerrar: «¿Cerrar con un faltante de $ …?» («Se contaron $ … y
  debía haber $ …. La diferencia queda en el cierre y en los informes.»).
- Al cerrar: queda la hoja del cierre (firmas «Elaboró» y «Recibido»), lo que queda es la base de mañana y el programa
  guarda una copia de seguridad.

Figuras:
- `03-cierre-conteo` · cuadro de cierre con el conteo a medias (la caja de hoy, sesión del cajero) · (2) primera
  cantidad: recuadro · (3) la diferencia: zona · (4) **Se entrega al cerrar** y sus botones: recuadro ·
  (7) **Observaciones** · (8) **Cerrar e imprimir**: recuadro + puntero.
- `03-cierre-hoja` · recorte de la parte de abajo de la hoja del cierre de ayer (`/imprimir/caja/{ayer}`, carta):
  `{ desplazar = ".doc-firmas" }`, recorte `.doc-firmas` con lo de encima que haga falta, `ancho = 160` (la hoja
  entera no cabe con letra legible, 4.2) · zona: firmas.
- `03-caja-cerrada-cajero` · recorte de la franja (`.banda-interior`, angostada a 760 px con `js`, 4.2; probada) ·
  D2, sesión del cajero en la caja de ayer (`/caja/{ayer}`) · zona: franja «La
  caja del … está cerrada (no es hoy). Para cambiar algo, pida a la administradora que la reabra.».

Atención: después de cerrar, el cajero ya no cambia nada de ese día. Solo la administradora puede reabrirlo (3.15).

(Ronda 2) **Imprimir** la hoja de un día: a 1366 px, en **Más** (o [[Ctrl+P]] a cualquier ancho). El cierre cabe
entero a 1366 × 697 con entrega o sin ella, con **Se entrega a** a la derecha de **Se entrega al cerrar** (R2-02).
Pendiente del redactor desde el 9 de diciembre: la figura de la hoja (`03-cierre-hoja`, $ 265.300) es de otro día que
la del cierre (`03-cierre-conteo`, $ 255.600); mejor la misma caja en las dos.

#### 3.14 Si la caja no cuadra
Para: cajero y administradora · F07

Explicar, como lista de revisión:
- Una guía registrada dos veces (en la lista del día, o el pendiente de guías repetidas).
- Una venta en **Efectivo** que se pagó por Nequi, o al revés.
- Un gasto o una entrega pagados con efectivo que no se registraron.
- La base mal escrita.
- Una guía que falta: la comparación con el reporte de Certipostal la encuentra (4.3).
- Se corrige antes de cerrar. Si ya está cerrada, la administradora la reabre (3.15).
- Las diferencias de todos los días están en la vista **Mes** de la caja (**Diferencias de cuadre**, 10.6). Desde
  $ 5.000 aparecen en Pendientes (el valor se cambia en **Configuración › Avisos y plazos**).

Figuras: ninguna (o `03-cuadre` · recorte de **Cuadre de efectivo** con **Debe haber en caja** como zona).

#### 3.15 Reabrir una caja cerrada · Solo la administradora
Para: administradora

Pasos:
1. Abra la caja de ese día (3.16).
2. Haga clic en **Más**, arriba a la derecha, y luego en **Reabrir la caja** (con 1760 px o más, el botón está a la
   vista).
3. En «¿Reabrir la caja del …?», escriba el **Motivo** (obligatorio; ejemplo del campo: «Por ejemplo: faltó registrar
   un gasto») y haga clic en **Reabrir la caja**.
4. Corrija lo que haga falta.
5. Cierre la caja otra vez (3.13).

Explicar:
- El cuadro lo dice: «Se podrán volver a registrar y cambiar movimientos de ese día. La entrega del cierre se anula y
  la caja se debe cerrar de nuevo.» · «El cuadre anterior queda en el historial de cambios.».
- Si la administradora corrige un día cerrado sin reabrirlo, la caja avisa: «Este día se modificó después del cierre:
  al cerrar debía haber $ …», con **Reabrir y cerrar de nuevo**. La hoja de la caja de ese día lo dice también.
- (Ronda 1, faltaba en el manual) Ese día queda con el estado «Cambió tras el cierre» en la caja y «Cambió» en su
  casilla de la vista **Mes** (con «Cambió tras el cierre» en la leyenda, 10.6); el cuadre de ese cierre dice
  «Cuadró al cerrar», «Faltó al cerrar» o «Sobró al cerrar». Lo mismo si cambió la base de ese día.

Figuras: `03-reabrir` · recorte de los botones de arriba (`.encabezado-acciones`, `ancho = 104`) · D2, sesión de la
administradora en la caja de ayer (`/caja/{ayer}`) · (2) **Reabrir la caja** en el menú **Más** abierto
(`#caja-acciones-boton`, luego `#caja-acciones-menu button >> Reabrir la caja`): recuadro + puntero. La franja del día cerrado
(«La caja del … está cerrada (no es hoy). Lo que registre o corrija queda como cambio después del cierre.») va en
el texto o en otra figura (`.banda-interior`, angostada a 760 px con `js`): con el botón no cabe con letra legible.
`03-reabrir-motivo` · recorte de la pregunta con el motivo escrito · (3) **Motivo** y **Reabrir la caja**. El día
que D2 reabrió y volvió a cerrar (`{dia_reabierto}`) muestra el resultado en el historial (14.4).

Atención: la entrega anulada al reabrir no se puede restaurar. Con el mes cerrado no se reabren sus días: primero se
reabre el mes (10.7).

#### 3.16 Trabajar en otro día · id `trabajar-en-otro-dia` (por escribir, ronda 2)
Para: cajero y administradora · F07, F16 · Datos: D2 (`{dia_sin_cerrar}`, `{ayer}`, `{anteayer}`). Un día de otro
año, con menos de 1600 px, se titula sin el día de la semana («24 de septiembre de 2025»; R2-10).

Explicar:
- Las flechas junto a la fecha pasan al día anterior y al siguiente (Alt+← y Alt+→); el botón del calendario abre
  **Ir a otro día**: **Fecha** («Escríbala como 28/05/2025 o 280525.»), **Hoy**, **Ayer** e **Ir a ese día**.
- Cuando la caja no está en hoy, una franja lo dice: «Está en la caja del jueves 3 de diciembre (no es hoy).», con
  **Ir a hoy**.
- Si el programa queda abierto pasada la medianoche, avisa «Cambió el día» («La caja pasó a hoy, …. Lo que registre
  queda en el día nuevo.»), con **Volver al …**.
- **Vista de la caja: Día | Mes** cambia a la vista del mes (10.6).
- Los días que todavía no llegan no se abren («El día siguiente todavía no llega»).

Figuras: `03-otro-dia` · dos recortes de la caja de un día sin cerrar (`/caja/{dia_sin_cerrar}`): la franja
(`.banda-interior`, angostada a 760 px con `js`; probada) · zona: franja e **Ir a hoy**; y el título del día
(`.encabezado-titulo`, al lado de los pasos) · (1) flechas y calendario · (2) **Día | Mes**.

### Capítulo 4. Buscar una guía y comparar con el reporte de Certipostal · cajero y administradora · 7 páginas

Funciones: F05, F08. Sección 4.1: escrita en la muestra (`04-buscar-guia`, tema `buscar`). Secciones 4.2 y 4.3: por
escribir, en el mismo archivo; rótulos copiados de la pantalla final.

#### 4.1 Buscar cualquier cosa con Ctrl+B
Para: todos · Pantalla: cualquiera (barra de arriba) · estable · F08 · escrita en la muestra (tema `buscar`)

Pasos:
1. Haga clic en el buscador o presione Ctrl+B.
2. Escriba una guía (bastan 4 cifras seguidas), un nombre, un valor (15000) o una fecha.
3. Haga clic en el resultado o presione Enter. Con las flechas se marca otro.

Explicar:
- Los resultados salen por grupos: movimientos, clientes con lo que deben, guías del reporte y días («Ir a la caja
  del 14 de julio»). Cada uno abre la pantalla donde está.
- Al pie, **Ver el movimiento en Movimientos** o **Ver los … movimientos** lleva a **Movimientos** con todas las
  fechas. El cajero sin «Movimientos de otros días» encuentra solo lo de hoy y lo que él registró, y no ve ese enlace.
- Esc cierra la lista; otra vez, borra lo escrito.
- Fuera de la caja, la pistola busca la guía: en **Buscar guía**, **Movimientos** y **Cartera**, en esa misma
  pantalla; en las demás, abre el buscador con ese número. En la caja, la pistola registra (3.2).
- Si una guía no aparece: capítulo 17.

Figuras: `buscador-guia` · recorte de la lista con las últimas cifras de una guía · (1) campo: recuadro + tecla
Ctrl+B · (2) lo escrito: cursor de texto · (3) un resultado: recuadro + puntero + tecla Enter.

#### 4.2 Buscar una guía
Para: cajero y administradora · Pantalla: **Buscar guía**

Pasos:
1. Abra **Buscar guía**.
2. Pase la pistola por la guía, o escriba el número y presione Enter.
3. Lea el resultado: si está registrada, a crédito, pagada, anulada o solo en el reporte; el día y la hora en que entró;
   el valor, la forma de pago, el cliente y los datos del reporte de Certipostal.

Explicar:
- El campo dice «Número de guía, código de impresión, remitente, destinatario o cliente»; debajo: «La pistola lee la
  guía aunque el cursor no esté en el campo. Con tres letras o más busca por remitente, destinatario o cliente.».
- Sin buscar nada, la pantalla muestra **Últimas guías registradas** («Haga clic en una para ver qué pasó con ella»).
- El estado sale arriba: «Registrada», «Anulada», «Solo en el reporte: sin registrar en la caja» o «No se encontró»
  («No está en la caja ni en los reportes de Certipostal cargados. Revise el número o busque por el remitente o el
  destinatario.»). Debajo, **En la caja** y **Reporte de Certipostal**.
- Las acciones del resultado: **Registrar en la caja de hoy** (lleva a la caja con la guía puesta), **Registrar el
  pago** (si es un crédito sin pagar), **Ir a la caja de ese día**, **Soportes** y **Editar**.

Figuras: `04-guia-resultado` · recorte de la hoja de la guía angostada con `js` (`.gu`, unos 860 px, 4.2) · D3, una
guía a crédito sin pagar (`/guias?g={guia_credito}`) · (2) campo de
la guía: recuadro · zona: estado · (3) **Registrar el pago**: recuadro + puntero.

(Ronda 2, redactor B, en `04-buscar-guia.toml`, temas `buscar-una-guia`, `comparar-con-el-reporte` y
`resolver-diferencias`):
- PEDIDO-R2-04-manual: **Registrar el pago** abre el cliente en **Cartera** con esa guía ya marcada («Se abre el cliente
  en **Cartera** con esa guía ya marcada (sección @[registrar-el-pago]).»). Un crédito sin cliente abre **Créditos sin
  cliente** con la guía marcada.
- Abonos: un crédito con abonos dice «A crédito, con abonos» y debajo «Abonado $ X en N pagos; saldo $ Y».
  **Registrar el pago** sigue llevando a **Cartera** (allí se recibe el resto o otro abono). Figura posible con la guía
  `{guia_abonada}` de D13 (`/guias?g={guia_abonada}`): «Abonado $ 16.200 en 2 pagos; saldo $ 5.800» [confirmar en la
  pantalla final].
- PEDIDO-R2-10-manual, cambio 5: el botón de la caja es **Comparar con el reporte** a cualquier ancho (comentario de la
  figura `04-reporte-boton` y el paso; volver a sacar la figura: el encabezado mide ahora 421 px).
- Observación de la ronda 2, sin cambio en el programa: al cajero sin «Movimientos de otros días», **Ir a la caja de ese
  día** lo lleva a la caja de hoy con el aviso de la casilla.

#### 4.3 Comparar la caja con el reporte de Certipostal
Para: cajero y administradora [preguntar a la dueña: quién y cuándo] · Pantalla: **Caja del día** · F05

Antes de empezar: descargue de la plataforma de Certipostal el reporte de guías del día (un archivo `report_….csv`), al
final del día y después de la última venta. No lo vuelva a guardar como .csv desde Excel: Excel puede dañar los
números de guía. El programa acepta el .csv tal como se descarga o su copia en Excel (.xlsx).

Pasos:
1. En **Caja del día**, haga clic en **Comparar con el reporte** (a 1366 px se ve **Reporte**; el botón dice al pasar
   el mouse «Comparar la caja del día con el reporte de guías de Certipostal»). Se abre **Comparar con el reporte de
   Certipostal**.
2. Arrastre el archivo al cuadro («Suelte aquí el reporte de Certipostal del …») o haga clic en **Elegir el
   archivo**.
3. Revise arriba **En el reporte**, **En la caja** y la **Diferencia**.
4. En «Están en el reporte y faltan en la caja», marque las que se deben agregar (o **Marcar todas**), elija la forma
   de pago en **Forma de pago de las marcadas** y **Poner a las marcadas** (y el cliente si es crédito), y haga clic en
   **Agregar las marcadas** (Enter).
5. En «Posible error de digitación» (los dos números juntos, con la cifra distinta marcada), haga clic en **Ver** para
   corregir el de la caja, o en **Son guías distintas**. «Están en la caja y no en el reporte» trae **Ver** para cada
   una.
6. En «Con valor distinto», haga clic en **Usar el valor del reporte** si el reporte tiene razón.

Resultado: con todo vacío, «La caja coincide con el reporte». El resultado queda guardado con el día y se ve en el
cierre y en la vista Mes.

Explicar: las guías del reporte quedan guardadas: al leerlas con la pistola se llenan solos el destino y el valor.
Además: «En la caja de otro día» («No cuentan como diferencia: la venta está registrada, en otra fecha.»), «Cobradas
por encima del reporte» (plegada; no cuenta), **Agregar otro reporte** («Un segundo reporte del mismo día se suma al
primero»), **Observación de la comparación** con **Guardar la observación**, y el campo **Buscar o leer una guía**
(la pistola, ahí, busca la guía y marca las que faltan). Con la caja cerrada: «La caja de este día está cerrada.» ·
«Puede comparar y anotar; para agregar o corregir guías, la administradora debe reabrirla.».

Figuras:
- `04-reporte-elegir` · dos recortes: el botón (`.encabezado-acciones`, `ancho = 104`) y el cuadro
  (`.dialogo-reporte`, `margen = 8`; probado) · la caja de un día sin comparar (`/caja/{dia_sin_cerrar}`), sesión de la
  administradora, con el cuadro abierto (`button[title^='Comparar la caja']`) · (1) **Comparar con el reporte**:
  recuadro + puntero · (2) la zona para soltar el archivo y **Elegir el archivo**.
- `04-reporte-listas` · recorte del cuadro de hoy (`.dialogo-reporte`, `margen = 8`; D4, ya comparado), sesión del
  cajero · (4) casillas, forma de pago y
  **Agregar las marcadas**: recuadro + puntero en el botón · (5) **Ver** de «Posible error de digitación» · (6) **Usar
  el valor del reporte**.

Atención: un reporte descargado antes de la última venta muestra guías «en la caja y no en el reporte» que no son
error. Día cerrado: el cajero no agrega guías. Mes cerrado: nadie.

Atención: quitar la comparación de un día borra las guías del reporte cargadas para ese día y su observación; las
ventas de la caja no cambian. El programa lo pregunta antes («¿Quitar la comparación del …?»).

[preguntar a la dueña] ¿Se explica cómo descargar el reporte desde la plataforma de Certipostal? Esa parte no se puede
capturar sin su acceso: tendría que hacerse con ella.

### Capítulo 5. Cartera: cobrar los créditos · cajero y administradora · 11 páginas

Funciones: F04 (y F01 para los créditos sin cliente). Rótulos copiados de la pantalla final (**Cartera**, `/cartera`).

(Ronda 2, redactor B) El archivo escrito (`05-cartera.toml`) tiene seis temas: `ver-quien-debe` (5.1),
`registrar-el-pago` (5.2), `imprimir-el-recibo` (5.5), `estado-de-cuenta` (5.6), `recordatorio-whatsapp` (5.7) y
`creditos-sin-cliente` (5.9). Entran dos temas nuevos después de `registrar-el-pago`: `registrar-un-abono` (5.3) y
`anular-un-pago` (5.4); el recibo del abono va dentro de `imprimir-el-recibo`. Abonos: lo que el programa hace hoy está
en `trabajo\abonos\final.md` (el manual no describe lo que quedó para después: unir como abono en Depurar, abonos desde
la caja del día, columnas Abonado y Saldo en el Excel de Cartera). PEDIDO-R2-06: «Imprimir el recibo» en las líneas 171
y 235 del archivo. Lo que dice «lo que se debe» (la lista, el panel, el estado de cuenta, el recordatorio) va por saldo.

#### 5.1 Ver quién debe
Para: cajero (con «Cartera completa») y administradora · Pantalla: **Cartera**

Explicar:
- Arriba, **Con cliente**, **Sin cliente**, **Vencido** y **Total por cobrar**.
- Por cliente, lo que debe en cada tramo de días: «0 a 30», «31 a 60», «61 a 90» y «Más de 90», y el **Total**. Clic
  en el título de una columna para ordenar. El buscador: «Nombre, documento o teléfono».
- **Solo vencidos (más de 30 días)**: el plazo se cambia en **Configuración › Avisos y plazos** (13.2).
- A la administradora, mientras haya historia importada sin depurar: «La cartera que llegó del Excel todavía no se ha
  depurado: hay pagos que ya aparecen y créditos sin cliente.», con **Depurar** (12.5).
- Sin la casilla **Cartera completa**, el cajero no ve la lista: ve **Buscar al cliente** y «¿Quién le va a pagar?»
  («Escriba arriba el nombre, el documento o el teléfono del cliente: verá lo que debe y podrá registrar el pago.
  También puede leer con la pistola una de las guías que le pagan.»).

Figuras: `05-cartera` · recorte de la lista (`.ca-zona`, a todo el ancho; la franja de cifras es `.ca-cifras`) · D3 ·
zonas: (1) **Con cliente** y **Sin cliente** · (2) columnas de antigüedad ·
(3) **Solo vencidos**: recuadro. Para el cajero sin la casilla: `05-cartera-cajero` · `sesion = "cajero"`,
`permisos_cajero = []` (o sin «cartera») · zona: «¿Quién le va a pagar?».

#### 5.2 Cobrar uno o varios créditos
Para: cajero y administradora

Pasos:
1. Haga clic en el cliente. A la derecha salen sus **Guías pendientes**.
2. Marque las guías que paga. O escriba en **Valor que entrega** el dinero que trae: el programa marca las guías más
   antiguas hasta donde alcance y dice cuánto sobra.
3. En la barra de abajo, elija en **Recibido en** dónde entra el dinero y revise la **Fecha**.
4. Haga clic en **Registrar pago** (o presione Ctrl+Enter) y confirme en «¿Registrar el pago?» (con **Nota
   (opcional)**).
5. Si el cliente quiere recibo, haga clic en **Imprimir el recibo**, en **Pagos recibidos** (5.3).

Explicar: con **Valor que entrega**, debajo sale «Alcanza justo para N guías.» o «Sobran $ X: marque también la guía
siguiente ($ Y) o devuelva ese cambio.»; si no alcanza para la última marcada, es un abono (5.3). La confirmación dice
«¿Registrar el pago de N guías por $ X?» y el aviso, «Pago registrado: N guías por $ X», con **Imprimir el recibo**
(R2-06). Con la pistola, en **Cartera**, se lee la guía que le pagan: el programa abre al cliente y la deja marcada;
**Registrar el pago** de **Buscar guía** hace lo mismo (R2-04). Todo lo que dice «lo que se debe» va por saldo: la
columna **Saldo** y «Debe $ … en N guías» descuentan los abonos.

Figuras: `05-cobrar` · recorte del panel del cliente (`.ca-d`, al lado de los pasos) · D3, `{cliente_credito}` con
12 guías y tres marcadas
(`/cartera?cliente={cliente_credito_id}`) · (2) casillas y **Valor que entrega** · (3) **Recibido en** y **Fecha** ·
(4) **Registrar pago**: recuadro + puntero.

Atención: el pago queda con su fecha: el cajero no puede registrar pagos en un día cerrado, y nadie en un mes cerrado.
Un crédito vendido en un mes cerrado sí se puede cobrar en un mes abierto. Un pago anulado no se restaura.

#### 5.3 Recibir un abono · id `registrar-un-abono` (nueva, ronda 2)
Para: cajero y administradora · Pantalla: **Cartera** (solo aquí: la caja del día no registra abonos, cobra guías
completas; 3.6)

Pasos:
1. Haga clic en el cliente.
2. Escriba en **Valor que entrega** lo que trae. El programa marca las guías más antiguas hasta cubrirlo y, si no
   alcanza para la última, dice **«Abono · queda debiendo $ X»**.
3. Revise **Recibido en** y **Fecha**, haga clic en **Registrar pago** y confirme «¿Registrar un abono de $ X? Queda
   debiendo $ Y.».
4. Sale «Abono registrado: $ X · queda debiendo $ Y», con **Imprimir el recibo** (5.5).

Explicar: un abono es un pago que cubre solo una parte; se aplica a la guía más antigua primero. La guía sigue en la
lista con su **Saldo** y, en la línea de la fecha, «abonado $ X de $ Y». Cuando el saldo llega a 0, la guía queda
pagada. Un valor mayor que lo que deben las guías marcadas no se registra («El valor es mayor que lo que deben las
guías marcadas ($ X). Devuelva el cambio y registre $ X.»). Depurar no une pagos como abono (12.5).

Figuras: `05-abono` · recorte del panel del cliente (`.ca-d`) · D13, `/cartera?cliente={cliente_abonos_id}`; en las
acciones, escribir en **Valor que entrega** un valor que no alcance (por ejemplo 20000 con la primera guía de
$ 5.800 y la segunda de $ 15.000) · (2) **Valor que entrega** · (3) «Abono · queda debiendo». La guía
`{guia_abonada}` ya muestra «abonado $ 16.200 de $ 22.000».

#### 5.4 Anular un pago recibido · id `anular-un-pago` (nueva, ronda 2)
Para: cajero (días abiertos) y administradora (también en un día cerrado de un mes abierto: el servidor solo lo
rechaza al cajero en un día cerrado, y a todos en un mes cerrado; `app\web\cartera.py`, `verificar_dia_abierto`).
**Anular** sale en todos los pagos de **Pagos recibidos**, también en los de días cerrados; al cajero, ahí, el
programa lo rechaza al confirmar (defecto reportado: 9 de diciembre). Qué dice la caja de ese día cerrado después de
anular [confirmar en la pantalla final]: debería quedar «Cambió tras el cierre» (3.15).

Pasos:
1. En el cliente, en **Pagos recibidos**, haga clic en **Anular** del pago.
2. En «¿Anular el pago del <fecha> por $ X?» («Las guías vuelven a deber lo que este pago les dio y el dinero sale de
   la caja.»), haga clic en **Sí, anular el pago**.

Explicar: el pago anulado no se restaura y sale de **Pagos recibidos**; cada guía vuelve a deber lo que ese pago le dio
(conserva sus otros abonos). Desde **Movimientos** es igual (8.3). Una guía con abonos no se anula: «Esta guía tiene
abonos por $ X. Para anularla, anule primero esos pagos.».

Figuras: `05-anular-pago` · recorte de **Pagos recibidos** con la pregunta abierta · D13 (`{cliente_abonos_id}`),
sesión de la administradora · (1) **Anular** · (2) **Sí, anular el pago** (la figura abre la pregunta y no confirma).
Los dos pagos vigentes de D13 son de días cerrados (hace 7 y hace 4 días hábiles); el anulado, del día sin cerrar,
ya no sale en la lista. Si el defecto del botón se corrige y la figura pide un pago de un día abierto, se agrega uno en
`datos_demo.py` (pedido al Taller).

Atención: anular un pago mueve la caja de ese día («el dinero sale de la caja»).

#### 5.5 Imprimir el recibo de pago · id `imprimir-el-recibo`
Explicar: media carta con número, fecha, recibido de, valor en números y en letras («CIENTO OCHENTA Y SEIS MIL PESOS
M/CTE»), guías que paga, forma de pago, saldo que queda y firma. El de un abono dice «Por concepto de Abono a 1 guía
enviada a crédito», cada guía con lo que recibió y, abajo, «Abono. Estas guías debían $ …; con este abono de $ …
queda debiendo $ ….» y «Saldo pendiente al …: $ … en N guías.». Se vuelve a imprimir desde **Pagos recibidos**, en
el cliente (**Imprimir el recibo** o **Ver el recibo**), o desde el pago en **Movimientos**.

Figuras: `05-recibo` · recorte del recibo (`/imprimir/recibo/{recibo_id}`, media carta, `.doc-hoja`, `ancho = 134`;
probado) · zona: valor en letras. `05-recibo-abono` · el de un abono (`/imprimir/recibo/{recibo_abono_id}`, una
guía; `{recibo_abono_dos_id}`, dos guías: la primera pagada y la segunda abonada) · zona: la frase del abono.

#### 5.6 Entregar el estado de cuenta a un cliente · id `estado-de-cuenta`
Pasos:
1. En el cliente, haga clic en **Estado de cuenta**.
2. En **Guías que salen**, elija **Todas las pendientes** o **Solo las vendidas en un período** (**Del**, **Al**), y
   si quiere marque **Incluir los pagos recibidos**.
3. Haga clic en **Imprimir** (Enter), en **Ver** o en **Excel** para enviarlo como archivo. También: **Más opciones ›
   Estado de cuenta en Excel**.

Explicar: lista las guías pendientes (fecha, guía, destino, destinatario, valor, días) con subtotal por mes y total.
Sirve de soporte para la cuenta de cobro.

Figuras: `05-estado-cuenta` · recorte del documento (`/imprimir/estado-cuenta/{cliente_credito_id}`; la hoja carta
entera no cabe con letra legible: `.doc-cabeza` o la tabla, `ancho = 160` a 165) · zona: total a
pagar.

#### 5.7 Copiar el recordatorio para WhatsApp · id `recordatorio-whatsapp`
Pasos:
1. En el cliente, haga clic en **Copiar recordatorio**.
2. En WhatsApp, pegue el texto con Ctrl+V y envíelo.

Explicar: el programa no envía nada; solo deja el texto listo, por ejemplo: «Buen día. Le escribimos de Prontoenvíos. A
la fecha tiene 12 guías pendientes por $ 186.000; la más antigua es del 3 de octubre.». El texto se cambia en
**Configuración › Avisos y plazos** (13.2).

Figuras: ninguna, o `05-recordatorio` · recorte del botón y el aviso de texto copiado.

#### 5.8 Completar el teléfono y el documento del cliente (en el archivo escrito va dentro de otras secciones)
Explicar: en el cliente se escriben ahí mismo (el lápiz de **Teléfono** o **Documento**, y **Guardar**). **Traer del
reporte de Certipostal** los copia de los reportes cargados si el nombre coincide (solo los reportes completos traen
teléfono).

#### 5.9 Asignar el cliente a un crédito sin cliente · id `creditos-sin-cliente` («Cobrar un crédito sin cliente»)
Explicar: van aparte, en **Créditos sin cliente** («Guías vendidas a crédito que llegaron sin el nombre del cliente.
Si le pagan una, márquela y registre el pago.»). La administradora les pone el cliente con **Más opciones › Ponerles
el cliente…** o de a varios en **Depurar la cartera** (12.5).

### Capítulo 6. Clientes · cajero y administradora · 6 páginas

Funciones: F04 (datos del cliente). Rótulos copiados de la pantalla final (**Clientes**, `/clientes`).

(Ronda 2, redactor B, `06-clientes.toml`) Lo que debe cada cliente (la lista, la pestaña **Deben**, su ficha y el
buscador de clientes) va por saldo: descuenta los abonos. PEDIDO-R2-05-manual: volver a sacar `06-soportes`; el cuadro
vacío de un cliente dice ahora «Todavía no hay soportes · Agregue el RUT, la cédula, los contratos o cualquier papel
del cliente.» (el texto del tema no cambia). En la ficha de «{cliente_abonos}» (D13) se ve una deuda con abonos, si
hace falta una figura.

#### 6.1 Encontrar un cliente y ver su ficha
Pasos:
1. Abra **Clientes**.
2. Escriba parte del nombre en el buscador («Nombre, documento, teléfono o guía»). Las pestañas **Todos**, **Deben**
   y **Sin teléfono** filtran la lista.
3. Haga clic en el cliente: se ven **Datos**, **Cartera** (lo que debe, con **Ver en Cartera**), **Movimientos** (con
   **Ver todos**) y **Soportes**.

Figuras: `06-clientes` · recorte del panel del cliente (`.cl-d`, al lado; el buscador de la lista, `.cl-buscar`, en
otro recorte o en el texto) · D3 con el cliente abierto (`/clientes?id={cliente_credito_id}`) · (2) buscador ·
zona: **Cartera** · zona: **Soportes**.

#### 6.2 Crear o corregir un cliente
Explicar: **Nuevo cliente** abre el cuadro con **Nombre**, **Tipo** (Cliente, Proveedor, Empleado, Otro), **Cédula o
NIT**, **Teléfono**, **Correo**, **Dirección** y **Notas** (ejemplo: «Por ejemplo: paga los viernes por Nequi»). Para
corregir: **Editar datos**, abajo en el cliente. Al vender a crédito con un nombre nuevo, el cliente se crea solo
(3.5). La lista incluye a los empleados («Raúl Galeano · Empleado» en la muestra).

#### 6.3 Unir clientes repetidos · Solo la administradora
Pasos:
1. En **Clientes**, haga clic en **Posibles repetidos** (arriba; con el número de grupos).
2. En cada grupo, elija el nombre que se conserva.
3. Haga clic en **Unificar**, revise lo que dice la pregunta y confirme. Desde un cliente: **Más › Unificar con otro
   nombre…**.

Explicar: «Elija el nombre que se conserva y unifique: los movimientos, lo que debe y los soportes de los demás pasan
a ese nombre…». **No son el mismo** saca un grupo de la lista.

Figuras: `06-unificar` · recorte de **Posibles repetidos** con «{cliente_repetido}» escrito de tres formas (D7) ·
(2) el nombre que se conserva · (3) **Unificar**: recuadro + puntero.

Atención: «¿Unificar en «…»?» lo dice: los otros nombres se eliminan; «No se puede deshacer.».

#### 6.4 Guardar los documentos del cliente o eliminar un cliente sin movimientos
Explicar: los documentos del cliente se guardan en **Soportes** del cliente («RUT, cédula, contratos o cualquier papel
del cliente: se guardan aquí.»). Solo la administradora borra un cliente, con **Más › Borrar cliente…**, y solo si no
tiene movimientos ni soportes («Solo se borra un cliente sin movimientos ni soportes. Si está repetido,
unifíquelo.»).

Atención: «¿Borrar a «…»?» · «No se puede deshacer. Si vuelve a venderle, el cliente se crea otra vez.».

### Capítulo 7. Inicio y pendientes · administradora · 5 páginas

Funciones: F03, F06 (bloque de puesta en marcha), F15. Rótulos copiados de la pantalla final (**Inicio**, `/`).

(Ronda 2, redactor B, `07-inicio.toml`) Las cifras de cartera de Inicio (lo sin pagar del mes, la cartera total, los
tramos, **Clientes que más deben** y la línea de Pendientes de la cartera vencida) van por saldo: descuentan los
abonos. No cambia ningún rótulo. Siguen pendientes del 9 de diciembre (R5): la figura del Inicio del cajero
(`07-inicio-cajero`) y la de las tres listas del final de Inicio.

#### 7.1 Leer el Inicio
Para: administradora; el cajero con «Informes y utilidad» ve el mismo Inicio sin la puesta en marcha y con sus
pendientes; sin esa casilla, entra directo a la caja (1.2).

Explicar, de arriba abajo:
- Arriba: «Cifras al …», **Actualizar** e **Imprimir el informe del mes** (Ctrl+P).
- **Hoy**: **Buscar guía**, **Registrar un pago de crédito** y el botón de la caja («Abrir la caja de hoy», «Seguir
  en la caja», «Cerrar caja» o «Ver la caja»); las cifras **Vendido**, **De contado**, **A crédito**, **Pagos de
  créditos**, **Gastos**, **Entregas** y **Efectivo esperado**.
- **Pendientes** (7.2).
- **Este mes** (en la pantalla, el nombre del mes «hasta hoy»): el mes frente al anterior, con **Informe del mes**.
- **Puesta en marcha** (solo la administradora, 7.3).
- **Vendido y gastos por día**, con **Ver como tabla**.
- **Saldos de las cuentas** (con **Total en las cuentas**), **Clientes que más deben** (con **Créditos sin cliente**
  aparte) y **Gastos del mes**.

Figuras:
- `07-inicio` · recortes de Inicio: la franja de arriba (`.inicio-hojas > section.hoja`, angostada con `js`) y las dos
  columnas (`.inicio-hojas .columnas > section`, de 462 y 646 px) · D1, D2, D8 · zonas: (1) **Hoy** y su botón · (2)
  **Pendientes** · (3) el mes · (4) **Saldos de las cuentas**.
- `07-inicio-cajero` · recorte · sesión del cajero con todas las casillas (D10) · zona: **Hoy** y sus dos pendientes.

#### 7.2 Ver lo que falta por hacer
Explicar: una línea por asunto, con su detalle y un botón que lleva a resolverlo. Cada línea desaparece sola cuando se
resuelve; no hay nada que marcar. Arriba dice cuántos hay («9 por hacer»); se ven seis y el resto con **Ver los otros
N pendientes**. Sin nada: «Todo al día.» · «No hay nada pendiente.».

| Línea (como la dice el programa) | Botón | Quién la ve | Se resuelve en |
|---|---|---|---|
| «Cerrar la caja del jueves 3 de diciembre» | **Cerrar** | todos | 3.13 |
| «Revisar la guía …: está registrada 2 veces» | **Ver** | administradora | 3.7 |
| «Revisar el cuadre del …» («Faltaron $ … en la caja.») | **Ver cuadre** | administradora | 3.14 y 10.6 |
| «Comparar 3 cajas con el reporte de Certipostal» | **Comparar** | administradora; el cajero con «Movimientos de otros días» | 4.3 |
| «Depurar la cartera importada» | **Depurar** | administradora | 12.5 |
| «Cobrar a 6 clientes con créditos de más de 30 días» | **Ver cartera** | administradora | 5.1 |
| «Energía: atrasado 2 días» · «Internet y teléfono: vence en 3 días» | **Ver gastos fijos** | administradora | 13.6 |
| «Adjuntar el soporte de 4 gastos» | **Ver gastos** | todos | 3.11 |
| «Clasificar 14 gastos de este mes» | **Clasificar** | administradora | 8.4 |
| «Hacer una copia de seguridad» · «Hace 9 días no se guarda una copia fuera de este computador» | **Copiar ahora** | administradora | 14.1 y 14.2 |
| «Poner el saldo inicial de Nequi 2» | **Poner saldo** | administradora | 9.3 |
| «Verificar el saldo de Banco Caja Social» | **Verificar** | administradora | 9.4 |

Figuras: `07-pendientes` · recorte del bloque con D1, D2, D8 y D9 · (1) una línea con su botón: recuadro + puntero.

#### 7.3 Seguir la puesta en marcha desde Inicio
Explicar en dos líneas que, mientras falte algo de la instalación, la administradora ve el bloque **Puesta en marcha**
(«N de 7 pasos hechos», con **Ocultar**; se vuelve a abrir desde **Ayuda**) y remitir a 11.5.

### Capítulo 8. Movimientos y clasificar gastos · administradora · 7 páginas

Funciones: F08, F09, F12, F13. Para el cajero, solo con la casilla «Movimientos de otros días»; sin ella no tiene
esta pantalla (no está en su menú y la dirección lo lleva a **Caja del día** con el aviso «No tiene permiso para ver
los movimientos de otros días»). Rótulos copiados de la pantalla final (**Movimientos**, `/movimientos`).

#### 8.1 Encontrar movimientos
Pasos:
1. Abra **Movimientos**.
2. Elija el período (**Este mes** y los rangos rápidos, o **Del** y **Al**) y, si hace falta, la cuenta, la categoría
   o los anulados (**Sin anulados**, **Con los anulados**, **Solo anulados**). **Más filtros**: **Soportes** y **Valor
   desde**.
3. Elija la pestaña: **Todos**, **Ingresos**, **Gastos**, **Entregas**, **Créditos** o **Traslados**.
4. Para buscar un texto, escríbalo en el buscador («Guía, cliente, detalle o valor»); para buscarlo en todas las
   fechas, haga clic en **Buscar en todas las fechas**.

Explicar: totales de todo lo filtrado al pie; columnas Fecha, Tipo, Guía y detalle, Cliente o tercero, Categoría,
Cuenta y Valor; el filtro de un cliente se quita con su X («Quitar este filtro»); **Quitar filtros** vuelve a lo de
siempre.

Figuras: `08-movimientos` · recorte de la hoja angostada a 880 px con `js` (`.movimientos.hoja`; probado) · D1 y D2 ·
(2) período · (3) pestañas · (4) buscador · zona: totales.

#### 8.2 Registrar un movimiento que no pasó por la caja
Explicar cuándo: pagos hechos por Nequi o por el banco, ingresos que no entran por la caja.

Pasos:
1. Haga clic en **Nuevo movimiento** o presione Ctrl+G.
2. Elija **Gasto**, **Ingreso** o **Traslado** (el título del cuadro cambia: «Registrar un gasto»…).
3. Llene **Fecha**, **Valor**, la cuenta (**Pagado con**, **Recibido en** o **Entra a**) y **En qué se gastó**; si
   quiere, **Pagado a**, **Guía**, **Factura o recibo N.º** y **Foto del recibo** («Elegir la foto o el PDF»; «También
   puede pegarla (Ctrl+V) o soltarla aquí.»).
4. Haga clic en **Registrar el gasto** (Enter) o en **Registrar y otro**.

Figuras: ninguna, o `08-nuevo` · recorte del cuadro.

#### 8.3 Corregir o anular un movimiento, y ver su historia
Explicar: el mismo cuadro **Editar movimiento** de la caja (3.12), con las mismas reglas; en la fila, **Abrir el
movimiento** (Enter). **Historia de este movimiento**: quién lo creó y cada cambio, con fecha y hora.

Figuras: `08-historia` · recorte del cuadro con la historia (D12: la venta de `{guia_cambiada}`, o la anulada
`{guia_anulada}` con **Con los anulados**) · zona: historia.

Atención: mes cerrado: nadie crea, cambia ni anula movimientos de ese mes.

(Ronda 2, redactor B, tema `historia-de-un-movimiento`) Las reglas nuevas de anular se dicen una vez en 3.12 (tema
`corregir-o-anular`, redactor A): una guía con abonos no se anula («Esta guía tiene abonos por $ X. Para anularla,
anule primero esos pagos.») ni cambia de valor o de tipo; anular un pago de créditos devuelve a cada guía lo que ese
pago le dio y no se restaura; un pago que reparte entre guías no baja de lo que reparte; y (ronda 1) un crédito o un
pago de créditos de un mes con meses cerrados después no se anula («<Mes> está cerrado y su cartera al cierre
cambiaría…») y el cuadro apaga **Anular** y **Restaurar**. Aquí basta una línea que remita. Mientras 3.12 no esté
escrita, la referencia va por el título (apartado 6.3, «Referencias a secciones nuevas»). En **Movimientos** los abonos son pagos
de créditos como los demás (pestaña **Ingresos**, categoría «Pagos de créditos») [confirmar en la pantalla final].

#### 8.4 Clasificar los gastos
Para: administradora · F09

Pasos:
1. En **Movimientos**, haga clic en **Clasificar gastos** (o el botón **Clasificar** del pendiente).
2. Arriba, elija **Fechas** y **Qué gastos** (**Sin clasificar**, **Todos los gastos** o los de una categoría). En
   **Grupos**, elija el primero: gastos con la misma descripción, de mayor a menor valor.
3. Elija la **Categoría** y, si se le pagó a una persona o empresa, escríbala en **Pagado a** y diga qué **Es**
   (**Un proveedor**, **Un empleado** u **Otro**).
4. Para que los próximos gastos iguales se clasifiquen solos, marque **Recordar para los próximos gastos**.
5. Haga clic en **Clasificar** (Ctrl+Enter).

Explicar:
- En **Gastos del grupo** se desmarcan los que no corresponden (**Incluir**). **Dejar para después** salta el grupo.
- Cada grupo dice cuánto del dinero llevan él y los de arriba («Lleva el 80 % del dinero junto con los de arriba»):
  cuando los que quedan son pequeños, se puede parar.
- El aviso trae **Deshacer**, que devuelve el último grupo clasificado.
- Con **Recordar**, si otros gastos ya coinciden con la palabra clave, el programa ofrece **Aplicar también a esos**.

Figuras: `08-clasificar` · recorte de `.cl-grupos-pantalla` angostada con `js` (como Movimientos) o dos recortes, la
lista de grupos y el grupo elegido · D1 con varios grupos (`/movimientos/clasificar`) · (2) grupo · (3) **Categoría**
y **Pagado a** · (4) **Recordar para los próximos gastos** · (5) **Clasificar**: recuadro + puntero.

Atención: solo cambia la categoría y a quién se pagó; nunca el valor, la fecha ni la cuenta. Cambia los informes de
meses pasados (para eso es) y no toca los meses cerrados.

#### 8.5 Imprimir la lista o llevarla a Excel
Explicar: el botón **Exportar** abre dos opciones: **Exportar a Excel** y **Imprimir el listado** (Ctrl+P), los dos
con los filtros puestos y los totales.

### Capítulo 9. Bancos y Nequi · administradora · 7 páginas

Funciones: F06, F11. Para el cajero, con la casilla «Bancos y Nequi» (sin saldos iniciales ni verificar). Rótulos
copiados de la pantalla final (**Bancos y Nequi**, `/cuentas`).

#### 9.1 Ver los movimientos de una cuenta
Explicar: a la izquierda, **Cuentas**: cada cuenta con su saldo («Sin saldo inicial · Configurar», «Sin verificar ·
Verificar» o «Verificado el …: …») y **Total en las cuentas** («Sin contar Nequi 2: no tiene saldo inicial.»). Al
elegir una, su **Extracto**: **Fechas del extracto** (**Del**, **al**), columnas Fecha, Detalle, Categoría, Entra,
Sale y Saldo. En rangos muy largos se ven las últimas filas («Use Excel para verlas todas.»): **Exportar a Excel**.
Los movimientos anteriores a la fecha del saldo inicial no cuentan para el saldo. Arriba: **Saldos iniciales** y
**Configurar las cuentas**.

Figuras: `09-cuenta` · recorte de la lista de cuentas (`section.cu-lista`, al lado) y, si hace falta, otro de la
cabeza del extracto (`.cu-extracto-cabeza`) · D8, Nequi 1 (`/cuentas?cuenta={cuenta_nequi1}`) · (1) cuenta elegida · zona:
**Total en las cuentas** · (2) **Fechas del extracto**.

#### 9.2 Registrar una entrada, una salida, una comisión o un traslado
Pasos:
1. Haga clic en **Registrar movimiento** o presione Ctrl+G.
2. Elija **Entrada**, **Salida**, **GMF o comisión** (no sale en el efectivo) o **Traslado**.
3. Llene el valor, la fecha y el detalle, y haga clic en **Registrar** (Enter).

Explicar: en **GMF o comisión** se elige **GMF 4x1000** o **Comisión bancaria**; con el GMF, el programa calcula el 4
por mil del **Valor de la operación** («Lo que se pagó o se transfirió. El 4 por mil se calcula solo y puede
cambiarlo.»). En **Traslado** se elige **Hacia otra cuenta** o **Desde otra cuenta** y la **Otra cuenta**. La
**Categoría** «La elige el programa».

Figuras: `09-registrar` · recorte del cuadro con las cuatro opciones · (2) opciones · (3) **Registrar**.

#### 9.3 Poner los saldos iniciales
Pasos:
1. Haga clic en **Saldos iniciales**. Se abre «¿Con cuánto empezó el día cada cuenta?».
2. Elija el día desde el que se cuentan los saldos.
3. Escriba con cuánto empezó ese día cada cuenta: el efectivo contado y lo que decían Nequi y el banco antes del primer
   movimiento del día. **Usar $ …** pone lo que propone el programa.
4. Haga clic en **Guardar saldos** (Enter).

Explicar: el cuadro lo dice: «Lo que había antes de cualquier venta, gasto o traslado de ese día: si escribe el saldo
del final del día, lo de ese día se cuenta dos veces. Lo registrado antes de ese día deja de contar para el saldo.» y
«Las cuentas que deje en blanco no cambian.». Para el efectivo, el programa propone lo que quedó en el último cuadre.
Desde ese día, los saldos de **Bancos y Nequi** y de **Inicio** son los verdaderos. El historial sigue completo en los
informes.

Figuras: `09-saldos-iniciales` · recorte del cuadro (`.dialogo`, 640 px) con D8 (`/cuentas?saldos=partida`) · (2) fecha
· (3) un saldo · (4) **Guardar saldos**.

Atención: es el saldo con que EMPEZÓ el día. Si se escribe el de la tarde, las ventas de ese día se cuentan dos
veces. Cambiar un saldo inicial queda en el historial.

#### 9.4 Verificar el saldo con Nequi o con el banco · Solo la administradora
Pasos:
1. En la cuenta, haga clic en **Verificar saldo**.
2. Escriba el **Saldo** que muestra Nequi o el banco y su fecha («Al terminar ese día.»).
3. Lea la comparación: «Según el programa», «Según la cuenta» y «Diferencia».
4. Si hay diferencia, revise **Movimientos** («¿Falta algo por registrar?») y registre lo que falta (traslado,
   comisión o 4 por mil, gasto, entrada).
5. Escriba las **Observaciones** y haga clic en **Guardar verificación** (Enter).

Explicar: junto al saldo queda «Verificado el 5 de diciembre: Nequi tenía $ 14.000 menos» (o «coincide»). Si la
diferencia no se explica, la casilla **Tomar este saldo como nuevo punto de partida** pone el **Nuevo saldo inicial**:
queda en el historial. **Verificaciones anteriores** lista las de antes. Desde 15 días sin verificar, aparece en
Pendientes.

Figuras: `09-verificar` · recorte del cuadro (`.dialogo`, 880 px, `margen = 8`) de Banco Caja Social
(`/cuentas?verificar={cuenta_banco}`) · (2) saldo
real y fecha · zona: comparación · (5) **Guardar verificación**. La verificación de Nequi 1 con −$ 14.000 (D8) se ve
en `09-cuenta`.

#### 9.5 Ajustar el efectivo al último cierre
Explicar: si el saldo del efectivo no coincide con lo que quedó en el último cierre, la pantalla muestra «Según el
último cuadre (…): $ …» y **Ajustar el saldo al último cuadre** («¿Ajustar el saldo de Efectivo (caja) al cuadre del
…?»). Ese botón no crea movimientos: cambia el saldo inicial del efectivo al día siguiente de ese cierre.
[confirmar en la pantalla final: los datos de muestra no tienen el efectivo descuadrado; el aviso no sale en D8].

### Capítulo 10. Informes, calendario y cierre del mes · administradora · 7 páginas

Funciones: F07, F09, F10, F12, F14, F17, F19. Para el cajero, con «Informes y utilidad» (sin cerrar el mes).
Rótulos copiados de la pantalla final (**Informes**, `/informes`; vista **Mes** de la caja, `/caja/mes/…`).

(Ronda 2, redactor B, `10-informes.toml`; el archivo escrito tiene `informe-del-mes`, `imprimir-informe`,
`calendario-del-mes` y `cerrar-el-mes`):
- Abonos: la cartera al cierre de cada mes va por saldo a esa fecha (un abono posterior no cuenta). En la pantalla,
  «de este mes o de antes, por saldo (descontados los abonos)»; en el impreso, la columna de la cartera se llama
  «Saldo»; en el Excel, la hoja «Cartera al cierre» trae VALOR DE LA GUÍA y SALDO, con la nota «Saldo: lo que debían
  ese día, descontados los abonos hechos hasta esa fecha».
- Ronda 1 (faltaba en el manual), en `calendario-del-mes`: un día cerrado que cambió después del cierre (él o su base)
  dice «Cambió» en su casilla, y la leyenda «Cambió tras el cierre»; la caja de ese día dice «Cambió tras el cierre» y
  su cuadre «Cuadró al cerrar», «Faltó al cerrar» o «Sobró al cerrar» (3.15).
- Ronda 1, en `cerrar-el-mes`: con un mes cerrado, un crédito o un pago de créditos de un mes anterior no se registra,
  no se cambia ni se anula si cambiaría la cartera al cierre: «<Mes> está cerrado y su cartera al cierre cambiaría.
  Para …, la administradora debe reabrir el mes en Informes.» Lo mismo en Importar («Cambia un mes cerrado», 12.2).
- R2-12: las cantidades desde 1.000 salen con punto («1.071 créditos»): nada que cambiar.
- Pendientes del 9 de diciembre (R3): `10-comparar`, `10-entregas` y `10-mes-cerrado`, sin figura.

#### 10.1 Leer el informe del mes
Explicar el estado del mes en palabras de oficina:

| Renglón | Qué es |
|---|---|
| Ventas de contado | Lo vendido y cobrado en el momento (efectivo, Nequi, banco). |
| + Pagos de créditos | Lo que pagaron los clientes por créditos de cualquier mes. |
| = Total ingresos | El dinero que entró. |
| − Gastos | Gastos del negocio. No incluye las entregas. |
| = Utilidad | Ingresos menos gastos. |
| − Entregas a la propietaria | Dinero entregado a la propietaria. |
| = Queda | Utilidad menos entregas. |
| Vendido a crédito (aparte) | Lo que se fió en el mes; todavía no es dinero. |

Y además, en este orden: **Gastos por categoría** (sin las entregas; cada una lleva a **Movimientos** con ese mes),
**Día por día** con el acumulado del mes, **Ventas por categoría**, **Por cuenta**, **Cartera a hoy** y **Gastos fijos**
del mes; comparaciones en texto («+12 % frente a abril»). Pestañas: **Mes**, **Año**, **Comparar**, **Pagos por
persona** y **Comprobantes**; flechas o Alt+← y Alt+→ para cambiar de mes.

Figuras: `10-informe-mes` · recortes de las dos columnas del mes (`#panel-mes .columnas-7-5 > div`, de 646 y 462 px)
y de los botones de arriba (recorte automático alrededor de **Imprimir** y **Excel del mes**) · D1, D2, D9
(`/informes`) · zonas: (1) **Estado del mes** · (2) utilidad y
queda · (3) **Imprimir** y **Excel del mes**: recuadro.

#### 10.2 Ver el año
Explicar: un renglón por mes; los meses sin datos con «—»; clic en un mes abre su informe.

#### 10.3 Comparar meses
Explicar: **Comparar** pone lado a lado Este mes, Mes anterior, Mismo mes del año pasado y Promedio de los últimos
seis meses (vendido, recibido, gastos, entregas, utilidad, guías, valor promedio por guía, días trabajados, venta por
día, parte a crédito, cartera al cierre). El mes en curso se compara con los mismos días trabajados. Los meses
incompletos se rotulan. Debajo: por día de la semana, por forma de pago y acumulado del año.

Figuras: `10-comparar` · recorte de la tabla · zona: columnas.

#### 10.4 Ver los pagos por persona y el consecutivo de comprobantes
Explicar: **Pagos por persona**: cuánto se le pagó a cada persona o empresa en el mes o el año (sale de **Pagado a**,
3.8 y 8.4). **Comprobantes**: el consecutivo del mes de los comprobantes de gastos y entregas (y, con **Recibos**, el
de los recibos de pago), con los saltos y los repetidos señalados.

#### 10.5 Imprimir el informe, llevarlo a Excel y sacar la relación de entregas
Explicar: **Imprimir** (Ctrl+P) saca el informe del mes (estado del mes, día por día, categorías, cuentas, cartera,
firmas); **Excel del mes** y **Excel del año** descargan las cifras; en **Más**, **Relación de entregas a la
propietaria** de un período, con total y firma de recibido. Lo que se descarga avisa «Archivo descargado».

Figuras: `10-entregas` · recorte de la parte de abajo del documento (`/imprimir/entregas`, `.doc-recibi`, con
`desplazar` si hace falta, `ancho = 175`) · zona: firma de recibido.

#### 10.6 Revisar el calendario del mes y las diferencias de cuadre
Para: administradora (y cajero) · Pantalla: **Caja del día**, vista **Mes** (`/caja/mes/{mes_actual}`)

Pasos:
1. En **Caja del día**, haga clic en **Mes** (en **Vista de la caja**).
2. Mire cada día del calendario: su estado («Cerrada», «Abierta» o «Importada»), lo vendido y la diferencia del
   cuadre si la hubo.
3. Haga clic en un día para abrir su caja.

Explicar: arriba, las cifras del mes (**Vendido**, **A crédito**, **Pagos de créditos**, **Gastos** sin las entregas,
**Entregas** y **Cuadre del mes**: «1 de 4 cajas con diferencia»). Debajo del calendario: **Por hacer en …** (con
**Abrir**, **Revisar** o **Comparar**), **Diferencias de cuadre** (día, debía haber, contado, diferencia, quién
cerró, observación), **Por cajero** y **Reporte de Certipostal**. Flechas para cambiar de mes.

Figuras: `10-mes` · recorte de la vista Mes angostada con `js` (`.mes`, unos 880 px, 4.2); **Mes** está en el título
(`.encabezado-titulo`) · D2 · (1) **Mes**: recuadro + puntero · (2) un día con diferencia: zona · zona:
**Diferencias de cuadre**.

#### 10.7 Cerrar el mes · Solo la administradora
Pasos:
1. En **Informes**, abra el mes (el anterior, terminado y sin cerrar en D5) y haga clic en **Cerrar el mes**.
2. Lea la revisión: cajas sin cerrar, gastos sin clasificar, gastos altos sin soporte, cuentas sin verificar y cartera
   al último día.
3. Si quiere, escriba una observación (por ejemplo, «revisado con el contador») y haga clic en **Cerrar el mes**.

Explicar:
- Con el mes cerrado, nadie crea, cambia ni anula movimientos con fecha de ese mes, ni cierra o reabre sus días, ni
  importa sobre él. Las pantallas lo dicen: «Octubre de 2026 está cerrado desde el 7 de diciembre. Para cambiarlo, la
  administradora debe reabrir el mes en Informes.».
- **Reabrir el mes**, en la banda de ese mes, pide un motivo y queda en el historial.
- Un crédito de un mes cerrado se puede cobrar en un mes abierto.

Figuras:
- `10-cerrar-mes` · recorte de la revisión del mes anterior
  (`/informes?anio={mes_sin_cerrar_anio}&mes={mes_sin_cerrar_numero}`) · zona: lista de revisión · (3) **Cerrar el
  mes**: recuadro + puntero.
- `10-mes-cerrado` · recorte de la banda del mes antepasado
  (`/informes?anio={mes_cerrado_anio}&mes={mes_cerrado_numero}`) con **Reabrir el mes**.

#### 10.8 Guardar la carpeta del mes para el contador
Explicar: **Más › Guardar la carpeta del mes** descarga en un solo archivo comprimido el informe del mes, los
movimientos en Excel, la cartera al cierre y los soportes del mes, listo para entregar o guardar en una memoria USB.
Al cerrar el mes, el aviso trae **Guardar la carpeta**. El archivo queda donde Edge guarda las descargas (la carpeta
Descargas) [confirmar en la pantalla final: si la ventana pregunta dónde guardarlo; es del navegador].

### Capítulo 11. Instalar, la primera vez y la puesta en marcha · administradora · 13 páginas

Funciones: F02, F06 y el instalador (`docs\INSTALADOR.md`, `planes\instalador-spec.md`). Rótulos copiados de la
pantalla final (primer uso, `/primer-uso`; bloque «Puesta en marcha» de **Inicio**) y de la ventana **Instalar
Contabilidad** (sus rótulos pueden cambiar un poco en su última ronda de pruebas: quien arma los compara al final).
Ronda 2: tres secciones nuevas del instalador; las de antes se corren (11.1 pasa a 11.3, etc.; sus id no cambian).
Título del capítulo: si se cambia en `11-primera-vez.toml`, el índice lo toma solo.

#### 11.1 Instalar Contabilidad en el computador principal · id `instalar-principal` (nueva, ronda 2)
Para: quien instala (la administradora o quien le ayude) · Ventana: **Instalar Contabilidad**

Pasos:
1. Lleve la carpeta «Instalador de Contabilidad» (memoria USB o carpeta compartida) y haga doble clic en **Instalar
   Contabilidad**. No pide permisos de administrador.
2. En «Elija cómo se usará este computador.», elija **Computador principal** y haga clic en **Siguiente**.
3. En **Cajas de la oficina**, deje marcada **Las cajas de la oficina se conectarán a este computador** si hay cajas
   (viene marcada); la pantalla dice **Este computador** y **Red de la oficina**. Sin cajas, desmárquela.
4. Revise en **Confirmar** y haga clic en **Instalar**.
5. Con cajas, Windows pide permiso una sola vez: haga clic en **Sí** (si la cuenta no es de administrador, Windows pide
   el usuario y la contraseña de un administrador del computador).
6. Al final, **Abrir Contabilidad** o **Cerrar**.

Explicar: se instala para la persona que tiene la sesión abierta; quedan los accesos directos «Contabilidad» del
Escritorio y del menú Inicio. Con el permiso, la red pública pasa a privada («La red «…» está como pública, y así
Windows no deja entrar a otros computadores. Con el permiso pasa a privada, como corresponde a la red de la
oficina.»). Si Windows no da el permiso, Contabilidad queda solo para este computador y la pantalla final dice cómo
darlo después (11.6). El instalador no mueve datos: si la contabilidad ya se lleva en otra copia, la primera vez elija
«Ya tengo una copia de seguridad» (11.4) o copie su carpeta `datos` antes de abrir (`docs\INSTALADOR.md`, 2).

Figuras (motor, `programa = "instalador"`, LEEME 4.7; probadas el 9 de diciembre):
- `11-instalar-uso` · la ventana con **Computador principal** marcado · (1) **Computador principal** (selector
  `section[data-pantalla=uso] label.opcion:has(input[value=principal])`) · (2) **Siguiente**
  (`section[data-pantalla=uso] .btn-primario`).
- `11-instalar-cajas` · **Cajas de la oficina** con la casilla marcada: «Este computador: CONTABILIDAD-1
  (192.168.1.20)», «Red de la oficina: Prontoenvios (pública)» y el aviso del permiso.
- `11-instalar-confirmar` (en lugar de `11-instalar-copiando`, que repetía la pantalla de avance de
  `11-instalar-permiso`) · **Todo listo para instalar** con las cajas marcadas · (7) **Instalar**.
- `11-instalar-permiso` · `pausar = "permiso"`: «Esperando el permiso de Windows…» con el aviso «Windows le pedirá
  permiso… Haga clic en Sí.» (el cuadro de Windows no se captura).
- `11-instalar-listo` · «Contabilidad quedó instalada», «Las cajas ya pueden conectarse a este computador», **Abrir
  Contabilidad** y **Cerrar**.
- `11-instalar-sin-permiso` · `permiso = "no"` (probado en el motor el 9 de diciembre): el aviso de la pantalla final.

Hecho en la ronda 2 (redactor C): la sección tiene seis figuras y ocupa unas cuatro páginas, con el subtítulo «Dar el
permiso para las cajas y terminar» (excepción anotada en la guía de redacción, 3). Los números de las figuras siguen
los pasos (3 a 10).

#### 11.2 Instalar una caja · id `instalar-caja` (nueva, ronda 2)
Para: quien instala · Ventana: **Instalar Contabilidad**, en el computador de la caja

Pasos:
1. Con el computador principal encendido y con Contabilidad abierta, abra **Instalar Contabilidad** en el de la caja.
2. Elija **Caja** y haga clic en **Siguiente**. El instalador busca solo el computador principal («Buscando el
   computador principal…»).
3. Si aparece en **En la red de la oficina**, queda elegido. Si no («No se encontró el computador principal.»), revise
   lo que dice el aviso, haga clic en **Buscar otra vez** o escriba en **Nombre o dirección del computador principal**
   su nombre o su dirección (por ejemplo, CONTABILIDAD-1 o 192.168.1.20) y haga clic en **Probar**.
4. Haga clic en **Siguiente**, revise y haga clic en **Instalar**.

Explicar: la caja no guarda datos propios: trabaja con la contabilidad del principal por la red. Si el principal no
responde se puede instalar igual: la caja lo buscará cada vez que se abra. Las personas de caja entran con su propio
usuario (13.5). Instale primero el computador principal.

Figuras: `11-caja-encontrado` · `equipo = "caja"` · **Computador principal** con CONTABILIDAD-1 elegido · (4) el
computador encontrado (`section[data-pantalla=caja] fieldset.opciones label.opcion`) · (5) **Siguiente**.
`11-caja-sin-principal` · `equipo = "caja"`, `red = "sin-principal"`, en su propia lista de pasos (1 a 4) · el aviso
«No se encontró el computador principal.» con lo que hay que revisar · (2) **Buscar otra vez** · (3) **Nombre o
dirección del computador principal** (`#texto-principal`) · (4) **Probar**. (Hecho en la ronda 2.)

#### 11.3 Preparar el programa la primera vez
Explicar: tres pasos, una sola vez («Paso 1 de 3 · Se hace una sola vez»). Escrita en la muestra (tema
`primera-vez`).

Pasos:
1. **Cree la cuenta de la administradora**: escriba **Nombre completo**, **Usuario** (sin espacios ni tildes),
   **Contraseña** y **Repítala**, y haga clic en **Crear la cuenta y seguir**.
2. **Datos del negocio**: escriba el **Nombre del negocio** y, si los tiene, NIT, teléfono, dirección y ciudad. Haga
   clic en **Guardar y seguir**.
3. **Cuentas y saldos iniciales**: elija la **Fecha de los saldos** y escriba en la columna **Saldo inicial** con
   cuánto empezó el día cada cuenta (si empieza en cero, escriba 0; en blanco queda sin saldo inicial). Haga clic en **Guardar y terminar**.

Explicar:
- Los pasos 2 y 3 tienen **Lo hago después**: se completan luego en **Configuración** y en **Bancos y Nequi**.
- La contraseña: mínimo 8 caracteres; se puede cambiar, pero nadie puede verla (1.3).
- Saldos: con cuánto EMPIEZA el día cada cuenta, antes de la primera venta (9.3).

Figuras: `primera-vez-cuenta` · D0 · campos y **Crear la cuenta y seguir**: recuadro + puntero en el botón.
`primera-vez-saldos` · D0 después del paso 2 · **Fecha de los saldos** · zona: los saldos · **Guardar y terminar**:
recuadro + puntero.

#### 11.4 Empezar con una copia de seguridad
Explicar cuándo: computador nuevo o reinstalado. En el primer paso, debajo de **Crear la cuenta y seguir**, el enlace
**Ya tengo una copia de seguridad** abre «Recupere su copia de seguridad», en tres pasos: «Elegir la copia», «Revisar
lo que trae» y «Recuperar y entrar».
1. Haga clic en **Buscar la copia…** y elija el archivo (empieza por «contabilidad_» y termina en .db, casi siempre en
   la memoria USB, carpeta «Copias de contabilidad»; también sirve el .zip de **Descargar todo**). El cuadro para elegir
   el archivo es de Windows: sin figura.
2. «Revise la copia»: archivo, fecha de la copia, movimientos, negocio, usuarios y soportes. **Recuperar esta copia**
   (o **Elegir otra**).
3. «La copia quedó recuperada»: **Entrar** con el usuario y la contraseña de siempre (los de cuando se hizo la copia).

Sin figura propia: es poco frecuente y las pantallas se parecen a las de 14.3. Si se quiere una, se toma en la fase
de primer uso del motor (programa vacío) con la ruta `/primer-uso/copia`.

#### 11.5 Hacer la puesta en marcha
Explicar: mientras falte algo, la administradora ve en **Inicio** el bloque «Puesta en marcha» con siete pasos. Cada
uno dice si está hecho (el programa lo deduce de los datos) y tiene un botón que lleva al sitio; hecho, el botón dice
**Ver**. Un paso se puede marcar a mano con **Marcar como hecho** (en «Traer los libros de Excel» el botón dice
**Empezar sin historia**). **Ocultar** lo quita de Inicio; se vuelve a abrir desde **Ayuda**.

| Paso (texto de la pantalla) | Botón | Dónde se hace | Sección |
|---|---|---|---|
| Completar los datos del negocio | **Completar** | **Configuración › Datos del negocio** | 13.1 |
| Crear las personas y decidir qué ve el cajero | **Personas** | **Configuración › Usuarios y permisos** | 13.5 |
| Traer los libros de Excel | **Importar** | **Importar Excel** | 12 |
| Depurar la cartera importada | **Depurar** | **Cartera**, depurar (`/cartera/depurar`) | 12.5 |
| Poner los saldos iniciales | **Poner saldos** | **Bancos y Nequi**, saldos iniciales | 9.3 |
| Guardar una copia fuera del computador | **Configurar** | **Configuración › Copias de seguridad** | 14.2 |
| Probar la pistola y el escáner | **Probar** | **Configuración › Escáner, pistola y conteo** | 13.7 y 15 |

Figuras: `11-puesta-en-marcha` · recorte `#puesta-en-marcha` en `/?puesta-en-marcha=1`, angostado a 820 px con
`{ js = "document.getElementById('puesta-en-marcha').style.maxWidth = '820px'" }` y `margen = 10` (probado el 7 de
diciembre; a lo ancho de la pantalla no cabe con letra legible) · con los datos de muestra
quedan hechos «Crear las personas…», «Traer los libros de Excel» y «Guardar una copia fuera del computador» (D11), y
sin hacer «Completar los datos del negocio» (falta el NIT), «Depurar la cartera importada» (D7), «Poner los saldos
iniciales» (Nequi 2, D8) y «Probar la pistola y el escáner» · zona: lista (`.puesta-pasos`) · (1) botón **Probar**:
recuadro + puntero.

#### 11.6 Actualizar, cambiar opciones o desinstalar · id `cambiar-la-instalacion` (nueva, ronda 2)
Para: quien instala · Ventana: **Instalar Contabilidad** con el programa ya instalado («Contabilidad ya está
instalada»)

Explicar, en una tabla de tres filas (rótulos de la pantalla `inicio` del instalador):
- **Actualizar a la versión …**: con el paquete nuevo; cambia solo los archivos del programa: los datos y la
  configuración no se tocan. Si Contabilidad está abierta, el instalador lo dice y ofrece **Cerrar Contabilidad**.
  Actualice primero el computador principal y después las cajas. Con la misma versión, la opción es **Reparar**.
- **Cambiar opciones**: «Pasar de computador principal a caja o al revés, o dar o quitar el permiso para las cajas.»
  (Windows vuelve a pedir permiso).
- **Desinstalar**: «Quita el programa de este computador. Los datos se conservan.»; la pantalla dice en qué carpeta
  quedan. También desde Windows: Configuración › Aplicaciones › Aplicaciones instaladas › Contabilidad ›
  Desinstalar (nombres de Windows).

Figuras: `11-ya-instalada` (ronda 2) · la pantalla «Contabilidad ya está instalada» · (2) las opciones · (3)
**Siguiente**. Provisional: el motor no tiene todavía un «ya instalado» de muestra; la figura instala el principal de
muestra y un `js` comentado lleva la ventana a «inicio», como al abrirse (pedido al Taller: `instalado = true`).
Actualizar, Cambiar opciones y Desinstalar se revisaron en el código del instalador, no de punta a punta en el motor.
No describir más de lo que dice `docs\INSTALADOR.md`, 3 y 4.

### Capítulo 12. Importar los libros de Excel y depurar la cartera · administradora · 9 páginas

Funciones: F01, F06. Rótulos copiados de la pantalla final (**Importar Excel**, `/importar`; depurar,
`/cartera/depurar`). Solo la administradora ve **Importar Excel**.

(Ronda 2, redactor C, `12-importar.toml`; temas `preparar-los-archivos`, `importar`, `como-se-leen-los-libros`,
`deshacer-una-importacion` y `depurar-la-cartera`):
- PEDIDO-R2-08-manual (líneas 29 y 30): «Nada se duplica, y una importación se puede deshacer mientras no cambie un mes
  cerrado (sección @[deshacer-una-importacion]).».
- PEDIDO-R2-13-manual: con los datos de muestra (los libros de D6 son de hace cinco y seis meses y D5 tiene cerrado el
  mes antepasado), las dos hojas con crédito de la caja diaria salen «Cambia un mes cerrado», con el aviso del candado
  arriba («2 días (…) no se importarán porque <mes> está cerrado y su cartera al cierre cambiaría. Para importarlos, la
  administradora debe reabrir el mes en Informes.»), y el botón dice **Importar 4 días**. Cambios exactos 1 y 2 del
  pedido (el paso y un párrafo nuevo) y volver a sacar `12-revisar`.
- R2-07, corregido en el programa: con una sola hoja dice «1 hoja no indica el año; …» (no «1 hojas»).
- `12-depurar-1` ya se puede sacar: los pares de D7 están en meses abiertos (3 «Para unir»). Desde el 9 de diciembre
  por la tarde el programa ya no pone en este paso los pagos de **Cartera** ni las guías con abonos (antes salía un
  abono de D13 como «Valor distinto»); 12.5 lo dice en una frase.
- Hecho en la ronda 2 (redactor C): R2-08, R2-13 (paso con **Importar 4 días** y su párrafo; `12-revisar` otra vez),
  R2-07 y `12-depurar-1` con la pestaña «Para unir».
- Lo importado no cambia con los abonos; si reemplazar un día borra un pago con abonos, esas guías vuelven a deber eso.

#### 12.1 Preparar los archivos que se van a importar
| Tipo | Archivo | Qué trae |
|---|---|---|
| Caja diaria | `CONTROL CAJA DIARIA….xlsx` (una hoja por día) | Ventas por guía y forma de pago, créditos, gastos y entregas de cada día. |
| Libro mensual | `INGRESOS Y EGRESOS <MES> - <AÑO>.xlsm` | Ventas de contado y gastos por día, bancos y cuentas por cobrar. |
| Reporte de Certipostal | `report_….csv` | Datos de las guías (destino, remitente, destinatario, valor). No crea ventas. |

No se pueden leer: archivos `.xls` (ábralos en Excel y guárdelos como `.xlsx`); libros con contraseña; reportes que se
abrieron y guardaron en Excel (las guías quedan como 6,11084E+11 y se pierden cifras: descargue otra vez el `.csv`). El
programa nunca cambia los archivos de Excel.

#### 12.2 Importar paso a paso
La pantalla tiene a la izquierda tres pasos, **Elegir los archivos**, **Revisar** y **Resultado**, y debajo
**Importaciones hechas**.

Pasos:
1. **Elegir los archivos** («Elija los archivos»): arrastre los archivos a «Suelte aquí los libros de Excel y los
   reportes», o haga clic en **Elegir archivos…** o **Elegir carpeta…** (con la casilla «Con sus subcarpetas»). «Buscar
   en» tiene atajos a Descargas, Documentos y Escritorio. La lista dice de cada archivo si está «Por importar» o «Ya
   importado». Los cuadros para elegir archivos o carpeta son de Windows: sin figura.
2. **Revisar** (botón **Revisar** en la fila del archivo): pestañas «Todas las hojas», «Con avisos» y «No se importan»
   (y «Ventas descartadas» si las hay). Para cambiar la fecha de una hoja, haga clic en ella (**Volver a la fecha del
   libro** la deshace). En el libro mensual: **Mes del libro** y **Año**; en la caja diaria, «Año de las hojas que no lo
   dicen». «Cuenta del programa para cada columna del libro» une cada columna con su cuenta. Si un día cambió en el
   libro después de importarlo: **Dejarlos como están** o **Reemplazar los días que cambiaron**.
3. Haga clic en **Importar N días** (en un reporte, **Importar N guías**). Con varios archivos marcados en la lista,
   **Importar N archivos** abre un cuadro con el orden y el avance; **Detener** para al terminar el archivo que va.
4. **Resultado**: lo que se importó; **Deshacer esta importación**, **Importar otros archivos**.

Explicar: al terminar, «Lo que sigue» ofrece **Ver movimientos** (revisar lo importado), **Fijar saldos** («Fijar
los saldos iniciales»), **Depurar** («Depurar la cartera», si llegaron créditos) y **Ver informes** («Comparar los
totales con el Excel»).

Figuras (`/importar`; los dos libros de D6 están en la carpeta Descargas del perfil de muestra):
- `12-elegir` · recorte del panel (`.imp-panel`, `margen = 10`; probado) · acción
  `{ subir = "{libro_caja}|{libro_mensual}", en = ".imp input[x-ref=archivos]" }` y esperar a que la lista los lea ·
  (1) zona para soltar · (2) **Elegir carpeta…** · zona: la lista con «Por importar».
- `12-revisar` · recorte del panel (`.imp-panel`) · tras `subir`, clic en **Revisar** de la caja diaria · (3) pestaña
  «Con avisos» · zona: la hoja sin el año (fecha deducida) · (4) **Importar N días**: recuadro + puntero. No importar:
  la figura no guarda.

#### 12.3 Entender cómo se leen los libros
Reglas confirmadas con el negocio (pasan del manual viejo, en lenguaje de oficina):
- Caja diaria: cada hoja es un día. EFECTIVO, NEQUI 1, NEQUI 2 y CRÉDITOS son la forma de pago de cada guía; una hoja
  con una sola columna NEQUI se toma como Nequi 1. ENTREGAS es dinero entregado a la propietaria: no es gasto.
- Libro mensual: CONTADOS es venta en efectivo; las transferencias salen de «control bancos» y los créditos de
  «CUENTAS POR COBRAR» (no se repiten en CONTADOS). Los totales de la hoja «ingresos y egresos» solo se comparan, para
  avisar si no cuadran.
- Una hoja de varios días (por ejemplo «3-4») se registra en el primer día.
- Una venta cuya guía ya está registrada con el mismo valor (en el programa o en otra hoja del mismo archivo) no se trae:
  queda en «Ventas descartadas», donde **Traer** la importa si de verdad es otra venta.
- El pago de un crédito escrito como venta otro día, con la misma guía y el mismo valor, NO se une solo al importar: el
  resultado lo avisa y se une en «Depurar la cartera», paso «Pagos que ya aparecen» (12.5).
- Un crédito queda pagado solo cuando se une con su pago o se da por pagado al depurar; los demás quedan en **Cartera**.

#### 12.4 Deshacer una importación
Explicar: en **Importaciones hechas** (pestañas «Todas», «Libros», «Reportes de Certipostal») cada archivo tiene **Ver
movimientos** y **Deshacer**. El cuadro «¿Deshacer esta importación?» dice antes qué se quita: días (con sus fechas),
movimientos, recibido, a crédito, gastos y entregas, y cierres de caja; «Cierres rehechos en Caja · se conservan como
están»; «Soportes adjuntos · quedan como soportes de su día». Si se anulan pagos registrados en Cartera, lo avisa. El
archivo no se borra: se puede importar de nuevo. Lo de un mes cerrado no se deshace (el cuadro lo dice y el botón
queda apagado). Un reporte de Certipostal deshecho deja las guías en el catálogo.

Reemplazar: un día que cambió en el libro después de importarlo no se toca si no se marca; con **Reemplazar los días
que cambiaron**, lo del programa se cambia por lo del archivo («Se reemplaza»). Un día con trabajo hecho en el
programa, o que vino de un libro más nuevo, no se reemplaza si no se marca uno por uno.

Atención: deshacer una importación quita los movimientos y los cierres que trajo; no quedan tachados. En el cuadro
viene marcado **Cancelar**: Enter no deshace; hay que hacer clic en **Deshacer la importación**.

Figura opcional: `12-deshacer` · cuadro · `/importar?ver=hechas`, clic en **Deshacer** de la caja diaria importada ·
zona: las cifras · (1) **Deshacer la importación**. Cerrar con Esc; nunca hacer clic en el botón.

#### 12.5 Depurar la cartera importada
Para: administradora · Pantalla: **Cartera**, depurar · F01

Explicar por qué: los libros traen créditos que ya se pagaron y créditos sin cliente; sin depurar, la cartera no es la
deuda real.

Pantalla `/cartera/depurar` (se llega desde **Cartera**, desde «Lo que sigue» de la importación o desde la puesta en
marcha). Cuatro pasos a la izquierda, cada uno con **Siguiente paso**; arriba, «Cartera de hoy» (con cliente y sin
cliente) y **Terminar la depuración**.

Pasos:
1. «Pagos que ya aparecen» (`?paso=1`): créditos del Excel con una venta posterior de la misma guía; esa venta fue su
   pago. Pestañas «Para unir» y «Para revisar» (ventas del mismo día o por un valor distinto: márquelas solo si está
   segura). Haga clic en **Unir N pagos**.
2. «Dar por pagados los antiguos» (`?paso=2`): **Vendidos hasta el** (atajos «Hace un año», «Hace seis meses», «Fin
   del año pasado») y **A quiénes** («Con y sin cliente», «Solo con cliente», «Solo sin cliente»). La vista previa dice
   cuántas guías quedan pagadas, de qué clientes y «La cartera queda en $ …». Haga clic en **Dar por pagadas N guías**.
3. «Créditos sin cliente» (`?paso=3`): marque las guías (una por una, el mes entero o con la pistola), escriba el
   **Cliente** y haga clic en **Asignar N guías**. **Ponerles su remitente** usa el remitente del reporte de
   Certipostal cuando lo hay.
4. «Clientes escritos de varias formas» (`?paso=4`): en cada grupo elija el nombre que se conserva y haga clic en
   **Unificar en «…»**, o en **No son el mismo**.

Al final, **Terminar la depuración**: «Cartera depurada»; Pendientes deja de recordarlo. **Lo hecho** lista cada
cambio con su **Deshacer**.

Figuras: `12-depurar-1` · recorte del paso (`.dep-paso-caja`, `margen = 10`; probado) · D7 · `/cartera/depurar?paso=1` ·
zona: crédito y venta que lo paga · (1) **Unir N pagos**: recuadro + puntero. `12-depurar-2` · recorte del paso
(`.dep-paso-caja`) · D7 · `/cartera/depurar?paso=2` · (2) **Vendidos hasta el** · zona: vista previa por cliente.
`12-depurar-4` (opcional) · `/cartera/depurar?paso=4` · zona: el grupo de «Cooperativa Los Andes» (D7).

Atención: unir pagos cambia el «Vendido» de meses pasados (cada venta unida pasa a ser pago de crédito; lo recibido no
cambia); la pantalla lo advierte. Lo de un mes cerrado no se toca. «Deshacer» en **Lo hecho** deja cada cambio como
estaba; unificar clientes no aparece allí: queda en el historial de cambios.

### Capítulo 13. Configuración · administradora · 12 páginas

Funciones: F03, F04, F09, F10, F12, F15, F16, F19. El cajero solo ve **Mi contraseña** (1.5). Rótulos copiados de la
pantalla final (**Configuración**, `/configuracion/<sección>`).

Entrada: **Configuración** tiene un índice a la izquierda con sus secciones en tres grupos: «El negocio» (**Datos del
negocio**, **Avisos y plazos**, **Cuentas**, **Categorías**, **Gastos fijos**), «Personas» (**Usuarios y permisos**,
**Mi contraseña**) y «Equipo y datos» (**Escáner, pistola y conteo**, **Copias de seguridad**, **Historial de
cambios**). Figura `13-configuracion` · recorte del índice (`nav.config-nav`, al lado de los pasos) ·
`/configuracion/negocio` · zona: índice · (1) una sección: recuadro + puntero.

#### 13.1 Cambiar los datos del negocio
Explicar: **Nombre del negocio** (obligatorio), **NIT**, **Descripción**, **Dirección**, **Ciudad**, **Teléfono**,
**Correo**, **Responsable** y **Pie de los documentos**. Al lado, «Documento de ejemplo» muestra cómo salen en el
encabezado de un cierre de caja. «El nombre y la descripción también salen en la barra de arriba de cada pantalla.»
Abajo: «Hay cambios sin guardar» / «Todo está guardado.», **Descartar los cambios** y **Guardar los datos**.

Figura opcional: `13-negocio` · recorte de la sección (`.config-cuerpo`, `margen = 8`, a todo el ancho) ·
`/configuracion/negocio` · zona: documento de ejemplo · (1) **Guardar los
datos**. (Los datos de muestra dejan el NIT vacío a propósito: lo pide la puesta en marcha, 11.5.)

#### 13.2 Ajustar los avisos y los plazos
Pantalla `/configuracion/avisos`, en tres bloques. Cada renglón trae su explicación debajo. Se guardan todos juntos con
**Guardar los avisos** (o **Descartar los cambios**).

| Bloque | Rótulo | De entrada | Para qué |
|---|---|---|---|
| Lo que revisa Pendientes | **Fecha de inicio de uso** | (vacía: desde el primer registro) | Pendientes revisa la operación desde este día; la historia importada de antes no se revisa. **Quitar la fecha**. |
| | **Avisar gastos sin soporte desde** | $ 100.000 | Un gasto desde este valor sin foto o PDF del recibo aparece en Pendientes. 0 = no avisar. |
| | **Avisar diferencias de caja desde** | $ 5.000 | Un sobrante o faltante del cuadre desde este valor aparece en Pendientes. |
| | **Días para considerar vencido un crédito** | 30 | Se ve como vencido en Cartera (**Solo vencidos**) y en Pendientes. |
| | **Días sin segunda copia antes de avisar** | 7 | Sin copia fuera de este computador, se avisa. 0 = no avisar. |
| | **Días sin verificar saldos antes de avisar** | 15 | Sin comparar el saldo de Nequi o del banco, se avisa. 0 = no avisar. |
| Al registrar en la caja | **Confirmar ventas desde** | $ 200.000 | Una venta desde este valor pide confirmar antes de guardar (un cero de más). |
| | **Confirmar gastos desde** | $ 500.000 | Lo mismo para los gastos. |
| | **Número de comprobante automático** | Sí | El campo Comprobante del gasto propone el número siguiente. |
| Recordatorio de pago | **Texto del recordatorio de pago** | «Buen día. Le escribimos de {negocio}. A la fecha tiene {n_guias} guías pendientes por {valor}; la más antigua es del {fecha_mas_antigua}.» | Lo que **Copiar recordatorio** copia para WhatsApp (5.5). |

Explicar las marcas del recordatorio: debajo del texto, «Poner en el texto:» tiene un botón por marca ({negocio},
{cliente}, {n_guias}, {valor}, {fecha_mas_antigua}); cada una se cambia por el dato de cada cliente. «Así queda, con
datos de ejemplo» muestra el resultado. **Volver al texto de fábrica** lo deja como venía; si el texto queda vacío,
se usa el de fábrica.

Figuras: `13-avisos` · recorte con el recordatorio y su vista previa (`/configuracion/avisos`) · zona: las marcas.

#### 13.3 Crear o cambiar una cuenta
Explicar: la tabla de cuentas (columnas Cuenta, Tipo, Tecla en la caja, Saldo inicial, Saldo hoy, Estado, Acciones;
de entrada: «Efectivo (caja)», «Nequi 1», «Nequi 2» y «Banco Caja Social»). **Agregar cuenta** o **Editar** abren el
cuadro con **Nombre**, **Tipo** (Efectivo · Digital (Nequi y otras) · Banco), **Tecla en la caja** (o «Sin tecla»; las
que ya usa otra cuenta activa no se pueden elegir; al agregar una cuenta, el programa propone la primera libre),
**Orden en las listas** y **Activa**; botón **Agregar la cuenta** o **Guardar la cuenta**. «En la caja, cada cuenta
se elige con su tecla; una cuenta «Sin tecla», con un clic. F4 es siempre Crédito.» Con los datos de fábrica, Banco
Caja Social tiene F5, aquí y en la caja (R2-09). Una cuenta «Sin tecla» se elige en la caja con un clic. La cuenta de la caja no
se puede desactivar. Desactivar una cuenta con saldo pide confirmar («Según el programa, tiene $ …»): **Sí,
desactivarla**. El saldo inicial no se cambia aquí: el botón **Saldos iniciales** lleva a **Bancos y Nequi** (9.3).

Figuras: `13-cuenta` · cuadro · `/configuracion/cuentas`, clic en **Editar** de Nequi 2 · zona: **Tecla en la caja**.

(Ronda 2, redactor C, tema `cuentas` de `13-configuracion.toml`) PEDIDO-R2-09-E, cambios 1, 1b y 2 con sus frases
exactas (**Orden en las listas**; «una cuenta «Sin tecla», con un clic»; «al agregar una cuenta, el programa propone la
primera libre»), y volver a sacar `13-cuenta` (sale «Orden en las listas» con su ayuda de dos renglones). La tecla de
cada cuenta es la guardada: la caja ya no inventa teclas (la del banco, F5, quedó guardada en la base). Hecho en la
ronda 2.

#### 13.4 Cambiar las categorías y sus palabras clave
Explicar: pestañas **Gastos** e **Ingresos**, el buscador «Buscar una categoría o una palabra clave» y **Agregar
categoría** (cuadro «Agregar una categoría»: «Es una categoría de» Gastos o Ingresos, **Nombre**, botón **Agregar la
categoría**). Al hacer clic en una categoría se abre: **Nombre** (con **Guardar el nombre**), **Activa** y **Palabras
clave**. Las palabras clave hacen que el programa elija la categoría solo al registrar o al importar (con * al final
cubre las que empiezan así: «transp*» sirve para transporte y transportes). Las marcadas «del programa» se pueden
renombrar, no desactivar. Quitar una palabra clave (icono de la papelera) trae **Deshacer**. En los gastos, **Ver gastos
anteriores que coinciden** lleva a clasificar esos gastos (8.4). Abajo, «Probar una descripción» dice a qué categoría
iría un texto (**Probar**).

Figuras: `13-categorias` · recorte de una categoría abierta (`/configuracion/categorias`) · zona: palabras clave ·
(1) **Ver gastos anteriores que coinciden**: recuadro + puntero.

#### 13.5 Crear una persona y elegir lo que ve el cajero
Pasos (crear una persona):
1. En **Usuarios y permisos**, haga clic en **Agregar persona**.
2. En «Agregar una persona», escriba **Nombre**, **Usuario** («Con el que entra al programa. Después no se cambia.») y
   **Contraseña** (al menos 6 caracteres para cajero y 8 para administrador; **Mostrar la contraseña**), y elija el
   **Rol**: **Cajero** o **Administrador**.
3. Haga clic en **Agregar la persona**.

Explicar: **Editar** («Editar a …») sirve para cambiar el nombre o el rol, poner una **Contraseña nueva** a quien la
olvidó (vacía, no cambia) y apagar **Puede entrar al programa** a quien ya no trabaja (lo que registró se conserva).
«Cambiar la contraseña de alguien o desactivarlo cierra su sesión en todos los computadores.»

«Lo que puede ver el cajero»: «Se guarda al marcar. Rige desde la próxima pantalla que abra el cajero.» El cajero
siempre puede registrar ventas, gastos y pagos de crédito en la caja, y cerrarla; no cambia días cerrados, no importa
ni configura.

| Casilla | Texto de la pantalla | Apagada |
|---|---|---|
| **Informes y utilidad** | «Informes del mes y del año, con la utilidad del negocio.» | No ve **Informes** ni el mes en **Inicio**; al entrar va a **Caja del día**. |
| **Bancos y Nequi** | «Saldos y movimientos de Nequi y del banco.» | No ve **Bancos y Nequi** ni los saldos en **Inicio**. |
| **Movimientos de otros días** | «Movimientos de días anteriores. Sin esta casilla ve los de hoy y los que registró.» | No ve **Movimientos** en el menú. |
| **Cartera completa** | «La lista completa de lo que deben los clientes. Sin esta casilla igual puede registrar el pago de un cliente que busque.» | En **Cartera** busca al cliente; en **Clientes** no está la vista «Deben». |

Una pantalla que no puede ver, si la abre por otro camino, lo lleva a **Caja del día**. Con todo apagado, el menú del
cajero tiene **Inicio**, **Caja del día**, **Buscar guía**, **Cartera**, **Clientes**, **Configuración** (solo **Mi
contraseña**) y **Ayuda**. Cada cambio de casilla trae **Deshacer**.

Figuras: `13-usuarios` · recorte de la sección (`.config-cuerpo`, `margen = 8`) · D10 · `/configuracion/usuarios` ·
zona: lista de personas · (1) casillas de lo que ve el cajero: recuadro. `13-cajero-sin-permisos` (opcional) · sesión
del cajero con `permisos_cajero = []` · el menú.

#### 13.6 Programar los gastos fijos
Pasos:
1. En **Gastos fijos**, haga clic en **Agregar gasto fijo**. Si el programa encuentra pagos que se repiten en los gastos
   de los dos últimos años, ofrece «Estos pagos se repiten todos los meses» con **Agregarlos** (cuadro «Pagos que se
   repiten»: marque los que quiere agregar).
2. En «Agregar un gasto fijo», escriba **Nombre**, **Día de pago** (del 1 al 31; con 31 vence el último día de cada
   mes), **Valor habitual** («Más o menos. Déjelo en 0 si cambia mucho.»), **Se paga** (cada cuántos meses), **Desde el
   mes de**, y si quiere **Categoría**, **Se paga desde** (la cuenta), **Palabras para reconocer el pago** (separadas por
   coma; con * al final) y **Palabras que lo descartan**.
3. Haga clic en **Agregar el gasto fijo**.

Explicar: la tabla del mes (con **Mes anterior** / **Mes siguiente**) tiene Día, Gasto fijo, Valor habitual, Este mes,
Pagado y Acciones; arriba, «Más o menos, este mes», «Ya pagado», «Por pagar» y «Atrasados». Estados: **Pagado**
(«Reconocido por las palabras» o «Enlazado a mano»), **Por pagar** («Vence hoy», «Vence mañana», «Vence en N días»),
**Atrasado N días** («Venció el día N»), «No toca en <mes>» (los que se pagan cada dos meses) y **Pausado**. Si el pago
se aparta más de 20 % del valor habitual, dice «N % más de lo habitual» y Pendientes avisa. Si el pago no se reconoce
solo, en el cuadro «El pago de «…»» se busca entre los gastos del mes y se hace clic en **Es este pago** («El enlace a
mano gana sobre las palabras»; **Soltar** lo quita).

Figuras: `13-gastos-fijos` · recorte de la sección (`.config-cuerpo`, `margen = 8`) · D9 · `/configuracion/gastos-fijos`
· zona: estados · (1) **Agregar gasto fijo**: recuadro + puntero.

#### 13.7 Preparar el escáner, la pistola y el conteo
Explicar (`/configuracion/escaner`):
- **Carpeta de escaneos**: «El programa toma de ahí las fotos y los PDF para ponerlos como soporte.» **Elegir carpeta…**
  (cuadro de Windows) o escribir la ruta y **Guardar la carpeta**; **Abrir la carpeta**. Si encuentra carpetas de
  escaneos en el computador, las ofrece. Atención: «Lo que haya en la carpeta de escaneos (fotos y PDF) lo pueden ver
  todas las personas del programa. No guarde allí documentos personales.»
- Uso desde otro equipo: si está permitido, dice la dirección para escribir en el navegador de otro computador o un
  celular de la oficina; si no, «El programa solo se usa en este computador: otros equipos y celulares no pueden
  entrar.» (Para permitirlo, quien instaló el programa lo cambia en su configuración.)
- La prueba de la pistola: campo **Lea aquí una guía con la pistola** (15.1).
- El conteo: casillas de **Billetes**, **Monedas** y **Otras** (**Agregar** otra denominación); «Así se cuenta hoy en el
  cierre.»; **Guardar billetes y monedas**.

Figuras: `13-escaner` · recortes de cada parte (la carpeta, en su `section`; la pistola,
`section[aria-labelledby=t-pistola]`, al lado) · `/configuracion/escaner` (con los datos de muestra, la carpeta de
escaneos ya está elegida) · (1) **Carpeta de escaneos** · (2) **Lea aquí una guía con la pistola** · zona: billetes y
monedas.

#### 13.8 Cambiar su contraseña
Remitir a 1.5 (**Configuración › Mi contraseña**: **Contraseña actual**, **Contraseña nueva**, **Repita la contraseña
nueva**, **Mostrar la contraseña**, botón **Cambiar la contraseña**).

### Capítulo 14. Copias de seguridad e historial de cambios · administradora · 7 páginas

Funciones: F02, F13. Rótulos copiados de la pantalla final (**Configuración › Copias de seguridad**,
`/configuracion/copias`; **Historial de cambios**, `/configuracion/historial`).

(Ronda 2, redactor C) Con cajas conectadas, la contabilidad y sus copias están en el computador principal: la caja no
guarda datos propios (`docs\INSTALADOR.md`, 5). La segunda copia (memoria USB) se guarda desde el principal. Una línea
basta, en `copias-de-seguridad`, con referencia a `instalar-caja` (capítulo 11). Desinstalar no borra la carpeta de
datos (11.6).

#### 14.1 Ver cómo están las copias de seguridad
Explicar:
- Con **Copia automática: encendida** (interruptor **Copiar sola**), el programa copia solo al abrirse y al cerrar la
  caja; toma menos de un segundo. Apagarla pide confirmar («¿Apagar la copia automática?», **Sí, apagarla**).
- Abajo a la izquierda, en el menú, se ve «Copia de seguridad» con la fecha y la hora de la última, o «Sin copia de
  seguridad» (con un ícono de alerta si no está al día).
- Arriba, **Copiar ahora** hace una copia en el momento («Copia de seguridad hecha»).
- En **Configuración › Copias de seguridad**: «Última copia: …», «Última copia fuera de este computador: …, en
  <carpeta>» (o «nunca», con **Elegir dónde guardarla**) y «Copia automática: encendida».
- «Copias en este computador»: Fecha, Cómo se hizo, Tamaño, Estado («Completa» o «Dañada») y, en cada una,
  **Descargar** y **Recuperar…**. «Se van depurando solas: quedan todas las de los últimos 2 días, una por día hasta 14
  días, una por semana hasta 6 meses y una por mes después.» **Abrir la carpeta** abre en Windows la carpeta de las
  copias (su ruta se lee al pie, «Carpeta: …»).
- Las copias en el mismo computador no sirven si el computador se daña o se pierde: por eso la segunda copia (14.2).

Figuras: `14-copias` · recorte de la sección (`.config-cuerpo`, `margen = 8`) · D11 · `/configuracion/copias` · zonas:
(1) cómo están las copias · (2) la segunda copia · (3) **Copiar ahora**. Ojo: en la muestra la carpeta «Memoria USB»
está en el mismo disco que los datos y la pantalla lo advierte («Esa carpeta está en el mismo disco que los datos»):
recortar o explicarlo.

#### 14.2 Guardar una segunda copia en una memoria USB
Pasos:
1. Conecte la memoria USB.
2. En «Segunda copia, fuera de este computador», haga clic en **Elegir dónde guardarla…**.
3. En el cuadro de Windows («Elija la memoria USB, el disco externo o la carpeta de OneDrive o Google Drive»), elija la
   memoria y acepte.
4. Lea el aviso («Allí va a quedar toda la contabilidad…»; el programa crea adentro la carpeta «Copias de
   contabilidad») y haga clic en **Sí, guardar allí**. La primera segunda copia se guarda enseguida.

Explicar: desde entonces «Se guarda sola con cada copia, si la memoria está conectada»; se ven «Se guarda en», «Memoria
o disco» (Conectado / No se encuentra) y «Última vez». **Guardar ahora** la guarda en el momento (si falló, **Intentar
de nuevo**); **Abrir la carpeta**, **Cambiar…** y **Dejar de guardarla**. Si pasan 7 días sin guardarla, Pendientes
avisa con **Copiar ahora** (el plazo se cambia en 13.2, enlace **Cambiar el plazo**).

Figuras: `14-carpeta` · sin el cuadro de Windows (no se captura, y el motor solo dibuja el ícono del Escritorio):
recorte de la segunda copia ya elegida en **Copias de seguridad** (`#segunda-copia`), con la ruta recortada u oculta
(es la de la corrida) · zona: la memoria.

Atención: esa memoria lleva toda la contabilidad. Guárdela en un lugar seguro y no la preste.

#### 14.3 Recuperar una copia
Pasos:
1. En «Copias en este computador», haga clic en **Recuperar…** junto a la copia.
2. Lea la comparación, por ejemplo «La copia llega hasta el 5 de marzo con 1.060 movimientos; hoy hay 1.067 hasta el
   6 de marzo: se perderían 7.», el aviso «Se perderían 7 movimientos registrados después de la copia…» y «Lo último
   que se perdería» (los tres últimos cambios, con quién los hizo).
3. Escriba **Su contraseña, para confirmar** y haga clic en **Recuperar esta copia**.

Explicar:
- «Antes de recuperar, el programa guarda una copia de cómo están los datos ahora: si se equivoca, puede deshacerlo.»
  Arriba queda «Se recuperó una copia de seguridad» con **Deshacer la recuperación**.
- Las demás personas que estén usando el programa tendrán que volver a entrar.
- **Recuperar desde un archivo**: **Elegir el archivo…** (cuadro de Windows) para una copia de la memoria USB (el
  archivo `contabilidad_….db` o el `.zip` de **Descargar todo**, 14.5); el cuadro dice además «Está en».

Figuras: `14-recuperar` · cuadro · `/configuracion/copias`, clic en **Recuperar…** de la segunda copia de la lista ·
zona: comparación · (3) contraseña y **Recuperar esta copia**: recuadro + puntero. Cerrar con Esc, sin recuperar.

Atención: lo registrado después de la fecha de la copia se pierde (por eso el programa lo muestra antes). Recuperar es
tarea de la administradora y se hace con nadie más trabajando en el programa.

#### 14.4 Ver quién cambió qué en el historial
Explicar: la tabla «Cambios, del más reciente al más antiguo» (Día, Hora, Persona, Qué pasó, Ir a), con los días
separados. Filtros: **Persona** («Todas las personas», cada persona, «El programa o alguien sin entrar»), **Desde**,
**Hasta**, **Tema** («Todos los temas»…) y **Mostrar** («Todos los cambios» o «Solo cambios delicados»); **Quitar
filtros**. «Cambios delicados: anulaciones; cambios de valor, fecha o cuenta de un movimiento; reaperturas de caja o de
mes; saldos iniciales; cartera depurada; personas, permisos y contraseñas; copias recuperadas; importaciones deshechas y
soportes borrados.» Al final, **Ver más**; arriba, **Exportar a Excel**. **Ir a** lleva al movimiento o al día. El
historial no se puede borrar.

Figuras: `14-historial` · recorte de la sección (`.config-cuerpo`, `margen = 8`) · D12 · `/configuracion/historial` ·
(1) filtros · (2) **Mostrar**: recuadro · zona: un renglón «Cambio delicado». (Los primeros renglones de la muestra son
«Entró al programa» de la preparación: filtrar con **Solo cambios delicados** o recortar.)

#### 14.5 Descargar todos los datos y los soportes
Para: administradora · Pantalla: **Configuración › Copias de seguridad**, «Descargar todo (datos y soportes)»

Explicar: **Descargar todo** guarda en un solo archivo `.zip` toda la contabilidad y las fotos y PDF de los soportes,
para llevarla a otro computador o guardarla aparte. Ese archivo sirve también para **Recuperar desde un archivo**
(14.3) y para empezar en un computador nuevo (11.4). El archivo queda en la carpeta Descargas.

Atención: ese archivo lleva toda la contabilidad. Guárdelo en un lugar seguro.

### Capítulo 15. Pistola y escáner · todos · 4 páginas

Funciones: F06 (paso 7). Fuente principal: manual viejo, capítulo 5, y `interfaz-js.md`. Rótulos copiados de la
pantalla final (**Configuración › Escáner, pistola y conteo**; cuadro **Soportes**).

(Ronda 2, redactor A, `15-pistola-y-escaner.toml`) PEDIDO-R2-10-manual, cambio 6: la figura `15-carpeta-escaneos`
abre **Soportes** del día por el menú **Más** (las tres acciones del pedido) y el texto dice «en **Caja del día**, haga
clic en **Más**, arriba a la derecha, y luego en **Soportes**». Sin ese cambio la figura no sale. Cajas: el escáner y la
carpeta de escaneos son los del computador principal; desde una caja, **Escanear** responde «El escáner se maneja
desde el computador donde está conectado. Desde este equipo, tome una foto del documento o elija el archivo en la
carpeta de escaneos.» (`app\web\admin.py`). R2-01 (la ayuda dice «pase la pistola por la guía»): nada que cambiar.

#### 15.1 Usar la pistola
Explicar:
- Se conecta por USB y funciona como un teclado: no se instala nada.
- Debe enviar Enter (o Tab) al final de cada lectura; casi todas lo hacen de fábrica.
- El programa la reconoce porque escribe muy rápido (menos de 45 milésimas de segundo entre caracteres).
- En la caja: registra, aunque el cursor esté en otro campo (3.2). Fuera de la caja: abre el buscador con la guía
  (4.1). Con un cuadro abierto: suena un error y sale «Se leyó un código con un cuadro abierto».
- Probarla (no hay un botón «Probar la pistola»): en **Configuración › Escáner, pistola y conteo**, haga clic en el
  campo **Lea aquí una guía con la pistola** y lea cualquier guía. Debajo salen **Código leído**, **Caracteres**,
  **Rapidez** y **Al final manda**, con uno de estos resultados: «La pistola funciona» (queda hecho el paso «Probar la
  pistola y el escáner» de la puesta en marcha), «Eso parece escrito a mano» (la pistola escribe mucho más rápido),
  «La pistola leyó, pero no terminó con Enter» (hay que configurarla con el código de su manual) o «Todavía no se leyó
  nada».

Figuras: `15-probar-pistola` · recorte de la prueba (`/configuracion/escaner`) con una lectura de muestra · zona:
código leído y rapidez. La lectura se simula con una acción `js` que, en el campo `#cfg-pistola`, pone cada carácter y
dispara su `keydown` seguido, y al final un `keydown` de Enter (el componente mide el tiempo entre teclas). Probado
el 7 de diciembre: sale «La pistola funciona» (la acción completa, en LEEME 4.6); recorte
`section[aria-labelledby=t-pistola]`, al lado de los pasos. Ojo: «La pistola funciona» guarda «pistola probada» y
deja hecho ese paso de la puesta en marcha: esta figura va después de `11-puesta-en-marcha`.

#### 15.2 Usar el escáner de documentos
Explicar:
- En el cuadro **Soportes**, **Escanear** usa el escáner de Windows (WIA), que sirve con casi todos los escáneres e
  impresoras multifuncionales. Debe estar conectado a este computador. Mientras escanea, el botón dice «Escaneando…».
- Un escaneo a la vez: «Ya hay un escaneo en curso. Espere a que termine e intente de nuevo.». Si está ocupado: «El
  escáner está ocupado. Espere a que termine e intente de nuevo.»
- Otra forma: el programa del escáner guarda en una carpeta y se adjunta con **Traer de la carpeta de escaneos**
  («Archivos recientes de la carpeta de escaneos», **Agregar**). La carpeta se elige en 13.7; si no existe: «La carpeta
  de escaneos no existe. Configúrela en Configuración.»
- En otro computador o un celular de la oficina no se escanea: se toma una foto o se elige el archivo en la carpeta de
  escaneos.

Figuras: `15-carpeta-escaneos` (opcional) · recorte del cuadro **Soportes** (`.dialogo.soportes`, `margen = 8`,
`ocultar = [".soportes-ruta"]`: la ruta es la de la corrida; probado) de un gasto de hoy, tras clic en **Traer
de la carpeta de escaneos** · zona: «Escaneo 1.png» y «Escaneo 2.png» con **Agregar**.

### Capítulo 16. Teclas rápidas · todos · 2 páginas

Escrito en la muestra (`contenido\16-teclas.toml`): las teclas de todo el programa, las del buscador y las de los
cuadros, sin figura. Esa tabla es la que vale. Las de cada pantalla van en su capítulo y en **Ayuda › Teclas
rápidas** (`/ayuda/teclas`), de donde se copiaron estas; quedan aquí como lista de partida para quien las escriba:

| Dónde | Tecla | Qué hace (texto de la ayuda) |
|---|---|---|
| Todo el programa | Ctrl+B | Buscar una guía, un cliente o un movimiento. |
| Todo el programa | Ctrl+P | Imprimir el documento de esta pantalla. |
| Todo el programa | Esc | Cerrar el cuadro, el buscador o la ayuda. |
| Todo el programa | F1 | Ayuda de esta pantalla (en la caja, el botón «?»). |
| Todo el programa | Ctrl+S | Fuera de Configuración, avisa «No hace falta guardar»: cada registro queda guardado al momento. |
| Caja del día | F1 a F9 | Forma de pago de la venta (F4 es crédito). Con los datos de fábrica: F1 Efectivo (caja), F2 Nequi 1, F3 Nequi 2, F4 Crédito, F5 Banco Caja Social. |
| Caja del día | Enter | Registrar la venta. |
| Caja del día | Ctrl+Z | Deshacer la venta recién registrada. |
| Caja del día | Ctrl+G | Agregar un gasto del negocio. |
| Caja del día | Ctrl+E | Agregar una entrega a la propietaria o un traslado. |
| Caja del día | Ctrl+F | Buscar en la caja del día. |
| Caja del día | Alt+← / Alt+→ | Día anterior o siguiente. |
| Buscar guía | F2 | Escribir otra guía. |
| Movimientos | F3 · Ctrl+G · Ctrl+P | Buscar en la lista · Nuevo movimiento · Imprimir el listado. |
| Bancos y Nequi | Ctrl+G | Registrar movimiento. |
| Configuración | Ctrl+S | Guardar los cambios, en las secciones que tienen «Guardar». |
| En los cuadros | Enter · Esc | El botón principal del cuadro · Cerrar el cuadro (si tiene datos escritos, pregunta antes de descartarlos). |

La ayuda muestra a cada quien solo las de las pantallas que puede ver (Movimientos y Bancos y Nequi según las casillas
del cajero; Configuración, solo la administradora).

Explicar: Ctrl+N, Ctrl+T y Ctrl+W son de Edge y no del programa: no se usan. Cerrar la ventana del programa lo
termina (1.1) [confirmar en la pantalla final qué hace cada una en la ventana del programa: no se ve en las capturas].

(Ronda 2, redactor A) Las teclas de todo el programa no cambiaron. Las de la caja siguen igual (Ctrl+P imprime aunque
**Imprimir** esté dentro de **Más**). Las de **Cartera** (F3 busca un cliente; Ctrl+Enter registra el pago de las
guías marcadas, también un abono) están en su ayuda y en el capítulo 5, no en **Ayuda › Teclas rápidas** (defecto
reportado): si el capítulo 16 las nombra, que lo diga como «En **Cartera**».

### Capítulo 17. Problemas frecuentes · todos · 7 páginas

Tabla «Qué pasa · Qué hacer», agrupada: al abrir, al entrar, al buscar, en la caja, pistola y escáner, saldos y
cartera, importar, imprimir. Cada fila remite a su sección («sección @[id]»). Los textos de mensajes se copian de la
pantalla final. Escrito en la muestra (`contenido\17-problemas.toml`) para lo que ya es estable (al abrir, al
entrar, al buscar, al imprimir): esas filas mandan sobre las de esta lista, que queda de partida para las demás.

| Qué pasa | Qué hacer | Sección |
|---|---|---|
| Doble clic en **Contabilidad** y no se ve la ventana | Esperar unos segundos. Si ya estaba abierto, su ventana pasa al frente; si no se ve, buscarla en la barra de tareas. | 1.1 |
| «No se pudo iniciar Contabilidad.» con un detalle | Leer el detalle. Si habla de la base de datos dañada, recuperar la última copia (14.3). Si no, avisar a soporte con el texto. | 1.1, 14.3 |
| «No se puede usar la carpeta de datos…» | La carpeta del programa no se puede modificar: moverla a una carpeta propia o avisar a soporte. | — |
| Se abrió en el navegador con «Contabilidad está abierta en su navegador…» | No se encontró Edge. Trabaje ahí; para cerrar el programa, haga clic en **Aceptar** en ese aviso. | — |
| El cajero olvidó la contraseña | La administradora le pone una nueva. | 13.5 |
| La administradora olvidó la contraseña | Otra cuenta de administrador le pone una nueva; si no hay otra, **¿Olvidó su contraseña?** en **Entrar**. | 1.3 |
| «Usuario o contraseña incorrectos» | Revisar el usuario y escribir otra vez la contraseña; si sale «Las mayúsculas están activadas», Bloq Mayús. | 1.2 |
| «Su sesión terminó» | Escribir la contraseña y **Seguir trabajando**. | 1.6 |
| «La caja de este día está cerrada.» o «La caja del … ya está cerrada. Pida a un administrador que la reabra.» | Solo la administradora corrige o reabre ese día. | 3.15 |
| «… está cerrado desde el …» | El mes está cerrado. La administradora lo reabre si de verdad hace falta. | 10.7 |
| «Esta guía ya se registró el … por …» | Ver qué es: pago de un crédito, otra venta o lectura repetida. | 3.7 |
| La caja no cuadra | Lista de revisión. | 3.14 |
| La pistola escribe la guía pero no pasa al valor | Configurar la pistola para que envíe Enter, o presionar Enter. | 15.1 |
| El buscador no encuentra una guía | Revisar el número en el papel de la guía. Si no se registró en la caja ni viene en un reporte cargado, no aparece. | 4.1 |
| La pistola no registra fuera de la caja | Es lo normal: fuera de la caja busca la guía. | 4.1 |
| «Se leyó un código con un cuadro abierto» | Cerrar el cuadro y leer otra vez. | 15.1 |
| «No se encontró un escáner conectado a este computador…», «El escáner está ocupado…» | Revisar que esté encendido y conectado a este computador, o usar **Traer de la carpeta de escaneos**. | 15.2 |
| El saldo de Nequi no es el de la aplicación | Verificar el saldo. | 9.4 |
| Una cuenta dice que le falta el saldo inicial | Poner los saldos iniciales. | 9.3 |
| La cartera tiene créditos muy viejos | Depurar la cartera. | 12.5 |
| El reporte de Certipostal muestra guías como 6,11084E+11 | Se abrió y guardó en Excel: descargar otra vez el `.csv` y no abrirlo. | 4.3, 12.1 |
| No se puede importar un `.xls` | Abrirlo en Excel y guardarlo como `.xlsx`. | 12.1 |
| Se imprimió la pantalla en vez del documento | Usar el botón **Imprimir** de la pantalla (Ctrl+P). | 2.4 |
| Ctrl+P y «Esta pantalla no tiene un documento para imprimir» | Ctrl+P imprime el documento de las pantallas que tienen uno; esa no tiene. | 2.4 |
| El menú dice «Sin copia de seguridad» | Revisar las copias. | 14 |
| Sale «Algo salió mal en el programa.» con «Código 500» | **Reintentar**; si sigue, **Volver al inicio** y avisar a soporte con el código y lo que estaba haciendo. | — |
| Sale una página con «Código 404» | La dirección no existe (un enlace viejo): **Volver al inicio**. | — |

(Ronda 2, redactor C, `17-problemas.toml`) PEDIDO-R2-10-manual, cambio 7 (reabrir: «hace clic en **Más** y luego en
**Reabrir la caja**…»). Filas nuevas, con el texto de la pantalla (cada una remite con `sección @[id]`; las secciones
nuevas de otro redactor, por su título hasta juntar, apartado 6.3):

| Qué pasa | Qué hacer | Sección |
|---|---|---|
| En una caja, al abrir: cuadro de Windows «No se encontró el computador principal de Contabilidad.» («Revise que el computador principal esté encendido, que Contabilidad esté abierta en él y que este computador esté conectado a la misma red de la oficina.»), con **Reintentar** y **Cancelar** | Encender el principal y abrir Contabilidad en él; **Reintentar**. Si sigue: en el principal, **Instalar Contabilidad › Cambiar opciones** dice si el permiso para las cajas está listo; en la caja, **Cambiar opciones › Caja › Probar** con el nombre o la dirección del principal. Un antivirus con firewall propio puede pedir su propia excepción (`docs\INSTALADOR.md`, 7). | `instalar-caja`, `cambiar-la-instalacion` |
| Al instalar el principal, Windows no dio el permiso (se eligió **No**) | Contabilidad queda solo para ese computador; la pantalla final lo dice. Abrir otra vez **Instalar Contabilidad**, **Cambiar opciones** y marcar la casilla de las cajas. | `instalar-principal`, `cambiar-la-instalacion` |
| En una caja: «Esta opción solo se puede usar en el computador donde está instalado el programa, porque abre una ventana de Windows en esa pantalla.» (elegir una carpeta o un archivo, recuperar desde un archivo, restablecer la contraseña) o, al escanear, «El escáner se maneja desde el computador donde está conectado…» | Hacerlo en el computador principal. En la caja, un soporte se agrega con **Subir archivo o foto**. | `olvido-la-contrasena`, `usar-el-escaner` |
| En **Cartera**, «El valor es mayor que lo que deben las guías marcadas ($ X). Devuelva el cambio y registre $ X.» | Devolver el cambio y registrar lo que se debe (o marcar la guía siguiente). | `registrar-un-abono` |
| «Esta guía tiene abonos por $ X. Para anularla, anule primero esos pagos.» | Anular primero los pagos de esa guía en **Cartera** (**Pagos recibidos**). | `anular-un-pago` |
| «<Mes> está cerrado y su cartera al cierre cambiaría…» al registrar, cambiar o anular un crédito o un pago de créditos | La administradora reabre ese mes en **Informes** si de verdad hace falta. | `cerrar-el-mes` |
| En **Importar Excel**, días con «Cambia un mes cerrado» | No se importan; para traerlos, reabrir ese mes. | `importar` |

[preguntar a la dueña] A quién se llama como «soporte» y cómo (nombre, teléfono): va en esta página.

### Capítulo 18. Glosario · todos · 4 páginas

Las palabras del glosario único de la guía de redacción (apartado 6), en orden alfabético, con una línea cada una y la
sección donde se explica. Términos: anular, base, caja del día, categoría, cierre de caja, cliente, comprobante,
consignación, copia de seguridad, crédito, cuadre, cuenta, deshacer, día cerrado, entrega, gasto, GMF o 4 por mil,
guía, historial, mes cerrado, pago de crédito, palabra clave, pendientes, pistola, queda, recibido, reporte de
Certipostal, saldo inicial, segunda copia, soporte, traslado, utilidad, vencido, vendido, venta, verificar el saldo.

(Ronda 2, redactor C, `18-glosario.toml`) Términos nuevos: **abono** (el pago que cubre solo una parte de una guía y la
deja con saldo; `registrar-un-abono`), **saldo** de una guía (lo que falta por pagar: su valor menos lo abonado; no
confundir con el saldo de una cuenta), **computador principal** (el que guarda la contabilidad; `instalar-principal`) y
**caja** en el sentido de computador («el computador de una caja», que trabaja con la contabilidad del principal;
`instalar-caja`). Cada término lleva otra vez su página: en el bloque, `ver = "id"` (la sección o la clave del
capítulo) y el motor escribe «Sección 5.3, página 47.» con su enlace (LEEME, 3.4). Revisar que «pago de crédito»
nombre también el abono.

---

## 6. Reparto entre redactores

### 6.1 Ronda 2: tres redactores

Tres redactores trabajan a la vez, cada uno en su copia. Sus capítulos ya están escritos (ronda 1): cada uno los pone
al día con lo marcado **(ronda 2)** en su parte del apartado 5 y escribe las secciones nuevas.

| Redactor | Capítulos | Páginas (nuevas) | Archivos suyos en `contenido\` | Lo nuevo | Puertos |
|---|---|---|---|---|---|
| A · Día a día | 1, 2, 3, 15 y 16 | 37 (unas 7) | `01-abrir-y-entrar.toml`, `02-conocer-la-pantalla.toml`, `03-caja-del-dia.toml`, `15-pistola-y-escaner.toml`, `16-teclas.toml` | Las cinco secciones del capítulo 3 (`guia-ya-registrada`, `trasladar-entre-cuentas`, `agregar-soportes`, `corregir-o-anular`, `trabajar-en-otro-dia`); PEDIDO-R2-10-manual, cambios 1 a 4 y 6 (sin ellos no salen `03-reabrir` ni `15-carpeta-escaneos`); R2-02; R2-03; `03-cierre-hoja`; 1.1 con el acceso directo que deja el instalador y la caja; en 16, Ctrl+Enter de **Cartera** si B lo confirma. | 8821, 9521 y 9522 (instalador 8921) |
| B · Mostrador y libros | 4, 5, 6, 7, 8, 9 y 10 | 49 (unas 4) | `04-buscar-guia.toml`, `05-cartera.toml`, `06-clientes.toml`, `07-inicio.toml`, `08-movimientos.toml`, `09-bancos-y-nequi.toml`, `10-informes.toml` | Abonos: `registrar-un-abono` y `anular-un-pago` (nuevas), el recibo del abono y «por saldo» en 4, 5, 6, 7 y 10; R2-04-manual, R2-05-manual, R2-06 y R2-10 cambio 5; lo de la ronda 1 en 10 («Cambió», «Cuadró al cerrar», la cartera al cierre); las figuras pendientes de 7 y 10. | 8831, 9531 y 9532 (instalador 8931, no lo usa) |
| C · Instalación, administración y consulta | Preliminares, 11, 12, 13, 14, 17 y 18 | 49 (unas 7) | `00-preliminares.toml`, `11-primera-vez.toml`, `12-importar.toml`, `13-configuracion.toml`, `14-copias-e-historial.toml`, `17-problemas.toml`, `18-glosario.toml` | El instalador: `instalar-principal`, `instalar-caja` y `cambiar-la-instalacion` (nuevas; siete figuras de la ventana **Instalar Contabilidad**, LEEME 4.7); R2-08-manual, R2-13-manual (`12-revisar`), R2-09-E (`13-cuenta`) y R2-10 cambio 7; `12-depurar-1`; en 14, las copias en el computador principal; 17 y 18 al final, con las filas y los términos nuevos. | 8841, 9541 y 9542 (instalador 8941) |

Cómo quedó (9 de diciembre por la tarde): el capítulo 7 lo escribió A (su encargo lo traía; B no tocó
`07-inicio.toml`), así que cada archivo lo cambió un solo redactor y al juntar no hubo choques. Los puertos de verdad
no fueron los de la tabla: A, 8821 y 9521, con la impresión en 9522 y luego en 9531; B, 8822, 9522 y 9532; C, 8823,
9523 y 9533 (cada uno exploró el programa en 8802, 8803 y 8804). En una ronda siguiente, cada redactor confirma sus
puertos libres antes de empezar y los anota aquí.

Cómo trabaja cada uno a la vez que los demás (LEEME, «Trabajar en paralelo»):
- Cada redactor tiene su propia copia de `docs\manual` (fuera del programa, con `MANUAL_PROGRAMA` apuntando a la
  carpeta del programa) y sus puertos de la tabla (`MANUAL_PUERTO_PROGRAMA`, `MANUAL_DEVTOOLS_CAPTURAS`,
  `MANUAL_DEVTOOLS_IMPRESION`; el del instalador es el del programa más 100, o `MANUAL_PUERTO_INSTALADOR`). El Taller
  usa 8811, 9511 y 9512 (instalador 8911). Los puertos 8950 a 8959 y 9950 a 9959 son de otro equipo: nadie los usa.
- Cada uno escribe solo sus archivos de la tabla y prueba solo sus capítulos: `generar.py --capitulo <clave> --png`
  (con capturas) o `--sin-capturas` (usa `capturas\`, sacadas el 9 de diciembre por la tarde con el programa de la
  ronda 2). `manual.toml`, el motor, el estilo, `datos_demo.py`, este plan y el LEEME son del Taller: lo que haga
  falta allí se le pide al Taller, no se cambia en la copia.
- Los id de temas y figuras nuevos son los del apartado 6.3; dos redactores nunca usan el mismo id (el motor lo
  rechaza al juntar).
- Para juntar, el Taller copia los archivos de cada redactor a `docs\manual\contenido\`, cambia las referencias
  marcadas (6.3), genera el manual completo y corre `probar_taller.py`. Si algo choca, vuelve al redactor con el
  mensaje del motor.

Orden y dependencias:
- A empieza por las cinco secciones del capítulo 3: B y C remiten a `corregir-o-anular` y a `trabajar-en-otro-dia`.
- B le pasa a C las filas de 17 que salen de los abonos y los términos «abono» y «saldo»; A, las de la caja. C
  escribe el 17 y el 18 al final.
- Referencias cruzadas con el id del tema o del capítulo, nunca con el número: «sección @[buscar]», «capítulo
  @[problemas-frecuentes]». El motor pone el número y la página, y avisa si falta la palabra «sección» o «capítulo».
  A una sección nueva de otro redactor: la regla de 6.3.
- Las reglas se escriben una sola vez y las demás secciones remiten: editar y anular, en `corregir-o-anular` (8.3
  remite); los abonos, en `registrar-un-abono` (3.6, 4, 6 y 10 remiten); los saldos iniciales, en `saldos-iniciales`
  (11.3 y 11.5 remiten); recuperar una copia, en `recuperar-copia` (11.4 remite); depurar, en `depurar-la-cartera`
  (5.9 remite); las cajas conectadas, en `instalar-caja` (1.1 y 14 remiten).
- Cada capítulo pasa la revisión adversarial de la fase D con la lista de la guía de redacción (apartado 14).

### 6.2 Si son cuatro redactores

B se parte en dos: B1 con 4, 5, 6 y 7 (puertos de B) y B2 con 8, 9 y 10 (8851, 9551 y 9552). Lo demás, igual.

### 6.3 Id de las secciones, para las referencias cruzadas

En negrita, las secciones nuevas de la ronda 2 (ya escritas). El número de cada sección lo pone el motor por el orden
del archivo; el id no cambia aunque cambie el título. Por eso los números del apartado 5 no siempre son los del
manual: en el capítulo 3 escrito, 3.7 es «Cobrar un crédito desde la caja», 3.8 «Si la guía ya se registró», 3.9
«Registrar un gasto», 3.10 «Registrar una entrega», 3.11 «Consignar o pasar dinero…», 3.12 «Agregar soportes», 3.13
«Deshacer, corregir o anular», 3.14 «Cerrar la caja», 3.15 «Si la caja no cuadra», 3.16 «Reabrir una caja cerrada»
y 3.17 «Trabajar en otro día». Entre redactores, remita siempre por el id.

| N.º | Capítulo (clave) | Secciones, en orden (id) | Redactor |
|---|---|---|---|
| — | `preliminares` | `como-usar` | C |
| 1 | `abrir-y-entrar` | `abrir-el-programa`, `entrar`, `olvido-la-contrasena`, `cambiar-de-persona`, `cambiar-su-contrasena`, `salir` | A |
| 2 | `conocer-la-pantalla` | `partes-de-la-pantalla`, `ayuda-de-la-pantalla`, `avisos-y-preguntas`, `imprimir-o-guardar-pdf` | A |
| 3 | `caja-del-dia` | `partes-de-la-caja`, `base-de-la-caja`, `registrar-venta-pistola`, `registrar-venta-escrita`, `registrar-venta-sin-guia`, `vender-a-credito`, `cobrar-credito-caja`, **`guia-ya-registrada`**, `registrar-gasto`, `registrar-entrega`, **`trasladar-entre-cuentas`**, **`agregar-soportes`**, **`corregir-o-anular`**, `cerrar-caja`, `caja-no-cuadra`, `reabrir-caja`, **`trabajar-en-otro-dia`** | A |
| 4 | `buscar-guia` | `buscar`, `buscar-una-guia`, `comparar-con-el-reporte`, `resolver-diferencias` | B |
| 5 | `cartera` | `ver-quien-debe`, `registrar-el-pago`, **`registrar-un-abono`**, **`anular-un-pago`**, `imprimir-el-recibo`, `estado-de-cuenta`, `recordatorio-whatsapp`, `creditos-sin-cliente` | B |
| 6 | `clientes` | `encontrar-un-cliente`, `ficha-del-cliente`, `crear-o-corregir-un-cliente`, `unir-clientes-repetidos`, `documentos-del-cliente`, `borrar-un-cliente` | B |
| 7 | `inicio-y-pendientes` | `leer-el-inicio`, `ver-pendientes`, `puesta-desde-inicio` | B |
| 8 | `movimientos` | `encontrar-movimientos`, `registrar-movimiento`, `historia-de-un-movimiento`, `clasificar-gastos`, `exportar-movimientos` | B |
| 9 | `bancos-y-nequi` | `ver-una-cuenta`, `registrar-en-una-cuenta`, `saldos-iniciales`, `verificar-saldo`, `ajustar-efectivo` | B |
| 10 | `informes` | `informe-del-mes`, `imprimir-informe`, `calendario-del-mes`, `cerrar-el-mes` | B |
| 11 | `primera-vez-y-puesta-en-marcha` | **`instalar-principal`**, **`instalar-caja`**, `primera-vez`, `empezar-con-una-copia`, `puesta-en-marcha`, **`cambiar-la-instalacion`** | C |
| 12 | `importar-y-depurar` | `preparar-los-archivos`, `importar`, `como-se-leen-los-libros`, `deshacer-una-importacion`, `depurar-la-cartera` | C |
| 13 | `configuracion` | `partes-de-la-configuracion`, `datos-del-negocio`, `avisos-y-plazos`, `cuentas`, `categorias`, `usuarios-y-permisos`, `gastos-fijos`, `escaner-pistola-y-conteo` | C |
| 14 | `copias-e-historial` | `copias-de-seguridad`, `segunda-copia`, `recuperar-copia`, `historial-de-cambios` | C |
| 15 | `pistola-y-escaner` | `usar-la-pistola`, `usar-el-escaner` | A |
| 16 | `teclas-rapidas` | `teclas` | A |
| 17 | `problemas-frecuentes` | `problemas` | C |
| 18 | `glosario` | `terminos` | C |

Títulos de partida de las secciones nuevas (sirven para las referencias por título; quien la escribe puede
cambiarlo): `guia-ya-registrada` «Si la guía ya se registró»; `trasladar-entre-cuentas` «Consignar o
pasar dinero de una cuenta a otra»; `agregar-soportes` «Agregar soportes: foto o escaneo del recibo»;
`corregir-o-anular` «Deshacer, corregir o anular un registro»; `trabajar-en-otro-dia` «Trabajar en otro día»;
`registrar-un-abono` «Recibir un abono»; `anular-un-pago` «Anular un pago recibido»; `instalar-principal` «Instalar
Contabilidad en el computador principal»; `instalar-caja` «Instalar una caja»; `cambiar-la-instalacion`
«Actualizar, cambiar opciones o desinstalar».

Figuras nuevas (id reservados): A: `03-guia-repetida`, `03-traslado`, `03-soportes`, `03-editar`, `03-anular`,
`03-otro-dia`, `03-cierre-hoja`. B: `05-abono`, `05-anular-pago`, `05-recibo-abono`, `10-comparar`, `10-entregas`,
`10-mes-cerrado`. C: `11-instalar-uso`, `11-instalar-cajas`, `11-instalar-copiando`, `11-instalar-permiso`,
`11-instalar-listo`, `11-caja-encontrado`, `11-caja-sin-principal`, `12-depurar-1`.

Referencias a secciones nuevas. En la copia de cada redactor no existen las secciones nuevas de los otros dos, y
`@[id]` de una sección que no existe detiene el motor. Hasta juntar:
- quien escribe la sección nueva usa su id en su propio capítulo como siempre;
- los demás la nombran por su título, con el capítulo por su clave, y dejan encima del bloque un comentario con el id:

  ```toml
  # ref @[corregir-o-anular]
  [[tema.bloque]]
  texto = "Las reglas para anular están en «Deshacer, corregir o anular un registro», en el capítulo @[caja-del-dia]."
  ```

- al juntar, el Taller busca los comentarios `# ref` y cambia el título por «sección @[id]»; el motor pone el número y
  la página.

---

## 7. Funciones F01 a F19: dónde se explica cada una

| Función | Secciones |
|---|---|
| F01 Depurar la cartera importada | 12.5 (y 5.7, 7.2) |
| F02 Copias: segunda copia, Copiar ahora, Recuperar, desde un archivo, Descargar todo, al cerrar la caja, en el primer uso | 14.1 a 14.3, 14.5, 11.4, 3.13 |
| F03 Pendientes | 7.2 |
| F04 Cartera para cobrar: antigüedad, estado de cuenta, recordatorio, recibo, valor que entrega, aviso al fiar | 5.1 a 5.6, 3.5 |
| F05 Comparar con el reporte de Certipostal | 4.3, 3.13, 10.6 |
| F06 Puesta en marcha y saldos iniciales | 11.3, 11.5, 9.3 |
| F07 Calendario del mes y diferencias de cuadre | 10.6, 3.14, 3.16 |
| F08 Buscador (Ctrl+B) | 4.1 |
| F09 Clasificar gastos, «Recordar para los próximos», «Pagos por persona» | 8.4, 3.8, 10.4, 13.4 |
| F10 Gastos fijos | 13.6, 10.1 |
| F11 Verificar saldo | 9.4 |
| F12 Datos del negocio y documentos impresos | 13.1, 2.4, 3.13, 10.5 |
| F13 Historial, «Solo cambios delicados», «Historia de este movimiento», «Cambiar de persona» | 14.4, 8.3, 3.12, 1.4 |
| F14 Cerrar y reabrir el mes, carpeta del mes | 10.7, 10.8 |
| F15 Lo que ve el cajero | 13.5, 7.1, 2.1 |
| F16 Avisos de la caja y franja «no es hoy» | 3.2, 3.3, 3.8, 3.16, 13.2 |
| F17 Comparar | 10.3 |
| F18 Ayuda con «?» y Acerca del programa | 2.2 |
| F19 Comprobante de egreso con consecutivo | 3.8, 10.4, 13.2 |

---

## 8. El manual viejo (`docs\MANUAL.md`): qué se conserva y qué no

Se retira en la fase D. Lo que sirve pasa al manual nuevo, reescrito con la guía de redacción.

### 8.1 Se conserva

| Del manual viejo | Va a |
|---|---|
| Roles de administrador y cajero; un movimiento anulado no se borra: queda tachado (no «nada se borra»: ver 2.3) | 2.3, 3.12, 13.5 |
| La base se propone con lo que quedó en el último cierre | 3.1 |
| Registrar con la pistola, incluida la guía siguiente leída en el campo del valor | 3.2 |
| La entrega a la propietaria no es un gasto | 3.9, 10.1, 18 |
| Cierre: qué debe haber en caja y las opciones de entrega | 3.13 |
| Tipos de archivo del importador, reglas confirmadas con el negocio, archivos que no se pueden leer | 12.1 a 12.3 |
| Pistola (USB, Enter, menos de 45 ms por carácter) y escáner (escáner de Windows, conectado a este computador, carpeta de escaneos) | 15 |
| Problemas frecuentes: contraseña del cajero, caja cerrada, guía ya registrada, pistola que no pasa al valor, escáner no encontrado | 17 |
| Copia automática al abrir y copia fuera del computador cada semana | 14.1, 14.2 |
| El saldo inicial es lo que había al empezar el día | 9.3 |

### 8.2 No se conserva

| Del manual viejo | Por qué | Lo reemplaza |
|---|---|---|
| `Iniciar Contabilidad.bat`, la «ventana negra», la dirección `127.0.0.1:8765`, «Enviar a escritorio» | El programa abre con su acceso directo y su propia ventana. | 1.1 |
| «Cargar reporte de guías» en la caja | Lo reemplaza la comparación en tres listas. | 4.3 |
| «Tomar foto» en el computador | En el computador ya no sale; solo en un celular o una tableta. | 3.11 |
| Usarlo desde otros computadores o celulares (`config.ini`, `host = 0.0.0.0`, Firewall) | No es tarea de quien usa el programa; si se activa, lo hace quien instala y **Configuración** lo muestra. | 13.7 [preguntar a la dueña] |
| Recuperar una copia cambiando nombres de archivos | Ahora es **Recuperar…**, con comparación y deshacer. | 14.3 |
| `run.py --restablecer-clave` en PowerShell | Ahora es **¿Olvidó su contraseña?**. | 1.3 |
| «Dar por pagados los antiguos» en Cartera | Pasa a ser el paso 2 de depurar la cartera, con vista previa y deshacer. | 12.5 |
| Saldo inicial en **Configuración**, **Cuentas**, con «Desde el día» | Pasa a una sola ventana para todas las cuentas. | 9.3 |
| Importar con «Archivos sueltos», «Una carpeta completa», «Buscar libros», «Seleccionar pendientes» | La pantalla ahora tiene tres pasos: **Elegir los archivos**, **Revisar** y **Resultado** (queda **Revisar uno por uno** en la lista). | 12.2 |
| «Si importó con Reemplazar, deshacer no devuelve los días reemplazados» | «Reemplazar» cambió: ahora es **Reemplazar los días que cambiaron**, día por día, y el cuadro de deshacer dice qué se quita. | 12.4 |
| Casilla «Hacer una copia de seguridad automática cada día al abrir el programa» | Ahora es el interruptor **Copiar sola** («Copia automática: encendida»): copia al abrir y al cerrar la caja. | 14.1 |
| Nombres de archivos internos (`config.ini`, `contabilidad.db`, `-wal`, `-shm`) y la carpeta `datos` por dentro | El usuario no los necesita. | 14.1 dice solo dónde están las copias. |
| «El navegador dice "No se puede acceder a este sitio"» | Con la ventana propia, cerrar la ventana cierra el programa. | 17 (si en la prueba final todavía puede pasar, se agrega una fila) |

---

## 9. Incoherencias que hay que resolver en el programa

Encontradas al comparar pantallas, encargo, diseño y glosario. El manual no puede elegir solo: lo decide la
integración de la fase B y el manual copia lo que quede.

Estado en el programa integrado (recorrido del 7 de diciembre de 2026):

| N.º | Estado | Lo que dice hoy la pantalla |
|---|---|---|
| 1 | Resuelta | «saldo inicial» en todo el programa; «punto de partida» solo en «Tomar este saldo como nuevo punto de partida». |
| 2 | Resuelta | «Las cuentas se crean, se renombran y se desactivan después en Configuración, en Cuentas.» |
| 3 | Resuelta | «Escriba con cuánto empezó el día cada cuenta, antes de la primera venta…» |
| 4 | Resuelta | «Guárdela en un lugar seguro: nadie puede verla; si la olvida, se cambia desde este computador.» |
| 5 | Solo documento | Ctrl+B. |
| 6 | Resuelta | F4 es Crédito. Banco Caja Social tiene F5, en **Configuración › Cuentas** y en la caja; una cuenta «Sin tecla» se elige en la caja con un clic (R2-09). |
| 7 | Resuelta | Categoría y franja: «Pagos de créditos». |
| 8 | Resuelta | Categoría «Entregas a la propietaria». |
| 9 | Resuelta | **Entrar** en todas partes (título de la pestaña incluido). |
| 10 | Resuelta | «copia de seguridad» en los mensajes; «respaldo» no sale en pantalla. |
| 11 | Resuelta | El botón dice **Comparar con el reporte** a cualquier ancho (R2-10); la leyenda dice «Comparar la caja del día con el reporte de guías de Certipostal». |
| 12 | Resuelta (decisión 11) | Pestañas «Todos · Ingresos · Gastos · Entregas · Créditos · Traslados». |
| 13 | Resuelta | **Agregar gasto** (Ctrl+G). |
| 14 | Resuelta en el programa | «Mostrar la contraseña» en todas partes. El capítulo 01 escrito todavía dice «Mostrar lo que escribo» (pendiente del redactor). |
| 15 | Resuelta | «Hace N días no se guarda una copia fuera de este computador». |
| 16 | Aceptada | «Administrador» y «Cajero» en pantalla; «la administradora» y «el cajero» en el texto. |
| 17 | Confirmada | La sesión dura 14 horas (`SESION_SEGUNDOS` en `app\web\deps.py`). |
| 18 | Resuelta | `login.html`: «en Configuración, en Usuarios y permisos». |
| 19 | Resuelta | La ayuda dice «Presione» y «haga clic», y nombra **Ver los N movimientos** / **Ver el movimiento en Movimientos**. |
| 20 | Resuelta | El ejemplo del campo dice «Por ejemplo: envío a la propietaria». |

Tabla original (para la historia de cada decisión):

| N.º | Dónde | Qué choca | Propuesta |
|---|---|---|---|
| 1 | Primer uso, Pendientes de hoy y diseño de Inicio frente al encargo de Bancos y Nequi | «saldo inicial» frente a «saldo de partida» («Saldos de partida», «Sin saldo de partida · Configurar») | Una sola: «saldo inicial», que ya usan el primer uso, Pendientes y el diseño. |
| 2 | Primer uso, paso 3 | La nota dice que las cuentas se crean, renombran o desactivan en **Bancos y Nequi**; el encargo las pone en **Configuración**, **Cuentas**. | Cambiar la nota. |
| 3 | Primer uso, paso 3 | Pide «lo que hay hoy»; la regla (F06) es el saldo con que EMPEZÓ el día. | Decir «con cuánto empieza hoy cada cuenta, antes de la primera venta». |
| 4 | Primer uso, paso 1 | «nadie puede recuperarla» junto a un restablecer desde este computador | Aclarar: «nadie puede verla; si la olvida, se cambia desde este computador». |
| 5 | `funciones.md` (F08) | Dice Ctrl+K; el programa usa Ctrl+B (Ctrl+K está bloqueada). | Solo documento: el manual dice Ctrl+B. |
| 6 | Teclas de la caja | El diseño y el encargo dan F4 a **Crédito**; un ejemplo de `interfaz-js.md` usa F2. **Banco Caja Social** viene sin tecla y el diseño le da F5. | El manual dice F4; F5 se confirma en la pantalla final. |
| 7 | Diseño de Inicio y categoría de la semilla | «Cobros de cartera» y «Recaudo de cartera» frente al glosario «pago de crédito» (no «cobro», no «recaudo»). | En pantalla, «Pagos de créditos». |
| 8 | Categoría de la semilla | «Retiros y envíos a la propietaria» frente al glosario «entrega» (no «retiro»). | Renombrarla «Entregas a la propietaria» (las del sistema se pueden renombrar). |
| 9 | Entrar | **Entrar** en el ingreso; **Ingresar** en **Cambiar de persona**; «Ingrese de nuevo» con la sesión vencida; «Vuelva a iniciar sesión» en un mensaje del servidor; título de pestaña «Ingresar». | Un solo verbo: «entrar». |
| 10 | Mensajes al abrir el programa | «restaure el último respaldo» frente a «copia de seguridad». | «copia de seguridad». |
| 11 | Caja | El diseño dice «Reporte de guías» (con el título «Cargar el reporte de guías de Certipostal»); el encargo dice «Comparar con el reporte de Certipostal». | El del encargo. |
| 12 | Movimientos | Pestañas: «Todos / Ventas / Gastos / Entregas» (muestra), «Todos / Ingresos / Gastos / Entregas / Anulados» (diseño), «… Cobros» (propuesta alternativa). «Ingresos» y «Cobros» están fuera del glosario. | «Todos · Ventas · Pagos de créditos · Gastos · Entregas». |
| 13 | Caja | Botón del gasto: «Agregar» (diseño), «Agregar gasto» (ejemplo de la base), «Registrar gasto» (caja de hoy). | Uno solo, con verbo y objeto: «Agregar gasto». |
| 14 | Contraseñas | Casilla «Mostrar lo que escribo» (Mi contraseña), ojo «Mostrar la contraseña» (ingreso y cuadros), «Mostrar contraseña» (encargo de Usuarios). | Uno solo en todo el programa. |
| 15 | Diseño de Inicio | Pendiente «Copiar los datos a la memoria USB» frente a F02 «Hace 9 días no se guarda copia fuera de este computador». | El de F02. |
| 16 | Roles | En pantalla, «Administrador» y «Cajero»; en el primer uso, «Cree la cuenta de la administradora». | Aceptable si se decide así; el manual usa «la administradora» en el texto y copia el rótulo de la pantalla. |
| 17 | Sesión | Hoy dura 14 horas. | Confirmar que sigue así para el texto de 1.6. |
| 18 | Entrar, «¿Olvidó su contraseña?» (`app\templates\login.html`, línea 49) | Dice «en **Configuración**, en **Usuarios**»; la sección se llama **Usuarios y permisos** (`app\web\admin.py`). | «en Configuración, en Usuarios y permisos». El manual ya dice **Usuarios y permisos**. |
| 19 | Ayuda del programa (`app\templates\ayuda\`) | Dice «Oprima»; el manual, «presione» (teclas) y «haga clic» (botones). En `buscar.html`, «Ver todo en Movimientos» y «Con Esc se cierra la lista y vuelve a donde estaba»; el buscador muestra **Ver el movimiento en Movimientos** o **Ver los N movimientos**, y Esc otra vez borra lo escrito. | Los textos de la ayuda, con las palabras del manual y lo que muestra la pantalla. Mientras tanto, las figuras no muestran ese texto (2.2). |
| 20 | Caja del día (`app\templates\caja.html`, hoy en la línea 547) | El ejemplo del campo de una entrega a la propietaria trae el nombre de pila de una persona real. | Un ejemplo sin nombres («envío a la propietaria»). Hasta entonces, ninguna captura muestra ese campo vacío. |

---

## 10. Preguntas para la dueña

Solo ella las puede responder; cambian lo que el manual dice o cuánto mide.

1. ¿Un solo manual o, además, un cuadernillo corto para el cajero (capítulos 1 a 5, 15 y 16: 57 páginas con lo
   medido en 3.2, menos si se dejan solo las tareas del cajero)?
2. ¿Se dice «el cajero» o «la cajera»? ¿Cuántas personas usan el programa y con qué cuenta?
3. ¿La administradora y la propietaria son la misma persona?
4. ¿Qué puede ver el cajero: cuáles de las cuatro casillas deja encendidas (informes, bancos y Nequi, movimientos de
   otros días, cartera completa)?
5. ¿El cajero cobra créditos y registra entregas y consignaciones, o eso lo hace solo la administradora?
6. ¿Con qué base empieza la caja normalmente? Al cerrar, ¿se entrega todo, se deja base o se consigna?
7. ¿Quién descarga el reporte de Certipostal, y cuándo? ¿Quiere que el manual explique cómo descargarlo de la
   plataforma? (Habría que hacerlo con ella, porque no se puede capturar sin su acceso.)
8. ¿Hasta qué fecha se dan por pagados los créditos antiguos de los libros de Excel?
9. ¿Con cuánto empieza cada cuenta (efectivo, Nequi 1, Nequi 2, banco) y desde qué fecha? ¿El efectivo se ajusta a lo
   que quedó en el último cierre?
10. Comprobantes de egreso: ¿sigue el talonario de papel o usa el número que propone el programa?
11. ¿Deja el plazo de 30 días para considerar vencido un crédito, y las confirmaciones de ventas desde $ 200.000 y
    gastos desde $ 500.000?
12. ¿Se usará el programa desde otro computador o desde el celular?
13. ¿Qué memoria USB o carpeta lleva la segunda copia, y cada cuánto se conecta?
14. ¿Qué gastos fijos paga (energía, internet, agua, arriendo…), qué día y con qué cuenta?
15. ¿Qué impresora y qué papel usa? ¿Imprime la hoja del cierre todos los días?
16. ¿Cuándo cierra el mes? ¿Le entrega la carpeta del mes a un contador?
17. ¿Quién hace la puesta en marcha (importar, depurar, saldos): ella o se le entrega hecha? Si se entrega hecha, los
    capítulos 11 y 12 se acortan (3.3).
18. ¿A quién se llama cuando algo falla (nombre y teléfono para el capítulo 17)?
19. ¿Quiere el nombre de la oficina en la portada, aparte del logo de EU Logística del Sur?
20. ¿Windows pide contraseña al encender el computador? (Afecta lo que dice 1.3 sobre restablecer la contraseña.)

---

## 11. Pendientes

Solo lo que falta. Lo hecho en cada ronda está en las notas del principio de este plan y en su parte del apartado 5.

Para los redactores (cada uno en sus archivos, 6.1):
- Figuras que faltan: `07-inicio-cajero` (7.1 lo cuenta en texto); el estado de cuenta impreso (5.6); la vista del
  cajero en **Cartera** (necesita datos de muestra); `10-comparar`, `10-entregas` y `10-mes-cerrado` (la franja del
  mes cerrado).
- Pasos sin figura numerada: 5.7 (**Copiar recordatorio**), 5.8 (créditos sin cliente), 6.6 (**Más › Borrar
  cliente…**) y el paso 2 de 3.17 (el cuadro para ir a otro día).
- 3.14: la hoja del cierre (`03-cierre-hoja`, de ayer) y el conteo (`03-cierre-conteo`, de hoy) son de días
  distintos; falta una receta para cerrar un día y mostrar la hoja de ese mismo día.
- 3.1: `03-caja-margen` termina en «Hay más abajo» y no alcanza a mostrar **Debe haber en caja** (el texto dice dónde
  está). 5.5: `05-recibo` se corta después de las firmas (el del abono sale entero).
- Dos figuras que se pueden leer mal: en `07-puesta-en-inicio` (7.3), el programa marca el paso que va con un círculo
  oscuro numerado, igual a los números del manual, y su 1 queda cerca del 1 de la figura (salida: una receta con ese
  paso hecho); en `10-mes` (10.3), el 3 queda en la celda vacía de encima del día que señala.
- Títulos que no empiezan con un infinitivo (1.3, 3.8, 3.15 y 16: «Si…», «Teclas rápidas»): quedan como en el índice
  de este plan mientras no se decida otra cosa. Los ejemplos que nombran datos de las figuras («CONTABILIDAD-1»,
  «Importar 4 días», «Unir 3 pagos») quedan como ejemplo de un rótulo con un número que cambia.
- Comprobar en el programa lo que sigue con [confirmar en la pantalla final]: 9.5 (el aviso de ajustar el efectivo,
  que los datos de muestra no tienen), 10.4 («Guardar la carpeta del mes»: si Edge pregunta dónde guardarla) y
  Ctrl+N, Ctrl+T y Ctrl+W en la ventana del programa (no entraron al capítulo 16).

Para el Taller:
- Una clave de figura para una instalación de muestra ya hecha (`instalado = true`): reemplaza el `js` provisional de
  `11-ya-instalada` y deja recorrer **Actualizar**, **Cambiar opciones** y **Desinstalar** de punta a punta (11.6 solo
  se revisó en el código del instalador).
- `datos_demo.py`, en D13: un pago en un día abierto (figura del cajero que anula un pago), un día que «Cambió»
  después del cierre (calendario de 10.3) y un mes cerrado después de un crédito (figura del rechazo).
- Un aviso del motor cuando `lado` pone el número contra el borde de la ventana (hoy se da aire con un `js`, como en
  `06-nuevo-boton`).
- Páginas con mucho blanco al final (ver la tabla de 3.2): son finales de tema antes de uno que empieza en página nueva
  o páginas de continuación con poco texto; no se quitan sin achicar figuras por debajo de 6,5 pt o sin quitar
  contenido.
- Generar el manual final en horario de oficina y con el programa congelado: la columna HORA de la caja y las copias
  muestran la hora de la corrida, y las capturas se vuelven a hacer si cambia una pantalla.
- Enlazar el PDF desde **Ayuda** y retirar `docs\MANUAL.md` (fase D).

Para quien mantiene el programa (no lo cambia el manual; el manual describe la pantalla como está; lo que el
programa corrigió el 9 de diciembre a las 16:30 y a las 17:00 ya no está aquí, y el manual ya dice los textos nuevos:
la línea de la guía con abonos, la pregunta de anular un pago de crédito, «Pase aquí la pistola por una guía», el
aviso de **Escanear** en una caja, «Esto se elige en el computador principal» y el recibo «ANULADO»):
- El mismo pago se llama **Registrar pago** en **Cartera** y **Registrar el pago** en la caja y en **Buscar guía**.
- La Ayuda dice «la banda de arriba» y «la vista Mes»; el manual, «la franja» y «el calendario del mes».
- Anular un pago de crédito (en **Cartera** y en la caja): la pregunta dice «…y el dinero sale de la caja» aunque el
  pago haya entrado a Nequi o al banco (5.4 dice «sale de la cuenta donde entró»).

Para la dueña: las preguntas del apartado 10. Las respuestas 1, 4, 5 y 17 cambian páginas y reparto, y 3.3 dice qué
se quita si prefiere un manual más corto.
