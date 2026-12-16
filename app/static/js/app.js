/* =====================================================================================================================
   Núcleo de interacción del programa: el JavaScript común de todas las pantallas.

   Se carga en <head> SIN defer, antes de Alpine.js (que va con defer): cuando Alpine arranca, todo esto ya existe, y
   los componentes y directivas de abajo se registran en el evento 'alpine:init'. Nada viene de internet.

   Índice (guía con ejemplos: docs\INTERFAZ.md, parte «JavaScript común»)
     1. Dinero y números ........ pesos numero aEntero leerPesos plural
     2. Fechas .................. hoyISO sumarDias fechaCorta fechaLarga fechaTitulo fechaBreve marcaTiempo hora
                                  nombreMes leerFecha fechaRazonable revisarFecha cambioDeDia revisarDia
     3. Pedidos al programa ..... api ErrorApi Mensajes tokenEnvio ultimoPedido descargar Sesion
     4. Avisos flotantes ........ avisar avisarError
     5. Diálogos ................ Dialogos (la pila) · confirmar
     6. Teclado y pistola ....... Atajos atajosVigentes LectorCodigo Sonido
     7. Utilidades de pantalla .. alRecuperarFoco estadoCarga urlEstado imprimir verDocumento abrirVisor abrirAyuda
                                  cerrarAyuda abrirMiClave abrirCambiarPersona elegirCarpeta elegirArchivo
                                  mostrarCarpeta etiquetaTipo claseTipo actualizarPendientes iconoSVG Buscador
     8. Componentes de Alpine ... confirmacion sesionTerminada miClave cambiarPersona visor panelAyuda buscador
                                  menuDesplegable
     9. Directivas de Alpine .... x-dialogo x-dinero x-fecha x-pesos x-resaltado
    10. Arranque (oyentes, atajos de todo el programa; abrirSoportes y editarMovimiento, que abren modales.js)
   ===================================================================================================================== */
'use strict';

/* ---------------------------------------------------------------------------------------------------------------------
   1. Dinero y números
   Escritura de la oficina (NOTAS.md): «$ 1.234.567»; negativos «− $ 19.000» con el menos tipográfico; sin centavos.
   Los espacios son no separables (U+00A0): una cifra nunca se parte en dos renglones. El servidor da lo mismo
   (util.pesos y el filtro |pesos).
   --------------------------------------------------------------------------------------------------------------------- */
const _NBSP = '\u00a0';
const _MENOS = '\u2212';
const VALOR_MAXIMO = 1e12;   // un billón: más es un error de digitación (el servidor tampoco lo acepta)

function _miles(entero) {
  return String(entero).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

/* Número de un valor que puede venir como número o como texto escrito por una persona. NaN si no hay valor. */
function _aNumero(n) {
  if (typeof n === 'number') return n;
  if (n === null || n === undefined || n === '' || typeof n === 'boolean') return NaN;
  const r = leerPesos(n);
  return r.valor === null ? NaN : r.valor;
}

/** Dinero para mostrar: pesos(1234567) → «$ 1.234.567»; pesos(-19000) → «− $ 19.000»; sin valor → «». */
function pesos(n) {
  const v = Math.round(_aNumero(n));
  if (!Number.isFinite(v)) return '';
  const cifra = '$' + _NBSP + _miles(Math.abs(v));
  return v < 0 ? _MENOS + _NBSP + cifra : cifra;
}

/** Número con puntos de miles: numero(1234) → «1.234»; numero(-5) → «−5»; sin valor → «». */
function numero(n) {
  const v = Math.round(_aNumero(n));
  if (!Number.isFinite(v)) return '';
  return (v < 0 ? _MENOS : '') + _miles(Math.abs(v));
}

/**
 * Lee un valor de dinero escrito o pegado por una persona. Devuelve {valor, aviso, vacio, centavos}:
 *   valor     entero en pesos, o null si el texto no es un valor
 *   aviso     frase para mostrar si se ignoraron centavos, si los puntos no cuadran o si no es un valor ('' si nada)
 * Reglas (las de util.a_pesos del servidor, salvo que los centavos se ignoran, no se redondean):
 *   «12.700» «12700» «$ 12.700» «12,700» → 12700 · «1.234.567,00» → 1234567 · «12.700,50» → 12700 y aviso
 *   «-5.000» «− $ 5.000» «(5.000)» → -5000 · «1e5» «abc» → null y aviso. Nunca pega los centavos al entero.
 */
function leerPesos(texto) {
  const r = { valor: null, aviso: '', vacio: false, centavos: false };
  if (typeof texto === 'number') {
    if (Number.isFinite(texto)) r.valor = Math.round(texto); else r.aviso = 'El valor no es un número.';
    return r;
  }
  let s = String(texto ?? '').replace(/[\s$]/g, '').replace(/^COP|COP$/gi, '');
  if (!s) { r.vacio = true; return r; }
  let negativo = false;
  if (s[0] === '(' && s[s.length - 1] === ')') { negativo = true; s = s.slice(1, -1); }
  if (/^[-\u2212\u2013]/.test(s)) { negativo = true; s = s.slice(1); }
  if (!/^[\d.,]+$/.test(s) || !/\d/.test(s)) {
    r.aviso = 'Escriba el valor solo con números, por ejemplo 12.000.';
    return r;
  }
  let entero = s, decimales = '', revisar = false;
  const punto = s.lastIndexOf('.'), coma = s.lastIndexOf(',');
  const gruposRaros = grupos => grupos.slice(1).some(g => g.length !== 3) || !grupos[0] || grupos[0].length > 3;
  if (punto >= 0 && coma >= 0) {                     // los dos signos: el último separa los centavos
    const i = Math.max(punto, coma), signoMiles = i === punto ? ',' : '.';
    entero = s.slice(0, i);
    decimales = s.slice(i + 1);
    if (entero.includes(i === punto ? '.' : ',') || gruposRaros(entero.split(signoMiles))) revisar = true;
  } else if (punto >= 0 || coma >= 0) {              // un solo signo: miles si los grupos son de tres cifras
    const grupos = s.split(punto >= 0 ? '.' : ',');
    const ultimo = grupos[grupos.length - 1];
    if (grupos.length === 2 && ultimo.length >= 1 && ultimo.length <= 2) {
      entero = grupos[0];
      decimales = ultimo;
    } else {
      entero = grupos.join('');
      const escribiendo = grupos.length === 2 && ultimo === '';      // «12.» o «12,»
      if (!escribiendo && gruposRaros(grupos)) revisar = true;
    }
  }
  entero = entero.replace(/[.,]/g, '').replace(/^0+(?=\d)/, '') || '0';
  if (entero.length > 13 || Number(entero) > VALOR_MAXIMO) {
    r.aviso = 'El valor es demasiado grande. Revise que esté bien escrito.';
    return r;
  }
  const v = parseInt(entero, 10);
  r.valor = negativo && v ? -v : v;
  if (/[1-9]/.test(decimales)) {
    r.centavos = true;
    r.aviso = `Se ignoraron los centavos: el valor queda en ${pesos(r.valor)}.`;
  } else if (revisar) {
    r.aviso = `Revise los puntos del valor: se entendió ${pesos(r.valor)}.`;
  }
  return r;
}

/**
 * Entero en pesos de lo que escribió la persona (0 si no es un valor): aEntero('$ 12.700') → 12700.
 * Si ignoró centavos («12.700,50» → 12700) lo avisa con un aviso de atención, un momento después y una sola vez por
 * texto: si la persona seguía escribiendo («12.70» → «12.700») no avisa nada. aEntero(texto, {avisar: false}) no
 * avisa (por ejemplo, para revisar un valor sin molestar). Para un campo de dinero use x-dinero, que avisa al salir.
 */
function aEntero(v, opciones) {
  if (typeof v === 'number') return Number.isFinite(v) ? Math.round(v) : 0;
  const r = leerPesos(v);
  if (!(opciones && opciones.avisar === false)) _avisarCentavos(String(v ?? '').trim(), r);
  return r.valor === null ? 0 : r.valor;
}

/* Aviso de centavos de aEntero. Las pantallas lo llaman también en expresiones que se recalculan con cada tecla: por
   eso espera 0,9 s, se cancela si el texto siguió creciendo («12.70» → «12.700») o si se borró una o dos cifras
   («12.70» → «12.7»), y no repite el mismo texto antes de 2 minutos. Otros textos (otros campos de la misma pantalla)
   no lo cancelan. */
const _Centavos = { reloj: null, texto: '', aviso: null, vistos: new Map() };
function _avisarCentavos(texto, r) {
  const c = _Centavos;
  const editado = c.texto && texto && texto !== c.texto
    && (texto.startsWith(c.texto) || (c.texto.startsWith(texto) && c.texto.length - texto.length <= 2));
  if (editado) {                                                     // siguió escribiendo: lo anterior ya no vale
    clearTimeout(c.reloj);
    c.reloj = null;
    if (c.aviso) c.aviso.cerrar();
    c.aviso = null;
    c.texto = '';
  }
  if (!r.centavos) return;
  if (c.reloj && c.texto === texto) return;
  const visto = c.vistos.get(texto);
  if (visto && Date.now() - visto < 120000) return;
  clearTimeout(c.reloj);
  c.texto = texto;
  c.reloj = setTimeout(() => {
    c.reloj = null;
    if (c.vistos.size > 50) c.vistos.clear();
    c.vistos.set(texto, Date.now());
    c.aviso = avisar(r.aviso, { tipo: 'atencion' });
  }, 900);
}

/** plural(1, 'guía', 'guías') → «1 guía»; plural(3, 'guía', 'guías') → «3 guías»; con false, sin el número. */
function plural(n, uno, varios, conNumero = true) {
  const v = Number(n) || 0;
  const palabra = Math.abs(v) === 1 ? uno : (varios ?? uno + 's');
  return conNumero ? `${numero(v)} ${palabra}` : palabra;
}

/* ---------------------------------------------------------------------------------------------------------------------
   2. Fechas
   Siempre la fecha local de este computador (nunca UTC). Fechas del programa como texto 'AAAA-MM-DD'.
   --------------------------------------------------------------------------------------------------------------------- */
const _MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
  'noviembre', 'diciembre'];
const _MESES_CORTOS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
const _DIAS = ['domingo', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado'];
const _dos = n => String(n).padStart(2, '0');

function _isoDe(d) {
  return `${String(d.getFullYear()).padStart(4, '0')}-${_dos(d.getMonth() + 1)}-${_dos(d.getDate())}`;
}

/* Date local a mediodía de 'AAAA-MM-DD' (acepta hora detrás), o null si esa fecha no existe. */
function _fecha(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso ?? ''));
  if (!m) return null;
  const a = +m[1], mes = +m[2], dia = +m[3];
  const d = new Date(2000, 0, 1, 12);
  d.setFullYear(a, mes - 1, dia);            // setFullYear: los años 0–99 no se vuelven 1900–1999
  return d.getFullYear() === a && d.getMonth() === mes - 1 && d.getDate() === dia ? d : null;
}

/* Date local de una marca 'AAAA-MM-DD HH:MM[:SS]' (o con 'T'); con zona horaria explícita, la respeta. */
function _fechaHora(fh) {
  if (fh instanceof Date) return isNaN(fh) ? null : fh;
  const s = String(fh ?? '').trim();
  if (/(Z|[+-]\d{2}:?\d{2})$/i.test(s)) { const d = new Date(s); return isNaN(d) ? null : d; }
  const m = /^(\d{4}-\d{2}-\d{2})(?:[T ](\d{1,2}):(\d{2})(?::(\d{2}))?)?/.exec(s);
  const d = m && _fecha(m[1]);
  if (!d) return null;
  d.setHours(m[2] ? +m[2] : 0, m[3] ? +m[3] : 0, m[4] ? +m[4] : 0, 0);
  d._sinHora = !m[2];
  return d;
}

/** Hoy en este computador: 'AAAA-MM-DD'. */
function hoyISO() { return _isoDe(new Date()); }

/** sumarDias('2025-05-28', -1) → '2025-05-27'. '' si la fecha no existe. */
function sumarDias(iso, n) {
  const d = _fecha(iso);
  if (!d) return '';
  d.setDate(d.getDate() + Number(n || 0));
  return _isoDe(d);
}

/** '2025-05-28' → «28/05/2025» (tablas). */
function fechaCorta(iso) {
  const d = _fecha(iso);
  return d ? `${_dos(d.getDate())}/${_dos(d.getMonth() + 1)}/${String(d.getFullYear()).padStart(4, '0')}` : '';
}

/** '2025-05-28' → «miércoles 28 de mayo de 2025» (en minúscula, como util.fecha_larga). */
function fechaLarga(iso) {
  const d = _fecha(iso);
  return d ? `${_DIAS[d.getDay()]} ${d.getDate()} de ${_MESES[d.getMonth()]} de ${d.getFullYear()}` : '';
}

/** '2025-05-28' → «Miércoles 28 de mayo de 2025» (títulos). */
function fechaTitulo(iso) {
  const t = fechaLarga(iso);
  return t ? t[0].toUpperCase() + t.slice(1) : '';
}

/** '2025-05-28' → «28 may» (con el año si no es el de hoy: «28 may 2024»). */
function fechaBreve(iso) {
  const d = _fecha(iso);
  if (!d) return '';
  const t = `${d.getDate()} ${_MESES_CORTOS[d.getMonth()]}`;
  return d.getFullYear() === new Date().getFullYear() ? t : `${t} ${d.getFullYear()}`;
}

/** '2026-12-06 14:04:33' → «2:04 p. m.» (espacios no separables). */
function hora(fh) {
  const d = _fechaHora(fh);
  if (!d) return '';
  const h = d.getHours();
  return `${h % 12 || 12}:${_dos(d.getMinutes())}${_NBSP}${h < 12 ? 'a.' : 'p.'}${_NBSP}m.`;
}

/** '2026-12-06 14:04:33' → «6 dic 2026, 2:04 p. m.» (como el filtro |marca_tiempo). Sin hora: «6 dic 2026». */
function marcaTiempo(fh) {
  const d = _fechaHora(fh);
  if (!d) return '';
  const f = `${d.getDate()} ${_MESES_CORTOS[d.getMonth()]} ${d.getFullYear()}`;
  return d._sinHora ? f : `${f}, ${hora(d)}`;
}

/** nombreMes(5) → 'mayo'. */
function nombreMes(m) { return _MESES[m - 1]; }

/** Fecha escrita como en la oficina → 'AAAA-MM-DD' ('' si no se entiende). «28/05/2025», «28-5-25», «28 05 25»,
    «280525», «28052025» y '2025-05-28'. El año de dos cifras es 20xx (FRO-09). No revisa si es razonable. */
function leerFecha(texto) {
  const s = String(texto ?? '').trim();
  let m, a, mes, d;
  if ((m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(s))) { a = +m[1]; mes = +m[2]; d = +m[3]; }
  else if ((m = /^(\d{1,2})[/.\- ]+(\d{1,2})[/.\- ]+(\d{4}|\d{2})$/.exec(s))
        || (m = /^(\d{2})(\d{2})(\d{4}|\d{2})$/.exec(s))) {
    d = +m[1]; mes = +m[2]; a = +m[3] + (m[3].length === 2 ? 2000 : 0);
  } else return '';
  const iso = `${String(a).padStart(4, '0')}-${_dos(mes)}-${_dos(d)}`;
  return _fecha(iso) ? iso : '';
}

function _unAnioAdelante() {
  const d = new Date();
  d.setFullYear(d.getFullYear() + 1);
  return _isoDe(d);
}

/** true si es 'AAAA-MM-DD', existe y está entre el 1 de enero de 2000 y un año adelante de hoy. */
function fechaRazonable(iso) {
  const s = String(iso ?? '');
  return /^\d{4}-\d{2}-\d{2}$/.test(s) && !!_fecha(s) && s >= '2000-01-01' && s <= _unAnioAdelante();
}

/** Frase para la persona si la fecha no sirve ('' si sirve): «Revise el año de la fecha: 28/05/0025». */
function revisarFecha(iso, campo = 'fecha') {
  const s = String(iso ?? '').trim();
  if (!s) return `Escriba la ${campo}.`;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(s) || !_fecha(s)) return `La ${campo} no es válida. Escríbala como 28/05/2025.`;
  if (!fechaRazonable(s)) return `Revise el año de la ${campo}: ${fechaCorta(s)}`;
  return '';
}

/* Vigía del día: si el programa queda abierto pasada la medianoche (FRO-04), avisa a quien lo pida y cambia la
   fecha de la barra superior. Revisa cada 30 segundos, al volver a la ventana y cuando se llama revisarDia(). */
