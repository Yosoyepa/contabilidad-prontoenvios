# Guía de la interfaz

Cómo se arma una pantalla del programa: la base visual (estilos y plantillas) y el JavaScript común. Es la única
guía de la interfaz; reúne lo que antes estaba repartido entre esta y la guía de JavaScript de Interacción.

- Todo lo que se describe aquí se ve funcionando, en todos sus estados, en **`/muestra`** (solo administración), y
  la impresión en **`/imprimir/muestra`** (`?tamano=media-carta` para media carta). Antes de inventar algo,
  búsquelo allí.
- La **sección 3** trae una pantalla mínima completa (ruta, plantilla y JavaScript) que se probó en el programa con
  teclas reales. Para empezar una pantalla, cópiela.

Contenido

Armar una pantalla

1. Archivos
2. Medidas de trabajo
3. Pantalla mínima completa
4. Lo que pone `base.html`
5. Hojas, secciones y columnas
6. Disposiciones de página
7. Componentes (macros)
8. Piezas sin macro
9. Estados: foco, deshabilitado, cargando, vacío y error
10. Cifras, dinero y fechas
11. Textos
12. Íconos

JavaScript común

13. Reglas
14. Pedir datos al programa
15. Avisos flotantes
16. Diálogos y confirmación
17. Dinero y fechas en el navegador
18. Teclado y pistola
19. Buscador de la barra superior
20. Utilidades de pantalla y enlaces
21. Soportes, editor de movimiento y nombres anteriores

Impresos, ayuda y páginas sueltas

22. Documentos impresos
23. Ayuda
24. Páginas sueltas: Entrar, primer uso y error

Reglas y pruebas

25. Lo que no se hace
26. Cómo probar
27. Contraste (WCAG 2.x)

---

## 1. Archivos

| Archivo | Qué es |
|---|---|
| `app/static/css/sistema.css` | Todo el estilo común: tokens, estructura, componentes, documento impreso. Comentado por secciones (índice al comienzo). |
| `app/templates/base.html` | Base de toda pantalla con sesión: barra lateral, barra superior, encabezado y cuerpo. |
| `app/templates/_componentes.html` | Macros de pantalla (botones, campos, tablas, avisos…). Cada una documentada en su cabecera. |
| `app/templates/_iconos.html` | Juego de íconos propio y la macro `icono()`. |
| `app/templates/_suelta.html` | Base de las páginas sin sesión (Entrar, primer uso, error sin sesión). |
| `app/templates/_documento.html` | Base de todo documento para imprimir (carta y media carta). |
| `app/templates/login.html`, `primer_uso.html`, `error.html` | Entrar, primer uso en 3 pasos y página de error. |
| `app/templates/ayuda.html` | Ayuda: página completa y panel lateral. Los temas largos van en `app/templates/ayuda/<tema>.html`. |
| `app/templates/muestra.html`, `imprimir_muestra.html` | Muestra del sistema y documento de muestra. |
| `app/static/js/app.js` | Núcleo de JavaScript: dinero, fechas, pedidos, avisos, diálogos, teclado, pistola, buscador y utilidades. Índice en su primer comentario. |
| `app/templates/_dialogos.html` | Diálogos y avisos de todo el programa (confirmación, «Su sesión terminó», «Mi contraseña», «Cambiar de persona», visor, panel de ayuda) y los íconos que usa el JavaScript. |
| `app/templates/_buscador.html` | Buscador de la barra superior. |
| `app/static/js/modales.js`, `app/templates/_modales.html` | Soportes y editor de movimiento: dos diálogos que abren varias pantallas (sección 21). |
| `app/web/comun.py` | `render()` y su contrato, el menú, `pagina()` (Servicios compartidos). |
| `tests/navegador/pruebas-nucleo.html` | Pruebas de las funciones de `app.js` en el navegador (solo para desarrollo; el programa no la sirve; sección 26). |
| `tests/test_base_visual.py`, `tests/test_dialogos_base.py` | Pruebas de la base: íconos, reglas de las plantillas, páginas que deben verse, piezas que encajan entre sí. |
| `tests/test_reglas_del_programa.py` | Las reglas de la sección 25 en todos los archivos de `app/`: sin `style=`, sin los cuadros del navegador, sin pestañas ni ventanas nuevas, sin marcas de trabajo pendiente ni lo que se retiró. |

Lo propio de una pantalla va en `static/css/paginas/<pantalla>.css` y `static/js/<pantalla>.js`. Si a una
pantalla le falta una clase o una función común, se pide (a Base visual las clases y plantillas comunes; a
Interacción lo de `app.js`) y se agrega a la base; no se copia ni se «arregla» en la hoja de la pantalla.

Por eso lo propio de Caja del día (`.dia-nav`, `.registro`, `.libro`, `.salidas`, `.cuadre`, `.debe-haber`…) está en
`css/paginas/caja.css`, lo de Inicio (`.hoy-cabeza`…) en `css/paginas/inicio.css` y lo de Informes (`.comparativo`…)
en `css/paginas/informes.css`, no en `sistema.css`.

## 2. Medidas de trabajo

- El programa corre en Edge, en modo aplicación y maximizado. El área real de la página es **1366 × 697** (el
  computador de la oficina) y **1920 × 1009**. Toda pantalla se revisa en los dos tamaños.
- A 1366 el contenido usa todo el ancho. A 1920 se centra con un máximo de **1480 px**: el lienzo sobra por igual a
  los dos lados, nunca en uno solo.
- Bajo 1100 px (ventana sin maximizar) la barra lateral se pliega a sus íconos; bajo 900 px se esconden el negocio y
  la fecha de la barra superior.
- Módulo de 4 px. Radios de 2, 4 y 6 px. Filetes de 1 px. Sombra solo en lo que flota (menús, diálogos, avisos
  flotantes, panel de ayuda).
- Alturas: control normal **36 px**; barras densas y controles pequeños (`btn-s`, `entrada-s`) 32 px; registro de la
  caja y Entrar 44 px. Ningún control mide menos de **32 px** fuera de una tabla (dentro, 28 px).
- Letra: lo que se lee y se escribe (celdas, campos, botones) va en **14 px**; los rótulos de campo, las notas y los
  controles pequeños, en 13 px; la ayuda bajo un campo y los rótulos de columna (en mayúsculas), en 12 px.
- Instrument Sans, solo **400** y **700**. Escala corta: 12, 13, 14, 16, 20 y 28 px (11 solo en papel).

## 3. Pantalla mínima completa

Los gastos de hoy: una lista que se carga del programa (con «cargando», vacío y error con «Reintentar»), un botón
principal con atajo, un diálogo para registrar con campo de dinero, el aviso al guardar y el total. Se probó en el
programa (servidor de prueba, datos de copia) con teclas reales, a 1366 × 697 y a 1920 × 1009: abre con su título,
Ctrl+G abre el diálogo y el foco entra al primer campo, Escape sin nada escrito lo cierra y el foco vuelve al botón,
Enter sin concepto deja la frase en el diálogo, el valor se escribe con puntos de mil, Escape con algo escrito
pregunta «¿Descartar lo que escribió?» y Escape en la pregunta vuelve con lo escrito, Enter guarda (aviso «Gasto
registrado» con el concepto y «$ 12.500»), la lista se recarga y el total cambia, sin errores de JavaScript.

### 3.1 La ruta

En el módulo del área (`app/web/<area>.py`, cuyo `router = APIRouter(dependencies=[Depends(usuario_actual)])` ya
exige sesión):

```python
@router.get("/ejemplo", response_class=HTMLResponse)
def pagina_ejemplo(request: Request):
    return comun.render(request, "ejemplo.html", "ejemplo", "Gastos")
```

Los nombres (`/ejemplo`, `ejemplo.html`, `js/ejemplo.js`) son los de la prueba: use los de su pantalla.

Una pantalla del menú usa `comun.pagina(request, "<clave>")`: toma la plantilla `<clave>.html` y el título del
menú, y si el cajero no puede ver esa pantalla (sus permisos) lo lleva a la caja con el aviso de por qué. Toda otra
página o documento que el cajero no pueda ver hace lo mismo con `return comun.ir_sin_permiso("<casilla>")`
(`/caja?sin-permiso=<casilla>`: `base.html` muestra «No tiene permiso para ver … Si lo necesita, pídale a la
administradora que se lo habilite en Configuración.», la frase de la API, y la quita de la dirección). Lo demás
(menú, título fuera del menú, `tests/rutas/`) está en `docs/ESTRUCTURA.md` §7.

`render()` entrega a toda plantilla: `usuario`, `es_admin`, `menu`, `pagina`, `titulo`, `negocio`, `hoy`
(AAAA-MM-DD), `ahora` (AAAA-MM-DD HH:MM:SS), `version`, `permisos` (lo que puede ver esta persona: `informes`,
`bancos`, `movimientos`, `cartera`), `copia` (última copia de seguridad) y `request`, más lo propio de la pantalla
(`comun.render(request, …, dia=dia, filas=filas)`). `negocio` escrito solo (`{{ negocio }}`) da el nombre y trae
`nombre`, `nit`, `direccion`, `telefono`, `ciudad`, `correo`, `responsable`, `pie_documentos` y `descripcion`.

Filtros: `|pesos`, `|fecha_corta`, `|fecha_larga`, `|marca_tiempo`, `|valor_en_letras`. Archivos estáticos siempre
con `estatico('js/ejemplo.js')` (nunca `/static/...` escrito a mano).

### 3.2 La plantilla: `app/templates/ejemplo.html`

