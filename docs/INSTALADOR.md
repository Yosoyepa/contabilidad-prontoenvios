# Instalador de Contabilidad

El instalador pone Contabilidad en otro computador de la oficina, como **computador principal** (el que guarda la
contabilidad) o como **caja** (trabaja con la contabilidad del principal, por la red de la oficina). También actualiza,
repara, cambia esas opciones y desinstala. Nunca borra los datos.

## 1. El paquete

Es una carpeta, **«Instalador de Contabilidad»**, que se lleva a cada computador (memoria USB o carpeta compartida):

```
Instalador de Contabilidad\
  Instalar Contabilidad.cmd     la única puerta: doble clic
  programa\                     el programa (app, runtime, lanzador, instalador, run.py, config.ini de fábrica,
                                docs\Manual de uso.pdf)
```

Se arma desde la carpeta del programa:

```
runtime\python\python.exe -I instalador\construir.py "<carpeta de salida>\Instalador de Contabilidad"
```

`construir.py` copia solo lo que el programa necesita: sin `datos\`, pruebas, documentos de desarrollo, `__pycache__`,
`Contabilidad.exe`, la carpeta `Scripts` del runtime ni las librerías que solo usan las pruebas (pytest, pip, httpx y
las suyas: se calculan a partir de `requirements.txt`). Al final prueba el paquete con su propio Python. Pesa unos
47 MB. La carpeta de salida se reemplaza solo si es nueva, está vacía o es un paquete anterior.

**Por qué no hay un `.exe`.** En los computadores con el Control inteligente de aplicaciones de Windows 11, un `.exe`
nuevo sin firma digital queda bloqueado, y ese control no admite excepciones por programa (las exclusiones de Microsoft
Defender no lo cambian). Por eso la puerta es `Instalar Contabilidad.cmd`, que abre el instalador con el `pythonw.exe`
del paquete (firmado por la Python Software Foundation), y el programa instalado se abre igual, con sus accesos directos.
Para tener un `.exe` propio haría falta firmarlo con un certificado de firma de código.

**Cómo llevarlo.** Cópielo con una memoria USB o por la red de la oficina. También se puede abrir directamente desde
la memoria: el instalador no escribe nada en el paquete. La ruta de la carpeta «Instalador de Contabilidad» puede
tener hasta unos 200 caracteres (el Escritorio, Descargas o la raíz de la memoria quedan muy por debajo): más adentro,
Windows no alcanza a abrir los archivos del instalador, y `Instalar Contabilidad.cmd` lo dice en un cuadro («El
instalador está en una carpeta muy adentro…») que pide copiar la carpeta al Escritorio o a la raíz de la memoria. Al
copiar el programa sí usa rutas largas (de más de 260 caracteres). Si llega en un `.zip` descargado de
internet o del correo, antes de descomprimirlo haga clic derecho en el `.zip` > Propiedades > marque «Desbloquear» >
Aceptar; así Windows no trata los archivos como descargados.

## 2. Instalar

Doble clic en **«Instalar Contabilidad»**. Se abre la ventana del instalador (sin consola). No pide permisos de
administrador: se instala para la persona que tiene la sesión abierta.

### Computador principal

1. «Computador principal» > Siguiente.
2. Si hay cajas, deje marcada «Las cajas de la oficina se conectarán a este computador». La pantalla muestra el nombre
   del computador, sus direcciones en la red de la oficina y esa red; si la red está como Pública, dice que se pasará a
   Privada.
3. Revise y haga clic en «Instalar».
4. Si marcó las cajas, Windows pide permiso una sola vez: **haga clic en Sí**. Si la cuenta no es de administrador,
   Windows pide el usuario y la contraseña de un administrador del computador. Si Windows no lo da, Contabilidad queda
   solo para este computador (no atiende a la red, así Windows no vuelve a preguntar al abrirla) y la pantalla final
   dice cómo darlo después.
5. Al final, «Abrir Contabilidad» o «Cerrar».

### Caja

1. «Caja» > Siguiente. El instalador busca solo el computador principal en la red de la oficina (unos segundos).
2. Si aparece uno solo, queda elegido (salvo que esté en este mismo computador: ese lo elige la persona). Si no,
   escriba su nombre (por ejemplo `CONTABILIDAD-1`) o su dirección (por ejemplo `192.168.1.20`) y haga clic en
   «Probar». Si no responde se puede instalar igual: la caja lo buscará cada vez que se abra.
3. Revise y haga clic en «Instalar».

Una caja no puede trabajar con su propia contabilidad: si este computador ya es el principal y se elige «Cambiar
opciones» > «Caja», su propia copia no aparece en la lista («Solo se encontró este mismo computador…» si no hay otra),
«Probar» con su dirección lo dice, y el instalador no guarda esa caja.

Para que la caja trabaje, el computador principal debe estar encendido y con Contabilidad abierta. Las personas de
caja entran con su propio usuario (Configuración › Usuarios y permisos, en el computador principal).

### Los datos de la oficina

El instalador no mueve datos. Si la contabilidad ya se lleva en otra copia del programa (por ejemplo, la carpeta
`Contabilidad Madre`), en el computador principal haga una de estas dos cosas antes de trabajar:

- Cierre la otra copia y copie su carpeta `datos` dentro de la carpeta instalada (sección 6) antes de abrir el
  programa instalado por primera vez; o
- Al abrir el programa instalado por primera vez, en la pantalla de bienvenida elija «Ya tengo una copia de seguridad»
  y recupere la copia más reciente. Esa opción sale solo mientras el programa instalado no tiene movimientos: si ya
  los tiene (por ejemplo, los Excel importados), la pantalla dice «Sus datos ya están en el programa», con cuántos y
  de qué fechas, y se entra con ellos; para cambiarlos por los de una copia está Configuración › Copias de seguridad,
  que muestra antes lo que se perdería.

Si en el Escritorio hay un acceso directo «Contabilidad» que abre otra copia, el instalador lo cambia para que abra la
copia instalada (uno de otro programa con el mismo nombre no se toca: el nuestro se llama entonces «Contabilidad (EU
Logística del Sur)», y la pantalla final dice con qué nombre quedó). Si esa otra copia tiene datos, el instalador lo
avisa antes de instalar («Ya hay otra copia de Contabilidad con datos») y, al final, dice dónde quedó esa contabilidad
y las dos maneras de seguir con ella. Si esa otra copia está abierta, al instalar o actualizar el instalador pide
cerrarla primero (pantalla «Cierre Contabilidad», con su carpeta) y sigue solo cuando se cierra. Los datos de la otra
copia no se tocan.

## 3. Actualizar

Lleve el paquete nuevo y haga doble clic en «Instalar Contabilidad». El instalador reconoce lo instalado y ofrece
«Actualizar a la versión …». Cambia solo los archivos del programa: **`datos\` y `config.ini` no se tocan**, ni lo
demás que haya en la carpeta. Si Contabilidad está abierta, el instalador lo dice y ofrece «Cerrar Contabilidad»; sigue
solo cuando se cierra. Si la copia abierta es una caja detenida en su cuadro «Reintentar / Cancelar», ese botón pulsa
«Cancelar» en el cuadro; si no encuentra qué cerrar, la pantalla lo dice. Actualice primero el computador principal y
después las cajas.

La copia se hace primero en una carpeta aparte (`Contabilidad.nuevo`) y después se cambian las piezas; si algo falla
(por ejemplo, un archivo en uso), todo vuelve a quedar como estaba y el instalador explica qué hacer.

## 4. Reparar, cambiar opciones y desinstalar

Con la misma versión instalada, el instalador ofrece:

- **Reparar**: vuelve a copiar los archivos del programa (datos y configuración se conservan).
- **Cambiar opciones**: pasar de computador principal a caja o al revés, y dar o quitar el permiso para las cajas
  (Windows vuelve a pedir permiso para eso).
- **Desinstalar**: quita el programa, sus accesos directos, su entrada de Windows y, si la había, la entrada de las
  cajas en el Firewall. **La carpeta `datos\` se conserva** y la pantalla dice dónde quedó.

También se desinstala desde Windows: Configuración > Aplicaciones > Aplicaciones instaladas > Contabilidad >
Desinstalar. Se abre la misma ventana, en el paso de confirmar.

## 5. Cómo trabaja una caja

`config.ini` de la caja tiene la sección `[puesto]` (la escribe el instalador):

```
[puesto]
principal = http://192.168.1.20:8765/
instancia = 1a2b3c4d5e6f
equipo = CONTABILIDAD-1
```

Al abrir el acceso directo, la caja no abre un programa propio: busca el computador principal y abre la misma ventana
de siempre en él. Lo busca así (`app/red.py`):

1. en la dirección guardada (y comprueba con `/salud` que sea la misma contabilidad: `instancia`);
2. si no responde o es otra, por el nombre del computador (pudo cambiar de dirección);
3. si tampoco, en toda la red de la oficina: cada tarjeta de red como su red /24, en los puertos del programa (8765 y
   los 29 siguientes).

Si lo encuentra en otra dirección, la guarda en `config.ini`. Si no lo encuentra, un cuadro de Windows dice qué revisar,
con «Reintentar» y «Cancelar». En una caja, `run.py` sin argumentos abre el navegador en el principal y `run.py
--servidor` no arranca (una caja no guarda datos).

`GET /salud` del programa responde `{"app", "version", "instancia", "equipo", "red"}`: el nombre del computador y si
atiende a la red, sin datos del negocio.

## 6. Lo que el instalador toca en Windows

| Qué | Dónde |
|---|---|
| Programa | `%LOCALAPPDATA%\Programs\Contabilidad` (con `datos\` adentro, que crea el programa) |
| Accesos directos | «Contabilidad» en el Escritorio y en el menú Inicio, con su ícono; abren `runtime\python\pythonw.exe run.py --ventana` |
| Aplicaciones instaladas | `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\EULogisticaDelSur.Contabilidad` |
| Permiso para las cajas (solo el principal con cajas) | Regla de entrada del Firewall «Contabilidad: cajas de la oficina»: TCP 8765-8794, perfiles Privado y Dominio, solo para el `pythonw.exe` instalado. La red conectada, si estaba como Pública, pasa a Privada. `config.ini`: `host = 0.0.0.0` (solo si Windows dio el permiso; sin él, `127.0.0.1`) |
| Registro del instalador y perfil de la ventana | `%LOCALAPPDATA%\ContabilidadEU\` (`instalador.log`; nada del negocio) |

El permiso para las cajas es lo único que necesita administrador: se pide una sola vez, con el aviso de Windows, y
se puede quitar con «Cambiar opciones» o al desinstalar.

## 7. Si algo sale mal

- **La caja no encuentra el computador principal.** Revise que el principal esté encendido, con Contabilidad abierta,
  y en la misma red. En el principal, abra el instalador > «Cambiar opciones»: la pantalla de las cajas dice si el
  permiso está listo y cómo está la red. Un antivirus con firewall propio puede necesitar su propia excepción para
  `pythonw.exe` (puertos 8765-8794). En la caja puede escribir el nombre o la dirección del principal con «Cambiar
  opciones» > «Caja» > «Probar».
- **Windows no dio el permiso** (se eligió No): la pantalla final lo dice y el programa queda sin cajas
  (`host = 127.0.0.1`). Vuelva a abrir el instalador en el principal, elija «Cambiar opciones» y marque la casilla de
  las cajas.
- **Si algo falla al copiar**, el mensaje dice la causa: sin permiso para escribir en la carpeta (o el antivirus), un
  archivo en uso, el disco lleno, la memoria retirada o la red cortada, un archivo que le falta al paquete, o una carpeta
  tan honda que Windows no alcanza a leerla. El subtítulo dice cómo quedó el computador: no se cambió nada, quedó como
  estaba (al actualizar) o algunos pasos alcanzaron a hacerse (vuelva a intentarlo para terminar).
- **«Un archivo del programa estaba en uso…»** (al actualizar o reparar, con Contabilidad ya cerrada): suele ser el
  antivirus revisándolo. Espere un momento y vuelva a intentarlo; si sigue igual, reinicie el computador. Contabilidad
  queda como estaba.
- **La ventana del instalador queda en blanco**: si un archivo de la página no llegó, la página se vuelve a cargar sola
  (hasta tres veces); si aun así no carga, dice «No se pudo abrir el instalador»: cierre la ventana y vuelva a abrir
  «Instalar Contabilidad».
- **El instalador se cerró con su ventana abierta**: la ventana lo dice, sin «Volver a intentar»; vuelva a abrir
  «Instalar Contabilidad».
- **Registros**: `%LOCALAPPDATA%\ContabilidadEU\instalador.log` (instalador) y `datos\registro\programa.log` de la
  carpeta instalada (programa y caja).

## 8. Para desarrollo y pruebas

| Archivo | Qué hace |
|---|---|
| `instalador/construir.py` | Arma el paquete |
| `instalador/instalar.py` | La ventana: Edge (o Chrome) en modo aplicación, 760 × 600, centrada, sobre un servidor en 127.0.0.1 que solo atiende a esa ventana (una clave en cada pedido y el nombre 127.0.0.1 en Host; la página no se deja enmarcar: `X-Frame-Options` y `frame-ancestors`; deja en espera hasta 64 conexiones, porque la página pide sus archivos a la vez). Sin Edge ni Chrome: el navegador predeterminado y un cuadro de Windows que hace de «Cerrar» («Abrir Contabilidad» y «Cancelar» también lo cierran). Si la página se vuelve a cargar, sigue donde iba |
| `instalador/motor.py` | Instalar, actualizar, reparar, cambiar opciones y desinstalar, sin interfaz |
| `instalador/sistema.py` | Carpetas, accesos directos, registro de Windows, Firewall y red, borrado al terminar |
| `instalador/interfaz/` | La página (Alpine.js y `static/css/sistema.css` del programa); Enter = acción principal, Escape = atrás |
| `app/red.py` | Buscar el computador principal |
| `app/config.py` | `[puesto]` y `escribir_valores()` (cambia `config.ini` sin perder comentarios) |
| `app/ventana.py`, `run.py`, `app/servidor.py` | Cómo abre una caja |

Variables de prueba (nada toca el sistema de verdad):

| Variable | Efecto |
|---|---|
| `CONTABILIDAD_PRUEBA=<carpeta>` | Instalación en `<carpeta>\Programs`, Escritorio y menú Inicio en `<carpeta>\Escritorio` y `<carpeta>\Menu Inicio`, carpeta local en `<carpeta>\Local`, entrada de Windows en `HKCU\Software\ContabilidadEU-pruebas\<huella>`, permiso de Windows simulado en `<carpeta>\permiso.json`. «Abrir Contabilidad» no abre el programa instalado: deja la carpeta y el comando en `<carpeta>\abierto.json` |
| `CONTABILIDAD_PRUEBA_PERMISO=si\|no\|error` | Respuesta simulada al aviso de Windows (por defecto, si) |
| `CONTABILIDAD_RED_PRUEBA=127.0.0.1:8950-8959,…` | La búsqueda, «Probar» y la caja al abrirse solo tocan esas direcciones y esos puertos (aunque se escriba otro puerto o ninguno), sin preguntar nombres a la red. Ahí 127.0.0.1 hace de otro computador de la oficina |
| `CONTABILIDAD_INSTALADOR_PUERTO`, `CONTABILIDAD_INSTALADOR_DEVTOOLS`, `CONTABILIDAD_INSTALADOR_OCULTO=1` | Solo con `CONTABILIDAD_PRUEBA`: puerto fijo de la página, DevTools de la ventana y ventana sin pantalla |

Pruebas: `tests/test_instalador.py` (paquete, motor, Windows en modo de prueba y la página), `tests/test_puesto.py`
(`[puesto]`, `escribir_valores`, `/salud` y cómo abre una caja) y `tests/test_red.py` (búsqueda en la red).