const _Dia = {
  hoy: hoyISO(),
  oyentes: new Set(),
  reloj: null,
  revisar() {
    const ahora = hoyISO();
    if (ahora === this.hoy) return false;
    const antes = this.hoy;
    this.hoy = ahora;
    document.querySelectorAll('[data-hoy], .superior-fecha time').forEach(el => {
      el.textContent = el.dataset.hoy === 'corta' ? fechaCorta(ahora) : fechaTitulo(ahora);
      if (el.tagName === 'TIME') el.setAttribute('datetime', ahora);
    });
    for (const fn of [...this.oyentes]) {
      try { fn(ahora, antes); } catch (e) { console.error(e); }
    }
    window.dispatchEvent(new CustomEvent('cambio-de-dia', { detail: { hoy: ahora, antes } }));
    return true;
  },
  vigilar() {
    if (this.reloj) return;
    this.reloj = setInterval(() => this.revisar(), 30000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) this.revisar(); });
    window.addEventListener('focus', () => this.revisar());
  },
};

/** cambioDeDia((hoy, antes) => …): se llama cuando cambia el día con el programa abierto. Devuelve cómo quitarlo. */
function cambioDeDia(fn) {
  _Dia.oyentes.add(fn);
  _Dia.vigilar();
  return () => _Dia.oyentes.delete(fn);
}

/** Revisa ya si cambió el día (por ejemplo, antes de registrar). true si cambió (y avisó a los oyentes). */
function revisarDia() { return _Dia.revisar(); }

/* ---------------------------------------------------------------------------------------------------------------------
   3. Pedidos al programa
   --------------------------------------------------------------------------------------------------------------------- */
const Mensajes = Object.freeze({
  sinConexion: 'No hay conexión con el programa. Ciérrelo y ábralo de nuevo.',
  inesperado: 'Ocurrió un error inesperado. Intente de nuevo; si vuelve a pasar, avise a quien le da soporte al programa.',
  sesion: 'Su sesión terminó. Vuelva a entrar.',
  pantalla: 'Algo falló en esta pantalla. Recárguela; si vuelve a pasar, avise a quien le da soporte al programa.',
});

const _MENSAJES_ESTADO = {
  400: 'Revise los datos e intente de nuevo.',
  403: 'No tiene permiso para hacer esto.',
  404: 'No se encontró lo que busca.',
  409: 'Ya existe un registro con esos datos.',
  413: 'El archivo es demasiado grande.',
  422: 'Faltan datos o alguno no es válido.',
  423: 'La caja de ese día ya está cerrada.',
  429: 'Demasiados intentos. Espere un momento y vuelva a intentarlo.',
  503: 'El programa está ocupado. Intente de nuevo en unos segundos.',
};

/** Error de un pedido: .status (0 sin conexión), .detalle (el `detail` tal como vino, objeto incluido), .url y, según
    el caso, .sinConexion, .sesion (sesión terminada y no recuperada) o .viejo (lo reemplazó un pedido más nuevo).
    .datos: el cuerpo de la respuesta, con lo que viene al lado de `detail` (en el 409 de la guía repetida: guia, fecha,
    movimiento_id, valor); null si no hubo respuesta o si no vino un objeto. */
class ErrorApi extends Error {
  constructor(mensaje, status = 0, detalle = null, extra = {}) {
    super(mensaje);
    this.name = 'ErrorApi';
    this.status = status;
    this.detalle = detalle;
    this.datos = null;
    Object.assign(this, extra);
  }
}

/* El cuerpo de una respuesta para ErrorApi.datos: solo si es un objeto (no una lista ni un texto). */
function _cuerpoDe(datos) {
  return datos && typeof datos === 'object' && !Array.isArray(datos) ? datos : null;
}

function _mensajeDe(status, datos) {
  const d = datos && typeof datos === 'object' ? datos.detail : undefined;
  if (typeof d === 'string' && d.trim()) return d;
  if (d && typeof d === 'object' && typeof d.mensaje === 'string' && d.mensaje.trim()) return d.mensaje;
  if (status === 401) return Mensajes.sesion;
  return _MENSAJES_ESTADO[status] || (status >= 500 ? Mensajes.inesperado : 'No se pudo completar la solicitud.');
}

async function _leerRespuesta(resp) {
  if (resp.status === 204) return null;
  const tipo = resp.headers.get('content-type') || '';
  try {
    return tipo.includes('json') ? await resp.json() : await resp.text();
  } catch (e) {
    if (e && e.name === 'AbortError') throw e;
    return null;
  }
}

function _errorViejo(url) {
  return new ErrorApi('Se reemplazó por un pedido más reciente.', 0, null, { viejo: true, url });
}

const _controles = new Map();   // pedidos con `unico` en curso: clave → AbortController

/**
 * Pide datos al programa y devuelve la respuesta (JSON ya leído; texto si no es JSON).
 *   api('/api/caja/2025-05-28')
 *   api('/api/movimientos', {method: 'POST', body: {...}})          JSON
 *   api('/api/adjuntos', {method: 'POST', form: formData})            archivos
 * Opciones: method · body (objeto o FormData) · form · unico: 'clave' (solo GET: cancela el pedido anterior con la
 * misma clave; el viejo termina con un error .viejo que avisarError ignora) · sesion: false (si la sesión terminó, no
 * abre el diálogo: para pedidos de fondo) · headers · signal.
 * Si la sesión terminó (401) abre «Su sesión terminó», y al volver a entrar repite ESTE MISMO pedido (mismo cuerpo,
 * mismo token_envio). Errores: ErrorApi con .status, .detalle y .datos (el cuerpo de la respuesta).
 */
async function api(url, opciones = {}) {
  const metodo = String(opciones.method || opciones.metodo || 'GET').toUpperCase();
  const cabeceras = { Accept: 'application/json', ...(opciones.headers || {}) };
  let cuerpo;
  const form = opciones.form || (typeof FormData !== 'undefined' && opciones.body instanceof FormData ? opciones.body : null);
  if (form) cuerpo = form;
  else if (opciones.body !== undefined && opciones.body !== null) {
    cabeceras['Content-Type'] = 'application/json';
    cuerpo = JSON.stringify(opciones.body);
  }
  const clave = metodo === 'GET' && opciones.unico ? String(opciones.unico) : null;
  let control = null;
  if (clave) {
    const previo = _controles.get(clave);
    if (previo) previo.abort();
    control = new AbortController();
    _controles.set(clave, control);
  }
  try {
    for (let intento = 0; ; intento++) {
      let resp, datos;
      try {
        resp = await fetch(url, { method: metodo, headers: cabeceras, body: cuerpo, credentials: 'same-origin',
          signal: control ? control.signal : opciones.signal });
      } catch (e) {
        if (e && e.name === 'AbortError') throw _errorViejo(url);
        throw new ErrorApi(Mensajes.sinConexion, 0, null, { sinConexion: true, url });
      }
      try { datos = await _leerRespuesta(resp); } catch (e) { throw _errorViejo(url); }
      if (control && control.signal.aborted) throw _errorViejo(url);
      if (resp.status === 401) {
        if (opciones.sesion !== false && intento === 0 && await Sesion.recuperar()) continue;
        // En el propio ingreso, un 401 es una contraseña equivocada, no una sesión que terminó
        throw new ErrorApi(_mensajeDe(401, datos), 401, datos && datos.detail,
          { sesion: !opciones.ingreso, url, datos: _cuerpoDe(datos) });
      }
      if (resp.ok) return datos;
      const detalle = datos && typeof datos === 'object' && 'detail' in datos ? datos.detail : datos;
      throw new ErrorApi(_mensajeDe(resp.status, datos), resp.status, detalle, { url, datos: _cuerpoDe(datos) });
    }
  } finally {
    if (clave && _controles.get(clave) === control) _controles.delete(clave);
  }
}

/** Identificador de un envío (SER-01): se crea al abrir el formulario, viaja como token_envio, un reintento del MISMO
    envío lo repite (el programa no duplica) y se renueva después de guardar. Sirve también fuera de https. */
function tokenEnvio() {
  const c = window.crypto;
  if (c && typeof c.randomUUID === 'function') {
    try { return c.randomUUID(); } catch (e) { /* sin contexto seguro: sigue abajo */ }
  }
  const b = new Uint8Array(16);
  if (c && c.getRandomValues) c.getRandomValues(b);
  else for (let i = 0; i < 16; i++) b[i] = Math.floor(Math.random() * 256);
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, x => x.toString(16).padStart(2, '0')).join('');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

const _numerosDePedido = new Map();

/** Contador para descartar respuestas viejas (FRO-07):
      const p = ultimoPedido('extracto'); const r = await api(url); if (!p.vigente()) return; this.datos = r; */
function ultimoPedido(clave = '') {
  const n = (_numerosDePedido.get(clave) || 0) + 1;
  _numerosDePedido.set(clave, n);
  return { numero: n, vigente: () => _numerosDePedido.get(clave) === n };
}

/* fetch que, si la sesión terminó (401 o la página de ingreso), abre el diálogo y repite una vez. */
async function _traerConSesion(url, opciones = {}) {
  for (let intento = 0; ; intento++) {
    let resp;
    try {
      resp = await fetch(url, { credentials: 'same-origin', ...opciones });
    } catch (e) {
      throw new ErrorApi(Mensajes.sinConexion, 0, null, { sinConexion: true, url });
    }
    let alIngreso = false;
    try { alIngreso = resp.redirected && new URL(resp.url).pathname === '/login'; } catch (e) { /* url rara */ }
    if (resp.status === 401 || alIngreso) {
      if (intento === 0 && await Sesion.recuperar()) continue;
      throw new ErrorApi(Mensajes.sesion, 401, null, { sesion: true, url });
    }
    return resp;
  }
}

function _nombreDeArchivo(disposicion) {
  if (!disposicion) return '';
  let m = /filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)/.exec(disposicion);
  if (m) { try { return decodeURIComponent(m[1].trim().replace(/^"|"$/g, '')); } catch (e) { /* sigue */ } }
  m = /filename\s*=\s*"?([^";]+)"?/.exec(disposicion);
  return m ? m[1].trim() : '';
}

function _nombreDeUrl(url) {
  try {
    const partes = new URL(url, location.href).pathname.split('/');
    return decodeURIComponent(partes[partes.length - 1] || '');
  } catch (e) { return ''; }
}

/** Descarga un archivo (Excel, copia...) sin salir de la pantalla. Si falla, lo dice en un aviso (FRO-17).
    Devuelve true si se descargó. */
async function descargar(url, nombre) {
  const espera = avisar('Preparando la descarga…', { tipo: 'info', ms: 0 });
  try {
    const resp = await _traerConSesion(url, { headers: { Accept: '*/*' } });
    if (!resp.ok) {
      const datos = await _leerRespuesta(resp);
      throw new ErrorApi(_mensajeDe(resp.status, datos), resp.status, datos && datos.detail,
        { url, datos: _cuerpoDe(datos) });
    }
    const blob = await resp.blob();
    const archivo = nombre || _nombreDeArchivo(resp.headers.get('content-disposition')) || _nombreDeUrl(url) || 'archivo';
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = archivo;
    a.hidden = true;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    espera.cerrar();
    avisar('Archivo descargado', { detalle: archivo });
    return true;
  } catch (e) {
    espera.cerrar();
    if (e.sesion || e.viejo) avisarError(e);
    else avisar('No se pudo descargar el archivo', { tipo: 'error', detalle: _frase(e),
      accion: { texto: 'Reintentar', icono: 'refrescar', fn: () => descargar(url, nombre) } });
    return false;
  }
}

/** Datos de la sesión que la página trae (_dialogos.html) y la recuperación cuando vence. */
const Sesion = {
  _datos: null,
  _promesa: null,
  _resolver: null,
  _dialogo: null,          // componente «Su sesión terminó» (_dialogos.html)
  datos() {
    if (this._datos) return this._datos;
    let d = null;
    try {
      const el = document.getElementById('datos-sesion');
      if (el) d = JSON.parse(el.textContent);
    } catch (e) { d = null; }
    if (d) { this._datos = d; return d; }
    return { usuario: null, pagina: (document.body && document.body.dataset.pagina) || '', hoy: hoyISO() };
  },
  usuario() { return this.datos().usuario || null; },
  pagina() { return this.datos().pagina || (document.body && document.body.dataset.pagina) || ''; },
  esAdmin() { const u = this.usuario(); return !!u && u.rol === 'admin'; },
  /* «Otro usuario» (y «Entrar» del aviso): login.html dice «Su sesión terminó» con vencida=1 y guarda volver en un
     campo oculto. */
  urlIngreso() { return '/login?vencida=1&volver=' + encodeURIComponent(location.pathname + location.search); },
  ingresar(usuario, clave) {
    return api('/api/sesion/ingresar', { method: 'POST', body: { usuario, clave }, sesion: false, ingreso: true });
  },
  /* Abre «Su sesión terminó» (una sola vez aunque fallen varios pedidos a la vez). Resuelve true si volvió a entrar. */
  recuperar() {
    if (this._promesa) return this._promesa;
    if (!this._dialogo) return Promise.resolve(false);
    this._promesa = new Promise(res => { this._resolver = res; });
    this._dialogo.abrir();
    return this._promesa;
  },
  _terminar(ok) {
    const r = this._resolver;
    this._resolver = null;
    this._promesa = null;
    if (ok) window.dispatchEvent(new CustomEvent('sesion-renovada'));
    if (r) r(!!ok);
  },
};

/* ---------------------------------------------------------------------------------------------------------------------
   4. Avisos flotantes (NOTAS.md «Avisos»)
   Abajo a la izquierda, 8 segundos (se quedan con el cursor o el foco encima), como mucho tres, con cierre a mano y
   una acción opcional («Deshacer»). Solo el aviso recibe clics. Se anuncian a los lectores de pantalla.
   --------------------------------------------------------------------------------------------------------------------- */
const _TIPOS_AVISO = {
  ok: 'ok', bien: 'ok', info: 'info', atencion: 'atencion', alerta: 'atencion', error: 'error',
};
const _ICONO_AVISO = { ok: 'comprobado', info: 'info', atencion: 'alerta', error: 'error' };
const _CLASE_AVISO = { ok: '', info: '', atencion: 'toast-alerta', error: 'toast-error' };

/** Ícono de _iconos.html para dibujar desde JavaScript (los trae _dialogos.html). null si no está. */
function iconoSVG(nombre) {
  const t = document.getElementById('iconos-js');
  const svg = t && t.content.querySelector(`[data-icono="${nombre}"] > svg`);
  return svg ? svg.cloneNode(true) : null;
}

function _contenedorAvisos() {
  let c = document.getElementById('avisos') || document.querySelector('.toasts');
  if (!c) {
    c = document.createElement('div');
    c.className = 'toasts';
    c.id = 'avisos';
    (document.body || document.documentElement).appendChild(c);
  }
  if (!c.hasAttribute('aria-live')) c.setAttribute('aria-live', 'polite');
  return c;
}

/* Dónde se ven los avisos (QA1-administradora-07). Abajo a la izquierda, como dice el diseño (sistema.css), salvo que
   ahí tapen algo que se usa o se lee: un botón, un enlace, un campo o una cifra (el pie de la hoja, «Deshacer esta
   importación», los totales de Depurar). Entonces la columna sube justo encima de eso, sin pasar de la mitad de la
   pantalla; si no hay lugar libre, va arriba, como con un cuadro abierto. Con un cuadro abierto manda sistema.css.
   Solo cuenta lo que de verdad se ve (lo que quedó fuera de una zona con desplazamiento no). */
const _TAPAR_NO = 'a[href], button, input:not([type="hidden"]), select, textarea, summary, [role="button"], '
  + '[tabindex]:not([tabindex="-1"]), .din';
const _AVISO_MARGEN = 8;          // px entre el aviso y lo que no tapa
const _AVISO_ARRIBA = '12px';     // la altura de arriba de sistema.css (body:has(.velo…) .toasts)

function _hayCuadroAbierto() {
  return (typeof Dialogos !== 'undefined' && Dialogos.pila.length > 0)
    || !!document.querySelector('.velo:not([hidden]):not(.muestra-velo)');
}

/* ¿Se ve `el` en la franja [izq, der] × [arriba, abajo]? Lo que está encima en ese punto es él o algo suyo. */
function _seVeEnFranja(el, r, izq, der, arriba, abajo, avisos) {
  const x = (Math.max(r.left, izq) + Math.min(r.right, der)) / 2;
  const y = (Math.max(r.top, arriba) + Math.min(r.bottom, abajo)) / 2;
  if (!(x >= 0 && y >= 0 && x < window.innerWidth && y < window.innerHeight)) return false;
  const encima = document.elementsFromPoint(x, y).find(e => !avisos.contains(e));
  return !!encima && (encima === el || el.contains(encima));
}

