# Planes a futuro

Estado al 10 de diciembre de 2026. Este documento separa lo que ya está configurado (el punto 1.1 y la fase 0 de la
hoja de ruta) de lo que se propone. Todo lo demás son planes: no está hecho, y sus costos y tiempos son estimaciones.

Contenido:

1. [Continuidad del computador principal](#1-continuidad-del-computador-principal)
2. [Llevar el programa a la nube](#2-llevar-el-programa-a-la-nube)
3. [Modo sin conexión (evolución posterior)](#3-modo-sin-conexión-evolución-posterior)
4. [Decisiones pendientes de la propietaria](#4-decisiones-pendientes-de-la-propietaria)

---

## 1. Continuidad del computador principal

La oficina trabaja con un computador principal (un portátil) que guarda los datos y atiende a las cajas por la red
local. Las cajas no guardan datos: si el principal no responde, no se puede registrar nada en ellas. Por eso lo que
sigue apunta a que el principal esté siempre encendido y con Contabilidad abierta.

### 1.1 Lo que quedó configurado el 10 de diciembre de 2026

| Qué | Valor |
|---|---|
| Programa | Contabilidad 1.1.0, instalado en la cuenta de Windows de la oficina (`%LOCALAPPDATA%\Programs\Contabilidad`); los datos en su carpeta `datos` |
| Atender a las cajas | Activado: `host = 0.0.0.0` en `config.ini`, puerto 8765 (si está ocupado, el programa usa uno de los 29 siguientes) |
| Permiso del firewall | Regla «Contabilidad: cajas de la oficina» (nombre interno `ContabilidadEU-cajas`): entrada TCP 8765 a 8794, solo para el `pythonw.exe` del programa instalado, solo en redes privadas y de dominio |
| Red Wi-Fi de la oficina | Marcada como red privada (en una red pública la regla no deja entrar a las cajas) |
| Abrir al encender | Acceso directo «Contabilidad» en la carpeta Inicio de la cuenta (`shell:startup`): al entrar a Windows se abre solo |
| Apagar la pantalla | A los 10 minutos con cargador; a los 5 minutos con batería |
| Suspender | Nunca, con cargador y con batería |
| Hibernar por inactividad | Nunca, con cargador y con batería |
| Cerrar la tapa | No hacer nada, con cargador y con batería |
| Batería crítica | Hibernar al 5 % (sin cambios) |
| Batería baja | Sin acción al 10 % (sin cambios) |
| Botón de encendido | Suspender (sin cambios) |
| Copias de seguridad | Copia automática al abrir el programa si la última tiene más de 20 horas, copia al cerrar la caja del día y copia a mano. Se conservan todas las de los últimos 2 días, una por día hasta 14 días, una por semana hasta 6 meses y una por mes después |
| Segunda copia (fuera del portátil) | **No configurada.** OneDrive está instalado en el portátil y sirve para esto (ver 1.2) |

Con esto la pantalla se apaga sola, pero el equipo sigue atendiendo a las cajas, también con la tapa cerrada. Si
alguien se lleva el portátil, debe apagarlo desde Inicio: cerrar la tapa ya no lo suspende y dentro de un bolso
seguiría encendido.

### 1.2 Recomendaciones (no requieren cambios en el programa)

1. **UPS para el router y el módem de fibra.** El portátil tiene su batería, pero si el router se apaga las cajas
   pierden la red. Un UPS pequeño (del orden de 600 a 1000 VA) mantiene la red durante cortes cortos. Las cajas de
   escritorio, si las hay, también se apagan con la luz: un UPS para ellas es opcional.
2. **Cargador siempre conectado.** Con batería el principal sigue trabajando, pero al 5 % hiberna y las cajas se
   quedan sin servicio. Si el BIOS del portátil ofrece un modo de cuidado de la batería (limitar la carga), conviene
   activarlo, porque el equipo pasará casi todo el tiempo enchufado.
3. **Horas activas de Windows Update.** Que las ponga en el portátil quien lo administra (Configuración › Windows
   Update › Opciones avanzadas › Horas activas), con el horario de la oficina, para que Windows no reinicie en horas
   de trabajo. Después de un reinicio, Contabilidad solo se abre cuando alguien entra a Windows.
4. **Segunda copia de seguridad.** En el computador principal: Contabilidad › Configuración › Copias de seguridad ›
   «Segunda copia, fuera de este computador» › «Elegir dónde guardarla…», y elegir una carpeta de OneDrive (queda
   también en la nube, sin costo adicional dentro del espacio de la cuenta) o una memoria USB que se conecte a diario.
   Es la única protección si el portátil se daña o se pierde.
5. **Reserva de dirección en el router (opcional).** Reservar en el router la dirección del principal evita que cambie.
   No es indispensable: las cajas lo buscan por nombre y, si no, recorren la red.

### 1.3 Qué ve una caja cuando el principal no responde

- **Con la ventana de la caja abierta:** lo que se haga muestra «No hay conexión con el programa. Ciérrelo y ábralo de
  nuevo». Una venta que no alcanzó a guardarse queda en pantalla con «No se registró: …»; cuando el principal vuelve,
  se presiona Enter otra vez. Si el primer intento sí había llegado, no se duplica: cada envío lleva una marca única
  (`token_envio`) y el servidor devuelve lo que ya había guardado. Las pantallas que cargan datos ofrecen «Reintentar».
- **Al abrir Contabilidad en la caja:** busca el principal (la dirección guardada, luego el nombre del equipo y luego
  la red). Si no lo encuentra, un cuadro de Windows dice «No se encontró el computador principal de Contabilidad» con
  «Reintentar» y «Cancelar».
- **En la caja no queda nada guardado:** no hay datos del negocio en ella.
- **La sesión no se pierde** si el principal solo se reinició: la clave que firma las sesiones se guarda en la carpeta
  de datos (`.clave_sesion`).

### 1.4 Qué pasa con los datos en un apagado brusco

La base es SQLite en modo WAL con `synchronous = NORMAL`. Ante un corte brusco (por ejemplo, la batería agotada sin
alcanzar a hibernar), la base queda íntegra, pero lo último que se guardó justo antes del corte puede no quedar. Al
volver a abrir el programa todo funciona y, si la última copia tiene más de 20 horas, se hace una copia nueva.
Hibernar no pierde nada: el programa sigue donde estaba al encender de nuevo.

### 1.5 Qué hacer en cada caso

| Situación | Qué pasa | Qué hacer |
|---|---|---|
| Se va el internet (hay luz) | Nada: la red local no necesita internet | Nada |
| Corte de luz corto | El portátil sigue con batería. Sin UPS, el router se apaga y las cajas pierden la red | Al volver la luz, en cada caja, «Reintentar» o cerrar y abrir Contabilidad |
| Corte de luz largo | El portátil hiberna al 5 % | Al volver la luz: encender el portátil, entrar a Windows (Contabilidad se abre sola), luego abrir Contabilidad en las cajas |
| Windows reinicia el principal | Las cajas quedan sin servicio hasta que alguien entre a Windows en el principal | Entrar a Windows en el principal; las cajas, «Reintentar» |
| Alguien cierra la ventana de Contabilidad en el principal | Se detiene el servicio para las cajas | Abrir «Contabilidad» desde el escritorio del principal |
| Alguien presiona el botón de encendido | El portátil se suspende | Presionarlo otra vez para reanudar |
| El portátil se daña o se pierde | Las cajas no tienen a quién conectarse | Instalar Contabilidad como principal en otro equipo, recuperar la última copia (la segunda copia, punto 1.2.4) y, en cada caja, elegir el nuevo principal con «Cambiar opciones» en el instalador |

Después de cualquier corte conviene revisar en «Caja del día» las últimas ventas registradas antes del corte y
volver a registrar las que falten.

---

## 2. Llevar el programa a la nube

**Propuesta, no implementada.** La idea: que el programa viva en un servidor pequeño en internet, encendido siempre,
y que los computadores de la oficina (unos 5) y la segunda persona con rol de administrador entren desde donde estén.

### 2.1 Ventajas y costo de la decisión

- A favor: deja de depender de un portátil, de su batería y de Windows Update; se puede entrar desde fuera de la
  oficina; las copias quedan fuera de la oficina de forma continua.
- En contra: **sin internet en la oficina no se puede trabajar.** Hoy basta con el router; en la nube hace falta
  internet. Por eso la nube se complementa con un plan de internet de respaldo (por ejemplo, los datos móviles de un
  celular compartidos por Wi-Fi) o con el modo sin conexión de la sección 3.

### 2.2 Arquitectura propuesta

```
Computadores de la oficina (Edge en modo aplicación)
        │  HTTPS
        ▼
Cloudflare Tunnel + Access  ── o ──  Tailscale (red privada)
        │
        ▼
Servidor Linux pequeño (1 vCPU, 1 GB de memoria)
   Caddy (HTTPS) → uvicorn (FastAPI: el mismo programa) → SQLite (WAL) + soportes en disco
        │
        └─ Litestream: copia continua de la base a Backblaze B2 o Cloudflare R2
           + las copias del propio programa, también enviadas fuera del servidor
```

- **Una sola instancia.** SQLite con un solo proceso de servidor es suficiente para 5 equipos y evita reescribir el
  acceso a datos.
- **Acceso:** Cloudflare Tunnel con Cloudflare Access (no abre puertos en el servidor; pide un código por correo a
  quien entra; requiere un dominio propio en Cloudflare) o Tailscale (cada equipo instala el cliente y el servidor
  solo se ve dentro de esa red privada; no necesita dominio).
- **Respaldo:** Litestream replica la base de forma continua a un almacenamiento de objetos; además, una copia diaria
  completa con los soportes. Hay que probar la recuperación antes de empezar a usarlo.

### 2.3 Proveedores consultados

Precios consultados el 10-dic-2026; cambian. En dólares por mes, sin impuestos. «Por confirmar» quiere decir que el
dato no se pudo comprobar en la página oficial del proveedor.

| Proveedor | Plan | Recursos | USD/mes | Región más cercana | Observaciones |
|---|---|---|---|---|---|
| Vultr | Cloud Compute | 1 vCPU, 1 GB, 25 GB | 5 (por confirmar) | Miami; también São Paulo, Santiago y Ciudad de México | Respaldos automáticos con costo aparte |
| AWS Lightsail | Linux con IPv4 | 2 vCPU, 0,5 GB, 20 GB | 5 | Virginia del Norte; São Paulo (por confirmar) | 0,5 GB de memoria es justo para este programa |
| DigitalOcean | Basic | 1 vCPU, 0,5 GB, 10 GB | 4 | Nueva York, Atlanta, Toronto | Sin región en Latinoamérica |
| Fly.io | shared-cpu-1x 256 MB + volumen | 1 vCPU compartida, 256 MB | 2,5 a 3 | Miami (por confirmar) | Hay que empaquetar el programa en un contenedor; el volumen vive en un solo servidor |
| Railway | Hobby | Cobro por uso | 5 como mínimo | Sin verificar | Volúmenes de hasta 5 GB |
| Render | Instancia pequeña + disco | 0,5 vCPU, 512 MB | 7,5 a 8 | Sin verificar | El disco persistente solo existe en planes pagos |
| Hetzner | CPX11 en EE. UU. | 2 vCPU, 2 GB, 40 GB | Unos 20 (por confirmar) | Ashburn, Hillsboro | Los planes baratos solo están en Europa; en EE. UU. figuraba sin disponibilidad |
| Oracle Cloud | Always Free | Arm hasta 2 OCPU y 12 GB, o 2 máquinas de 1 GB | 0 | Bogotá | Oracle puede recuperar instancias poco usadas; suele no haber capacidad. No sirve como servidor principal |
| Google Cloud | e2-micro Always Free | 0,25 vCPU, 1 GB, 30 GB | 0 | Solo EE. UU. (Iowa, Oregón, Carolina del Sur) | 1 GB de salida al mes; pide tarjeta; los límites pueden cambiar con aviso de 30 días |

Almacenamiento para las copias: Backblaze B2 (los primeros 10 GB gratis) o Cloudflare R2 (10 GB gratis; el precio por
GB sube para cuentas nuevas desde el 1 de enero de 2027). La base de este programa pesa decenas de megabytes; lo que
más crece son los soportes (fotos y PDF de recibos). Con ese volumen, el respaldo no cuesta nada.

Acceso: Cloudflare Zero Trust es gratis hasta 50 usuarios; Tailscale Personal es gratis hasta 6 usuarios.

Latencia: de Bogotá a Miami, unos 60 ms en promedio, con picos de 70 a 100 ms. Desde Pasto puede ser algo más. Para
registrar ventas con la pistola es suficiente: cada registro es un solo pedido pequeño.

**Recomendación:** Vultr en Miami (1 GB de memoria, unos 5 USD al mes; precio por confirmar) o, como alternativa,
AWS Lightsail (5 USD con 0,5 GB, que es justo). Copias con Litestream a Backblaze B2 y acceso por Cloudflare Tunnel
con Access (o Tailscale, si se prefiere no comprar un dominio). Costo estimado: **entre 5 y 10 USD al mes** en total,
más un dominio (desde unos 10 USD al año) si se usa Cloudflare. Oracle y Google gratis solo como lugar adicional para
copias, no como servidor principal.

### 2.4 Lo que hay que cambiar en el programa

Hoy el programa está hecho para Windows y para una red local. Para el servidor hay que:

1. **Arrancar sin ventana.** `app/ventana.py` (ventana propia, accesos directos, barra de tareas) y `app/servidor.py`
   (eventos y procesos de Windows) no se usan en Linux. El servidor se arranca con uvicorn directamente
   (`uvicorn --factory app.main:create_app`) como servicio de systemd. `app/red.py` (búsqueda del principal en la
   red) tampoco aplica. `app/services/escritorio.py` ya carga las llamadas a Windows solo al usarlas, pero hay que
   comprobar en Linux que ninguna ruta las necesita para arrancar.
2. **Quitar o rehacer lo que solo funciona «desde este computador».** Escanear con el escáner (WIA, de Windows), los
   cuadros de Windows para elegir carpetas o archivos, abrir carpetas, recuperar una copia desde un archivo y
   «¿Olvidó su contraseña?». **Esto es obligatorio por seguridad:** el programa decide que una petición es «de este
   computador» porque llega desde 127.0.0.1, y detrás de Caddy o del túnel todas las peticiones pueden llegar desde
   127.0.0.1. En el modo servidor ninguna petición debe contar como local. Reemplazos posibles: subir fotos o PDF en
   lugar de escanear, recuperar copias subiendo el archivo (solo administración) y restablecer contraseñas desde otra
   cuenta de administración o desde la consola del servidor.
3. **Cajas con dirección fija.** En vez de buscar el principal en la red, la caja abre una dirección fija
   (`https://…`). El acceso directo puede seguir siendo Edge en modo aplicación.
4. **Cookies seguras.** La cookie de sesión con `Secure` (`https_only` en `SessionMiddleware`) y revisar `SameSite`.
5. **Zona horaria.** El servidor debe trabajar con la hora de Colombia (`America/Bogota`). Si queda en UTC, el día de
   la caja cambiaría a las 7 de la noche.
6. **Pasar los datos.** Copiar la base y la carpeta de soportes del principal al servidor en un momento sin ventas,
   comprobar los saldos y dejar el principal de la oficina como plan B durante un tiempo.

### 2.5 Opciones intermedias

- **Primero, la segunda copia fuera del portátil** (punto 1.2.4): cubre el riesgo más grave (perder los datos) sin
  costo y sin tocar el programa.
- **Acceso remoto al principal con Tailscale:** la segunda persona con rol de administrador podría entrar desde otro
  lugar sin abrir puertos en el router. Sigue dependiendo de que el portátil esté encendido. Hay que ajustar el permiso
  del firewall para la interfaz de Tailscale y probarlo antes de usarlo; las funciones «solo en este computador» siguen
  sin estar disponibles desde fuera, que es lo correcto.

### 2.6 Hoja de ruta propuesta

| Fase | Qué | Requiere código | Estimación |
|---|---|---|---|
| 0 (hecha) | Principal en el portátil y cajas por la red local | No | — |
| 1 | UPS, horas activas, segunda copia en OneDrive o USB, reserva de dirección | No | Días |
| 2 (opcional) | Acceso remoto al principal con Tailscale | No (solo configuración) | Un día, con pruebas |
| 3 | Modo servidor: arranque sin ventana, funciones locales desactivadas, cookies seguras, zona horaria, cajas con dirección fija | Sí | 1 a 2 semanas |
| 4 | Servidor de prueba en la nube con datos de muestra; luego, uso en paralelo y paso de los datos reales | Configuración | 1 a 2 semanas de uso en paralelo |
| 5 | Modo sin conexión (sección 3) | Sí | Ver sección 3 |

---

## 3. Modo sin conexión (evolución posterior)

**No es para ahora.** Sirve para seguir vendiendo cuando la caja no llega al principal (o al servidor en la nube) y
que todo se ponga al día cuando vuelva la conexión.

### 3.1 Diseño propuesto

1. **Una copia local de consulta en cada caja.** Mientras hay conexión, la caja guarda lo necesario para trabajar
   sola: formas de pago, categorías, clientes y las guías recientes (para avisar repetidas). Es de solo lectura.
2. **Una bandeja de salida.** Lo que se registra sin conexión se guarda en la caja como pendiente de enviar, cada
   operación con su `token_envio` (ya existe: el servidor lo usa para no guardar dos veces lo mismo), la caja que la
   hizo y la hora local.
3. **Envío al volver la conexión.** La caja envía la bandeja en orden por las mismas rutas de siempre. El servidor
   valida como siempre; si un envío se repite, el `token_envio` evita duplicados.
4. **Lista de revisión.** Lo que el servidor rechaza no se pierde ni se aplica a la fuerza: va a una lista para quien
   administra. Por ejemplo, una guía que otra caja ya registró (hoy responde 409), un día o un mes que se cerró
   mientras tanto (hoy responde 423) o un crédito que alguien ya cobró.

### 3.2 Qué se podría hacer sin conexión y qué no

| Sí | No |
|---|---|
| Registrar ventas (efectivo, Nequi, a crédito) | Cerrar el día (hay un solo cierre por día para todo el negocio) |
| Registrar gastos sencillos | Anular o editar lo que ya está en el principal |
| Consultar la copia local | Cobrar créditos o repartir abonos (riesgo de cobrar dos veces lo mismo) |
| | Importar libros o reportes, cerrar meses, manejar usuarios, informes completos |

### 3.3 Por qué no se sincronizan las bases completas

Copiar filas de una base a otra en ambos sentidos choca con cómo están hechos los datos:

- Los números de cada movimiento los pone la base de cada equipo, y otras tablas apuntan a ellos (el reparto de los
  pagos entre créditos, los enlaces de cartera, los soportes y el movimiento con que se pagó cada crédito). Dos cajas
  sin conexión crearían movimientos con el mismo número.
- Una guía no puede registrarse dos veces, y sin conexión dos cajas no se enteran.
- El número del comprobante de egreso es el último más uno: dos cajas sacarían el mismo.
- Hay un solo cierre de caja por día para todo el negocio.
- Dos cajas podrían cobrar el mismo crédito, y dos personas podrían corregir lo mismo de formas distintas.
- Entrar sin conexión exige tener en la caja una copia de los usuarios y sus claves.

Resolver todo eso exigiría rehacer el modelo de datos (identificadores globales y reglas para cada choque): semanas de
trabajo y riesgo para la contabilidad. El diseño de 3.1 evita esos choques porque el servidor sigue siendo el único
que decide.

**Estimación del diseño 3.1:** varios días de desarrollo para ventas y gastos, más pruebas en la oficina. No incluye
cobros de cartera ni cierres sin conexión.

---

## 4. Decisiones pendientes de la propietaria

1. **¿Una sola caja de efectivo o varias?** Hoy el programa tiene una sola cuenta de efectivo y un solo cierre por día
   para todo el negocio. Si cada computador tiene su propio cajón con su propio conteo, hay que cambiar el modelo del
   cierre antes de pensar en el modo sin conexión.
2. **¿Quién puede trabajar sin conexión?** Qué usuarios y qué computadores.
3. **¿Cómo se entra sin conexión?** Guardar en la caja lo necesario para comprobar la clave tiene un costo: si roban el
   equipo, alguien podría intentar adivinar claves sin límite. Alternativas: un PIN solo para vender, o permitir el
   trabajo sin conexión solo si la sesión ya estaba abierta.
4. **¿Quién revisa la lista de choques y en cuánto tiempo?**
5. **¿Nube sí o no, y cuándo?** Depende de cuánto pesa no depender del portátil frente a depender de internet.