```jinja
{#- Pantalla mínima de ejemplo (docs/INTERFAZ.md §3): los gastos de hoy, con carga, vacío, error, tabla, diálogo
    para registrar y aviso. El comportamiento está en static/js/ejemplo.js. -#}
{%- extends "base.html" -%}
{%- from "_componentes.html" import boton, boton_icono, encabezado_seccion, campo, campo_dinero, cargando, vacio, fallo -%}
{%- from "_iconos.html" import icono -%}

{% block scripts %}<script src="{{ estatico('js/ejemplo.js') }}"></script>{% endblock %}
{% block encabezado_nota %}<span class="nota">{{ (hoy|fecha_larga)|capitalize }}</span>{% endblock %}
{% block ayuda %}{% endblock %}
{% block acciones %}
{#- El encabezado queda fuera del x-data de la hoja: el botón avisa con un evento y la hoja lo escucha #}
{{ boton('Registrar gasto', 'principal', ico='mas', atajo='Ctrl+G',
         atributos={'x-data': '', '@click': "$dispatch('registrar-gasto')"}) }}
{% endblock %}

{% block contenido %}
<section class="hoja" x-data="gastosDeHoy" @registrar-gasto.window="abrir()" aria-labelledby="t-gastos">
  <div class="seccion seccion-plana">
    {{ encabezado_seccion('Gastos de hoy', id='t-gastos') }}
    <template x-if="carga.lento && !filas.length">{{ cargando('Cargando los gastos…') }}</template>
    <template x-if="carga.error">{{ fallo('No se pudieron cargar los gastos', atributos={'@click': 'cargar()'}) }}</template>
    <template x-if="carga.vacio && !carga.error">
      {% call vacio('Todavía no hay gastos hoy', 'Lo que registre aparece aquí.', ico='recibo') %}
        {{ boton('Registrar gasto', 'secundario', ico='mas', atributos={'@click': 'abrir()'}) }}
      {% endcall %}
    </template>
    <table class="tabla" x-show="filas.length">
      <thead><tr><th scope="col">Concepto</th><th scope="col">Pagado con</th><th scope="col" class="cifra">Valor</th></tr></thead>
      <tbody>
        <template x-for="m in filas" :key="m.id">
          <tr><td x-text="m.descripcion"></td><td class="gris" x-text="m.cuenta"></td><td class="cifra" x-pesos="m.valor"></td></tr>
        </template>
      </tbody>
      <tfoot><tr><td colspan="2">Total</td><td class="cifra" x-pesos="total()"></td></tr></tfoot>
    </table>
  </div>

  <div class="velo" hidden x-dialogo="abierto" x-dialogo:cambios="!!(form.descripcion || form.valor)">
    <div class="dialogo dialogo-angosto" aria-labelledby="dlg-gasto-titulo">
      <div class="dialogo-cabeza">
        <h2 id="dlg-gasto-titulo">Registrar gasto<small>Caja del {{ hoy|fecha_larga }}</small></h2>
        {{ boton_icono('cerrar', 'Cerrar', atajo='Esc', atributos={'data-cerrar': ''}) }}
      </div>
      <div class="dialogo-cuerpo formulario">
        {{ campo('concepto', 'Concepto', ejemplo='Papelería, transporte, servicios…', atributos={'x-model': 'form.descripcion'}) }}
        {{ campo_dinero('valor', 'Valor', modelo='form.valor') }}
        <div class="campo">
          <label for="cuenta">Pagado con</label>
          <select class="entrada" id="cuenta" x-model.number="form.cuenta_id">
            <template x-for="c in cuentas" :key="c.id"><option :value="c.id" x-text="c.nombre"></option></template>
          </select>
        </div>
        <p class="campo-error" role="alert" x-show="error">{{ icono('error') }}<span x-text="error"></span></p>
      </div>
      <div class="dialogo-pie">
        {{ boton('Cancelar', 'secundario', atributos={'data-cerrar': ''}) }}
        {{ boton('Registrar gasto', 'principal', atajo='Enter',
                 atributos={'data-principal': '', '@click': 'guardar()', ':disabled': 'enviando'}) }}
      </div>
    </div>
  </div>
</section>
{% endblock %}
```

### 3.3 El JavaScript: `app/static/js/ejemplo.js`

```js
/* Pantalla mínima de ejemplo (docs/INTERFAZ.md §3): los gastos de hoy.
   Se carga en el bloque «scripts» de la plantilla, antes de Alpine: registra el componente en alpine:init. */
document.addEventListener('alpine:init', () => {
  Alpine.data('gastosDeHoy', () => ({
    carga: estadoCarga(), filas: [], cuentas: [],
    abierto: false, enviando: false, error: '', token: '',
    form: { descripcion: '', valor: null, cuenta_id: null },

    init() {
      this.cargar();
      alRecuperarFoco(() => this.cargar(), 60);           // al volver a la ventana, datos frescos
    },

    async cargar() {
      const hoy = hoyISO();
      const r = await this.carga.correr(
        () => api(`/api/movimientos?desde=${hoy}&hasta=${hoy}&tipo=gasto`, { unico: 'gastos-de-hoy' }),
        { vacio: r => !r.filas.length });
      if (r) this.filas = r.filas;                         // undefined: falló o llegó una carga más nueva
    },

    total() { return this.filas.reduce((suma, m) => suma + m.valor, 0); },

    async abrir() {
      if (!this.cuentas.length) this.cuentas = (await api('/api/catalogos')).cuentas;
      this.form = { descripcion: '', valor: null, cuenta_id: this.cuentas.length ? this.cuentas[0].id : null };
      this.error = '';
      this.token = tokenEnvio();                           // un envío: el reintento lleva el mismo y no duplica
      this.abierto = true;
    },

    async guardar() {
      if (this.enviando) return;
      if (!this.form.descripcion.trim()) { this.error = 'Escriba el concepto del gasto.'; return; }
      if (!this.form.valor) { this.error = 'Escriba el valor del gasto.'; return; }
      this.enviando = true;
      this.error = '';
      try {
        const m = await api('/api/movimientos', { method: 'POST', body: {
          fecha: hoyISO(), tipo: 'egreso', valor: this.form.valor, cuenta_id: this.form.cuenta_id,
          descripcion: this.form.descripcion.trim(), token_envio: this.token } });
        this.abierto = false;
        avisar('Gasto registrado', { detalle: `${m.descripcion} · ${pesos(m.valor)}` });
        window.dispatchEvent(new CustomEvent('movimiento-guardado', { detail: m }));   // el menú recuenta pendientes
        this.cargar();
      } catch (e) {
        if (e.status === 400 || e.status === 422) this.error = e.message;   // la frase del servidor, en el diálogo
        else avisarError(e);                                                 // mismo token: reintentar no duplica
      } finally {
        this.enviando = false;
      }
    },
  }));
});
```

### 3.4 Lo que hay que notar

- **Sin `defer`** en el `<script>` de la pantalla: Alpine llega después (con `defer`) y ya encuentra el componente.
- **Encabezado fuera del `x-data`.** Los bloques `acciones` y `encabezado_nota` quedan fuera de la hoja; un botón
  del encabezado avisa con un evento (`$dispatch`) y la hoja lo escucha (`@registrar-gasto.window`).
- **El atajo escrito en el botón basta** (`atajo='Ctrl+G'`): el núcleo pulsa el botón visible con esa tecla. No hace
  falta `Atajos.registrar`.
- **Cargar**: `estadoCarga()` lleva cargando, lento (más de 0,4 s), error y vacío. «Reintentar» llama a `cargar()`
  (no a `carga.reintentar()`, que repite el pedido pero no pone los datos en la pantalla).
- **El diálogo**: `x-dialogo` lo pone en la pila (Escape, Tab adentro, foco de vuelta), `x-dialogo:cambios` hace que
  Escape pregunte antes de descartar, `data-principal` es el botón que pulsa Enter, `data-cerrar` cierra sin preguntar.
- **El envío**: `tokenEnvio()` al abrir; el doble Enter o el reintento después de «Su sesión terminó» no duplica el
  gasto. Los errores de validación (400, 422) quedan en el diálogo; los demás, en un aviso.
- **Al guardar**: aviso con el dato concreto, evento `movimiento-guardado` (el menú recuenta pendientes) y recarga.
- **Notas con datos, no con explicaciones**: junto a un título va un dato (la fecha, «24 registros», «Caja del lunes
  7 de diciembre de 2026»), nunca una frase que explique la pantalla.
- `{% block ayuda %}{% endblock %}` quita el «?» solo porque el ejemplo no tiene tema de ayuda. Una pantalla de
  verdad lo deja y escribe su tema (sección 23).

### 3.5 Datos que llegan con la página

Cuando la pantalla no necesita JavaScript propio, los datos llegan con la ruta y la plantilla usa las macros. Esta
plantilla (`ejemplo_dia.html`) se probó con datos fijos, a los dos tamaños: franja con la cifra final aparte, tabla
con el total en el pie, Ctrl+P abre el documento y «Volver» regresa, y el vacío cuando no hay ventas. El botón de
imprimir lleva aquí al documento de muestra; en su pantalla, a su documento (`/imprimir/<documento>`).

```python
# ventas: [{guia, cliente, valor}, …] como las dé el servicio del área
return comun.render(request, "ejemplo_dia.html", "ejemplo-dia", "Resumen del día",
                    dia=hoy_local(), filas=ventas, vendido=sum(v["valor"] for v in ventas), gastos=gastos)
```

```jinja
{#- Pantalla con los datos en la página (docs/INTERFAZ.md §3.5): el resumen de un día, sin JavaScript propio. -#}
{%- extends "base.html" -%}
{%- from "_componentes.html" import boton, encabezado_seccion, franja, tabla, dinero, vacio -%}

{% block encabezado_nota %}<span class="nota">{{ (dia|fecha_larga)|capitalize }}</span>{% endblock %}
{% block ayuda %}{% endblock %}
{% block acciones %}
{{ boton('Imprimir el resumen', 'secundario', ico='imprimir', atajo='Ctrl+P',
         href='/imprimir/muestra?volver=/ejemplo-dia', atributos={'data-imprimir': ''}) }}
{% endblock %}

{% block contenido %}
<section class="hoja" aria-labelledby="t-cifras">
  <div class="seccion">
    {{ encabezado_seccion('Cifras del día', id='t-cifras') }}
    {{ franja([{'rotulo': 'Vendido', 'valor': vendido, 'nota': filas|length ~ (' guía' if filas|length == 1 else ' guías')},
               {'rotulo': 'Gastos', 'valor': gastos},
               {'rotulo': 'Queda en la caja', 'valor': vendido - gastos, 'final': True}], etiqueta='Cifras del día') }}
  </div>
  <div class="seccion seccion-plana">
    {{ encabezado_seccion('Ventas', nota='En orden de hora') }}
    {%- if filas %}
    {% call tabla('Ventas del día', [{'titulo': 'Guía'}, {'titulo': 'Cliente'}, {'titulo': 'Valor', 'clase': 'cifra'}],
                  pie=[{'texto': 'Total', 'columnas': 2}, {'dinero': vendido, 'total': True, 'clase': 'cifra'}]) %}
      {%- for v in filas %}
      <tr><td class="num">{{ v.guia }}</td><td>{{ v.cliente or '—' }}</td><td class="cifra">{{ dinero(v.valor) }}</td></tr>
      {%- endfor %}
    {% endcall %}
    {%- else %}
    {{ vacio('Todavía no hay ventas este día', 'Las guías que se registren en la caja aparecen aquí.', ico='recibo') }}
    {%- endif %}
  </div>
</section>
{% endblock %}
```

## 4. Lo que pone `base.html`

| Bloque | Para qué |
|---|---|
| `titulo` | Texto de la pestaña. Por defecto, el título de la pantalla. |
| `estilos` | `<link>` a `css/paginas/<pantalla>.css`. |
| `scripts` | `<script>` de la pantalla, **sin `defer`** (Alpine llega después y ya los encuentra). |
| `pagina_clase` | Clases extra de `<main>`: `pagina-fija` si la pantalla no se desplaza entera. |
| `banda` | Banda de borde a borde bajo la barra superior: día que no es hoy, día o mes cerrado (macro `banda`). |
| `encabezado` | Texto del título, dentro del `<h1>`. Por defecto el del menú: no lo cambie. |
| `encabezado_nota` | Lo que va junto al título: una nota corta o un estado (`<span class="nota">…</span>`). |
| `ayuda` | El «?» que abre la ayuda de la pantalla en el panel lateral. Vacíelo solo si la pantalla no tiene ayuda. |
| `acciones` | Botones a la derecha del título. Uno solo puede ser el principal. |
| `contenido` | El cuerpo: una o varias `<section class="hoja">`, que el contenedor separa solo. |

Orden fijo de `<head>`: `css/sistema.css`, bloque `estilos`, `js/app.js`, `js/modales.js`, bloque `scripts` y al
final `vendor/alpine.min.js` con `defer`. Antes de `</body>`: `_modales.html` y `_dialogos.html`. El buscador
(`_buscador.html`) va en la barra superior. Nada de esto se repite en las pantallas.