function _ubicarAvisos() {
  const c = document.getElementById('avisos') || document.querySelector('.toasts');
  if (!c) return;
  c.style.removeProperty('top');
  c.style.removeProperty('bottom');
  if (!c.children.length || _hayCuadroAbierto()) return;
  const caja = c.getBoundingClientRect();             // en su lugar de siempre, abajo a la izquierda
  if (!caja.width || !caja.height) return;
  const alto = window.innerHeight;
  const izq = caja.left - _AVISO_MARGEN, der = caja.right + _AVISO_MARGEN;
  const tope = alto / 2;                              // no sube más allá de la mitad de la pantalla
  const estorbos = [];
  for (const el of document.querySelectorAll(_TAPAR_NO)) {
    if (c.contains(el) || el.matches('[role="region"], .desplaza')) continue;   // una zona que se desplaza no es un control
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height || r.height > alto / 3) continue;
    if (r.right <= izq || r.left >= der || r.bottom <= tope || r.top >= alto) continue;
    if (!_seVeEnFranja(el, r, izq, der, tope, alto, c)) continue;
    // Con su renglón o su pie entero: el nombre de un total va encima de la cifra («Ingresos» sobre «$ 54.000»)
    const bloque = el.closest('[class*="-pie"], tr, li, dl');
    const rb = bloque && bloque.getBoundingClientRect();
    estorbos.push(rb && rb.height && rb.height <= alto / 3 ? rb : r);
  }
  if (!estorbos.length) return;
  let fondo = caja.bottom;
  while (fondo - caja.height >= tope) {
    const arriba = fondo - caja.height;
    const choca = estorbos.filter(r => r.top < fondo + _AVISO_MARGEN && r.bottom > arriba - _AVISO_MARGEN);
    if (!choca.length) {
      if (fondo !== caja.bottom) c.style.bottom = Math.round(alto - fondo) + 'px';
      return;
    }
    fondo = Math.min(...choca.map(r => r.top)) - _AVISO_MARGEN;
  }
  c.style.top = _AVISO_ARRIBA;
  c.style.bottom = 'auto';
}

/* Después de dibujar lo que trajo el cambio (Alpine pinta antes del cuadro siguiente) y otra vez un poco después, por
   lo que llega más tarde (una lista que se vuelve a pedir). */
let _relojAvisos = null;
function _reubicarAvisos() {
  // Si algo falla al medir, el aviso se queda en su lugar de siempre (y no sale otro aviso por eso)
  const ubicar = () => { try { _ubicarAvisos(); } catch (e) { console.warn('avisos:', e); } };
  requestAnimationFrame(ubicar);
  clearTimeout(_relojAvisos);
  _relojAvisos = setTimeout(ubicar, 400);
}
window.addEventListener('resize', () => {
  const c = document.getElementById('avisos');
  if (c && c.children.length) _reubicarAvisos();
});

/**
 * Aviso flotante. avisar('Gasto registrado') · avisar('No se pudo imprimir', {tipo: 'error', detalle: 'Revise…'})
 * avisar('Guía anulada', {accion: {texto: 'Deshacer', fn: () => …}})
 * Opciones: tipo 'ok' | 'info' | 'atencion' | 'error' · detalle (segunda línea) · accion {texto, fn} · ms (8000; 0 =
 * hasta que se cierre). Devuelve {cerrar()}. Un aviso igual a uno visible no se repite: reinicia su tiempo.
 */
function avisar(texto, opciones = {}) {
  if (typeof opciones === 'string') opciones = { tipo: opciones };
  const tipo = _TIPOS_AVISO[opciones.tipo] || 'ok';
  const detalle = opciones.detalle || '';
  const ms = opciones.ms === undefined || opciones.ms === null ? 8000 : Number(opciones.ms) || 0;
  const firma = `${tipo}|${texto}|${detalle}`;
  const c = _contenedorAvisos();
  const igual = [...c.children].find(el => el._firma === firma && el._aviso);
  if (igual) { igual._aviso.reiniciar(ms); return igual._aviso; }

  const el = document.createElement('div');
  el.className = ('toast ' + _CLASE_AVISO[tipo]).trim();
  el.setAttribute('role', tipo === 'error' ? 'alert' : 'status');
  el._firma = firma;
  const ico = iconoSVG(_ICONO_AVISO[tipo]);
  if (ico) el.appendChild(ico);
  const cuerpo = document.createElement('div');
  cuerpo.className = 'toast-texto';
  cuerpo.textContent = String(texto ?? '');
  if (detalle) {
    const s = document.createElement('small');
    s.textContent = detalle;
    cuerpo.appendChild(s);
  }
  el.appendChild(cuerpo);

  let reloj = null, restante = ms, inicio = 0, pausas = 0, cerrado = false;
  let previo = null;      // lo que tenía el foco antes de entrar al aviso: ahí vuelve si se quita con el foco dentro
  const cerrar = () => {
    if (cerrado) return;
    cerrado = true;
    clearTimeout(reloj);
    const conFoco = el.contains(document.activeElement);
    el.remove();
    _reubicarAvisos();
    if (conFoco) _devolverFocoDeAviso(previo);
  };
  const correr = () => {
    clearTimeout(reloj);
    if (!restante || cerrado) return;
    inicio = Date.now();
    reloj = setTimeout(cerrar, restante);
  };
  const pausar = () => {
    if (pausas++ > 0 || !reloj) return;
    clearTimeout(reloj);
    reloj = null;
    restante = Math.max(1500, restante - (Date.now() - inicio));
  };
  const seguir = () => {
    pausas = Math.max(0, pausas - 1);
    if (pausas === 0 && !reloj) correr();
  };

  if (opciones.accion && opciones.accion.texto) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'btn';
    const icoAccion = iconoSVG(opciones.accion.icono || (/^deshacer$/i.test(opciones.accion.texto) ? 'deshacer' : ''));
    if (icoAccion) b.appendChild(icoAccion);
    b.append(opciones.accion.texto);
    b.addEventListener('click', () => {
      cerrar();
      try {
        const r = opciones.accion.fn && opciones.accion.fn();
        if (r && typeof r.catch === 'function') r.catch(avisarError);
      } catch (e) { avisarError(e); }
    });
    const sep = document.createElement('span');
    sep.className = 'separador';
    sep.setAttribute('aria-hidden', 'true');
    el.append(b, sep);
  }
  const x = document.createElement('button');
  x.type = 'button';
  x.className = 'btn btn-icono';
  x.setAttribute('aria-label', 'Cerrar aviso');
  x.title = 'Cerrar aviso';
  const icoX = iconoSVG('cerrar');
  if (icoX) x.appendChild(icoX); else x.textContent = '×';
  x.addEventListener('click', cerrar);
  el.appendChild(x);

  el.addEventListener('mouseenter', pausar);
  el.addEventListener('mouseleave', seguir);
  el.addEventListener('focusin', e => {
    if (el.contains(e.relatedTarget)) return;          // de la acción a la X: sigue el mismo foco de antes
    previo = e.relatedTarget;
    pausar();
  });
  el.addEventListener('focusout', e => { if (!el.contains(e.relatedTarget)) seguir(); });

  const manejo = {
    cerrar,
    reiniciar(nuevo = ms) { restante = nuevo; if (pausas === 0) correr(); },
    elemento: el,
  };
  el._aviso = manejo;
  c.appendChild(el);
  while (c.children.length > 3) {
    const viejo = c.firstElementChild;
    if (viejo._aviso) viejo._aviso.cerrar(); else viejo.remove();
  }
  _reubicarAvisos();
  correr();
  return manejo;
}

/* Al quitar un aviso que tenía el foco (su acción, su X), el foco vuelve a donde estaba antes de entrar al aviso si
   sigue en la página y se ve; si no, al diálogo abierto o al contenido de la pantalla (no se pierde en el cuerpo). */
function _devolverFocoDeAviso(previo) {
  const sirve = !!previo && previo !== document.body && previo.isConnected && typeof previo.focus === 'function'
    && (_enfocable(previo) || (previo.hasAttribute('tabindex') && _visible(previo) && !previo.closest('[inert]')));
  if (sirve) {
    previo.focus();
    if (document.activeElement === previo) return;
  }
  const arriba = Dialogos.arriba();
  if (arriba) { Dialogos._enfocarInicial(arriba); return; }
  const contenido = document.getElementById('contenido');
  if (contenido) contenido.focus({ preventScroll: true });
}

/** Aviso de error a partir de un error. Ignora los pedidos reemplazados; si la sesión terminó, ofrece «Entrar»;
    un fallo de programación muestra una frase clara (el detalle queda en la consola). */
function avisarError(e, opciones = {}) {
  if (!e) return null;
  if (e.viejo) return null;
  if (e.sesion) {
    const aviso = avisar(Mensajes.sesion, { tipo: 'error', accion: { texto: 'Entrar', fn: () => { location.href = Sesion.urlIngreso(); } }, ...opciones });
    if (aviso && aviso.elemento) aviso.elemento.dataset.sesion = '1';     // se quita al volver a entrar
    return aviso;
  }
  return avisar(_frase(e), { tipo: 'error', ...opciones });
}

/* Al volver a entrar («Su sesión terminó» › contraseña › Enter) se quitan los avisos de la sesión que terminó: su
   «Entrar» llevaba a la pantalla de ingreso con la sesión ya activa (QA1-cajero-19). */
window.addEventListener('sesion-renovada', () => {
  document.querySelectorAll('.toasts [data-sesion]').forEach(el => { if (el._aviso) el._aviso.cerrar(); else el.remove(); });
});

/* Frase para la persona a partir de un error: la del programa, o una clara si fue un fallo de programación (el
   detalle técnico queda en la consola). */
function _frase(e) {
  if (typeof e === 'string') return e;
  if (e instanceof Error && !(e instanceof ErrorApi)
      && ['TypeError', 'ReferenceError', 'SyntaxError', 'RangeError'].includes(e.name)) {
    console.error(e);
    return Mensajes.pantalla;
  }
  return (e && e.message) || String(e);
}

/* ---------------------------------------------------------------------------------------------------------------------
   5. Diálogos
   Una pila: el último abierto queda arriba con su velo; Escape cierra solo el de arriba (si tiene datos escritos,
   pregunta); clic en el velo cierra solo si se presionó Y soltó en el velo, el diálogo lleva abierto medio segundo o
   más y no es el segundo clic de un doble clic, y nunca si el diálogo tiene datos; presionar en el velo no le quita el
   foco al diálogo. Doble clic: el segundo clic que cae hasta medio segundo después de abrir o cerrar un diálogo no
   llega a nada (ni cierra el que abrió el primero, ni responde la pregunta, ni pulsa lo que quedó debajo). El foco
   entra al primer campo (o al indicado), Tab queda adentro y al cerrar vuelve a donde estaba; la página de atrás queda
   `inert`. Enter = botón marcado con data-principal. Las pantallas lo usan con la directiva x-dialogo (sección 9).
   --------------------------------------------------------------------------------------------------------------------- */
const _ENFOCABLES = 'a[href], area[href], button, input:not([type="hidden"]), select, textarea, iframe, summary, '
  + '[tabindex], [contenteditable="true"]';
const _GRACIA_DOBLE_CLIC = 500;   // ms después de abrir o cerrar un diálogo en que el 2.º clic de un doble clic no pasa

function _visible(el) {
  return !!el && el.isConnected && !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length)
    && getComputedStyle(el).visibility !== 'hidden';
}

function _enfocable(el) {
  return !!el && _visible(el) && !el.disabled && !el.closest('[inert]') && el.tabIndex >= 0;
}

function _esEditable(el) {
  if (!el || el.nodeType !== 1) return false;
  if (el.isContentEditable) return true;
  if (el.tagName === 'TEXTAREA') return !el.readOnly && !el.disabled;
  if (el.tagName === 'SELECT') return !el.disabled;
  if (el.tagName !== 'INPUT') return false;
  const t = (el.getAttribute('type') || 'text').toLowerCase();
  return !['button', 'submit', 'reset', 'checkbox', 'radio', 'file', 'image', 'range', 'color', 'hidden'].includes(t)
    && !el.readOnly && !el.disabled;
}

function _textoDe(el) {
  if (!el) return '';
  if (el.isContentEditable) return el.textContent;
  return 'value' in el ? el.value : '';
}

/* Devuelve un campo a su texto anterior y avisa a Alpine (x-model, x-dinero) con un evento input. */
function _restaurarCampo(el, texto) {
  if (!el || texto === null || texto === undefined) return;
  if (el.isContentEditable) el.textContent = texto;
  else if ('value' in el) el.value = texto;
  el.dispatchEvent(new Event('input', { bubbles: true }));
  if (el.tagName === 'SELECT') el.dispatchEvent(new Event('change', { bubbles: true }));
}

let _secuenciaId = 0;
function _idNuevo(prefijo) { _secuenciaId += 1; return `${prefijo}-${_secuenciaId}`; }