- La barra lateral sale de `menu` (tres grupos: Operación, Libros, Administración, ya filtrados por rol y por los
  permisos del cajero) y marca la pantalla con `aria-current="page"`. Junto a «Inicio» va el número de pendientes
  (`data-pendientes`), que llena `app.js`. Al pie, la última copia de seguridad (`copia`) y la versión. Si se hace o
  se recupera una copia sin cambiar de pantalla, el pie se pone al día con el evento `copias-cambiadas` en `window`
  (`detail: {fecha_hora, cuando}`, `cuando` como «hoy, 10:29 a. m.»; lo manda `config_copias.js`): copia al día,
  sin alerta, también si antes decía «Sin copia de seguridad».
- El menú de la persona (arriba a la derecha) trae «Mi contraseña» (`/configuracion/mi-clave`; con JavaScript abre
  el cuadro de `abrirMiClave()`), «Cambiar de persona» y «Salir» (formulario POST a `/salir`).
- `main.pagina` es lo que se desplaza y está posicionada (`position: relative`, sin `z-index`): lo absoluto sin otro
  padre posicionado (la casilla escondida de un interruptor, un `.oculto-visual`) se mide contra ella y no alarga el
  documento. Las pantallas no necesitan ponerlo en su hoja.
- Con la variable `panel` la misma plantilla sale para el panel de ayuda (sección 23): sin barras, sin `app.js` ni
  Alpine; solo `sistema.css`, `estilos`, `scripts` y `contenido`.

## 5. Hojas, secciones y columnas

La página es un lienzo color papel; el trabajo va en **hojas** blancas sin sombra. Dentro, la jerarquía la ponen los
títulos y los filetes, no las cajas.

```html
<section class="hoja">
  <div class="seccion">…</div>                         <!-- título + contenido, con sangría de 20 px -->
  <div class="seccion">…</div>                         <!-- entre dos secciones va un filete -->
  <div class="columnas columnas-7-5">                  <!-- columnas separadas por un filete vertical -->
    <div class="seccion">…</div><div class="seccion">…</div>
  </div>
  <div class="seccion seccion-plana">…</div>           <!-- tabla de borde a borde: el título conserva la sangría -->
  <div class="hoja-pie">… <div class="fin">botones a la derecha</div></div>
</section>
```

- `encabezado_seccion(titulo, nota, nivel, id)` arma la cabeza de una sección; con `{% call %}` lo de adentro va a
  la derecha.
- `columnas` (mitades), `columnas-5-7` y `columnas-7-5`.
- `pagina-fija` (en el bloque `pagina_clase`) + `hoja hoja-trabajo`: la pantalla no se desplaza; la hoja ocupa el
  alto que queda y cada zona interna lleva su propio desplazamiento (`.desplaza`). Es la forma de la caja.
- Entre hermanos no hay márgenes: el espacio lo pone el contenedor con `gap` (`pagina-cuerpo`, `formulario`,
  `muestra-fila`…). Si necesita separar dos cosas, use o pida un contenedor.

## 6. Disposiciones de página

Cuatro formas de repartir una pantalla. Todas usan el ancho completo a 1366 y respetan el máximo de 1480 a 1920.

| Clase | Forma | Pantallas |
|---|---|---|
| `disp-lista-detalle` | La lista a la izquierda; el elegido a la derecha, quieto mientras la lista se desplaza (400 px; 480 a 1920). | Movimientos, Clientes, Cartera |
| `disp-formulario-lista` | El formulario fijo a la izquierda (360 px; 400 a 1920) y lo registrado a la derecha. | Bancos y Nequi, categorías, usuarios |
| `disp-informe` | Filtros arriba y el informe a todo el ancho; `tabla-informe` no se estira de más. | Informes |
| `disp-pasos` | La lista de pasos (`ol.pasos`, `aria-current="step"`, `li.es-hecho`) a la izquierda y el paso actual a la derecha; `paso-acciones` al pie. | Importar Excel |

Piezas que las acompañan:

```html
<div class="filtros">                                   <!-- barra de filtros: primera cosa de la hoja -->
  {{ campo('desde', 'Desde', desde, tipo='date') }} …
  <div class="fin">{{ boton('Quitar filtros', 'fantasma') }}</div>
</div>

<div class="disp-lista-detalle">
  <section class="hoja">…la lista…</section>
  <aside class="hoja detalle" aria-labelledby="d-titulo">
    <div class="detalle-cabeza"><h2 id="d-titulo">Venta a crédito<small>Guía 2936950301165</small></h2>
      {{ boton_icono('cerrar', 'Cerrar el detalle') }}</div>
    <div class="detalle-cuerpo">
      <dl class="datos"><dt>Cliente</dt><dd>Tomás Ejemplo Rincón</dd><dt>Valor</dt><dd class="cifra">{{ dinero(13000) }}</dd></dl>
    </div>
    <div class="detalle-pie">{{ boton('Anular', 'peligro', ico='anular') }}<div class="fin">{{ boton('Editar', 'secundario', ico='lapiz') }}</div></div>
  </aside>
</div>
```

## 7. Componentes (macros)

`{% from "_componentes.html" import … %}`. Cada macro está documentada en su cabecera; todas se ven en `/muestra`.
Lo que no es parámetro (Alpine, `data-*`, `id`) va en `atributos`, un dict: `{'@click': 'guardar()'}`.

| Macro | Úsela para | Notas |
|---|---|---|
| `dinero(valor, total=False)` | Toda cifra de dinero. | «$ 1.234.567», «− $ 19.000», «$ 0» en gris, «—» sin dato. `total=True`: doble subrayado contable (el total final, uno por bloque). |
| `encabezado_seccion(titulo, nota, nivel, id)` | Cabeza de cada sección. | Con `call`, acciones a la derecha. |
| `franja(cifras, compacta, etiqueta)` / `cifra(...)` | Las 3 a 6 cifras de arriba de una pantalla. | Rótulo arriba, cifra abajo, filetes entre ellas. `final=True` cierra la franja a la derecha. `'dinero': False` para conteos. Nunca tarjetas. |
| `boton(texto, tipo, ico, atajo, tam, href, inactivo, cargando)` | Toda acción. | `tipo`: `principal` (uno por pantalla), `secundario`, `peligro`, `peligro-lleno` (solo en la confirmación), `fantasma` (barra, fila, sección), `enlace`. Con `href` navega; sin `href` hace. El atajo va escrito dentro: `atajo='Ctrl+P'` (sección 18). `tam='s'`: 32 px. |
| `boton_icono(ico, etiqueta, ...)` | Acciones que se entienden por el ícono (cerrar, editar en una fila, mes anterior). | `etiqueta` es obligatoria: la lee el lector de pantalla y sale al pasar el cursor. |
| `campo(nombre, etiqueta, valor, tipo, ayuda, error, opcional, ejemplo, inactivo)` | Texto, fecha (`tipo='date'`), número, área de texto (`tipo='textarea'`). | Rótulo siempre visible y unido al campo. `ayuda`: una frase. `error`: qué pasó y cómo arreglarlo. «opcional» se marca; lo obligatorio no. |
| `campo_dinero(nombre, etiqueta, valor, modelo, negativo)` | Todo valor en pesos que se escribe. | «$» fijo a la izquierda, cifra a la derecha. Con `modelo` usa `x-dinero` (sección 17): puntos de mil al escribir; el modelo recibe el entero. |
| `selector(nombre, etiqueta, opciones, elegida, vacia)` | Elegir de una lista (cuenta, categoría). | `opciones`: `[('1', 'Efectivo'), …]` o `['Efectivo', …]`. |
| `casilla(...)`, `interruptor(...)` | Sí/no. El interruptor, para lo que se enciende y se apaga (copia automática). | `radio=True` en `casilla` da una opción de un grupo. |
| `segmentado(nombre, etiqueta, opciones, elegida, tam)` | Una entre 2 a 4 opciones a la vista (Día, Mes, Año). | Son radios de verdad. |
| `pestanas(etiqueta, opciones, activa)` | Vistas de una misma lista (Todos, Ventas, Gastos). | El tercer valor de cada opción es la cuenta. La pantalla escribe los paneles `panel-<clave>`. |
| `estado(texto, tipo, nota)` | Estado de una caja, un día, un crédito. | Punto de color y una palabra. `bien`, `alerta`, `error`, `activo` o neutro. Nunca píldoras. |
| `aviso(texto, tipo, titulo)` | Mensaje dentro de una hoja o un diálogo. | `info`, `bien`, `alerta`, `error` (este se anuncia de inmediato). Con `call`, acciones a la derecha. |
| `banda(texto, tipo, ico)` | Lo que afecta a toda la pantalla: día que no es hoy, día o mes cerrado. | Va en el bloque `banda`. `alerta`, `info`, `cerrado`. |
| `vacio(titulo, texto, ico)` | Lista sin resultados o pantalla sin datos todavía. | Dice qué pasa y, en el `call`, el botón que lo resuelve. |
| `cargando(texto)` | Mientras llegan los datos. | Con `table.tabla.tabla-cargando` y `span.hueso` se dibujan renglones de espera. |
| `fallo(titulo, texto, atributos, error)` | No se pudo cargar. | Siempre trae «Reintentar» (`atributos={'@click': 'cargar()'}`). El párrafo dice la frase del error de la carga (`carga.error` de `estadoCarga()`: sesión terminada, sin permiso, sin conexión, lo que explicó el programa) y, si no la hay, `texto`. Si el estado tiene otro nombre: `error='$data.cargaDif && $data.cargaDif.error'`; `error=None`, texto fijo. |
| `tabla(etiqueta, columnas, pie, fija, densidad, desplaza)` | Toda lista de renglones. | Encabezado y totales fijos al desplazar. Columnas de cifras con `'clase': 'cifra'`; en el pie, `'columnas': 2` une celdas. |
| `paginador(pagina, paginas, total, por_pagina, url, que)` | Listas de más de una página. | «1–50 de 1.284 movimientos». |
| `menu_mas(opciones, etiqueta, id, solo_icono)` | Acciones poco usadas de una barra o un renglón. | Usa `menuDesplegable` de app.js: flechas, Inicio, Fin, Escape. |

Rejilla de formulario: `.formulario` con `formulario-2` o `formulario-3`. Un campo con `clase='todo'` ocupa el
renglón entero; con `clase='doble'`, dos columnas. `doble` solo fija dónde termina, así que se combina con una clase
que fija dónde empieza (`.editor-fila` empieza renglón) en vez de anularla.

Clases de tabla que no tienen macro: `tabla-compacta` (32 px), `tabla-libro`, `tabla-acciones-ocultas` (las acciones
de fila aparecen con el cursor o el foco), renglones `es-elegida`, `fila-nueva` (recién registrado), `fila-anulada`
(con `tachar` en las celdas de texto), `fila-total`; celdas `num` (números que no son dinero: guías, cédulas),
`gris`, `der`, `fuerte`, `celda-2` (dos renglones).

## 8. Piezas sin macro

Se escriben a mano con el marcado de `/muestra` (cópielo de `muestra.html`):

| Pieza | Clases | Notas |
|---|---|---|
| Estado de cuenta | `dl.cifras` (`cifras-rayadas`), `div.sangria`, `div.subtotal`, `div.total` | Sumas que se leen hacia abajo; el total con `dinero(…, total=True)`. |
| Lista con filete | `ul.lista-cifras`, `li.total`, `small` para la segunda línea | Saldos de las cuentas. |
| Forma de pago de la caja | `.pagos[role=radiogroup] > button.pago[role=radio][aria-checked]` con `span.tecla` | La tecla (F1, F2…) va escrita en el botón. |
| Calendario del mes | `.calendario`, `.calendario-cabeza`, `table.calendario-mes`, `button.cal-dia` (`es-hoy`, `es-elegido`, `es-futuro`, `es-vacio`), `.cal-num`, `.cal-total`, `.calendario-pie` | Punto de estado por día. |
| Pendientes | `ul.pendientes > li.pendiente` (`es-hecho`), `.punto`, `.pendiente-titulo`, `.pendiente-nota` | Un verbo, el dato que lo justifica y su botón. |
| Antigüedad de cartera | `table.tabla.antiguedad`, `th.c-tramo`, `th.c-total`, `td.es-vencido`, `tr.fila-total` | |
| Gráfica | `.grafica`, `.leyenda`, `.lectura` | Una escala, dos series en una sola tinta. |
| Diálogo | `.velo > .dialogo` (`dialogo-angosto`, `dialogo-ancho`), `.dialogo-cabeza`, `.dialogo-cuerpo`, `.dialogo-pie`; confirmación con `.confirmacion` y `.confirmacion-icono` | La forma la pone la base; el comportamiento, `x-dialogo` (sección 16). Ejemplo completo en la sección 3. |
| Menú | `.menu`, `.menu-opcion` (`es-peligro`), `.menu-separador`, `.menu-rotulo`, `.menu-nota` | Dentro de un `.ancla-menu`. |
| Aviso flotante | `.toasts > .toast` (`toast-alerta`, `toast-error`), `.toast-texto` | Los pone `avisar()` (sección 15); no se escriben en la plantilla. |
| Buscador global | `.buscador`, `.buscador-lista`, `.resultado`… | Es de `_buscador.html` (sección 19). |
| Panel lateral | `.panel-lateral`, `.panel-lateral-cabeza`, `.panel-lateral-cuerpo` | Lo arma `abrirAyuda()`. |
| Atajo de teclado | `span.tecla` | Dentro del botón o del texto de ayuda. |
| Ruta de carpeta o archivo | `.ruta` | Se parte donde haga falta para no salirse de su columna (`overflow-wrap: anywhere`). Sin caracteres invisibles en el texto: lo que se copia queda igual a lo escrito. |

## 9. Estados: foco, deshabilitado, cargando, vacío y error

- **Foco**: contorno turquesa de 2 px en todo lo que se alcanza con Tab. No se quita nunca (`outline: none` está
  prohibido). El primer Tab de cada pantalla es «Ir al contenido».
- **Bajo el cursor**: fondo `encima` en botones de texto, menús y renglones; borde más oscuro en campos.
- **Deshabilitado**: atributo `disabled` (o `aria-disabled="true"` en opciones de menú). Texto `tinta-inactiva`;
  explique en una nota por qué no se puede, si no es obvio.
- **Cargando**: en un botón, `boton(..., cargando=True)` (giro, se desactiva, el texto no cambia de lugar). En una
  zona, `cargando()` y renglones `hueso`, mostrados con `carga.lento` (sección 14).
- **Vacío**: `vacio()`, con el botón que lo resuelve.
- **Error**: en un campo, `error=` (marca `aria-invalid` y queda unido al campo); de una acción, `aviso(..., 'error')`
  o el aviso flotante de error; de una carga, `fallo()` con «Reintentar».
- Las clases `es-encima`, `es-foco` y `es-activo` existen para que `/muestra` enseñe esos estados quietos. En las
  pantallas los pone el navegador (`:hover`, `:focus-visible`) o el JavaScript (renglón elegido, resultado activo).

## 10. Cifras, dinero y fechas

- Una sola clase para las columnas de cifras: **`cifra`**, en el `<th>` y en cada `<td>` (alinea a la derecha, cifras
  tabulares, sin partirse). Para números que no son dinero: `num`.
- Dinero siempre con `dinero()` en plantillas, `|pesos` en Python, `pesos()` o `x-pesos` en JavaScript: «$ 1.234.567»;
  negativo «− $ 19.000» (menos tipográfico U+2212 y espacios no separables U+00A0); sin centavos. Los tres dan el
  mismo texto.
- Totales: filete fuerte encima. El total final de un bloque, con doble subrayado (`dinero(…, total=True)`).
- Fechas en tablas y campos: **dd/mm/aaaa** (`|fecha_corta`, `fechaCorta()`). En títulos: «martes 26 de agosto de
  2025» (`|fecha_larga`, `fechaLarga()`). Marcas de tiempo: «6 dic 2026, 2:04 p. m.» (`|marca_tiempo`,
  `marcaTiempo()`). Las funciones del navegador están en la sección 17.

## 11. Textos

Español de Colombia, de usted, frases cortas y concretas. Sin signos de exclamación ni emojis. Los botones dicen lo
que hacen con un verbo («Guardar gasto», «Cerrar la caja»), no «Aceptar» u «OK».

**Títulos = menú.** El título de cada pantalla es exactamente el de su opción del menú: Inicio, Caja del día, Buscar
guía, Cartera, Movimientos, Bancos y Nequi, Clientes, Informes, Importar Excel, Configuración, Ayuda.

Glosario (G18). Siempre estas palabras, con este sentido:

| Palabra | Qué es | No diga |
|---|---|---|
| **venta** | Guía cobrada en el momento (efectivo, Nequi o banco). | ingreso (en pantalla), recaudo |
| **crédito** | Guía que se entregó sin cobrar: queda por cobrar en Cartera. | fiado, deuda |
| **pago de crédito** | Lo que un cliente paga de lo que debía (todo o una parte). En totales: «Pagos de créditos». | abono, cobro, recaudo |
| **gasto** | Plata que sale para el negocio (papelería, transporte, servicios). | egreso (en pantalla), retiro |
| **entrega** | Plata que se le entrega a la propietaria. No es un gasto. | retiro, gasto |
| **traslado** | Plata que pasa de una cuenta a otra (efectivo a Nequi, por ejemplo). No es venta ni gasto. | transferencia, movimiento interno |
| **soporte** | Foto o archivo que sustenta un movimiento (una factura, un recibo). | adjunto, evidencia |
| **cuadre** | Comparar lo que debía haber con lo que se contó al cerrar la caja. | arqueo, conciliación |
| **saldo inicial** | Lo que tenía cada cuenta al empezar el día, antes de la primera venta («Saldos iniciales»). Las cuentas se crean, se renombran y se desactivan en Configuración › Cuentas. | saldo de partida |
| **copia de seguridad** | Copia de la base que guarda el programa, en este computador y fuera de él. | respaldo, backup |
| **Entrar** | Abrir la sesión con usuario y contraseña («Vuelva a entrar»). | ingresar, iniciar sesión |
| **Administrador**, **Cajero** | Los dos roles de quien usa el programa (Configuración › Usuarios y permisos). | admin, operador |

Más reglas:

- Mensajes de error: qué pasó y cómo seguir, sin culpar («La guía tiene 13 cifras. Revise el número.»).
- El separador « · » va pegado a lo anterior con un espacio no separable (`&nbsp;·` o `' · '`): un renglón
  nunca empieza con «·».
- Números de miles con punto: «1.284 movimientos». Plurales con `plural(n, 'guía', 'guías')` en JavaScript.

## 12. Íconos

```jinja
{% from "_iconos.html" import icono %}
{{ icono('imprimir') }}                     decorativo (aria-hidden)
{{ icono('alerta', 'ico-16') }}             16 px
{{ icono('cerrar', etiqueta='Cerrar') }}    con nombre propio (role="img")
```

Nombres: inicio, caja, buscar-guia, cartera, movimientos, banco, clientes, informes, importar, configuracion, ayuda,
anterior, siguiente, arriba, abajo, cerrar, menu, mas, menos, mas-opciones, buscar, lapiz, papelera, deshacer,
refrescar, imprimir, descargar, subir, clip, camara, escaner, carpeta, calendario, usuario, salir, candado,
candado-abierto, llave, alerta, info, error, bien, comprobado, anular, reloj, filtro, ordenar, copiar, enlace, ojo,
ojo-tachado, documento, recibo, pistola, teclado, billete, respaldo, flecha-derecha. Siguen sirviendo los nombres
anteriores: guia, guias, editar, adjuntar, agregar, flecha-der, bajar, cuentas.

Desde JavaScript: `x-icono="ver ? 'ojo-tachado' : 'ojo'"` en un `<svg class="ico" viewBox="0 0 20 20">`, o
`iconoSVG('alerta')`. Solo sirven los de la lista `#iconos-js` de `_dialogos.html` (agregue ahí el que falte).

Para agregar uno: cuadrícula de 20 × 20, trazo de 1,5 px, extremos redondeados, sin relleno; se dibuja en
`_iconos.html` (lo hace Base visual). No se usan caracteres como íconos (◀ ▶ ☰ × ▲ ▼).

---

# JavaScript común

Lo escribe y lo mantiene Interacción: `app/static/js/app.js` (el núcleo; el índice está en su primer comentario),
`app/static/js/modales.js` (soportes y editor de movimiento), `app/templates/_dialogos.html` y
`app/templates/_buscador.html`.

## 13. Reglas

Todo lo de esta parte ya existe en cada página que extiende `base.html`: no hace falta importar nada. Una pantalla
pone su JavaScript en `{% block scripts %}` (se carga antes de Alpine) y registra sus componentes en
`document.addEventListener('alpine:init', () => Alpine.data('caja', () => ({ ... })))` (sección 3.3).

Si algo de esto hace falta, se pide y se agrega al núcleo:

- Nada de `confirm()`, `prompt()` ni `alert()`: `confirmar()` y `avisar()`.
- Nada de `fetch()` suelto para datos: `api()` (mensajes en español, sesión vencida, respuestas viejas).
- Nada de `window.open` ni `target="_blank"`: el núcleo ya convierte un `_blank` que quede en visor, impresión o la
  misma ventana (sección 20).
- Nada de fechas con `toISOString()` (es UTC: a las 7 p. m. ya da el día siguiente): `hoyISO()`, `sumarDias()`.
- Nada de `innerHTML` con datos: `x-text`, `x-pesos`, `x-resaltado`.
- Nada de `style="…"` en las plantillas ni en el HTML que arma el JavaScript (lo revisan `tests/test_base_visual.py`
  y `tests/test_reglas_del_programa.py` en todo el programa; ver la sección 26): la clase se pide a Base visual.

## 14. Pedir datos al programa

### `api(url, opciones)`: la respuesta, ya leída

```js
const dia = await api('/api/caja/2026-12-06');                                   // GET, JSON ya leído
const m = await api('/api/movimientos', { method: 'POST', body: { valor: 15000, guia: '606455600825' } });
await api('/api/adjuntos', { method: 'POST', form: formData });                   // archivos (FormData)
const r = await api('/api/buscar?q=606', { unico: 'buscador' });                  // cancela el pedido anterior igual
await api('/api/pendientes/conteo', { sesion: false });                           // de fondo: si la sesión venció, calla
```