const Dialogos = {
  pila: [],
  _inertes: [],
  _presionEn: null,
  _ultimoEnter: -1,
  _cerradoEn: -1e9,          // performance.now() del último cierre (doble clic: ver _dobleReciente)

  /** Diálogo de arriba (o null). */
  arriba() { return this.pila[this.pila.length - 1] || null; },

  /** true si hay un diálogo abierto (de la pila o un .modal-fondo visible de una pantalla anterior). */
  abierto() {
    return this.pila.length > 0 || [...document.querySelectorAll('.modal-fondo')].some(m => m.getClientRects().length > 0);
  },

  /**
   * Pone un diálogo en la pila. `velo` es el fondo (.velo); el panel es su .dialogo. Opciones:
   *   cerrar(como)   lo cierra de verdad (obligatorio; como: 'escape' | 'fondo' | 'boton')
   *   cambios()      true si tiene datos escritos sin guardar
   *   foco           elemento, selector o función que lo devuelve: dónde empieza el foco
   *   fondo: false   el clic en el velo no lo cierra · escape: false  Escape no lo cierra
   *   enter: false   Enter no pulsa el botón principal · tipo: 'confirmacion'
   *   descartar      textos propios de la pregunta al cerrar con datos: {titulo, mensaje, boton, cancelar} o una
   *                  función que lo devuelva (se llama al preguntar); lo que falte, con el texto general
   *   lecturaEnClave: true  una lectura de la pistola en su contraseña tampoco entra (el cuadro de la sesión)
   */
  abrir(velo, opciones = {}) {
    const ya = this.pila.find(r => r.velo === velo);
    if (ya) return ya;
    const panel = opciones.panel || velo.querySelector('.dialogo, .modal, [role="dialog"], [role="alertdialog"]') || velo;
    const r = { velo, panel, op: opciones, previo: document.activeElement, abiertoEn: performance.now() };
    if (!panel.hasAttribute('role')) panel.setAttribute('role', 'dialog');
    panel.setAttribute('aria-modal', 'true');
    if (!panel.hasAttribute('aria-labelledby') && !panel.hasAttribute('aria-label')) {
      const h = panel.querySelector('h2, h1, h3');
      if (h) {
        if (!h.id) h.id = _idNuevo('dialogo-titulo');
        panel.setAttribute('aria-labelledby', h.id);
      }
    }
    if (!panel.hasAttribute('tabindex')) panel.setAttribute('tabindex', '-1');
    this.pila.push(r);
    velo.style.zIndex = String(50 + this.pila.length);   // el último queda arriba aunque esté antes en la página
    this._ponerInert();
    requestAnimationFrame(() => this._enfocarInicial(r));
    _reubicarAvisos();                                    // con un cuadro abierto, arriba (sistema.css)
    return r;
  },

  /** Quita un diálogo de la pila (no lo oculta: eso lo hace quien lo abrió). Devuelve el foco. */
  cerrar(velo) {
    const i = this.pila.findIndex(r => r.velo === velo);
    if (i < 0) return;
    const [r] = this.pila.splice(i, 1);
    this._cerradoEn = performance.now();
    velo.style.zIndex = '';
    this._ponerInert();
    _reubicarAvisos();                                    // vuelven abajo sin tapar lo que quedó a la vista
    const activo = document.activeElement;
    if (activo && activo !== document.body && activo.isConnected && !r.velo.contains(activo)) return;
    const arriba = this.arriba();
    let destino = r.previo;
    // Vuelve también a lo que tenía el foco sin estar en el orden de Tab (tabindex="-1": el título o el contenido
    // después de «Ir al contenido»); si ya no se puede, al botón del menú de donde salió.
    const restaurable = el => _enfocable(el) || (!!el && el.hasAttribute && el.hasAttribute('tabindex')
      && _visible(el) && !el.closest('[inert]'));
    if (destino && !restaurable(destino)) {
      const menu = destino.closest && destino.closest('.menu[id]');
      destino = menu ? document.querySelector(`[aria-controls="${menu.id}"]`) : null;
    }
    if (arriba && !(destino && arriba.panel.contains(destino))) { this._enfocarInicial(arriba); return; }
    if (destino && restaurable(destino)) destino.focus();
  },

  /** Pide cerrar el de arriba como lo haría la persona. como: 'escape' (si tiene datos escritos, pregunta antes),
      'fondo' (clic en el velo: nunca cierra si tiene datos) o 'boton' (un botón con data-cerrar: cierra sin
      preguntar, porque la persona lo pidió). */
  async pedirCierre(r = this.arriba(), como = 'boton') {
    if (!r || r.cerrando) return false;
    if (como === 'escape' && r.op.escape === false) return false;
    if (como === 'fondo' && r.op.fondo === false) return false;
    const cambios = como !== 'boton' && this._tieneCambios(r);
    if (como === 'fondo' && cambios) return false;
    if (cambios) {
      r.cerrando = true;
      const si = await confirmar({ ...this._textoDescartar(r), peligro: true });
      r.cerrando = false;
      if (!si) return false;
    }
    if (typeof r.op.cerrar === 'function') r.op.cerrar(como);
    return true;
  },

  _tieneCambios(r) {
    try { return !!(r.op.cambios && r.op.cambios()); } catch (e) { return false; }
  },

  /* Textos de la pregunta al cerrar con datos: los del cuadro (opción descartar) y, lo que no traiga, los generales. */
  _textoDescartar(r) {
    let propio = r.op.descartar;
    if (typeof propio === 'function') {
      try { propio = propio(); } catch (e) { console.error(e); propio = null; }
    }
    if (!propio || typeof propio !== 'object') propio = {};
    return {
      titulo: propio.titulo || '¿Descartar lo que escribió?',
      mensaje: propio.mensaje || 'Si cierra este cuadro, lo que escribió no se guarda.',
      boton: propio.boton || 'Descartar',
      cancelar: propio.cancelar || 'Seguir escribiendo',
    };
  },

  _enfocables(panel) {
    return [...panel.querySelectorAll(_ENFOCABLES)].filter(_enfocable);
  },

  _enfocarInicial(r) {
    if (this.arriba() !== r || !r.velo.isConnected) return;
    const p = r.panel;
    let el = typeof r.op.foco === 'function' ? r.op.foco() : r.op.foco;
    if (typeof el === 'string') el = p.querySelector(el);
    if (!_enfocable(el)) el = [...p.querySelectorAll('[data-foco-inicial], [autofocus]')].find(_enfocable);
    if (!el) {
      el = [...p.querySelectorAll('input, select, textarea')]
        .find(x => _enfocable(x) && !x.readOnly && x.type !== 'file');
    }
    if (!el) el = [...p.querySelectorAll('[data-principal]')].find(_enfocable);
    if (!el) el = this._enfocables(p).find(x => !x.matches('.dialogo-cabeza *'));
    if (!el) el = this._enfocables(p)[0];
    (el || p).focus();
  },

  _ponerInert() {
    for (const el of this._inertes) el.inert = false;
    this._inertes = [];
    const r = this.arriba();
    if (!r) return;
    for (let nodo = r.velo; nodo && nodo.parentElement && nodo !== document.body; nodo = nodo.parentElement) {
      for (const hermano of nodo.parentElement.children) {
        if (hermano === nodo || hermano.inert || ['SCRIPT', 'TEMPLATE', 'STYLE', 'LINK'].includes(hermano.tagName)
            || hermano.id === 'avisos' || hermano.classList.contains('toasts')) continue;
        hermano.inert = true;
        this._inertes.push(hermano);
      }
    }
  },

  /* Teclado en fase de captura: Enter de la pistola o que viene de antes de abrir, y Tab atrapado. */
  _capturar(e) {
    const r = this.arriba();
    if (!r) return;
    if (e.key === 'Enter') {
      if (e.type === 'keydown') {
        this._ultimoEnter = e.timeStamp;
        const deAntes = e.timeStamp < r.abiertoEn;
        // En una contraseña no se lee con la pistola: quien escribe rápido su clave no pierde el Enter. Salvo en el
        // cuadro de la sesión (lecturaEnClave): ahí el Enter de una lectura intentaría entrar con las cifras leídas
        const rafaga = _Ritmo.rafaga(e) && !(e.target && e.target.type === 'password' && !r.op.lecturaEnClave);
        if (deAntes || rafaga || e.repeat) {     // e.repeat: Enter sostenido, nunca acepta dos veces
          e.preventDefault();
          e.stopPropagation();
          if (rafaga) this._lecturaConDialogo(r);
        }
      } else if (this._ultimoEnter < r.abiertoEn) {   // keypress/keyup de un Enter que empezó antes de abrir
        e.preventDefault();
        e.stopPropagation();
      }
      return;
    }
    if (e.type === 'keydown' && e.key === 'Tab') this._atrapar(e, r);
  },

  /* La pistola leyó con un diálogo abierto: el Enter no acepta nada. Si el cursor estaba en un campo que acepta
     lecturas (data-acepta-lectura, por ejemplo el de la guía), el campo queda solo con el código y recibe el evento
     `lectura` ({detail: {codigo}}). Si no, el campo vuelve a como estaba, suena el error y se avisa. En el cuadro de
     la sesión (lecturaEnClave) la contraseña vuelve siempre a lo que tenía: las cifras leídas no se quedan en ella. */
  _lecturaConDialogo(r) {
    const campo = _Ritmo.campo, antes = _Ritmo.antes;
    const codigo = _Ritmo.codigo.trim();
    const acepta = campo && campo.closest && r.panel.contains(campo) && campo.closest('[data-acepta-lectura]');
    _Ritmo.reiniciar();
    if (acepta) {
      if (_esEditable(campo)) _restaurarCampo(campo, codigo);
      campo.dispatchEvent(new CustomEvent('lectura', { bubbles: true, detail: { codigo } }));
      return;
    }
    if (r.op.lecturaEnClave) {
      if (campo && _esEditable(campo) && r.panel.contains(campo)) _restaurarCampo(campo, antes);
      Sonido.error();
      avisar('Se leyó un código con el cuadro de la sesión abierto', {
        tipo: 'atencion', detalle: 'Escriba su contraseña y vuelva a pasar la pistola.',
      });
      return;
    }
    if (campo && _esEditable(campo) && r.panel.contains(campo) && codigo.length >= 6) _restaurarCampo(campo, antes);
    Sonido.error();
    avisar('Se leyó un código con un cuadro abierto', {
      tipo: 'atencion', detalle: 'No se registró. Termine o cierre el cuadro y vuelva a pasar la pistola.',
    });
  },

  _atrapar(e, r) {
    const focos = this._enfocables(r.panel);
    const activo = document.activeElement;
    if (!focos.length) { e.preventDefault(); r.panel.focus(); return; }
    const primero = focos[0], ultimo = focos[focos.length - 1];
    if (!r.panel.contains(activo)) { e.preventDefault(); (e.shiftKey ? ultimo : primero).focus(); }
    else if (e.shiftKey && (activo === primero || activo === r.panel)) { e.preventDefault(); ultimo.focus(); }
    else if (!e.shiftKey && activo === ultimo) { e.preventDefault(); primero.focus(); }
  },

  /* Teclado en fase de burbuja (después de los campos): Escape y Enter. */
  _burbuja(e) {
    const r = this.arriba();
    if (!r || e.defaultPrevented) return;
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopImmediatePropagation();      // los @keydown.escape.window de las pantallas anteriores no cierran todo
      this.pedirCierre(r, 'escape');
      return;
    }
    if (e.key !== 'Enter' || e.isComposing || e.shiftKey || e.ctrlKey || e.altKey || e.metaKey) return;
    if (r.op.enter === false || !r.panel.contains(e.target)) return;
    const t = e.target;
    if (['TEXTAREA', 'BUTTON', 'A', 'SUMMARY'].includes(t.tagName) || t.isContentEditable) return;
    if (t.tagName === 'INPUT' && ['button', 'submit', 'reset', 'file', 'image'].includes(t.type)) return;
    const principal = [...r.panel.querySelectorAll('[data-principal]')].find(b => _visible(b) && !b.disabled);
    if (!principal) return;
    e.preventDefault();
    principal.click();
  },

  _presion(e) { this._presionEn = e.target; },

  /* ¿Es el segundo clic (o el tercero) de un doble clic que cae hasta medio segundo después de abrir o cerrar un
     diálogo? Ese clic no llega a nada: el primero ya hizo lo suyo. */
  _dobleReciente(e) {
    if (!(e.detail > 1)) return false;
    const ahora = performance.now(), r = this.arriba();
    return ahora - this._cerradoEn < _GRACIA_DOBLE_CLIC || (!!r && ahora - r.abiertoEn < _GRACIA_DOBLE_CLIC);
  },

  /* Presión del ratón (captura): la que cae en el velo del de arriba, o la del segundo clic de un doble clic recién
     abierto o cerrado un diálogo, no mueve el foco (lo que se escribe sigue llegando al campo del diálogo). */
  _presionRaton(e) {
    const r = this.arriba();
    if ((r && e.target === r.velo) || this._dobleReciente(e)) e.preventDefault();
  },

  /* Clics (captura): el segundo de un doble clic recién abierto o cerrado un diálogo se detiene; el clic en el velo
     cierra solo si también se presionó en el velo (un arrastre que se suelta afuera no cierra), el diálogo lleva
     abierto medio segundo o más y no es parte de un doble clic; un botón con data-cerrar cierra sin preguntar. */
  _clic(e) {
    if (this._dobleReciente(e)) {
      e.preventDefault();
      e.stopPropagation();
      return;
    }
    const r = this.arriba();
    if (!r) return;
    if (e.target === r.velo) {
      e.preventDefault();
      e.stopPropagation();              // el @click.self de los diálogos anteriores tampoco cierra
      const reposado = performance.now() - r.abiertoEn >= _GRACIA_DOBLE_CLIC;
      if (this._presionEn === r.velo && e.detail < 2 && reposado) this.pedirCierre(r, 'fondo');
      return;
    }
    const boton = e.target.closest && e.target.closest('[data-cerrar]');
    if (boton && r.panel.contains(boton)) {
      e.preventDefault();
      this.pedirCierre(r, 'boton');
    }
  },
};

/** Confirmación propia (en vez de confirm/prompt del navegador). Devuelve una promesa:
 *    false si canceló · true si aceptó · {motivo} si aceptó y se pidió motivo.
 *  const ok = await confirmar({titulo: '¿Anular la guía 606455600825?', mensaje: 'Los $ 100.000 salen de la caja…',
 *                               boton: 'Sí, anular la guía', peligro: true, motivo: 'opcional'});
 *  Opciones: titulo (pregunta con el objeto concreto) · mensaje (la consecuencia) · detalle (nota gris) · boton (el
 *  verbo exacto) · cancelar ('Cancelar') · peligro (botón rojo, ícono rojo y foco inicial en Cancelar) · icono (solo
 *  con peligro: 'anular', 'papelera'…; por defecto 'alerta') · motivo: 'opcional' | 'obligatorio' |
 *  {obligatorio, etiqueta, ejemplo, valor} (con motivo obligatorio el foco empieza en el motivo).
 *  Un Enter de la pistola o uno que venía de la página no la acepta. Si hay otra abierta, espera su turno. */
function confirmar(opciones = {}) {
  const turno = Confirmacion._cola
    .then(() => new Promise(res => setTimeout(res, 0)))       // el evento que la pidió termina antes de abrirla
    .then(() => {
      const c = Confirmacion._comp;
      if (!c) { console.error('confirmar(): esta página no incluye _dialogos.html'); return false; }
      return c.mostrar(opciones);
    });
  Confirmacion._cola = turno.catch(() => false);
  return turno;
}
const Confirmacion = { _comp: null, _cola: Promise.resolve() };

/* ---------------------------------------------------------------------------------------------------------------------
   6. Teclado y pistola
   --------------------------------------------------------------------------------------------------------------------- */

/* Ritmo de las teclas: reconoce la ráfaga de la pistola (caracteres a menos de ~45 ms en promedio) y recuerda en qué
   campo empezó y qué texto tenía antes, para poder devolverlo. Los mismos números de LectorCodigo de siempre
   (ui.md §1.6): una pausa de más de 120 ms empieza otra lectura; hacen falta 4 caracteres o más. */
const _PAUSA_LECTURA = 120;
const _Ritmo = {
  teclas: [],
  codigo: '',
  campo: null,
  antes: null,
  ultima: -1e9,
  registrar(e) {
    if (e.isComposing) return;
    const t = e.timeStamp;
    if (e.key && e.key.length === 1 && !e.ctrlKey && !e.altKey && !e.metaKey) {
      if (!this.teclas.length || t - this.ultima > _PAUSA_LECTURA || e.target !== this.campo) {
        this.teclas = [];
        this.codigo = '';
        this.campo = e.target;
        this.antes = _textoDe(e.target);
      }
      this.teclas.push(t);
      this.codigo += e.key;
      this.ultima = t;
      if (this.teclas.length > 80) { this.teclas.shift(); }
    } else if (!['Enter', 'Tab', 'Shift', 'CapsLock'].includes(e.key)) {
      this.reiniciar();
    }
  },
  /* ¿Este Enter/Tab cierra una ráfaga de la pistola? (4 caracteres o más, promedio < 45 ms, sin pausa al final) */
  rafaga(e, minimo = 4) {
    const n = this.teclas.length;
    if (n < minimo || e.timeStamp - this.ultima > _PAUSA_LECTURA) return false;
    return (this.ultima - this.teclas[0]) / (n - 1) < 45;
  },
  reiniciar() { this.teclas = []; this.codigo = ''; this.campo = null; this.antes = null; },
};

/** Atajos de teclado con su descripción (la ayuda los lista con Atajos.lista()).
 *  const quitar = Atajos.registrar({tecla: 'Ctrl+G', descripcion: 'Agregar gasto', accion: () => …});
 *  Opciones: enCampo (true: también escribiendo en un campo; false: solo fuera de los campos; 'vacio': fuera de los
 *  campos o en uno sin texto, como Ctrl+Z) · enDialogo (true: también con un diálogo abierto) · grupo · mostrar.
 *  Por defecto enCampo es true con Ctrl, Alt o una tecla F, y false con las demás. El último registrado gana (los de
 *  todo el programa, como F1 = ayuda, ceden ante los de la pantalla).
 *  Sin JavaScript: un botón con el atajo escrito (boton(..., atajo='Ctrl+G') de _componentes.html pone
 *  aria-keyshortcuts="Control+G") se pulsa con esa tecla si nadie la registró. Solo teclas F y combinaciones con Ctrl
 *  o Alt; con un diálogo abierto, solo los botones de ese diálogo. */