- Opciones: `method`, `body` (objeto → JSON; un `FormData` también sirve), `form`, `headers`, `signal`,
  `unico: 'clave'` (solo GET: aborta el pedido anterior con la misma clave; el viejo termina con un error `.viejo`
  que `avisarError` ignora) y `sesion: false`.
- Responde el JSON leído, el texto si no es JSON, o `null` con 204.
- **Sesión vencida (401)**: no salta a `/login`. Abre «Su sesión terminó» con el nombre de la persona; al escribir la
  contraseña (`POST /api/sesion/ingresar`) repite **el mismo pedido** (mismo cuerpo, mismo `token_envio`) y la
  pantalla sigue como estaba. Si varios pedidos fallan a la vez, el diálogo sale una sola vez y todos se repiten.
  «Otro usuario» lleva a `/login?vencida=1&volver=<ruta actual>`. Si la persona cancela, el pedido falla con
  `.sesion`.
- **Sin conexión**: «No hay conexión con el programa. Ciérrelo y ábralo de nuevo.» (`Mensajes.sinConexion`).
- **Mes o día cerrado (423)**: la frase del servidor dice qué está cerrado y quién lo reabre («Mayo de 2025 está
  cerrado desde el 6 de diciembre de 2026. Para cambiarlo, la administradora debe reabrir el mes en Informes.»);
  muéstrela tal cual (`avisarError(e)` o junto al formulario).

### `ErrorApi`

Lo que lanza `api()`: `e.message` (frase lista para mostrar: el `detail` del servidor, o `detail.mensaje`, o una
frase según el estado), `e.status` (0 sin conexión), `e.detalle` (el `detail` tal como vino, objeto incluido: por
ejemplo los datos de un 409 de guía repetida), `e.url` y, según el caso, `e.sinConexion`, `e.sesion`, `e.viejo`.

```js
try {
  await api('/api/movimientos', { method: 'POST', body: datos });
} catch (e) {
  if (e.status === 409) this.repetida = e.detalle;        // {mensaje, movimiento…}: la pantalla decide
  else if (e.status === 400 || e.status === 422) this.error = e.message;   // junto al campo
  else avisarError(e);
}
```

Una promesa rechazada con `ErrorApi` que nadie atiende se muestra sola como aviso de error (nunca un error mudo),
pero en un formulario el error va junto al campo.

### `tokenEnvio()`: un envío no se duplica (SER-01)

Todo lo que **crea** un movimiento manda `token_envio`. El token se crea al abrir el formulario; un reintento del
mismo envío (doble clic, Enter repetido, sesión vencida, «Reintentar») lleva el mismo y el programa no duplica; se
renueva al abrir el formulario otra vez (o después de guardar bien, si el formulario sigue abierto). Ejemplo completo
en la sección 3.3.

`modales.js` lo manda en lo que crea un soporte (subir, escanear, traer de la carpeta de escaneos): un token por cada
vez que la persona lo pide. El servidor lo usa también ahí: un reintento del mismo envío devuelve los soportes que ya
guardó (`adjuntos.token_envio`, IS-4). El editor no lo necesita: solo cambia un movimiento que ya existe (`PUT`).

### `ultimoPedido(clave)`: descartar respuestas viejas (FRO-07)

```js
async cargar() {
  const p = ultimoPedido('movimientos');
  const r = await api(`/api/movimientos?desde=${this.desde}`);
  if (!p.vigente()) return;          // llegó después una respuesta más nueva: esta no pisa nada
  this.filas = r.filas;
}
```

### `estadoCarga()`: cargando, error con «Reintentar» y vacío (G7)

```js
carga: estadoCarga(), filas: [],
async cargar() {
  const r = await this.carga.correr(() => api('/api/movimientos?' + q), { vacio: r => !r.filas.length });
  if (r) this.filas = r.filas;      // undefined si falló o si la reemplazó una carga más nueva
},
```

En la plantilla: `carga.cargando`, `carga.lento` (pasaron 0,4 s: muestre el giro), `carga.error` (frase),
`carga.vacio` y `carga.listo`. El «Reintentar» de `fallo()` llama a `cargar()`: `carga.reintentar()` repite el
último pedido y devuelve la respuesta, pero no la pone en la pantalla.

### `descargar(url, nombre?)`

Descarga un Excel, una copia o un soporte sin salir de la pantalla: aviso «Preparando la descarga…», luego «Archivo
descargado» o «No se pudo descargar el archivo» con «Reintentar» (nunca una página técnica). Si la sesión venció,
pide la contraseña y sigue. Devuelve `true` si se descargó.

### `Sesion`

`Sesion.datos()` → `{usuario: {id, usuario, nombre, rol}, pagina, hoy, es_admin}` (lo trae `#datos-sesion` de
`_dialogos.html`), `Sesion.usuario()`, `Sesion.pagina()`, `Sesion.esAdmin()`. Al volver a entrar se dispara el
evento `sesion-renovada` en `window`.

## 15. Avisos flotantes

```js
avisar('Gasto registrado');
avisar('Venta registrada', { detalle: 'Guía 606455600825 · $ 15.000', accion: { texto: 'Deshacer', fn: () => this.deshacer(id) } });
avisar('Revise el año de la fecha: 28/05/0025', { tipo: 'atencion' });
avisar('No se pudo imprimir', { tipo: 'error', detalle: 'Revise que la impresora esté encendida.' });
avisarError(e);                       // a partir de un error
const espera = avisar('Preparando…', { tipo: 'info', ms: 0 });  espera.cerrar();
```

- Tipos: `ok` (por defecto), `info`, `atencion`, `error`. `detalle`: segunda línea. `accion: {texto, fn, icono}`
  («Deshacer» lleva su ícono solo). `ms`: 8000 por defecto; 0 = hasta que se cierre.
- Abajo a la izquierda, como mucho tres (el más viejo se va), con cierre a mano. Con el cursor o el foco encima no se
  van. Solo el aviso recibe clics: no tapa el formulario de atrás. `aria-live` (los de error, `role="alert"`).
- No tapan lo que se usa ni lo que se lee: si abajo a la izquierda quedarían encima de un botón, un enlace, un campo o
  una cifra (el pie de la hoja, «Deshacer esta importación», los totales), `app.js` (`_ubicarAvisos`) sube la columna
  justo encima de eso, con su renglón o su pie entero; si no hay lugar en la mitad de abajo, va arriba, como con un
  cuadro abierto. Se recalcula al aparecer o quitarse un aviso y al abrir o cerrar un cuadro (QA1-administradora-07).
- Con un cuadro abierto suben arriba a la izquierda, sobre el título del cuadro: abajo tapaban su pie («Restaurar»
  del editor a 1366 × 697) y arriba a la derecha tapaban la X. Lo decide la hoja (`body:has(.velo:not([hidden]))`).
- Un aviso igual a uno que se ve no se repite: reinicia su tiempo.
- `avisarError(e)`: ignora los pedidos reemplazados; si la sesión terminó, ofrece «Entrar»; un fallo de
  programación dice «Algo falló en esta pantalla. Recárguela…» (el detalle va a la consola).

## 16. Diálogos y confirmación

Una pila: el último abierto queda arriba con su velo; Escape cierra solo el de arriba (si tiene datos escritos,
pregunta «¿Descartar lo que escribió?»); el clic en el velo cierra solo si se presionó **y** soltó en el velo, y nunca
si hay datos escritos; el foco entra al primer campo (o al indicado), Tab queda adentro y al cerrar vuelve a donde
estaba; lo de atrás queda `inert` (menos los avisos); `role="dialog"`, `aria-modal` y `aria-labelledby` (lo pone el
núcleo si falta); Enter pulsa el botón `data-principal` (no en un área de texto, un botón o un enlace). Con un
diálogo abierto los atajos de la pantalla de atrás no hacen nada (sí los botones del diálogo con atajo escrito y los
registrados con `enDialogo: true`), y un Enter de la pistola no acepta nada.

### Con Alpine: `x-dialogo`

El marcado completo, con sus botones, está en la sección 3.2. Lo esencial:

```html
<div class="velo" hidden x-dialogo="abierto" x-dialogo:cambios="!!(form.concepto || form.valor)"
     x-dialogo:foco="$refs.concepto">
  <div class="dialogo" aria-labelledby="dlg-gasto-titulo">
    <div class="dialogo-cabeza">…<h2 id="dlg-gasto-titulo">…</h2> botón con data-cerrar…</div>
    <div class="dialogo-cuerpo">…campos…</div>
    <div class="dialogo-pie">…«Cancelar» con data-cerrar · principal con data-principal…</div>
  </div>
</div>
```

- `x-dialogo="abierto"`: el diálogo se ve mientras la expresión sea verdadera; al cerrarlo la persona (Escape, velo,
  `data-cerrar`) el núcleo la pone en `false`. Lleve `hidden` en el `.velo` (no se ve mientras carga Alpine). Entra a
  la pila antes de la próxima tecla o clic (un Escape inmediato ya lo cierra) y el foco entra un instante después.
- `x-dialogo:cambios="expr"`: ¿tiene datos escritos? `x-dialogo:foco="$refs.campo"`: dónde empieza el foco (si no:
  `[data-foco-inicial]` o `[autofocus]`, el primer campo, el botón principal).
- `x-dialogo:opciones="{fondo: false, escape: false, enter: false}"`: el clic en el velo no cierra / Escape no
  cierra / Enter no pulsa el principal. `cerrar(como)` reemplaza el cierre (`como`: `'escape'`, `'fondo'`, `'boton'`).
- `data-cerrar` en un botón: cierra sin preguntar (lo pidió la persona). Escape pregunta si hay datos.
- Al cerrarse, el `.velo` dispara `dialogo-cerrado` (`@dialogo-cerrado="limpiar()"`).
- Clases: `.velo > .dialogo` con `.dialogo-cabeza`, `.dialogo-cuerpo`, `.dialogo-pie`; `.dialogo-angosto` y
  `.dialogo-ancho`. El `.velo` no debe quedar dentro de un elemento con `transform` o `filter`.

### Sin Alpine: `Dialogos`

```js
velo.hidden = false;
Dialogos.abrir(velo, { cerrar: como => { velo.hidden = true; Dialogos.cerrar(velo); }, cambios: () => campo.value !== '' });
```

`Dialogos.abierto()` (también cuenta los `.modal-fondo` que queden de las pantallas anteriores), `Dialogos.arriba()`,
`Dialogos.pedirCierre()`, `Dialogos.pila`.

### Un campo de guía dentro de un diálogo: `data-acepta-lectura`

Con un diálogo abierto la pistola no registra nada: suena el error y avisa «Se leyó un código con un cuadro
abierto». Si el cursor está en un campo con `data-acepta-lectura`, el campo queda solo con el código leído y recibe el
evento `lectura`: `<input … data-acepta-lectura @lectura="buscarGuia($event.detail.codigo)">`.

### `confirmar()`: la confirmación propia

```js
const ok = await confirmar({
  titulo: '¿Anular la guía 606455600825?',
  mensaje: 'Los $ 100.000 salen de la caja de hoy. Queda registrado quién la anuló.',
  boton: 'Anular guía', peligro: true, icono: 'anular',
});
if (!ok) return;

const r = await confirmar({ titulo: '¿Reabrir la caja del 5 de diciembre?',
  mensaje: 'Se podrán volver a registrar y cambiar movimientos de ese día.', boton: 'Reabrir la caja',
  motivo: 'obligatorio' });
if (!r) return;
await api('/api/caja/2026-12-05/reabrir', { method: 'POST', body: { motivo: r.motivo } });
```

- Devuelve `false` (canceló), `true` (aceptó) o `{motivo}` (aceptó y se pidió motivo).
- `titulo`: la pregunta con el objeto concreto. `mensaje`: la consecuencia en una frase. `detalle`: nota gris.
  `boton`: el verbo exacto (nunca «Aceptar» o «Sí»). `cancelar`: texto del otro botón (por defecto «Cancelar»).
- `peligro: true`: botón rojo, ícono rojo (`icono`, por defecto `alerta`) y foco inicial en «Cancelar» (un Enter
  distraído no anula nada). Sin peligro no lleva ícono (así el diseño).
- `motivo: 'opcional' | 'obligatorio' | {obligatorio, etiqueta, ejemplo, valor}`: campo «Motivo». Obligatorio: el foco
  empieza en el motivo y sin texto dice «Escriba el motivo.». Opcional sin peligro: foco en el motivo; opcional con
  peligro: foco en «Cancelar».
- Un Enter que llega en una ráfaga de la pistola, uno sostenido o uno que venía de la página no la aceptan. Escape
  cancela. Si ya hay una confirmación abierta, la nueva espera su turno.

## 17. Dinero y fechas en el navegador

| Función | Ejemplo |
|---|---|
| `pesos(n)` | `pesos(1234567)` → «$ 1.234.567»; `pesos(-19000)` → «− $ 19.000» (menos tipográfico, espacios no separables); sin valor → «» |
| `numero(n)` | `numero(1234)` → «1.234» |
| `leerPesos(texto)` | `{valor, aviso, vacio, centavos}`: «12.700», «12700», «$ 12.700», «12,700» → 12700; «12.700,50» → 12700 con aviso de centavos; «1.234.567,00» → 1234567; «-5.000», «(5.000)» → -5000; «abc» → `valor: null` con aviso |
| `aEntero(texto)` | el entero (0 si no es un valor). Si ignoró centavos («12.700,50» → 12700) avisa «Se ignoraron los centavos: el valor queda en $ 12.700.» 0,9 s después (el mismo texto, una vez cada 2 minutos); si el texto siguió creciendo («12.70» → «12.700») o se borraron los centavos, no avisa. `aEntero(texto, {avisar: false})` no avisa. Para revisar antes de enviar, `leerPesos(texto).aviso` |
| `plural(n, 'guía', 'guías')` | «1 guía», «3 guías»; con `false` al final, solo la palabra |

### Campo de dinero con Alpine: `x-dinero`

```html
{{ campo_dinero('valor', 'Valor', modelo='form.valor') }}             {# _componentes.html #}
<input class="entrada" x-dinero="form.valor">                          {# a mano #}
<input class="entrada" x-dinero.negativo="form.saldo">                 {# acepta negativos #}
```

Puntos de miles mientras se escribe (el cursor no salta; borrar junto a un punto borra la cifra), el modelo recibe el
entero o `null`, pegar «$ 1.250.000» funciona, los centavos se ignoran con aviso al salir y Enter llega a la pantalla
con el modelo ya puesto.

### Sin Alpine: `data-dinero`

`<input name="saldo" data-dinero value="1250000">` (o `data-dinero="negativo"`): el mismo comportamiento, el valor
inicial sale con puntos, el entero queda en `data-valor`, cada cambio dispara el evento `dinero` (`detail.valor`) y
al enviar el formulario (o con `new FormData(form)`) va el número sin puntos. Es a propósito: solo los campos
marcados.

### Mostrar dinero: `x-pesos`

`<span x-pesos="m.valor"></span>` → `<span class="din"><i>$</i>19.000</span>`; 0 en gris (`din-cero`), sin dato «—»
(`din-nada`). Es el mismo marcado de la macro `dinero()`.

### Fechas

Siempre la fecha local de este computador. Las fechas del programa son texto `'AAAA-MM-DD'`.

| Función | Ejemplo |
|---|---|
| `hoyISO()` | `'2026-12-06'` |
| `sumarDias(iso, n)` | `sumarDias('2026-12-06', -1)` → `'2026-12-05'` |
| `fechaCorta(iso)` | «06/12/2026» (tablas) |
| `fechaLarga(iso)` | «domingo 6 de diciembre de 2026» |
| `fechaTitulo(iso)` | «Domingo 6 de diciembre de 2026» |
| `fechaBreve(iso)` | «6 dic» (con el año si no es el actual) |
| `hora(fh)` · `marcaTiempo(fh)` | «2:04 p. m.» · «6 dic 2026, 2:04 p. m.» |
| `nombreMes(m)` | `nombreMes(5)` → «mayo» |
| `leerFecha(texto)` | «28/05/2025», «28-5-25», «28 05 25», «280525» → `'2025-05-28'`; año de dos cifras = 20xx; `''` si no se entiende |
| `fechaRazonable(iso)` | `true` entre el 1 de enero de 2000 y un año adelante de hoy |
| `revisarFecha(iso, 'fecha')` | `''` si sirve; si no, la frase: «Revise el año de la fecha: 28/05/0025» |

Antes de enviar una fecha: `const error = revisarFecha(this.form.fecha); if (error) { this.error = error; return; }`.

### Campo de fecha: `x-fecha`

```html
<input class="entrada" type="text" x-fecha="form.fecha">         {# entiende 280525, muestra dd/mm/aaaa #}
<input class="entrada" type="date" x-fecha="filtro.desde">       {# el del navegador #}
<input class="entrada" type="date" x-fecha.vacia="filtro.hasta"> {# deja borrar (modelo null) #}
```

Solo entrega al modelo fechas completas y razonables: mientras se teclea en el campo del navegador espera 0,7 s, así
que nunca consulta con «0002-05-28» a medias (FRO-07). Una fecha fuera de rango queda marcada (`aria-invalid`), avisa
«Revise el año de la fecha: 28/05/0025» y dispara `fecha-invalida` (`detail: {texto, mensaje}`).

### El día cambia con el programa abierto (FRO-04)

`cambioDeDia((hoy, antes) => …)` devuelve cómo dejar de escuchar; también el evento `cambio-de-dia` en `window`
(`detail: {hoy, antes}`). Revisa cada 30 s, al volver a la ventana y con `revisarDia()` (llámela antes de registrar en
la caja). La fecha de la barra superior (`.superior-fecha time`) y cualquier `[data-hoy]` se actualizan solas.

## 18. Teclado y pistola

### Atajos de la pantalla

```js
const quitar = Atajos.registrar({ tecla: 'Ctrl+G', descripcion: 'Registrar un gasto', accion: () => this.abrirGasto() });
Atajos.registrar({ tecla: 'F2', descripcion: 'Venta a crédito', accion: () => this.credito() });
Atajos.registrar({ tecla: 'Ctrl+Z', descripcion: 'Deshacer el último registro', enCampo: 'vacio', accion: () => this.deshacer() });
Atajos.lista();   // [{tecla, descripcion, grupo}] para la ayuda y para mostrarlos en los botones
```

- `tecla`: «Ctrl+G», «F2», «Esc», «Ctrl+Shift+B» (se normaliza). `grupo`: por defecto «En esta pantalla».
  `mostrar: false` lo deja fuera de `lista()`.
- `enCampo`: `true` (también escribiendo en un campo; es lo normal con Ctrl, Alt o una tecla F), `false` (solo fuera
  de los campos; lo normal con las demás) o `'vacio'` (fuera de los campos o en uno sin texto: Ctrl+Z, para no quitarle
  a la persona el deshacer de lo que escribe).
- `enDialogo: true`: también con un diálogo abierto (por defecto, no).
- El último registrado gana; los de todo el programa (F1 = ayuda, Ctrl+B, Ctrl+P, Ctrl+S) ceden ante los de la
  pantalla aunque la pantalla los registre antes. Una tecla sostenida no repite la acción. Si la acción devuelve una
  promesa que falla, se avisa.

### Atajo escrito en el botón, sin JavaScript

```jinja
{{ boton('Agregar gasto', 'secundario', ico='mas', atajo='Ctrl+G', atributos={'@click': 'abrirGasto()'}) }}
```

`boton(..., atajo=…)` escribe la tecla dentro del botón y pone `aria-keyshortcuts` (`Control+G`). Si ninguna pantalla
registró esa tecla, el núcleo pulsa el botón: funciona con F1–F12 (también con Mayús) y con Ctrl o Alt; Enter y Esc
no (esos los manejan el campo y el diálogo). Solo botones visibles y activos; con un diálogo abierto, solo los de ese
diálogo. Ctrl+Z, Ctrl+A, Ctrl+C, Ctrl+V, Ctrl+X y Ctrl+Y no pulsan un botón mientras se escribe en un campo. Si la
pantalla registra la misma tecla con `Atajos.registrar`, gana el registro. `Atajos.lista()` trae también estos
botones (con su texto como descripción).

### Teclas de todo el programa

- **Ctrl+B** enfoca el buscador. **Ctrl+P** pulsa el botón visible con `data-imprimir`; si la pantalla no tiene
  documento, avisa «Esta pantalla no tiene un documento para imprimir» (nunca imprime la pantalla). **Esc** cierra
  el cuadro de arriba, el buscador o la ayuda. **Ctrl+S** dice «No hace falta guardar». **F1** abre la ayuda de la
  pantalla, **menos en la caja** (`pagina == 'caja'`), donde F1–F5 son de la pantalla.
- Las teclas que Edge ya usa se anulan siempre, haya o no acción y haya o no un diálogo: F1, F2, F3, F4, F5, F7,
  Ctrl+G, Ctrl+P, Ctrl+B, Ctrl+S, Ctrl+D (y cualquier F que la pantalla registre), y las que abrirían otra ventana o
  pestaña: Ctrl+H (historial), Ctrl+J (descargas), Ctrl+U (código de la página), Ctrl+O (abrir archivo), Ctrl+E y
  Ctrl+K (buscar en internet). Probado en la ventana real de Edge (`--app=`): F5 no recarga, Ctrl+P no abre la vista
  previa de Edge, F1 no abre la ayuda de Edge, Ctrl+H/J/U/D/E/K no abren nada. Ctrl+N, Ctrl+T y Ctrl+W son de Edge y
  ninguna página puede anularlas.

### Pistola lectora

```js
// En la caja (modo documento): la lectura llega aunque el cursor esté en otro campo (FRO-02)
this._dejar = LectorCodigo.escuchar(codigo => this.registrarVenta(codigo), { modo: 'documento' });
// Al salir: this._dejar();
Sonido.ok();  Sonido.error();
```

- Una lectura es una ráfaga de 4 caracteres o más a menos de ~45 ms en promedio cerrada con Enter o Tab; una pausa de
  más de 120 ms (entre dos caracteres o antes del Enter) empieza otra.
- Modo normal: solo actúa con el cursor fuera de un campo; con el cursor en un campo, la lectura se escribe ahí (por
  ejemplo en el campo de guía).
- Modo documento: actúa aunque el cursor esté en otro campo; ese campo vuelve al texto que tenía y el Enter se anula.
  Los campos con `data-acepta-lectura` se respetan (la lectura queda en ellos).
- Con un diálogo abierto no actúa (sección 16).
- Fuera de la caja, si ninguna pantalla escucha, una lectura con el cursor fuera de un campo abre el buscador con ese
  código.