const Atajos = {
  _lista: [],
  /* Teclas que Edge ya usa y se anulan siempre en el programa (NOTAS.md «Teclado»; FRO-10): F1 ayuda de Edge, F3 y
     Ctrl+G buscar en la página, F5 recargar, F7 navegación con cursor, Ctrl+P imprimir la pantalla, Ctrl+B y Ctrl+D
     favoritos, Ctrl+S guardar la página, y las que abren otra ventana o pestaña: Ctrl+H historial, Ctrl+J descargas,
     Ctrl+U código de la página, Ctrl+O abrir archivo, Ctrl+E y Ctrl+K buscar en internet. */
  _siempre: new Set(['F1', 'F2', 'F3', 'F4', 'F5', 'F7', 'Ctrl+G', 'Ctrl+P', 'Ctrl+B', 'Ctrl+S', 'Ctrl+D', 'Ctrl+E',
    'Ctrl+H', 'Ctrl+J', 'Ctrl+K', 'Ctrl+O', 'Ctrl+U']),
  /* Teclas de edición de texto: un botón con ese atajo no se pulsa mientras se escribe en un campo. */
  _edicion: new Set(['Ctrl+Z', 'Ctrl+Y', 'Ctrl+Shift+Z', 'Ctrl+A', 'Ctrl+C', 'Ctrl+V', 'Ctrl+X']),

  /* 'ctrl+shift+b', 'Mayús+Ctrl+B' → 'Ctrl+Shift+B' (el mismo orden que deEvento). */
  normalizar(tecla) {
    const mods = new Set();
    let k = '';
    for (const p of String(tecla).split('+').map(x => x.trim()).filter(Boolean)) {
      const b = p.toLowerCase();
      if (b === 'ctrl' || b === 'control') mods.add('Ctrl');
      else if (b === 'alt') mods.add('Alt');
      else if (b === 'shift' || b === 'mayús' || b === 'mayus') mods.add('Shift');
      else if (b === 'esc' || b === 'escape') k = 'Esc';
      else if (b === 'enter' || b === 'intro') k = 'Enter';
      else if (/^f\d{1,2}$/.test(b)) k = b.toUpperCase();
      else k = p.length === 1 ? p.toUpperCase() : p[0].toUpperCase() + p.slice(1);
    }
    return [...['Ctrl', 'Alt', 'Shift'].filter(m => mods.has(m)), k].join('+');
  },

  deEvento(e) {
    let k = e.key;
    if (!k || k === 'Control' || k === 'Shift' || k === 'Alt' || k === 'Meta') return '';
    if (k === 'Escape') k = 'Esc';
    else if (k.length === 1) k = k.toUpperCase();
    const partes = [];
    if (e.ctrlKey || e.metaKey) partes.push('Ctrl');
    if (e.altKey) partes.push('Alt');
    if (e.shiftKey && (k.length > 1 || /[A-Z]/.test(k))) partes.push('Shift');
    partes.push(k);
    return partes.join('+');
  },

  registrar(def) {
    const tecla = this.normalizar(def.tecla);
    const a = {
      tecla, descripcion: def.descripcion || '', accion: def.accion || null, grupo: def.grupo || 'En esta pantalla',
      enCampo: def.enCampo ?? /(^|\+)(Ctrl|Alt)\+|^F\d+$/.test(tecla), enDialogo: !!def.enDialogo,
      mostrar: def.mostrar !== false, base: !!def._base,
    };
    this._lista.push(a);
    return () => { const i = this._lista.indexOf(a); if (i >= 0) this._lista.splice(i, 1); };
  },

  /** [{tecla, descripcion, grupo}] de los atajos vigentes (para la ayuda), también los de los botones de la pantalla
      que llevan el atajo escrito. */
  lista() {
    const vistos = new Map();
    const orden = [...this._lista.filter(a => a.base), ...this._lista.filter(a => !a.base)];
    for (const a of orden) if (a.mostrar && a.descripcion) vistos.set(a.tecla, a);
    for (const { tecla, boton } of this._botones(document)) {
      if (!vistos.has(tecla)) vistos.set(tecla, { tecla, descripcion: _nombreBoton(boton), grupo: 'En esta pantalla' });
    }
    return [...vistos.values()].map(({ tecla, descripcion, grupo }) => ({ tecla, descripcion, grupo }));
  },

  /* El registrado que corresponde: el último de la pantalla; si no hay, el de todo el programa. */
  _buscar(combo) {
    let base = null;
    for (let i = this._lista.length - 1; i >= 0; i--) {
      const a = this._lista[i];
      if (a.tecla !== combo || !a.accion) continue;
      if (!a.base) return a;
      base = base || a;
    }
    return base;
  },

  _permitido(a, t) {
    if (a.enCampo === true || !_esEditable(t)) return true;
    if (a.enCampo === 'vacio') return !_textoDe(t) && t.tagName !== 'SELECT';
    return false;
  },

  /* Teclas que un botón puede llevar como atajo propio: F1–F12 (también con Mayús) y combinaciones con Ctrl o Alt. */
  _deBoton: /^(Shift\+)?F\d{1,2}$|^(Ctrl|Alt)\+/,

  /* Botones visibles y activos con atajo escrito (aria-keyshortcuts) dentro de `zona`: [{tecla, boton}]. */
  _botones(zona) {
    const r = [];
    for (const b of zona.querySelectorAll('[aria-keyshortcuts]')) {
      if (!b.matches('button, a[href], [role="button"], input[type="button"], input[type="submit"]')) continue;
      if (b.disabled || b.getAttribute('aria-disabled') === 'true' || b.closest('[inert]') || !_visible(b)) continue;
      for (const k of b.getAttribute('aria-keyshortcuts').split(/\s+/).filter(Boolean)) {
        const tecla = this.normalizar(k);
        if (this._deBoton.test(tecla)) r.push({ tecla, boton: b });
      }
    }
    return r;
  },

  /* El botón con ese atajo escrito: con un diálogo abierto, solo dentro de él. */
  _botonDe(combo, t) {
    if (!this._deBoton.test(combo) || (this._edicion.has(combo) && _esEditable(t))) return null;
    const arriba = Dialogos.arriba();
    if (!arriba && Dialogos.abierto()) return null;          // un .modal-fondo de una pantalla anterior
    const zona = arriba ? arriba.panel : document;
    const hallado = this._botones(zona).find(x => x.tecla === combo);
    return hallado ? hallado.boton : null;
  },

  _tecla(e) {
    if (e.isComposing || e.defaultPrevented) return;
    const combo = this.deEvento(e);
    if (!combo) return;
    const registrado = this._buscar(combo);
    // Con un diálogo abierto, lo de la pantalla de atrás no actúa (salvo enDialogo); un botón del diálogo, sí
    const a = registrado && (!Dialogos.abierto() || registrado.enDialogo) ? registrado : null;
    const boton = a ? null : this._botonDe(combo, e.target);
    const siempre = this._siempre.has(combo) || (/^F\d+$/.test(combo) && !!(registrado || boton));
    if (siempre) e.preventDefault();     // F1, F5, Ctrl+P…: nunca la acción de Edge, haya o no un diálogo
    if ((!a && !boton) || e.repeat) return;   // una tecla sostenida no repite la acción
    if (a && !this._permitido(a, e.target)) return;
    e.preventDefault();
    e.stopPropagation();
    if (boton) { boton.click(); return; }
    try {
      const r = a.accion(e);
      if (r && typeof r.catch === 'function') r.catch(avisarError);
    } catch (err) { avisarError(err); }
  },
};

/** [{tecla, descripcion, grupo}] de los atajos vigentes de esta pantalla (para el panel de ayuda, que va en un iframe:
    Atajos es const y no es propiedad de window, así que el panel llama window.parent.atajosVigentes()). */
function atajosVigentes() { return Atajos.lista(); }

/* Nombre de un botón para la lista de atajos: su texto sin la tecla escrita, o su etiqueta. */
function _nombreBoton(b) {
  const etiqueta = b.getAttribute('aria-label');
  if (etiqueta) return etiqueta;
  const copia = b.cloneNode(true);
  copia.querySelectorAll('.tecla, svg, .giro').forEach(x => x.remove());
  return copia.textContent.replace(/\s+/g, ' ').trim() || b.title || '';
}

/** Pistola lectora (ui.md §1.6). LectorCodigo.escuchar(codigo => …) recibe cada lectura completa.
 *  Modo normal (el de siempre): solo si el cursor NO está en un campo; con el cursor en un campo, la lectura se
 *  escribe ahí. Modo documento: LectorCodigo.escuchar(fn, {modo: 'documento'}) recibe la lectura aunque el cursor esté
 *  en otro campo (FRO-02): el campo vuelve al texto que tenía y el Enter se anula. Los campos con data-acepta-lectura
 *  se respetan (la lectura queda en ellos). Con un diálogo abierto no actúa. Devuelve cómo dejar de escuchar.
 *  Fuera de la caja, si ninguna pantalla escucha, una lectura con el cursor fuera de un campo abre el buscador. */
const LectorCodigo = {
  _cb: null,
  _modo: 'normal',
  _porDefecto: null,
  escuchar(callback, opciones = {}) {
    this._cb = callback;
    this._modo = opciones.modo === 'documento' ? 'documento' : 'normal';
    return () => { if (this._cb === callback) { this._cb = null; this._modo = 'normal'; } };
  },
  _tecla(e) {
    if (e.key !== 'Enter' && e.key !== 'Tab') return;
    if (e.ctrlKey || e.altKey || e.metaKey || e.defaultPrevented) return;
    if (!_Ritmo.rafaga(e)) return;
    const codigo = _Ritmo.codigo.trim();
    if (codigo.length < 4) return;
    const cb = this._cb || this._porDefecto;
    if (!cb || Dialogos.abierto()) return;
    const t = e.target;
    if (_esEditable(t)) {
      if (this._modo !== 'documento' || !this._cb) return;
      if (t.closest('[data-acepta-lectura]') || _Ritmo.campo !== t) return;
      _restaurarCampo(t, _Ritmo.antes);
    }
    e.preventDefault();
    e.stopPropagation();
    _Ritmo.reiniciar();
    try {
      const r = cb(codigo);
      if (r && typeof r.catch === 'function') r.catch(avisarError);
    } catch (err) { avisarError(err); }
  },
};

/** Sonidos cortos de confirmación y de error (sin archivos). */
const Sonido = {
  _ctx: null,
  _beep(freq, dur, vol = 0.08) {
    /* Antes de la primera tecla o clic de la persona en la página el navegador no deja sonar nada (y lo anota en la
       consola): por ejemplo, Buscar guía abierta con ?g= busca sola al cargar. La pistola escribe teclas: ya suena. */
    if (navigator.userActivation && !navigator.userActivation.hasBeenActive) return;
    try {
      this._ctx = this._ctx || new (window.AudioContext || window.webkitAudioContext)();
      const o = this._ctx.createOscillator(), g = this._ctx.createGain();
      o.frequency.value = freq;
      o.type = 'sine';
      g.gain.value = vol;
      o.connect(g);
      g.connect(this._ctx.destination);
      o.start();
      o.stop(this._ctx.currentTime + dur / 1000);
    } catch (e) { /* sin audio */ }
  },
  ok() { this._beep(1320, 90); },
  error() { this._beep(330, 160, 0.12); setTimeout(() => this._beep(250, 220, 0.12), 180); },
};

/* ---------------------------------------------------------------------------------------------------------------------
   7. Utilidades de pantalla
   --------------------------------------------------------------------------------------------------------------------- */

/** Llama fn al volver a la ventana (foco o pestaña visible), como mucho una vez cada `segundos` (IN9).
    Úsela para volver a pedir datos; no pise lo que la persona está escribiendo. Devuelve cómo quitarlo. */
function alRecuperarFoco(fn, segundos = 60) {
  let ultima = Date.now();
  const revisar = () => {
    if (document.hidden || Date.now() - ultima < segundos * 1000) return;
    ultima = Date.now();
    try {
      const r = fn();
      if (r && typeof r.catch === 'function') r.catch(avisarError);
    } catch (e) { avisarError(e); }
  };
  document.addEventListener('visibilitychange', revisar);
  window.addEventListener('focus', revisar);
  return () => {
    document.removeEventListener('visibilitychange', revisar);
    window.removeEventListener('focus', revisar);
  };
}

/** Estado de una carga para pintar «cargando», «error con Reintentar» y «vacío» (G7). En x-data:
 *    carga: estadoCarga(),
 *    async cargar() { const r = await this.carga.correr(() => api(url), {vacio: r => !r.filas.length});
 *                     if (r) this.filas = r.filas; }
 *  y en la plantilla: carga.cargando, carga.lento (más de 0,4 s: muestre el giro), carga.error (frase) y
 *  carga.vacio. El «Reintentar» de fallo() llama a cargar(), que vuelve a poner los datos: carga.reintentar() solo
 *  repite el último pedido y devuelve la respuesta (no la pone en la pantalla). Una respuesta vieja (de una carga
 *  anterior) se descarta: correr() da undefined. */
function estadoCarga() {
  return {
    cargando: false, lento: false, error: '', vacio: false, listo: false,
    _n: 0, _ultima: null, _reloj: null,
    async correr(fn, opciones = {}) {
      const n = ++this._n;
      this._ultima = [fn, opciones];
      this.cargando = true;
      this.error = '';
      clearTimeout(this._reloj);
      this._reloj = setTimeout(() => { if (n === this._n && this.cargando) this.lento = true; }, 400);
      try {
        const r = await fn();
        if (n !== this._n) return undefined;
        this.vacio = typeof opciones.vacio === 'function' ? !!opciones.vacio(r) : false;
        this.listo = true;
        return r;
      } catch (e) {
        if (n !== this._n || e.viejo) return undefined;
        this.error = _frase(e) || Mensajes.inesperado;
        if (e.sesion) avisarError(e);
        return undefined;
      } finally {
        if (n === this._n) { this.cargando = false; this.lento = false; clearTimeout(this._reloj); }
      }
    },
    reintentar() { return this._ultima ? this.correr(...this._ultima) : undefined; },
  };
}

/** Filtros de la pantalla en la dirección (G15), sin llenar el historial.
 *    urlEstado.leer({desde: '', q: '', pagina: 1, todas: false}) → valores de ?desde=…&q=… con el tipo del ejemplo
 *    urlEstado.escribir({desde, q, pagina}, defectos)             → quita los vacíos y los que valen lo de defectos
 *    urlEstado.sincronizar(this, defectos)                        → en init(): lee y luego escribe en cada cambio */
const urlEstado = {
  leer(defectos = {}) {
    const p = new URLSearchParams(location.search);
    const r = {};
    for (const [k, def] of Object.entries(defectos)) {
      if (!p.has(k)) { r[k] = def; continue; }
      const v = p.get(k);
      if (typeof def === 'number') r[k] = v !== '' && Number.isFinite(Number(v)) ? Number(v) : def;
      else if (typeof def === 'boolean') r[k] = v === '1' || v === 'true' || v === 'si';
      else r[k] = v;
    }
    return r;
  },
  escribir(valores, defectos = {}) {
    const p = new URLSearchParams(location.search);
    for (const [k, v] of Object.entries(valores)) {
      if (v === null || v === undefined || v === '' || v === false || (k in defectos && v === defectos[k])) p.delete(k);
      else p.set(k, v === true ? '1' : String(v));
    }
    const q = p.toString();
    const url = location.pathname + (q ? '?' + q : '') + location.hash;
    if (url !== location.pathname + location.search + location.hash) history.replaceState(history.state, '', url);
  },
  sincronizar(componente, defectos) {
    Object.assign(componente, this.leer(defectos));
    if (window.Alpine) {
      Alpine.effect(() => {
        const v = {};
        for (const k of Object.keys(defectos)) v[k] = componente[k];
        this.escribir(v, defectos);
      });
    }
  },
};

function _conParametro(url, clave, valor) {
  const u = new URL(url, location.href);
  u.searchParams.set(clave, valor);
  return u.pathname + u.search + u.hash;
}

let _marcoImpresion = null;

/** Imprime un documento (/imprimir/...) sin salir de la pantalla: lo carga en un marco oculto y abre el cuadro de
    impresión. Si la sesión venció o el documento no existe, lo dice en un aviso. Devuelve true si llegó a imprimir. */
async function imprimir(url) {
  const espera = avisar('Preparando el documento para imprimir…', { tipo: 'info', ms: 0 });
  try {
    const resp = await _traerConSesion(url, { headers: { Accept: 'text/html' } });
    if (!resp.ok) {
      const datos = await _leerRespuesta(resp);
      throw new ErrorApi(resp.status === 404 ? 'No se encontró el documento.' : _mensajeDe(resp.status, datos),
        resp.status, datos && datos.detail, { url, datos: _cuerpoDe(datos) });
    }
    if (!_marcoImpresion || !_marcoImpresion.isConnected) {
      _marcoImpresion = document.createElement('iframe');
      _marcoImpresion.title = 'Documento para imprimir';
      _marcoImpresion.setAttribute('aria-hidden', 'true');
      _marcoImpresion.tabIndex = -1;
      _marcoImpresion.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0;opacity:0;pointer-events:none';
      document.body.appendChild(_marcoImpresion);
    }
    const marco = _marcoImpresion;
    await new Promise((res, rej) => {
      const reloj = setTimeout(() => rej(new ErrorApi('El documento tardó demasiado en prepararse.', 0)), 30000);
      marco.onload = () => { clearTimeout(reloj); res(); };
      marco.src = url;
    });
    const doc = marco.contentDocument, win = marco.contentWindow;
    if (!doc || win.location.pathname === '/login') throw new ErrorApi(Mensajes.sesion, 401, null, { sesion: true });
    if (doc.fonts && doc.fonts.ready) await doc.fonts.ready;
    await Promise.all([...doc.images].map(img => img.complete ? null
      : new Promise(res => { img.onload = img.onerror = res; })));
    espera.cerrar();
    win.focus();
    win.print();
    return true;
  } catch (e) {
    espera.cerrar();
    if (e.sesion || e.viejo) avisarError(e);
    else avisar('No se pudo imprimir', { tipo: 'error', detalle: _frase(e),
      accion: { texto: 'Reintentar', icono: 'refrescar', fn: () => imprimir(url) } });
    return false;
  }
}

/** Abre un documento en esta misma ventana, con «Volver» a la pantalla (G24). */
function verDocumento(url) {
  location.href = _conParametro(url, 'volver', location.pathname + location.search);
}

const Visor = { _comp: null };

/** Muestra una foto o un PDF en un diálogo (en vez de una pestaña nueva).
    abrirVisor({url, nombre, tipo}) · abrirVisor({lista: soportes, indice: 2}) (con ← → entre ellos). */
function abrirVisor(opciones) {
  if (!Visor._comp) { verDocumento(opciones.url); return; }
  Visor._comp.abrir(opciones || {});
}

function _esImagen(x) {
  const tipo = String(x.tipo || x.tipo_mime || '').toLowerCase();
  if (x.es_imagen === true || tipo.startsWith('image') || tipo === 'imagen') return true;
  if (tipo) return false;
  const foto = /\.(jpe?g|png|gif|webp|bmp)$/i;
  return foto.test(String(x.nombre || '')) || foto.test(_nombreDeUrl(x.url || ''));
}

const Ayuda = { _comp: null };

/** Ayuda de un tema en un panel a la derecha, sin salir de la pantalla (no es modal; Escape lo cierra).
    abrirAyuda('caja'). Si ya está abierta en ese tema, la cierra. */
function abrirAyuda(tema = '') {
  if (!Ayuda._comp) { location.href = '/ayuda' + (tema ? '#' + encodeURIComponent(tema) : ''); return; }
  Ayuda._comp.abrir(tema);
}
function cerrarAyuda() { if (Ayuda._comp) Ayuda._comp.cerrar(); }

const MiClave = { _comp: null };
const CambioPersona = { _comp: null };

/** Diálogo «Mi contraseña» (cambia la propia; cierra las demás sesiones de la persona). */
function abrirMiClave() {
  if (MiClave._comp) MiClave._comp.abrir();
  else location.href = '/configuracion/mi-clave';
}

/** Diálogo «Cambiar de persona»: otra persona entra en este computador sin pasar por la pantalla Entrar. */
function abrirCambiarPersona() {
  if (CambioPersona._comp) CambioPersona._comp.abrir();
  else location.href = '/salir';
}

/** Cuadro de Windows para elegir una carpeta (en el computador principal; solo administración). Ruta o null. */
async function elegirCarpeta(titulo = 'Elija una carpeta', inicial = '') {
  try {
    const r = await api('/api/escritorio/elegir-carpeta', { method: 'POST', body: { titulo, inicial: inicial || null } });
    return (r && r.ruta) || null;
  } catch (e) { avisarError(e); return null; }
}

/** Cuadro de Windows para elegir un archivo. tipos: [{nombre: 'Libros de Excel', patron: '*.xlsx;*.xls'}]; inicial:
    carpeta donde empieza (opcional). Ruta o null (canceló, o no se pudo: ya avisó). */
async function elegirArchivo(titulo = 'Elija un archivo', tipos = [], inicial = '') {
  try {
    const r = await api('/api/escritorio/elegir-archivo', { method: 'POST', body: { titulo, tipos, inicial: inicial || null } });
    return (r && r.ruta) || null;
  } catch (e) { avisarError(e); return null; }
}

/** Abre en Windows una carpeta del programa: 'datos' | 'respaldos' | 'externa' | 'escaneos' | 'importaciones'. */
async function mostrarCarpeta(cual) {
  try {
    await api('/api/escritorio/abrir-carpeta', { method: 'POST', body: { cual } });
    return true;
  } catch (e) { avisarError(e); return false; }
}

/** Nombre del tipo de un movimiento con el glosario de la oficina (G18, G19): Venta, Crédito, Crédito pagado, Pago de
    crédito, Gasto, Entrega (a la propietaria), Traslado, Ingreso (otros ingresos). */
function etiquetaTipo(m) {
  if (!m) return '';
  if (m.es_credito) return m.cobrado_en ? 'Crédito pagado' : 'Crédito';
  const clave = m.categoria_clave || '';
  if (m.tipo === 'ingreso') return clave === 'recaudo' ? 'Pago de crédito' : clave === 'otros_ingresos' ? 'Ingreso' : 'Venta';
  if (m.tipo === 'egreso') return clave === 'propietaria' ? 'Entrega' : 'Gasto';
  if (m.tipo === 'transferencia') return 'Traslado';
  return m.tipo || '';
}

/** Clases del estado con punto de color para el tipo (sistema.css: .estado, .estado-bien, -alerta, -activo). */
function claseTipo(m) {
  if (!m) return 'estado';
  if (m.es_credito) return m.cobrado_en ? 'estado estado-bien' : 'estado estado-alerta';
  if (m.tipo === 'ingreso') return m.categoria_clave === 'recaudo' ? 'estado estado-activo' : 'estado estado-bien';
  return 'estado';
}

/** Número de pendientes del menú ([data-pendientes] junto a «Inicio»): /api/pendientes/conteo, en silencio. */
async function actualizarPendientes() {
  const elementos = document.querySelectorAll('[data-pendientes]');
  if (!elementos.length || !Sesion.usuario()) return;
  try {
    const r = await api('/api/pendientes/conteo', { sesion: false, unico: 'pendientes-conteo' });
    const n = Math.max(0, Number(r && r.total) || 0);
    elementos.forEach(el => {
      el.replaceChildren();
      el.hidden = !n;
      if (!n) return;
      const oculto = document.createElement('span');
      oculto.className = 'oculto-visual';
      oculto.textContent = n === 1 ? ' pendiente' : ' pendientes';
      el.append(numero(n), oculto);
      el.title = plural(n, 'pendiente', 'pendientes');
    });
  } catch (e) { /* dato de apoyo: si falla, no se molesta a nadie */ }
}

/** Buscador global de la barra superior (_buscador.html). Buscador.enfocar() · Buscador.enfocar('606455600825'). */
const Buscador = {
  _comp: null,
  enfocar(texto) {
    if (!this._comp) return false;
    this._comp.enfocar(texto);
    return true;
  },
};

/* Ctrl+P: pulsa el botón del documento de la pantalla (el marcado con data-imprimir, por ejemplo «Imprimir planilla»).
   Nunca imprime la pantalla misma (NOTAS.md «Teclado»): si no hay documento, lo dice. */
function _imprimirPantalla() {
  const b = [...document.querySelectorAll('[data-imprimir]')].find(x => _visible(x) && !x.disabled && !x.closest('[inert]'));
  if (b) b.click();
  else avisar('Esta pantalla no tiene un documento para imprimir', { tipo: 'info' });
}

/* ---------------------------------------------------------------------------------------------------------------------
   8. Componentes de Alpine (los usan _dialogos.html, _buscador.html y los menús)
   9. Directivas de Alpine
   --------------------------------------------------------------------------------------------------------------------- */
function _valorDe(fn) {
  let v;
  if (fn) fn(x => { v = x; });
  return v;
}

/* Texto de un campo de dinero mientras se escribe: puntos de miles, la coma de centavos se respeta hasta salir. */
function _dineroEscrito(texto, negativos) {
  const s = String(texto).replace(/[\u2212\u2013]/g, '-');
  const negativo = negativos && /^\s*-/.test(s);
  const i = s.indexOf(',');
  const ent = (i >= 0 ? s.slice(0, i) : s).replace(/\D/g, '').replace(/^0+(?=\d)/, '').slice(0, 13);
  const dec = i >= 0 ? s.slice(i + 1).replace(/\D/g, '').slice(0, 2) : null;
  let t = ent ? _miles(ent) : '';
  if (dec !== null) t = (t || '0') + ',' + dec;
  if (negativo) t = '-' + t;
  const valor = ent ? (negativo ? -parseInt(ent, 10) : parseInt(ent, 10)) : null;
  return { texto: t, valor };
}

const _util = c => /[\d,-]/.test(c);
function _posicionTras(texto, utiles) {
  if (utiles <= 0) return 0;
  let n = 0;
  for (let i = 0; i < texto.length; i++) {
    if (_util(texto[i]) && ++n === utiles) return i + 1;
  }
  return texto.length;
}

function _sinTildes(s) { return String(s).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase(); }

/* Pinta `texto` en `el` con las palabras de `q` en negrita (<b>), sin innerHTML. Ignora tildes y mayúsculas. */
function _resaltar(el, texto, q) {
  texto = String(texto ?? '');
  el.replaceChildren();
  const palabras = _sinTildes(q || '').split(/\s+/).filter(p => p.length > 0);
  if (!palabras.length || !texto) { el.textContent = texto; return; }
  let normal = '';
  const mapa = [];
  for (let i = 0; i < texto.length; i++) {
    const n = _sinTildes(texto[i]);
    for (let j = 0; j < n.length; j++) { normal += n[j]; mapa.push(i); }
  }
  const marcas = new Array(texto.length).fill(false);
  for (const p of palabras) {
    let desde = 0, k;
    while ((k = normal.indexOf(p, desde)) >= 0) {
      for (let j = k; j < k + p.length; j++) marcas[mapa[j]] = true;
      desde = k + p.length;
    }
  }
  let i = 0;
  while (i < texto.length) {
    let j = i;
    while (j < texto.length && marcas[j] === marcas[i]) j++;
    const trozo = texto.slice(i, j);
    if (marcas[i]) { const b = document.createElement('b'); b.textContent = trozo; el.appendChild(b); }
    else el.appendChild(document.createTextNode(trozo));
    i = j;
  }
}

/* Dinero como en el diseño: <span class="din"><i>$</i>19.000</span>; negativos «− $»; 0 en gris; sin dato «—». */
function _pintarPesos(el, v) {
  el.replaceChildren();
  el.classList.add('din');
  el.classList.remove('din-cero', 'din-nada');
  const n = Math.round(_aNumero(v));
  if (!Number.isFinite(n)) { el.textContent = '—'; el.classList.add('din-nada'); return; }
  if (n === 0) el.classList.add('din-cero');
  if (n < 0) el.append(_MENOS + _NBSP);
  const i = document.createElement('i');
  i.textContent = '$';
  el.append(i, _miles(Math.abs(n)));
}

/* Comportamiento de un campo de dinero (lo usan x-dinero y los campos con data-dinero sin Alpine): puntos de miles
   mientras se escribe sin que salte el cursor, normaliza al salir o con Enter (avisa si ignoró centavos) y entiende lo
   que se pega. `entregar(valor)` recibe el entero o null. Devuelve {poner(valor), quitar()}. */
function _campoDinero(el, negativos, entregar) {
  el.setAttribute('inputmode', negativos ? 'text' : 'numeric');
  el.setAttribute('autocomplete', 'off');
  el.spellcheck = false;
  el.classList.add('num', 'der');        // cifras tabulares a la derecha, también sin el .campo-dinero de campo_dinero()
  let ultimo;
  const dar = v => { ultimo = v; entregar(v); };
  const mostrar = v => (v === null ? '' : numero(v).replace(_MENOS, '-'));
  const alEscribir = () => {
    const texto = el.value;
    const pos = el.selectionStart ?? texto.length;
    const r = _dineroEscrito(texto, negativos);
    if (r.texto !== texto) {
      const utiles = [...texto.slice(0, pos)].filter(_util).length;
      el.value = r.texto;
      const p = _posicionTras(r.texto, utiles);
      try { el.setSelectionRange(p, p); } catch (e) { /* campo sin selección */ }
    }
    if (r.valor !== ultimo) dar(r.valor);
  };
  const alTerminar = () => {
    const r = leerPesos(el.value);
    if (r.vacio || r.valor === null) {
      if (r.vacio && el.value !== '') el.value = '';
      if (ultimo !== null) dar(null);
      return;
    }
    const v = negativos ? r.valor : Math.abs(r.valor);
    if (el.value !== mostrar(v)) el.value = mostrar(v);
    if (v !== ultimo) dar(v);
    if (r.centavos) avisar(r.aviso, { tipo: 'atencion' });
  };
  const alTecla = e => {
    if (e.key === 'Enter') { alTerminar(); return; }
    // Borrar junto a un punto de miles borra la cifra, no el punto (que volvería a aparecer)
    const p = el.selectionStart, f = el.selectionEnd;
    if (p === null || p !== f) return;
    if (e.key === 'Backspace' && p > 0 && el.value[p - 1] === '.') el.setSelectionRange(p - 1, p - 1);
    if (e.key === 'Delete' && el.value[p] === '.') el.setSelectionRange(p + 1, p + 1);
  };
  const alPegar = e => {
    const texto = e.clipboardData ? e.clipboardData.getData('text') : '';
    e.preventDefault();
    const r = leerPesos(texto);
    if (r.valor === null) {
      if (!r.vacio) avisar('Lo que pegó no es un valor', { tipo: 'atencion', detalle: r.aviso });
      return;
    }
    const v = negativos ? r.valor : Math.abs(r.valor);
    el.value = mostrar(v);
    el.setSelectionRange(el.value.length, el.value.length);
    dar(v);
    if (r.aviso) avisar(r.aviso, { tipo: 'atencion' });
  };
  el.addEventListener('input', alEscribir);
  el.addEventListener('blur', alTerminar);
  el.addEventListener('keydown', alTecla);
  el.addEventListener('paste', alPegar);
  const campo = {
    poner(valor) {
      if (valor === ultimo) return;
      ultimo = valor;
      el.value = mostrar(valor);
    },
    quitar() {
      el.removeEventListener('input', alEscribir);
      el.removeEventListener('blur', alTerminar);
      el.removeEventListener('keydown', alTecla);
      el.removeEventListener('paste', alPegar);
      if (el._dinero === campo) el._dinero = null;
    },
  };
  el._dinero = campo;
  return campo;
}

/* Campos con data-dinero que no usan x-dinero (formularios sin Alpine): el mismo comportamiento, el entero en el
   atributo data-valor (vacío si no hay) y, al enviar el formulario, el número sin puntos (FRO-03).
   data-dinero="negativo" acepta negativos. Se preparan al cargar la página (el valor inicial ya sale con puntos) y,
   los que lleguen después, al recibir el foco. */
function _activarDinero(e) {
  const el = e.target;
  if (!el || el.tagName !== 'INPUT' || !el.hasAttribute('data-dinero') || el._dinero) return;
  if ([...el.attributes].some(a => a.name.startsWith('x-dinero'))) return;     // lo maneja la directiva
  const negativos = el.dataset.dinero === 'negativo';
  const inicial = leerPesos(el.value).valor;
  const campo = _campoDinero(el, negativos, v => {
    el.dataset.valor = v === null ? '' : String(v);
    el.dispatchEvent(new CustomEvent('dinero', { bubbles: true, detail: { valor: v } }));
  });
  campo.poner(inicial === null ? null : (negativos ? inicial : Math.abs(inicial)));
  el.dataset.valor = inicial === null ? '' : String(inicial);
}

function _dineroAlEnviar(e) {
  const form = e.target;
  if (!form || !form.querySelectorAll) return;
  for (const el of form.querySelectorAll('input[name]')) {
    if (el.disabled || !(el._dinero || el.hasAttribute('data-dinero'))) continue;
    const r = leerPesos(el.value);
    e.formData.set(el.name, r.valor === null ? '' : String(r.valor));
  }
}

/* Fecha corta para mostrar un día en el buscador: «Hoy», «Ayer» o «22 de octubre de 2024». */
function _diaDeResultado(iso) {
  if (!iso) return '';
  const hoy = hoyISO();
  if (iso.slice(0, 10) === hoy) return 'Hoy';
  if (iso.slice(0, 10) === sumarDias(hoy, -1)) return 'Ayer';
  const d = _fecha(iso);
  return d ? `${d.getDate()} de ${_MESES[d.getMonth()]} de ${d.getFullYear()}` : '';
}