- `Sonido` calla hasta la primera tecla o clic de la persona en la página (antes el navegador no deja sonar nada):
  una búsqueda que la pantalla hace sola al cargar no suena. La pistola escribe teclas, así que con ella sí suena.

## 19. Buscador de la barra superior

`_buscador.html` + componente `buscador`. `Buscador.enfocar()` lo enfoca (Ctrl+B); `Buscador.enfocar('606455600825')`
lo abre buscando ese texto.

- Pide `GET /api/buscar?q=&limite=8` 200 ms después de la última tecla (desde 2 caracteres), descarta respuestas
  viejas, muestra «Buscando…», «Sin resultados para «x»» o el error con «Reintentar», y los grupos Movimientos,
  Clientes, Guías del reporte y Días (solo los que traen algo, en ese orden).
- Flechas para moverse, Enter abre el marcado (Enter apenas se termina de escribir espera la búsqueda de ese texto),
  Escape cierra (otra vez: borra; otra vez: sale y el foco vuelve a donde estaba).
- Cada resultado va a la `url` que da `/api/buscar`: un movimiento a `/caja/<fecha>?movimiento=<id>`, un cliente a
  `/cartera?cliente=<id>`, una guía del reporte a `/guias?g=<guía>`, un día a `/caja/<fecha>`.
- «Ver los N movimientos» lleva a `ver_todos.url` (`/movimientos?q=…&todas=1&estado=todos`; si se buscó una fecha,
  `desde`/`hasta`). Para el cajero que no puede ver Movimientos, `ver_todos` llega en `null` y el enlace no aparece
  (solo encuentra los movimientos de hoy y los suyos).
- Lo que deben entender las pantallas: **Movimientos**, `q`, `todas=1`, `estado=todos`, `desde` y `hasta`; **Caja**,
  marcar el renglón de `?movimiento=<id>`; **Cartera**, abrir el cliente de `?cliente=<id>`; **Buscar guía**,
  buscar `?g=`.
- Si el panel no cabe en la ventana, muestra menos movimientos (al menos 3, «5 de 8»); lo que aún no quepa se
  desplaza dentro de `.buscador-resultados`.
- Tiempos medidos con 11.069 movimientos: `/api/buscar` unos 20 ms (el más lento, 38 ms); `/api/pendientes/conteo`
  unos 16 ms.

## 20. Utilidades de pantalla y enlaces

| Para | Use |
|---|---|
| Volver a pedir datos al volver a la ventana (IN9) | `alRecuperarFoco(() => this.cargar(), 60)` (como mucho una vez cada 60 s; devuelve cómo quitarlo). No pise lo que la persona está escribiendo |
| Filtros en la dirección (G15) | `urlEstado.sincronizar(this, {desde: hoyISO(), q: '', pagina: 1, todas: false})` en `init()`: lee `?desde=…` con el tipo del ejemplo y escribe con `replaceState` en cada cambio (quita los que valen lo de por defecto). También `urlEstado.leer(defectos)` y `urlEstado.escribir(valores, defectos)` |
| Imprimir un documento sin salir (G24) | `imprimir('/imprimir/caja/2026-12-06')`: lo carga en un marco oculto y abre el cuadro de impresión; si la sesión venció o no existe, avisa. Ponga `data-imprimir` en el botón «Imprimir…» de la pantalla: Ctrl+P lo pulsa |
| Ver un documento en la misma ventana | `verDocumento('/imprimir/recibo/15')`: agrega `?volver=<pantalla>` para su botón «Volver» |
| Ver una foto o un PDF | `abrirVisor({url, nombre, tipo})` o `abrirVisor({lista: soportes, indice: 2})`: diálogo ancho; ← → entre soportes; «Descargar»; si el archivo no está, lo dice |
| Ayuda de la pantalla | `abrirAyuda('caja')`: panel a la derecha con `/ayuda/caja?panel=1`; no es modal ni toma el foco (se puede seguir escribiendo); Escape, F1 o «?» otra vez lo cierran. `cerrarAyuda()` |
| Contraseña y persona | `abrirMiClave()` («Mi contraseña»: `POST /api/mi-clave`; mínimo 8 caracteres para administración y 6 para caja), `abrirCambiarPersona()` (entra otra persona sin pasar por la página de Entrar; recarga la pantalla, o va a Inicio si no es para ella) |
| Cuadros de Windows (solo administración, en el computador principal) | `await elegirCarpeta('Carpeta de copias', inicial)` → ruta o `null`; `await elegirArchivo('Reporte de Certipostal', [{nombre: 'Libros de Excel', patron: '*.xlsx;*.xls'}], inicial)` (ruta o `null`: canceló, o no se pudo y ya avisó, por ejemplo desde otro equipo o con otro cuadro abierto); `mostrarCarpeta('respaldos')` (`datos`, `respaldos`, `externa`, `escaneos`, `importaciones`) |
| Nombre y color del tipo (G18, G19) | `etiquetaTipo(m)`: Venta, Crédito, Crédito pagado, Pago de crédito, Gasto, **Entrega** (a la propietaria), Traslado, Ingreso. `claseTipo(m)`: clases `.estado…` |
| Número de pendientes del menú | `actualizarPendientes()` llena `[data-pendientes]` con `/api/pendientes/conteo`; se repite cada 5 min, al volver a la ventana y con los eventos `movimiento-guardado`, `pendientes-cambiados` y `sesion-renovada`. Después de resolver un pendiente: `window.dispatchEvent(new Event('pendientes-cambiados'))` |
| Lo buscado en negrita | `x-resaltado="[r.titulo, q]"` (sin tildes ni mayúsculas, sin `innerHTML`) |
| Menús «Más» | `x-data="menuDesplegable"`: `abierto`, `abrir()`, `cerrar()`, `alternar()`, `mover()`, `primero()`, `ultimo()`; refs `boton` y `menu` (o la macro `menu_mas`) |

### Enlaces: nada abre pestañas ni ventanas

Un enlace con `target="_blank"` (o con Ctrl o Mayús al hacer clic) no abre otra ventana: si lleva a `/adjuntos/…` o
`/escaner/carpeta/…`, se ve en el visor; si lleva a `/imprimir/…`, se imprime desde aquí; otra página del programa se
abre en esta misma ventana; una de internet no se abre («Ese enlace lleva fuera del programa»). El clic con la rueda
no hace nada. Los enlaces con `download` siguen igual.

## 21. Soportes, editor de movimiento y nombres anteriores

`modales.js` trae dos diálogos que abren varias pantallas; su marcado está en `_modales.html`, con las clases de la
base (`.velo > .dialogo.dialogo-ancho`, `.soportes-…`, `.editor-movimiento`):

| Para | Use |
|---|---|
| Fotos, escaneos y PDF de un movimiento, un día o un cliente | `abrirSoportes({movimiento_id, fecha, tercero_id, titulo})` o el evento `abrir-soportes`. Cada cambio dispara `soportes-cambiados` (`detail: {…destino, total}`) |
| Cambiar, anular o restaurar un movimiento que ya existe | `editarMovimiento(m)` o el evento `editar-movimiento`. Al guardar, anular o restaurar dispara `movimiento-guardado` con el movimiento como quedó |

Los dos son diálogos de la pila (Escape cierra solo el de arriba; el editor pregunta si tiene cambios), confirman con
`confirmar()` (borrar un soporte; anular con motivo opcional), muestran los archivos en el visor y el editor no envía
una fecha imposible. Si el mes está cerrado, el servidor responde 423 y la frase sale en un aviso.

Eventos de todo el programa:

| Evento | Qué hace |
|---|---|
| evento `movimiento-guardado` (`detail`: el movimiento) | lo disparan el editor y quien registre; el número de pendientes se actualiza |
| evento `sesion-renovada` | la persona volvió a entrar después de «Su sesión terminó» |
| evento `cambio-de-dia` (`detail: {hoy, antes}`) | cambió el día con el programa abierto |

---

# Impresos, ayuda y páginas sueltas

## 22. Documentos impresos

Todo lo que se imprime extiende `_documento.html`. En pantalla se ve la hoja sobre una mesa gris con una barra
(«Volver», nota e «Imprimir Ctrl+P»); en papel sale solo la hoja.

```jinja
{%- set tamano = 'media-carta' -%}          {# opcional, antes del extends; por defecto carta #}
{%- set subtitulo = 'Martes 26 de agosto de 2025' -%}
{%- extends "_documento.html" -%}
{% block doc_titulo %}Recibo de caja{% endblock %}
{% block contenido %}
  <dl class="doc-franja">…</dl>
  <h2 class="doc-h2">Movimientos<span>en orden de hora</span></h2>
  <table class="doc-tabla">
    <thead><tr><th>Guía</th><th class="cifra">Valor</th></tr></thead>
    <tbody>…</tbody>
    <tfoot><tr><td>Total</td><td class="cifra">{{ dinero(total) }}</td></tr></tfoot>
  </table>
{% endblock %}
{% block firmas %}<div class="doc-firmas"><div><strong>Elaboró</strong><span>{{ usuario.nombre }}</span></div>…</div>{% endblock %}
```

- Bloques: `titulo`, `doc_titulo`, `nota_barra`, `acciones_barra`, `contenido`, `firmas`, `scripts`.
- Variables: `tamano`, `subtitulo`, `volver` (a dónde vuelve «Volver»; también `?volver=/ruta`, solo rutas
  internas), `emitido` o `ahora` para «Emitido el …» (si no llegan, lo pone el navegador), `pie_titulo` (texto del
  pie en vez de «título · subtítulo»).
- Pie: «Negocio · título · subtítulo», para que la última hoja (la de las firmas) diga de qué día o mes es, solo si
  cabe en un renglón (unos 96 caracteres en carta y 48 en media carta, con el nombre del negocio); si no, «Negocio ·
  título», como antes. Un documento cuyo título ya trae la fecha puede poner `{% set pie_titulo = titulo %}`.
- Datos del negocio (Configuración › Datos del negocio): en el membrete, descripción, NIT, dirección, «Tel. · ciudad»
  y correo; al final, sobre el pie, el responsable («Responsable: …») y el pie de los documentos, en renglones del
  tamaño del membrete con un filete fino arriba. Lo que falte no deja renglones vacíos.
- El navegador reparte en hojas: el encabezado de cada tabla se repite, ningún renglón se parte, el `tfoot` sale solo
  al final, las firmas nunca se separan y cada hoja lleva «Página N de M». Revisado a PDF en carta y en media carta
  con el documento de muestra (3 hojas cada uno).
- Membrete: logo arriba a la izquierda y el negocio debajo (nunca al lado del logo); el título arriba a la derecha.
- Las hojas fijas del diseño (cierre de caja) usan `.doc-pagina` con su propio margen.
- Ctrl+P en una pantalla pulsa el botón visible con `data-imprimir` (sección 18). Si de todos modos se imprime una
  pantalla (desde el menú del navegador), sale sin barras ni filtros (sección 29 de `sistema.css`).

## 23. Ayuda

- `/ayuda` muestra todos los temas con un índice y un buscador; el «?» de cada pantalla abre su tema en el panel
  lateral (`abrirAyuda('<pagina>')`, un iframe de `/ayuda/<tema>?panel=1`). Los temas que el cajero no puede ver
  no aparecen, y lo que el texto ofrece tiene que estar al alcance de quien lo lee (use `permisos`, por ejemplo
  `{% if permisos.movimientos %}`).
- Un tema largo va en `app/templates/ayuda/<tema>.html` (por ejemplo `ayuda/caja.html`), con la forma de
  `ayuda.html`: `{% extends "base.html" %}`, `{% block contenido %}` con `<article class="ayuda-tema texto-ayuda">`.
- Con `?panel=1` la misma plantilla sale sin barras y **sin `app.js` ni Alpine** (solo `sistema.css`, `estilos`,
  `scripts` y `contenido`): un tema de ayuda no depende de Alpine ni de las funciones de la sección 13 en adelante.
- Los enlaces dentro de la ayuda que llevan a una pantalla usan `target="_top"` (salen del panel, no abren ventana).
- `texto-ayuda`: columna de lectura de 15/24 px, listas numeradas para los pasos, `span.tecla` para las teclas.

## 24. Páginas sueltas: Entrar, primer uso y error

Extienden `_suelta.html`: el panel de marca a la izquierda (logo a color sobre papel, el negocio abajo) y el
formulario a la derecha, centrado. Estructura del formulario:

```html
<header class="ingreso-cabeza"><h1>Entrar</h1><p class="nota">Escriba su usuario y su contraseña.</p></header>
{{ aviso(error, 'error') }}            {# si hay #}
<form class="formulario">…campos…<div class="ingreso-acciones">…botón principal…</div></form>
<p class="ingreso-ayuda">…</p>
```

- **Entrar** (`login.html`): usuario, contraseña con «Mostrar la contraseña» y aviso de mayúsculas, «¿Olvidó su
  contraseña?» en el mismo lugar (`/api/sesion/restablecer/iniciar` y `/confirmar`, solo desde este computador).
  Recibe `error`, `usuario_escrito`, `volver` y `sesion_vencida`.
- **Primer uso** (`primer_uso.html`): 3 pasos (cuenta de la administradora, datos del negocio, cuentas y saldos
  iniciales con `POST /api/cuentas/saldos-iniciales`); los pasos 2 y 3 tienen «Lo hago después». Lee el paso de
  `?paso=` o de la variable `paso`. Con «Ya tengo una copia de seguridad» recupera una copia en vez de crear la
  cuenta (variable `recuperacion`: elegir con `POST /primer-uso/copia`, revisar y recuperar con
  `POST /primer-uso/recuperar`, listo).
- **Error** (`error.html`): con sesión se ve dentro del programa; sin sesión, como página suelta. Variables
  `codigo`, `titulo`, `mensaje`.

---

# Reglas y pruebas

## 25. Lo que no se hace

- `style="…"` en las plantillas. Si falta una clase, se pide.
- Márgenes entre hermanos: el espacio lo pone el contenedor (`gap`).
- Tarjetas con sombra para mostrar cifras; píldoras o cajas de color para estados; sombras en algo que no flota.
- Colores, tamaños de letra o radios fuera de los tokens; pesos de letra 500 o 600.
- Turquesa en texto sobre fondos que no sean blanco o lienzo; `tinta-3` fuera de los campos blancos.
- Más de un botón principal por pantalla o por diálogo.
- Abrir pestañas o ventanas: nada de `target="_blank"` ni `window.open`. Para ver un documento se navega a él y
  «Volver» regresa.
- `confirm()`, `prompt()`, `alert()`, `fetch()` suelto, `toISOString()` para fechas, `innerHTML` con datos
  (sección 13).
- Caracteres como íconos (◀ ▶ ☰ × ▲ ▼) o emojis.
- Cifras de dinero escritas a mano (siempre `dinero()`, `|pesos`, `pesos()` o `x-pesos`); fechas en otros formatos.
- Títulos de pantalla distintos de los del menú; palabras fuera del glosario.
- Archivos de internet (CDN, fuentes, imágenes): todo está dentro del programa.

## 26. Cómo probar

1. Abra la pantalla en **1366 × 697** y en **1920 × 1009** (Edge, ventana del programa maximizada). Revise también
   la ventana angosta (menos de 1100 px): la barra lateral se pliega.
2. Recórrala solo con el teclado: Tab, Mayús+Tab, Enter, Escape y los atajos escritos en los botones. Con un diálogo
   abierto: Tab no sale, Escape pregunta si hay algo escrito, Enter pulsa el principal.
3. Entre como cajero con las casillas de «Lo que puede ver el cajero» apagadas y encendidas (Configuración): la
   pantalla no ofrece lo que esa persona no puede abrir.
4. Pruebe un mes cerrado en todo lo que registra o cambia: la frase del 423 debe llegar a la persona.
5. Compare con `/muestra`: mismos componentes, mismos estados.
6. Si imprime, revise la vista previa (Ctrl+P) en carta y, si aplica, en media carta.
7. Corra las pruebas: `runtime\python\python.exe -m pytest`. Las de la base (`tests\test_base_visual.py` y
   `tests\test_dialogos_base.py`) revisan que todo `icono('…')` exista; que ninguna plantilla tenga `style=""`,
   `target="_blank"`, `window.open` ni nada de internet; que Entrar, error, ayuda, muestra y el documento de
   muestra se vean, y que las piezas de la base encajen (orden de carga, parciales, clases que existen en
   `sistema.css`). `tests\test_reglas_del_programa.py` revisa las reglas de la sección 25 en todos los archivos de
   `app/` (plantillas, JavaScript, hojas y Python). Una plantilla nueva queda revisada sola.
8. Las funciones de `app.js`: `tests/navegador/pruebas-nucleo.html` (**solo para desarrollo**). El programa no la
   sirve: se abre con un servidor de desarrollo que arme el programa sobre una copia de los datos
   (`create_app(Settings(data_dir=...))`) y monte esa carpeta en `/desarrollo`
   (`app.mount("/desarrollo", StaticFiles(directory="tests/navegador"))`), en
   `http://127.0.0.1:<puerto>/desarrollo/pruebas-nucleo.html`. Corre 154
   pruebas (dinero y aviso de centavos, fechas, tipos de movimiento, pedidos, atajos y botones con atajo escrito,
   resaltado, `urlEstado` y avisos), con o sin sesión, y muestra cuáles fallan. Tarda unos 10 s.
9. Diálogos, confirmación, pistola, sesión vencida, buscador y enlaces se prueban con teclas y ratón reales: Edge
   sin ventana manejado por DevTools (`Input.dispatchKeyEvent`, `Input.dispatchMouseEvent`). Las teclas que abren
   cosas de Edge (F1, F5, Ctrl+P, Ctrl+H…) solo se prueban de verdad en la ventana real (`msedge --app=`). Los
   guiones que se usaron (92 revisiones del núcleo, las de la sección 3 y las de la revisión de la base) no viajan
   con el programa.

## 27. Contraste (WCAG 2.x)

Razón de contraste de cada tinta sobre cada fondo. Texto normal pide **4,5:1**; marcas que no son texto (bordes de
campos, foco), **3:1**. ✗ = no alcanza 4,5:1 (no se usa como texto en ese fondo).

| Texto | blanco | lienzo | papel | hoja-calida | encima | activo-suave | activo-fondo | bien-fondo | alerta-fondo | error-fondo | inactivo-fondo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| tinta `#032E43` | 14.2 | 13.1 | 12.4 | 13.5 | 12.4 | 13.1 | 12.5 | 12.8 | 12.7 | 12.6 | 12.7 |
| tinta-2 `#4A6978` | 5.9 | 5.4 | 5.1 | 5.6 | 5.1 | 5.4 | 5.1 | 5.3 | 5.2 | 5.2 | 5.2 |
| tinta-3 `#5E7987` | 4.6 | 4.2 ✗ | 4.0 ✗ | 4.4 ✗ | 4.0 ✗ | 4.2 ✗ | 4.0 ✗ | 4.1 ✗ | 4.1 ✗ | 4.1 ✗ | 4.1 ✗ |
| activo `#0C7B83` | 5.0 | 4.6 | 4.4 ✗ | 4.8 | 4.4 ✗ | 4.6 | 4.4 ✗ | 4.5 | 4.5 ✗ | 4.4 ✗ | 4.5 ✗ |
| activo-encima `#0A6873` | 6.5 | 6.0 | 5.7 | 6.2 | 5.7 | 6.0 | 5.7 | 5.8 | 5.8 | 5.7 | 5.8 |
| bien `#33752F` | 5.6 | 5.2 | 4.9 | 5.4 | 4.9 | 5.2 | 4.9 | 5.1 | 5.0 | 5.0 | 5.0 |
| alerta `#8F5E00` | 5.6 | 5.1 | 4.9 | 5.3 | 4.9 | 5.1 | 4.9 | 5.0 | 5.0 | 4.9 | 5.0 |
| error `#A8321F` | 6.7 | 6.1 | 5.8 | 6.4 | 5.8 | 6.2 | 5.9 | 6.0 | 5.9 | 5.9 | 6.0 |
| error-encima `#8F2A1A` | 8.4 | 7.7 | 7.3 | 7.9 | 7.3 | 7.7 | 7.3 | 7.5 | 7.4 | 7.4 | 7.4 |

| Texto sobre fondo oscuro | Razón |
|---|---:|
| blanco `#FFFFFF` sobre turquesa `#0C7B83` | 5.0 |
| blanco `#FFFFFF` sobre activo-encima `#0A6873` | 6.5 |
| blanco `#FFFFFF` sobre activo-pulsado `#095D66` | 7.6 |
| blanco `#FFFFFF` sobre error `#A8321F` | 6.7 |
| blanco `#FFFFFF` sobre error-encima `#8F2A1A` | 8.4 |
| blanco `#FFFFFF` sobre azul-noche `#032E43` | 14.2 |
| lateral-texto `#C0CBD0` sobre azul-noche `#032E43` | 8.6 |
| lateral-tenue `#9AABB4` sobre azul-noche `#032E43` | 6.0 |
| turquesa-claro `#5FBBC3` sobre azul-noche `#032E43` | 6.4 |
| turquesa-claro `#5FBBC3` sobre lateral-activo `#123B4E` | 5.3 |
| blanco `#FFFFFF` sobre lateral-activo `#123B4E` | 11.9 |
| blanco `#FFFFFF` sobre lateral-encima `#0D364B` | 12.8 |
| lateral-texto `#C0CBD0` sobre lateral-encima `#0D364B` | 7.7 |

| Marca que no es texto (mínimo 3:1) | Razón |
|---|---:|
| filete-campo `#748C98` sobre blanco `#FFFFFF` | 3.5 |
| filete-campo `#748C98` sobre lienzo `#F8F5EF` | 3.2 |
| activo `#0C7B83` sobre blanco `#FFFFFF` | 5.0 |
| tinta-inactiva `#8EA1AA` sobre blanco `#FFFFFF` | 2.7 (deshabilitado: exento) |

Decisiones que salen de la tabla:

- `tinta-3` solo para el texto de ejemplo dentro de campos blancos. El buscador de la barra superior (sobre lienzo)
  usa `tinta-2`.
- Texto turquesa (enlaces) solo sobre blanco o lienzo. Dentro de avisos y bandas, los enlaces van en `tinta`
  subrayados.
- `turquesa-claro` solo sobre azul noche (barra lateral, avisos flotantes).