document.addEventListener('alpine:init', () => {
  /* ---- Confirmación (_dialogos.html) ---- */
  Alpine.data('confirmacion', () => ({
    abierto: false, titulo: '', mensaje: '', detalle: '', boton: 'Aceptar', botonCancelar: 'Cancelar', peligro: false,
    icono: '', pideMotivo: false, motivoObligatorio: false, motivoEtiqueta: 'Motivo', motivoEjemplo: '', motivo: '',
    error: '', _resolver: null,
    init() { Confirmacion._comp = this; },
    opciones() {
      // Escape siempre cancela (sin preguntar); el clic afuera no, si hay un motivo que escribir.
      // Foco: en el motivo si es obligatorio (un Enter sin escribir no acepta) o si no es peligro; si es peligro, en
      // «Cancelar» (un Enter distraído no anula nada).
      const enMotivo = this.pideMotivo && (this.motivoObligatorio || !this.peligro);
      return {
        tipo: 'confirmacion', cerrar: () => this.cancelar(), cambios: () => false, fondo: !this.pideMotivo,
        foco: () => (enMotivo ? this.$refs.motivo : this.peligro ? this.$refs.cancelar : this.$refs.aceptar),
      };
    },
    mostrar(op) {
      const m = op.motivo;
      Object.assign(this, {
        titulo: op.titulo || '¿Continuar?', mensaje: op.mensaje || '', detalle: op.detalle || '',
        boton: op.boton || 'Aceptar', botonCancelar: op.cancelar || 'Cancelar', peligro: !!op.peligro,
        icono: op.peligro ? (op.icono || 'alerta') : '',      // el ícono rojo es solo de las de peligro (diseño)
        pideMotivo: !!m, motivoObligatorio: m === 'obligatorio' || !!(m && m.obligatorio),
        motivoEtiqueta: (m && m.etiqueta) || 'Motivo', motivoEjemplo: (m && m.ejemplo) || '',
        motivo: (m && m.valor) || '', error: '',
      });
      this.abierto = true;
      return new Promise(res => { this._resolver = res; });
    },
    aceptar() {
      if (this.pideMotivo && this.motivoObligatorio && !this.motivo.trim()) {
        this.error = 'Escriba el motivo.';
        this.$refs.motivo.focus();
        return;
      }
      this._terminar(this.pideMotivo ? { motivo: this.motivo.trim() } : true);
    },
    cancelar() { this._terminar(false); },
    _terminar(v) {
      const r = this._resolver;
      this._resolver = null;
      this.abierto = false;
      if (r) r(v);
    },
  }));

  /* ---- «Su sesión terminó» ---- */
  Alpine.data('sesionTerminada', () => ({
    abierto: false, usuario: '', nombre: '', pideUsuario: false, clave: '', ver: false, error: '', enviando: false,
    init() { Sesion._dialogo = this; },
    opciones() {
      return {
        fondo: false, cerrar: () => this.cancelar(), cambios: () => false, lecturaEnClave: true,
        foco: () => (this.pideUsuario ? this.$refs.usuario : this.$refs.clave),
      };
    },
    abrir() {
      const u = Sesion.usuario();
      Object.assign(this, {
        usuario: u ? u.usuario : '', nombre: u ? u.nombre : '', pideUsuario: !u, clave: '', ver: false, error: '',
        enviando: false,
      });
      this.abierto = true;
    },
    async ingresar() {
      if (this.enviando) return;
      if (!this.usuario.trim()) { this.error = 'Escriba su usuario.'; this.$refs.usuario.focus(); return; }
      if (!this.clave) { this.error = 'Escriba su contraseña.'; this.$refs.clave.focus(); return; }
      this.enviando = true;
      this.error = '';
      try {
        const r = await Sesion.ingresar(this.usuario.trim(), this.clave);
        if (r && r.usuario) Sesion._datos = { ...Sesion.datos(), usuario: r.usuario };
        this.clave = '';
        this.abierto = false;
        Sesion._terminar(true);
      } catch (e) {
        // Aquí la persona solo escribe la contraseña: «Usuario o contraseña incorrectos» la haría dudar del usuario
        this.error = e.status === 401 && !this.pideUsuario
          ? 'La contraseña no es correcta. Revise si están activadas las mayúsculas.' : e.message;
        this.clave = '';
        this.$nextTick(() => this.$refs.clave.focus());
      } finally {
        this.enviando = false;
      }
    },
    cancelar() {
      this.abierto = false;
      this.clave = '';
      Sesion._terminar(false);
    },
    irAlIngreso() { location.href = Sesion.urlIngreso(); },
  }));

  /* ---- «Mi contraseña» ---- */
  Alpine.data('miClave', () => ({
    abierto: false, actual: '', nueva: '', repetir: '', ver: false, error: '', campo: '', enviando: false,
    init() { MiClave._comp = this; },
    get minimo() { return Sesion.esAdmin() ? 8 : 6; },
    opciones() {
      return { cambios: () => !!(this.actual || this.nueva || this.repetir), foco: () => this.$refs.actual };
    },
    abrir() {
      Object.assign(this, { actual: '', nueva: '', repetir: '', ver: false, error: '', campo: '', enviando: false });
      this.abierto = true;
    },
    _falla(texto, campo) {
      this.error = texto;
      this.campo = campo;
      this.$nextTick(() => this.$refs[campo] && this.$refs[campo].focus());
    },
    async guardar() {
      if (this.enviando) return;
      if (!this.actual) return this._falla('Escriba su contraseña actual.', 'actual');
      if (this.nueva.length < this.minimo) return this._falla(`La contraseña nueva debe tener al menos ${this.minimo} caracteres.`, 'nueva');
      if (this.nueva === this.actual) return this._falla('La contraseña nueva debe ser distinta de la actual.', 'nueva');
      if (this.nueva !== this.repetir) return this._falla('Las dos contraseñas nuevas no coinciden.', 'repetir');
      this.enviando = true;
      this.error = '';
      try {
        await api('/api/mi-clave', { method: 'POST', body: { actual: this.actual, nueva: this.nueva } });
        this.actual = this.nueva = this.repetir = '';
        this.abierto = false;
        avisar('Contraseña cambiada', { detalle: 'Si tenía el programa abierto en otro computador, allá tendrá que volver a entrar.' });
      } catch (e) {
        if (e.status === 400 || e.status === 422) this._falla(e.message, /actual/i.test(e.message) ? 'actual' : 'nueva');
        else avisarError(e);
      } finally {
        this.enviando = false;
      }
    },
  }));

  /* ---- «Cambiar de persona» ---- */
  Alpine.data('cambiarPersona', () => ({
    abierto: false, usuario: '', clave: '', ver: false, error: '', enviando: false, actual: '',
    init() { CambioPersona._comp = this; },
    opciones() { return { cambios: () => !!(this.usuario || this.clave), foco: () => this.$refs.usuario }; },
    abrir() {
      const u = Sesion.usuario();
      Object.assign(this, { usuario: '', clave: '', ver: false, error: '', enviando: false, actual: u ? u.nombre : '' });
      this.abierto = true;
    },
    async ingresar() {
      if (this.enviando) return;
      if (!this.usuario.trim()) { this.error = 'Escriba el usuario de quien va a trabajar.'; this.$refs.usuario.focus(); return; }
      if (!this.clave) { this.error = 'Escriba la contraseña.'; this.$refs.clave.focus(); return; }
      this.enviando = true;
      this.error = '';
      try {
        await Sesion.ingresar(this.usuario.trim(), this.clave);
        this.clave = '';
        let sigue = true;   // la pantalla actual puede no ser para la persona nueva (por ejemplo, Importar)
        try { sigue = (await fetch(location.href, { headers: { Accept: 'text/html' }, credentials: 'same-origin' })).ok; } catch (e) { sigue = false; }
        if (sigue) location.reload(); else location.href = '/';
      } catch (e) {
        this.enviando = false;
        this.error = e.message;
        this.clave = '';
        this.$nextTick(() => this.$refs.clave.focus());
      }
    },
  }));

  /* ---- Visor de soportes (foto o PDF) ---- */
  Alpine.data('visor', () => ({
    abierto: false, lista: [], indice: 0, fallo: false,
    init() { Visor._comp = this; },
    get actual() { return this.lista[this.indice] || { url: '', nombre: '', imagen: false }; },
    // El foco empieza en «Cerrar» (Enter o Escape cierran; ← → pasan de soporte)
    opciones() { return { cambios: () => false, enter: false, foco: () => this.$root.querySelector('.dialogo-cabeza [data-cerrar]') }; },
    abrir(op) {
      const origen = Array.isArray(op.lista) && op.lista.length ? op.lista : [op];
      this.lista = origen.filter(x => x && x.url).map(x => ({
        url: x.url, nombre: x.nombre || _nombreDeUrl(x.url) || 'Soporte', imagen: _esImagen(x),
      }));
      if (!this.lista.length) return;
      let i = Number(op.indice);
      if (!Number.isInteger(i) && op.url) i = this.lista.findIndex(x => x.url === op.url);
      this.indice = Math.min(Math.max(0, Number.isInteger(i) ? i : 0), this.lista.length - 1);
      this.fallo = false;
      this.abierto = true;
    },
    mover(paso) {
      if (this.lista.length < 2) return;
      this.indice = (this.indice + paso + this.lista.length) % this.lista.length;
      this.fallo = false;
    },
    descargar() { descargar(this.actual.url, this.actual.nombre); },
  }));

  /* ---- Panel de ayuda (no modal, a la derecha) ----
     No toma el foco: la persona sigue trabajando en la pantalla mientras lee (Escape la cierra; F1 o «?» otra vez,
     también). Si el foco estaba dentro del panel al cerrarlo, vuelve a donde estaba antes. */
  Alpine.data('panelAyuda', () => ({
    abierto: false, url: '', tema: '', _previo: null,
    init() { Ayuda._comp = this; },
    abrir(tema = '') {
      if (this.abierto && this.tema === tema) { this.cerrar(); return; }
      if (!this.abierto) this._previo = document.activeElement;
      this.tema = tema;
      this.url = '/ayuda' + (tema ? '/' + encodeURIComponent(tema) : '') + '?panel=1';
      this.abierto = true;
    },
    cerrar() {
      if (!this.abierto) return;
      const adentro = this.$root.contains(document.activeElement);
      this.abierto = false;
      const p = this._previo;
      this._previo = null;
      if (adentro && p && _enfocable(p)) p.focus();
    },
    /* La página de ayuda del panel no carga app.js: desde aquí, Escape la cierra, las teclas de Edge no abren nada y
       un enlace que pediría otra ventana abre la pantalla aquí mismo. */
    alCargar(marco) {
      let w, d;
      try { w = marco.contentWindow; d = marco.contentDocument; } catch (e) { return; }
      if (!w || !d) return;
      w.addEventListener('keydown', e => {
        if (e.key === 'Escape') { e.preventDefault(); this.cerrar(); return; }
        const combo = Atajos.deEvento(e);
        if (/^F\d+$/.test(combo) || Atajos._siempre.has(combo)) e.preventDefault();
      });
      d.addEventListener('click', e => {
        const a = e.target.closest && e.target.closest('a[href]');
        if (!a || e.defaultPrevented) return;
        if (!_pideOtraVentana(a, e)) return;
        e.preventDefault();
        let u;
        try { u = new URL(a.href, location.href); } catch (err) { return; }
        if (u.origin === location.origin) location.href = u.pathname + u.search + u.hash;
      });
    },
  }));

  /* ---- Menú desplegable (usuario, «Más»): misma API que el menú de base.html ---- */
  Alpine.data('menuDesplegable', () => ({
    abierto: false,
    opcionesMenu() {
      const m = this.$refs.menu;
      return m ? [...m.querySelectorAll('[role="menuitem"]')].filter(o => !o.disabled && o.getAttribute('aria-disabled') !== 'true') : [];
    },
    abrir(enfocar = true) {
      this.abierto = true;
      if (enfocar) this.$nextTick(() => { const o = this.opcionesMenu(); if (o[0]) o[0].focus(); });
    },
    cerrar(volver) {
      if (!this.abierto) return;
      this.abierto = false;
      if (volver && this.$refs.boton) this.$refs.boton.focus();
    },
    alternar() { if (this.abierto) this.cerrar(false); else this.abrir(); },
    mover(paso) {
      const o = this.opcionesMenu();
      if (!o.length) return;
      const i = o.indexOf(document.activeElement);
      o[(i + paso + o.length) % o.length].focus();
    },
    primero() { const o = this.opcionesMenu(); if (o.length) o[0].focus(); },
    ultimo() { const o = this.opcionesMenu(); if (o.length) o[o.length - 1].focus(); },
  }));

  /* ---- Buscador global (_buscador.html) ---- */
  Alpine.data('buscador', () => ({
    q: '', abierto: false, estado: 'inicio', error: '', grupos: { movimientos: [], clientes: [], guias: [], dias: [] },
    activo: '', todos: null, buscado: '', _espera: null, _pendiente: null, _previo: null, _movimientos: [],
    init() { Buscador._comp = this; },
    get opciones() {
      const g = this.grupos;
      return [...g.movimientos, ...g.clientes, ...g.guias, ...g.dias];
    },
    get hayResultados() { return this.opciones.length > 0; },
    /* Los grupos que tienen algo, en el orden del diseño (solo esos quedan en la página) */
    get gruposVisibles() {
      const g = this.grupos;
      return [
        { clave: 'movimientos', titulo: 'Movimientos', icono: 'movimientos', cuenta: this.cuentaMovimientos,
          filas: g.movimientos, resaltar: true, resaltarNota: true },
        { clave: 'clientes', titulo: 'Clientes', icono: 'clientes', cuenta: numero(g.clientes.length),
          filas: g.clientes, resaltar: true, resaltarNota: false },
        { clave: 'guias', titulo: 'Guías del reporte', icono: 'guia', cuenta: numero(g.guias.length),
          filas: g.guias, resaltar: true, resaltarNota: true },
        { clave: 'dias', titulo: 'Días', icono: 'calendario', cuenta: '', filas: g.dias, resaltar: false, resaltarNota: false },
      ].filter(x => x.filas.length);
    },
    /* «5 de 27» si hay más movimientos que los que se ven en el panel */
    get cuentaMovimientos() {
      const n = this.grupos.movimientos.length;
      const t = this.todos && typeof this.todos === 'object' ? Number(this.todos.total) : Number(this.todos);
      const total = Math.max(Number.isFinite(t) ? t : 0, this._movimientos.length);
      return total > n ? `${numero(n)} de ${numero(total)}` : numero(n);
    },
    /* «Ver todo en Movimientos» sobra si el programa dijo que no hay ningún movimiento con ese texto */
    get hayTodos() {
      // ver_todos null: la persona no puede abrir Movimientos (cajero sin «Movimientos de otros días»): sin enlace
      const t = this.todos;
      if (t === null || t === undefined) return false;
      const total = typeof t === 'object' ? Number(t.total) : typeof t === 'number' ? t : NaN;
      return !(total === 0 && !this._movimientos.length);
    },
    get urlTodos() {
      const t = this.todos;
      if (t && typeof t === 'object' && t.url) return t.url;
      if (typeof t === 'string' && t.startsWith('/')) return t;
      return '/movimientos?q=' + encodeURIComponent(this.buscado || this.q.trim()) + '&todas=1';
    },
    get textoTodos() {
      const t = this.todos;
      const total = t && typeof t === 'object' ? Number(t.total) : typeof t === 'number' ? t : NaN;
      if (Number.isFinite(total) && total > 0) return total === 1 ? 'Ver el movimiento en Movimientos' : `Ver los ${numero(total)} movimientos`;
      return 'Ver todo en Movimientos';
    },
    enfocar(texto) {
      const e = this.$refs.entrada;
      if (!e) return;
      if (document.activeElement !== e) this._previo = document.activeElement;
      e.focus();
      if (texto !== undefined && texto !== null) {
        this.q = String(texto);
        this.buscarAhora();
      } else {
        e.select();
        this.alEnfocar();
      }
    },
    alEnfocar() {
      if (this.q.trim().length >= 2 && this.estado !== 'inicio' && !this.abierto) { this.abierto = true; this._caber(); }
    },
    /* Que el panel quepa en la ventana (en 1366×697 caben unos doce renglones): si no cabe, se muestran menos
       movimientos, nunca menos de 3; la cuenta dice «5 de 8» y el pie lleva a todos en Movimientos. */
    _caber() {
      if (this.grupos.movimientos.length !== this._movimientos.length) this.grupos.movimientos = this._movimientos;
      this.$nextTick(() => {
        const lista = this.$refs.lista, zona = this.$refs.resultados, m = this.grupos.movimientos;
        if (!this.abierto || !lista || !zona || m.length <= 3) return;
        const sobra = Math.max(lista.getBoundingClientRect().bottom - (window.innerHeight - 12),
          zona.scrollHeight - zona.clientHeight);
        if (sobra <= 0) return;
        const fila = zona.querySelector('.resultado');
        const alto = (fila && fila.getBoundingClientRect().height) || 46;
        const quitar = Math.min(Math.ceil(sobra / alto), m.length - 3);
        if (quitar <= 0) return;
        this.grupos.movimientos = m.slice(0, m.length - quitar);
        if (!this.opciones.some(x => x.id === this.activo)) this.activo = this.opciones.length ? this.opciones[0].id : '';
      });
    },
    escribir() {
      clearTimeout(this._espera);
      const q = this.q.trim();
      if (q.length < 2) {
        ultimoPedido('buscador');
        this._limpiar();
        return;
      }
      this._espera = setTimeout(() => this.buscarAhora(), 200);
    },
    _limpiar() {
      this.grupos = { movimientos: [], clientes: [], guias: [], dias: [] };
      this._movimientos = [];
      this.estado = 'inicio';
      this.activo = '';
      this.abierto = false;
      this.todos = null;
    },
    buscarAhora() {
      clearTimeout(this._espera);
      this._espera = null;
      const q = this.q.trim();
      if (q.length < 2) { this._limpiar(); return Promise.resolve(); }
      const pedido = ultimoPedido('buscador');
      this.estado = 'buscando';
      this.abierto = true;
      const promesa = api('/api/buscar?q=' + encodeURIComponent(q) + '&limite=8', { unico: 'buscador' })
        .then(r => { if (pedido.vigente()) this._armar(r || {}, q); })
        .catch(e => {
          if (!pedido.vigente() || e.viejo) return;
          this.estado = 'error';
          this.error = e.sesion ? Mensajes.sesion : e.message;
        });
      this._pendiente = promesa;
      return promesa;
    },
    _armar(r, q) {
      const m = (r.movimientos || []).map((x, i) => {
        const etiqueta = x.etiqueta || etiquetaTipo(x);
        const titulo = x.guia ? `${etiqueta}, guía ${x.guia}` : [etiqueta, x.descripcion].filter(Boolean).join(' · ');
        const nota = [_diaDeResultado(x.fecha), x.cliente ? 'cliente ' + x.cliente : '', x.guia ? x.descripcion : '']
          .filter(Boolean).join(' · ');
        const pie = x.anulado ? 'Anulado' : x.credito_pendiente ? 'Por cobrar' : '';
        return { id: 'bus-m-' + i, url: x.url || '/movimientos?q=' + encodeURIComponent(x.guia || q) + '&todas=1',
          titulo, nota, valor: x.valor ?? null, pie };
      });
      const c = (r.clientes || []).map((x, i) => {
        const n = Number(x.n_pendientes) || 0;
        return { id: 'bus-c-' + i, url: x.url || '/clientes?id=' + x.id, titulo: x.nombre || '',
          nota: n ? plural(n, 'guía por cobrar', 'guías por cobrar') : 'Sin deudas',
          valor: Number(x.pendiente) > 0 ? x.pendiente : null, pie: Number(x.pendiente) > 0 ? 'debe' : '' };
      });
      const g = (r.guias || []).map((x, i) => ({
        id: 'bus-g-' + i, url: x.url || '/guias?g=' + encodeURIComponent(x.guia), titulo: x.guia || '',
        nota: ['Reporte de Certipostal', _diaDeResultado(x.fecha), x.destinatario ? 'para ' + x.destinatario : '', x.destino]
          .filter(Boolean).join(' · '),
        valor: x.valor ?? null, pie: x.registrada ? 'Registrada' : 'Sin registrar',
      }));
      const d = (r.dias || []).map((x, i) => ({
        id: 'bus-d-' + i, url: x.url || '/caja?fecha=' + x.fecha, titulo: x.texto || fechaTitulo(x.fecha), nota: '',
        valor: null, pie: 'Ver la caja',
      }));
      this.grupos = { movimientos: m, clientes: c, guias: g, dias: d };
      this._movimientos = m;
      this.todos = r.ver_todos ?? null;
      this.buscado = q;
      this.estado = this.opciones.length ? 'listo' : 'vacio';
      this.activo = this.opciones.length ? this.opciones[0].id : '';
      this.abierto = document.activeElement === this.$refs.entrada || this.abierto;
      this._caber();
    },
    marcar(id) { this.activo = id; },
    mover(paso) {
      const o = this.opciones;
      if (!o.length) return;
      if (!this.abierto) { this.abierto = true; this._caber(); return; }
      const i = o.findIndex(x => x.id === this.activo);
      const j = i < 0 ? (paso > 0 ? 0 : o.length - 1) : (i + paso + o.length) % o.length;
      this.activo = o[j].id;
      this.$nextTick(() => {
        const el = document.getElementById(this.activo);
        if (el) el.scrollIntoView({ block: 'nearest' });
      });
    },
    async abrirActivo() {
      // Enter apenas se termina de escribir (o de leer con la pistola): primero la búsqueda de ese texto
      if (this._espera || (this.estado === 'buscando' && !this._pendiente)) await this.buscarAhora();
      else if (this.estado === 'buscando') await this._pendiente;
      if (this.estado !== 'listo') return;
      const o = this.opciones;
      const r = o.find(x => x.id === this.activo) || o[0];
      if (r) this.ir(r);
    },
    ir(r) {
      this.abierto = false;
      location.href = r.url;
    },
    verTodos() {
      this.abierto = false;
      location.href = this.urlTodos;
    },
    tecla(e) {
      switch (e.key) {
        case 'ArrowDown': e.preventDefault(); this.mover(1); break;
        case 'ArrowUp': e.preventDefault(); this.mover(-1); break;
        case 'Enter':
          if (e.target !== this.$refs.entrada) return;
          e.preventDefault();
          this.abrirActivo();
          break;
        case 'Escape':
          e.preventDefault();
          e.stopPropagation();
          if (this.abierto) { this.abierto = false; break; }
          if (this.q) { this.q = ''; this.escribir(); break; }
          this.salir();
          break;
        default:
      }
    },
    salir() {
      const p = this._previo;
      this._previo = null;
      this.abierto = false;
      if (p && p !== this.$refs.entrada && _enfocable(p)) p.focus();
      else this.$refs.entrada.blur();
    },
    alSalirFoco(e) {
      if (!this.$root.contains(e.relatedTarget)) this.abierto = false;
    },
  }));

  /* ---- x-dialogo="abierto": diálogo de la pila (sección 5). En el .velo; el diálogo se ve cuando la expresión es
     verdadera. x-dialogo:cambios="expr" (¿tiene datos escritos?), x-dialogo:foco="$refs.campo" (foco inicial),
     x-dialogo:opciones="objeto" (fondo, escape, enter, cerrar, tipo, descartar, lecturaEnClave: ver Dialogos.abrir).
     Botones con data-cerrar cierran (sin preguntar: la persona lo pidió) y el botón con data-principal es el de
     Enter. Al cerrarse dispara el evento dialogo-cerrado. ---- */
  Alpine.directive('dialogo', (el, { value, expression }, { effect, evaluateLater, cleanup }) => {
    if (value === 'cambios') { el._dlgCambios = evaluateLater(expression); return; }
    if (value === 'foco') { el._dlgFoco = evaluateLater(expression); return; }
    if (value === 'opciones') { el._dlgOpciones = evaluateLater(expression); return; }
    if (value) return;
    const leer = evaluateLater(expression);
    const asignar = evaluateLater(`${expression} = __valor`);
    let abierto = false;
    const cerrarDesdeAfuera = () => asignar(() => {}, { scope: { __valor: false } });
    const abrir = () => {
      if (!abierto) return;
      const extra = _valorDe(el._dlgOpciones) || {};
      Dialogos.abrir(el, {
        ...extra,
        cerrar: extra.cerrar || cerrarDesdeAfuera,
        cambios: extra.cambios || (() => !!_valorDe(el._dlgCambios)),
        foco: extra.foco || (() => _valorDe(el._dlgFoco)),
      });
    };
    effect(() => leer(v => {
      if (v && !abierto) {
        abierto = true;
        el.hidden = false;
        // En la pila antes de la próxima tecla o clic (una microtarea; nextTick de Alpine espera un setTimeout y un
        // Escape muy rápido se perdía). El foco entra un instante después (Dialogos.abrir).
        queueMicrotask(abrir);
      } else if (!v && abierto) {
        abierto = false;
        Dialogos.cerrar(el);
        el.hidden = true;
        el.dispatchEvent(new CustomEvent('dialogo-cerrado'));
      }
    }));
    cleanup(() => { if (abierto) Dialogos.cerrar(el); });
  });

  /* ---- x-dinero="modelo": campo de dinero. Puntos de miles mientras se escribe (el cursor no salta), el modelo
     recibe el entero (null si está vacío), los centavos se ignoran con aviso al salir, pegar «$ 1.250.000» funciona y
     Enter llega a la pantalla con el modelo ya puesto. x-dinero.negativo acepta valores negativos. El campo_dinero()
     de _componentes.html lo pone con modelo=: campo_dinero('valor', 'Valor', modelo='v.valor') (negativo=True para
     .negativo). Sin Alpine, en un formulario normal, el campo lleva data-dinero (ver _activarDinero). ---- */
  Alpine.directive('dinero', (el, { expression, modifiers }, { effect, evaluateLater, cleanup }) => {
    const leer = evaluateLater(expression);
    const asignar = evaluateLater(`${expression} = __valor`);
    const campo = _campoDinero(el, modifiers.includes('negativo'), v => asignar(() => {}, { scope: { __valor: v } }));
    effect(() => leer(v => {
      const n = v === null || v === undefined || v === '' ? null : Math.round(_aNumero(v));
      campo.poner(n === null || Number.isFinite(n) ? n : null);
    }));
    cleanup(() => campo.quitar());
  });

  /* ---- x-icono="nombre": dibuja en un <svg class="ico" viewBox="0 0 20 20"> el ícono de _iconos.html con ese
     nombre (de los que trae #iconos-js en _dialogos.html). Para íconos que cambian: x-icono="ver ? 'ojo-tachado' : 'ojo'". */
  Alpine.directive('icono', (el, { expression }, { effect, evaluateLater }) => {
    const leer = evaluateLater(expression);
    effect(() => leer(nombre => {
      const svg = nombre ? iconoSVG(nombre) : null;
      el.replaceChildren(...(svg ? [...svg.childNodes] : []));
    }));
  });

  /* ---- x-fecha="modelo": campo de fecha (FRO-07, FRO-09). En <input type="date"> pone min y max (2000 a un año
     adelante), espera 0,7 s mientras se teclea y solo entrega al modelo fechas completas y razonables: nunca consulta
     con fechas a medias. En <input type="text"> entiende «28/05/2025», «28 05 25» o «280525» y muestra dd/mm/aaaa.
     Una fecha fuera de rango queda marcada (aria-invalid) con aviso «Revise el año de la fecha: 28/05/0025» y el
     evento fecha-invalida. x-fecha.vacia deja poner el modelo en null al borrar. ---- */
  Alpine.directive('fecha', (el, { expression, modifiers }, { effect, evaluateLater, cleanup }) => {
    const leer = evaluateLater(expression);
    const asignar = evaluateLater(`${expression} = __valor`);
    const nativo = el.type === 'date';
    const vacia = modifiers.includes('vacia');
    let ultimo, espera = null, tecla = -1e9;
    if (nativo) {
      if (!el.min) el.min = '2000-01-01';
      if (!el.max) el.max = _unAnioAdelante();
    } else {
      el.setAttribute('inputmode', 'numeric');
      el.setAttribute('autocomplete', 'off');
      if (!el.placeholder) el.placeholder = 'dd/mm/aaaa';
      el.classList.add('num');
    }
    const entregar = v => { ultimo = v; asignar(() => {}, { scope: { __valor: v } }); };
    const confirmarCampo = final => {
      clearTimeout(espera);
      espera = null;
      const texto = el.value.trim();
      if (!texto) {
        el.removeAttribute('aria-invalid');
        if (vacia && ultimo !== null) entregar(null);
        return;
      }
      const iso = nativo ? el.value : leerFecha(texto);
      if (!iso || !fechaRazonable(iso)) {
        if (final) {
          const mensaje = iso ? revisarFecha(iso) : 'La fecha no es válida. Escríbala como 28/05/2025.';
          el.setAttribute('aria-invalid', 'true');
          avisar(mensaje, { tipo: 'atencion' });
          el.dispatchEvent(new CustomEvent('fecha-invalida', { bubbles: true, detail: { texto, mensaje } }));
        }
        return;
      }
      el.removeAttribute('aria-invalid');
      if (!nativo && final) el.value = fechaCorta(iso);
      if (iso !== ultimo) entregar(iso);
    };
    const alCambiar = () => {
      clearTimeout(espera);
      const tecleando = performance.now() - tecla < 1000;
      espera = setTimeout(() => confirmarCampo(false), tecleando ? 700 : 0);
    };
    const alTecla = e => {
      tecla = performance.now();
      if (e.key === 'Enter') confirmarCampo(true);
    };
    const alSalir = () => confirmarCampo(true);
    el.addEventListener('keydown', alTecla);
    if (nativo) { el.addEventListener('input', alCambiar); el.addEventListener('change', alCambiar); }
    el.addEventListener('blur', alSalir);
    effect(() => leer(v => {
      const iso = v ? String(v).slice(0, 10) : null;
      if (iso === ultimo) return;
      ultimo = iso;
      clearTimeout(espera);
      el.value = iso ? (nativo ? iso : fechaCorta(iso)) : '';
      el.removeAttribute('aria-invalid');
    }));
    cleanup(() => {
      clearTimeout(espera);
      el.removeEventListener('keydown', alTecla);
      el.removeEventListener('input', alCambiar);
      el.removeEventListener('change', alCambiar);
      el.removeEventListener('blur', alSalir);
    });
  });

  /* ---- x-pesos="valor": muestra dinero con el marcado del diseño (<span class="din"><i>$</i>19.000</span>). ---- */
  Alpine.directive('pesos', (el, { expression }, { effect, evaluateLater }) => {
    const leer = evaluateLater(expression);
    effect(() => leer(v => _pintarPesos(el, v)));
  });

  /* ---- x-resaltado="[texto, busqueda]": texto con lo buscado en negrita, sin innerHTML. ---- */
  Alpine.directive('resaltado', (el, { expression }, { effect, evaluateLater }) => {
    const leer = evaluateLater(expression);
    effect(() => leer(par => {
      const [texto, q] = Array.isArray(par) ? par : [par, ''];
      _resaltar(el, texto, q);
    }));
  });
});

/* ---------------------------------------------------------------------------------------------------------------------
   10. Arranque
   --------------------------------------------------------------------------------------------------------------------- */

/* Enlaces: nada abre pestañas ni ventanas nuevas. Un soporte (/adjuntos/…) se ve en el visor, un documento
   (/imprimir/…) se imprime desde aquí y lo demás se abre en esta misma ventana. */
function _pideOtraVentana(a, e) {
  /* Un enlace con destino propio (target distinto de esta ventana) o un clic con Ctrl, Mayús o Cmd abriría otra
     pestaña o ventana. */
  const destino = (a.getAttribute('target') || '').toLowerCase();
  return !['', '_self', '_parent', '_top'].includes(destino) || e.ctrlKey || e.shiftKey || e.metaKey;
}

function _clicEnEnlace(e) {
  if (e.defaultPrevented || e.button !== 0) return;
  const a = e.target.closest && e.target.closest('a[href]');
  if (!a || a.hasAttribute('download')) return;
  if (!_pideOtraVentana(a, e)) return;
  let u;
  try { u = new URL(a.href, location.href); } catch (err) { return; }
  e.preventDefault();
  if (u.origin !== location.origin) {
    avisar('Ese enlace lleva fuera del programa', { tipo: 'info', detalle: 'El programa no abre páginas de internet.' });
    return;
  }
  if (/^\/(adjuntos|escaner\/carpeta)\//.test(u.pathname)) {
    abrirVisor({ url: u.pathname + u.search, nombre: a.title || a.textContent.trim() || _nombreDeUrl(u.pathname) });
  } else if (u.pathname.startsWith('/imprimir/')) {
    imprimir(u.pathname + u.search);
  } else {
    location.href = u.pathname + u.search + u.hash;
  }
}

function _auxEnEnlace(e) {
  if (e.button === 1 && e.target.closest && e.target.closest('a[href]')) e.preventDefault();
}

/* Orden de los oyentes del teclado en la fase de captura de window: ritmo → diálogos → pistola → atajos.
   En la fase de burbuja (después de los campos): Escape y Enter de los diálogos. */
window.addEventListener('keydown', e => _Ritmo.registrar(e), true);
window.addEventListener('keydown', e => Dialogos._capturar(e), true);
window.addEventListener('keypress', e => Dialogos._capturar(e), true);
window.addEventListener('keyup', e => Dialogos._capturar(e), true);
window.addEventListener('keydown', e => LectorCodigo._tecla(e), true);
window.addEventListener('keydown', e => Atajos._tecla(e), true);
window.addEventListener('keydown', e => {
  Dialogos._burbuja(e);
  if (e.key === 'Escape' && !e.defaultPrevented && !Dialogos.abierto() && Ayuda._comp && Ayuda._comp.abierto) {
    e.preventDefault();
    cerrarAyuda();
  }
});
document.addEventListener('pointerdown', e => Dialogos._presion(e), true);
document.addEventListener('mousedown', e => Dialogos._presionRaton(e), true);
document.addEventListener('click', e => Dialogos._clic(e), true);
document.addEventListener('click', _clicEnEnlace);
document.addEventListener('auxclick', _auxEnEnlace);
document.addEventListener('focusin', _activarDinero, true);
document.addEventListener('formdata', _dineroAlEnviar, true);

/* Un pedido que falló y nadie atendió: se avisa (nunca un error mudo). */
window.addEventListener('unhandledrejection', e => {
  const r = e.reason;
  if (r instanceof ErrorApi) {
    e.preventDefault();
    avisarError(r);
  }
});

/* Atajos de todo el programa (_base: ceden ante los que registre la pantalla, aunque se registren antes) */
Atajos.registrar({ tecla: 'Ctrl+B', descripcion: 'Buscar una guía, un cliente o un movimiento', grupo: 'En todo el programa',
  _base: true, accion: () => { if (!Buscador.enfocar()) avisar('En esta pantalla no está el buscador', { tipo: 'info' }); } });
Atajos.registrar({ tecla: 'Ctrl+P', descripcion: 'Imprimir el documento de esta pantalla', grupo: 'En todo el programa',
  _base: true, accion: _imprimirPantalla });
Atajos.registrar({ tecla: 'Esc', descripcion: 'Cerrar el cuadro, el buscador o la ayuda', grupo: 'En todo el programa',
  _base: true });
Atajos.registrar({ tecla: 'Ctrl+S', mostrar: false, _base: true,
  accion: () => avisar('No hace falta guardar', { tipo: 'info', detalle: 'Cada registro queda guardado al momento.' }) });

document.addEventListener('DOMContentLoaded', () => {
  _Dia.vigilar();
  document.querySelectorAll('input[data-dinero]').forEach(el => _activarDinero({ target: el }));
  // En la caja la pistola registra ventas y F1–F5 son de la caja; en las demás pantallas, la pistola busca y F1 es ayuda
  if (Sesion.pagina() !== 'caja') {
    LectorCodigo._porDefecto = codigo => { Buscador.enfocar(codigo); };
    // F1 abre el mismo tema que el «?» de la pantalla (data-tema-ayuda, por ejemplo «copias»); sin él, el de la pantalla
    Atajos.registrar({ tecla: 'F1', descripcion: 'Ayuda de esta pantalla', grupo: 'En todo el programa', _base: true,
      accion: () => {
        const a = document.querySelector('[data-tema-ayuda]');
        abrirAyuda(a && a.dataset.temaAyuda ? a.dataset.temaAyuda : Sesion.pagina());
      } });
  }
  if (document.querySelector('[data-pendientes]')) {
    actualizarPendientes();
    setInterval(actualizarPendientes, 5 * 60 * 1000);
    alRecuperarFoco(actualizarPendientes, 60);
    ['movimiento-guardado', 'pendientes-cambiados', 'sesion-renovada'].forEach(n => window.addEventListener(n, actualizarPendientes));
  }
});

/* Soportes y editor de movimiento (eventos abrir-soportes y editar-movimiento; avisan con movimiento-guardado y
   soportes-cambiados). Los componentes soportes() y editorMovimiento() están en modales.js. */
function abrirSoportes(detalle) { window.dispatchEvent(new CustomEvent('abrir-soportes', { detail: detalle })); }
function editarMovimiento(m) { window.dispatchEvent(new CustomEvent('editar-movimiento', { detail: m })); }
